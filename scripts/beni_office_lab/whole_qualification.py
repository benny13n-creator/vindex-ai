"""Normal user API -> durable receipt/mandate -> real scoped worker -> readback.

Only local measured model transport is a double. Auth/DB/Storage/AES/OCR and
the application/worker are real. No browser, email, finalize or legal approval.
"""
import base64
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
import httpx
from scripts.beni_office_lab.isolation_observer import content_observation,row_changes
from scripts.beni_office_lab.api_process import api
from scripts.beni_office_lab.content_proxy import witness
from scripts.beni_office_lab.model_witness import model_witness
from scripts.beni_office_lab.payload_qualification import original
from scripts.beni_office_lab.ipc import readline
from scripts.beni_office_lab.resource_service import jwt_key


def qualify(c,db,rows,sessions,anon,secret,admin_key,*,s03=False):
    children=[];keys={label:secrets.token_bytes(32) for label in rows};proof={};fixtures={};manifests={label:{} for label in rows}
    credits=c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall()
    profiles=c.execute('SELECT id FROM profiles ORDER BY id').fetchall()
    def fixture(label,name,matter=None):
        row=rows[label];plain,wire,excerpt=original(label,keys[label]);ref=str(uuid4())
        data={'source_id':str(uuid4()),'event_id':str(uuid4()),'actor_id':row.get('member_id',row['actor_id']),
            'matter_id':matter or row['matter_id'],'content_sha256':hashlib.sha256(plain).hexdigest(),
            'storage_path':'beni-office/'+row['instance_id']+'/'+str(uuid4()),'classification':'SYNTHETIC','mime_type':'image/png'}
        # Original is in private synthetic Storage before receipt; the user
        # gives only an opaque server reference, no body/policy/tenant data.
        r=httpx.post('http://api-gw:8000/storage/v1/object/intake-dokumenti/'+data['storage_path'],
            headers={'apikey':admin_key,'Authorization':'Bearer '+admin_key,'Content-Type':'application/octet-stream'},content=wire,timeout=15)
        assert r.status_code in (200,201),'WHOLE_ORIGINAL_UPLOAD'
        manifests[label][ref]=data;fixtures[label+'/'+name]={'ref':ref,'data':data,'wire_bytes':len(wire),'excerpt':excerpt,'plain':plain,'wire':wire}
    for label in rows:
        for name in ('positive','new_delivery'):fixture(label,name)
    for name in ('revoke','unavailable'):fixture('A',name)
    fixture('A','excluded',rows['A']['second_matter_id'])
    if s03:
        for row in rows.values():c.execute("UPDATE predmeti SET naziv='TEST-01' WHERE id=%s",(row['matter_id'],))
        c.execute("UPDATE predmeti SET naziv='TEST-02' WHERE id=%s",(rows['A']['second_matter_id'],))
        for name in ('commit_lost','finish_lost','partial','claim_crash','terminal','rollback','transient','exhausted','provider_unknown','late_before','late_after','revoke_inflight','commit_crash','crash_before_content','partial_edited'):fixture('A',name)
    if s03:
        for kind in ('alias','conflict'):
            f=fixtures['A/positive'];ref=str(uuid4());data=dict(f['data'])
            if kind=='conflict':data['content_sha256']='f'*64
            manifests['A'][ref]=data;fixtures['A/'+kind]={**f,'ref':ref,'data':data}
    assert fixtures['A/positive']['data']['content_sha256']==fixtures['A/new_delivery']['data']['content_sha256']
    assert fixtures['A/positive']['data']['event_id']!=fixtures['A/new_delivery']['data']['event_id']
    try:
        with TemporaryDirectory(prefix='s02-whole-',dir='/tmp') as temp,ExitStack() as stack:
            gates={label:{} for label in rows}
            origins={};counters={};models={};received={};settings={};urls={};observed={label:{'foreign_job_changes':0,'api_foreign_bytes':0,'decrypt_foreign_bytes':0,'ocr_foreign_bytes':0,'receipt_replay_duplicates':0,'restart_resends':0} for label in rows};completed={label:set() for label in rows}
            def foreign_markers(label):
                other='B' if label=='A' else 'A'
                return [fixtures[other+'/positive']['plain'],*[f['wire'] for k,f in fixtures.items() if k.startswith(other+'/')],('271828' if label=='A' else '314159').encode()]
            def job_state(label):
                return c.execute('SELECT id,to_jsonb(j) FROM intake_jobs j WHERE kancelarija_id=%s ORDER BY id',(rows[label]['office_id'],)).fetchall()
            def job_count(label):
                return c.execute('SELECT count(*) FROM intake_jobs WHERE kancelarija_id=%s',(rows[label]['office_id'],)).fetchone()[0]
            def unchanged_other(label,before):
                changes=row_changes(before,job_state('B' if label=='A' else 'A'));observed[label]['foreign_job_changes']+=changes
                assert changes==0,'FOREIGN_JOB_CHANGED'
            for label,row in rows.items():
                origins[label],counters[label],_=stack.enter_context(witness(foreign_markers=foreign_markers(label),response_gate=gates[label]))
                models[label],received[label],settings[label]=stack.enter_context(model_witness())
                urls[label]=stack.enter_context(api(temp,row,origins[label],anon,secret,keys[label],manifests[label],models[label]))
            def request(label,method,path,body=None,user=None,params=None):
                actor=user or ('member' if label=='A' else 'B')
                r=httpx.request(method,urls[label]+path,headers={'Authorization':'Bearer '+sessions[actor]['access_token']},json=body,params=params,timeout=25)
                measured=content_observation(r.content,foreign_markers(label))
                observed[label]['api_foreign_bytes']+=measured['foreign_content_bytes']
                assert not measured['foreign_content_bytes'],'FOREIGN_API_CONTENT'
                return r
            def read(label,f,user=None):
                return request(label,'GET','/api/beni/office/sources/'+f['data']['source_id']+'/result',user=user,params={'matter_id':f['data']['matter_id']})
            def receive(label,name):
                f=fixtures[label+'/'+name];path='/api/beni/office/sources/'+f['ref']+'/receive'
                for index in range(2):
                    before=job_count(label)
                    r=request(label,'POST',path);assert r.status_code==200,'WHOLE_RECEIVE_HTTP_'+str(r.status_code)
                    assert r.json()['source_id']==f['data']['source_id']
                    delta=job_count(label)-before
                    assert delta==(1 if index==0 else 0),'RECEIPT_CREATED_UNEXPECTED_JOB_COUNT'
                    if index:observed[label]['receipt_replay_duplicates']+=delta
                rid=str(uuid4());body={k:f['data'][k] for k in ('source_id','matter_id')}
                r=request(label,'POST','/api/beni/office/mandates',{**body,'request_id':rid})
                assert r.status_code==200 and r.json()['revision']==1,'WHOLE_ISSUE_HTTP_'+str(r.status_code)
                f['request_id']=rid;f['mandate']=r.json();f['body']={**body,'expected_revision':1}
                return f
            def prepare(label,f):
                for _ in range(2):
                    r=request(label,'POST','/api/beni/office/mandates/'+f['request_id']+'/prepare',f['body'])
                    assert r.status_code==200 and r.json()['accepted'],'WHOLE_PREPARE_HTTP_'+str(r.status_code)
            def worker(label,loop=False,**overrides):
                row=rows[label];cfg={'url':origins[label],'anon':anon,'token':jwt_key(secret,row['worker']['role']),
                    'instance_id':row['instance_id'],'office_id':row['office_id'],'field_key':base64.urlsafe_b64encode(keys[label]).decode(),
                    'barrier':'positive','expected_excerpt':'P 1234/2026','complete':True,'model_base':models[label],
                    'foreign_markers':[base64.b64encode(m).decode() for m in foreign_markers(label)],
                    'foreign_text_marker':'271828' if label=='A' else '314159',
                    **({'run_loop':True,'observe_ticks':True} if loop else {}),**overrides}
                path=Path(temp)/(str(uuid4())+'.json');path.write_text(json.dumps(cfg));path.chmod(0o600)
                log=open(Path(temp)/(str(uuid4())+'.log'),'w+')
                env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','TIKTOKEN_CACHE_DIR') if k in os.environ}
                p=subprocess.Popen([sys.executable,'-u','-m','scripts.beni_office_lab.payload_probe',str(path)],env=env,
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,text=True)
                children.append((p,log));assert json.loads(readline(p,60))=={'ready':True};return p
            def done(p):
                result=json.loads(readline(p,90));p.wait(timeout=15)
                if result.get('outcome')=='ERROR':print('S02_PROBE_FAILURE '+json.dumps(result),flush=True)
                assert p.returncode==0 and result['outcome']=='STAGE_OBSERVED','WHOLE_WORKER_FAILED'
                return result
            def restarted_without_resend(label):
                before=len(received[label]);fresh=worker(label,True)
                assert json.loads(readline(fresh,15))=={'tick_finished':False};fresh.kill();fresh.wait(timeout=10)
                delta=len(received[label])-before;observed[label]['restart_resends']+=delta
                assert delta==0,'RESTART_SENT_PROVIDER_REQUEST'
            def success(label,f):
                r=read(label,f);assert r.status_code==200,'WHOLE_RESULT_HTTP_'+str(r.status_code)
                value=r.json();assert value['state']=='awaiting_review' and value['ready_for_review']
                assert value['source_id']==f['data']['source_id'] and value['matter_id']==f['data']['matter_id'] and value['document']['ocr_used']
                assert any(e['entity_type']=='case_number' and '1234/2026' in e['value'] for e in value['entities'])
                assert sorted(r['reason'] for r in value['reviews'])==['classification_uncertain','ocr_failed']
                assert r.headers.get('cache-control')=='no-store'
                again=read(label,f);assert again.status_code==200 and again.json()==value
                did=c.execute('SELECT result_document_id FROM beni_processing_sources WHERE id=%s',(f['data']['source_id'],)).fetchone()[0]
                assert str(did)==value['document']['id']
                assert c.execute('SELECT count(*) FROM intake_documents WHERE intake_job_id=%s',(f['data']['source_id'],)).fetchone()[0]==1
                assert c.execute('SELECT count(*) FROM intake_processing_outcomes WHERE intake_job_id=%s',(f['data']['source_id'],)).fetchone()[0]==1
                completed[label].add(f['data']['source_id'])
                return value
            if s03:
                from scripts.beni_office_lab.s03_qualification import exercise
                return exercise(c,db,rows,fixtures,manifests,request,read,receive,prepare,worker,done,success,received,settings,gates,ui_context={'sessions':sessions,'anon':anon,'admin_key':admin_key,'urls':urls})
            # No receipt, read or processor activity for the restricted member.
            excluded=fixtures['A/excluded'];before=counters['A']()
            r=request('A','POST','/api/beni/office/sources/'+excluded['ref']+'/receive')
            after=counters['A']()
            assert r.status_code==404,'EXCLUDED_MEMBER_HTTP'
            assert {k:v for k,v in after.items() if k!='response_bytes'}=={k:v for k,v in before.items() if k!='response_bytes'},'EXCLUDED_MEMBER_CONTENT_ACTIVITY'
            assert after['response_bytes']>=before['response_bytes'],'HTTP_OBSERVER_REGRESSED'
            assert c.execute('SELECT count(*) FROM intake_jobs WHERE id=%s',(excluded['data']['source_id'],)).fetchone()[0]==0
            active={label:receive(label,'positive') for label in rows}
            for label,f in active.items():
                assert read(label,f).json()['ready_for_review'] is False
                assert c.execute('SELECT admitted_mandate_id FROM beni_processing_sources WHERE id=%s',(f['data']['source_id'],)).fetchone()[0] is None
                prepare(label,f)
            # Both live real workers are ready before either command starts.
            workers={label:worker(label) for label in rows};assert all(p.poll() is None for p in workers.values())
            for p in workers.values():p.stdin.write('{"tick":true}\n');p.stdin.flush()
            # Join BOTH independent processes before any supposedly serial
            # foreign-row snapshot. Sending both ticks above stays concurrent.
            results={label:done(p) for label,p in workers.items()}
            assert all(p.poll()==0 for p in workers.values()),'FOREIGN_SNAPSHOT_BEFORE_ALL_WORKERS_JOINED'
            for label,result in results.items():
                assert result['jobs_processed']==1 and result['seen']['expected_excerpt']
                value=success(label,active[label]);proof[label]={'positive_results':c.execute('SELECT count(*) FROM intake_documents WHERE intake_job_id=%s',(active[label]['data']['source_id'],)).fetchone()[0],
                    'positive_model_requests':len(received[label]),'ocr_excerpt':bool(result['seen']['expected_excerpt']),'saved_result_readback':bool(value['document'])}
                assert len(received[label])==2 and counters[label]() ['object_reads']==1
                before_foreign=job_state('B' if label=='A' else 'A')
                observed[label]['decrypt_foreign_bytes']+=result['seen']['decrypt_foreign_bytes']
                observed[label]['ocr_foreign_bytes']+=result['seen']['ocr_foreign_bytes']
                foreign=read(label,active['B' if label=='A' else 'A'])
                assert foreign.status_code==404 and foreign.json().get('detail')=='OFFICE_SOURCE_UNAVAILABLE'
                foreign_user=read(label,active[label],user='B' if label=='A' else 'A');assert foreign_user.status_code==404
                unchanged_other(label,before_foreign)
            baseline_b=job_state('B')
            # Same event is replayed; no new work/result after periodic restart.
            for label,f in active.items():
                before=job_count(label)
                r=request(label,'POST','/api/beni/office/sources/'+f['ref']+'/receive');assert r.status_code==200 and r.json()['source_id']==f['data']['source_id']
                delta=job_count(label)-before;observed[label]['receipt_replay_duplicates']+=delta
                assert delta==0,'REPLAY_CREATED_DUPLICATE_JOB'
                restarted_without_resend(label)
                assert len(received[label])==2 and success(label,f)['document']
            # Same bytes with a NEW delivery are a new source/job. Run A's
            # second delivery while B's durable rows must remain identical.
            second=receive('A','new_delivery');prepare('A',second);p=worker('A');p.stdin.write('{"tick":true}\n');p.stdin.flush();done(p);success('A',second)
            unchanged_other('A',baseline_b)
            # Commit revocation through the ordinary user API during a real
            # accepted local model request; nothing after the response publishes.
            f=receive('A','revoke');prepare('A',f);settings['A']['mode']='blocked'
            p=worker('A');p.stdin.write('{"tick":true}\n');p.stdin.flush();assert settings['A']['accepted'].wait(timeout=30)
            r=request('A','POST','/api/beni/office/mandates/'+f['request_id']+'/revoke',f['body']);assert r.status_code==200 and r.json()['revision']==2 and r.json()['active'] is False
            settings['A']['release'].set();done(p)
            v=read('A',f).json();assert v['state']=='failed' and not v['ready_for_review'] and v['document'] is None
            assert c.execute('SELECT count(*) FROM intake_documents WHERE intake_job_id=%s',(f['data']['source_id'],)).fetchone()[0]==0
            # A's unavailable processor does not prevent B's next real job.
            settings['A']['mode']='unavailable';f=receive('A','unavailable');prepare('A',f)
            bf=receive('B','new_delivery');prepare('B',bf)
            pa=worker('A');pb=worker('B')
            for p in (pa,pb):p.stdin.write('{"tick":true}\n');p.stdin.flush()
            done(pa);done(pb);success('B',bf)
            v=read('A',f).json();assert v['state']=='failed' and v['stop_reason']=='OFFICE_PROVIDER_OUTCOME_UNKNOWN' and not v['ready_for_review']
            assert len(received['A'])==6 and len(received['B'])==4
            # Repeated periodic restart has no resends, and current membership
            # withdrawal hides already-saved content without resolving the job.
            for label in rows:
                restarted_without_resend(label)
            c.execute("UPDATE kancelarija_clanovi SET status='odbijen' WHERE user_id=%s",(rows['A']['member_id'],))
            assert read('A',active['A']).status_code==404
            assert read('B',active['B']).status_code==200
            c.execute("UPDATE kancelarija_clanovi SET status='aktivan' WHERE user_id=%s",(rows['A']['member_id'],))
            for label,requests in received.items():
                own='314159' if label=='A' else '271828';other='271828' if label=='A' else '314159'
                assert all(own in r['body']['messages'][1]['content'] and other not in r['body']['messages'][1]['content'] for r in requests)
                model_bytes=sum(content_observation(json.dumps(r['body'],ensure_ascii=False).encode(),foreign_markers(label))['foreign_content_bytes'] for r in requests)
                storage=counters[label]();assert not storage['foreign_content_bytes'] and not model_bytes
                proof[label].update(total_model_requests=len(requests),object_reads=storage['object_reads'],
                    foreign_content_bytes=storage['foreign_content_bytes']+observed[label]['api_foreign_bytes']+model_bytes+observed[label]['decrypt_foreign_bytes']+observed[label]['ocr_foreign_bytes'],
                    foreign_job_changes=observed[label]['foreign_job_changes'],boundaries={**observed[label],'http_response_bytes':storage['response_bytes'],'http_foreign_marker_hits':storage['foreign_marker_hits'],'http_foreign_bytes':storage['foreign_content_bytes'],'model_foreign_bytes':model_bytes},
                    successful_new_deliveries=len(completed[label]),receipt_replay_duplicates=observed[label]['receipt_replay_duplicates'],restart_resends=observed[label]['restart_resends'])
                assert len(completed[label])==2 and observed[label]['receipt_replay_duplicates']==0 and observed[label]['restart_resends']==0
            assert c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall()==credits
            assert c.execute('SELECT id FROM profiles ORDER BY id').fetchall()==profiles
    finally:
        c.execute("UPDATE kancelarija_clanovi SET status='aktivan' WHERE user_id=%s",(rows['A']['member_id'],))
        for p,log in children:
            if p.poll() is None:p.kill()
            p.wait(timeout=10);log.seek(0);text=log.read();log.close()
            assert not any(marker in text for marker in ('SINTETICKI TEST','314159','271828','P 1234/2026','LEAK_SENTINEL_PRIVATE_MODEL_OUTPUT')),'WHOLE_WORKER_CONTENT_LOG'
    return {'criterion':'S02-11','outcome':'PASS','instances':proof,'auth':'real GoTrue + normal Vindex auth/permission/profile/credit path',
        'result':'actual encrypted original -> Storage/AES/Tesseract -> local model -> fenced saved entities/review/outcome -> user API',
        'restricted_member':404,'revocation_during_accepted_call':'failed, no publication','destination_outage':'A stopped, B completed',
        'credits_changed':row_changes(credits,c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall()),'profiles_created':len(set(c.execute('SELECT id FROM profiles ORDER BY id').fetchall())-set(profiles)),
        'foreign_snapshot_barrier':'both positive worker IPC results received and both processes exited before snapshots',
        'measurement_scope':'observed HTTP bytes/known original+OCR markers, worker decrypt/OCR positive samples, model witness bodies; foreign job snapshots around denied reads and A-only second delivery, not attribution during concurrent legitimate A/B mutations; no general network-egress claim','cloud_configuration':'NOT_VERIFIED','legal_quality':'NOT_CLAIMED','cleanup':True}
