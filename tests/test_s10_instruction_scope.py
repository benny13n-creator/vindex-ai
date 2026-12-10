"""Whole saved-text assertions, not real-model semantic validation."""
import json,os
from uuid import uuid4
import pytest
from tests.beni_night.paths import session_root
from tests.beni_night.s10_instruction_fixture import prepared,NOTE
from tests.test_osb002_solo_tok import A,solo
from tests.test_sprint07_email_ingress import lab

@pytest.mark.parametrize(('scenario','instruction','amount','appendix'),[
    ('amount-only','Promeni samo iznos sa 18.000 na 20.000. Sačuvaj napomenu.',True,False),
    ('appendix-only','Dodaj Prilog B. Ostali tekst i napomenu ne menjaj.',False,True),
    ('explicit-combined','Ispravi iznos na 20.000 i dodaj Prilog B. Sačuvaj napomenu.',True,True),
])
def test_instruction_changes_only_explicit_saved_text(lab,monkeypatch,tmp_path,scenario,instruction,amount,appendix):
    state=prepared(lab,monkeypatch,tmp_path/scenario)
    k=state['client'];sid=state['sid'];base=state['base']
    expected=base['tekst']
    if amount:expected=expected.replace('18.000','20.000',1)
    if appendix:expected=expected.replace('Dokument nije poslat.','Potrebno je pribaviti Prilog B. Dokument nije poslat.',1)
    body={'request_id':str(uuid4()),'base_rev':base['rev'],'base_sha256':base['sha256'],'instruction':instruction}
    response=k.post('/api/staging/'+sid+'/instruction',headers=A,json=body)
    current=k.get('/api/staging/'+sid,headers=A).json()
    output=session_root()/'evidence'/os.environ.get('BENI_NIGHT_PROOF_LABEL','instruction-scope')
    output.mkdir(parents=True,exist_ok=True)
    record={'scenario':scenario,'instruction':instruction,'base':base,'expected_entire_text':expected,
            'response_status':response.status_code,'response':response.json(),'saved':current,
            'whole_text_equal':current.get('tekst')==expected,
            'revision_double_calls':len(state['revision_calls']),
            'scope':'Synthetic Auth/DB/model; actual existing API/N06 writer; no real model validation'}
    artifact=output/(scenario+'.json');artifact.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    assert response.status_code==200,response.text
    assert current['tekst']==expected,'SAVED_TEXT_CHANGED_OUTSIDE_REQUESTED_SCOPE'
    assert current['id']==base['id']==sid and NOTE in current['tekst']
    assert current['rev']==base['rev']+1==3
    assert len(current['revisions'])==len(base['revisions'])+1
    assert current['revisions'][:-1]==base['revisions']
    assert current['revisions'][-1]['tekst']==expected
    assert len(state['revision_calls'])==1 and current['status']=='pending'
    assert current['client_reply']['odobrenje'] is None
    # Replaying this exact instruction must not add another revision or call.
    replay=k.post('/api/staging/'+sid+'/instruction',headers=A,json=body)
    assert replay.status_code==200,replay.text
    reopened=k.get('/api/staging/'+sid,headers=A).json()
    assert reopened['id']==sid and reopened['rev']==3 and reopened['tekst']==expected
    assert reopened['revisions']==current['revisions'] and len(state['revision_calls'])==1
    assert state['db'].s07_effects['smtp_attempts']==0
    record.update(status='PASS',same_id=True,note_preserved=True,exactly_one_new_revision=True,
                  replay_added_revisions=0,replay_added_calls=0)
    artifact.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
