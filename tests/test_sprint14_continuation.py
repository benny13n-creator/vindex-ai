"""Actual app lifecycle; existing synthetic auth/DB/model external boundaries."""
from tests.s17_artifacts import sprint_artifacts
from tests.test_osb002_solo_tok import A, B, solo
from tests.test_n07_decision_integrity import _case_with_reviewed_source, _install_provider
from tests.test_n06_client_reply import LAWYER_TASK, CLIENT_MESSAGE
import json,os
import pytest
from pathlib import Path

def start(k,pid,**extra):
    body={'agent':'drafting','namena':'odgovor_klijentu','task':LAWYER_TASK,'predmet_id':pid,'sacuvaj_pripremu':True,**extra}
    return k.post('/api/agents/run',json=body,headers=A)

def answer(k,pid,rev,values,headers=A):
    return k.post('/api/agents/run',json={'task':'','nastavak_id':pid,'nastavak_rev':rev,'dopuna':values},headers=headers)

def test_s14_question_saved_resumed_once_without_retyping_task(solo,monkeypatch):
    k,db=solo;pid,doc,_=_case_with_reviewed_source(k,db)
    ma,calls,drain=_install_provider(monkeypatch,db)
    r=start(k,pid);assert r.status_code==200,r.text
    p=r.json()['preparation'];sid=r.json()['staging_id']
    assert p['state']=='WAITING_INPUT' and p['questions'][0]['field']=='poruka_klijenta'
    assert calls==[]
    saved=k.get('/api/staging/'+sid,headers=A);assert saved.status_code==200
    assert saved.json()['preparation']['request']['task']==LAWYER_TASK
    assert k.post('/api/staging/'+sid+'/docx',headers=A).status_code==409
    assert k.patch('/api/staging/'+sid+'/tekst',json={'tekst':'not an answer'},headers=A).status_code==409
    assert k.post('/api/staging/'+sid+'/approve',headers=A).status_code==409
    assert answer(k,sid,p['rev'],{'poruka_klijenta':'   '}).status_code==422
    assert k.get('/api/staging/'+sid,headers=B).status_code==404
    assert answer(k,sid,p['rev'],{'predmet_id':'different'}).status_code==422
    ready=answer(k,sid,p['rev'],{'poruka_klijenta':CLIENT_MESSAGE});assert ready.status_code==200,ready.text
    drain()
    current=k.get('/api/staging/'+sid,headers=A).json()['preparation']
    assert current['state']=='READY_FOR_REVIEW' and current['result_id']
    result=k.get('/api/staging/'+current['result_id'],headers=A).json()
    assert result['predmet_id']==pid and result['client_reply']['zadatak_advokata']['tekst']==LAWYER_TASK
    assert len(calls)==1
    replay=answer(k,sid,p['rev'],{'poruka_klijenta':CLIENT_MESSAGE});assert replay.status_code==200
    assert len(calls)==1
    stale=answer(k,sid,p['rev'],{'poruka_klijenta':'changed answer'});assert stale.status_code==409
    assert k.get('/api/staging/'+sid,headers=A).json()['preparation']['answers'][0]['origin']=='LAWYER_SUPPLEMENT'

def test_s14_unconfirmed_or_foreign_task_does_not_create_preparation(solo,monkeypatch):
    k,db=solo;pid,_,_=_case_with_reviewed_source(k,db)
    _,calls,_=_install_provider(monkeypatch,db)
    count=len(db.tabele.get('staging_memory',[]))
    other=k.post('/api/predmeti',json={'naziv':'S14 synthetic other','tip':'Radni spor'},headers=B).json()['predmet']['id']
    for body in ({'task':'','predmet_id':pid,'sacuvaj_pripremu':True}, {'task':LAWYER_TASK,'namena':'odgovor_klijentu','agent':'drafting','predmet_id':other,'sacuvaj_pripremu':True}):
        r=k.post('/api/agents/run',json=body,headers=A)
        assert r.status_code in (404,422),r.text
    assert not calls and len(db.tabele.get('staging_memory',[]))==count

