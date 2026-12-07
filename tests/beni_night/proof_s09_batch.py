"""Real FastAPI/parser/worker/finalize; explicit memory Auth/DB/Storage/model doubles.
A passing node is not the required durable process-crash service proof.
"""
import asyncio,copy,hashlib,json,time
from datetime import datetime,timedelta,timezone
from tests.beni_night.paths import session_root
from pathlib import Path
import pytest
from tests.test_osb002_solo_tok import solo,A,B
from tests.beni_night.proof_ocr import native_ocr
from tests.beni_night.support import receipt_storage,reaper_filters
from tests.beni_night.s09_corpus import reconcile
ROOT=session_root()

def run(client,db,monkeypatch,native_ocr,tag,rows,mixed=False,replay=True):
    from shared.intake_worker import IntakeWorker
    from uploaded_doc.extractor import extract
    from shared.ocr_language import selected
    receipt_storage(monkeypatch);reaper_filters(monkeypatch)
    monkeypatch.setattr(IntakeWorker,'_extract_text',staticmethod(extract))
    cases={}
    for owner,name in [('A','TEST-01'),('A','TEST-02'),('A','TEST-03'),('B','TEST-01'),('B','TEST-02'),('B','TEST-03')]:
        r=client.post('/api/predmeti',headers=A if owner=='A' else B,json={'naziv':'NIGHT '+owner+'/'+name,'tip':'parnicni','opis':'Synthetic load qualification'})
        assert r.status_code==200,r.text;cases[owner,name]=r.json()['predmet']['id']
    expected=copy.deepcopy(rows);actual=[];admissions=[];metrics=[];t0=time.perf_counter();max_queue=0
    def owner_of(row):return row['owner_B'] if mixed else 'A'
    def case_of(row):return row['matter_B'] if mixed else row['matter_A']
    def upload(row):
        return client.post('/api/smart-intake/documents',headers=A if owner_of(row)=='A' else B,data={'receipt_ids':row['receipt_B' if mixed else 'receipt_A']},files=[('files',(row['filename'],Path(row['path']).read_bytes(),row['mime']))])
    for index,row in enumerate(rows):
        started=time.perf_counter();r=upload(row);assert r.status_code==202,r.text;item=r.json()['rezultati'][0]
        assert bool(item['ok'])==(row['expect']!='rejected'),(row['input_id'],item)
        admissions.append(dict(input_id=row['input_id'],job_id=item.get('job_id'),received_at=time.perf_counter()-t0,admission_seconds=time.perf_counter()-started))
        max_queue=max(max_queue,sum(j['status']=='received' for j in db.tabele['intake_jobs']))
        if index+1==185:
            # Checkpoint only; this memory double is explicitly NOT durable and no crash is claimed.
            (ROOT/'evidence'/f'{tag}-185-observed.json').write_text(json.dumps({'physical_inputs_seen':185,'accepted_jobs':len(db.tabele['intake_jobs']),'processed':sum(j['status']!='received' for j in db.tabele['intake_jobs']),'finalized_documents':len(db.tabele['predmet_dokumenti']),'durability':'NOT_VERIFIED_MEMORY_DOUBLE','actual_process_killed':False},indent=2)+'\n',encoding='utf-8')
    (ROOT/'evidence'/f'{tag}-admissions.json').write_text(json.dumps(admissions,indent=2)+'\n',encoding='utf-8')
    # Deterministic retry clock in this explicit memory adapter, never production DB time.
    import shared.intake_queue as queue
    import tests.ns005_intake_fake as fake_queue
    clock=[datetime.now(timezone.utc)]
    class LabDateTime(datetime):
        @classmethod
        def now(cls,tz=None):return clock[0] if tz else clock[0].replace(tzinfo=None)
    monkeypatch.setattr(queue,'datetime',LabDateTime)
    monkeypatch.setattr(fake_queue,'_sada',lambda:clock[0])
    worker=IntakeWorker(worker_id='night-'+tag);by_job={x['job_id']:x for x in admissions if x['job_id']}
    processed=[];before_native=len(native_ocr)
    index=0
    while any(j['status']=='received' for j in db.tabele['intake_jobs']):
        assert index<len(by_job)*6,'unbounded retry'
        queued=[j for j in db.tabele['intake_jobs'] if j['status']=='received' and (not j.get('next_retry_at') or datetime.fromisoformat(j['next_retry_at'])<=clock[0])]
        if not queued:
            clock[0]=min(datetime.fromisoformat(j['next_retry_at']) for j in db.tabele['intake_jobs'] if j['status']=='received')+timedelta(seconds=1)
            continue
        jid=min(queued,key=lambda j:j['created_at'])['id'];started=time.perf_counter()
        with selected('eng'):assert asyncio.run(worker._tick())
        job=next(j for j in db.tabele['intake_jobs'] if j['id']==jid)
        processed.append(jid);metrics.append(dict(job_id=jid,process_start=time.perf_counter()-t0,processing_seconds=time.perf_counter()-started,status=job['status'],attempts=job['attempts']))
        index+=1
        if index%50==0:print(tag,'physical worker attempts',index,flush=True)
    assert not asyncio.run(worker._tick()),'unaccounted job remains'
    for row,receipt in zip(rows,admissions):
        obs=dict(input_id=row['input_id'],job_id=receipt['job_id'],sha256=row['sha256'],outcome='rejected')
        if receipt['job_id']:
            jid=receipt['job_id'];url='/api/smart-intake/jobs/'+jid;h=A if owner_of(row)=='A' else B
            g=client.get(url,headers=h);assert g.status_code==200,g.text;state=g.json()['job']['status'];obs['outcome']='failed' if state=='failed' else 'review'
            original=client.get(url+'/original',headers=h);assert original.status_code==200 and hashlib.sha256(original.content).hexdigest()==row['sha256']
            other=client.get(url,headers=B if owner_of(row)=='A' else A);assert other.status_code==404
            if row['expect']=='review':
                assert state=='awaiting_review',(row['input_id'],state)
                matter=case_of(row)
                if matter:
                    assert client.post(url+'/review/resolve',headers=h).status_code==200
                    started=time.perf_counter();f=client.post(url+'/finalize',headers=h,json={'predmet_id':cases[owner_of(row),matter]});assert f.status_code==200,(row['input_id'],f.text)
                    obs['matter_id']=f.json()['predmet_id'];assert obs['matter_id']==cases[owner_of(row),matter]
                    obs['document_ids']=[]
                    for item in f.json().get('dokumenti',[]):
                        if not item.get('povezan'):continue
                        existing=item.get('predmet_dokument_id')
                        if existing is None:
                            found=[d['id'] for d in db.tabele['predmet_dokumenti'] if d['source_intake_job_id']==jid and d['predmet_id']==obs['matter_id']]
                            assert len(found)==1,('new_result_lineage',row['input_id'],found)
                            existing=found[0]
                        obs['document_ids'].append(existing)
                    visible=client.get('/api/predmeti/'+obs['matter_id'],headers=h)
                    assert visible.status_code==200 and set(obs['document_ids'])<={d['id'] for d in visible.json()['dokumenti']}
                    if mixed and row.get('link_expect_B')=='review_duplicate':
                        assert not f.json()['ok'] and not obs['document_ids']
                        assert any(d.get('razlog')=='duplikat_u_drugom_predmetu' for d in f.json()['dokumenti'])
                        obs['link_reason']='duplicate_content_in_other_case'
                    else:assert f.json()['ok'] and len(obs['document_ids'])==1
                    obs['finalize_seconds']=time.perf_counter()-started
                else:assert not g.json()['job']['predmet_id']
        actual.append(obs)
    assert reconcile(expected,actual)
    expected_docs={(owner_of(r),case_of(r),r['sha256']) for r in rows if r['expect']=='review' and case_of(r) and not (mixed and r.get('link_expect_B')=='review_duplicate')}
    groups={}
    for row,obs in zip(rows,actual):
        ids=obs.get('document_ids',[])
        if ids:
            key=(owner_of(row),case_of(row),row['sha256'])
            if key in groups:assert groups[key]==ids[0],'same source duplicated'
            groups[key]=ids[0]
            doc=next(d for d in db.tabele['predmet_dokumenti'] if d['id']==ids[0])
            assert doc['predmet_id']==cases[owner_of(row),case_of(row)] and doc['user_id']=='uid-'+owner_of(row)
            assert doc['tekst_sadrzaj'].strip() and doc['source_intake_job_id'] in by_job
    assert set(groups)==expected_docs and len(set(groups.values()))==len(expected_docs)
    assert {d['id'] for d in db.tabele['predmet_dokumenti']}==set(groups.values())
    before=(len(db.tabele['intake_jobs']),len(db.tabele['predmet_dokumenti']),len(db.storage.sadrzaj),len(db.vektori),len(native_ocr))
    if replay:
        for row,receipt in zip(rows,admissions):
            item=upload(row).json()['rezultati'][0]
            assert item.get('job_id')==receipt['job_id']
        assert before==(len(db.tabele['intake_jobs']),len(db.tabele['predmet_dokumenti']),len(db.storage.sadrzaj),len(db.vektori),len(native_ocr))
    assert not db.naplate
    result=dict(scope='real API/parser/native OCR/worker/finalizer; in-process Auth/DB/Storage/model/vector doubles; no durable crash proof',inputs=len(rows),explained=len(actual),accepted_jobs=len(by_job),case_documents=len(expected_docs),failed=sum(x['outcome']=='failed' for x in actual),rejected=sum(x['outcome']=='rejected' for x in actual),waiting_for_review=sum(r['expect']=='review' and not case_of(r) for r in rows),max_received_queue=max_queue,native_ocr_calls=len(native_ocr)-before_native,local_vector_double_calls=len(db.vektori),local_pipeline_double_calls=len(db.pipeline_pozivi),replay_additional_processor_calls=len(native_ocr)-before[-1],elapsed_seconds=time.perf_counter()-t0,production_cost='NOT_MEASURED',observed=actual,admissions=admissions,processing=metrics)
    (ROOT/'evidence'/f'{tag}-results.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('observed','admissions','processing')}),flush=True)
    return result

def manifest():return json.loads((ROOT/'runtime/s09/frozen/manifest.json').read_text())['events']

def test_calibration_regular_api_worker_and_independent_oracle(solo,monkeypatch,native_ocr):
    result=run(*solo,monkeypatch,native_ocr,'S09-calibration',manifest()[:50],replay=True)
    assert result['explained']==50

@pytest.mark.parametrize('mixed',[False,True],ids=['single_case_A_500','mixed_cases_B_500'])
def test_full_mixed_500(solo,monkeypatch,native_ocr,mixed):
    result=run(*solo,monkeypatch,native_ocr,'S09-B' if mixed else 'S09-A',manifest(),mixed=mixed,replay=True)
    assert result['inputs']==result['explained']==500
