"""Saved N06 reads survive document outage, without relaxing matter authorization.

Actual API routes, explicit Auth/DB doubles; no schema/provider changes.
"""
import copy,json,hashlib
import pytest
from tests.test_osb002_solo_tok import solo,A,B
from tests.test_s06_instruction import fixture


def setup(solo,monkeypatch):
    import routers.drafting as drafting
    original=drafting._n06_izvori_svezi
    c,db,a,calls,command=fixture(solo,monkeypatch)
    monkeypatch.setattr(drafting,'_n06_izvori_svezi',original)
    b=copy.deepcopy(a);b['id']='s06-second';b['tekst']='PRIJEM B — neizmenjen, 18.000 dinara.'
    b['quality_detail']['n06_text_sha256']=hashlib.sha256(b['tekst'].encode()).hexdigest()
    b['quality_detail']['n06_client_reply']['tekst_sha256']=b['quality_detail']['n06_text_sha256']
    db.tabele['staging_memory'].append(b)
    monkeypatch.setenv('VINDEX_BENI_SOURCE_APPROVAL_ENABLED','1')
    monkeypatch.setenv('VINDEX_BENI_SOURCE_APPROVAL_MATTERS',json.dumps([a['predmet_id']]))
    return c,db,a,b,calls


def test_document_outage_keeps_authorized_case_and_both_saved_drafts(solo,monkeypatch):
    c,db,a,b,calls=setup(solo,monkeypatch);before=copy.deepcopy(db.tabele['staging_memory'])
    healthy=c.get('/api/predmeti/'+a['predmet_id'],headers=A);assert healthy.status_code==200
    db.greske['predmet_dokumenti']=RuntimeError('SYNTHETIC_DOCUMENT_OUTAGE')
    case=c.get('/api/predmeti/'+a['predmet_id'],headers=A)
    assert case.status_code==200,case.text
    assert case.json()['dokumenti_dostupni'] is False
    assert case.json()['procesni_dogadjaji'] is None
    for row in (a,b):
        response=c.get('/api/staging/'+row['id'],headers=A)
        assert response.status_code==200 and response.json()['tekst']==row['tekst']
        assert response.json()['client_reply']['stanje_izvora']=='PROMENJEN_ILI_NEDOSTUPAN'
    assert db.tabele['staging_memory']==before and calls==[]


@pytest.mark.parametrize('mode',['foreign','transferred','tombstone','auth_unavailable'])
def test_document_outage_never_grants_case_or_saved_draft_access(solo,monkeypatch,mode):
    c,db,a,b,calls=setup(solo,monkeypatch)
    db.greske['predmet_dokumenti']=RuntimeError('SYNTHETIC_DOCUMENT_OUTAGE')
    case=next(x for x in db.tabele['predmeti'] if x['id']==a['predmet_id']);headers=A
    if mode=='foreign':headers=B
    elif mode=='transferred':case['user_id']='uid-B'
    elif mode=='tombstone':case['brisanje_zapoceto']='2026-12-06T00:00:00Z'
    else:db.greske['predmeti']=RuntimeError('SYNTHETIC_AUTHORITY_DOWN')
    responses=[c.get('/api/predmeti/'+a['predmet_id'],headers=headers),c.get('/api/staging/'+a['id'],headers=headers)]
    assert all(r.status_code!=200 for r in responses)
    assert all(a['tekst'] not in r.text for r in responses) and calls==[]


def test_healthy_empty_and_default_off_retain_distinct_contracts(solo,monkeypatch):
    c,db,a,b,calls=setup(solo,monkeypatch)
    healthy=c.get('/api/predmeti/'+a['predmet_id'],headers=A)
    assert healthy.status_code==200 and healthy.json()['dokumenti']==[]
    db.greske['predmet_dokumenti']=RuntimeError('SYNTHETIC_DOCUMENT_OUTAGE')
    monkeypatch.setenv('VINDEX_BENI_SOURCE_APPROVAL_ENABLED','0')
    assert c.get('/api/predmeti/'+a['predmet_id'],headers=A).status_code==500