def test_s14_client_two_matters_same_client_keep_sources_and_unknowns(solo,monkeypatch):
    from tests.test_three_vertical_integration import matter,document
    from tests.test_n06_client_reply import _resp
    k,db=solo;db.tabele.setdefault('predmet_dokumenti',[])
    m,client=matter(k,A);other,_=matter(k,A,client)
    document(db,m,'uid-A','S14C1','client',1);document(db,other,'uid-A','S14C2','client',1)
    ma,calls,drain=_install_provider(monkeypatch,db);seen=[]
    def provider(c,s,message):
        present=[tag for tag in ['S14C1','S14C2'] if 'INT-SCOPE-'+tag in message]
        assert len(present)==1
        seen.append(message)
        return _resp('Poštovani, INT-SCOPE-'+present[0]+'. Nepoznat datum ostaje pitanje; molimo dopunu. Nacrt nije poslat.')
    monkeypatch.setattr(ma,'_pozovi_agent_api',provider)
    rows=[]
    for pid,tag,forbidden in [(m,'S14C1','S14C2'),(other,'S14C2','S14C1')]:
        created=start(k,pid).json();p=created['preparation'];assert p['state']=='WAITING_INPUT'
        r=answer(k,created['staging_id'],p['rev'],{'poruka_klijenta':'SYNTHETIC: molim odgovor za ovaj predmet; datum nije poznat.'});assert r.status_code==200,r.text
        drain();saved=k.get('/api/staging/'+created['staging_id'],headers=A).json()['preparation']
        assert saved['state']=='READY_FOR_REVIEW'
        row=k.get('/api/staging/'+saved['result_id'],headers=A).json()
        assert row['predmet_id']==pid and tag in row['tekst'] and forbidden not in row['tekst']
        assert 'Nepoznat datum' in row['tekst'] and row['client_reply']['odobrenje'] is None
        assert row['client_reply']['izvori']['predmet_id']==pid
        rows.append({'preparation_id':created['staging_id'],'matter_id':pid,'result':row})
    assert len(seen)==2 and not db.tabele.get('rocista')
    (Path(os.environ['VX_TEST_ARTIFACTS'])/'14.5-client-results.json').write_text(json.dumps({'cases':rows,'provider':'SYNTHETIC_OUTPUT_DOUBLE','sent':False},ensure_ascii=False,indent=2),encoding='utf-8')

def test_s14_expert_missing_source_resumes_review_without_objections(solo,monkeypatch):
    from tests.test_sprint05_expert_vertical import setup_case,install
    k,db=solo;pid,doc,evidence=setup_case(k,db);calls=install(monkeypatch)
    created=start(k,pid,namena='pregled_nalaza',task='S14 SYNTHETIC: pregled nalaza i konkretna pitanja, bez automatskog osporavanja.').json()
    assert created['preparation']['questions'][0]['field']=='nalaz_id' and calls==[]
    r=answer(k,created['staging_id'],1,{'nalaz_id':doc['id']});assert r.status_code==200,r.text
    p=k.get('/api/staging/'+created['staging_id'],headers=A).json()['preparation'];assert p['state']=='READY_FOR_REVIEW'
    result=k.get('/api/staging/'+p['result_id'],headers=A).json()
    assert result['expert_review']['structured']['primedbe']==[] and result['expert_review']['structured']['pitanja']
    assert {d['dokument_id'] for d in result['expert_review']['sources']['dokumenti']}=={doc['id'],evidence['id']}
    # Explicit request for objections cannot invent the missing factual basis.
    before=len(calls)
    explicit=start(k,pid,namena='pregled_nalaza',task='S14 SYNTHETIC: pripremi samo podržani zahtev za objašnjenje oslonaca.',nalaz_id=doc['id'],radnja_nalaza='primedbe').json()
    assert explicit['preparation']['state']=='WAITING_INPUT' and explicit['preparation']['questions'][0]['field']=='oslonci_nalaza'
    assert len(calls)==before
    bad=answer(k,explicit['staging_id'],1,{'oslonci_nalaza':[{'dokument_id':doc['id'],'citat':'Izmišljeni citat'},{'dokument_id':evidence['id'],'citat':'Izmišljeni dokaz'}]})
    assert bad.status_code==200
    state=k.get('/api/staging/'+explicit['staging_id'],headers=A).json()['preparation']
    assert state['state']=='ERROR' and not state['result_id'] and len(calls)==before
    (Path(os.environ['VX_TEST_ARTIFACTS'])/'14.6-expert-result.json').write_text(json.dumps({'review':result,'unsupported_request':state,'model':'SYNTHETIC'},ensure_ascii=False,indent=2),encoding='utf-8')

