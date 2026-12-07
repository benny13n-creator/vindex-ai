import json,time
from tests.beni_night.paths import session_root
from pathlib import Path
from uuid import uuid4
import pytest
from tests.test_osb002_solo_tok import solo,A,B
from tests.test_sprint07_email_ingress import lab
from tests.s17_artifacts import sprint_artifacts
from tests.beni_night.s10_fixture import setup,SOURCE,BROKEN_DRAFT
ROOT=session_root()

def test_normal_email_automatically_creates_first_actual_draft(lab,monkeypatch,tmp_path):
    state=setup(lab,monkeypatch,tmp_path/'frozen');c=state['client'];db=state['db']
    before=len(db.tabele['staging_memory'])
    started=time.perf_counter();outcome=state['engine'].step(state['conn'],'o1');state['drain']();first_seconds=time.perf_counter()-started
    observed={'outcome':outcome,'drafts_before':before,'drafts_after':len(db.tabele['staging_memory']),'jobs':len(db.tabele['intake_jobs']),'job_states':[j['status'] for j in db.tabele['intake_jobs']],'review_reasons':[r['reason'] for r in db.tabele['intake_review_queue']],'local_draft_transport_calls':len(state['transport']),'manual_prepare_or_generate_clicks':0,'machine_first_draft_seconds':first_seconds,'auth_database':'EXPLICIT_MEMORY_DOUBLES','model':'CONTROLLED_DOUBLE_WITH_KNOWN_ERROR','real_Bojan_time_or_acceptance':'NOT_RUN'}
    (ROOT/'evidence/S10-first-flow.json').write_text(json.dumps(observed,indent=2)+'\n',encoding='utf-8')
    assert outcome=='COMPLETED',observed
    assert before==0 and len(db.tabele['staging_memory'])==1 and len(state['transport'])==1
    data=json.loads(state['store'].get(state['conn'],'o1')['data']);sid=data['staging_id']
    view=c.get('/api/staging/'+sid,headers=A);assert view.status_code==200,view.text
    assert view.json()['predmet_id']==state['matter'] and view.json()['tekst']==BROKEN_DRAFT
    from tests.beni_night.s10_oracle import assess
    assert assess(view.json()['tekst'],state['expected'])=={'wrong_amount':True,'missing_obligation':True}
    assert c.get('/api/staging/'+sid,headers=B).status_code==404
    assert db.tabele['staging_memory'][0]['status']=='pending'
    assert state['engine'].step(state['conn'],'o1')=='COMPLETED' and len(state['transport'])==1
    assert db.s07_effects['smtp_attempts']==0
    # Same canonical draft: save a human note, then route a scoped instruction.
    view=view.json();note='Advokatska napomena ostaje.'
    saved=c.patch('/api/staging/'+sid+'/tekst',headers=A,json={'tekst':view['tekst']+'\n'+note,'rev':view['rev'],'sha256':view['sha256']})
    assert saved.status_code==200,saved.text
    fresh=c.get('/api/staging/'+sid,headers=A).json()
    import shared.draft_instruction as instruction
    import services.quality_gate as quality
    edits=[]
    async def revise(text,command,sources):
        edits.append('controlled_revision')
        assert sources
        return json.dumps({'edits':[{'old':'18.000','new':'20.000'},{'old':'Dokument nije poslat.','new':'Potrebno je pribaviti Prilog B. Dokument nije poslat.'}]})
    async def evaluate(*args):return {'confidence_score':0.2,'detail':{'local_controlled_double':True}}
    monkeypatch.setattr(instruction,'generate',revise);monkeypatch.setattr(quality,'evaluate_draft_quality',evaluate)
    monkeypatch.setenv('VINDEX_BENI_DRAFT_INSTRUCTIONS_ENABLED','1');monkeypatch.setenv('VINDEX_BENI_DRAFT_REVISIONS_ENABLED','1')
    monkeypatch.setenv('VINDEX_BENI_DRAFT_INSTRUCTION_SYNTHETIC_IDS',json.dumps([sid]))
    monkeypatch.setenv('VINDEX_BENI_DRAFT_INSTRUCTION_LAB_ENDPOINT','http://127.0.0.1:1/v1')
    command={'request_id':str(uuid4()),'base_rev':fresh['rev'],'base_sha256':fresh['sha256'],'instruction':'Ispravi iznos na 20.000 i dodaj obavezu da se pribavi Prilog B. Sacuvaj napomenu.'}
    updated=c.post('/api/staging/'+sid+'/instruction',headers=A,json=command)
    assert updated.status_code==200,updated.text
    current=c.get('/api/staging/'+sid,headers=A).json()
    assert current['rev']==3 and '20.000' in current['tekst'] and 'Prilog B' in current['tekst'] and note in current['tekst']
    assert assess(current['tekst'],state['expected'])=={'wrong_amount':False,'missing_obligation':False}
    assert c.post('/api/staging/'+sid+'/instruction',headers=A,json=command).status_code==200 and len(edits)==1
    diff=c.get('/api/staging/'+sid+'/revisions/diff?base_rev=1&target_rev=3',headers=A)
    assert diff.status_code==200,diff.text
    assert '18.000' in diff.text and '20.000' in diff.text
    assert len(db.tabele['staging_memory'])==1 and db.tabele['staging_memory'][0]['status']=='pending'
    assert updated.json()['approved'] is False and updated.json()['sent'] is False and db.s07_effects['smtp_attempts']==0
    observed.update(same_canonical_draft_reopened=True,wrong_owner_denied=True,replay_draft_calls=0,revision=3,note_preserved=True,blind_errors_corrected_by_automated_tester=2,real_human_blind_trial='NOT_RUN')
    (ROOT/'evidence/S10-first-flow.json').write_text(json.dumps(observed,indent=2)+'\n',encoding='utf-8')


