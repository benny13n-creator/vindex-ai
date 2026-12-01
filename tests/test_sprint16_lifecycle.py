import json,pytest
from tests.test_sprint07_email_ingress import lab
from tests.test_sprint15_ingress import configured,manual,delivery
from tests.test_sprint14_continuation import answer
from tests.test_osb002_solo_tok import A,solo
from tests.sprint16_disk import SQLiteRepository,create_schema

@pytest.fixture
def beni_lab(lab,monkeypatch,tmp_path):
    from shared import beni
    p=tmp_path/'beni.sqlite';create_schema(p);repo=SQLiteRepository(p)
    monkeypatch.setenv('VINDEX_BENI_ENABLED','1');monkeypatch.setattr(beni,'repository',lambda supa:repo)
    return lab,repo

def test_actual_saved_rule_manual_and_email_create_items_without_list_get(beni_lab,monkeypatch):
    lab,repo=beni_lab;conn,pid,engine,bank,rule=configured(lab,monkeypatch,occurrences=('o1',))
    jid,prep=manual(lab,pid);sid=prep['staging_id']
    rows=repo.list('uid-A');assert len(rows)==1 and rows[0]['task_id']==sid and rows[0]['payload']['state']=='WAITING_INPUT'
    assert rows[0]['payload']['instruction']['id']==rule['id']
    r=answer(lab[0],sid,prep['preparation']['rev'],{'poruka_klijenta':'SYNTHETIC message: molim pregled i dopunu.'});assert r.status_code==200,r.text
    lab[6]()
    rows=repo.list('uid-A');assert any(r['payload']['state']=='READY_FOR_REVIEW' for r in rows)
    assert any(r['payload']['kind']=='clarification' and not r['payload']['active'] for r in rows)
    data,other=delivery(lab,conn,engine)
    assert any(r['task_id']==data['staging_id'] and r['payload']['state']=='READY_FOR_REVIEW' for r in repo.list('uid-A'))
    assert len({r['task_id'] for r in repo.list('uid-A')})==2

def test_projection_failure_preserves_primary_result_and_reconciliation(beni_lab,monkeypatch):
    from shared import beni
    import asyncio
    lab,repo=beni_lab;_,pid,*_=configured(lab,monkeypatch)
    original=repo.insert
    monkeypatch.setattr(repo,'insert',lambda row:(_ for _ in ()).throw(OSError('synthetic disk failure')))
    jid,prep=manual(lab,pid);sid=prep['staging_id']
    assert lab[0].get('/api/staging/'+sid,headers=A).status_code==200 and repo.list('uid-A')==[]
    monkeypatch.setattr(repo,'insert',original)
    outcome=asyncio.run(beni.refresh_task(lab[1],'uid-A',sid));assert outcome['status']=='SYNCHRONIZED'
    assert repo.list('uid-A')[0]['task_id']==sid
