"""S04 real intake result -> recovered notice -> normal authenticated read.

Uses actual GoTrue/SQL/PostgREST/Vindex. Only Apple transport is a double.
No Google, model or paid operation is made by this S05 phase.
"""
import base64
from contextlib import ExitStack
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import time
from uuid import uuid4
import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding,PrivateFormat,PublicFormat,NoEncryption
from scripts.beni_office_lab.api_process import api
from scripts.beni_office_lab.isolation_observer import row_changes


def qualify(c,db,rows,sessions,anon,secret,admin_key):
    before_jobs=c.execute('SELECT id,to_jsonb(j) FROM intake_jobs j ORDER BY id').fetchall()
    credits=c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall()
    saved={}
    # Freeze the previously proven S04 saved identities before starting S05.
    for label,row in rows.items():
        found=c.execute("SELECT s.id,s.result_document_id FROM beni_processing_sources s JOIN intake_jobs j ON j.id=s.id WHERE s.instance_id=%s AND j.status='awaiting_review' AND s.result_document_id IS NOT NULL ORDER BY s.id LIMIT 1",(row['instance_id'],)).fetchone()
        assert found,'S05_MISSING_S04_RESULT_'+label
        saved[label]={'source':str(found[0]),'document':str(found[1])}
    with TemporaryDirectory(prefix='s05-service-',dir='/tmp') as temp,ExitStack() as stack:
        temp=Path(temp);urls={};counters={};extra_configs={}
        key=ec.generate_private_key(ec.SECP256R1())
        private=base64.urlsafe_b64encode(key.private_bytes(Encoding.DER,PrivateFormat.PKCS8,NoEncryption())).decode()
        public=base64.urlsafe_b64encode(key.public_key().public_bytes(Encoding.X962,PublicFormat.UncompressedPoint)).decode().rstrip('=')
        for label,row in rows.items():
            counter=temp/(label+'-push-count.json');counter.write_text(json.dumps({'calls':0,'notice_ids':[]}));counter.chmod(0o600);counters[label]=counter
            extra={'R13_CI_LAB':'1','VINDEX_BENI_OFFICE_NOTICES_ENABLED':'1','VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED':'1',
                'VINDEX_BENI_OFFICE_NOTICE_SCAN_SECONDS':'5','VAPID_PRIVATE_KEY':private,'VAPID_PUBLIC_KEY':public,
                'VAPID_CLAIMS_EMAIL':'synthetic@example.invalid','S05_PRIVATE_COUNTER':str(counter)}
            extra_configs[label]=extra
            urls[label]=stack.enter_context(api(temp,row,'http://api-gw:8000',anon,secret,secrets.token_bytes(32),{},'http://127.0.0.1:9',
                extra_env=extra,entry='scripts.beni_office_lab.s05_api_entry:app',privacy_markers=('SINTETICKI TEST','LEAK_SENTINEL_PRIVATE_MODEL_OUTPUT')))
        def request(label,method,path,*,user=None,body=None,params=None):
            return httpx.request(method,urls[label]+path,headers={'Authorization':'Bearer '+sessions[user or label]['access_token']},json=body,params=params,timeout=30)
        notices={};deadline=time.monotonic()+25
        for label,row in rows.items():
            while True:
                found=c.execute("SELECT id FROM beni_office_notices WHERE instance_id=%s AND source_id=%s AND reason='ready_for_review'",(row['instance_id'],saved[label]['source'])).fetchall()
                if found:break
                assert time.monotonic()<deadline,'S05_AUTOMATIC_RECONCILE_MISSING'
                time.sleep(.1)  # Observer readiness only; never replay a write.
            assert len(found)==1;notices[label]=str(found[0][0])
            reply=request(label,'GET','/api/beni/office/notices/'+notices[label])
            assert reply.status_code==200,'S05_NORMAL_RESOLVE_HTTP_'+str(reply.status_code)
            assert reply.headers['cache-control']=='no-store'
            value=reply.json();assert value['result']['ready_for_review']
            assert value['result']['source_id']==saved[label]['source'] and value['result']['document']['id']==saved[label]['document']
            repeated=request(label,'GET','/api/beni/office/notices/'+notices[label])
            assert repeated.status_code==200 and repeated.json()['result']==value['result']
        assert request('A','GET','/api/beni/office/notices/'+notices['B']).status_code==404
        assert request('A','GET','/api/beni/office/notices/'+notices['A'],user='B').status_code==404
        body={'matter_id':rows['A']['matter_id'],'request_id':str(uuid4()),'consent':True,'subscription':{
            'endpoint':'https://web.push.apple.com/S05-SYNTHETIC-'+str(uuid4()),'p256dh':public,'auth':base64.urlsafe_b64encode(secrets.token_bytes(16)).decode().rstrip('=')}}
        path='/api/beni/office/notices/devices'
        enroll=request('A','POST',path,body=body);assert enroll.status_code==200,'S05_ENROLL_HTTP_'+str(enroll.status_code)
        device=enroll.json();assert device['active'] and device['revision']==1
        replay=request('A','POST',path,body=body);assert replay.status_code==200 and replay.json()==device
        readback=request('A','GET',path+'/requests/'+body['request_id'],params={'matter_id':rows['A']['matter_id']})
        assert readback.status_code==200 and readback.json()==device
        # Wait for the autonomous dispatcher on this specific persisted notice.
        deadline=time.monotonic()+45
        while True:
            state=c.execute("SELECT d.state FROM beni_office_notice_deliveries d WHERE d.notice_id=%s AND d.device_id=%s",(notices['A'],device['id'])).fetchone()
            if state and state[0]=='accepted':break
            assert time.monotonic()<deadline,'S05_DELIVERY_NOT_ACCEPTED'
            time.sleep(.1)  # Read-only observer of controlled local transport.
        witness=json.loads(counters['A'].read_text());assert witness['notice_ids'].count(notices['A'])==1
        revoked=request('A','POST',path+'/'+device['id']+'/revoke',body={})
        assert revoked.status_code==200 and revoked.json()['active'] is False
        replay=request('A','POST',path,body=body);assert replay.status_code==200 and replay.json()['active'] is False
        proof={'automatic_reconcile':True,'normal_authenticated_resolve':True,'same_saved_document':True,'foreign_read':404,
            'device_enroll_replay_readback':True,'revoked_request_not_reactivated':True,'local_push_transport_calls':witness['calls'],
            'target_notice_local_sends':witness['notice_ids'].count(notices['A']),'real_push':'NOT_RUN','physical_phone':'NOT_RUN'}
        from scripts.beni_office_lab.s04_ui_qualification import qualify as qualify_ui
        print('S05_PHASE_RESULT '+json.dumps({'criterion':'S05_AUTH_DELIVERY_PREFIX','outcome':'PASS','proof':proof}),flush=True)
        proof['browser']=qualify_ui(c,rows,{'data':{'source_id':saved['A']['source']}},lambda _:(None,None,None,None,saved['A']['document']),{},
            {'sessions':sessions,'anon':anon,'admin_key':admin_key,'urls':urls},notice_id=notices['A'])
        # Current access withdrawal hides already-saved notice content.
        c.execute('UPDATE predmeti SET brisanje_zapoceto=clock_timestamp() WHERE id=%s',(rows['A']['matter_id'],))
        try:
            denied=request('A','GET','/api/beni/office/notices/'+notices['A'])
            assert denied.status_code==404 and set(denied.json())=={'detail'}
            proof['source_tombstone']='404_NO_CONTENT'
        finally:c.execute('UPDATE predmeti SET brisanje_zapoceto=NULL WHERE id=%s',(rows['A']['matter_id'],))
        proof['job_changes']=row_changes(before_jobs,c.execute('SELECT id,to_jsonb(j) FROM intake_jobs j ORDER BY id').fetchall())
        proof['credit_changes']=row_changes(credits,c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall())
        assert proof['job_changes']==proof['credit_changes']==0
        print('S05_PHASE_RESULT '+json.dumps({'criterion':'S05_REAL_BACKEND','outcome':'PASS','proof':proof}),flush=True)
        return {'criterion':'S05_REAL_BACKEND','outcome':'PASS','proof':proof,'scope':'real isolated Auth/PG/API; explicit Apple double, not device delivery'}
