"""Actual user Auth/API expiry-conflict-revoke-new-issue, no provider work."""
import hashlib
import json
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from uuid import uuid4
import httpx
from scripts.beni_office_lab.api_process import api
from scripts.beni_office_lab.content_proxy import witness
from scripts.beni_office_lab.model_witness import model_witness
from scripts.beni_office_lab.control_qualification import lost_response_proxy


def qualify(c,rows,sessions,anon,secret):
    assert os.environ['R13_CI_LAB']=='1','ISOLATED_LAB_ONLY'
    row=rows['A'];actor=sessions['member']['user']['id'];reference=str(uuid4());source=str(uuid4())
    entry={'source_id':source,'event_id':str(uuid4()),'actor_id':actor,'matter_id':row['matter_id'],
        'content_sha256':hashlib.sha256(b'SYNTHETIC EXPIRY FIXTURE').hexdigest(),
        'storage_path':'beni-office/'+row['instance_id']+'/'+str(uuid4()),'classification':'SYNTHETIC','mime_type':'text/plain'}
    with TemporaryDirectory(prefix='s02-expiry-',dir='/tmp') as temp,witness() as (origin,counters,_),model_witness() as (model,received,_):
        key=secrets.token_bytes(32)
        expiry=c.execute("SELECT clock_timestamp()+interval '20 seconds'").fetchone()[0]
        with api(temp,row,origin,anon,secret,key,{reference:entry},model,expires_at=expiry.isoformat()) as url:
            headers={'Authorization':'Bearer '+sessions['member']['access_token']};root=url+'/api/beni/office/mandates'
            def post(path,body):return httpx.post(root+path,headers=headers,json=body,timeout=25)
            def status(request_id):return httpx.get(root+'/'+request_id,headers=headers,params={'source_id':source,'matter_id':row['matter_id']},timeout=25)
            got=httpx.post(url+'/api/beni/office/sources/'+reference+'/receive',headers=headers,timeout=25)
            assert got.status_code==200,'EXPIRY_RECEIVE'
            jobs=c.execute('SELECT id,to_jsonb(j) FROM intake_jobs j WHERE id=%s',(source,)).fetchall()
            credits=c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall()
            first_request=str(uuid4());body={'request_id':first_request,'source_id':source,'matter_id':row['matter_id']}
            first=post('',body);assert first.status_code==200,'EXPIRY_FIRST_ISSUE'
            old=first.json();assert old['revision']==1 and old['active']
            # Existing exact DB-clock barrier. No UPDATE/grant/clock rewrite.
            c.execute('SELECT pg_sleep_until(%s)',(expiry,))
            expired=status(first_request);assert expired.status_code==200
            assert c.execute('SELECT revision,active,expires_at<clock_timestamp() FROM beni_processing_mandates WHERE id=%s',(old['id'],)).fetchone()==(1,True,True)
            before=expired.json()
        # The former controller policy has also expired. A NEW legitimate
        # request needs a fresh server policy, not an invalid old config.
        with api(temp,row,origin,anon,secret,key,{reference:entry},model) as url:
            root=url+'/api/beni/office/mandates'
            new_request=str(uuid4());new_body={**body,'request_id':new_request}
            blocked=post('',new_body)
            print('S02_PHASE_RESULT '+json.dumps({'criterion':'S02_EXPIRY_API_OBSERVATION','phase':'new_issue_after_expiry','http':blocked.status_code,
                'old_revision':before['revision'],'old_active_flag':before['active'],'expired_in_db':True,'provider_calls':len(received)}),flush=True)
            assert blocked.status_code==409 and blocked.json().get('detail')=='OFFICE_ACTIVE_MANDATE_REQUIRES_REVOKE','EXPIRED_ACTIVE_MANDATE_NOT_CONTROLLED_CONFLICT'
            assert status(new_request).status_code==404,'EXPIRY_CONFLICT_CREATED_ROW'
            assert c.execute('SELECT count(*) FROM beni_processing_mandates WHERE instance_id=%s AND source_id=%s',(row['instance_id'],source)).fetchone()[0]==1
            assert status(first_request).json()==before,'EXPIRY_CONFLICT_CHANGED_OLD_ROW'
            assert c.execute('SELECT revision,operation FROM beni_processing_events WHERE mandate_id=%s ORDER BY revision',(old['id'],)).fetchall()==[(1,'issue')]
            replay=post('',body);assert replay.status_code==409 and status(first_request).json()==before,'EXPIRED_REPLAY_RENEWED_MANDATE'
            revoke={'source_id':source,'matter_id':row['matter_id'],'expected_revision':1}
            for _ in range(2):
                r=post('/'+first_request+'/revoke',revoke);assert r.status_code==200 and r.json()['revision']==2 and not r.json()['active']
            # New issuance is explicit AFTER explicit revoke, never automatic renewal.
            with lost_response_proxy(url) as (proxy,committed):
                try:httpx.post(proxy+'/api/beni/office/mandates',headers=headers,json=new_body,timeout=25)
                except httpx.RemoteProtocolError:pass
                else:raise AssertionError('EXPIRY_RESPONSE_NOT_LOST')
                assert committed.wait(2),'EXPIRY_NEW_ISSUE_NOT_COMMITTED'
            current=status(new_request);assert current.status_code==200 and current.json()['revision']==1 and current.json()['active']
            new_replay=post('',new_body);assert new_replay.status_code==200 and new_replay.json()==current.json(),'EXPIRY_NEW_REPLAY_CHANGED_ROW'
            revoked_replay=post('',body);assert revoked_replay.status_code==409
            old_status=status(first_request);assert old_status.status_code==200 and old_status.json()['active'] is False and old_status.json()['revision']==2 and old_status.json()['expires_at']==before['expires_at']
            assert c.execute('SELECT count(*) FROM beni_processing_mandates WHERE instance_id=%s AND source_id=%s',(row['instance_id'],source)).fetchone()[0]==2
            assert c.execute('SELECT revision,operation FROM beni_processing_events WHERE mandate_id=%s ORDER BY revision',(old['id'],)).fetchall()==[(1,'issue'),(2,'revoke')]
            assert c.execute('SELECT revision,operation FROM beni_processing_events WHERE mandate_id=%s ORDER BY revision',(current.json()['id'],)).fetchall()==[(1,'issue')]
            assert c.execute('SELECT id,to_jsonb(j) FROM intake_jobs j WHERE id=%s',(source,)).fetchall()==jobs
            assert c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall()==credits
            assert len(received)==0 and counters()['object_reads']==0,'EXPIRY_TRIGGERED_CONTENT_OR_PROVIDER'
    return {'criterion':'S02_EXPIRY_API','outcome':'PASS','auth':'actual GoTrue/session/profile/credits/PermissionService; full API',
        'expiry_fixture':'actual API issuance with bounded20s server policy; exact DB pg_sleep_until barrier; fresh controller policy for new legitimate request, no UPDATE/grant/retry',
        'after_expiry':409,'explicit_revoke_revision':2,'new_explicit_issue_revision':1,'logical_mandate_rows':2,
        'lost_response':'ordinary user status readback before explicit replay','revoked_row_reactivated':False,
        'old_history':'issue+revoke preserved','provider_calls':len(received),'object_reads':counters()['object_reads'],'cleanup':True}
