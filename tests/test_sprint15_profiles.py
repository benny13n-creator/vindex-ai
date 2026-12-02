"""S15 rule identity is operational, existing OFFICE style stays optional."""
import copy
from tests.test_osb002_solo_tok import A,solo
from tests.test_sprint08_office_profile import s08,lab,proposed,confirm,new_task,unformat,ROOT,version
from tests.test_sprint15_ingress import manual
from tests.test_sprint15_rules import activate
from tests.test_sprint14_continuation import answer,edit_twice
from tests.sprint15_fixture import jsonb_equality

def test_rule_office_and_draft_versions_are_separate(s08,monkeypatch):
    k,db,*_=s08;jsonb_equality(monkeypatch)
    profile=confirm(k,proposed(s08,monkeypatch,'odgovor_klijentu'))
    task=new_task(s08,'odgovor_klijentu',tag='s15-unseen')
    bank,rule=activate(k,task['predmet_id'],task=task['task'])
    results=[]
    for style in (None,profile['id']):
        job,_=manual(s08,task['predmet_id'],use_rules=False)
        body={'task':'','predmet_id':task['predmet_id'],'prijem_jobovi':[job]}
        if style:body['office_profile_id']=style
        r=k.post('/api/agents/run',json=body,headers=A);assert r.status_code==200,r.text
        sid=r.json()['staging_id'];prep=r.json()['preparation']
        assert prep['request']['office_profile_id']==style
        assert answer(k,sid,prep['rev'],{'poruka_klijenta':task['poruka_klijenta']}).status_code==200;s08[-1]()
        ready=k.get('/api/staging/'+sid,headers=A).json()['preparation'];assert ready['state']=='READY_FOR_REVIEW',ready
        result=k.get('/api/staging/'+ready['result_id'],headers=A).json()
        assert result['preparation_rule']['id']==rule['id'] and result['preparation_rule']['version']==1
        results.append(result)
    base,styled=results
    assert unformat(styled['tekst'])==base['tekst'] and styled['tekst']!=base['tekst']
    assert styled['office_profile']['id']==profile['id'] and not base['office_profile']
    assert styled['preparation_rule']['event_id']!=base['preparation_rule']['event_id']
    config=copy.deepcopy(db.tabele['kancelarije']);profiles=copy.deepcopy(db.tabele['firm_style_profile'])
    edited,_=edit_twice(k,styled)
    assert edited['preparation_rule']==styled['preparation_rule']
    assert db.tabele['kancelarije']==config and db.tabele['firm_style_profile']==profiles
