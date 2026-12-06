"""S07 ordinary deadline API/decision chain; inherited Auth/DB fixture doubles."""
import hashlib,json
from uuid import uuid4
import pytest
from tests.test_n4_ispravka_roka import lanac,solo,A,B,_predlog
from shared import rokovi
from shared.rok_potvrda import odluke,STANJE_POTVRDJEN

def source(lanac,monkeypatch):
    c,b=lanac;pid=str(uuid4());rid=str(uuid4());did=str(uuid4())
    _predlog(b,rid=rid,pid=pid)
    row=next(x for x in b.tabele['predmet_hronologija'] if x['id']==rid);row['dokument_id']=did
    doc={'id':did,'user_id':'uid-A','predmet_id':pid,'naziv_fajla':'Resenje.pdf','content_sha256':hashlib.sha256(b'SYNTHETIC_ORIGINAL').hexdigest(),'tekst_sadrzaj':'SINTETIČKO rešenje: obaveza za pregled.'}
    b.tabele.setdefault('predmet_dokumenti',[]).append(doc)
    monkeypatch.setenv('VINDEX_BENI_SOURCE_APPROVAL_ENABLED','1');monkeypatch.setenv('VINDEX_BENI_SOURCE_APPROVAL_MATTERS',json.dumps([pid]))
    return c,b,row,doc

def view(c,row):
    r=c.get('/api/rokovi/kandidati',params={'predmet_id':row['predmet_id']},headers=A)
    assert r.status_code==200,r.text
    return next(x for x in r.json()['rokovi'] if x['id']==row['id'])

def confirm(c,row):
    current=view(c,row)
    return c.post('/api/rokovi/'+row['id']+'/potvrdi',json={'source_snapshot_sha256':current.get('source_snapshot_sha256')},headers=A)

def test_stale_source_blocks_all_external_consumers_without_erasing_confirmation(lanac,monkeypatch):
    c,b,row,doc=source(lanac,monkeypatch)
    r=confirm(c,row);assert r.status_code==200,r.text
    decisions=odluke([row['id']],True)
    assert decisions[row['id']]==STANJE_POTVRDJEN
    assert rokovi.sme_pristupiti({'id':row['id']},decisions,potrosac=rokovi.POTROSAC_AKCIJA)
    before=len(b.tabele['audit_immutable'])
    doc['tekst_sadrzaj']+=' Izvor je promenjen, isto ime i isti raw-file hash.'
    for consumer in (rokovi.POTROSAC_AKCIJA,rokovi.POTROSAC_IZVOZ_SPOLJA,rokovi.POTROSAC_KLIJENT):
        assert not rokovi.sme_pristupiti({'id':row['id']},decisions,potrosac=consumer)
    assert rokovi.sme_pristupiti({'id':row['id']},decisions,potrosac=rokovi.POTROSAC_INTERNI)
    assert odluke([row['id']],True)[row['id']]==STANJE_POTVRDJEN
    assert len(b.tabele['audit_immutable'])==before
    assert view(c,row)['source_approval_current'] is False


@pytest.mark.parametrize('change',['text','file_hash','same_name_replacement','case_link','missing_source','source_check_error'])
def test_source_changes_or_uncertainty_stop_external_effects(lanac,monkeypatch,change):
    c,b,row,doc=source(lanac,monkeypatch)
    assert confirm(c,row).status_code==200
    decisions=odluke([row['id']],True);before=len(b.tabele['audit_immutable'])
    if change=='text':doc['tekst_sadrzaj']+=' SINTETIČKA DOPUNA'
    elif change=='file_hash':doc['content_sha256']='b'*64
    elif change=='same_name_replacement':
        b.tabele['predmet_dokumenti'].remove(doc);b.tabele['predmet_dokumenti'].append({**doc,'id':str(uuid4())})
    elif change=='case_link':doc['predmet_id']=str(uuid4())
    elif change=='missing_source':b.tabele['predmet_dokumenti'].remove(doc)
    else:b.greske['predmet_dokumenti']=RuntimeError('SYNTHETIC_UNAVAILABLE')
    assert not rokovi.sme_pristupiti({'id':row['id']},decisions,potrosac=rokovi.POTROSAC_AKCIJA)
    assert not rokovi.sme_pristupiti({'id':row['id']},decisions,potrosac=rokovi.POTROSAC_IZVOZ_SPOLJA)
    assert len(b.tabele['audit_immutable'])==before and decisions[row['id']]==STANJE_POTVRDJEN

