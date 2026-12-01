"""Real existing intake/worker/ledger and S15 resolver, synthetic external adapters."""
from tests.s17_artifacts import sprint_artifacts
import json
from tests.test_sprint07_email_ingress import lab,connect,enqueue,review_and_resume
from tests.test_osb002_solo_tok import A,_pdf,solo
from tests.sprint15_fixture import office,jsonb_equality
from tests.test_sprint15_rules import activate

def configured(lab,monkeypatch,purpose='odgovor_klijentu',occurrences=('o1',)):
    k,db,store,p,pump,calls,drain=lab;jsonb_equality(monkeypatch);office(db)
    from tests.test_three_vertical_integration import matter
    from tests.s17_email_adapter import Ingress,AppBridge
    pid,_=matter(k,A);conn='s15-'+purpose
    config={'id':conn,'provider':'SYNTHETIC','user_id':'uid-A','mailbox':'boxA','scope':'approved','bindings':{o:{'confirmed':True,'matter':pid,'use_preparation_rules':True} for o in occurrences}}
    store.register(config)
    engine=Ingress(store,p,AppBridge(k,'tok-A',pump))
    original_call=engine.bridge.call;engine.s15_http=[]
    def tracked(method,path,**kw):
        response=original_call(method,path,**kw)
        if path=='/api/agents/run':engine.s15_http.append({'status':response.status_code,'json':response.json()})
        return response
    engine.bridge.call=tracked
    bank,rule=activate(k,pid,purpose=purpose)
    return conn,pid,engine,bank,rule

def delivery(lab,conn,engine,occ='o1',purpose='odgovor_klijentu'):
    enqueue(lab,conn,engine,occ=occ,change='signal-'+occ,purpose=purpose)
    assert engine.step(conn,occ)=='NEEDS_REVIEW'
    review_and_resume(lab,conn,engine,occ)
    outcome=engine.step(conn,occ)
    assert outcome=='COMPLETED',engine.s15_http[-1] if engine.s15_http else lab[2].get(conn,occ)
    data=json.loads(lab[2].get(conn,occ)['data'])
    return data,lab[0].get('/api/staging/'+data['staging_id'],headers=A).json()['preparation']

def manual(lab,pid,use_rules=True):
    k,db,store,p,pump,calls,drain=lab
    r=k.post('/api/smart-intake/documents',files=[('files',('s15-new.pdf',_pdf(['S15 SYNTHETIC new input.']*35),'application/pdf'))],headers=A)
    assert r.status_code==202,r.text
    jid=r.json()['rezultati'][0]['job_id'];pump()
    state=k.get('/api/smart-intake/jobs/'+jid,headers=A).json()['job']['status']
    if state=='awaiting_review':
        assert k.post('/api/smart-intake/jobs/'+jid+'/review/resolve',headers=A).status_code==200
    r=k.post('/api/smart-intake/jobs/'+jid+'/finalize',json={'predmet_id':pid,'use_preparation_rules':use_rules},headers=A)
    assert r.status_code==200,r.text
    return jid,r.json().get('preparation')

def pending(lab,pid):
    _,response=manual(lab,pid)
    return {'staging_id':response['staging_id']},response['preparation']

def test_both_ingresses_resolve_saved_rule_without_task_fixture(lab,monkeypatch):
    conn,pid,engine,bank,rule=configured(lab,monkeypatch)
    jid,manual_result=manual(lab,pid)
    ref=manual_result['preparation']['preparation_rule']
    assert ref['id']==rule['id'] and ref['job_ids']==[jid]
    assert manual_result['preparation']['questions'][0]['field']=='poruka_klijenta'
    data,email_result=delivery(lab,conn,engine)
    other=email_result['preparation_rule']
    assert other['id']==rule['id'] and other['event_id']!=ref['event_id']
    assert set(other['job_ids'])==set(data['jobs'].values()) and len(other['source_ids'])==2
    assert email_result['request']['task']==rule['instruction']['task']
    assert email_result['request']['poruka_klijenta'].startswith('SYNTHETIC message')
    assert email_result['state']=='READY_FOR_REVIEW' and len(lab[5])==1

