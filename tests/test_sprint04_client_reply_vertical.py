"""Sprint04 adversarial checks through actual routes, synthetic DB/auth/provider boundaries."""
from concurrent.futures import ThreadPoolExecutor
import threading
import pytest
from tests.test_osb002_solo_tok import A,B,solo
from tests.test_n07_decision_integrity import _case_with_reviewed_source,_install_provider,_draft_request
from tests.test_n06_client_reply import _resp,LAWYER_TASK,CLIENT_MESSAGE

@pytest.mark.parametrize('failure',[TimeoutError,ConnectionError])
def test_s04_provider_failure_does_not_fabricate_or_charge(solo,monkeypatch,failure):
    k,db=solo;matter,_,_=_case_with_reviewed_source(k,db)
    module,calls,drain=_install_provider(monkeypatch,db)
    attempts=[]
    def unavailable(*args):
        attempts.append(1);raise failure('S04 synthetic unavailable')
    monkeypatch.setattr(module,'_pozovi_agent_api',unavailable)
    stages=len(db.tabele.get('staging_memory',[]));charges=len(db.naplate)
    response=_draft_request(k,matter)
    assert response.status_code==503 and response.json().get('detail') and 'S04 synthetic unavailable' not in response.text
    drain()
    assert len(attempts)==1
    assert len(db.tabele.get('staging_memory',[]))==stages
    assert len(db.naplate)==charges

@pytest.mark.parametrize('target',['foreign','missing'])
def test_s04_unauthorized_or_missing_matter_never_reaches_provider(solo,monkeypatch,target):
    k,db=solo;matter,_,_=_case_with_reviewed_source(k,db)
    module,calls,drain=_install_provider(monkeypatch,db)
    response=k.post('/api/agents/run',json={'agent':'drafting','namena':'odgovor_klijentu','task':LAWYER_TASK,'poruka_klijenta':CLIENT_MESSAGE,'predmet_id':matter if target=='foreign' else 's04-not-a-matter','user_id':'uid-A'},headers=B if target=='foreign' else A)
    assert response.status_code in ((403,404) if target=='foreign' else (503,)),response.text
    assert calls==[]
    assert not db.odlozeni


def test_s04_two_overlapping_jobs_keep_matter_and_source_scope(solo,monkeypatch):
    k,db=solo;first,doc1,_=_case_with_reviewed_source(k,db)
    response=k.post('/api/predmeti',json={'naziv':'S04 second matter','tip':'Radni spor','opis':'Synthetic B source'},headers=A)
    assert response.status_code==200,response.text
    second=response.json()['predmet']['id']
    doc2={'id':'s04-second-doc','user_id':'uid-A','predmet_id':second,'naziv_fajla':'same.pdf','tekst_sadrzaj':'S04 synthetic second source','redni_broj':1,'velicina_kb':'1'}
    db.tabele['predmet_dokumenti'].append(doc2)
    doc1['tekst_sadrzaj']+=' S04-SOURCE-ALPHA';doc2['tekst_sadrzaj']+=' S04-SOURCE-BETA'
    module,calls,drain=_install_provider(monkeypatch,db)
    rendezvous=threading.Barrier(2,timeout=10)
    captured=[]
    def provider(_client,system,message):
        markers=[m for m in ('S04-SOURCE-ALPHA','S04-SOURCE-BETA') if m in message]
        assert len(markers)==1
        captured.append((markers[0],message));rendezvous.wait()
        return _resp('S04 reply '+markers[0]+'; molimo dopunite datum događaja.')
    monkeypatch.setattr(module,'_pozovi_agent_api',provider)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(_draft_request,k,m) for m in (first,second)]
        results=[f.result(timeout=20) for f in futures]
    for response in results:assert response.status_code==200,response.text
    drain();assert len(captured)==2
    rows=[r for r in db.tabele.get('staging_memory',[]) if r.get('predmet_id') in (first,second)]
    assert len(rows)==2
    for row in rows:
        expected='S04-SOURCE-ALPHA' if row['predmet_id']==first else 'S04-SOURCE-BETA'
        other='S04-SOURCE-BETA' if row['predmet_id']==first else 'S04-SOURCE-ALPHA'
        assert expected in row['tekst'] and other not in row['tekst']
        assert row['quality_detail']['n06_client_reply']['odobrenje'] is None