@pytest.mark.parametrize('change',['text','date','description'])
def test_old_display_snapshot_cannot_approve_changed_basis(lanac,monkeypatch,change):
    c,b,row,doc=source(lanac,monkeypatch);token=view(c,row)['source_snapshot_sha256']
    before=len(b.tabele.get('audit_immutable',[]))
    if change=='text':doc['tekst_sadrzaj']+=' NOVA VERZIJA'
    elif change=='date':row['datum_iso']='2030-01-01'
    else:row['dogadjaj']='Druga pravna radnja pod istim ID-jem'
    response=c.post('/api/rokovi/'+row['id']+'/potvrdi',json={'source_snapshot_sha256':token},headers=A)
    assert response.status_code==409 and response.headers['x-vindex-source-reason']=='SOURCE_CHANGED'
    assert len(b.tabele.get('audit_immutable',[]))==before

def test_missing_snapshot_no_binding_and_legacy_confirmation_fail_closed(lanac,monkeypatch):
    c,b,row,doc=source(lanac,monkeypatch)
    assert c.post('/api/rokovi/'+row['id']+'/potvrdi',json={},headers=A).status_code==409
    import shared.rok_potvrda as decision
    import asyncio
    assert asyncio.run(decision.potvrdi_rok(row['id'],'uid-A'))
    assert odluke([row['id']],True)[row['id']]==STANJE_POTVRDJEN
    assert not rokovi.sme_pristupiti({'id':row['id']},odluke([row['id']]),potrosac=rokovi.POTROSAC_AKCIJA)
    assert confirm(c,row).status_code==200
    assert rokovi.sme_pristupiti({'id':row['id']},odluke([row['id']]),potrosac=rokovi.POTROSAC_AKCIJA)

def test_rejection_remains_absorbing_and_fresh_review_keeps_history(lanac,monkeypatch):
    c,b,row,doc=source(lanac,monkeypatch)
    assert confirm(c,row).status_code==200
    old_binding=b.tabele['audit_immutable'][-1]['metadata']['source_binding_v1']
    doc['tekst_sadrzaj']+=' Tačan novi dokaz za ponovni pregled.'
    assert confirm(c,row).status_code==200
    confirmations=[x for x in b.tabele['audit_immutable'] if x['action']=='rok_potvrdjen']
    assert len(confirmations)==2 and confirmations[0]['metadata']['source_binding_v1']==old_binding
    assert confirmations[0]['metadata']['source_binding_v1']!=confirmations[1]['metadata']['source_binding_v1']
    assert c.post('/api/rokovi/'+row['id']+'/odbij',json={},headers=A).status_code==200
    before=len(b.tabele['audit_immutable'])
    assert confirm(c,row).status_code==409 and len(b.tabele['audit_immutable'])==before
    assert not rokovi.sme_pristupiti({'id':row['id']},{row['id']:STANJE_POTVRDJEN},potrosac=rokovi.POTROSAC_AKCIJA)

def test_revoked_case_access_hides_candidate_and_foreign_confirmation_fails(lanac,monkeypatch):
    c,b,row,doc=source(lanac,monkeypatch)
    assert confirm(c,row).status_code==200
    assert c.post('/api/rokovi/'+row['id']+'/potvrdi',json={},headers=B).status_code==404
    case=next(x for x in b.tabele['predmeti'] if x['id']==row['predmet_id']);case['user_id']='uid-B'
    listing=c.get('/api/rokovi/kandidati',params={'predmet_id':row['predmet_id']},headers=A)
    assert listing.status_code==200 and listing.json()['rokovi']==[]
    assert row['dogadjaj'] not in listing.text
    assert not rokovi.sme_pristupiti({'id':row['id']},{row['id']:STANJE_POTVRDJEN},potrosac=rokovi.POTROSAC_AKCIJA)