def test_missing_and_ambiguous_instruction_preserve_manual_path(lab,monkeypatch):
    conn,pid,engine,bank,rule=configured(lab,monkeypatch)
    # Add a second independently confirmed overlapping instruction: no hidden ID/time precedence.
    activate(lab[0],pid)
    jid,result=manual(lab,pid)
    assert result['preparation_rule']['reason']=='MULTIPLE_INSTRUCTIONS_REQUIRE_CHOICE'
    assert not lab[1].tabele['staging_memory'] and not lab[5]
    # Direct explicit task must never be silently replaced by a rule.
    r=lab[0].post('/api/agents/run',json={'task':'SYNTHETIC explicit individual task','predmet_id':pid,'prijem_jobovi':[jid]},headers=A)
    assert r.status_code==200 and r.json()['preparation_rule']['reason']=='EXPLICIT_TASK_USE_EXISTING_MANUAL_PATH'

def test_unconfirmed_proposal_and_old_delivery_do_not_auto_start(lab,monkeypatch):
    k,db,*_=lab;jsonb_equality(monkeypatch);office(db)
    conn,pid,engine=connect(lab,'odgovor_klijentu')
    jid,result=manual(lab,pid)
    assert result['preparation_rule']['reason']=='NO_APPLICABLE_ACTIVE_INSTRUCTION'
    activate(k,pid)
    r=k.post('/api/agents/run',json={'task':'','predmet_id':pid,'prijem_jobovi':[jid]},headers=A)
    assert r.status_code==200 and r.json()['preparation_rule']['reason']=='NO_APPLICABLE_ACTIVE_INSTRUCTION'
    assert not lab[5] and not db.tabele['staging_memory']

def test_client_two_new_deliveries_same_rule_and_saved_supplement(lab,monkeypatch):
    from tests.test_sprint14_continuation import answer
    from pathlib import Path
    import os
    conn,pid,engine,bank,rule=configured(lab,monkeypatch,occurrences=('o1','o2'))
    results=[]
    for occ,message in [('o1','SYNTHETIC message: molim nacrt odgovora.'),('o2','SYNTHETIC message: novi podatak, pitajte za nedostajuću potvrdu.')]:
        data,prep=pending(lab,pid)
        sid=data['staging_id'];ref=prep['preparation_rule']
        assert ref['id']==rule['id'] and ref['version']==1
        assert prep['state']=='WAITING_INPUT' and prep['request']['task']==rule['instruction']['task']
        assert answer(lab[0],sid,prep['rev'],{'poruka_klijenta':message}).status_code==200
        lab[6]();current=lab[0].get('/api/staging/'+sid,headers=A).json()['preparation']
        assert current['state']=='READY_FOR_REVIEW'
        result=lab[0].get('/api/staging/'+current['result_id'],headers=A).json()
        assert result['predmet_id']==pid and result['tip']=='odgovor_klijentu'
        assert result['client_reply']['odobrenje'] is None and not result['is_lawyer_approved'] if 'is_lawyer_approved' in result else result['status']=='pending'
        results.append({'event':ref['event_id'],'preparation_id':sid,'rule':ref,'result':result})
    assert results[0]['event']!=results[1]['event'] and results[0]['preparation_id']!=results[1]['preparation_id']
    assert len(lab[5])==2 and lab[1].s07_effects['smtp_attempts']==0
    (Path(os.environ['VX_TEST_ARTIFACTS'])/'15.6-client-results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')

