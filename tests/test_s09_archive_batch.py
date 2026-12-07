"""S09: explicit existing matter must survive ordinary batch orchestration."""
import asyncio
from uuid import uuid4
from tests.test_osb002_solo_tok import solo,A,B
from tests.beni_night.support import receipt_storage

def receive(c,h,raw):
    r=c.post('/api/smart-intake/documents',headers=h,data={'receipt_ids':str(uuid4())},files=[('files',('same.txt',raw,'text/plain'))])
    assert r.status_code==202
    return r.json()['rezultati'][0]['job_id']

def prepared(c,db,monkeypatch):
    receipt_storage(monkeypatch)
    p=c.post('/api/predmeti',headers=A,json={'naziv':'S09 A/TEST-01','tip':'parnicni','opis':'SYNTHETIC ONLY'}).json()['predmet']['id']
    from shared.intake_worker import IntakeWorker
    jobs=[]
    for n in range(3):
        jid=receive(c,A,('SYNTHETIC S09 DISTINCT SOURCE '+str(n)).encode());jobs.append(jid)
        assert asyncio.run(IntakeWorker(worker_id='s09-batch')._tick())
        assert c.post('/api/smart-intake/jobs/'+jid+'/review/resolve',headers=A).status_code==200
    return p,jobs

def test_batch_preserves_explicit_matter_and_same_result_after_replay(solo,monkeypatch):
    c,db=solo;p,jobs=prepared(c,db,monkeypatch)
    before_cases={x['id'] for x in db.tabele['predmeti']}
    r=c.post('/api/smart-intake/jobs/finalize-batch',headers=A,json={'job_ids':jobs,'predmet_id':p})
    assert r.status_code==200
    assert set(x['predmet_id'] for x in r.json()['predmeti_pogodjeni'])=={p},'BATCH_LOST_EXPLICIT_MATTER'
    saved={x['id'] for x in db.tabele['predmet_dokumenti']}
    assert len(saved)==3 and all(x['predmet_id']==p for x in db.tabele['predmet_dokumenti'])
    assert {x['id'] for x in db.tabele['predmeti']}==before_cases
    before_vectors=len(db.vektori)
    replay=c.post('/api/smart-intake/jobs/finalize-batch',headers=A,json={'job_ids':list(reversed(jobs)),'predmet_id':p})
    assert replay.status_code==200 and replay.json()['uspesno_finalizovano']==3
    assert saved=={x['id'] for x in db.tabele['predmet_dokumenti']} and len(db.vektori)==before_vectors
    read=c.get('/api/predmeti/'+p,headers=A)
    assert read.status_code==200 and {x['id'] for x in read.json()['dokumenti']}==saved
    assert c.get('/api/predmeti/'+p,headers=B).status_code==404

def test_batch_cannot_attach_to_another_owner(solo,monkeypatch):
    c,db=solo;p,jobs=prepared(c,db,monkeypatch)
    foreign=c.post('/api/predmeti',headers=B,json={'naziv':'S09 B/TEST-01','tip':'parnicni'}).json()['predmet']['id']
    before={x['id'] for x in db.tabele['predmeti']}
    r=c.post('/api/smart-intake/jobs/finalize-batch',headers=A,json={'job_ids':jobs,'predmet_id':foreign})
    assert r.status_code==200 and r.json()['uspesno_finalizovano']==0
    assert not db.tabele['predmet_dokumenti'] and {x['id'] for x in db.tabele['predmeti']}==before
    valid=c.post('/api/smart-intake/jobs/finalize-batch',headers=A,json={'job_ids':jobs,'predmet_id':p})
    assert valid.status_code==200 and valid.json()['uspesno_finalizovano']==3
    assert all(x['predmet_id']==p for x in db.tabele['predmet_dokumenti'])

def test_explicit_empty_target_never_means_create_new_case(solo,monkeypatch):
    c,db=solo;p,jobs=prepared(c,db,monkeypatch)
    before={x['id'] for x in db.tabele['predmeti']}
    r=c.post('/api/smart-intake/jobs/finalize-batch',headers=A,json={'job_ids':jobs,'predmet_id':''})
    assert r.status_code==422 and not db.tabele['predmet_dokumenti']
    assert {x['id'] for x in db.tabele['predmeti']}==before


def test_case_download_reopens_exact_received_original_after_batch(solo,monkeypatch):
    c,db=solo;p,jobs=prepared(c,db,monkeypatch)
    saved=c.post('/api/smart-intake/jobs/finalize-batch',headers=A,json={'job_ids':jobs,'predmet_id':p})
    assert saved.status_code==200 and saved.json()['uspesno_finalizovano']==3
    doc=db.tabele['predmet_dokumenti'][0];source=doc['source_intake_job_id']
    original=c.get('/api/smart-intake/jobs/'+source+'/original',headers=A)
    assert original.status_code==200
    result=c.get('/api/predmeti/'+p+'/dokumenti/'+doc['id']+'/download',headers=A)
    assert result.status_code==200 and result.content==original.content,'ARCHIVE_ORIGINAL_NOT_REOPENABLE'
    assert c.get('/api/predmeti/'+p+'/dokumenti/'+doc['id']+'/download',headers=B).status_code==404


def test_case_download_refuses_source_from_another_matter_without_fetch(solo,monkeypatch):
    c,db=solo;p,jobs=prepared(c,db,monkeypatch)
    assert c.post('/api/smart-intake/jobs/finalize-batch',headers=A,json={'job_ids':jobs,'predmet_id':p}).json()['uspesno_finalizovano']==3
    doc=db.tabele['predmet_dokumenti'][0]
    source=next(j for j in db.tabele['intake_jobs'] if j['id']==doc['source_intake_job_id'])
    source['predmet_id']='different-matter'
    from shared.intake_worker import worker
    async def forbidden(*args):raise AssertionError('WRONG_SOURCE_FETCHED')
    monkeypatch.setattr(worker,'_download_and_decrypt',forbidden)
    result=c.get('/api/predmeti/'+p+'/dokumenti/'+doc['id']+'/download',headers=A)
    assert result.status_code==404 and b'SYNTHETIC S09' not in result.content
