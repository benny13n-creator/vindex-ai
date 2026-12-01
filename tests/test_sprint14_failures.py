"""Bounded lifecycle failures and event-controlled overlap, never real providers."""
from tests.s17_artifacts import sprint_artifacts
import threading,json,os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from tests.test_osb002_solo_tok import solo,A
from tests.test_sprint14_continuation import start,answer
from tests.test_n07_decision_integrity import _case_with_reviewed_source,_install_provider
from tests.test_n06_client_reply import CLIENT_MESSAGE,_resp
import pytest,copy

def test_s14_timeout_visible_explicit_retry_and_replay_have_one_saved_result(solo,monkeypatch):
    k,db=solo;pid,_,_=_case_with_reviewed_source(k,db);ma,_,drain=_install_provider(monkeypatch,db);attempts=[]
    def timeout(*a):attempts.append('timeout');raise TimeoutError('S14 controlled boundary timeout')
    monkeypatch.setattr(ma,'_pozovi_agent_api',timeout)
    created=start(k,pid,poruka_klijenta=CLIENT_MESSAGE).json();sid=created['staging_id'];drain()
    failed=k.get('/api/staging/'+sid,headers=A).json()['preparation']
    assert failed['state']=='ERROR' and not failed['result_id']
    assert len(db.tabele['staging_memory'])==1 and len(attempts)==1
    def recovered(*a):attempts.append('recovered');return _resp('S14 SYNTHETIC oporavak; nepoznato ostaje pitanje, bez slanja.')
    monkeypatch.setattr(ma,'_pozovi_agent_api',recovered)
    r=answer(k,sid,failed['rev'],{'retry':True});assert r.status_code==200,r.text;drain()
    current=k.get('/api/staging/'+sid,headers=A).json()['preparation'];assert current['state']=='READY_FOR_REVIEW'
    assert answer(k,sid,failed['rev'],{'retry':True}).status_code==200;drain()
    assert attempts==['timeout','recovered'] and len(db.tabele['staging_memory'])==2

def test_s14_unknown_save_outcome_does_not_allow_blind_retry(solo,monkeypatch):
    k,db=solo;pid,_,_=_case_with_reviewed_source(k,db);ma,calls,drain=_install_provider(monkeypatch,db)
    import routers.drafting as drafting
    async def uncertain(*a,**kw):raise RuntimeError('S14 synthetic unknown persistence outcome')
    monkeypatch.setattr(drafting,'_stage_draft_for_review',uncertain)
    created=start(k,pid,poruka_klijenta=CLIENT_MESSAGE).json();drain()
    state=k.get('/api/staging/'+created['staging_id'],headers=A).json()['preparation']
    assert state['state']=='ERROR' and state['retry_allowed'] is False
    assert answer(k,created['staging_id'],state['rev'],{'retry':True}).status_code==409
    assert len(calls)==1

def test_s14_overlapping_same_answer_has_single_generation_and_stale409(solo,monkeypatch):
    k,db=solo;pid,_,_=_case_with_reviewed_source(k,db);ma,_,drain=_install_provider(monkeypatch,db)
    created=start(k,pid).json();sid=created['staging_id'];entered=threading.Event();release=threading.Event();calls=[]
    def provider(*a):calls.append(1);entered.set();assert release.wait(10);return _resp('S14 SYNTHETIC one saved answer, no send.')
    monkeypatch.setattr(ma,'_pozovi_agent_api',provider)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(answer,k,sid,1,{'poruka_klijenta':CLIENT_MESSAGE})
        try:
            assert entered.wait(10)
            same=answer(k,sid,1,{'poruka_klijenta':CLIENT_MESSAGE});assert same.status_code==200
            stale=answer(k,sid,1,{'poruka_klijenta':'S14 different stale content'});assert stale.status_code==409
        finally:release.set()
        assert first.result(timeout=15).status_code==200
    drain();assert calls==[1] and len(db.tabele['staging_memory'])==2