def test_expert_review_not_objections_and_material_change_needs_confirmation(lab,monkeypatch):
    from tests.test_sprint14_continuation import answer
    from tests.test_sprint15_rules import confirm_body
    conn,pid,engine,bank,rule=configured(lab,monkeypatch,'pregled_nalaza',occurrences=('o1','o2','o3'))
    data,prep=delivery(lab,conn,engine,purpose='pregled_nalaza')
    # The user selects the actual report attachment, not the first sorted UUID.
    from tests.test_sprint05_expert_vertical import REPORT
    sid=data['staging_id'];doc=next(d['id'] for d in lab[1].tabele['predmet_dokumenti'] if d['predmet_id']==pid and REPORT in (d.get('tekst_sadrzaj') or ''))
    assert doc in prep['preparation_rule']['source_ids']
    assert answer(lab[0],sid,prep['rev'],{'nalaz_id':doc}).status_code==200;lab[6]()
    current=lab[0].get('/api/staging/'+sid,headers=A).json()['preparation']
    assert current['state']=='READY_FOR_REVIEW'
    draft=lab[0].get('/api/staging/'+current['result_id'],headers=A).json()
    assert draft['expert_review']['radnja']=='pregled' and draft['expert_review']['structured']['primedbe']==[]
    changed=lab[0].patch('/api/kancelarija/priprema/'+rule['id'],json={**confirm_body(bank,rule),'instruction':{**rule['instruction'],'expert_action':'primedbe'}},headers=A)
    assert changed.status_code==200,changed.text
    version=changed.json()['items'][-1];assert version['state']=='DRAFT' and version['version']==2 and version['confirmed_by'] is None
    enqueue(lab,conn,engine,occ='o2',change='n2',purpose='pregled_nalaza')
    assert engine.step(conn,'o2')=='NEEDS_REVIEW';review_and_resume(lab,conn,engine,'o2')
    assert engine.step(conn,'o2')=='NEEDS_REVIEW' and len(lab[5])==1
    confirmed=lab[0].post('/api/kancelarija/priprema/'+version['id']+'/potvrdi',json=confirm_body(changed.json(),version),headers=A)
    assert confirmed.status_code==200
    third,question=delivery(lab,conn,engine,'o3',purpose='pregled_nalaza')
    assert doc in question['preparation_rule']['source_ids']
    assert answer(lab[0],third['staging_id'],question['rev'],{'nalaz_id':doc}).status_code==200
    waiting=lab[0].get('/api/staging/'+third['staging_id'],headers=A).json()['preparation']
    assert waiting['state']=='WAITING_INPUT' and waiting['questions'][0]['field']=='oslonci_nalaza'
    assert len(lab[5])==1

def test_court_active_instruction_preserves_unknown_service_and_legal_basis(lab,monkeypatch):
    from tests.test_sprint14_continuation import answer
    from tests.test_sprint06_court_notice import MAIN
    conn,pid,engine,bank,rule=configured(lab,monkeypatch,'pregled_sudskog_poziva')
    data,prep=delivery(lab,conn,engine,purpose='pregled_sudskog_poziva')
    doc=next(d['id'] for d in lab[1].tabele['predmet_dokumenti'] if d['predmet_id']==pid and MAIN[0] in (d.get('tekst_sadrzaj') or ''))
    assert doc in prep['preparation_rule']['source_ids']
    assert answer(lab[0],data['staging_id'],prep['rev'],{'sudski_dokument_id':doc}).status_code==200
    waiting=lab[0].get('/api/staging/'+data['staging_id'],headers=A).json()['preparation']
    assert waiting['state']=='WAITING_INPUT' and waiting['questions'][0]['field']=='potvrdjena_dostava' and not lab[5]
    assert answer(lab[0],data['staging_id'],waiting['rev'],{'dostava_nepoznata':True}).status_code==200;lab[6]()
    ready=lab[0].get('/api/staging/'+data['staging_id'],headers=A).json()['preparation']
    assert ready['state']=='READY_FOR_REVIEW'
    result=lab[0].get('/api/staging/'+ready['result_id'],headers=A).json()
    # Original S06 contract, shared/court_notice.py:77-78; no new deadline rule.
    assert result['court_notice']['dostava']=={'status':'NEPOZNATO / ZA PROVERU','izvor':None}
    assert result['court_notice']['rok']['status']=='NEIZRAČUNATO — POTREBNI PODACI/PROVERA'
    assert result['court_notice']['rok']['krajnji_datum'] is None
    assert 'Datum sastavljanja/izdavanja' in result['tekst'] and 'Termin ročišta' in result['tekst']
    assert not lab[1].tabele['rocista'] and result['status']=='pending'

