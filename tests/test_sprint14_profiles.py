"""OFFICE continuity uses the existing profile precedence and synthetic approvals."""
from tests.s17_artifacts import sprint_artifacts
import copy,json,os
from pathlib import Path
import pytest
from tests.test_osb002_solo_tok import solo,A
from tests.test_sprint08_office_profile import s08,lab,proposed,confirm,new_task,unformat,ROOT,version
from tests.test_sprint14_continuation import answer,edit_twice

def continued(state,body):
    k=state[0];body=copy.deepcopy(body);purpose=body['namena']
    field={'odgovor_klijentu':'poruka_klijenta','pregled_nalaza':'nalaz_id','pregled_sudskog_poziva':'sudski_dokument_id'}[purpose]
    missing=body.pop(field)
    r=k.post('/api/agents/run',json={**body,'sacuvaj_pripremu':True},headers=A);assert r.status_code==200,r.text
    sid=r.json()['staging_id'];p=r.json()['preparation'];assert p['state']=='WAITING_INPUT'
    assert answer(k,sid,p['rev'],{field:missing}).status_code==200
    p=k.get('/api/staging/'+sid,headers=A).json()['preparation']
    if p['state']=='WAITING_INPUT':assert answer(k,sid,p['rev'],{'dostava_nepoznata':True}).status_code==200
    state[-1]();p=k.get('/api/staging/'+sid,headers=A).json()['preparation'];assert p['state']=='READY_FOR_REVIEW',p
    return k.get('/api/staging/'+p['result_id'],headers=A).json(),p

@pytest.mark.parametrize('purpose',['odgovor_klijentu','pregled_nalaza','pregled_sudskog_poziva'])
def test_s14_profile_continuity_same_inputs_style_only_and_no_learning(s08,monkeypatch,purpose):
    k,db,*_=s08;p=confirm(k,proposed(s08,monkeypatch,purpose));body=new_task(s08,purpose,tag='s14-new')
    base,bp=continued(s08,body);styled,sp=continued(s08,{**body,'office_profile_id':p['id']})
    assert unformat(styled['tekst'])==base['tekst'] and styled['tekst']!=base['tekst']
    assert styled['office_profile']['office_profile_version']==p['version']
    assert sp['original_request']['office_profile_id']==p['id'] and not bp['original_request']['office_profile_id']
    rules=copy.deepcopy(db.tabele['firm_style_profile']);edited,_=edit_twice(k,styled)
    assert db.tabele['firm_style_profile']==rules
    assert k.post(ROOT+'/profiles/'+p['id']+'/revoke',json=version(p),headers=A).status_code==200
    revoked,rp=continued(s08,{**body,'office_profile_id':p['id']})
    assert revoked['office_profile']['state']!='APPLIED' and unformat(revoked['tekst'])==base['tekst']
    (Path(os.environ['VX_TEST_ARTIFACTS'])/('14.9-'+purpose+'.json')).write_text(json.dumps({'base':base,'office':edited,'after_revoke':revoked,'no_automatic_learning':True,'preparations':[bp,sp,rp]},ensure_ascii=False,indent=2),encoding='utf-8')

def test_s14_user_profile_remains_explicit_user_scope_through_supplement(solo,monkeypatch):
    from tests.test_n09_confirmed_reply_profile import _approved_samples,_make_profile,_new_matter,TASK,MESSAGE
    k,db=solo;samples,_,_,drain=_approved_samples(k,db,monkeypatch)
    p,_=_make_profile(k,monkeypatch,[r['id'] for r in samples])
    confirmed=k.post('/api/style/profil/odgovor-klijentu/'+p['profil_id']+'/potvrdi',json={'verzija':p['verzija'],'kandidat_sha256':p['kandidat_sha256']},headers=A);assert confirmed.status_code==200
    pid=_new_matter(k,'S14 USER new');body={'agent':'drafting','namena':'odgovor_klijentu','predmet_id':pid,'task':TASK,'poruka_klijenta':MESSAGE,'profil_stila_odgovora_id':p['profil_id']}
    row,state=continued((k,db,None,None,None,None,drain),body)
    provenance=row['client_reply']['radni_paket']['n09_potvrdjeni_profil']
    assert provenance['profil_id']==p['profil_id'] and provenance['opseg']=='USER' and provenance['verzija']==p['verzija']
    assert not db.tabele.get('firm_style_profile')
    edit_twice(k,row)
    assert not db.tabele.get('firm_style_profile')
    assert state['original_request']['profil_stila_odgovora_id']==p['profil_id']
