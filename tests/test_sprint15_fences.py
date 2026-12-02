"""Bounded current-rule checks through real app paths, no DB security probes."""
from tests.s17_artifacts import sprint_artifacts
from tests.test_osb002_solo_tok import A,solo
from tests.test_sprint07_email_ingress import lab
from tests.test_sprint15_ingress import configured,delivery,manual,pending as pending_input
from tests.test_sprint15_rules import confirm_body
from tests.test_sprint14_continuation import answer,start,edit_twice

def pause(k,bank,rule):
    r=k.post('/api/kancelarija/priprema/'+rule['id']+'/pauziraj',json=confirm_body(bank,rule),headers=A)
    assert r.status_code==200,r.text
    return r.json()

def test_pause_stops_future_and_pending_rule_work_without_erasing_manual_edits(lab,monkeypatch):
    k,db,*_=lab
    conn,pid,engine,bank,rule=configured(lab,monkeypatch,occurrences=('o1','o2'))
    data,prep=pending_input(lab,pid)
    assert answer(k,data['staging_id'],prep['rev'],{'poruka_klijenta':'SYNTHETIC message: dozvoljena priprema.'}).status_code==200;lab[6]()
    state=k.get('/api/staging/'+data['staging_id'],headers=A).json()['preparation']
    old=k.get('/api/staging/'+state['result_id'],headers=A).json();edited,_=edit_twice(k,old)
    pending,question=pending_input(lab,pid)
    paused=pause(k,bank,rule)
    assert paused['items'][0]['state']=='PAUSED'
    assert answer(k,pending['staging_id'],question['rev'],{'poruka_klijenta':'SYNTHETIC message: ne sme krenuti po pauziranom pravilu.'}).status_code==409
    assert len(lab[5])==1
    job,result=manual(lab,pid)
    assert result['preparation_rule']['reason']=='NO_APPLICABLE_ACTIVE_INSTRUCTION'
    read=k.get('/api/staging/'+old['id'],headers=A).json()
    assert read['tekst']==edited['tekst'] and read['rev']==3
    # Explicit individual intent still works independently of the paused default.
    direct=start(k,pid,poruka_klijenta='SYNTHETIC message: izričito pojedinačno dozvoljeno.');assert direct.status_code==200;lab[6]()
    assert k.get('/api/staging/'+direct.json()['staging_id'],headers=A).json()['preparation']['state']=='READY_FOR_REVIEW'
    reactivated=k.post('/api/kancelarija/priprema/'+rule['id']+'/potvrdi',json=confirm_body(paused,paused['items'][0]),headers=A)
    assert reactivated.status_code==200
    prior=len(lab[5])
    replay=k.post('/api/agents/run',json={'task':'','predmet_id':pid,'prijem_jobovi':[job]},headers=A)
    assert replay.status_code==200 and replay.json()['preparation_rule']['reason']=='NO_APPLICABLE_ACTIVE_INSTRUCTION'
    assert len(lab[5])==prior

