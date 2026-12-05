"""S04 real Auth/API/Storage/PG + independent processes. Google/model doubles."""
import base64
from contextlib import ExitStack
from email.message import EmailMessage
from datetime import datetime,timedelta,timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from uuid import uuid4
import httpx
from shared.mailbox_security import TokenCipher, TokenContext
from scripts.beni_office_lab.isolation_observer import content_observation,denied_observation,row_changes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from scripts.beni_office_lab.api_process import api
from scripts.beni_office_lab.ipc import readline
from scripts.beni_office_lab.model_witness import model_witness
from scripts.beni_office_lab.payload_qualification import original
from scripts.beni_office_lab.resource_service import jwt_key


def qualify(c, db, rows, sessions, anon, secret, admin_key):
    proof = {}; origin = 'http://api-gw:8000'; workers = []
    credits = c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall()
    def wait(check, name):
        deadline = time.monotonic()+45
        while not check():
            assert time.monotonic()<deadline, name
            time.sleep(.05)  # observe a named asynchronous barrier, never retry a business operation
    with TemporaryDirectory(prefix='s04-', dir='/tmp') as temp, ExitStack() as stack:
        temp = Path(temp); keys = {}; data = {}; urls = {}; configs = {}; witnesses = {}; controllers = {}; connection_ids = {}; privacy = {}; expiries = {}; plains = {}; wires = {}; api_foreign_bytes = {}
        for label, row in rows.items():
            expiries[label]=(datetime.now(timezone.utc)+timedelta(minutes=20)).isoformat()
            key = secrets.token_bytes(32); keys[label] = key
            token_key = secrets.token_bytes(32); cipher = TokenCipher({'s04': token_key}, 's04')
            cid = str(uuid4()); second = str(uuid4()); actor = row['actor_id']
            connection_ids[label]={cid,second}
            privacy[label]=[base64.urlsafe_b64encode(token_key).decode(),base64.urlsafe_b64encode(key).decode(),sessions[label]['access_token'],'synthetic-local-only','synthetic-refresh']
            for index,connection in enumerate((cid, second),1):
                envelope = cipher.encrypt(json.dumps({'access_token':'synthetic-local-only','refresh_token':'synthetic-refresh'}), TokenContext(actor,connection,'gmail','credentials'))
                c.execute("INSERT INTO beni_mailbox_connections(id,user_id,provider,account_id,mailbox,granted_scopes,selection,credential_envelope,token_expires_at,state,cursor) VALUES(%s,%s,'gmail',%s,%s,ARRAY['https://www.googleapis.com/auth/gmail.readonly'],%s::jsonb,%s,clock_timestamp()+interval '1 hour','ACTIVE',%s::jsonb)",
                    (connection, actor, label+str(index)+'@example.invalid', label+str(index)+'@example.invalid',json.dumps({'kind':'label','id':'Label-S04','allow_processing':False}), envelope,json.dumps({'history_id':'10','page_token':None})))
            plain, _, _ = original(label, key);plains[label]=plain;api_foreign_bytes[label]=0; mail = EmailMessage();mail['From']='synthetic@example.invalid';mail['To']='synthetic-target@example.invalid';mail.set_content('Synthetic fixture only')
            mail.add_attachment(plain, maintype='image', subtype='png', filename='synthetic.png');raw = mail.as_bytes()
            manifest = {}; fixtures = {}; names = ['event1','event2','invalid'] if label=='A' else ['event1']
            for name in names:
                ref = str(uuid4()); occurrence = label+name
                entry = dict(actor_id=actor,matter_id=row['matter_id'],connection_id=cid,selection_id='Label-S04',occurrence_id=occurrence,
                    raw_sha256=hashlib.sha256(b'NOT MIME' if name=='invalid' else raw).hexdigest(),content_sha256=hashlib.sha256(plain).hexdigest(),mime_type='image/png',classification='SYNTHETIC')
                manifest[ref]=entry;fixtures[name]={'ref':ref,'entry':entry}
            if label=='A':
                for name,changes in [('conflict',{'raw_sha256':'f'*64}),('wrong_matter',{'matter_id':row['second_matter_id']}),('restricted',{'actor_id':rows['A']['member_id'],'matter_id':row['second_matter_id']}),('second',{'connection_id':second,'occurrence_id':'Asecond'})]:
                    ref=str(uuid4());entry={**fixtures['event1']['entry'],**changes};manifest[ref]=entry;fixtures[name]={'ref':ref,'entry':entry}
            counter=temp/(label+'-counter.json');counter.write_text(json.dumps({'history':0,'raw':0,'unexpected':0}))
            wire={'messages':{label+name:base64.urlsafe_b64encode(b'NOT MIME' if name=='invalid' else raw).decode() for name in names},'counter':str(counter),
                  'hold_received':label=='A','committed':str(temp/(label+'-committed'))}
            path=temp/(label+'-wire.json');path.write_text(json.dumps(wire));path.chmod(0o600)
            model,calls,settings=stack.enter_context(model_witness());witnesses[label]=(model,calls)
            extra={'R13_CI_LAB':'1','S04_PRIVATE_FIXTURE':str(path),'VINDEX_BENI_OFFICE_MAILBOX_ENABLED':'1',
                'VINDEX_BENI_OFFICE_MAILBOX_SYNTHETIC_SOURCES':json.dumps(manifest),
                'VINDEX_BENI_OFFICE_MAILBOX_TOKEN_KEYS_JSON':json.dumps({'s04':base64.urlsafe_b64encode(token_key).decode()}),
                'VINDEX_BENI_OFFICE_MAILBOX_TOKEN_ACTIVE_KEY_ID':'s04'}
            configs[label]=(extra,path,counter);data[label]=fixtures
            controllers[label]=[]
            urls[label]=stack.enter_context(api(temp,row,origin,anon,secret,key,{},model,extra_env=extra,expires_at=expiries[label],entry='scripts.beni_office_lab.s04_api_entry:app',process_holder=controllers[label],privacy_markers=privacy[label]))
        def request(label, method, path, actor=None, body=None, params=None):
            r=httpx.request(method, urls[label]+path, headers={'Authorization':'Bearer '+sessions[actor or label]['access_token']},json=body,params=params,timeout=25)
            other='B' if label=='A' else 'A'
            markers=[plains[other],b'271828' if label=='A' else b'314159']+([wires[other]] if other in wires else [])
            observed=content_observation(r.content,markers);api_foreign_bytes[label]+=observed['foreign_content_bytes']
            assert observed['foreign_content_bytes']==0,'S04_FOREIGN_API_CONTENT'
            return r
        def grant(label,name):
            r=request(label,'POST','/api/beni/office/mailboxes/references/'+data[label][name]['ref']+'/authorize')
            assert r.status_code==200, 'S04_GRANT_HTTP_'+str(r.status_code)
            data[label][name]['id']=r.json()['id'];return r.json()
        for label,row in rows.items():
            r=request(label,'GET','/api/beni/office/mailboxes',params={'matter_id':row['matter_id']})
            assert r.status_code==200,'S04_CONNECTIONS_HTTP_'+str(r.status_code)
            assert {v['id'] for v in r.json()['connections']}==connection_ids[label],'S04_OWNER_CONNECTIONS'
            assert all(not v['content_processing_allowed'] for v in r.json()['connections'])
        before=c.execute('SELECT count(*) FROM intake_jobs').fetchone()[0]
        denied=request('A','POST','/api/beni/office/mailboxes/references/'+data['A']['restricted']['ref']+'/authorize',actor='member')
        assert denied.status_code==404 and before==c.execute('SELECT count(*) FROM intake_jobs').fetchone()[0]
        assert json.loads(configs['A'][2].read_text())['raw']==0
        proof['ordinary_auth_restricted_matter_before_content']='PASS'
        first=grant('A','event1');assert grant('A','event1')==first
        wait(lambda:c.execute('SELECT ingested_at IS NOT NULL FROM beni_office_mailbox_grants WHERE id=%s',(first['id'],)).fetchone()[0],'S04_COMMIT_BARRIER')
        wait(lambda:(temp/'A-committed').exists(),'S04_RESPONSE_NOT_HELD')
        state=c.execute('SELECT status,admitted_revision FROM intake_jobs j JOIN beni_processing_sources s ON s.id=j.id WHERE j.id=%s',(first['id'],)).fetchone()
        assert state==('received',1),'S04_NOT_AT_ATOMIC_ADMISSION'
        # Kill the actual controller process while the completed DB result is
        # deliberately withheld from its ingress caller, then start a fresh one.
        # Locate only our context-owned child via the explicit holder below.
        proof['db_commit_before_confirmation']='PASS'
        conflict=request('A','POST','/api/beni/office/mailboxes/references/'+data['A']['conflict']['ref']+'/authorize')
        assert conflict.status_code==409,'S04_REPLAY_CONFLICT_NOT_VISIBLE'
        wrong=request('A','POST','/api/beni/office/mailboxes/references/'+data['A']['wrong_matter']['ref']+'/authorize')
        assert wrong.status_code==409,'S04_EVENT_MOVED_TO_OTHER_MATTER'
        assert str(c.execute('SELECT matter_id FROM beni_office_mailbox_grants WHERE id=%s',(first['id'],)).fetchone()[0])==rows['A']['matter_id']
        # Reset the wire barrier, restart a genuinely new API process. The old
        # controller is terminated by the owned API context before replacement.
        extra,path,counter=configs['A'];wire=json.loads(path.read_text());wire['hold_received']=False;path.write_text(json.dumps(wire))
        before_calls=json.loads(counter.read_text())
        controllers['A'][0].kill();controllers['A'][0].wait(timeout=10)
        fresh=stack.enter_context(api(temp,rows['A'],origin,anon,secret,keys['A'],{},witnesses['A'][0],expires_at=expiries['A'],extra_env=extra,entry='scripts.beni_office_lab.s04_api_entry:app',privacy_markers=privacy['A']))
        urls['A']=fresh
        r=request('A','GET','/api/beni/office/mailboxes/'+first['id'],params={'matter_id':rows['A']['matter_id']})
        assert r.status_code==200 and r.json()['ingested']
        assert grant('A','event1')==first
        assert json.loads(counter.read_text())==before_calls,'S04_RESTART_REDOWNLOADED'
        proof['fresh_process_durable_readback_no_new_google_call']='PASS'
        second=grant('A','event2');foreign=grant('B','event1')
        for label,g in [('A',second),('B',foreign)]:
            wait(lambda g=g:c.execute('SELECT ingested_at IS NOT NULL FROM beni_office_mailbox_grants WHERE id=%s',(g['id'],)).fetchone()[0],'S04_ADMISSION_NOT_COMPLETED')
        assert first['id']!=second['id']!=foreign['id']
        proof['archived_label_without_inbox_replay_new_delivery']='PASS'
        invalid=grant('A','invalid')
        wait(lambda:c.execute('SELECT last_issue FROM beni_office_mailbox_grants WHERE id=%s',(invalid['id'],)).fetchone()[0]=='input_invalid','S04_INVALID_INPUT_NOT_VISIBLE')
        bad=request('A','GET','/api/beni/office/sources/'+invalid['id']+'/result',params={'matter_id':rows['A']['matter_id']})
        assert bad.status_code==200 and not bad.json()['ready_for_review'] and bad.json()['document'] is None
        assert c.execute('SELECT admitted_mandate_id IS NULL FROM beni_processing_sources WHERE id=%s',(invalid['id'],)).fetchone()[0]
        proof['invalid_attachment_visible_no_processing']='PASS'

        def worker(label):
            row=rows[label];cfg={'url':origin,'anon':anon,'token':jwt_key(secret,row['worker']['role']),'instance_id':row['instance_id'],'office_id':row['office_id'],
                'field_key':base64.urlsafe_b64encode(keys[label]).decode(),'barrier':'positive','expected_excerpt':'P 1234/2026','complete':True,
                'model_base':witnesses[label][0],'mailbox_enabled':True}
            path=temp/(str(uuid4())+'.json');path.write_text(json.dumps(cfg));path.chmod(0o600)
            log=open(temp/(str(uuid4())+'.log'),'w+')
            env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','TIKTOKEN_CACHE_DIR') if k in os.environ}
            p=subprocess.Popen([sys.executable,'-u','-m','scripts.beni_office_lab.payload_probe',str(path)],env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,text=True);workers.append((p,log))
            assert json.loads(readline(p,60))=={'ready':True};p.stdin.write('{"tick":true}\n');p.stdin.flush()
            result=json.loads(readline(p,90));p.wait(timeout=10)
            assert p.returncode==0 and result['outcome']=='STAGE_OBSERVED','S04_WORKER_RESULT'
            seen=result['seen'];assert seen['decrypted']==seen['ocr_completed']==1 and seen['expected_excerpt']
            proof.setdefault('worker_stages',[]).append({'office':label,'decrypted':seen['decrypted'],'ocr_completed':seen['ocr_completed']})
        try:
            worker('A');worker('A');worker('B')
            for label,name in [('A','event1'),('A','event2'),('B','event1')]:
                f=data[label][name];r=request(label,'GET','/api/beni/office/sources/'+f['id']+'/result',params={'matter_id':rows[label]['matter_id']})
                assert r.status_code==200 and r.json()['ready_for_review'],'S04_USER_RESULT'
                v=r.json();assert str(c.execute('SELECT result_document_id FROM beni_processing_sources WHERE id=%s',(f['id'],)).fetchone()[0])==v['document']['id']
                assert c.execute('SELECT count(*) FROM intake_documents WHERE intake_job_id=%s',(f['id'],)).fetchone()[0]==1
                again=request(label,'GET','/api/beni/office/sources/'+f['id']+'/result',params={'matter_id':rows[label]['matter_id']});assert again.json()==v
            storage_proof={}
            for label in ('A','B'):
                source=data[label]['event1']['id'];path='beni-office/'+rows[label]['instance_id']+'/'+source
                headers={'apikey':anon,'Authorization':'Bearer '+jwt_key(secret,rows[label]['worker']['role'])}
                own=httpx.get(origin+'/storage/v1/object/intake-dokumenti/'+path,headers=headers,timeout=15)
                assert own.status_code==200,'S04_STORAGE_POSITIVE'
                wire=own.content;decoded=base64.urlsafe_b64decode(wire+b'==')
                assert AESGCM(keys[label]).decrypt(decoded[:12],decoded[12:],None)==plains[label]
                wires[label]=wire
                other='B' if label=='A' else 'A'
                cross=httpx.get(origin+'/storage/v1/object/intake-dokumenti/'+path,headers={
                    'apikey':anon,'Authorization':'Bearer '+jwt_key(secret,rows[other]['worker']['role'])},timeout=15)
                storage_proof[label]=denied_observation(cross.status_code,cross.content,[wire,plains[label],b'314159' if label=='A' else b'271828'])
                model_bytes=json.dumps(witnesses[label][1]).encode()
                own_marker=b'314159' if label=='A' else b'271828';foreign_marker=b'271828' if label=='A' else b'314159'
                assert own_marker in model_bytes and content_observation(model_bytes,[foreign_marker])['foreign_content_bytes']==0,'S04_MODEL_MARKER_ISOLATION'
            proof['storage_denials_measured']=storage_proof
            before_jobs=c.execute('SELECT id,to_jsonb(j) FROM intake_jobs j WHERE kancelarija_id=%s ORDER BY id',(rows['A']['office_id'],)).fetchall()
            denied=request('B','GET','/api/beni/office/sources/'+first['id']+'/result',params={'matter_id':rows['A']['matter_id']})
            assert denied.status_code==404,'S04_FOREIGN_RESULT'
            changes=row_changes(before_jobs,c.execute('SELECT id,to_jsonb(j) FROM intake_jobs j WHERE kancelarija_id=%s ORDER BY id',(rows['A']['office_id'],)).fetchall())
            assert changes==0,'S04_FOREIGN_JOB_CHANGED'
            proof['api_foreign_marker_bytes']=api_foreign_bytes
            proof['foreign_job_changes']=changes
            proof['foreign_job_measurement_scope']='all synthetic office A jobs; serialized B denial window after both offices completed'
            proof['attachment_storage_aes_ocr_existing_worker_three_user_results']='PASS'
            expected=json.loads((Path(__file__).with_name('s04_manifest.json')).read_text())
            actual={}
            for name, expectation in expected['accepted'].items():
                label,event=name.split('/')
                source=data[label][event]['id']
                state=c.execute('SELECT j.status,s.matter_id,s.instance_id,count(d.id) FROM intake_jobs j JOIN beni_processing_sources s ON s.id=j.id LEFT JOIN intake_documents d ON d.intake_job_id=j.id WHERE j.id=%s GROUP BY j.status,s.matter_id,s.instance_id',(source,)).fetchone()
                assert state[0]==expectation['state'] and state[3]==expectation['results']
                assert str(state[1])==rows[label]['matter_id'] and str(state[2])==rows[label]['instance_id']
                provenance=c.execute('SELECT connection_id,occurrence_id,raw_sha256,content_sha256,selection_id FROM beni_office_mailbox_grants WHERE id=%s',(source,)).fetchone()
                entry=data[label][event]['entry']
                assert tuple(map(str,provenance))==tuple(entry[k] for k in ('connection_id','occurrence_id','raw_sha256','content_sha256','selection_id'))
                actual[name]={'source_id':source,'state':state[0],'results':state[3]}
            assert len({v['source_id'] for v in actual.values()})==4 and sum(v['results'] for v in actual.values())==3
            from shared.office_mailbox import source_id
            no_grant=source_id(rows['A']['instance_id'],data['A']['second']['entry']['connection_id'],'Asecond')
            assert c.execute('SELECT count(*) FROM intake_jobs WHERE id=%s',(no_grant,)).fetchone()[0]==0
            proof['frozen_expected_reconciliation']=actual

            assert credits==c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall(),'S04_UNEXPECTED_DEBIT'
            proof['additional_purchase_or_debit']=0
            proof['local_model_requests']={label:len(w[1]) for label,w in witnesses.items()}
            from scripts.beni_office_lab.s04_ui_qualification import qualify as qualify_ui
            did=c.execute('SELECT result_document_id FROM beni_processing_sources WHERE id=%s',(first['id'],)).fetchone()[0]
            proof['browser']=qualify_ui(c,rows,{'data':{'source_id':first['id']}},lambda _: (None,None,None,None,did),
                {k:v[1] for k,v in witnesses.items()}, {'sessions':sessions,'anon':anon,'admin_key':admin_key,'urls':urls})
            revoked=request('A','POST','/api/beni/office/mailboxes/'+first['id']+'/revoke',body={'matter_id':rows['A']['matter_id'],'expected_revision':1})
            assert revoked.status_code==200 and not revoked.json()['active'] and revoked.json()['result_available']
            path='beni-office/'+rows['A']['instance_id']+'/'+first['id']
            denied=httpx.get(origin+'/storage/v1/object/intake-dokumenti/'+path,headers={'apikey':anon,'Authorization':'Bearer '+jwt_key(secret,rows['A']['worker']['role'])},timeout=15)
            proof['processing_revoke_storage']=denied_observation(denied.status_code,denied.content,[wires['A'],plains['A'],b'314159'])
            preserved=request('A','GET','/api/beni/office/sources/'+first['id']+'/result',params={'matter_id':rows['A']['matter_id']})
            assert preserved.status_code==200 and preserved.json()['ready_for_review']
            google_counts={label:json.loads(cfg[2].read_text()) for label,cfg in configs.items()}
            assert google_counts=={'A':{'history':3,'raw':3,'unexpected':0},'B':{'history':1,'raw':1,'unexpected':0}},'S04_UNEXPECTED_GOOGLE_TRANSPORT_ATTEMPT'
            proof['google_wire_double_requests']=google_counts
            proof['real_google']='NOT_RUN'
            return {'criterion':'S04_REAL_BACKEND','outcome':'PASS','proof':proof,'scope':'isolated synthetic only; Google/model are explicit doubles'}
        finally:
            for p,log in workers:
                if p.poll() is None:p.kill()
                p.wait(timeout=10);log.seek(0);logged=log.read();log.close()
                assert all(marker not in logged for markers in privacy.values() for marker in markers),'S04_WORKER_PRIVATE_MARKER_LOGGED'
