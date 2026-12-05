"""Linux SIGTERM and actual unwrapped python -m workers.office_intake.

Real lab PostgREST/Storage/AES/OCR and durable queue. Only model transport is
an external local witness. No production process is stopped by this module.
"""
import base64
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import time
from uuid import uuid4
from psycopg import sql
from scripts.beni_office_lab.content_proxy import witness
from scripts.beni_office_lab.model_witness import model_witness
from scripts.beni_office_lab.payload_qualification import setup_source
from scripts.beni_office_lab.resource_service import jwt_key
from scripts.beni_office_lab.transfer_crash_qualification import until


def qualify(c,db,rows,anon,secret,admin_key):
    assert sys.platform != 'win32','POSIX_SIGTERM_REQUIRED'
    row=rows['A'];key=secrets.token_bytes(32);children=[];proof={}
    markers=('SINTETICKI TEST','314159','271828','P 1234/2026','LEAK_SENTINEL_PRIVATE_MODEL_OUTPUT')
    with TemporaryDirectory(prefix='s02-entry-',dir='/tmp') as temp:
        def start(origin,target,**overrides):
            env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','TIKTOKEN_CACHE_DIR') if k in os.environ}
            env.update(PYTHON_DOTENV_DISABLED='1',PYTHONDONTWRITEBYTECODE='1',
                SUPABASE_URL=origin,SUPABASE_ANON_KEY=anon,VINDEX_BENI_OFFICE_ENABLED='1',
                VINDEX_BENI_OFFICE_KIND='worker',VINDEX_BENI_OFFICE_TOKEN=jwt_key(secret,row['worker']['role']),
                VINDEX_BENI_OFFICE_INSTANCE_ID=row['instance_id'],VINDEX_BENI_OFFICE_ID=row['office_id'],
                FIELD_ENCRYPTION_KEY=base64.urlsafe_b64encode(key).decode(),FOUNDER_EMAILS='synthetic@example.invalid',
                OPENAI_API_KEY='local-test-not-a-provider-key',OPENAI_BASE_URL=target,
                VINDEX_BENI_OFFICE_LEASE_SECONDS='5')
            env.update(overrides)
            log=open(Path(temp)/(str(uuid4())+'.log'),'w+')
            p=subprocess.Popen([sys.executable,'-u','-m','workers.office_intake'],env=env,stdout=log,stderr=log,text=True)
            children.append((p,log));return p,log
        def logged(log,value):
            log.flush();log.seek(0);return value in log.read()
        def stop(p,log):
            began=time.monotonic();p.send_signal(signal.SIGTERM);p.wait(timeout=27)
            elapsed=round(time.monotonic()-began,3)
            assert p.returncode==0 and logged(log,'OFFICE_STOPPED'),'ENTRY_SHUTDOWN_FAILED'
            assert elapsed<25,'ENTRY_SHUTDOWN_BUDGET_EXCEEDED'
            return elapsed
        def state(jid):return c.execute('SELECT status FROM intake_jobs WHERE id=%s',(jid,)).fetchone()[0]
        try:
            # No admission while the first actual claim is held at its HTTP boundary.
            barrier={'entered':Event(),'release':Event(),'calls':0}
            with witness(claim_barrier=barrier) as (origin,_,_),model_witness() as (target,received,settings):
                p,log=start(origin,target)
                assert barrier['entered'].wait(30),'ENTRY_CLAIM_NOT_REACHED'
                p.send_signal(signal.SIGTERM)
                until(lambda:logged(log,'OFFICE_DRAINING'),5,'ENTRY_SIGNAL_NOT_HANDLED')
                barrier['release'].set();p.wait(timeout=10)
                assert p.returncode==0 and barrier['calls']==1 and len(received)==0
                proof['sigterm_before_claim']={'exit':0,'claims':1,'provider_calls':0,'drained':logged(log,'OFFICE_STOPPED')}
            barrier={'entered':Event(),'release':Event(),'calls':0}
            with witness(claim_barrier=barrier) as (origin,_,_),model_witness() as (target,received,settings):
                p,log=start(origin,target)
                assert barrier['entered'].wait(30),'ENTRY_DB_TIMEOUT_NOT_REACHED'
                try:
                    elapsed=stop(p,log)
                    assert not received and logged(log,'OFFICE_TICK_BLOCKED')
                    proof['database_timeout']={'exit':0,'shutdown_seconds':elapsed,'provider_calls':0}
                finally:barrier['release'].set()
            for phase in ('during_work','credential_revoked','credential_expired','provider_timeout'):
                expired={'active':False,'token':jwt_key(secret,row['worker']['role'],expires_at=int(time.time())-120)}
                with witness(credential_override=expired) as (origin,_,_),model_witness() as (target,received,settings):
                    jid,_,_,_=setup_source(c,row,'A',key,origin,admin_key,{'model':target,'result_write':origin})
                    settings['mode']='blocked';p,log=start(origin,target)
                    assert settings['accepted'].wait(40),'ENTRY_PROVIDER_NOT_REACHED'
                    assert len(received)==1
                    if phase=='credential_revoked':
                        c.execute('DELETE FROM beni_office_credentials WHERE role_name=%s',(row['worker']['role'],))
                    if phase=='credential_expired':
                        # Test proxy presents an actually expired, signed role
                        # JWT to real PostgREST after external acceptance.
                        expired['active']=True
                    began=time.monotonic();p.send_signal(signal.SIGTERM)
                    until(lambda:logged(log,'OFFICE_DRAINING'),5,'ENTRY_SIGNAL_NOT_HANDLED')
                    if phase!='provider_timeout':settings['release'].set()
                    p.wait(timeout=27);elapsed=round(time.monotonic()-began,3)
                    assert p.returncode==0 and elapsed<25 and logged(log,'OFFICE_STOPPED')
                    if phase=='during_work':
                        assert state(jid)=='awaiting_review' and len(received)==2
                        assert c.execute('SELECT count(*) FROM intake_documents WHERE intake_job_id=%s',(jid,)).fetchone()[0]==1
                    else:
                        assert len(received)==1 and state(jid)!='completed'
                        assert c.execute('SELECT count(*) FROM intake_documents WHERE intake_job_id=%s',(jid,)).fetchone()[0]==0
                    if phase=='credential_revoked':
                        c.execute('INSERT INTO beni_office_credentials VALUES(%s,%s,%s)',(row['worker']['role'],row['instance_id'],'worker'))
                    expired['active']=False
                    settings['release'].set()
                    proof[phase]={'exit':0,'shutdown_seconds':elapsed,'provider_calls':len(received),'state':state(jid),'saved_results':1 if phase=='during_work' else 0}
            # Cold disabled and expired credentials fail before a claim/provider.
            with witness() as (origin,_,_),model_witness() as (target,received,_):
                for phase,overrides in [('disabled',{'VINDEX_BENI_OFFICE_ENABLED':'0'}),
                    ('expired_token',{'VINDEX_BENI_OFFICE_TOKEN':jwt_key(secret,row['worker']['role'],expires_at=int(time.time())-120)})]:
                    p,log=start(origin,target,**overrides);p.wait(timeout=20)
                    assert p.returncode==1 and not received and logged(log,'OFFICE_START_FAILED')
                    proof[phase]={'exit':1,'provider_calls':0,'startup':'DENIED'}
                # No provider resend after timeout/abandoned lease, twice with
                # no browser or manual business function. Default 30-tick reap.
                for index in range(2):
                    p,log=start(origin,target)
                    until(lambda:logged(log,'OFFICE_TICK_OK'),20,'ENTRY_IDLE_NOT_OBSERVED')
                    if index==0:
                        until(lambda:c.execute("SELECT count(*) FROM beni_processing_sources WHERE instance_id=%s AND provider_state='IN_FLIGHT'",(row['instance_id'],)).fetchone()[0]==0,80,'ENTRY_REAP_NOT_OBSERVED')
                    proof['restart_'+str(index)]={'exit':0,'shutdown_seconds':stop(p,log),'provider_calls':len(received)}
                    assert len(received)==0
            return {'criterion':'S02_PRODUCTION_ENTRYPOINT','outcome':'PASS','command':'python -m workers.office_intake',
                'runtime':'POSIX separate processes, real Auth/PostgREST/Storage/PG; local model double','scenarios':proof,
                'production_default_lease_seconds':300,'test_lease_seconds':5,'shutdown_drain_seconds':20,'cleanup':True}
        finally:
            # Restore only the synthetic fixture role; no production identities.
            c.execute(sql.SQL('GRANT beni_office_worker TO {}').format(sql.Identifier(row['worker']['role'])))
            c.execute('INSERT INTO beni_office_credentials VALUES(%s,%s,%s) ON CONFLICT DO NOTHING',(row['worker']['role'],row['instance_id'],'worker'))
            for p,log in children:
                if p.poll() is None:p.kill()
                p.wait(timeout=10);log.seek(0);text=log.read();log.close()
                assert not any(marker in text for marker in markers),'ENTRY_CONTENT_IN_LOG'
