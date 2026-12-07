"""S08-05 per-item outcomes via real HTTP and worker; in-process service doubles."""
import asyncio
import copy
from tests.beni_night.paths import session_root
from pathlib import Path
from uuid import uuid4
import pytest
from tests.test_osb002_solo_tok import solo,A,B
from tests.beni_night.support import receipt_storage

@pytest.mark.parametrize('kind',['empty','unsupported','oversized','wrong_signature'])
def test_rejected_file_has_visible_reason_and_no_storage_or_job(solo,monkeypatch,kind):
    client,db=solo;calls=receipt_storage(monkeypatch)
    root=session_root()/'runtime/frozen'
    name,raw,mime={'empty':('empty.txt',b'','text/plain'),
       'unsupported':('bundle.zip',b'PK\x03\x04SYNTHETIC ZIP','application/zip'),
       'oversized':('too-large.txt',(root/'extra/too-large.txt').read_bytes(),'text/plain'),
       'wrong_signature':('fake.pdf',b'NOT A PDF','application/pdf')}[kind]
    response=client.post('/api/smart-intake/documents',headers=A,data={'receipt_ids':str(uuid4())},files=[('files',(name,raw,mime))])
    assert response.status_code==202
    row=response.json()['rezultati'][0]
    assert not row['ok'] and row['ishod']=='odbijeno' and row['greska']
    assert db.tabele['intake_jobs']==[] and db.storage.sadrzaj=={} and calls['upload']==0
    assert db.vektori==db.naplate==db.genome_pozivi==db.pipeline_pozivi==[]

def test_corrupt_pdf_reaches_worker_then_visible_failure_without_false_result(solo,monkeypatch):
    client,db=solo;receipt_storage(monkeypatch)
    raw=b'%PDF-1.7\nSYNTHETIC corrupt file without object table'
    response=client.post('/api/smart-intake/documents',headers=A,data={'receipt_ids':str(uuid4())},files=[('files',('corrupt.pdf',raw,'application/pdf'))])
    assert response.status_code==202 and response.json()['rezultati'][0]['ok']
    jid=response.json()['rezultati'][0]['job_id']
    from shared.intake_worker import IntakeWorker
    from uploaded_doc.extractor import extract
    parser_calls=[]
    def actual(path):parser_calls.append(True);return extract(path)
    monkeypatch.setattr(IntakeWorker,'_extract_text',staticmethod(actual))
    assert asyncio.run(IntakeWorker(worker_id='night-rejected-file')._tick())
    status=client.get(f'/api/smart-intake/jobs/{jid}',headers=A)
    assert status.status_code==200
    job=status.json()['job']
    assert parser_calls==[True] and job['status']=='failed' and job['last_error']
    assert not db.tabele['intake_documents'] and not db.tabele['predmet_dokumenti']
    original=client.get(f'/api/smart-intake/jobs/{jid}/original',headers=A)
    assert original.status_code==200 and original.content==raw
    assert client.get(f'/api/smart-intake/jobs/{jid}',headers=B).status_code==404
    assert db.vektori==db.naplate==db.genome_pozivi==db.pipeline_pozivi==[]

def test_rejection_control_does_not_disable_regular_valid_intake(solo,monkeypatch):
    client,db=solo;calls=receipt_storage(monkeypatch)
    raw=b'NIGHT VALID TEXT. Synthetic source. Nothing was sent.'
    r=client.post('/api/smart-intake/documents',headers=A,data={'receipt_ids':str(uuid4())},files=[('files',('valid.txt',raw,'text/plain'))])
    assert r.status_code==202 and r.json()['rezultati'][0]['ok']
    jid=r.json()['rezultati'][0]['job_id']
    assert calls['upload']==1 and len(db.tabele['intake_jobs'])==1
    original=client.get(f'/api/smart-intake/jobs/{jid}/original',headers=A)
    assert original.status_code==200 and original.content==raw
