"""Ordinary HTTP route with inherited synthetic Auth/DB fixture, not real PG."""
import copy,json
import pytest
from tests.test_osb002_solo_tok import solo,A,B,_novi_predmet
from tests.test_draft_revision_diff import revision

def test_diff_is_current_owner_read_only_and_default_off(solo,monkeypatch):
    client,db=solo
    _,matter=_novi_predmet(client,db)
    a,b=revision(1,'Prvi sačuvani tekst.'),revision(2,'Izmenjeni tekst.')
    db.tabele.setdefault('staging_memory',[]).append({'id':'s06-draft','user_id':'uid-A','predmet_id':matter,
      'tip':'odgovor_klijentu','status':'pending','tekst':b['tekst'],'quality_detail':{
      'n06_rev':2,'n06_text_sha256':b['sha256'],'n06_client_reply':{'rev':2,'tekst_sha256':b['sha256']},'revision_history':[a]}})
    url='/api/staging/s06-draft/revisions/diff?base_rev=1&target_rev=2'
    assert client.get(url,headers=A).status_code==404
    monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_ENABLED','1')
    monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_MATTERS',json.dumps([matter]))
    before=copy.deepcopy(db.tabele['staging_memory'])
    response=client.get(url,headers=A)
    assert response.status_code==200,response.text
    assert response.json()['base']==a and response.json()['target']==b
    assert response.headers['cache-control']=='no-store'
    assert client.get(url,headers=B).status_code==404
    current=next(x for x in db.tabele['predmeti'] if x['id']==matter)
    current['user_id']='uid-B'
    assert client.get(url,headers=A).status_code==404
    assert db.tabele['staging_memory']==before


@pytest.mark.parametrize('scope',[None,'[]','{}','["*"]','[null]','not-json'])
def test_global_diff_flag_without_valid_matter_scope_does_not_activate(solo,monkeypatch,scope):
    client,db=solo
    _,matter=_novi_predmet(client,db)
    a,b=revision(1,'Prvi sintetički tekst.'),revision(2,'Drugi sintetički tekst.')
    db.tabele.setdefault('staging_memory',[]).append({'id':'scope-draft','user_id':'uid-A','predmet_id':matter,
      'tip':'odgovor_klijentu','status':'pending','tekst':b['tekst'],'quality_detail':{
      'n06_rev':2,'n06_text_sha256':b['sha256'],'n06_client_reply':{'rev':2,'tekst_sha256':b['sha256']},'revision_history':[a]}})
    monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_ENABLED','1')
    if scope is None:monkeypatch.delenv('VINDEX_BENI_DRAFT_REVISIONS_MATTERS',raising=False)
    else:monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_MATTERS',scope)
    before=copy.deepcopy(db.tabele)
    response=client.get('/api/staging/scope-draft/revisions/diff?base_rev=1&target_rev=2',headers=A)
    assert response.status_code==404,response.text
    detail=client.get('/api/staging/scope-draft',headers=A)
    assert detail.status_code==200
    assert detail.json()['revision_diff_available'] is False
    assert db.tabele==before


def test_canary_scope_allows_both_drafts_but_not_another_owned_matter(solo,monkeypatch):
    client,db=solo
    _,matter=_novi_predmet(client,db)
    created=client.post('/api/predmeti',headers=A,json={
        'naziv':'Drugi sintetički predmet van canary opsega','tip':'Radni spor','opis':'Kontrola opsega.'})
    assert created.status_code==200,created.text
    other=created.json()['predmet']['id']
    assert matter!=other
    a,b=revision(1,'Iznos 18.000 dinara.'),revision(2,'Iznos 20.000 dinara.')
    for sid,pid in [('canary-A',matter),('canary-B',matter),('outside-canary',other)]:
        db.tabele.setdefault('staging_memory',[]).append({'id':sid,'user_id':'uid-A','predmet_id':pid,
          'tip':'odgovor_klijentu','status':'pending','tekst':b['tekst'],'quality_detail':{
          'n06_rev':2,'n06_text_sha256':b['sha256'],'n06_client_reply':{'rev':2,'tekst_sha256':b['sha256']},'revision_history':[a]}})
    monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_ENABLED','1')
    monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_MATTERS',json.dumps([matter]))
    before=copy.deepcopy(db.tabele)
    for sid in ('canary-A','canary-B'):
        response=client.get('/api/staging/'+sid+'/revisions/diff?base_rev=1&target_rev=2',headers=A)
        assert response.status_code==200,response.text
        assert response.json()['base']==a and response.json()['target']==b
        assert client.get('/api/staging/'+sid,headers=A).json()['revision_diff_available'] is True
        assert client.get('/api/staging/'+sid+'/revisions/diff?base_rev=1&target_rev=2',headers=B).status_code==404
    assert client.get('/api/staging/outside-canary',headers=A).status_code==200
    assert client.get('/api/staging/outside-canary',headers=A).json()['revision_diff_available'] is False
    assert client.get('/api/staging/outside-canary/revisions/diff?base_rev=1&target_rev=2',headers=A).status_code==404
    monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_MATTERS',json.dumps([other]))
    assert client.get('/api/staging/canary-A/revisions/diff?base_rev=1&target_rev=2',headers=A).status_code==404
    monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_MATTERS',json.dumps([matter]))
    import routers.drafting as drafting
    original=drafting.staging_jedan
    async def change_scope_before_final_read(*args,**kwargs):
        monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_MATTERS',json.dumps([other]))
        return await original(*args,**kwargs)
    monkeypatch.setattr(drafting,'staging_jedan',change_scope_before_final_read)
    assert client.get('/api/staging/canary-A/revisions/diff?base_rev=1&target_rev=2',headers=A).status_code==404
    assert db.tabele==before
