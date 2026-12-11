"""S12 synthetic review-only preparation; never independent legal/model validation.

The expected values are frozen in fixtures/beni_s12/expected.json. Controlled
provider text is intentionally a separate input. These tests do NOT claim that
an application can independently determine the legal correctness of that text.
"""
import copy
import json
import sys

import pytest

from tests.test_s12_source_evidence import A, B, solo, lanac, case, receive, frozen, view
from tests.test_n06_client_reply import _resp
from tests.beni_night.paths import session_root

GOOD = ('SYNTHETIC interni predlog za advokatski pregled, ne pravni zaključak.\n'
        'Iznos iz zapisnika: 20.000 dinara.\n'
        'Datum sastanka prema zapisniku: 2030-11-20.\n'
        'Navod stranke o 18.000 dinara je sporan.\n'
        'SYN-2030-v1; analiza na dan 2030-11-20.\n'
        'Citat: U zapisniku je naveden iznos 20.000 dinara.\n'
        'Otvoreno pitanje: Prilog B nije dostavljen. Potreban je pregled advokata.')


def assess_synthetic_rubric(text, source):
    """External fixture oracle, NOT production semantic verification."""
    expected=json.loads(frozen('expected.json'))['expected']
    assert 'Iznos iz zapisnika: 20.000 dinara.' in text and expected['amount_rsd']=='20000.00'
    assert expected['valid_research_version'] in text
    assert expected['meeting_date'] in text
    assert 'Prilog B nije dostavljen.' in text
    quote=next(line.removeprefix('Citat: ') for line in text.splitlines() if line.startswith('Citat: '))
    assert quote in source
    assert 'sporan' in text


@pytest.mark.parametrize('wrong',[
    GOOD.replace('Iznos iz zapisnika: 20.000','Iznos iz zapisnika: 18.000'),
    GOOD.replace('SYN-2030-v1','SYN-2030-v2'),
    GOOD.replace('Prilog B nije dostavljen.','Svi prilozi su dostavljeni.'),
    GOOD.replace('Citat: U zapisniku je naveden iznos 20.000 dinara.','Citat: Izmišljeni citat.'),
],ids=['wrong-amount','wrong-as-of-version','missing-proof-hidden','invented-quote'])
def test_independent_rubric_rejects_serious_synthetic_errors(wrong):
    with pytest.raises(AssertionError):
        assess_synthetic_rubric(wrong,frozen('minutes_v1.txt').decode())


