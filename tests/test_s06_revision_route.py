"""Ordinary HTTP route with inherited synthetic Auth/DB fixture, not real PG."""
import copy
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