def test_changed_instruction_fences_late_result_and_preserves_two_edits(lab,monkeypatch):
    import threading,copy,json,os
    from pathlib import Path
    from concurrent.futures import ThreadPoolExecutor
    from routers import multi_agent as ma
    k,db,*_=lab;conn,pid,engine,bank,rule=configured(lab,monkeypatch,occurrences=('o1','o2','o3'))
    first,p=pending_input(lab,pid);assert answer(k,first['staging_id'],p['rev'],{'poruka_klijenta':'SYNTHETIC message prvi pregled.'}).status_code==200;lab[6]()
    done=k.get('/api/staging/'+first['staging_id'],headers=A).json()['preparation']
    old=k.get('/api/staging/'+done['result_id'],headers=A).json();edited,_=edit_twice(k,old)
    second,pending=pending_input(lab,pid)
    entered=threading.Event();release=threading.Event();original=ma._pozovi_agent_api;events=[]
    def held(*args):
        events.append('MODEL_ENTERED');entered.set();assert release.wait(15)
        events.append('MODEL_RELEASED');return original(*args)
    monkeypatch.setattr(ma,'_pozovi_agent_api',held)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(answer,k,second['staging_id'],pending['rev'],{'poruka_klijenta':'SYNTHETIC message drugi pregled.'})
        try:
            assert entered.wait(10)
            instruction={**rule['instruction'],'task':rule['instruction']['task']+' Samo nacrt i pitanja za pregled izvora.','triggers':['email']}
            body={**confirm_body(bank,rule),'instruction':instruction}
            revised=k.patch('/api/kancelarija/priprema/'+rule['id'],json=body,headers=A);assert revised.status_code==200,revised.text
            events.append('RULE_V2_SAVED_DRAFT')
            assert k.patch('/api/kancelarija/priprema/'+rule['id'],json=body,headers=A).status_code==409
            assert k.post('/api/kancelarija/priprema/'+rule['id']+'/potvrdi',json=confirm_body(bank,rule),headers=A).status_code==409
        finally:release.set()
        assert future.result(timeout=15).status_code==200
    lab[6]()
    failed=k.get('/api/staging/'+second['staging_id'],headers=A).json()['preparation']
    assert failed['state']=='ERROR' and not failed['result_id']
    current=k.get('/api/staging/'+old['id'],headers=A).json()
    assert current['tekst']==edited['tekst'] and current['rev']==3 and current['preparation_rule']==old['preparation_rule']
    newbank=revised.json();new=newbank['items'][-1]
    r=k.post('/api/kancelarija/priprema/'+new['id']+'/potvrdi',json=confirm_body(newbank,new),headers=A);assert r.status_code==200
    monkeypatch.setattr(ma,'_pozovi_agent_api',original)
    third,nextp=delivery(lab,conn,engine,'o3')
    assert nextp['preparation_rule']['version']==2 and nextp['preparation_rule']['id']==new['id']
    # Normalized email already supplies the message; no repeated prompt is needed.
    assert nextp['state']=='READY_FOR_REVIEW';lab[6]()
    ready=k.get('/api/staging/'+third['staging_id'],headers=A).json()['preparation']
    assert ready['state']=='READY_FOR_REVIEW'
    newresult=k.get('/api/staging/'+ready['result_id'],headers=A).json()
    assert newresult['preparation_rule']['id']==new['id'] and current['preparation_rule']['id']==rule['id']
    (Path(os.environ['VX_TEST_ARTIFACTS'])/'15.11-overlap.json').write_text(json.dumps({'events':events,'late_state':failed,'old_revision':current,'new_rule':new,'new_result':newresult},ensure_ascii=False,indent=2),encoding='utf-8')

import pytest
@pytest.mark.parametrize('purpose',['pregled_nalaza','pregled_sudskog_poziva'])
def test_late_paused_rule_has_no_output_or_new_debit(purpose,lab,monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from tests.test_sprint05_expert_vertical import REPORT
    from tests.test_sprint06_court_notice import MAIN
    from routers import multi_agent as ma
    k,db,*_=lab;conn,pid,engine,bank,rule=configured(lab,monkeypatch,purpose,occurrences=('o1','o2'))
    def field_and_doc(prep):
        text=REPORT if purpose=='pregled_nalaza' else MAIN[0]
        doc=next(d['id'] for d in db.tabele['predmet_dokumenti'] if d['predmet_id']==pid and text in (d.get('tekst_sadrzaj') or ''))
        assert doc in prep['preparation_rule']['source_ids']
        return ('nalaz_id' if purpose=='pregled_nalaza' else 'sudski_dokument_id'),doc
    # Allowed control on the same candidate and same real family handler.
    first,p=delivery(lab,conn,engine,purpose=purpose);field,doc=field_and_doc(p)
    assert answer(k,first['staging_id'],p['rev'],{field:doc}).status_code==200
    p=k.get('/api/staging/'+first['staging_id'],headers=A).json()['preparation']
    if p['state']=='WAITING_INPUT':assert answer(k,first['staging_id'],p['rev'],{'dostava_nepoznata':True}).status_code==200
    lab[6]()
    assert k.get('/api/staging/'+first['staging_id'],headers=A).json()['preparation']['state']=='READY_FOR_REVIEW'
    second,p=delivery(lab,conn,engine,'o2',purpose=purpose);field,doc=field_and_doc(p)
    if purpose=='pregled_sudskog_poziva':
        assert answer(k,second['staging_id'],p['rev'],{field:doc}).status_code==200
        p=k.get('/api/staging/'+second['staging_id'],headers=A).json()['preparation'];values={'dostava_nepoznata':True}
    else:values={field:doc}
    lab[6]();before_debits=len(db.naplate);before_rows=len(db.tabele['staging_memory'])
    entered=threading.Event();release=threading.Event();original=ma._pozovi_agent_api
    def held(*args):
        entered.set();assert release.wait(15);return original(*args)
    monkeypatch.setattr(ma,'_pozovi_agent_api',held)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending=pool.submit(answer,k,second['staging_id'],p['rev'],values)
        try:
            assert entered.wait(10);pause(k,bank,rule)
        finally:release.set()
        assert pending.result(timeout=15).status_code==200
    lab[6]();stopped=k.get('/api/staging/'+second['staging_id'],headers=A).json()['preparation']
    assert stopped['state']=='ERROR' and not stopped['result_id']
    assert len(db.tabele['staging_memory'])==before_rows
    assert len(db.naplate)==before_debits,'A result stopped by the new rule guard must not introduce a debit'