def test_same_snapshot_replay_and_source_binding_minimization(lanac,monkeypatch):
    c,b,row,doc=source(lanac,monkeypatch)
    assert confirm(c,row).status_code==200
    before=len(b.tabele['audit_immutable'])
    assert confirm(c,row).status_code==200 and len(b.tabele['audit_immutable'])==before
    binding=next(x for x in b.tabele['audit_immutable'] if x['action']=='rok_potvrdjen')['metadata']['source_binding_v1']
    serialized=json.dumps(binding,ensure_ascii=False)
    assert doc['tekst_sadrzaj'] not in serialized and row['dogadjaj'] not in serialized
    assert binding['source']['text_sha256']==hashlib.sha256(doc['tekst_sadrzaj'].encode()).hexdigest()

def test_correction_carries_exact_source_and_remains_one_new_obligation(lanac,monkeypatch):
    from datetime import date,timedelta
    c,b,row,doc=source(lanac,monkeypatch)
    token=view(c,row)['source_snapshot_sha256'];target=(date.fromisoformat(row['datum_iso'])+timedelta(days=2)).isoformat()
    response=c.post('/api/rokovi/'+row['id']+'/ispravi',json={'datum_iso':target,'source_snapshot_sha256':token},headers=A)
    assert response.status_code==200,response.text
    new_id=response.json()['rok_id'];rows=b.tabele['predmet_hronologija']
    assert len(rows)==2 and new_id!=row['id'] and response.json()['source_approval_current'] is True
    assert odluke([row['id']],True)[row['id']]=='REJECTED'
    assert rokovi.sme_pristupiti({'id':new_id},odluke([new_id]),potrosac=rokovi.POTROSAC_AKCIJA)
    doc['tekst_sadrzaj']+=' NOVA REVIZIJA'
    assert not rokovi.sme_pristupiti({'id':new_id},odluke([new_id]),potrosac=rokovi.POTROSAC_AKCIJA)
    assert len(b.tabele['predmet_hronologija'])==2

def test_scope_configuration_failure_is_not_permission(lanac,monkeypatch):
    c,b,row,doc=source(lanac,monkeypatch)
    assert confirm(c,row).status_code==200
    monkeypatch.setenv('VINDEX_BENI_SOURCE_APPROVAL_MATTERS','not-json')
    assert not rokovi.sme_pristupiti({'id':row['id']},odluke([row['id']]),potrosac=rokovi.POTROSAC_AKCIJA)
    listing=c.get('/api/rokovi/kandidati',headers=A)
    assert listing.status_code==200 and listing.json()['rokovi']==[] and listing.json()['provera_izvora_dostupna'] is False


def test_source_changes_between_validation_and_audit_append_never_qualifies_new_source(lanac,monkeypatch):
    import routers.rok_odluka as route
    c,b,row,doc=source(lanac,monkeypatch)
    token=view(c,row)['source_snapshot_sha256'];writer=route.potvrdi_rok
    async def changed(*args,**kwargs):
        doc['tekst_sadrzaj']+=' SINTETICKA PROMENA U PROZORU PRE UPISA'
        return await writer(*args,**kwargs)
    monkeypatch.setattr(route,'potvrdi_rok',changed)
    response=c.post('/api/rokovi/'+row['id']+'/potvrdi',json={'source_snapshot_sha256':token},headers=A)
    assert response.status_code==200 and response.json()['odluka_zabelezena'] is True
    assert response.json()['source_approval_current'] is False
    assert odluke([row['id']],True)[row['id']]=='CONFIRMED'
    assert not rokovi.sme_pokrenuti_obavezu({'id':row['id']},{row['id']})
    assert len([x for x in b.tabele['audit_immutable'] if x['action']=='rok_potvrdjen'])==1