def test_s14_court_unknown_delivery_saved_without_inventing_deadline(solo,monkeypatch):
    from tests.test_sprint06_court_notice import setup,install
    k,db=solo;pid,doc,evidence=setup(k,db);calls=install(monkeypatch)
    created=start(k,pid,namena='pregled_sudskog_poziva',task='S14 SYNTHETIC: pregled poziva uz nepoznatu dostavu i osnov, bez kalendarskog upisa.').json()
    sid=created['staging_id'];assert created['preparation']['state']=='WAITING_INPUT' and calls==[]
    assert answer(k,sid,1,{'sudski_dokument_id':doc['id']}).status_code==200
    waiting=k.get('/api/staging/'+sid,headers=A).json()['preparation']
    assert waiting['state']=='WAITING_INPUT' and waiting['questions'][0]['field']=='potvrdjena_dostava' and calls==[]
    assert answer(k,sid,waiting['rev'],{'dostava_nepoznata':True}).status_code==200
    saved=k.get('/api/staging/'+sid,headers=A).json()['preparation'];assert saved['state']=='READY_FOR_REVIEW'
    result=k.get('/api/staging/'+saved['result_id'],headers=A).json();meta=result['court_notice']
    assert meta['rok']['krajnji_datum'] is None and 'NEPOZNATO' in meta['dostava']['status']
    assert any(f['vrsta']=='datum_dokumenta' for f in meta['structured']['cinjenice'])
    assert any(f['vrsta']=='termin' for f in meta['structured']['cinjenice'])
    assert len(saved['answers'])==2 and saved['answers'][1]['origin']=='LAWYER_SUPPLEMENT'
    assert not db.tabele.get('rocista') and len(calls)==1
    (Path(os.environ['VX_TEST_ARTIFACTS'])/'14.7-court-result.json').write_text(json.dumps({'preparation':saved,'result':result,'calendar_writes':0},ensure_ascii=False,indent=2),encoding='utf-8')

def prepared(k,db,mp,purpose):
    if purpose=='odgovor_klijentu':
        pid,doc,_=_case_with_reviewed_source(k,db);_,calls,drain=_install_provider(mp,db)
        extra={'poruka_klijenta':CLIENT_MESSAGE}
    elif purpose=='pregled_nalaza':
        from tests.test_sprint05_expert_vertical import setup_case,install
        pid,doc,_=setup_case(k,db);calls=install(mp);drain=lambda:None;extra={'nalaz_id':doc['id']}
    else:
        from tests.test_sprint06_court_notice import setup,install
        pid,doc,_=setup(k,db);calls=install(mp);drain=lambda:None;extra={'sudski_dokument_id':doc['id']}
    r=start(k,pid,namena=purpose,task='S14 SYNTHETIC: potvrđen pregled uz izvore i pitanja, bez spoljnih radnji.',**extra)
    assert r.status_code==200,r.text
    parent=r.json()['staging_id'];state=k.get('/api/staging/'+parent,headers=A).json()['preparation']
    if state['state']=='WAITING_INPUT':
        assert purpose=='pregled_sudskog_poziva'
        assert answer(k,parent,state['rev'],{'dostava_nepoznata':True}).status_code==200
    drain();state=k.get('/api/staging/'+parent,headers=A).json()['preparation']
    assert state['state']=='READY_FOR_REVIEW',state
    row=k.get('/api/staging/'+state['result_id'],headers=A).json()
    return pid,doc,parent,row,calls,drain

def edit_twice(k,row):
    texts=[row['tekst']]
    for marker in ['\nS14 ADVOKAT: prva izmena; sačuvati interpunkciju — tačno.','\nS14 ADVOKAT: druga izmena, ostaje pitanje?']:
        text=row['tekst']+marker
        r=k.patch('/api/staging/'+row['id']+'/tekst',json={'tekst':text,'rev':row['rev'],'sha256':row['sha256']},headers=A);assert r.status_code==200,r.text
        row=k.get('/api/staging/'+row['id'],headers=A).json();assert row['tekst']==text
        texts.append(text)
    return row,texts