@pytest.mark.parametrize('mode',['ambiguous_binding','missing_attachment'])
def test_unclear_or_missing_input_stops_before_draft(lab,monkeypatch,tmp_path,mode):
    state=setup(lab,monkeypatch,tmp_path/'frozen-negative',confirmed=mode!='ambiguous_binding',missing=mode=='missing_attachment')
    result=state['engine'].step(state['conn'],'o1');state['drain']()
    row=state['store'].get(state['conn'],'o1');data=json.loads(row['data'])
    assert result==('NEEDS_REVIEW' if mode=='ambiguous_binding' else 'TERMINAL_ERROR')
    assert not state['db'].tabele['staging_memory'] and not state['transport']
    assert data['error_code'] in ('binding_or_authorization_unconfirmed','invalid_or_rejected_input')
    if mode=='ambiguous_binding':assert not state['provider'].reads
    assert not state['db'].tabele['intake_jobs']
    (ROOT/'evidence'/('S10-negative-'+mode+'.json')).write_text(json.dumps({'state':result,'safe_reason':data['error_code'],'mail_double_reads':len(state['provider'].reads),'intake_jobs':0,'draft_double_calls':len(state['transport']),'drafts':len(state['db'].tabele['staging_memory']),'Beni_waiting_item_and_authorized_resume':'NOT_VERIFIED','real_external_calls':'see process network evidence'},indent=2)+'\n',encoding='utf-8')


@pytest.mark.parametrize('damage',['wrong_amount','missing_obligation','both'])
def test_blind_oracle_flags_each_deliberate_defect(damage):
    from tests.beni_night.s10_oracle import assess
    expected={'expected_correct_amount':'20.000','required_obligation':'Prilog B'}
    clean='Iznos 20.000 dinara. Potrebno je pribaviti Prilog B.'
    assert assess(clean,expected)=={'wrong_amount':False,'missing_obligation':False}
    if damage in ('wrong_amount','both'):clean=clean.replace('20.000','18.000')
    if damage in ('missing_obligation','both'):clean=clean.replace('Prilog B','dokument')
    got=assess(clean,expected)
    assert got['wrong_amount']==(damage in ('wrong_amount','both'))
    assert got['missing_obligation']==(damage in ('missing_obligation','both'))
