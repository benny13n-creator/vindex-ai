"""C missing-attachment contract over normal routes; explicit Auth/DB/model doubles."""
import json
from uuid import uuid4
import pytest
from tests.s17_artifacts import sprint_artifacts
from tests.test_osb002_solo_tok import A, B, solo
from tests.test_n07_decision_integrity import _case_with_reviewed_source, _install_provider
from tests.test_n06_client_reply import LAWYER_TASK, CLIENT_MESSAGE, SOURCE_MARKER
from tests.test_sprint14_continuation import start, answer
from tests.test_sprint07_email_ingress import lab
from tests.test_sprint16_lifecycle import beni_lab


def foreign_document(k,db,doc):
    from tests.test_three_vertical_integration import matter
    pid,_=matter(k,A)
    other={**doc,'id':str(uuid4()),'predmet_id':pid,'source_intake_job_id':None}
    db.tabele['predmet_dokumenti'].append(other)
    return pid,other


def test_known_client_message_waits_for_explicitly_required_attachment(solo, monkeypatch):
    k, db = solo
    pid, doc, _ = _case_with_reviewed_source(k, db)
    _, calls, drain = _install_provider(monkeypatch, db)
    response = start(k, pid, poruka_klijenta=CLIENT_MESSAGE, prilog_klijenta_potreban=True)
    assert response.status_code == 200, response.text
    sid = response.json()['staging_id']
    prep = k.get('/api/staging/' + sid, headers=A).json()['preparation']
    assert prep['state'] == 'WAITING_INPUT', prep
    assert prep['questions'][0]['field'] == 'prilog_klijenta_id'
    assert prep['request']['poruka_klijenta'] == CLIENT_MESSAGE
    assert not calls and len(db.tabele['staging_memory']) == 1
    assert k.get('/api/staging/' + sid, headers=B).status_code == 404
    assert answer(k, sid, prep['rev'], {'poruka_klijenta':'replace known message'}).status_code == 422
    assert answer(k, sid, prep['rev'], {'prilog_klijenta_id': str(uuid4())}).status_code == 404
    unchanged = k.get('/api/staging/' + sid, headers=A).json()['preparation']
    assert unchanged == prep and not calls
    other_pid,other_doc=foreign_document(k,db,doc)
    assert other_pid!=pid
    assert answer(k,sid,prep['rev'],{'prilog_klijenta_id':other_doc['id']}).status_code==404
    assert k.get('/api/staging/'+sid,headers=A).json()['preparation']==prep and not calls
    response = answer(k, sid, prep['rev'], {'prilog_klijenta_id':doc['id']})
    assert response.status_code == 200, response.text
    drain()
    ready = k.get('/api/staging/' + sid, headers=A).json()['preparation']
    assert ready['state'] == 'READY_FOR_REVIEW', ready
    result = k.get('/api/staging/' + ready['result_id'], headers=A).json()
    assert result['predmet_id'] == pid and result['client_reply']['odobrenje'] is None
    selected=[d for d in result['client_reply']['izvori']['dokumenti'] if d['dokument_id']==doc['id']]
    assert len(selected)==1 and selected[0]['status']=='DOSTAVLJEN' and selected[0]['potpun'] is True
    assert len(calls) == 1 and len(db.tabele['staging_memory']) == 2
    assert answer(k, sid, prep['rev'], {'prilog_klijenta_id':doc['id']}).status_code == 200
    assert len(calls) == 1


def direct(k, pid, **extra):
    return k.post('/api/agents/run',headers=A,json={
        'agent':'drafting','namena':'odgovor_klijentu','task':LAWYER_TASK,
        'predmet_id':pid,'poruka_klijenta':CLIENT_MESSAGE,**extra})


@pytest.mark.parametrize('purpose',['pregled_nalaza','pregled_sudskog_poziva'])
def test_client_attachment_fields_do_not_change_other_purposes(solo,monkeypatch,purpose):
    k,db=solo;pid,_,_=_case_with_reviewed_source(k,db)
    _,calls,_=_install_provider(monkeypatch,db)
    response=start(k,pid,namena=purpose,prilog_klijenta_potreban=True)
    assert response.status_code==422,response.text
    assert not calls and not db.tabele.get('staging_memory')


@pytest.mark.parametrize('damage',['missing','foreign','empty','partial'])
def test_required_selected_source_cannot_fall_back_to_other_documents(solo,monkeypatch,damage):
    k,db=solo;pid,doc,_=_case_with_reviewed_source(k,db)
    _,calls,drain=_install_provider(monkeypatch,db)
    selected=doc['id']
    if damage=='missing':selected=None
    if damage=='foreign':
        other_pid,other_doc=foreign_document(k,db,doc)
        assert other_pid!=pid
        selected=other_doc['id']
    if damage=='empty':doc['tekst_sadrzaj']=''
    if damage=='partial':doc['tekst_sadrzaj']='SYNTHETIC LONG REQUIRED SOURCE '*2000
    response=direct(k,pid,prilog_klijenta_potreban=True,prilog_klijenta_id=selected)
    assert response.status_code==(422 if damage=='missing' else 409),response.text
    drain()
    assert not calls and not db.tabele.get('staging_memory')


