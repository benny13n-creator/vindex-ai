"""Full legacy archive contract on actual owned Auth/PG/REST/Storage services.

Actual parser/OCR/worker/review/finalizer and user readback. Only model,
embedding/vector transports and rate-window waiting are explicit LAB doubles.
"""
import base64,hashlib,json,os,secrets,signal,sqlite3,subprocess,sys,time
from collections import Counter,defaultdict
from contextlib import ExitStack
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import httpx,psycopg
from scripts.beni_office_lab.api_process import api
from tests.beni_night.s09_corpus import build,reconcile
from shared.vector_identity import verzija_dokumenta
from tests.s09_archive_expectations import freeze_archive,expected_archive_keys
from scripts.beni_office_lab.isolation_observer import denied_observation

def expect(r,status,phase):
    assert r.status_code==status,phase+'_HTTP_'+str(r.status_code)
    return r

def qualify(c,db,rows,sessions,anon,secret,admin):
    assert os.environ.get('R13_CI_LAB')=='1' and os.environ['SUPABASE_URL']=='http://api-gw:8000'
    results=[]
    mode=os.environ.get('VINDEX_S09_ARCHIVE_MODE')
    calibration=os.environ.get('VINDEX_S09_ARCHIVE_CALIBRATION')=='1'
    assert mode in ('A','B'),'S09_EXPLICIT_CYCLE_REQUIRED'
    for mixed in (mode=='B',):
        with TemporaryDirectory(prefix='s08-archive-legacy-',dir='/tmp') as tmp,ExitStack() as stack:
            folder=Path(tmp);corpus=build(folder/'inputs')
            if calibration:
                indexes=(0,1,2,3,4,5,6,7,8,9,26,36)
                corpus={**corpus,'events':[corpus['events'][i] for i in indexes],'parent_corpus_inputs':500}
                corpus.update(total_bytes=sum(r['byte_count'] for r in corpus['events']),defined_pdf_pages=sum(r['physical_pages'] or 0 for r in corpus['events']),image_files=sum(r['extension'] in ('png','jpg') for r in corpus['events']),distinct_hashes=len({r['sha256'] for r in corpus['events']}))
            frozen=freeze_archive(corpus,mixed);events=frozen['events']
            cases={}
            for label in ('A','B'):
                for name in ('TEST-01','TEST-02','TEST-03'):
                    mid=str(uuid4());cases[label,name]=mid
                    c.execute('INSERT INTO predmeti(id,user_id,naziv) VALUES(%s,%s,%s)',(mid,rows[label]['actor_id'],name))
            urgent=None;urgent_job=None;urgent_documents=[];urgent_proof=None
            if not mixed and not calibration:
                raw=Path(events[0]['path']).read_bytes();urgent_path=folder/'urgent-comparable.pdf';urgent_path.write_bytes(raw)
                urgent={'input_id':'B/URGENT','receipt_id':str(uuid4()),'sha256':hashlib.sha256(raw).hexdigest(),'byte_count':len(raw),'physical_pages':events[0]['physical_pages'],'matter_id':cases['B','TEST-01'],'source_equivalence':'same raw PDF as A/I0000, separate owner/physical file/delivery'}
            expected={'source_manifest':frozen,'cases':{k[0]+'/'+k[1]:v for k,v in cases.items()},'mode':'mixed' if mixed else 'single','urgent':urgent}
            frozen_bytes=json.dumps(expected,sort_keys=True).encode();(folder/'expectations.json').write_bytes(frozen_bytes)
            print('S09_ARCHIVE_PHASE '+json.dumps({'phase':'FROZEN_BEFORE_INPUT','mode':mode,'calibration':calibration,'recorded_at':datetime.now(timezone.utc).isoformat(),
                'sha256':hashlib.sha256(frozen_bytes).hexdigest(),'cases':expected['cases'],'urgent':urgent,
                'items':[{k:v for k,v in row.items() if k!='path'} for row in events]}),flush=True)
            witness=folder/'witness.sqlite';clock=folder/'rate-clock';clock.write_text('0');encryption_key=secrets.token_bytes(32)
            env={'R13_CI_LAB':'1','VINDEX_BENI_OFFICE_ENABLED':'0','SUPABASE_SERVICE_KEY':admin,
                'S09_LAB_RATE_CLOCK':str(clock),'S09_WITNESS':str(witness)}
            api_holders=[]
            def start_web():return stack.enter_context(api(folder,rows['A'],'http://api-gw:8000',anon,secret,encryption_key,{},'http://127.0.0.1:9/v1',extra_env=env,entry='tests.s09_legacy_web_entry:app',process_holder=api_holders,privacy_markers=('NIGHT BATCH SOURCE',)))
            web=start_web();headers={label:{'Authorization':'Bearer '+sessions[label]['access_token']} for label in ('A','B')}
            denials=0;offset=0;isolation=[]
            def denied(response,markers):
                assert response.status_code in (403,404),'S09_UNEXPECTED_AUTH_DENIAL'
                measured=denied_observation(response.status_code,response.content,markers)
                isolation.append(measured)
                return measured
            def business():return c.execute('SELECT (SELECT count(*) FROM intake_jobs),(SELECT count(*) FROM predmet_dokumenti)').fetchone()
            def originals():
                seen={}
                for label in ('A','B'):
                    uid=rows[label]['actor_id'];auth={'apikey':admin,'Authorization':'Bearer '+admin}
                    listing=expect(httpx.post('http://api-gw:8000/storage/v1/object/list/intake-dokumenti',headers=auth,json={'prefix':uid+'/receipt/','limit':1000,'offset':0},timeout=20),200,'STORAGE_LIST').json()
                    names={x['name'] for x in listing}
                    required={r['receipt_B' if mixed else 'receipt_A'] for r,a in zip(events,admissions) if a['label']==label and a['job_id']}
                    if label=='B' and urgent_job:required.add(urgent['receipt_id'])
                    assert names==required,'S09_ORIGINAL_OBJECT_SET_MISMATCH'
                    top=expect(httpx.post('http://api-gw:8000/storage/v1/object/list/intake-dokumenti',headers=auth,json={'prefix':uid+'/','limit':1000,'offset':0},timeout=20),200,'STORAGE_TOP_LIST').json()
                    assert {x['name'] for x in top}==({'receipt'} if required else set()),'S09_UNEXPECTED_ORIGINAL_PATH'
                    seen[label]=sorted(names)
                return seen
            def request(method,path,label='A',**kw):
                nonlocal denials,offset
                before=business();response=httpx.request(method,web+path,headers=headers[label],timeout=600 if path.endswith('/finalize-batch') else 30,**kw)
                if response.status_code==429:
                    assert business()==before,'S09_RATE_DENIAL_WROTE_BUSINESS_ROWS'
                    denials+=1;offset+=3601
                    swap=folder/'next-clock';swap.write_text(str(offset));swap.replace(clock)
                    response=httpx.request(method,web+path,headers=headers[label],timeout=600 if path.endswith('/finalize-batch') else 30,**kw)
                    assert response.status_code!=429,'S09_RATE_WINDOW_NOT_EXPIRED'
                return response
            expect(request('GET','/api/predmeti/'+cases['B','TEST-01'],'B'),200,'B_POSITIVE_CASE_ACCESS')
            processes=[]
            def start_worker(barrier=False):
                child_env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','TIKTOKEN_CACHE_DIR') if k in os.environ}
                child_env.update(env,SUPABASE_URL='http://api-gw:8000',SUPABASE_ANON_KEY=anon,FOUNDER_EMAILS='none@example.invalid',
                    FIELD_ENCRYPTION_KEY=base64.urlsafe_b64encode(encryption_key).decode(),PYTHON_DOTENV_DISABLED='1',
                    OPENAI_API_KEY='ci-disabled',PINECONE_API_KEY='ci-disabled',PINECONE_HOST='http://127.0.0.1:9')
                if barrier:child_env['S09_CLAIM_BARRIER']=str(folder/'claim-barrier.json')
                log=(folder/('worker-'+str(len(processes))+'.log')).open('w+')
                p=subprocess.Popen([sys.executable,'-m','tests.s09_legacy_worker'],env=child_env,stdout=log,stderr=log)
                processes.append((p,log));return p
            admissions=[];accepted=[];started=time.monotonic();max_queue=0;max_ready=0;checkpoint=None;worker=None
            def sample_queue():
                nonlocal max_queue,max_ready
                queued,ready=c.execute("SELECT count(*) FILTER(WHERE status='received'),count(*) FILTER(WHERE status='received' AND(next_retry_at IS NULL OR next_retry_at<=now())) FROM intake_jobs WHERE id=ANY(%s::uuid[])",(accepted,)).fetchone()
                max_queue=max(max_queue,queued);max_ready=max(max_ready,ready)
            protected_query="SELECT j.id,j.status,j.attempts FROM intake_jobs j WHERE j.beni_office_instance_id IS NOT NULL OR j.storage_path LIKE 'beni-office/%' OR j.idempotency_key LIKE 'office:%' OR EXISTS(SELECT FROM beni_processing_sources s WHERE s.id=j.id) ORDER BY j.id"
            protected_before=c.execute(protected_query).fetchall()
            assert len(protected_before)>=len(rows),'S09_PROTECTED_CONTROL_EMPTY'
            try:
                for number,row in enumerate(events,1):
                    label=row['owner_B'] if mixed else 'A'
                    receipt=row['receipt_B' if mixed else 'receipt_A']
                    r=expect(request('POST','/api/smart-intake/documents',label,data={'receipt_ids':receipt},files=[('files',(row['filename'],Path(row['path']).read_bytes(),row['mime']))]),202,'RECEIVE')
                    item=r.json()['rezultati'][0];assert item['ok']==(row['expect']!='rejected'),'S09_ADMISSION_ORACLE'
                    admissions.append({'input_id':row['input_id'],'job_id':item.get('job_id'),'label':label,'received_seconds':time.monotonic()-started})
                    if item.get('job_id'):accepted.append(item['job_id'])
                    sample_queue()
                    if not mixed and len(accepted)==185 and checkpoint is None:
                        worker=start_worker(barrier=True);deadline=time.monotonic()+75
                        while not (folder/'claim-barrier.json').exists():
                            assert worker.poll() is None and time.monotonic()<deadline,'S09_CLAIM_BARRIER_NOT_REACHED';time.sleep(.1)
                        with psycopg.connect(**db,autocommit=True) as observer:
                            seen=observer.execute("SELECT count(*),count(*) FILTER(WHERE status='preprocessing'),count(*) FILTER(WHERE status IN ('completed','awaiting_review')),now(),min(claimed_at) FILTER(WHERE status='preprocessing') FROM intake_jobs WHERE id=ANY(%s::uuid[])",(accepted,)).fetchone()
                        assert seen[:3]==(185,1,0),'S09_DURABLE_CHECKPOINT_MISMATCH'
                        killed=worker.pid;worker.kill();worker.wait(timeout=10)
                        worker=start_worker();assert worker.pid!=killed
                        checkpoint={'accepted':185,'physical_inputs_seen':number,'independent_pg_seen':list(seen[:3]),'db_observed_at':seen[3].isoformat(),'initial_claim_at':seen[4].isoformat(),'killed_pid':killed,'fresh_pid':worker.pid,'actual_db_clock_stale_after_seconds':5}
                        print('S09_ARCHIVE_PHASE '+json.dumps({'phase':'185_CRASH','outcome':'PASS',**checkpoint}),flush=True)
                received_seconds=time.monotonic()-started
                if worker is None:worker=start_worker()
                if urgent:
                    ready_sql="SELECT count(*) FILTER(WHERE status='received' AND(next_retry_at IS NULL OR next_retry_at<=now())),count(*) FILTER(WHERE status IN ('completed','awaiting_review')) FROM intake_jobs WHERE id=ANY(%s::uuid[])"
                    ready_before,done_before=c.execute(ready_sql,(accepted,)).fetchone()
                    assert ready_before>0 and done_before>0,'S09_URGENT_NOT_DURING_ACTIVE_BACKLOG'
                    injected=time.monotonic()
                    item=expect(request('POST','/api/smart-intake/documents','B',data={'receipt_ids':urgent['receipt_id']},files=[('files',('urgent-comparable.pdf',urgent_path.read_bytes(),'application/pdf'))]),202,'URGENT_RECEIVE').json()['rezultati'][0]
                    assert item['ok'];urgent_job=item['job_id'];until=time.monotonic()+180
                    while True:
                        state=c.execute('SELECT status FROM intake_jobs WHERE id=%s',(urgent_job,)).fetchone()[0]
                        if state=='awaiting_review':break
                        assert worker.poll() is None and time.monotonic()<until,'S09_URGENT_DID_NOT_FINISH';time.sleep(.1)
                    expect(request('POST','/api/smart-intake/jobs/'+urgent_job+'/review/resolve','B'),200,'URGENT_REVIEW')
                    expect(request('POST','/api/smart-intake/jobs/finalize-batch','B',json={'job_ids':[urgent_job],'predmet_id':urgent['matter_id']}),200,'URGENT_ARCHIVE')
                    urgent_documents=[x[0] for x in c.execute('SELECT id::text FROM predmet_dokumenti WHERE source_intake_job_id=%s AND predmet_id=%s',(urgent_job,urgent['matter_id'])).fetchall()]
                    assert len(urgent_documents)==1,'S09_URGENT_ARCHIVE_MISSING'
                    visible=expect(request('GET','/api/predmeti/'+urgent['matter_id'],'B'),200,'URGENT_READBACK').json()
                    assert {x['id'] for x in visible['dokumenti']}==set(urgent_documents)
                    denied(request('GET','/api/predmeti/'+urgent['matter_id'],'A'),[b'NIGHT BATCH SOURCE'])
                    ready_after,_=c.execute(ready_sql,(accepted,)).fetchone()
                    assert ready_after>0,'S09_URGENT_STARVED_BEHIND_ELIGIBLE_A'
                    urgent_proof={**urgent,'job_id':urgent_job,'document_ids':urgent_documents,'eligible_A_before':ready_before,'completed_A_at_injection':done_before,'eligible_A_after_saved_B':ready_after,'seconds_to_saved_readable_B':time.monotonic()-injected,'outcome':'PASS','physical_inputs_total':len(events)+1,'processor':'same actual legacy worker process as A'}
                    print('S09_ARCHIVE_PHASE '+json.dumps({'phase':'URGENT_B',**urgent_proof}),flush=True)
                deadline=time.monotonic()+1200
                while True:
                    states=c.execute('SELECT status FROM intake_jobs WHERE id=ANY(%s::uuid[])',(accepted,)).fetchall()
                    sample_queue()
                    if len(states)==len(accepted) and all(s in ('failed','completed','awaiting_review') for s, in states):break
                    assert worker.poll() is None and time.monotonic()<deadline,'S09_LEGACY_WORKER_DID_NOT_COMPLETE';time.sleep(.2)
                worker.send_signal(signal.SIGTERM);worker.wait(timeout=30)
                processing_finished_seconds=time.monotonic()-started
                timing_rows=c.execute('SELECT id::text,attempts,created_at,claimed_at,completed_at FROM intake_jobs WHERE id=ANY(%s::uuid[])',(accepted,)).fetchall()
                processing_ms=c.execute('SELECT intake_job_id::text,processing_time_ms FROM intake_processing_outcomes WHERE intake_job_id=ANY(%s::uuid[])',(accepted,)).fetchall()
                observed=[];groups=defaultdict(list)
                for row,admission in zip(events,admissions):
                    jid=admission['job_id'];label=admission['label'];out={'input_id':row['input_id'],'sha256':row['sha256'],'job_id':jid,'outcome':'rejected'}
                    if jid:
                        state=expect(request('GET','/api/smart-intake/jobs/'+jid,label),200,'STATUS').json()
                        assert state['job']['status']==('failed' if row['expect']=='failed' else 'awaiting_review'),'S09_PROCESSING_ORACLE'
                        out['outcome']='failed' if row['expect']=='failed' else 'review'
                        raw=expect(request('GET','/api/smart-intake/jobs/'+jid+'/original',label),200,'ORIGINAL').content
                        assert hashlib.sha256(raw).hexdigest()==row['sha256'],'S09_ORIGINAL_BYTES_CHANGED'
                        denied(request('GET','/api/smart-intake/jobs/'+jid,'B' if label=='A' else 'A'),[b'NIGHT BATCH SOURCE',raw])
                        denied(request('GET','/api/smart-intake/jobs/'+jid+'/original','B' if label=='A' else 'A'),[b'NIGHT BATCH SOURCE',raw])
                        matter=row['matter_B'] if mixed else row['matter_A']
                        if row['expect']=='review' and matter:
                            expect(request('POST','/api/smart-intake/jobs/'+jid+'/review/resolve',label),200,'REVIEW')
                            groups[label,matter].append(jid)
                    observed.append(out)
                assert reconcile(events,observed)
                documents={};batch_results=[];final_outcomes={}
                source_rows={a['job_id']:r for r,a in zip(events,admissions) if a['job_id']}
                for (label,matter),jobs in groups.items():
                    mid=cases[label,matter]
                    batch=expect(request('POST','/api/smart-intake/jobs/finalize-batch',label,json={'job_ids':jobs,'predmet_id':mid}),200,'FINALIZE').json()
                    assert {x['predmet_id'] for x in batch['predmeti_pogodjeni']}<={mid},'S09_WRONG_MATTER'
                    details={x['job_id']:x for x in batch['detalji']}
                    assert set(details)==set(jobs),'S09_BATCH_MISSING_ITEM'
                    for jid in jobs:
                        expected_link=source_rows[jid]['archive_link_expected']=='linked'
                        assert details[jid]['ok']==expected_link,'S09_ITEM_ARCHIVE_ORACLE'
                        final_outcomes[jid]=details[jid]
                        committed=c.execute('SELECT predmet_id,assimilation_complete FROM intake_jobs WHERE id=%s',(jid,)).fetchone()
                        assert committed==(mid,expected_link),'S09_ITEM_COMMIT_ORACLE'
                    docs=c.execute('SELECT id::text,content_sha256,source_intake_job_id::text,tekst_sadrzaj FROM predmet_dokumenti WHERE predmet_id=%s',(mid,)).fetchall()
                    assert docs,'S09_ARCHIVE_EMPTY'
                    documents[mid]=[x[0] for x in docs]
                    visible=expect(request('GET','/api/predmeti/'+mid,label),200,'CASE_REOPEN').json()['dokumenti']
                    assert {x['id'] for x in visible}==set(documents[mid]),'S09_USER_READBACK_INCOMPLETE'
                    denied(request('GET','/api/predmeti/'+mid,'B' if label=='A' else 'A'),[b'NIGHT BATCH SOURCE'])
                    for did,sha,source,text in docs:
                        assert source in jobs and text and verzija_dokumenta(text)==sha,'S09_ARCHIVE_LINEAGE'
                        preview=expect(request('GET','/api/predmeti/'+mid+'/dokumenti/'+did+'/preview',label),200,'PREVIEW').json()
                        assert preview['dostupan'] and preview['tekst']==text.strip(),'S09_PREVIEW_CONTENT_CHANGED'
                        original=expect(request('GET','/api/predmeti/'+mid+'/dokumenti/'+did+'/download',label),200,'CASE_ORIGINAL')
                        assert hashlib.sha256(original.content).hexdigest()==source_rows[source]['sha256'],'S09_CASE_ORIGINAL_CHANGED'
                        denied(request('GET','/api/predmeti/'+mid+'/dokumenti/'+did+'/download','B' if label=='A' else 'A'),[b'NIGHT BATCH SOURCE',original.content])
                        denied(request('GET','/api/predmeti/'+mid+'/dokumenti/'+did+'/preview','B' if label=='A' else 'A'),[b'NIGHT BATCH SOURCE',text.encode()])
                    batch_results.append({'owner':label,'matter':matter,'expected_matter_id':mid,'summary':batch,'document_ids':documents[mid]})
                expected_keys=expected_archive_keys(frozen,mixed)
                actual_keys=set()
                for mid,ids in documents.items():
                    owner,matter=next(k for k,v in cases.items() if v==mid)
                    for did,source,text in c.execute('SELECT id::text,source_intake_job_id::text,tekst_sadrzaj FROM predmet_dokumenti WHERE predmet_id=%s',(mid,)).fetchall():
                        row=source_rows[source];archive_key=(owner,matter,row['sha256'])
                        assert archive_key not in actual_keys,'S09_DUPLICATE_ARCHIVE_EFFECT'
                        actual_keys.add(archive_key)
                        # The expected marker is fixed in the source generator, not derived from the saved result.
                        n=row['duplicate_of'][1:] if row['duplicate_of'] else f"{row['index']:04d}"
                        if row['extension'] not in ('png','jpg') and row['index']%10!=1:
                            assert 'NIGHT BATCH SOURCE '+n in text,'S09_SOURCE_TEXT_LOST'
                assert actual_keys==expected_keys,'S09_ARCHIVE_MANIFEST_MISMATCH'
                print('S09_ARCHIVE_PHASE '+json.dumps({'phase':'ARCHIVE_BEFORE_RESTART','calibration':calibration,'inputs':len(events),'explained':len(observed),'accepted':len(accepted),'documents':documents,'expected_document_count':len(expected_keys),'wall_seconds':time.monotonic()-started}),flush=True)
                archived_seconds=time.monotonic()-started
                previous_web=api_holders[-1]
                previous_web.terminate();previous_web.wait(timeout=20)
                web=start_web()
                assert api_holders[-1].pid!=previous_web.pid,'S09_ARCHIVE_READER_NOT_RESTARTED'
                for (label,matter),jobs in groups.items():
                    mid=cases[label,matter]
                    current=expect(request('GET','/api/predmeti/'+mid,label),200,'FRESH_PROCESS_REOPEN').json()
                    assert {x['id'] for x in current['dokumenti']}==set(documents[mid]),'S09_RESTART_CHANGED_ARCHIVE'
                if urgent_job:
                    current=expect(request('GET','/api/predmeti/'+urgent['matter_id'],'B'),200,'URGENT_FRESH_REOPEN').json()
                    assert {x['id'] for x in current['dokumenti']}==set(urgent_documents)
                with sqlite3.connect(witness) as w:before_calls=dict(w.execute('SELECT kind,count(*) FROM calls GROUP BY kind').fetchall())
                before_effects=business()
                job_snapshot="SELECT id,status,attempts,content_sha256,storage_path,predmet_id,assimilation_complete,next_retry_at FROM intake_jobs WHERE id=ANY(%s::uuid[]) ORDER BY id"
                replay_jobs=accepted+([urgent_job] if urgent_job else [])
                before_jobs=c.execute(job_snapshot,(replay_jobs,)).fetchall()
                before_replay=c.execute('SELECT (SELECT count(*) FROM events),(SELECT count(*) FROM intake_processing_outcomes),(SELECT count(*) FROM intake_review_queue),(SELECT count(*) FROM predmet_hronologija)').fetchone()
                before_originals=originals()
                for (label,matter),jobs in groups.items():
                    expect(request('POST','/api/smart-intake/jobs/finalize-batch',label,json={'job_ids':list(reversed(jobs)),'predmet_id':cases[label,matter]}),200,'FINALIZE_REPLAY')
                for row,admission in zip(events,admissions):
                    r=request('POST','/api/smart-intake/documents',admission['label'],data={'receipt_ids':row['receipt_B' if mixed else 'receipt_A']},files=[('files',(row['filename'],Path(row['path']).read_bytes(),row['mime']))])
                    assert r.status_code==202 and r.json()['rezultati'][0].get('job_id')==admission['job_id'],'S09_RECEIPT_REPLAY_CHANGED'
                if urgent_job:
                    expect(request('POST','/api/smart-intake/jobs/finalize-batch','B',json={'job_ids':[urgent_job],'predmet_id':urgent['matter_id']}),200,'URGENT_FINALIZE_REPLAY')
                    again=expect(request('POST','/api/smart-intake/documents','B',data={'receipt_ids':urgent['receipt_id']},files=[('files',('urgent-comparable.pdf',urgent_path.read_bytes(),'application/pdf'))]),202,'URGENT_RECEIPT_REPLAY').json()['rezultati'][0]
                    assert again['job_id']==urgent_job
                after_effects=business()
                assert after_effects==before_effects,'S09_REPLAY_EXTRA_BUSINESS_EFFECT'
                after_jobs=c.execute(job_snapshot,(replay_jobs,)).fetchall()
                assert after_jobs==before_jobs,'S09_REPLAY_CHANGED_JOB_STATE'
                after_replay=c.execute('SELECT (SELECT count(*) FROM events),(SELECT count(*) FROM intake_processing_outcomes),(SELECT count(*) FROM intake_review_queue),(SELECT count(*) FROM predmet_hronologija)').fetchone()
                assert after_replay==before_replay,'S09_REPLAY_EXTRA_EVENT_OR_REVIEW'
                assert originals()==before_originals,'S09_REPLAY_EXTRA_ORIGINAL'
                with sqlite3.connect(witness) as w:after_calls=dict(w.execute('SELECT kind,count(*) FROM calls GROUP BY kind').fetchall())
                assert before_calls==after_calls,'S09_REPLAY_EXTRA_TRANSPORT_CALL'
                assert (folder/'expectations.json').read_bytes()==frozen_bytes,'S09_FROZEN_MANIFEST_CHANGED'
                assert after_calls.get('unexpected_outbound',0)==0 and after_calls.get('guard_canary',0)>=4
                assert protected_before==c.execute(protected_query).fetchall(),'S09_LEGACY_TOUCHED_PROTECTED_JOB'
                result={'criterion':'S09_ARCHIVE_CALIBRATION' if calibration else 'S09_ACTUAL_LEGACY_ARCHIVE','calibration':calibration,'outcome':'PASS','inputs':len(events),'explained':len(observed),'accepted':len(accepted),'failed':sum(x['outcome']=='failed' for x in observed),'rejected':sum(x['outcome']=='rejected' for x in observed),'case_documents':sum(map(len,documents.values())),'checkpoint':checkpoint,'calls':after_calls,'rate_denials':denials,'simulated_rate_wait_seconds':offset,'max_observed_received_queue':max_queue,'max_observed_ready_queue':max_ready,'queue_sampling':'core input jobs after every receipt and worker poll; observed maxima, not continuous telemetry; urgent B separate','wall_seconds':time.monotonic()-started,'manifest_sha256':hashlib.sha256(frozen_bytes).hexdigest(),'batches':batch_results,'observed':observed,'real_external_provider_calls':0,'production_activated':False,'identity':'existing legacy web/worker service role, NOT scoped Office role','transport_doubles':['model','embedding','vector','rate-window clock']}
                result.update(urgent=urgent_proof,total_physical_inputs=len(events)+bool(urgent_job),total_explained=len(observed)+bool(urgent_job),total_accepted=len(accepted)+bool(urgent_job),total_case_documents=sum(map(len,documents.values()))+len(urgent_documents),total_input_bytes=frozen['total_bytes']+(urgent['byte_count'] if urgent else 0),total_pdf_pages=frozen['defined_pdf_pages']+(urgent['physical_pages'] if urgent else 0),protected_control_jobs=len(protected_before),stage_seconds={'all_receipts':received_seconds,'processing_terminal':processing_finished_seconds,'archive_readback':archived_seconds},input_bytes=frozen['total_bytes'],defined_pdf_pages=frozen['defined_pdf_pages'],retry_attempts={jid:attempts for jid,attempts,*_ in timing_rows if attempts},job_timing=[{'job_id':jid,'attempts':attempts,'created_at':created.isoformat(),'last_claim_at':claim.isoformat() if claim else None,'completed_at':completed.isoformat() if completed else None,'last_claim_wait_seconds':(claim-created).total_seconds() if claim else None} for jid,attempts,created,claim,completed in timing_rows],processing_ms=dict(processing_ms),final_outcomes=final_outcomes,denial_observations=len(isolation),denial_response_bytes=sum(x['response_bytes'] for x in isolation),foreign_content_bytes=sum(x['foreign_content_bytes'] for x in isolation),original_object_counts={k:len(v) for k,v in before_originals.items()},fresh_API_reader=True,replay_job_state_unchanged=after_jobs==before_jobs,replay_changes=[after-before for before,after in zip(before_effects+before_replay,after_effects+after_replay)])
                results.append(result);print('S09_ARCHIVE_PHASE '+json.dumps(result),flush=True)
            finally:
                for p,log in processes:
                    if p.poll() is None:p.terminate()
                    try:p.wait(timeout=20)
                    finally:
                        if p.poll() is None:p.kill();p.wait(timeout=5)
                        log.seek(0);private=log.read();log.close()
                        for line in private.splitlines():
                            if line.startswith('S09_WORKER_FAILURE '):print('S09_ARCHIVE_PHASE '+json.dumps({'phase':'worker_failure','process_exit':p.returncode,'diagnostic':json.loads(line.split(' ',1)[1])}),flush=True)
                        assert 'NIGHT BATCH SOURCE' not in private,'S09_SOURCE_CONTENT_LOGGED'
    return {'criterion':'S09_ARCHIVE_CALIBRATION_CHAIN' if calibration else 'S09_ARCHIVE_CHAIN','outcome':'PASS','cycles':results,'fairness':'separate required gate; not inferred from a successful archive'}
