"""S02-05 real user login -> full Vindex API -> scoped RPC -> PG readback."""
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
import socket
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from uuid import uuid4,uuid5,UUID
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread,Event
from contextlib import contextmanager
import httpx
from scripts.beni_office_lab.resource_service import jwt_key


@contextmanager
def lost_response_proxy(target):
    """Actual HTTP response lost AFTER the upstream handler committed."""
    committed=Event()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            size=int(self.headers.get('Content-Length','0'))
            if self.path!='/api/beni/office/mandates' or not 0<size<8192:
                self.send_error(400);return
            body=self.rfile.read(size)
            r=httpx.post(target+self.path,headers={'Authorization':self.headers.get('Authorization',''),
                'Content-Type':'application/json'},content=body,timeout=20)
            if r.status_code==200:committed.set()
            self.close_connection=True
            self.connection.shutdown(socket.SHUT_RDWR)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    try:yield 'http://127.0.0.1:'+str(server.server_port),committed
    finally:server.shutdown();server.server_close();thread.join(timeout=5)


def qualify(c,rows,sessions,anon,secret):
    base='http://api-gw:8000'
    # Existing synthetic accounts/profiles, never an auth or permission double.
    for session in sessions.values():
        uid=session['user']['id']
        c.execute("INSERT INTO profiles(id,subscription_type) VALUES(%s,'enterprise') ON CONFLICT(id) DO UPDATE SET subscription_type='enterprise'",(uid,))
    children=[];proof={};field_keys=set()
    try:
        with TemporaryDirectory(prefix='s02-api-',dir='/tmp') as temp:
            for label in ('B','A'):
                row=rows[label]
                with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
                env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','TIKTOKEN_CACHE_DIR') if k in os.environ}
                actor_key='member' if label=='A' else 'B'
                receipt_reference=str(uuid4())
                receipt={'source_id':str(uuid4()),'event_id':str(uuid4()),
                    'actor_id':sessions[actor_key]['user']['id'],'matter_id':row['matter_id'],
                    'content_sha256':'0'*64,'classification':'SYNTHETIC',
                    'storage_path':'beni-office/'+row['instance_id']+'/'+str(uuid4())}
                field_key=secrets.token_hex(32);assert field_key not in field_keys;field_keys.add(field_key)
                env.update(SUPABASE_URL=base,SUPABASE_ANON_KEY=anon,FOUNDER_EMAILS='not-a-test-user@example.invalid',
                    FIELD_ENCRYPTION_KEY=field_key,
                    OPENAI_API_KEY='ci-disabled',PINECONE_API_KEY='ci-disabled',PINECONE_HOST='http://127.0.0.1:9',
                    VINDEX_BENI_OFFICE_ENABLED='1',VINDEX_BENI_OFFICE_KIND='control',
                    VINDEX_BENI_OFFICE_INSTANCE_ID=row['instance_id'],VINDEX_BENI_OFFICE_ID=row['office_id'],
                    VINDEX_BENI_OFFICE_TOKEN=jwt_key(secret,row['control']['role']),
                    VINDEX_BENI_OFFICE_POLICY_JSON=json.dumps({'operations':['source_metadata','source_bytes','ocr'],
                        'destinations':{op:'http://127.0.0.1:20001/'+op for op in ['source_metadata','source_bytes','ocr']},
                        'expires_at':(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat()}),
                    VINDEX_BENI_OFFICE_SYNTHETIC_SOURCES=json.dumps({receipt_reference:receipt}),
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
                        frames=[];types=[]
                        for line in lines:
                            match=re.fullmatch(r'\s*File "(/app/[a-zA-Z0-9_./-]+\.py)", line ([0-9]+), in ([a-zA-Z0-9_<>]+)',line)
                            if match:frames.append({'file':match[1][5:],'line':int(match[2]),'function':match[3]})
                            match=re.match(r'^([A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception|Denied)):',line)
                            if match:types.append(match[1])
                        print('S02_API_START_FAILURE '+json.dumps({'exit':p.returncode,'safe_codes':safe[-2:],'frames':frames[-12:],'exception_types':types[-3:],
                            'mentioned_configuration_names':{name:any(name in line for line in lines) for name in ['FIELD_ENCRYPTION_KEY','SUPABASE_SERVICE_KEY','SUPABASE_JWT_SECRET','OPENAI_API_KEY']}}),flush=True)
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
                stale=httpx.post(url+'/api/beni/office/mandates/'+request_id+'/revoke',headers=headers,
                    json={**revoke,'expected_revision':2},timeout=10)
                assert stale.status_code==409 and stale.json().get('detail')=='OFFICE_REVISION_CONFLICT'
                assert c.execute('SELECT revision,active FROM beni_processing_mandates WHERE id=%s',(expected,)).fetchone()==(1,True)
                for _ in range(2):
                    r=httpx.post(url+'/api/beni/office/mandates/'+request_id+'/revoke',headers=headers,json=revoke,timeout=20)
                    assert r.status_code==200 and r.json()['revision']==2 and r.json()['active'] is False
                lost_id=str(uuid4())
                with lost_response_proxy(url) as (proxy,committed):
                    try:httpx.post(proxy+'/api/beni/office/mandates',headers=headers,json={**body,'request_id':lost_id},timeout=25)
                    except httpx.RemoteProtocolError:pass
                    else:raise AssertionError('RESPONSE_WAS_NOT_LOST')
                    assert committed.wait(timeout=2),'UPSTREAM_NOT_COMMITTED'
                # Do NOT issue again. Resolve only through the status contract.
                r=httpx.get(url+'/api/beni/office/mandates/'+lost_id,headers=headers,params=query,timeout=20)
                assert r.status_code==200 and r.json()['revision']==1 and r.json()['active']
                assert c.execute('SELECT count(*) FROM beni_processing_mandates').fetchone()[0]==before+2
                assert c.execute('SELECT id,status,attempts,claimed_at,next_retry_at FROM intake_jobs ORDER BY id').fetchall()==snapshot
                assert c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall()==credits
                assert c.execute('SELECT revision,operation FROM beni_processing_events WHERE mandate_id=%s ORDER BY revision',(expected,)).fetchall()==[(1,'issue'),(2,'revoke')]
                # Separate explicit receipt and preparation. The client
                # sends an opaque approved fixture reference, never content,
                # classification, destination or office identity.
                receive_url=url+'/api/beni/office/sources/'+receipt_reference+'/receive'
                denied_receive=httpx.post(receive_url,headers={'Authorization':'Bearer '+other},timeout=20)
                assert denied_receive.status_code==404
                for _ in range(2):
                    got=httpx.post(receive_url,headers=headers,timeout=20)
                    assert got.status_code==200 and got.json()=={'source_id':receipt['source_id'],'state':'received'}
                queue_request=str(uuid4())
                queue_body={'request_id':queue_request,'source_id':receipt['source_id'],'matter_id':receipt['matter_id']}
                got=httpx.post(url+'/api/beni/office/mandates',headers=headers,json=queue_body,timeout=20)
                assert got.status_code==200
                queue_mandate=got.json()
                worker_headers={'apikey':anon,'Authorization':'Bearer '+jwt_key(secret,row['worker']['role'])}
                got=httpx.post(base+'/rest/v1/rpc/beni_office_queue',headers=worker_headers,
                    json={'action':'claim','a':{'lease_seconds':300}},timeout=15)
                assert got.status_code==200 and got.json() is None,'ISSUE_TRIGGERED_PROCESSING'
                prepare_body={'source_id':receipt['source_id'],'matter_id':receipt['matter_id'],'expected_revision':1}
                for _ in range(2):
                    got=httpx.post(url+'/api/beni/office/mandates/'+queue_request+'/prepare',headers=headers,json=prepare_body,timeout=20)
                    assert got.status_code==200 and got.json()['accepted'] is True,'PREPARE_HTTP_'+str(got.status_code)
                assert c.execute('SELECT count(*) FROM intake_jobs WHERE id=%s',(receipt['source_id'],)).fetchone()[0]==1
                row['queue_input']={'source_id':receipt['source_id'],'actor_id':receipt['actor_id'],'mandate':queue_mandate,'data':receipt}
                proof[label]={'issue':200,'replay_rows':1,'status_readback':True,'revoke_revision':2,'audit_events':2,
                              'lost_http_response_after_commit':'STATUS_READBACK_NO_REISSUE',
                              'cross_actor':404,'anonymous':401,'queue_changes_during_issue':0,'credit_changes':0,
                              'explicit_queue_receipt_rows':1,'receive_replay':True,'issue_only_claim':None,'explicit_prepare_replay':True}
    finally:
        for p,log in children:
            if p.poll() is None:p.terminate()
            try:p.wait(timeout=15)
            except subprocess.TimeoutExpired:p.kill();p.wait(timeout=10)
            log.seek(0)
            import re
            safe=[]
            for line in log.read().splitlines():
                match=re.search(r'OFFICE_CONTROL_FAILURE type=([A-Za-z_0-9]+) code=([A-Z0-9]{1,12})$',line)
                if match:safe.append({'type':match[1],'code':match[2]})
            if safe:print('S02_API_CONTROL_DIAGNOSTIC '+json.dumps(safe[-4:]),flush=True)
            log.close()
    return {'criterion':'S02-05','outcome':'PASS','auth':'actual GoTrue login; existing get_current_user and PermissionService',
            'api':'full api:app, scoped control identity, no broad credentials or global background loops',
            'instances':proof,'distinct_instance_encryption_keys':len(field_keys),
            'cloud_configuration':'NOT_VERIFIED','cleanup':True}
