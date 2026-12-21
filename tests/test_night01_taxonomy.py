"""Independent explicit classification; no historical retagging."""
from tests.test_osb002_solo_tok import solo, A, B


def test_new_matter_preserves_separate_explicit_axes_and_own_party(solo):
    c,db=solo
    body={'naziv':'SYNTHETIC taxonomy A','postupak':'parnica','oblast':'radni_odnos',
          'zahtev':'naknada_stete','faza':'prvostepeni','nasa_stranka_ime':'Ana Test','nasa_stranka_uloga':'tuzilac'}
    r=c.post('/api/predmeti',headers=A,json=body)
    assert r.status_code==200,r.text
    p=r.json()['predmet']
    assert all(p.get(k)==v for k,v in body.items())
    second=c.post('/api/predmeti',headers=A,json={'naziv':'SYNTHETIC taxonomy B'})
    assert second.status_code==200,second.text
    assert all(second.json()['predmet'].get(k) is None for k in body if k!='naziv')
    assert c.get('/api/predmeti/'+p['id'],headers=A).json()['predmet']['zahtev']=='naknada_stete'


def test_wrong_role_rejected_before_matter_or_event_write(solo):
    c,db=solo
    before=(len(db.tabele['predmeti']),len(db.tabele['events']))
    r=c.post('/api/predmeti',headers=A,json={'naziv':'SYNTHETIC wrong role','postupak':'krivicni',
        'nasa_stranka_ime':'Ana Test','nasa_stranka_uloga':'tuzilac'})
    assert r.status_code==422
    assert (len(db.tabele['predmeti']),len(db.tabele['events']))==before


def test_changing_procedure_requires_new_role_and_preserves_other_matter(solo):
    c,db=solo
    p=c.post('/api/predmeti',headers=A,json={'naziv':'SYNTHETIC role change','postupak':'parnica',
        'nasa_stranka_ime':'Ana Test','nasa_stranka_uloga':'tuzilac'}).json()['predmet']
    denied=c.patch('/api/predmeti/'+p['id'],headers=A,json={'postupak':'krivicni'})
    assert denied.status_code==422
    assert c.get('/api/predmeti/'+p['id'],headers=A).json()['predmet']['postupak']=='parnica'
    accepted=c.patch('/api/predmeti/'+p['id'],headers=A,json={'postupak':'krivicni','nasa_stranka_uloga':'okrivljeni'})
    assert accepted.status_code==200
    other=c.post('/api/predmeti',headers=B,json={'naziv':'SYNTHETIC foreign role'}).json()['predmet']
    assert c.patch('/api/predmeti/'+other['id'],headers=A,json={'postupak':'parnica'}).status_code==404


def test_catalog_uses_normal_authenticated_route(solo):
    c,_=solo
    r=c.get('/api/predmeti/forma-opcije',headers=A)
    assert r.status_code==200 and r.json()['version']==1
    assert next(p for p in r.json()['procedures'] if p['value']=='krivicni')['roles'][0]['value']=='okrivljeni'
    assert c.get('/api/predmeti/forma-opcije',headers={'Authorization':'Bearer invalid'}).status_code==401


def test_no_historical_inference():
    from shared.case_taxonomy import validate
    assert validate({'tip':'radni_spor'},{'naziv':'old','tip':'radni_spor'})=={}


def test_source_creation_replay_does_not_replace_manual_taxonomy():
    import asyncio
    from unittest.mock import MagicMock,patch
    import pytest
    from fastapi import HTTPException
    from routers.smart_intake import FinalizeReq,_create_new_predmet_from_value_map
    body=FinalizeReq(postupak='parnica',oblast='radni_odnos')
    supa=MagicMock();supa.table.return_value.insert.return_value.execute.side_effect=RuntimeError('23505 duplicate key')
    supa.table.return_value.select.return_value.eq.return_value.eq.return_value.limit.return_value.execute.return_value.data=[
        {'id':'same-case','naziv':'SYNTHETIC existing','postupak':'parnica','oblast':'LATER MANUAL'}]
    with patch('routers.smart_intake._get_supa',return_value=supa),pytest.raises(HTTPException) as failure:
        asyncio.run(_create_new_predmet_from_value_map('actor',body,{},'dokument',{'id':'job'},None))
    assert failure.value.status_code==409


import pytest as _night_pytest
@_night_pytest.fixture(autouse=True)
def _night01_feature_on(monkeypatch):
    monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
