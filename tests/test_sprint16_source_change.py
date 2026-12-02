from tests.s17_artifacts import sprint_artifacts
import asyncio,json,os
from pathlib import Path
from tests.test_sprint16_lifecycle import beni_lab,lab,solo
from tests.test_sprint15_ingress import configured,manual
from tests.test_sprint14_continuation import answer
from tests.test_osb002_solo_tok import A
from shared import beni

def test_real_edit_and_source_correction_refresh_only_derived_state_preserve_r3(beni_lab,monkeypatch):
    lab,repo=beni_lab;k,db=lab[:2];_,pid,*_=configured(lab,monkeypatch)
    jid,prep=manual(lab,pid);sid=prep['staging_id']
    assert answer(k,sid,prep['preparation']['rev'],{'poruka_klijenta':'SYNTHETIC message: potreban odgovor.'}).status_code==200;lab[6]()
    parent=k.get('/api/staging/'+sid,headers=A).json();did=parent['preparation']['result_id'];original=k.get('/api/staging/'+did,headers=A).json();current=original
    additions=['\nS16 ADVOKAT: prva izmena; tačno.','\nS16 ADVOKAT: druga izmena — pitanje?']
    for edit in additions:
        r=k.patch('/api/staging/'+did+'/tekst',headers=A,json={'tekst':current['tekst']+edit,'sha256':current['sha256'],'rev':current['rev']});assert r.status_code==200,r.text
        current=k.get('/api/staging/'+did,headers=A).json()
    assert current['rev']==3 and current['tekst']==original['tekst']+''.join(additions)
    review=next(r for r in repo.list('uid-A') if r['task_id']==sid and r['payload']['kind']=='review');assert review['payload']['source']['result_revision']==3
    _,second=manual(lab,pid);second_id=next(r['id'] for r in repo.list('uid-A') if r['task_id']==second['staging_id'])
    doc=next(d for d in db.tabele['intake_documents'] if d['intake_job_id']==jid)
    entity=next(e for e in db.tabele['extracted_entities'] if e['document_id']==doc['id'])
    corrected=k.post('/api/smart-intake/entities/'+entity['id']+'/correct',headers=A,json={'corrected_value':'S16 SYNTHETIC dopuna izvora v2','reason':'controlled S16 source revision'});assert corrected.status_code==200,corrected.text
    assert corrected.json()['beni_sync']=='SYNCHRONIZED'
    after=repo.get('uid-A',review['id']);assert after['payload']['state']=='STALE' and after['version']>review['version']
    assert repo.get('uid-A',second_id)['task_id']==second['staging_id']
    saved=k.get('/api/staging/'+did,headers=A).json();assert saved['tekst']==current['tekst'] and saved['rev']==3 and len(saved['revisions'])==3
    assert saved['client_reply']['stanje_izvora']=='PROMENJEN_ILI_NEDOSTUPAN'
    count=len(lab[5]);asyncio.run(beni.refresh_task(db,'uid-A',sid));assert len(lab[5])==count
    (Path(os.environ['VX_TEST_ARTIFACTS'])/'source-revision-proof.json').write_text(json.dumps({'task':sid,'review_item':after['id'],'before_version':review['version'],'after_version':after['version'],'result_revision':saved['rev'],'text_preserved':saved['tekst']==current['tekst'],'second_item':second_id}))