def test_research_draft_and_hearing_material_use_same_case_and_stay_unapproved(case,monkeypatch):
    k,b,pid=case
    jid,doc=receive(k,b,pid,'minutes_v1.txt','S12-PREP-MINUTES')
    receive(k,b,pid,'party_claim.txt','S12-PREP-PARTY')
    import routers.multi_agent as ma
    import app.services.retrieve as retrieve
    import services.quality_gate as quality
    calls=[];retrieval=[]
    def model(_client,system,message):
        calls.append({'system':system,'message':message})
        assert '20.000 dinara' in message and 'Prilog B nije dostavljen.' in message
        return _resp(GOOD)
    def local_sources(*args,**kwargs):
        retrieval.append(args)
        return ([frozen('rule_v1.txt').decode()], {'synthetic_only':True})
    async def local_quality(*args,**kwargs):
        # Explicit double at the model/vector quality boundary; no claim of legal validation.
        return {'confidence_score':0.0,'detail':{'synthetic_transport_double':True}}
    monkeypatch.setattr(ma,'_pozovi_agent_api',model)
    monkeypatch.setattr(retrieve,'retrieve_documents',local_sources)
    monkeypatch.setattr(quality,'evaluate_draft_quality',local_quality)
    results={}
    for agent,task in [
        ('research','SYNTHETIC istraživanje na dan 2030-11-20; SYN-2030-v1. Izdvoji sporne navode i pitanja.'),
        ('litigation','SYNTHETIC materijal za ročište: iznos, izvori i pitanja advokatu; ništa ne potvrđuj.'),
        ('drafting','SYNTHETIC nacrt odgovora klijentu samo za pregled.'),
    ]:
        body={'agent':agent,'task':task,'predmet_id':pid}
        if agent=='drafting':body.update(namena='odgovor_klijentu',poruka_klijenta='SYNTHETIC molim pregled zapisnika.')
        reply=k.post('/api/agents/run',headers=A,json=body)
        assert reply.status_code==200,reply.text
        results[agent]=reply.json()
        assert reply.json()['kontekst_predmeta'] is True
        assess_synthetic_rubric(reply.json()['odgovor'],doc['tekst_sadrzaj'])
        assert reply.json()['provera_citata']['status']=='BEZ_CITATA', 'SYN-1 is not a verified statute'
    assert len(calls)==3 and len(retrieval)==2
    assert frozen('rule_v1.txt').decode() in calls[0]['message']
    assert frozen('rule_v2.txt').decode() not in calls[0]['message']
    # The date/version check above is an independent SYNTHETIC rubric. The
    # retrieval contract does not establish licensed temporal legal authority.
    sid=results['drafting']['staging_id']
    saved=k.get('/api/staging/'+sid,headers=A)
    assert saved.status_code==200,saved.text
    saved=saved.json()
    assert saved['predmet_id']==pid and saved['tekst']==GOOD
    assert saved['status']=='pending' and saved['client_reply']['odobrenje'] is None
    assert saved['rev']==1
    assert k.get('/api/staging/'+sid,headers=B).status_code==404
    before=copy.deepcopy(next(r for r in b.tabele['staging_memory'] if r['id']==sid))
    assert k.get('/api/staging/'+sid,headers=A).json()['tekst']==GOOD
    assert next(r for r in b.tabele['staging_memory'] if r['id']==sid)==before
    assert not b.tabele.get('billing_entries') and not b.tabele.get('fakture')
    folder=session_root()/'evidence'/'s12-step2';folder.mkdir(parents=True,exist_ok=True)
    (folder/'preparation.json').write_text(json.dumps({'case':pid,'document':doc['id'],'job':jid,
        'results':results,'saved_draft':saved,'local_model_calls':len(calls),'local_retrieval_calls':len(retrieval),
        'semantic_validation':'INDEPENDENT_SYNTHETIC_RUBRIC_ONLY',
        'source_temporal_qualification':'NOT_VERIFIED_BY_APPLICATION',
        'lawyer_acceptance':'NOT_RUN','outbound_guard':
            sys.modules['tests.beni_night.offline'].snapshot() if 'tests.beni_night.offline' in sys.modules
            else {'status':'NOT_MEASURED'}},ensure_ascii=False,indent=2),encoding='utf-8')


@pytest.mark.parametrize('wrong',[
    GOOD.replace('Iznos iz zapisnika: 20.000','Iznos iz zapisnika: 18.000'),
    GOOD.replace('SYN-2030-v1','SYN-2030-v2'),
    GOOD.replace('Prilog B nije dostavljen.','Svi prilozi su dostavljeni.'),
],ids=['amount-requires-review','version-requires-review','evidence-requires-review'])
def test_serious_error_is_pending_not_a_legal_approval(case,monkeypatch,wrong):
    k,b,pid=case
    _,doc=receive(k,b,pid,'minutes_v1.txt','S12-BAD-REVIEW')
    import routers.multi_agent as ma
    import services.quality_gate as quality
    calls=[]
    def model(*args):
        calls.append(1)
        return _resp(wrong)
    async def local_quality(*args,**kwargs):
        return {'confidence_score':0.0,'detail':{'synthetic_transport_double':True}}
    monkeypatch.setattr(ma,'_pozovi_agent_api',model)
    monkeypatch.setattr(quality,'evaluate_draft_quality',local_quality)
    reply=k.post('/api/agents/run',headers=A,json={'agent':'drafting','predmet_id':pid,
        'task':'SYNTHETIC interni predlog samo za pregled.', 'namena':'odgovor_klijentu',
        'poruka_klijenta':'SYNTHETIC molim pregled zapisnika.'})
    assert reply.status_code==200,reply.text
    saved=k.get('/api/staging/'+reply.json()['staging_id'],headers=A).json()
    assert saved['tekst']==wrong  # do not hide or silently rewrite the model error
    with pytest.raises(AssertionError):assess_synthetic_rubric(saved['tekst'],doc['tekst_sadrzaj'])
    assert saved['status']=='pending' and saved['client_reply']['odobrenje'] is None
    row=next(r for r in b.tabele['staging_memory'] if r['id']==saved['id'])
    assert row.get('is_lawyer_approved') is not True
    assert calls==[1] and not b.tabele.get('billing_entries') and not b.tabele.get('fakture')
