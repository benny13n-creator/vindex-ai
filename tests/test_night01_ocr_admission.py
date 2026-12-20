"""Normal HTTP intake/source policy. Auth/DB here are explicit local doubles."""
import pytest
from uuid import uuid4
from tests.test_osb002_solo_tok import solo,A,_pdf


@pytest.fixture(autouse=True)
def storage_metadata(monkeypatch):
    from tests.ns005_harness import _Kofa
    metadata={};original=_Kofa.upload
    def upload(self,path,file,file_options=None):
        result=original(self,path,file,file_options);metadata[(self._ime,path)]=(file_options or {}).get('metadata',{});return result
    def info(self,path):
        if (self._ime,path) not in self._s:
            e=Exception('LOCAL_NOT_FOUND');e.status=404;raise e
        return {'metadata':metadata[(self._ime,path)]}
    monkeypatch.setattr(_Kofa,'upload',upload);monkeypatch.setattr(_Kofa,'info',info,raising=False)


def upload(client,raw,receipt,language=None):
    data={'receipt_ids':receipt}
    if language is not None:data['ocr_language']=language
    return client.post('/api/smart-intake/documents',headers=A,files=[('files',('synthetic.pdf',raw,'application/pdf'))],data=data)


def test_confirmed_language_is_part_of_atomic_enqueue(solo,monkeypatch):
    from tests.ns005_intake_fake import enqueue_intake_job
    client,db=solo;monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1');calls=[]
    def enqueue(b,p):
        calls.append(dict(p));jid=enqueue_intake_job(b,p)
        next(j for j in b.tabele['intake_jobs'] if j['id']==jid).update(ocr_language=p['p_ocr_language'],mime_type=p['p_mime_type'],original_filename=p['p_original_filename'])
        return jid
    db.rpc_impl['enqueue_intake_job_with_source']=enqueue
    raw=_pdf();receipt=str(uuid4());r=upload(client,raw,receipt,'eng');assert r.status_code==202
    job=db.tabele['intake_jobs'][0]
    assert calls and calls[0]['p_ocr_language']=='eng'
    assert job['ocr_language']=='eng' and job['mime_type']=='application/pdf'
    assert upload(client,raw,receipt,'eng').json()['rezultati'][0]['job_id']==job['id']
    assert len(db.tabele['intake_jobs'])==1 and len(calls)==1
    changed=upload(client,raw,receipt,'srp+eng').json()['rezultati'][0]
    assert changed['ok'] is False and changed['ishod']=='odbijeno' and job['ocr_language']=='eng'


def test_invalid_language_rejected_before_storage_or_queue(solo,monkeypatch):
    client,db=solo;monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
    before=len(db.tabele['intake_jobs']);r=upload(client,_pdf(),str(uuid4()),'auto')
    assert r.status_code==422 and len(db.tabele['intake_jobs'])==before


def test_code_off_does_not_admit_new_policy(solo,monkeypatch):
    client,db=solo;monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','0')
    assert upload(client,_pdf(),str(uuid4()),'eng').status_code==409
    assert not db.tabele['intake_jobs']
    assert upload(client,_pdf(),str(uuid4())).json()['rezultati'][0]['ok'] is True


def test_policy_survives_storage_only_unknown_and_is_immutable(solo,monkeypatch):
    from tests.ns005_intake_fake import enqueue_intake_job_with_source
    client,db=solo;monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
    def unavailable(*args):raise RuntimeError('LOCAL_DB_UNAVAILABLE')
    db.rpc_impl['enqueue_intake_job_with_source']=unavailable
    receipt=str(uuid4());raw=_pdf();r=upload(client,raw,receipt,'eng').json()['rezultati'][0]
    assert r['ishod']=='nepoznato' and not db.tabele['intake_jobs']
    before=dict(db.storage.sadrzaj)
    wrong=upload(client,raw,receipt,'srp+eng').json()['rezultati'][0]
    assert wrong['ok'] is False and wrong['ishod']=='odbijeno' and dict(db.storage.sadrzaj)==before
    db.rpc_impl['enqueue_intake_job_with_source']=enqueue_intake_job_with_source
    ok=upload(client,raw,receipt,'eng').json()['rezultati'][0]
    assert ok['ok'] and len(db.tabele['intake_jobs'])==1 and dict(db.storage.sadrzaj)==before


def test_conflicting_commit_readback_never_deletes_bound_original(solo,monkeypatch):
    from tests.ns005_intake_fake import enqueue_intake_job_with_source
    client,db=solo;monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
    def conflicting(b,p):
        enqueue_intake_job_with_source(b,{**p,'p_ocr_language':'srp+eng'})
        raise RuntimeError('LOCAL_LOST_RESPONSE')
    db.rpc_impl['enqueue_intake_job_with_source']=conflicting
    r=upload(client,_pdf(),str(uuid4()),'eng').json()['rezultati'][0]
    assert r['ok'] is False and r['ishod']=='odbijeno'
    assert len(db.tabele['intake_jobs'])==1 and len(db.storage.sadrzaj)==1
    assert db.tabele['intake_jobs'][0]['ocr_language']=='srp+eng'


def test_missing_confirmation_stays_explicit_and_capabilities_are_authenticated(solo,monkeypatch):
    client,db=solo;monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
    r=upload(client,_pdf(),str(uuid4())).json()['rezultati'][0]
    assert r['ok'] and db.tabele['intake_jobs'][0]['ocr_language'] is None
    cap=client.get('/api/smart-intake/capabilities',headers=A).json()
    assert cap['ocr_language_confirmation'] and set(cap['ocr_languages'])=={'eng','srp+eng','srp_latn+eng'}
    assert client.get('/api/smart-intake/capabilities').status_code==401
