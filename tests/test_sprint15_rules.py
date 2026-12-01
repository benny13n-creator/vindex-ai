"""S15 app contract, existing synthetic outer boundaries only."""
import pytest
from pydantic import ValidationError
from shared.preparation_rules import Instruction, summary
PID='12345678-1234-4234-8234-123456789012'

@pytest.mark.parametrize('purpose',['odgovor_klijentu','pregled_nalaza','pregled_sudskog_poziva'])
def test_contract_three_existing_families(purpose):
    c=Instruction(purpose=purpose,task='SYNTHETIC priprema i pitanja',matter_ids=[PID],triggers=['manual','email'])
    s=summary({'instruction':c.model_dump(mode='json'),'reviewer_id':'existing-admin'})
    assert s['reviewer']=='existing-admin'
    assert 'bez slanja' in s['limit'] and c.source_scope=='CURRENT_MATTER_REVIEWED'

@pytest.mark.parametrize('change',[
    {'purpose':'send_to_court'},{'source_scope':'ALL_DOCUMENTS'},
    {'matter_ids':[]},{'matter_ids':['not-a-matter']},{'triggers':['mailbox-oauth']},
    {'task':' '},{'send':True},{'approved':True},{'expert_action':'primedbe'},
    {'reviewer_id':'new-role'},{'stop':'NEVER_STOP'},
])
def test_contract_rejects_unbounded_or_unsupported_instruction(change):
    data={'purpose':'odgovor_klijentu','task':'SYNTHETIC nacrt','matter_ids':[PID],'triggers':['manual']}
    with pytest.raises(ValidationError):Instruction.model_validate({**data,**change})

from tests.test_osb002_solo_tok import A, B, solo
from tests.test_n07_decision_integrity import _case_with_reviewed_source
from tests.sprint15_fixture import office,jsonb_equality

def proposal(pid,**change):
    return {'expected_revision':0,'instruction':{'purpose':'odgovor_klijentu','task':'SYNTHETIC pripremi nacrt i pitanja','matter_ids':[pid],'triggers':['manual','email'],**change}}

def test_inactive_save_readback_and_existing_admin_boundary(solo,monkeypatch):
    k,db=solo;jsonb_equality(monkeypatch);firm=office(db)
    pid,_,_=_case_with_reviewed_source(k,db)
    assert k.get('/api/kancelarija/priprema',headers=B).status_code==403
    before=len(db.tabele.get('staging_memory',[]))
    r=k.post('/api/kancelarija/priprema',json=proposal(pid),headers=A)
    assert r.status_code==200,r.text
    saved=r.json();assert saved['revision']==1 and saved['items'][0]['state']=='DRAFT'
    assert saved['items'][0]['confirmed_by'] is None
    assert k.get('/api/kancelarija/priprema',headers=A).json()==saved
    assert firm['settings']['unrelated']=='preserve'
    assert len(db.tabele.get('staging_memory',[]))==before
    assert k.post('/api/kancelarija/priprema',json=proposal(pid),headers=A).status_code==409
    assert k.post('/api/kancelarija/priprema',json=proposal(pid),headers=B).status_code==403

def confirm_body(bank,r=None):
    r=r or bank['items'][-1]
    return {'expected_revision':bank['revision'],'version':r['version'],'sha256':r['sha256']}
def activate(k,pid,**change):
    data=k.get('/api/kancelarija/priprema',headers=A).json()
    body=proposal(pid,**change);body['expected_revision']=data['revision']
    data=k.post('/api/kancelarija/priprema',json=body,headers=A).json()
    rule=data['items'][-1]
    r=k.post('/api/kancelarija/priprema/'+rule['id']+'/potvrdi',json=confirm_body(data),headers=A)
    assert r.status_code==200,r.text
    return r.json(),r.json()['items'][-1]

def test_exact_confirmation_conflict_and_no_legal_approval(solo,monkeypatch):
    k,db=solo;jsonb_equality(monkeypatch);office(db);pid,_,_=_case_with_reviewed_source(k,db)
    data=k.post('/api/kancelarija/priprema',json=proposal(pid),headers=A).json();rule=data['items'][0];path='/api/kancelarija/priprema/'+rule['id']+'/potvrdi'
    before=list(db.tabele.get('staging_memory',[]))
    for change in ({'sha256':'f'*64},{'version':2},{'expected_revision':0}):
        r=k.post(path,json={**confirm_body(data),**change},headers=A);assert r.status_code==409,r.text
    assert k.get('/api/kancelarija/priprema',headers=A).json()['items'][0]['state']=='DRAFT'
    good=k.post(path,json=confirm_body(data),headers=A);assert good.status_code==200,good.text
    current=k.get('/api/kancelarija/priprema',headers=A).json()
    assert current==good.json() and current['items'][0]['state']=='ACTIVE'
    assert current['items'][0]['confirmed_by']=='uid-A' and current['items'][0]['sha256']==rule['sha256']
    assert db.tabele.get('staging_memory',[])==before
    assert k.post(path,json=confirm_body(data),headers=A).status_code==409

def test_settings_jsonb_filter_native_sdk_contract():
    from postgrest.base_request_builder import BaseFilterRequestBuilder
    from httpx import QueryParams
    from types import SimpleNamespace
    import json
    q=BaseFilterRequestBuilder(SimpleNamespace(params=QueryParams()))
    old={'unrelated':'preserve','preparation_rules':{'revision':3,'items':[]}}
    q.eq('settings',json.dumps(old,ensure_ascii=False))
    assert json.loads(q.request.params['settings'][3:])==old
