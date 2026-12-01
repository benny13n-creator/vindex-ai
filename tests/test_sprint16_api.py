import pytest
from tests.test_sprint16_lifecycle import beni_lab,lab,solo
from tests.test_sprint15_ingress import configured,manual
from tests.test_osb002_solo_tok import A,B

def test_personal_list_detail_count_read_and_current_matter_revocation(beni_lab,monkeypatch):
    lab,repo=beni_lab;k,db=lab[:2];_,pid,*_=configured(lab,monkeypatch);manual(lab,pid)
    allowed=k.get('/api/beni',headers=A);assert allowed.status_code==200,allowed.text
    body=allowed.json();assert body['count']==body['total_count']==1 and len(body['items'])==1
    item=body['items'][0];path='/api/beni/items/'+item['id']
    assert k.get(path,headers=A).status_code==200
    assert k.get(path+'/action',headers=A).json()['target_id']==item['task_id']
    assert k.get('/api/beni?limit=1&user_id=uid-A',headers=B).json()['total_count']==0
    for suffix in ('','/action'):
        r=k.get(path+suffix,headers=B);assert r.status_code==404 and pid not in r.text and item['predmet_naziv'] not in r.text
    assert k.post(path+'/read',headers=B,json={'version':item['version']}).status_code==404
    assert k.post(path+'/read',headers=A,json={'version':item['version'],'user_id':'uid-B'}).status_code==422
    assert k.post(path+'/read',headers=A,json={'version':item['version']}).json()['resolved'] is False
    manual(lab,pid)
    page1=k.get('/api/beni?limit=1&offset=0',headers=A).json();page2=k.get('/api/beni?limit=1&offset=1',headers=A).json()
    assert page1['total_count']==page2['total_count']==2 and len(page1['items'])==len(page2['items'])==1 and page1['items'][0]['id']!=page2['items'][0]['id']
    matter=next(r for r in db.tabele['predmeti'] if r['id']==pid);matter['user_id']='uid-B'
    for history in ('false','true'):
        r=k.get('/api/beni?history='+history,headers=A);assert r.status_code==200 and r.json()['count']==0 and item['predmet_naziv'] not in r.text
    assert k.get(path,headers=A).status_code in (403,404)
    assert k.post(path+'/read',headers=A,json={'version':item['version']}).status_code in (403,404)

def test_api_permission_timeout_and_store_failure_fail_closed(beni_lab,monkeypatch):
    lab,repo=beni_lab;k,db=lab[:2];_,pid,*_=configured(lab,monkeypatch);manual(lab,pid)
    assert k.get('/api/beni',headers=A).json()['count']==1
    from routers import multi_agent as ma
    async def timeout(*a):raise TimeoutError('synthetic source offline')
    monkeypatch.setattr(ma,'_zahtevaj_predmet',timeout)
    r=k.get('/api/beni',headers=A);assert r.status_code==503 and pid not in r.text

def test_disabled_api_never_opens_projection_store(solo,monkeypatch):
    k,db=solo;monkeypatch.delenv('VINDEX_BENI_ENABLED',raising=False)
    from shared import beni
    monkeypatch.setattr(beni,'repository',lambda s:(_ for _ in ()).throw(AssertionError('disabled DB access')))
    r=k.get('/api/beni',headers=A);assert r.status_code==200 and r.json()['enabled'] is False

def test_permission_timeout_on_detail_action_and_read_never_returns_prior_content(beni_lab,monkeypatch):
    lab,repo=beni_lab;k,db=lab[:2];_,pid,*_=configured(lab,monkeypatch);manual(lab,pid)
    item=k.get('/api/beni',headers=A).json()['items'][0];path='/api/beni/items/'+item['id']
    from routers import multi_agent as ma
    async def timeout(*args):raise TimeoutError('controlled permission boundary unavailable')
    monkeypatch.setattr(ma,'_zahtevaj_predmet',timeout)
    for suffix in ('','/action'):
        r=k.get(path+suffix,headers=A)
        assert r.status_code==503 and item['predmet_naziv'] not in r.text and pid not in r.text
    r=k.post(path+'/read',headers=A,json={'version':item['version']})
    assert r.status_code==503 and item['predmet_naziv'] not in r.text
    assert repo.get('uid-A',item['id'])['read_version']==0