def test_rule_does_not_match_other_matter_of_same_client(lab,monkeypatch):
    from tests.test_three_vertical_integration import matter
    conn,pid,engine,bank,rule=configured(lab,monkeypatch)
    client=next(x['klijent_id'] for x in lab[1].tabele['predmet_klijenti'] if x['predmet_id']==pid)
    other,_=matter(lab[0],A,client)
    job,selection=manual(lab,other)
    assert selection['preparation_rule']['reason']=='NO_APPLICABLE_ACTIVE_INSTRUCTION'
    assert not lab[1].tabele['staging_memory']
    data,p=delivery(lab,conn,engine)
    assert p['request']['predmet_id']==pid and p['preparation_rule']['id']==rule['id']
    assert other not in p['preparation_rule'].values() and job not in p['preparation_rule']['job_ids']

def test_new_email_after_activation_runs_without_browser_and_replay_is_one(lab,monkeypatch):
    conn,pid,engine,bank,rule=configured(lab,monkeypatch,occurrences=('o1','o2'))
    data,prep=delivery(lab,conn,engine)
    assert prep['state']=='READY_FOR_REVIEW' and prep['answers']==[]
    assert prep['request']['poruka_klijenta'].startswith('SYNTHETIC message')
    effects=(len(lab[5]),len(lab[1].tabele['intake_jobs']),len(lab[1].tabele['staging_memory']))
    assert effects[0]==1 and effects[1:]==(2,2)
    assert engine.step(conn,'o1')=='COMPLETED'
    assert effects==(len(lab[5]),len(lab[1].tabele['intake_jobs']),len(lab[1].tabele['staging_memory']))
    # Same MIME bytes, genuinely new delivery; distinct event and same rule.
    from tests.test_sprint07_email_ingress import signal
    s=signal('o2','n2');lab[3].messages[s['message_id']]=lab[3].messages['msg-o1'];engine.notify(conn,s,lab[3].proof(conn,s))
    assert engine.step(conn,'o2')=='NEEDS_REVIEW';review_and_resume(lab,conn,engine,'o2')
    assert engine.step(conn,'o2')=='COMPLETED'
    second=json.loads(lab[2].get(conn,'o2')['data']);q=lab[0].get('/api/staging/'+second['staging_id'],headers=A).json()['preparation']
    assert q['state']=='READY_FOR_REVIEW' and q['preparation_rule']['event_id']!=prep['preparation_rule']['event_id']
    assert q['preparation_rule']['id']==rule['id'] and len(lab[5])==2

def test_manual_idempotency_key_cannot_substitute_other_matter_preparation(lab,monkeypatch):
    from tests.test_three_vertical_integration import matter
    from shared.preparation_rules import fingerprint
    conn,pid,engine,bank,rule=configured(lab,monkeypatch)
    jid,_=manual(lab,pid,use_rules=False)
    other,_=matter(lab[0],A)
    event=fingerprint({'user':'uid-A','matter':pid,'jobs':[jid]})
    # Existing shared/idempotency.py:61,242 requires an external UUIDv4 key.
    # The internal S15 namespace cannot be claimed through a manual HTTP request.
    before=len(lab[1].tabele['staging_memory'])
    prior=lab[0].post('/api/agents/run',json={'agent':'drafting','namena':'odgovor_klijentu','task':'SYNTHETIC explicit other-matter task','predmet_id':other,'sacuvaj_pripremu':True},headers={**A,'Idempotency-Key':'s15:'+event})
    assert prior.status_code==400 and prior.json()['kod']=='IDEMPOTENCY_KEY_INVALID'
    assert len(lab[1].tabele['staging_memory'])==before
    current=lab[0].post('/api/agents/run',json={'task':'','predmet_id':pid,'prijem_jobovi':[jid]},headers=A)
    assert current.status_code==200,current.text
    assert current.json()['preparation']['request']['predmet_id']==pid
    assert current.json()['preparation']['preparation_rule']['id']==rule['id']
    replay=lab[0].post('/api/agents/run',json={'task':'','predmet_id':pid,'prijem_jobovi':[jid]},headers=A)
    assert replay.status_code==200 and replay.json()['staging_id']==current.json()['staging_id']
    assert len(lab[1].tabele['staging_memory'])==before+1
    assert not lab[5]
