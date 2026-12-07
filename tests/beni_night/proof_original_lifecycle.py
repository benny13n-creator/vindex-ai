"""S08-06 same original before/after real worker and ordinary finalization."""
import asyncio
import copy
import hashlib
from tests.beni_night.paths import session_root
from pathlib import Path
from uuid import uuid4
from tests.test_osb002_solo_tok import solo,A,B,_novi_predmet
from tests.beni_night.support import receipt_storage

def test_original_stays_exact_after_processing_finalization_and_reopen(solo,monkeypatch):
    client,db=solo;receipt_storage(monkeypatch)
    _,pid=_novi_predmet(client,db)
    raw=(session_root()/'runtime/frozen/extra/digital-three-pages.pdf').read_bytes()
    r=client.post('/api/smart-intake/documents',headers=A,data={'receipt_ids':str(uuid4())},files=[('files',('same-original.pdf',raw,'application/pdf'))])
    assert r.status_code==202 and r.json()['rezultati'][0]['ok']
    jid=r.json()['rezultati'][0]['job_id'];url=f'/api/smart-intake/jobs/{jid}'
    def original():
        result=client.get(url+'/original',headers=A)
        assert result.status_code==200 and result.content==raw
        assert hashlib.sha256(result.content).hexdigest()==hashlib.sha256(raw).hexdigest()
        assert 'no-store' in result.headers['cache-control']
    original()
    from shared.intake_worker import IntakeWorker
    from uploaded_doc.extractor import extract
    real_parser=[]
    def parse(path):real_parser.append(True);return extract(path)
    monkeypatch.setattr(IntakeWorker,'_extract_text',staticmethod(parse))
    assert asyncio.run(IntakeWorker(worker_id='night-original')._tick())
    assert real_parser==[True]
    status=client.get(url,headers=A).json()
    assert status['job']['status']=='awaiting_review'
    original()
    assert client.post(url+'/review/resolve',headers=A).status_code==200
    final=client.post(url+'/finalize',headers=A,json={'predmet_id':pid})
    assert final.status_code==200 and final.json()['dokumenata_povezano']==1,final.text
    original()
    before=copy.deepcopy(db.tabele['predmet_dokumenti'])
    case=client.get('/api/predmeti/'+pid,headers=A)
    assert case.status_code==200
    [document]=case.json()['dokumenti']
    assert document['id']==before[0]['id']
    preview=client.get(f"/api/predmeti/{pid}/dokumenti/{document['id']}/preview",headers=A)
    assert preview.status_code==200
    for n in range(1,4):assert f'NIGHT SOURCE PAGE {n} ONLY' in preview.text
    original()
    assert db.tabele['predmet_dokumenti']==before
    assert client.get(url+'/original',headers=B).status_code==404
    # An observed case tombstone removes further original access, not the stored original or prior history.
    row=next(x for x in db.tabele['predmeti'] if x['id']==pid);row['brisanje_zapoceto']='2026-12-07T00:00:00Z'
    denied=client.get(url+'/original',headers=A)
    assert denied.status_code==404 and raw not in denied.content
    assert db.tabele['predmet_dokumenti']==before
