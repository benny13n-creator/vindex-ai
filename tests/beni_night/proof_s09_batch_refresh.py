import asyncio,json
from tests.beni_night.paths import session_root
from pathlib import Path
from uuid import uuid4
from tests.test_osb002_solo_tok import solo,A,_novi_predmet,_pdf,REDOVI
from tests.beni_night.support import receipt_storage
ROOT=session_root()

def test_existing_batch_coalesces_refresh_and_replay_does_not_duplicate(solo,monkeypatch):
    c,db=solo;receipt_storage(monkeypatch);_,pid=_novi_predmet(c,db)
    next(p for p in db.tabele['predmeti'] if p['id']==pid)['broj_predmeta']='P4321/2026'
    from shared.intake_worker import IntakeWorker
    from uploaded_doc.extractor import extract
    monkeypatch.setattr(IntakeWorker,'_extract_text',staticmethod(extract))
    jobs=[]
    for i in range(5):
        raw=_pdf(REDOVI+[f'NIGHT BATCH COALESCE SOURCE {i}'])
        r=c.post('/api/smart-intake/documents',headers=A,data={'receipt_ids':str(uuid4())},files=[('files',('same.pdf',raw,'application/pdf'))]);assert r.status_code==202
        jid=r.json()['rezultati'][0]['job_id'];jobs.append(jid)
        assert asyncio.run(IntakeWorker(worker_id='night-batch-refresh')._tick())
        assert c.post('/api/smart-intake/jobs/'+jid+'/review/resolve',headers=A).status_code==200
    before=len(db.tabele['predmet_dokumenti'])
    from tests.test_osb002_solo_tok import _do_kraja_dogadjaja
    _do_kraja_dogadjaja(db)
    def processing_calls():return (len(db.genome_pozivi),len(db.pipeline_pozivi),len(db.vektori))
    work_before=processing_calls()
    import services.event_bus as bus
    emit=bus.emit_durable;lost=[]
    async def lost_batch_confirmation(kind,*args,**kwargs):
        result=await emit(kind,*args,**kwargs)
        if kind==bus.EventType.DOCUMENT_BATCH_COMPLETED and not lost:
            lost.append(True)
            raise ConnectionError('SYNTHETIC_COMMITTED_BATCH_EVENT_REPLY_LOST')
        return result
    monkeypatch.setattr(bus,'emit_durable',lost_batch_confirmation)
    first=c.post('/api/smart-intake/jobs/finalize-batch',headers=A,json={'job_ids':jobs})
    assert first.status_code==200 and first.json()['uspesno_finalizovano']==5,first.text
    events=lambda:[e for e in db.tabele['events'] if e['event_type']=='DocumentBatchCompleted']
    count_first=len(events());assert count_first==1 and len(db.tabele['predmet_dokumenti'])==before+5
    _do_kraja_dogadjaja(db)
    work_after_first=processing_calls()
    assert work_after_first[0]>work_before[0],'FIRST_BATCH_NEVER_RAN_CASE_REFRESH'
    original_ids=[d['id'] for d in db.tabele['predmet_dokumenti']]
    again=c.post('/api/smart-intake/jobs/finalize-batch',headers=A,json={'job_ids':list(reversed(jobs))})
    assert again.status_code==200 and again.json()['uspesno_finalizovano']==5
    proof={'inputs':5,'documents_after_first':len(original_ids),'batch_refresh_events_first':count_first,'batch_refresh_events_after_reordered_replay':len(events()),'same_documents_after_replay':[d['id'] for d in db.tabele['predmet_dokumenti']]==original_ids,'per_job_DocumentAccepted_events':sum(e['event_type']=='DocumentAccepted' for e in db.tabele['events']),'actual_downstream_recompute':'NOT_RUN'}
    (ROOT/'evidence/S09-batch-refresh.json').write_text(json.dumps(proof,indent=2)+'\n',encoding='utf-8')
    assert len(events())==count_first,'REPLAY_SCHEDULED_ANOTHER_EXPENSIVE_REFRESH'
    assert proof['same_documents_after_replay'] and proof['per_job_DocumentAccepted_events']==0
    _do_kraja_dogadjaja(db)
    assert processing_calls()==work_after_first,'REPLAY_REPEATED_DOWNSTREAM_WORK'
    proof.update(actual_downstream_recompute='actual durable event dispatcher and case refresh, controlled model/vector transports',
        model_vector_calls_before=list(work_before),model_vector_calls_after_first=list(work_after_first),
        model_vector_calls_after_replay=list(processing_calls()))
    assert lost==[True]
    # A distinct committed addition must still schedule a new generation.
    r=c.post('/api/smart-intake/documents',headers=A,data={'receipt_ids':str(uuid4())},files=[('files',('same.pdf',_pdf(REDOVI+['NIGHT NEW COMMITTED BATCH ADDITION']),'application/pdf'))])
    jid=r.json()['rezultati'][0]['job_id'];assert asyncio.run(IntakeWorker(worker_id='night-addition')._tick())
    assert c.post('/api/smart-intake/jobs/'+jid+'/review/resolve',headers=A).status_code==200
    third=c.post('/api/smart-intake/jobs/finalize-batch',headers=A,json={'job_ids':jobs+[jid]})
    assert third.status_code==200 and third.json()['uspesno_finalizovano']==6,third.text
    assert len(events())==2 and len(db.tabele['predmet_dokumenti'])==6
    _do_kraja_dogadjaja(db)
    assert processing_calls()[0]>work_after_first[0],'NEW_BATCH_GENERATION_DID_NOT_REFRESH'
    proof['model_vector_calls_after_new_generation']=list(processing_calls())
    proof.update(lost_commit_confirmation_reconciled=True,new_committed_generation_refreshes=True,events_after_distinct_addition=len(events()))
    (ROOT/'evidence/S09-batch-refresh.json').write_text(json.dumps(proof,indent=2)+'\n',encoding='utf-8')
