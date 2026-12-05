"""Actual crash after external acceptance; witness outlives worker processes."""
import base64
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from threading import Event
from uuid import uuid4
from scripts.beni_office_lab.content_proxy import witness
from scripts.beni_office_lab.model_witness import model_witness
from scripts.beni_office_lab.payload_qualification import setup_source
from scripts.beni_office_lab.ipc import readline
from scripts.beni_office_lab.resource_service import jwt_key


def until(predicate,seconds,reason):
    deadline=time.monotonic()+seconds
    while True:
        value=predicate()
        if value:return value
        if time.monotonic()>=deadline:raise RuntimeError(reason)
        Event().wait(.1)  # bounded observation of state, not a race/retry


def qualify(c,db,rows,anon,secret,admin_key,expect_red=True):
    children=[];row=rows['A'];key=secrets.token_bytes(32)
    try:
        with TemporaryDirectory(prefix='s02-crash-',dir='/tmp') as temp,witness() as (origin,_,_),model_witness() as (target,received,settings):
            jid,_,excerpt,_=setup_source(c,row,'A',key,origin,admin_key,{'model':target,'result_write':origin})
            cfg={'url':origin,'anon':anon,'token':jwt_key(secret,row['worker']['role']),
                'instance_id':row['instance_id'],'office_id':row['office_id'],
                'field_key':base64.urlsafe_b64encode(key).decode(),'barrier':'positive','expected_excerpt':excerpt,
                'complete':True,'model_base':target,'run_loop':True,'lease_seconds':15,'observe_ticks':not expect_red}
            def start():
                path=Path(temp)/(str(uuid4())+'.json');path.write_text(json.dumps(cfg));path.chmod(0o600)
                log=open(Path(temp)/(str(uuid4())+'.log'),'w+')
                env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','TIKTOKEN_CACHE_DIR') if k in os.environ}
                p=subprocess.Popen([sys.executable,'-u','-m','scripts.beni_office_lab.payload_probe',str(path)],env=env,
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,text=True)
                children.append((p,log));assert json.loads(readline(p,60))=={'ready':True}
                return p
            settings['mode']='blocked';first=start()
            assert settings['accepted'].wait(timeout=35),'CRASH_REQUEST_NOT_ACCEPTED'
            assert len(received)==1
            if not expect_red:
                assert c.execute('SELECT provider_state,provider_attempts FROM beni_processing_sources WHERE id=%s',(jid,)).fetchone()==('IN_FLIGHT',1)
            lease=c.execute('SELECT lease_until FROM beni_processing_sources WHERE id=%s',(jid,)).fetchone()[0]
            first.kill();first.wait(timeout=10)  # only the manifest-owned child
            settings['release'].set();settings['release']=Event();settings['accepted']=Event()
            c.execute('SELECT pg_sleep_until(%s)',(lease,))
            fresh=start();assert fresh.pid!=first.pid
            if expect_red:
                def retry_ready():
                    state=c.execute('SELECT status,next_retry_at FROM intake_jobs WHERE id=%s',(jid,)).fetchone()
                    return state[1] if state[0]=='received' else None
                retry=until(retry_ready,15,'CRASH_RETRY_NOT_RECORDED')
                c.execute('SELECT pg_sleep_until(%s)',(retry,))
                assert settings['accepted'].wait(timeout=30),'CRASH_RED_SECOND_REQUEST_NOT_OBSERVED'
                assert len(received)==2,'CRASH_RED_REQUEST_COUNT'
                outcome='RED_REPRODUCED'
            else:
                def stopped():
                    state=c.execute('SELECT status,last_error FROM intake_jobs WHERE id=%s',(jid,)).fetchone()
                    return state if state[0]=='failed' else None
                state=until(stopped,20,'UNKNOWN_TRANSFER_NOT_STOPPED')
                assert state[1]=='OFFICE_PROVIDER_OUTCOME_UNKNOWN'
                assert len(received)==1,'UNKNOWN_TRANSFER_WAS_RESENT'
                assert json.loads(readline(fresh,15))=={'tick_finished':False}
                assert c.execute('SELECT provider_state,provider_attempts FROM beni_processing_sources WHERE id=%s',(jid,)).fetchone()==('UNKNOWN',1)
                outcome='PASS'
            fresh.kill();fresh.wait(timeout=10);settings['release'].set()
            if not expect_red:
                repeated=start()
                assert json.loads(readline(repeated,15))=={'tick_finished':False}
                repeated.kill();repeated.wait(timeout=10)
                assert len(received)==1
            assert c.execute('SELECT count(*) FROM intake_documents WHERE intake_job_id=%s',(jid,)).fetchone()[0]==0
            proof={'criterion':'S02-10_CRASH','outcome':outcome,'provider_acceptances':len(received),
                'actual_killed_worker':True,'fresh_process_same_database':True,'automatic_periodic_recovery':True,
                'browser':'NOT_USED','published_results':0,'test_lease_seconds':15,'production_default_lease_seconds':300,
                'second_restart_without_resend':not expect_red}
    finally:
        for p,log in children:
            if p.poll() is None:p.kill()
            p.wait(timeout=10);log.close()
    return {**proof,'cleanup':True}
