"""Deterministic current-rights, revision, expiry and lost-response boundaries."""
import base64
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
from supabase import create_client,ClientOptions
from scripts.beni_office_lab.content_proxy import witness
from scripts.beni_office_lab.model_witness import model_witness
from scripts.beni_office_lab.payload_qualification import setup_source
from scripts.beni_office_lab.ipc import readline
from scripts.beni_office_lab.resource_service import jwt_key
from scripts.beni_office_lab.pg_rpc import PgRpc
from shared.office_mandates import OfficeMandates
from shared.office_instance import OfficeInstance
from shared.office_queue import OfficeQueue


def qualify(c,db,rows,anon,secret,admin_key):
    row=rows['A'];key=secrets.token_bytes(32);proof={};children=[]
    os.environ['VINDEX_BENI_OFFICE_ENABLED']='1'
    try:
        with TemporaryDirectory(prefix='s02-transfer-',dir='/tmp') as temp:
            for mode in ('revoke_in_flight','revision_between','expiry_between','membership_between','checker_outage','response_lost','settle_commit_response_lost'):
                with witness(drop_attempt_settle=mode=='settle_commit_response_lost') as (origin,snapshot,stop),model_witness() as (target,received,settings):
                    jid,mandate,excerpt,_=setup_source(c,row,'A',key,origin,admin_key,{'model':target,'result_write':origin},
                        expiry_seconds=45 if mode=='expiry_between' else 1800)
                    cfg={'url':origin,'anon':anon,'token':jwt_key(secret,row['worker']['role']),
                        'instance_id':row['instance_id'],'office_id':row['office_id'],
                        'field_key':base64.urlsafe_b64encode(key).decode(),'expected_excerpt':excerpt,'complete':True,'model_base':target,
                        'barrier':'after_classify' if mode in ('revision_between','expiry_between','membership_between','checker_outage') else 'positive'}
                    def start(loop=False):
                        path=Path(temp)/(str(uuid4())+'.json');path.write_text(json.dumps({**cfg,**({'run_loop':True,'observe_ticks':True} if loop else {})}));path.chmod(0o600)
                        log=open(Path(temp)/(str(uuid4())+'.log'),'w+')
                        env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','TIKTOKEN_CACHE_DIR') if k in os.environ}
                        p=subprocess.Popen([sys.executable,'-u','-m','scripts.beni_office_lab.payload_probe',str(path)],env=env,
                            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,text=True)
                        children.append((p,log));assert json.loads(readline(p,60))=={'ready':True};return p
                    if mode=='revoke_in_flight':settings['mode']='blocked'
                    if mode=='response_lost':settings['mode']='lost'
                    p=start();p.stdin.write('{"tick":true}\n');p.stdin.flush()
                    controller=OfficeMandates(PgRpc(row['control']['database']))
                    sent_before_change=None;changed_revision=None
                    if mode=='revoke_in_flight':
                        assert settings['accepted'].wait(timeout=30);assert len(received)==1
                        sent_before_change=len(received)
                        changed=controller.revoke(mandate['id'],1);assert changed['active'] is False and changed['revision']==2
                        changed_revision=2;settings['release'].set()
                    elif cfg['barrier']=='after_classify':
                        assert json.loads(readline(p,45))=={'barrier':'after_classify'}
                        assert len(received)==1;sent_before_change=1
                        if mode=='revision_between':
                            policy={k:mandate[k] for k in ('operations','destinations','expires_at')}
                            policy['expires_at']=(datetime.now(timezone.utc)+timedelta(minutes=20)).isoformat()
                            changed=controller.revise(mandate['id'],1,policy);assert changed['revision']==2;changed_revision=2
                        elif mode=='expiry_between':
                            expiry=datetime.fromisoformat(mandate['expires_at'].replace('Z','+00:00'))
                            c.execute('SELECT pg_sleep_until(%s)',(expiry,));assert c.execute('SELECT clock_timestamp()>=%s',(expiry,)).fetchone()[0]
                        elif mode=='membership_between':
                            c.execute("UPDATE kancelarija_clanovi SET status='odbijen' WHERE user_id=%s",(row['member_id'],))
                        else:stop()
                        p.stdin.write('{"continue":true}\n');p.stdin.flush()
                    result=json.loads(readline(p,90));p.wait(timeout=15)
                    if mode=='checker_outage':
                        assert result['outcome']=='ERROR' and p.returncode==1
                        assert len(received)==1
                        # Restore the SAME owned listener, then record only the
                        # already-stopped job through its scoped metadata path.
                        # No content operation or alternative target bypass.
                        stop.resume()
                        client=create_client(origin,anon,options=ClientOptions(headers={'Authorization':'Bearer '+cfg['token']},persist_session=False,auto_refresh_token=False))
                        instance=OfficeInstance.bind(client,row['instance_id'],row['office_id'],'worker')
                        version=c.execute('SELECT lease_revision FROM beni_processing_sources WHERE id=%s',(jid,)).fetchone()[0]
                        OfficeQueue(instance).fail({'source_id':jid,'lease_revision':version},'OFFICE_CHECK_UNAVAILABLE',False)
                    else:
                        if result.get('outcome')=='ERROR':print('S02_PROBE_FAILURE '+json.dumps(result),flush=True)
                        assert p.returncode==0 and result['outcome']=='STAGE_OBSERVED','TRANSFER_PROCESS_FAILED'
                    if mode=='membership_between':c.execute("UPDATE kancelarija_clanovi SET status='aktivan' WHERE user_id=%s",(row['member_id'],))
                    state=c.execute('SELECT status,last_error FROM intake_jobs WHERE id=%s',(jid,)).fetchone()
                    attempt=c.execute('SELECT provider_state,provider_attempts FROM beni_processing_sources WHERE id=%s',(jid,)).fetchone()
                    docs=c.execute('SELECT count(*) FROM intake_documents WHERE intake_job_id=%s',(jid,)).fetchone()[0]
                    if mode=='settle_commit_response_lost':
                        assert state[0]=='awaiting_review' and attempt==('KNOWN',2) and docs==1 and len(received)==2
                        assert snapshot()['lost_settle_responses']==1 and snapshot()['attempt_status_reads']==1
                        assert c.execute('SELECT count(*) FROM intake_processing_outcomes WHERE intake_job_id=%s',(jid,)).fetchone()[0]==1
                    else:
                        assert state[0]=='failed' and docs==0 and len(received)==1
                        if mode=='response_lost':assert attempt==('UNKNOWN',1) and state[1]=='OFFICE_PROVIDER_OUTCOME_UNKNOWN'
                        else:assert attempt==('KNOWN',1)
                    # A fresh periodic worker reads durable terminal state;
                    # it does not invoke a business function from the browser.
                    fresh=start(loop=True)
                    assert json.loads(readline(fresh,15))=={'tick_finished':False}
                    fresh.kill();fresh.wait(timeout=10)
                    assert len(received)==(2 if mode=='settle_commit_response_lost' else 1)
                    proof[mode]={'accepted_before_change':sent_before_change,'committed_revision':changed_revision,
                        'provider_requests':len(received),'provider_state':attempt[0],'reserved_attempts':attempt[1],
                        'state':state[0],'documents':docs,'fresh_periodic_worker_resends':0,
                        'readback_after_lost_commit':snapshot()['attempt_status_reads'],'lost_db_responses':snapshot()['lost_settle_responses']}
    finally:
        c.execute("UPDATE kancelarija_clanovi SET status='aktivan' WHERE user_id=%s",(row['member_id'],))
        for p,log in children:
            if p.poll() is None:p.kill()
            p.wait(timeout=10);log.close()
    return {'criterion':'S02-10_BOUNDARIES','outcome':'PASS','cases':proof,'source':'actual DB/Storage/worker; local model double',
        'already_sent':'not retractable; counted before committed change','cloud_configuration':'NOT_VERIFIED','cleanup':True}