@pytest.mark.parametrize('purpose',['odgovor_klijentu','pregled_nalaza','pregled_sudskog_poziva'])
def test_s14_source_change_preserves_full_revision_history(solo,monkeypatch,purpose):
    k,db=solo;pid,doc,parent,row,calls,drain=prepared(k,db,monkeypatch,purpose)
    row,texts=edit_twice(k,row)
    assert row['rev']==3
    assert [x['tekst'] for x in row['revisions']]==texts
    doc['tekst_sadrzaj']+='\nS14 SYNTHETIC: relevantna dopuna izvora v2.'
    changed=k.get('/api/staging/'+row['id'],headers=A).json()
    meta=changed.get('client_reply') or changed.get('expert_review') or changed.get('court_notice')
    assert meta['stanje_izvora']=='PROMENJEN_ILI_NEDOSTUPAN'
    assert changed['tekst']==texts[-1] and [x['tekst'] for x in changed['revisions']]==texts
    listed=k.get('/api/staging/predmet/'+pid,headers=A).json()['stavke']
    assert next(x for x in listed if x['id']==row['id'])['review_state']=='STALE'
    assert k.patch('/api/staging/'+row['id']+'/tekst',json={'tekst':'stale overwrite','rev':3,'sha256':row['sha256']},headers=A).status_code==409
    (Path(os.environ['VX_TEST_ARTIFACTS'])/('14.8-'+purpose+'.json')).write_text(json.dumps({'readback':changed,'source_change_document_id':doc['id'],'parent_id':parent},ensure_ascii=False,indent=2),encoding='utf-8')

def test_s14_late_continuation_after_source_change_cannot_replace_lawyer_text(solo,monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from tests.test_n06_client_reply import _resp
    k,db=solo;pid,doc,parent,row,calls,drain=prepared(k,db,monkeypatch,'odgovor_klijentu');row,texts=edit_twice(k,row)
    import routers.multi_agent as ma
    entered=threading.Event();release=threading.Event();events=[]
    def blocked(c,s,m):
        events.append('MODEL_ENTERED');entered.set();assert release.wait(10);events.append('MODEL_RELEASED');return _resp('S14 SYNTHETIC late result, never current.')
    monkeypatch.setattr(ma,'_pozovi_agent_api',blocked)
    before=len([x for x in db.tabele['staging_memory'] if x['tip']=='odgovor_klijentu'])
    with ThreadPoolExecutor(max_workers=1) as pool:
        f=pool.submit(start,k,pid,poruka_klijenta=CLIENT_MESSAGE)
        try:
            assert entered.wait(10)
            doc['tekst_sadrzaj']+='\nS14 SYNTHETIC SOURCE_V2';events.append('SOURCE_CHANGED')
        finally:release.set()
        response=f.result(timeout=15)
    assert response.status_code==200;drain()
    state=k.get('/api/staging/'+response.json()['staging_id'],headers=A).json()['preparation']
    assert state['state']=='ERROR' and state['reason']=='SOURCE_OR_CONTEXT_CHANGED' and not state['result_id']
    assert k.get('/api/staging/'+row['id'],headers=A).json()['tekst']==texts[-1]
    assert len([x for x in db.tabele['staging_memory'] if x['tip']=='odgovor_klijentu'])==before
    assert events==['MODEL_ENTERED','SOURCE_CHANGED','MODEL_RELEASED']
    (Path(os.environ['VX_TEST_ARTIFACTS'])/'14.8-event-order.json').write_text(json.dumps({'events':events,'old_rev':3,'late_result_published':False,'reason':state['reason']},indent=2),encoding='utf-8')

def test_s14_list_shows_waiting_and_error_and_omits_completed_placeholder(solo,monkeypatch):
    k,db=solo;pid,_,_=_case_with_reviewed_source(k,db);ma,calls,drain=_install_provider(monkeypatch,db)
    r=start(k,pid).json();sid=r['staging_id']
    items=k.get('/api/staging/predmet/'+pid,headers=A).json()['stavke']
    assert next(x for x in items if x['id']==sid)['preparation_state']=='WAITING_INPUT'
    assert answer(k,sid,1,{'poruka_klijenta':CLIENT_MESSAGE}).status_code==200;drain()
    items=k.get('/api/staging/predmet/'+pid,headers=A).json()['stavke']
    assert sid not in {x['id'] for x in items} and len(items)==1 and items[0]['review_state']=='READY_FOR_REVIEW'
    def unavailable(*a):raise TimeoutError('controlled S14 boundary failure')
    monkeypatch.setattr(ma,'_pozovi_agent_api',unavailable)
    failed=start(k,pid,poruka_klijenta=CLIENT_MESSAGE).json()['staging_id']
    items=k.get('/api/staging/predmet/'+pid,headers=A).json()['stavke']
    assert next(x for x in items if x['id']==failed)['preparation_state']=='ERROR'