def test_s14_two_matter_jobs_complete_in_reverse_order_without_cross_context(solo,monkeypatch):
    from tests.test_three_vertical_integration import matter,document
    k,db=solo;db.tabele.setdefault('predmet_dokumenti',[])
    p1,client=matter(k,A);p2,_=matter(k,A,client)
    for p,tag in [(p1,'S14FIRST'),(p2,'S14SECOND')]:document(db,p,'uid-A',tag,'client',1)
    ma,_,drain=_install_provider(monkeypatch,db);entered={t:threading.Event() for t in ['S14FIRST','S14SECOND']};release={t:threading.Event() for t in entered};order=[]
    def provider(c,s,message):
        tags=[t for t in entered if 'INT-SCOPE-'+t in message];assert len(tags)==1
        tag=tags[0];entered[tag].set();assert release[tag].wait(10);order.append(tag);return _resp('S14 SYNTHETIC '+tag+'; pitanje ostaje otvoreno.')
    monkeypatch.setattr(ma,'_pozovi_agent_api',provider)
    with ThreadPoolExecutor(max_workers=2) as pool:
        fs=[pool.submit(start,k,p,poruka_klijenta=CLIENT_MESSAGE) for p in [p1,p2]]
        try:
            assert all(e.wait(10) for e in entered.values())
            release['S14SECOND'].set();second=fs[1].result(timeout=10);assert second.status_code==200
        finally:
            for e in release.values():e.set()
        first=fs[0].result(timeout=10);assert first.status_code==200
    drain();assert order==['S14SECOND','S14FIRST']
    for r,p,tag,other in [(first,p1,'S14FIRST','S14SECOND'),(second,p2,'S14SECOND','S14FIRST')]:
        state=k.get('/api/staging/'+r.json()['staging_id'],headers=A).json()['preparation'];assert state['state']=='READY_FOR_REVIEW'
        row=k.get('/api/staging/'+state['result_id'],headers=A).json();assert row['predmet_id']==p and tag in row['tekst'] and other not in row['tekst']
    (Path(os.environ['VX_TEST_ARTIFACTS'])/'14.12-order.json').write_text(json.dumps({'entered_both_before_release':True,'completion_order':order,'published_results':2},indent=2),encoding='utf-8')

@pytest.mark.parametrize('phase',['initial','supplement'])
def test_s14_existing_processing_binding_denial_prevents_new_writes(solo,monkeypatch,phase):
    k,db=solo;pid,_,_=_case_with_reviewed_source(k,db);_,calls,drain=_install_provider(monkeypatch,db)
    parent=start(k,pid).json()['staging_id'] if phase=='supplement' else None
    before=copy.deepcopy(db.tabele.get('staging_memory',[]));seen=[]
    from shared import ai_provenance as policy
    async def deny(supa,uid,scope):seen.append((uid,scope));raise policy.ProcessingDenied('S14 controlled existing boundary denial')
    monkeypatch.setattr(policy,'bind_processing_actor',deny)
    r=answer(k,parent,1,{'poruka_klijenta':CLIENT_MESSAGE}) if parent else start(k,pid)
    assert r.status_code==503,r.text
    assert seen==[('uid-A','matter:'+pid)] and not calls
    assert db.tabele.get('staging_memory',[])==before

def test_s14_conflicting_delivery_supplement_is_rejected_not_silently_resolved(solo,monkeypatch):
    from tests.test_sprint06_court_notice import setup,install
    k,db=solo;pid,doc,_=setup(k,db);calls=install(monkeypatch)
    quote='S14 SYNTHETIC potvrda: dostavljeno 03.05.2030.';doc['tekst_sadrzaj']+='\n'+quote
    anchor={'dokument_id':doc['id'],'citat':quote}
    positive=start(k,pid,namena='pregled_sudskog_poziva',sudski_dokument_id=doc['id'],potvrdjena_dostava=anchor).json()
    assert k.get('/api/staging/'+positive['staging_id'],headers=A).json()['preparation']['state']=='READY_FOR_REVIEW'
    question=start(k,pid,namena='pregled_sudskog_poziva',sudski_dokument_id=doc['id']).json();before=len(calls)
    r=answer(k,question['staging_id'],1,{'potvrdjena_dostava':anchor,'dostava_nepoznata':True})
    assert r.status_code==422,r.text
    state=k.get('/api/staging/'+question['staging_id'],headers=A).json()['preparation']
    assert state['state']=='WAITING_INPUT' and state['answers']==[] and len(calls)==before
