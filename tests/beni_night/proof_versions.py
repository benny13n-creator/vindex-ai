"""S08-07 receipt identity versus new source content version; immutable originals."""
import asyncio
import copy
import hashlib
import json
from tests.beni_night.paths import session_root
from pathlib import Path
from uuid import uuid4
from tests.test_osb002_solo_tok import solo,A,_novi_predmet
from tests.beni_night.support import receipt_storage

def test_replay_same_name_new_delivery_and_changed_source_do_not_overwrite(solo,monkeypatch):
    import fitz
    from shared.intake_worker import IntakeWorker
    from uploaded_doc.extractor import extract
    client,db=solo;receipt_storage(monkeypatch);_,pid=_novi_predmet(client,db)
    root=session_root()
    v1=(root/'runtime/frozen/extra/digital-three-pages.pdf').read_bytes()
    with fitz.open(stream=v1,filetype='pdf') as doc:
        doc[0].insert_text((55,550),'NIGHT APPROVED NEW SOURCE VERSION TWO')
        v2=doc.tobytes(no_new_id=True)
    events=[str(uuid4()) for _ in range(3)]
    frozen={'events':events,'same_filename':'same.pdf','v1_sha256':hashlib.sha256(v1).hexdigest(),'v2_sha256':hashlib.sha256(v2).hexdigest(),
            'expected_jobs':3,'expected_case_documents':2,'semantics':'new source content version, not a new legal approval or an inferred same-name revision chain'}
    (root/'evidence/S08-07-expectations.json').write_text(json.dumps(frozen,indent=2)+'\n',encoding='utf-8')
    monkeypatch.setattr(IntakeWorker,'_extract_text',staticmethod(extract))
    def upload(event,raw):
        r=client.post('/api/smart-intake/documents',headers=A,data={'receipt_ids':event},files=[('files',('same.pdf',raw,'application/pdf'))])
        assert r.status_code==202
        return r.json()['rezultati'][0]
    def finish(jid):
        assert asyncio.run(IntakeWorker(worker_id='night-versions')._tick())
        url=f'/api/smart-intake/jobs/{jid}'
        if client.get(url,headers=A).json()['job']['status']=='awaiting_review':
            assert client.post(url+'/review/resolve',headers=A).status_code==200
        f=client.post(url+'/finalize',headers=A,json={'predmet_id':pid})
        assert f.status_code==200,f.text
        return f.json()
    first=upload(events[0],v1);assert first['ok'];jid1=first['job_id'];finish(jid1)
    [original_doc]=copy.deepcopy(db.tabele['predmet_dokumenti'])
    count_storage=len(db.storage.sadrzaj)
    replay=upload(events[0],v1)
    assert replay['job_id']==jid1 and replay['already_submitted']
    assert len(db.tabele['intake_jobs'])==1 and len(db.storage.sadrzaj)==count_storage
    conflict=upload(events[0],v2)
    assert not conflict['ok'] and conflict['ishod']=='odbijeno'
    assert len(db.tabele['intake_jobs'])==1 and len(db.storage.sadrzaj)==count_storage
    delivery=upload(events[1],v1);assert delivery['ok'] and delivery['job_id']!=jid1
    finish(delivery['job_id'])
    assert db.tabele['predmet_dokumenti']==[original_doc]
    changed=upload(events[2],v2);assert changed['ok'];finish(changed['job_id'])
    assert len(db.tabele['intake_jobs'])==3 and len(db.tabele['predmet_dokumenti'])==2
    assert next(d for d in db.tabele['predmet_dokumenti'] if d['id']==original_doc['id'])==original_doc
    assert len({d['content_sha256'] for d in db.tabele['predmet_dokumenti']})==2
    for jid,raw in ((jid1,v1),(delivery['job_id'],v1),(changed['job_id'],v2)):
        r=client.get(f'/api/smart-intake/jobs/{jid}/original',headers=A)
        assert r.status_code==200 and r.content==raw
    for d in db.tabele['predmet_dokumenti']:assert d['predmet_id']==pid
