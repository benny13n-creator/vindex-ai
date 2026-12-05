"""S02-05 real user login -> full Vindex API -> scoped RPC -> PG readback."""
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from uuid import uuid4,uuid5,UUID
import httpx
from scripts.beni_office_lab.resource_service import jwt_key


def qualify(c,rows,sessions,anon,secret):
    base='http://api-gw:8000'
    # Existing synthetic accounts/profiles, never an auth or permission double.
    for session in sessions.values():
        uid=session['user']['id']
        c.execute("INSERT INTO profiles(id,subscription_type) VALUES(%s,'enterprise') ON CONFLICT(id) DO UPDATE SET subscription_type='enterprise'",(uid,))
    children=[];proof={}
    try:
        with TemporaryDirectory(prefix='s02-api-',dir='/tmp') as temp:
            for label,row in rows.items():
                with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
                env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','TIKTOKEN_CACHE_DIR') if k in os.environ}
                env.update(SUPABASE_URL=base,SUPABASE_ANON_KEY=anon,FOUNDER_EMAILS='not-a-test-user@example.invalid',
                    OPENAI_API_KEY='ci-disabled',PINECONE_API_KEY='ci-disabled',PINECONE_HOST='http://127.0.0.1:9',
                    VINDEX_BENI_OFFICE_ENABLED='1',VINDEX_BENI_OFFICE_KIND='control',
                    VINDEX_BENI_OFFICE_INSTANCE_ID=row['instance_id'],VINDEX_BENI_OFFICE_ID=row['office_id'],
                    VINDEX_BENI_OFFICE_TOKEN=jwt_key(secret,row['control']['role']),
                    VINDEX_BENI_OFFICE_POLICY_JSON=json.dumps({'operations':['source_metadata','source_bytes','ocr'],
                        'destinations':{op:'http://127.0.0.1:20001/'+op for op in ['source_metadata','source_bytes','ocr']},
                        'expires_at':(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat()}),
                    VINDEX_MAILBOX_ENABLED='0',VINDEX_MAILBOX_POLL_ENABLED='0')
                log=open(Path(temp)/(label+'.log'),'w+')
                p=subprocess.Popen([sys.executable,'-m','uvicorn','api:app','--host','127.0.0.1','--port',str(port),'--no-access-log'],env=env,stdout=log,stderr=subprocess.STDOUT)
                children.append((p,log));url='http://127.0.0.1:'+str(port)
                end=time.monotonic()+75
                while True:
                    if p.poll() is not None:
                        log.seek(0);lines=log.read().splitlines()
                        # No raw traceback/env/error args: only safe code lines.
                        import re
                        safe=[line.strip() for line in lines if re.fullmatch(r'\s*(?:ModuleNotFoundError|ImportError|RuntimeError|ValueError|OfficeDenied): [A-Z_0-9]+',line)]
                        print('S02_API_START_FAILURE '+json.dumps({'exit':p.returncode,'safe_codes':safe[-2:]}),flush=True)
                        raise RuntimeError('OFFICE_API_NOT_STARTED')
                    try:
                        r=httpx.get(url+'/api/version',timeout=1)
                        if r.status_code==200:break
                    except httpx.HTTPError:pass
                    assert time.monotonic()<end,'OFFICE_API_START_TIMEOUT'
                    time.sleep(.2)
                actor_key='member' if label=='A' else 'B'
                token=sessions[actor_key]['access_token'];other=sessions['B' if label=='A' else 'A']['access_token']
                headers={'Authorization':'Bearer '+token}
                request_id=str(uuid4());source=row['job_id'];matter=row['matter_id']
                body={'request_id':request_id,'source_id':source,'matter_id':matter}
                expected=str(uuid5(UUID(row['instance_id']),sessions[actor_key]['user']['id']+'|'+source+'|'+request_id))
                before=c.execute('SELECT count(*) FROM beni_processing_mandates').fetchone()[0]
                snapshot=c.execute('SELECT id,status,attempts,claimed_at,next_retry_at FROM intake_jobs ORDER BY id').fetchall()
                credits=c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall()
                r=httpx.post(url+'/api/beni/office/mandates',headers=headers,json=body,timeout=20)
                assert r.status_code==200,'OFFICE_ISSUE_HTTP_'+str(r.status_code)
                first=r.json();assert first['id']==expected and first['revision']==1 and first['active']
                assert r.headers.get('cache-control')=='no-store'
                r=httpx.post(url+'/api/beni/office/mandates',headers=headers,json=body,timeout=20)
                assert r.status_code==200 and r.json()==first
                # Discard the issue response and resolve by the client request
                # reference, through a separate real HTTP status request.
                query={'source_id':source,'matter_id':matter}
                r=httpx.get(url+'/api/beni/office/mandates/'+request_id,headers=headers,params=query,timeout=20)
                assert r.status_code==200 and r.json()==first
                r=httpx.post(url+'/api/beni/office/mandates',headers={'Authorization':'Bearer '+other},json=body,timeout=20)
                assert r.status_code==404 and r.json().get('detail')=='OFFICE_SOURCE_UNAVAILABLE'
                denied=r.json()
                r=httpx.get(url+'/api/beni/office/mandates/'+request_id,headers={'Authorization':'Bearer '+other},params=query,timeout=20)
                assert r.status_code==404 and r.json()==denied
                r=httpx.post(url+'/api/beni/office/mandates',json=body,timeout=20)
                assert r.status_code==401
                if label=='A':
                    r=httpx.post(url+'/api/beni/office/mandates',headers=headers,json={**body,'source_id':row['second_job_id'],'matter_id':row['second_matter_id']},timeout=20)
                    assert r.status_code==404 and r.json()==denied
                revoke={'source_id':source,'matter_id':matter,'expected_revision':1}
                for _ in range(2):
                    r=httpx.post(url+'/api/beni/office/mandates/'+request_id+'/revoke',headers=headers,json=revoke,timeout=20)
                    assert r.status_code==200 and r.json()['revision']==2 and r.json()['active'] is False
                assert c.execute('SELECT count(*) FROM beni_processing_mandates').fetchone()[0]==before+1
                assert c.execute('SELECT id,status,attempts,claimed_at,next_retry_at FROM intake_jobs ORDER BY id').fetchall()==snapshot
                assert c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall()==credits
                assert c.execute('SELECT revision,operation FROM beni_processing_events WHERE mandate_id=%s ORDER BY revision',(expected,)).fetchall()==[(1,'issue'),(2,'revoke')]
                proof[label]={'issue':200,'replay_rows':1,'status_readback':True,'revoke_revision':2,'audit_events':2,
                              'cross_actor':404,'anonymous':401,'queue_changes':0,'credit_changes':0}
    finally:
        for p,log in children:
            if p.poll() is None:p.terminate()
            try:p.wait(timeout=15)
            except subprocess.TimeoutExpired:p.kill();p.wait(timeout=10)
            log.close()
    return {'criterion':'S02-05','outcome':'PASS','auth':'actual GoTrue login; existing get_current_user and PermissionService',
            'api':'full api:app, scoped control identity, no broad credentials or global background loops',
            'instances':proof,'cloud_configuration':'NOT_VERIFIED','cleanup':True}
