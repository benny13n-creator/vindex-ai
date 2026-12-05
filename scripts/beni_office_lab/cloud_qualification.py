"""Real scoped DB/governance, explicit loopback-mapped cloud SDK transport.

Never Google/OpenAI/TLS/account-quality evidence. No real provider calls.
"""
import base64
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
from scripts.beni_office_lab.content_proxy import witness
from scripts.beni_office_lab.model_witness import model_witness
from scripts.beni_office_lab.payload_qualification import setup_source
from scripts.beni_office_lab.resource_service import jwt_key
from scripts.beni_office_lab.ipc import readline
from scripts.beni_office_lab.pg_rpc import PgRpc
from shared.office_destination import CONFIG,OPENAI_DESTINATION
from shared.office_mandates import OfficeMandates


def qualify(c,db,rows,anon,secret,admin_key):
    children=[];row=rows['A'];key=secrets.token_bytes(32);proof={};previous=os.environ.get(CONFIG)
    try:
        with TemporaryDirectory(prefix='s02-cloud-map-',dir='/tmp') as temp,witness() as (origin,_,_),model_witness() as (local,received,settings):
            for mode in ('positive','missing_configuration','revoke_between','redirect'):
                os.environ[CONFIG]=OPENAI_DESTINATION
                jid,mandate,excerpt,_=setup_source(c,row,'A',key,origin,admin_key,{'model':OPENAI_DESTINATION,'result_write':origin})
                if previous is None:os.environ.pop(CONFIG,None)
                else:os.environ[CONFIG]=previous
                settings['mode']='redirect' if mode=='redirect' else 'normal';settings['redirect_target']='http://127.0.0.1:9/unapproved'
                cfg={'url':origin,'anon':anon,'token':jwt_key(secret,row['worker']['role']),
                    'instance_id':row['instance_id'],'office_id':row['office_id'],'field_key':base64.urlsafe_b64encode(key).decode(),
                    'barrier':'after_classify' if mode=='revoke_between' else 'positive','expected_excerpt':excerpt,
                    'complete':True,'model_base':OPENAI_DESTINATION,'cloud_transport':local,'cloud_configured':mode!='missing_configuration'}
                path=Path(temp)/(str(uuid4())+'.json');path.write_text(json.dumps(cfg));path.chmod(0o600)
                env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','TIKTOKEN_CACHE_DIR') if k in os.environ};env['R13_CI_LAB']='1'
                log=open(Path(temp)/(str(uuid4())+'.log'),'w+')
                p=subprocess.Popen([sys.executable,'-u','-m','scripts.beni_office_lab.payload_probe',str(path)],env=env,
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,text=True);children.append((p,log))
                assert json.loads(readline(p,60))=={'ready':True},'CLOUD_MAP_START'
                before=len(received);p.stdin.write('{"tick":true}\n');p.stdin.flush()
                if mode=='revoke_between':
                    assert json.loads(readline(p,60))=={'barrier':'after_classify'},'CLOUD_MAP_BARRIER'
                    assert len(received)-before==1
                    revoked=OfficeMandates(PgRpc(row['control']['database'])).revoke(mandate['id'],1)
                    assert revoked['revision']==2 and revoked['active'] is False
                    p.stdin.write('{"continue":true}\n');p.stdin.flush()
                result=json.loads(readline(p,90));p.wait(timeout=15)
                if result.get('outcome')=='ERROR':print('S02_PROBE_FAILURE '+json.dumps(result),flush=True)
                assert p.returncode==0 and result.get('outcome')=='STAGE_OBSERVED','CLOUD_MAP_PROCESS_FAILED'
                own=received[before:];expected=2 if mode=='positive' else 0 if mode=='missing_configuration' else 1
                assert len(own)==expected,'CLOUD_MAP_REQUEST_COUNT'
                state=c.execute('SELECT status FROM intake_jobs WHERE id=%s',(jid,)).fetchone()[0]
                saved=c.execute('SELECT count(*) FROM intake_documents WHERE intake_job_id=%s',(jid,)).fetchone()[0]
                assert state==('awaiting_review' if mode=='positive' else 'failed')
                assert saved==(1 if mode=='positive' else 0)
                assert all(r['body']['model']=='gpt-4o-mini' for r in own)
                proof[mode]={'local_mapped_sdk_requests':len(own),'saved_results':saved,'state':state,'real_provider_requests':0}
    finally:
        if previous is None:os.environ.pop(CONFIG,None)
        else:os.environ[CONFIG]=previous
        for p,log in children:
            if p.poll() is None:p.kill()
            p.wait(timeout=10);log.seek(0);text=log.read();log.close()
            assert not any(marker in text for marker in ('SINTETICKI TEST','314159','271828','P 1234/2026','LEAK_SENTINEL_PRIVATE_MODEL_OUTPUT')),'CLOUD_MAP_CONTENT_LOG'
    return {'criterion':'S02_OFFICE_CLOUD_POLICY_LOCAL_TRANSPORT','outcome':'PASS','scenarios':proof,
        'authority':'real scoped PG/PostgREST/Storage + actual SDK governance','transport':'LAB HTTPS identity mapped to local witness; not TLS or provider',
        'real_provider_calls':0,'account_access':'NOT_VERIFIED','legal_quality':'NOT_CLAIMED','cleanup':True}