def test_selected_older_document_is_read_and_revalidated_before_publication(solo,monkeypatch):
    k,db=solo;pid,doc,_=_case_with_reviewed_source(k,db)
    from copy import deepcopy
    for i in range(2,24):
        newer=deepcopy(doc);newer.update(id=str(uuid4()),redni_broj=i,
            naziv_fajla='SYNTHETIC newer '+str(i)+'.txt',tekst_sadrzaj='SYNTHETIC newer document '+str(i),source_intake_job_id=None)
        db.tabele['predmet_dokumenti'].append(newer)
    ma,calls,drain=_install_provider(monkeypatch,db)
    provider=ma._pozovi_agent_api
    def changed_after_read(*args):
        result=provider(*args)
        doc['tekst_sadrzaj']+='\nSYNTHETIC changed after generation.'
        return result
    monkeypatch.setattr(ma,'_pozovi_agent_api',changed_after_read)
    response=direct(k,pid,prilog_klijenta_potreban=True,prilog_klijenta_id=doc['id'])
    assert response.status_code==409,response.text
    assert len(calls)==1 and SOURCE_MARKER in calls[0]
    drain();assert not db.tabele.get('staging_memory')


def test_old_preparation_key_replays_without_backfill_or_second_job(solo,monkeypatch):
    k,db=solo;pid,_,_=_case_with_reviewed_source(k,db)
    _,calls,_=_install_provider(monkeypatch,db)
    body={'agent':'drafting','namena':'odgovor_klijentu','task':LAWYER_TASK,'predmet_id':pid,'sacuvaj_pripremu':True}
    headers={**A,'Idempotency-Key':str(uuid4())}
    first=k.post('/api/agents/run',headers=headers,json=body)
    assert first.status_code==200,first.text
    row=db.tabele['staging_memory'][0]
    original=row['quality_detail']['preparation']['original_request']
    original.pop('prilog_klijenta_id');original.pop('prilog_klijenta_potreban')
    second=k.post('/api/agents/run',headers=headers,json=body)
    assert second.status_code==200 and second.json()['staging_id']==first.json()['staging_id']
    assert len(db.tabele['staging_memory'])==1 and not calls
    assert 'prilog_klijenta_id' not in original


@pytest.mark.parametrize('missing',[True,False],ids=['missing-then-supplied','two-attachments-explicit-choice'])
def test_c_missing_attachment_ingress_waits_then_resumes_same_request(beni_lab,monkeypatch,tmp_path,missing):
    test_lab,repo=beni_lab
    from tests.beni_night.s10_fixture import setup,SOURCE,BROKEN_DRAFT
    state=setup(test_lab,monkeypatch,tmp_path/'frozen-C',missing=missing,select_source=True,ambiguous=not missing)
    k=state['client'];db=state['db'];engine=state['engine'];conn=state['conn']
    assert engine.step(conn,'o1')=='NEEDS_REVIEW'
    if not missing:
        from tests.test_sprint07_email_ingress import review_and_resume
        review_and_resume(test_lab,conn,engine)
        assert engine.step(conn,'o1')=='NEEDS_REVIEW'
    before=engine.read_preparation(conn,'o1')
    sid=json.loads(state['store'].get(conn,'o1')['data'])['preparation_id']
    assert before['state']=='WAITING_INPUT' and before['questions'][0]['field']=='prilog_klijenta_id'
    known=before['request']['poruka_klijenta']
    assert 'SYNTHETIC message:' in known and not state['transport']
    assert len(db.tabele['intake_jobs'])==state['expected']['expected_jobs'] and len(db.tabele['staging_memory'])==1
    assert any(x['task_id']==sid and x['state']=='WAITING_INPUT' for x in k.get('/api/beni',headers=A).json()['items'])
    assert engine.step(conn,'o1')=='NEEDS_REVIEW' and engine.read_preparation(conn,'o1')==before
    if missing:
        _,config=state['store'].connection(conn)
        upload=engine.bridge.upload(config,[('later-source.txt',SOURCE.encode(),'text/plain')],[str(uuid4())])
        assert upload.status_code==202,upload.text
        test_lab[4]()
        job=upload.json()['rezultati'][0]['job_id']
        status=k.get('/api/smart-intake/jobs/'+job,headers=A).json()['job']['status']
        if status=='awaiting_review':assert k.post('/api/smart-intake/jobs/'+job+'/review/resolve',headers=A).status_code==200
        linked=k.post('/api/smart-intake/jobs/'+job+'/finalize',headers={**A,'Idempotency-Key':str(uuid4())},json={'predmet_id':state['matter'],'use_preparation_rules':False})
        assert linked.status_code==200,linked.text
    doc=next(d for d in db.tabele['predmet_dokumenti'] if d['predmet_id']==state['matter'] and SOURCE in d.get('tekst_sadrzaj',''))
    assert answer(k,sid,before['rev'],{'prilog_klijenta_id':doc['id']},headers=B).status_code==404
    response=answer(k,sid,before['rev'],{'prilog_klijenta_id':doc['id']})
    assert response.status_code==200,response.text
    state['drain']();ready=engine.read_preparation(conn,'o1')
    assert ready['state']=='READY_FOR_REVIEW' and ready['request']['poruka_klijenta']==known
    result=k.get('/api/staging/'+ready['result_id'],headers=A).json()
    assert result['predmet_id']==state['matter'] and result['tekst']==BROKEN_DRAFT
    assert result['client_reply']['odobrenje'] is None and len(state['transport'])==1
    assert answer(k,sid,before['rev'],{'prilog_klijenta_id':doc['id']}).status_code==200
    assert engine.step(conn,'o1')=='NEEDS_REVIEW' and len(state['transport'])==1
    assert engine.read_preparation(conn,'o1')['result_id']==ready['result_id']
    assert len(db.tabele['staging_memory'])==2 and db.s07_effects['smtp_attempts']==0
