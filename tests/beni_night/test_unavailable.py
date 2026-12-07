"""S08-09 unavailable versus not yet read versus incomplete output."""
import asyncio
import copy
from unittest.mock import AsyncMock
from uuid import uuid4
import pytest
from tests.test_osb002_solo_tok import solo,A
from tests.beni_night.support import receipt_storage

def accept(client):
    r=client.post('/api/smart-intake/documents',headers=A,data={'receipt_ids':str(uuid4())},files=[('files',('source.txt',b'SYNTHETIC source waiting to be read. No command to send.','text/plain'))])
    assert r.status_code==202 and r.json()['rezultati'][0]['ok']
    return r.json()['rezultati'][0]['job_id']

def test_original_temporary_outage_is_not_deleted_or_processing_success(solo,monkeypatch):
    client,db=solo;receipt_storage(monkeypatch);jid=accept(client)
    from shared.intake_worker import worker
    before=copy.deepcopy(db.tabele['intake_jobs'])
    monkeypatch.setattr(worker,'_download_and_decrypt',AsyncMock(side_effect=RuntimeError('synthetic temporary storage outage')))
    r=client.get(f'/api/smart-intake/jobs/{jid}/original',headers=A)
    assert r.status_code==503
    status=client.get(f'/api/smart-intake/jobs/{jid}',headers=A)
    assert status.status_code==200 and status.json()['job']['status']=='received' and status.json()['dokument'] is None
    assert db.tabele['intake_jobs']==before

def test_result_read_outage_is_unavailable_not_empty_success(solo,monkeypatch):
    client,db=solo;receipt_storage(monkeypatch);jid=accept(client)
    from shared import intake_documents
    monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
    monkeypatch.setattr(intake_documents,'get_job_documents',AsyncMock(side_effect=TimeoutError('synthetic result read outage')))
    before=copy.deepcopy(db.tabele['intake_jobs'])
    r=client.get(f'/api/smart-intake/jobs/{jid}',headers=A)
    assert r.status_code==503
    assert db.tabele['intake_jobs']==before

@pytest.mark.parametrize('partial',['no_document','no_outcome'])
def test_partial_terminal_record_never_advertises_complete(solo,monkeypatch,partial):
    client,db=solo;receipt_storage(monkeypatch);jid=accept(client)
    monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
    if partial=='no_outcome':
        from shared.intake_worker import IntakeWorker
        assert asyncio.run(IntakeWorker(worker_id='night-partial-read')._tick())
        assert db.tabele['intake_documents']
        db.tabele['intake_processing_outcomes']=[]  # explicit local DB fault, not a crash claim
    next(j for j in db.tabele['intake_jobs'] if j['id']==jid)['status']='completed'
    before=copy.deepcopy(db.tabele['intake_jobs'])
    r=client.get(f'/api/smart-intake/jobs/{jid}',headers=A)
    assert r.status_code==503
    assert db.tabele['intake_jobs']==before


def test_unmeasurable_page_completeness_is_not_silent_success(monkeypatch,tmp_path):
    from shared.intake_worker import IntakeWorker
    from shared.ocr_language import selected
    import uploaded_doc.extractor as extractor
    monkeypatch.setattr(extractor,'necitljive_strane_pdf',lambda *args:None)
    path=tmp_path/'unavailable.pdf'
    assert IntakeWorker._nepotpuno_procitano(path,['known text'],False)==[]  # existing OFF behavior
    with selected('eng'):
        warnings=IntakeWorker._nepotpuno_procitano(path,['known text'],False)
    assert warnings and any('potpunost' in x.lower() for x in warnings)


def test_default_off_keeps_existing_read_contract(solo,monkeypatch):
    client,db=solo;receipt_storage(monkeypatch);jid=accept(client)
    monkeypatch.delenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED',raising=False)
    next(j for j in db.tabele['intake_jobs'] if j['id']==jid)['status']='completed'
    db.greske['intake_processing_outcomes']=RuntimeError('this table must not be newly read when OFF')
    r=client.get(f'/api/smart-intake/jobs/{jid}',headers=A)
    assert r.status_code==200

def test_healthy_confirmed_result_survives_new_gate(solo,monkeypatch):
    client,db=solo;receipt_storage(monkeypatch);jid=accept(client)
    from shared.intake_worker import IntakeWorker
    assert asyncio.run(IntakeWorker(worker_id='night-healthy-read')._tick())
    monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
    r=client.get(f'/api/smart-intake/jobs/{jid}',headers=A)
    assert r.status_code==200 and r.json()['dokument']
