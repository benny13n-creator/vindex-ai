import asyncio,pytest
from fastapi import HTTPException
from tests.test_sprint16_lifecycle import beni_lab,lab,solo
from tests.test_sprint15_ingress import configured,manual
from shared import beni

def test_empty_scope_pending_refresh_and_recovery_are_distinct(beni_lab,monkeypatch):
    lab,repo=beni_lab
    empty=asyncio.run(beni.view(lab[1],'uid-A'));assert empty['items']==[] and empty['coverage']=='COMPLETE_SUPPORTED_SCOPE'
    assert empty['last_successful_source_check'] and empty['synthetic_email_freshness'].startswith('UNKNOWN')
    assert 'ne potvrđuje ažurnost sandučeta' in empty['synthetic_email_freshness'] and 'Integracije' in empty['synthetic_email_freshness']
    assert 'nije povezan' not in empty['synthetic_email_freshness']
    _,pid,*_=configured(lab,monkeypatch)
    original=repo.insert;monkeypatch.setattr(repo,'insert',lambda r:(_ for _ in ()).throw(OSError('controlled store failure')))
    _,prep=manual(lab,pid)
    pending=asyncio.run(beni.view(lab[1],'uid-A'));assert pending['items']==[] and pending['coverage']=='REFRESH_REQUIRED'
    monkeypatch.setattr(repo,'insert',original)
    assert asyncio.run(beni.reconcile(lab[1],'uid-A'))['business_jobs_started']==0
    recovered=asyncio.run(beni.view(lab[1],'uid-A'));assert recovered['coverage']=='COMPLETE_SUPPORTED_SCOPE' and recovered['count']==1
    assert recovered['last_successful_source_check']!=recovered['last_received_change']
    assert recovered['synthetic_email_freshness']==empty['synthetic_email_freshness']

def test_store_and_source_failure_never_masquerade_as_empty_success(beni_lab,monkeypatch):
    lab,repo=beni_lab;_,pid,*_=configured(lab,monkeypatch);manual(lab,pid)
    original=repo.list;monkeypatch.setattr(repo,'list',lambda uid:(_ for _ in ()).throw(OSError('store unavailable')))
    with pytest.raises(HTTPException) as error:asyncio.run(beni.view(lab[1],'uid-A'))
    assert error.value.status_code==503
    monkeypatch.setattr(repo,'list',original)
    from routers import multi_agent as ma
    async def unavailable(*a):raise TimeoutError('permission source timeout')
    monkeypatch.setattr(ma,'_zahtevaj_predmet',unavailable)
    with pytest.raises(HTTPException) as error:asyncio.run(beni.view(lab[1],'uid-A'))
    assert error.value.status_code==503 and 'nema obaveza' in error.value.detail

def test_waiting_without_question_is_unknown_not_complete():
    from tests.test_sprint16_readiness import source
    p=source();p['quality_detail']['preparation']['questions']=[]
    with pytest.raises(beni.SourceUnavailable):beni.derive(p)
