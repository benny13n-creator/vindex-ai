"""Real isolated Auth/PG/PostgREST/Storage/AES/parsers/OCR/worker/HTTP.

Only the model transport is an explicit loopback double. No legal quality claim.
"""
import base64
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from uuid import uuid4
import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from scripts.beni_office_lab.api_process import api
from scripts.beni_office_lab.resource_service import jwt_key
from scripts.beni_office_lab.model_witness import model_witness
from tests.s08_corpus import build, reconcile


def qualify(c, db, rows, sessions, anon, secret, admin_key, *, inventory_factory=None, timeout=180, crash_receipts=None):
    assert os.environ.get('R13_CI_LAB')=='1' and os.environ['SUPABASE_URL']=='http://api-gw:8000', 'S08_ASSERT_LINE_27'
    with TemporaryDirectory(prefix='s08-archive-',dir='/tmp') as folder, ExitStack() as stack:
        folder=Path(folder); inventory=(inventory_factory or build)(folder/'corpus')
        # Frozen before the first receive/mandate/model call; no app-derived truth.
        identities={x['event']:{'source_id':str(uuid4()),'event_id':str(uuid4()),'ref':str(uuid4())}
                    for x in inventory['events']}
        frozen=json.dumps({'inventory':inventory,'identities':identities},sort_keys=True).encode()
        (folder/'frozen-office-expectations.json').write_bytes(frozen)
        keys={label:secrets.token_bytes(32) for label in rows}
        manifests={label:{} for label in rows}; metadata={}
        for event in inventory['events']:
            row=rows[event['office']]; identity=identities[event['event']]
            item={'source_id':identity['source_id'],'event_id':identity['event_id'],
                'actor_id':row['actor_id'],'matter_id':row['matter_id'],
                'content_sha256':event['raw_sha256'],'storage_path':'beni-office/'+row['instance_id']+'/'+identity['source_id'],
                'classification':'SYNTHETIC','mime_type':event['mime'],'original_filename':event['file']}
            if event.get('ocr_language'):item['ocr_language']=event['ocr_language']
            metadata[event['event']]=item
            # Unsupported MIME is deliberately offered to the normal manifest validator.
            if event['expect']=='rejected':continue
            manifests[event['office']][identity['ref']]=item
            nonce=secrets.token_bytes(12)
            wire=base64.urlsafe_b64encode(nonce+AESGCM(keys[event['office']]).encrypt(nonce,Path(event['path']).read_bytes(),None))
            response=httpx.post('http://api-gw:8000/storage/v1/object/intake-dokumenti/'+item['storage_path'],
                headers={'apikey':admin_key,'Authorization':'Bearer '+admin_key,'Content-Type':'application/octet-stream'},content=wire,timeout=15)
            assert response.status_code in (200,201),'S08_FIXTURE_STORAGE_SETUP'
        conflict_ref=str(uuid4()); excluded_ref=str(uuid4()); language_ref=str(uuid4())
        manifests['A'][language_ref]={**metadata['A/E1'],'ocr_language':'srp+eng'}
        manifests['A'][conflict_ref]={**metadata['A/E1'],'content_sha256':'0'*64}
        manifests['A'][excluded_ref]={**metadata['A/E1'],'source_id':str(uuid4()),'event_id':str(uuid4()),
            'actor_id':rows['A']['member_id'],'matter_id':rows['A']['second_matter_id']}
        from routers.office_mandates import RegisteredSyntheticSource
        from pydantic import ValidationError
        try:RegisteredSyntheticSource.model_validate(metadata['A/E9'])
        except ValidationError:pass
        else:raise AssertionError('S08_UNSUPPORTED_ACCEPTED')
        endpoint,calls,settings=stack.enter_context(model_witness())
        urls={}; webs={}; headers={label:{'Authorization':'Bearer '+sessions[label]['access_token']} for label in rows}
        common={'R13_CI_LAB':'1','VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED':'1'}
        controls={}; rate_denials=0; rate_offset=0
        clock_path=folder/'rate-clock';clock_path.write_text('0')
        rate_env={'S09_LAB_RATE_CLOCK':str(clock_path)} if inventory_factory else {}
        def effects():
            return c.execute('SELECT (SELECT count(*) FROM intake_jobs),(SELECT count(*) FROM intake_documents),(SELECT count(*) FROM beni_processing_mandates)').fetchone()
        def request(method,url,**kwargs):
            nonlocal rate_denials,rate_offset
            before=effects() if inventory_factory else None
            response=httpx.request(method,url,**kwargs)
            if response.status_code==429 and inventory_factory:
                assert effects()==before,'S09_THROTTLE_MADE_A_BUSINESS_WRITE'
                rate_denials+=1;rate_offset+=3601
                pending=folder/'rate-clock-next';pending.write_text(str(rate_offset));pending.replace(clock_path)
                # A definite pre-handler refusal is safe to retry after its
                # unchanged window expires. Never retry an unknown DB outcome.
                response=httpx.request(method,url,**kwargs)
                assert response.status_code!=429,'S09_RATE_WINDOW_DID_NOT_EXPIRE'
            return response
        def control(label):
            # A large frozen test manifest is passed through an owned file, not
            # a Linux exec environment string. Production entry/config is unchanged.
            manifest_path=folder/('sources-'+label+'.json')
            manifest_path.write_text(json.dumps(manifests[label]))
            holders=[]
            url=stack.enter_context(api(folder,rows[label],'http://api-gw:8000',anon,secret,keys[label],{},endpoint,
                extra_env={**common,**rate_env,'S09_LAB_SOURCE_MANIFEST':str(manifest_path)},
                entry='tests.s09_control_entry:app',process_holder=holders))
            controls[label]=holders[0]
            return url
        for label,row in rows.items():
            urls[label]=control(label)
            webs[label]=stack.enter_context(api(folder,row,'http://api-gw:8000',anon,secret,keys[label],{},endpoint,
                extra_env={**common,**rate_env,'VINDEX_BENI_OFFICE_ENABLED':'0','SUPABASE_SERVICE_KEY':admin_key},entry='tests.s09_web_entry:app' if inventory_factory else 'tests.s06_reply_web_entry:app'))
        accepted=[]
        def admit(event):
            label=event['office']; row=rows[label]; ident=identities[event['event']]; url=urls[label]; h=headers[label]
            receive=request('POST',url+'/api/beni/office/sources/'+ident['ref']+'/receive',headers=h,timeout=20)
            assert receive.status_code==200,'S08_RECEIVE_'+event['event'].replace('/','_')+'_'+str(receive.status_code)
            assert receive.json()['source_id']==ident['source_id'], 'S08_ASSERT_LINE_72'
            rid=str(uuid4());body={'source_id':ident['source_id'],'matter_id':row['matter_id']}
            issued=request('POST',url+'/api/beni/office/mandates',headers=h,json={**body,'request_id':rid},timeout=20)
            assert issued.status_code==200,'S08_ISSUE_'+event['event'].replace('/','_')+'_'+str(issued.status_code)
            prepared=request('POST',url+'/api/beni/office/mandates/'+rid+'/prepare',headers=h,json={**body,'expected_revision':1},timeout=20)
            assert prepared.status_code==200,'S08_PREPARE_'+event['event'].replace('/','_')
            accepted.append(ident['source_id'])
            return label,row,ident,h
        for physical_index,event in enumerate(inventory['events'],1):
            if event.get('defer_until_A_running'):continue
            if event['expect']=='rejected':
                label=event['office']
                rejected=request('POST',webs[label]+'/api/smart-intake/documents',headers=headers[label],
                    data={'receipt_ids':str(uuid4())},files=[('files',(event['file'],Path(event['path']).read_bytes(),event['mime']))],timeout=20)
                assert rejected.status_code==202 and not rejected.json()['rezultati'][0]['ok'],'S09_INVALID_INPUT_NOT_REJECTED'
                continue
            label,row,ident,h=admit(event)
            if crash_receipts and len(accepted)==crash_receipts:
                import psycopg
                with psycopg.connect(**db,autocommit=True) as observer:
                    visible=observer.execute('SELECT count(*),count(*) FILTER (WHERE status IN (\'completed\',\'awaiting_review\')) FROM intake_jobs WHERE id=ANY(%s::uuid[])',(accepted,)).fetchone()
                assert visible==(crash_receipts,0),'S09_RECEIPT_CHECKPOINT_NOT_DURABLE'
                previous_pid=controls[label].pid
                controls[label].kill();controls[label].wait(timeout=10)
                urls[label]=control(label)
                assert controls[label].pid!=previous_pid,'S09_RECEIVER_NOT_RESTARTED'
                readback=request('GET',urls[label]+'/api/beni/office/sources/'+ident['source_id']+'/result',headers=h,params={'matter_id':row['matter_id']},timeout=20)
                assert readback.status_code==200 and not readback.json()['ready_for_review'],'S09_RESTART_RECEIPT_READ'
                print('S09_PHASE_RESULT '+json.dumps({'criterion':'S09_DURABLE_185','outcome':'PASS','durable_accepted_receipts':visible[0],
                    'completed_at_barrier':visible[1],'physical_inputs_seen':physical_index,'receiver_killed':True,'fresh_process_readback':True,'scope':'Office admission/prepare; no browser, processing not started'}),flush=True)
        # The replay uses the same server-side event, not the bytes as a business key.
        ident=identities['A/E1']; url=urls['A'];h=headers['A']
        repeat=request('POST',url+'/api/beni/office/sources/'+ident['ref']+'/receive',headers=h,timeout=20)
        assert repeat.status_code==200 and repeat.json()['source_id']==ident['source_id'], 'S08_ASSERT_LINE_82'
        before_jobs=c.execute('SELECT count(*) FROM intake_jobs').fetchone()[0]
        before_calls=len(calls)
        conflict=request('POST',url+'/api/beni/office/sources/'+conflict_ref+'/receive',headers=h,timeout=20)
        assert conflict.status_code==409,'S08_CONFLICT_NOT_VISIBLE_'+str(conflict.status_code)
        language_conflict=request('POST',url+'/api/beni/office/sources/'+language_ref+'/receive',headers=h,timeout=20)
        assert language_conflict.status_code==409,'S08_OCR_POLICY_REPLAY_CONFLICT_NOT_REJECTED'
        denied=request('POST',url+'/api/beni/office/sources/'+excluded_ref+'/receive',
            headers={'Authorization':'Bearer '+sessions['member']['access_token']},timeout=20)
        assert denied.status_code in (403,404),'S08_RESTRICTED_MATTER_ACCEPTED'
        assert len(calls)==before_calls and c.execute('SELECT count(*) FROM intake_jobs').fetchone()[0]==before_jobs, 'S08_ASSERT_LINE_90'
        processes=[]; fair_overlap=False; urgent_admitted_during_backlog=False
        maximum_ready=c.execute("SELECT count(*) FROM intake_jobs WHERE id=ANY(%s::uuid[]) AND status='received'",(accepted,)).fetchone()[0]
        processing_started=time.monotonic()
        a_sources={identities[e['event']]['source_id'] for e in inventory['events'] if e['office']=='A' and e['expect']!='rejected'}
        b_sources={identities[e['event']]['source_id'] for e in inventory['events'] if e['office']=='B' and e['expect']!='rejected'}
        try:
            for label,row in rows.items():
                env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','TIKTOKEN_CACHE_DIR') if k in os.environ}
                destinations={op:'http://api-gw:8000' for op in ('source_metadata','source_bytes','result_read','result_write')}
                destinations.update(decrypt='local:aes256gcm',ocr='local:tesseract',model=endpoint)
                from datetime import datetime,timedelta,timezone
                env.update(common,SUPABASE_URL='http://api-gw:8000',SUPABASE_ANON_KEY=anon,FOUNDER_EMAILS='none@example.invalid',
                    FIELD_ENCRYPTION_KEY=base64.urlsafe_b64encode(keys[label]).decode(),OPENAI_API_KEY='ci-disabled',OPENAI_BASE_URL=endpoint,
                    PYTHON_DOTENV_DISABLED='1',VINDEX_BENI_OFFICE_ENABLED='1',VINDEX_BENI_OFFICE_KIND='worker',
                    VINDEX_BENI_OFFICE_INSTANCE_ID=row['instance_id'],VINDEX_BENI_OFFICE_ID=row['office_id'],
                    VINDEX_BENI_OFFICE_TOKEN=jwt_key(secret,row['worker']['role']),
                    VINDEX_BENI_OFFICE_POLICY_JSON=json.dumps({'operations':list(destinations),'destinations':destinations,
                    'expires_at':(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat()}))
                log=(folder/('worker-'+label+'.log')).open('w+')
                p=subprocess.Popen([sys.executable,'-m','workers.office_intake'],env=env,stdout=log,stderr=log)
                processes.append((p,log))
                deferred=[e for e in inventory['events'] if e.get('defer_until_A_running')]
                if label=='A' and deferred:
                    barrier=time.monotonic()+45
                    while True:
                        current=c.execute('SELECT status FROM intake_jobs WHERE id=ANY(%s::uuid[])',(list(a_sources),)).fetchall()
                        started=any(state!='received' for (state,) in current)
                        waiting=sum(state not in ('completed','awaiting_review','failed') for (state,) in current)
                        if started and waiting:break
                        assert p.poll() is None and time.monotonic()<barrier,'S09_A_BACKLOG_NOT_RUNNING'
                        time.sleep(.1)
                    for urgent in deferred:admit(urgent)
                    urgent_admitted_during_backlog=True
            deadline=time.monotonic()+timeout
            while True:
                states=c.execute('SELECT id::text,status FROM intake_jobs WHERE id=ANY(%s::uuid[])',(accepted,)).fetchall()
                maximum_ready=max(maximum_ready,sum(state=='received' for _,state in states))
                if any(sid in b_sources and state in ('completed','awaiting_review') for sid,state in states) and any(sid in a_sources and state not in ('completed','awaiting_review','failed') for sid,state in states):
                    fair_overlap=True
                if len(states)==len(accepted) and all(s in ('completed','awaiting_review','failed') for _,s in states):break
                assert all(p.poll() is None for p,_ in processes) and time.monotonic()<deadline,'S08_WORKER_COMPLETION_MISSING'
                time.sleep(.2)  # readiness observation only, never retry a business action
        finally:
            for p,log in processes:
                if p.poll() is None:p.send_signal(signal.SIGTERM)
                try:p.wait(timeout=25)
                finally:
                    if p.poll() is None:p.kill();p.wait(timeout=5)
                    log.seek(0); logs=log.read();log.close()
                    assert not any(marker in logs for x in inventory['events'] for marker in x.get('markers',[])),'S08_CONTENT_LOGGED'
        observed=[]; result_ids=[]; byte_checks=0; page_checks=0
        for event in inventory['events']:
            if event['expect']=='rejected':observed.append({'event':event['event'],'state':'rejected'});continue
            label=event['office']; row=rows[label];source=identities[event['event']]['source_id'];h=headers[label]
            status=request('GET',urls[label]+'/api/beni/office/sources/'+source+'/result',headers=h,params={'matter_id':row['matter_id']},timeout=20)
            assert status.status_code==200,'S08_READBACK_'+event['event'].replace('/','_')
            wrong='B' if label=='A' else 'A'
            denied_read=request('GET',urls[wrong]+'/api/beni/office/sources/'+source+'/result',headers=headers[wrong],params={'matter_id':row['matter_id']},timeout=20)
            assert denied_read.status_code in (403,404),'S08_FOREIGN_RESULT_DISCLOSED'
            saved=status.json()
            independent=c.execute('SELECT j.status,d.id::text,d.source_provenance FROM intake_jobs j LEFT JOIN intake_documents d ON d.intake_job_id=j.id WHERE j.id=%s',(source,)).fetchall()
            assert len(independent)==1 and independent[0][0]==saved['state'],'S08_INDEPENDENT_RESULT'
            original=request('GET',webs[label]+'/api/smart-intake/jobs/'+source+'/original',headers=h,timeout=20)
            assert original.status_code==200 and hashlib.sha256(original.content).hexdigest()==event['raw_sha256'],'S08_ORIGINAL_HTTP'
            assert event['file'] in original.headers.get('content-disposition',''),'S08_ORIGINAL_FILENAME_LOST'
            byte_checks+=1
            wrong='B' if label=='A' else 'A'
            assert request('GET',webs[label]+'/api/smart-intake/jobs/'+source+'/original',headers=headers[wrong],timeout=20).status_code==404, 'S08_ASSERT_LINE_138'
            literal_match=None
            if event['expect']!='failed':
                doc=independent[0][1]; evidence=independent[0][2];result_ids.append(doc)
                assert saved['document']['id']==doc and saved['document']['source_provenance']==evidence, 'S08_ASSERT_LINE_141'
                assert evidence['source_id']==source and evidence['original_sha256']==event['raw_sha256'], 'S08_ASSERT_LINE_142'
                from shared.intake_worker import IntakeWorker
                from shared.ocr_language import selected
                with selected(event.get('ocr_language')):
                    text,unreadable,ocr,pages,confidence=IntakeWorker._extract_text(Path(event['path']))
                assert not unreadable and evidence['text_sha256']==hashlib.sha256(text.encode()).hexdigest(), 'S08_ASSERT_LINE_145'
                if event.get('expected_literal'):
                    literal_match=event['expected_literal'] in text
                    if not ocr:assert literal_match,'S09_DIGITAL_LITERAL_LOST_'+event['event']
                    elif not literal_match:assert saved['state']=='awaiting_review','S09_OCR_MISMATCH_FALSE_COMPLETE'
                if not all(marker in text for marker in event['markers']):
                    from uploaded_doc.extractor import _detect_ocr_lang
                    print('S08_PHASE_RESULT '+json.dumps({'criterion':'S08_GENERATED_MARKER_DIAGNOSTIC',
                        'file':event['file'],'ocr_language':_detect_ocr_lang(),
                        'generated_fixture_first_lines':[p.strip().splitlines()[0][:80] if p.strip() else '' for p in (pages or [text])]}),flush=True)
                for marker in event['markers']:assert marker in text,'S08_SOURCE_MARKER_MISSING_'+event['event'].replace('/','_')
                assert evidence.get('ocr_language')==(event.get('ocr_language') if ocr else None),'S08_ACTUAL_OCR_LANGUAGE_UNCONFIRMED'
                assert evidence['ocr_used']==ocr, 'S08_ASSERT_LINE_147'
                if pages:
                    assert [p['text_sha256'] for p in evidence['pages']]==[hashlib.sha256(p.encode()).hexdigest() for p in pages], 'S08_ASSERT_LINE_149'
                    for n,marker in enumerate(event['markers']):assert marker in pages[n], 'S08_ASSERT_LINE_150'
                if event.get('pages'):
                    assert len(evidence['pages'])==event['pages'] and evidence['unit']=='page', 'S08_ASSERT_LINE_152';page_checks+=1
                else:assert evidence['pages']==[] and evidence['unit'] in ('image','document'), 'S08_ASSERT_LINE_153'
                if event['file'] in ('scan.pdf','photo.png','photo.jpg'):assert evidence['ocr_used'] is True, 'S08_ASSERT_LINE_154'
                # Reopening neither generates nor rewrites a result.
                before=len(calls)
                again=request('GET',urls[label]+'/api/beni/office/sources/'+source+'/result',headers=h,params={'matter_id':row['matter_id']},timeout=20)
                assert again.json()==saved and len(calls)==before, 'S08_ASSERT_LINE_158'
            else:assert not saved['ready_for_review'] and saved['stop_reason'], 'S08_ASSERT_LINE_159'
            observed.append({'event':event['event'],'office':label,'matter':event['matter'],'raw_sha256':hashlib.sha256(original.content).hexdigest(),
                'job_id':source,'state':saved['state'],'source_event_id':identities[event['event']]['event_id'],
                'office_instance_id':row['instance_id'],'matter_id':row['matter_id'],
                'document_id':independent[0][1],'source_provenance':independent[0][2],'expected_source_literal_found':literal_match})
        successful=sum(e['expect'] not in ('failed','rejected') for e in inventory['events'])
        assert reconcile(inventory,observed) and len(set(result_ids))==successful, 'S08_ASSERT_LINE_162'
        assert len(calls)>0 and all(x['path']=='/v1/chat/completions' for x in calls), 'S08_ASSERT_LINE_163'
        result={'criterion':'S08_REAL_ARCHIVE' if inventory_factory is None else 'S09_SCOPED_ARCHIVE_SUPPLEMENT','outcome':'PASS',
            'inputs':len(inventory['events']),'accepted':len(accepted),'review_results':successful,
            'failed':sum(e['expect']=='failed' for e in inventory['events']),'rejected':sum(e['expect']=='rejected' for e in inventory['events']),
            'ocr_policy_replay_conflict_denied':True,'replay_same_source':True,'conflict_preserved_original':True,'restricted_matter_new_jobs':0,'original_http_checks':byte_checks,'physical_page_checks':page_checks,'separate_result_ids':len(set(result_ids)),
            'local_model_requests':len(calls),'external_provider_calls':0,'new_spend':0,'ocr':'actual local Tesseract; language quality not qualified',
            'roles':'real GoTrue reader; per-office scoped controller and worker; setup/observer separate',
            'production_activation':False}
        if inventory_factory:
            result['effects']=observed
            result['pre_application_manifest_sha256']=hashlib.sha256(frozen).hexdigest()
            result['ocr_literal_mismatches_retained_for_review']=sum(o.get('expected_source_literal_found') is False for o in observed)
            result['rate_window_clock']='LAB double for limits MemoryStorage/api user-window only; Auth/JWT/DB/provider clocks unchanged'
            result['rate_429_denials_observed']=rate_denials
            result['simulated_rate_wait_seconds']=rate_offset
            result['production_throughput']='NOT_MEASURED'
            stages=c.execute('SELECT id::text,extract(epoch FROM (claimed_at-created_at)),extract(epoch FROM (completed_at-claimed_at)),attempts FROM intake_jobs WHERE id=ANY(%s::uuid[])',(accepted,)).fetchall()
            result['stage_measurements']=[{'job_id':sid,'observed_queue_seconds':float(wait) if wait is not None else None,
                'observed_processing_seconds':float(work) if work is not None else None,'persisted_attempts':attempts} for sid,wait,work,attempts in stages]
            result['maximum_observed_ready_queue']=maximum_ready
            result['processing_and_readback_wall_seconds']=time.monotonic()-processing_started
            result['source_bytes']=sum(e['byte_count'] for e in inventory['events'])
            result['physical_pdf_pages']=sum(e.get('pages') or 0 for e in inventory['events'])
            result['B_completed_before_A_backlog_empty']=fair_overlap
            result['B_admitted_during_A_backlog']=urgent_admitted_during_backlog
            result['finalization_boundary']='Scoped prepared document bound to matter, not legacy case-archive finalizer or downstream Genome'
            before_replay=len(calls)
            before_effects=c.execute('SELECT (SELECT count(*) FROM intake_jobs WHERE id=ANY(%s::uuid[])),(SELECT count(*) FROM intake_documents WHERE intake_job_id=ANY(%s::uuid[])),(SELECT count(*) FROM intake_processing_outcomes WHERE intake_job_id=ANY(%s::uuid[]))',(accepted,accepted,accepted)).fetchone()
            for event in inventory['events']:
                if event['expect']=='rejected':continue
                label=event['office'];ident=identities[event['event']]
                replay=request('POST',urls[label]+'/api/beni/office/sources/'+ident['ref']+'/receive',headers=headers[label],timeout=20)
                assert replay.status_code==200 and replay.json()['source_id']==ident['source_id'],'S09_BATCH_REPLAY_CHANGED_SOURCE'
            after_effects=c.execute('SELECT (SELECT count(*) FROM intake_jobs WHERE id=ANY(%s::uuid[])),(SELECT count(*) FROM intake_documents WHERE intake_job_id=ANY(%s::uuid[])),(SELECT count(*) FROM intake_processing_outcomes WHERE intake_job_id=ANY(%s::uuid[]))',(accepted,accepted,accepted)).fetchone()
            assert before_effects==after_effects and len(calls)==before_replay,'S09_REPLAY_EXTRA_EFFECT'
            result.update(replay_effect_change=[b-a for a,b in zip(before_effects,after_effects)],replay_processor_calls=len(calls)-before_replay)
        print('S08_PHASE_RESULT '+json.dumps(result),flush=True)
        return result
