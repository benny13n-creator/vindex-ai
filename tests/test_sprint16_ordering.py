from tests.s17_artifacts import sprint_artifacts
import asyncio,threading,json,os
from pathlib import Path
from tests.test_sprint16_lifecycle import beni_lab,lab,solo
from tests.test_sprint15_ingress import configured,manual
from shared import beni
from shared.beni_contract import Change

def test_repeated_older_and_conflicting_event_rereads_current_source(beni_lab,monkeypatch):
    lab,repo=beni_lab;_,pid,*_=configured(lab,monkeypatch);_,p=manual(lab,pid);sid=p['staging_id']
    c=Change(event_id='same-event',user_id='uid-A',matter_id=pid,task_id=sid,source_revision=1,kind='TASK_CHANGED')
    assert asyncio.run(beni.apply_change(lab[1],c))['status']=='SYNCHRONIZED'
    before=repo.list('uid-A')[0];assert asyncio.run(beni.apply_change(lab[1],c))['status']=='SYNCHRONIZED'
    assert repo.list('uid-A')[0]==before
    conflict=c.model_copy(update={'source_revision':2})
    assert asyncio.run(beni.apply_change(lab[1],conflict))['status']=='EVENT_CONFLICT'
    raw=next(r for r in lab[1].tabele['staging_memory'] if r['id']==sid)
    raw['quality_detail']['preparation']['rev']=2
    assert asyncio.run(beni.refresh_task(lab[1],'uid-A',sid))['status']=='SYNCHRONIZED'
    newest=repo.list('uid-A')[0];assert newest['payload']['source']['task_revision']==2
    assert asyncio.run(beni.apply_change(lab[1],c))['status']=='SYNCHRONIZED'
    assert repo.list('uid-A')[0]==newest

def test_two_tasks_same_matter_and_identical_new_delivery_remain_distinct(beni_lab,monkeypatch):
    lab,repo=beni_lab;_,pid,*_=configured(lab,monkeypatch)
    j1,p1=manual(lab,pid);j2,p2=manual(lab,pid)
    assert j1!=j2 and p1['staging_id']!=p2['staging_id']
    rows=repo.list('uid-A');assert len(rows)==2 and len({r['id'] for r in rows})==2 and {r['predmet_id'] for r in rows}=={pid}
    assert {r['task_id'] for r in rows}=={p1['staging_id'],p2['staging_id']}

def test_controlled_parallel_cas_loser_rereads_without_duplicate_or_rollback(beni_lab,monkeypatch):
    lab,repo=beni_lab;_,pid,*_=configured(lab,monkeypatch);_,p=manual(lab,pid);sid=p['staging_id']
    raw=next(r for r in lab[1].tabele['staging_memory'] if r['id']==sid);raw['quality_detail']['preparation']['rev']=2
    original=repo.cas;barrier=threading.Barrier(2);lock=threading.Lock();events=[]
    def overlap(*args):
        with lock:events.append('CAS_ENTERED');count=len(events)
        if count<=2:barrier.wait(timeout=8)
        return original(*args)
    monkeypatch.setattr(repo,'cas',overlap)
    async def both():return await asyncio.gather(beni.refresh_task(lab[1],'uid-A',sid),beni.refresh_task(lab[1],'uid-A',sid))
    results=asyncio.run(both());assert all(r['status']=='SYNCHRONIZED' for r in results)
    rows=repo.list('uid-A');assert len(rows)==1 and rows[0]['version']==2 and rows[0]['payload']['source']['task_revision']==2
    assert events[:2]==['CAS_ENTERED','CAS_ENTERED']
    (Path(os.environ['VX_TEST_ARTIFACTS'])/'controlled-cas.json').write_text(json.dumps({'events':events,'results':results,'row_version':rows[0]['version']}))
