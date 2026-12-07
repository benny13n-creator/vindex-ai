"""S08-08 reliable/ambiguous/absent matter evidence; no first-case guessing."""
import asyncio
import copy
from tests.beni_night.paths import session_root
from pathlib import Path
from uuid import uuid4
import pytest
from tests.test_osb002_solo_tok import solo,A
from tests.beni_night.support import receipt_storage

@pytest.mark.parametrize('kind',['unique','ambiguous','unidentified'])
def test_case_binding_uses_evidence_or_stays_for_review(solo,monkeypatch,kind):
    client,db=solo;receipt_storage(monkeypatch)
    ids=[str(uuid4()) for _ in range(3)]
    db.tabele['predmeti']=[{'id':ids[0],'user_id':'uid-A','naziv':'NIGHT TEST-01','status':'aktivan','broj_predmeta':'P1234/2026'},
        {'id':ids[1],'user_id':'uid-A','naziv':'NIGHT TEST-02','status':'aktivan','broj_predmeta':'P1234/2026' if kind=='ambiguous' else 'P9876/2026'},
        {'id':ids[2],'user_id':'uid-B','naziv':'NIGHT B TEST-01','status':'aktivan','broj_predmeta':'P1234/2026'}]
    before=copy.deepcopy(db.tabele['predmeti'])
    from shared.intake_worker import IntakeWorker
    from uploaded_doc.extractor import extract
    monkeypatch.setattr(IntakeWorker,'_extract_text',staticmethod(extract))
    if kind=='unidentified':name,mime,raw='unclear.txt','text/plain',b'SYNTHETIC source without reliable case number. Please review this input.'
    else:name,mime,raw='source.pdf','application/pdf',(session_root()/'runtime/frozen/base/A/E1/digital.pdf').read_bytes()
    r=client.post('/api/smart-intake/documents',headers=A,data={'receipt_ids':str(uuid4())},files=[('files',(name,raw,mime))])
    assert r.status_code==202 and r.json()['rezultati'][0]['ok']
    jid=r.json()['rezultati'][0]['job_id'];url=f'/api/smart-intake/jobs/{jid}'
    assert asyncio.run(IntakeWorker(worker_id='night-case-binding')._tick())
    status=client.get(url,headers=A).json()
    assert status['job']['status']=='awaiting_review' and status['job']['predmet_id'] is None
    assert db.tabele['predmeti']==before and db.tabele['predmet_dokumenti']==[]
    if kind=='unidentified':
        assert status['potrebna_provera']
        return  # no user decision, no finalize/create/guess
    assert client.post(url+'/review/resolve',headers=A).status_code==200
    final=client.post(url+'/finalize',headers=A,json={})
    if kind=='ambiguous':
        assert final.status_code==409,final.text
        assert db.tabele['predmeti']==before and not db.tabele['predmet_dokumenti']
        assert client.get(url,headers=A).json()['job']['predmet_id'] is None
    else:
        assert final.status_code==200 and final.json()['predmet_id']==ids[0],final.text
        assert len(db.tabele['predmeti'])==3
        assert db.tabele['predmet_dokumenti'] and all(d['predmet_id']==ids[0] for d in db.tabele['predmet_dokumenti'])
        assert not any(d['predmet_id']==ids[2] for d in db.tabele['predmet_dokumenti'])
