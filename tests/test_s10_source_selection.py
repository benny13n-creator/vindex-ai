"""Synthetic ingress -> canonical missing-source question -> authorized resume.

Auth/DB/model are the existing explicit doubles; Beni projection uses local SQLite.
This does not qualify real Gmail or a production worker/processor.
"""
import json
from email.message import EmailMessage
from uuid import uuid4
import pytest
from tests.test_osb002_solo_tok import A, B, solo
from tests.test_sprint07_email_ingress import lab, connect, signal, mime, review_and_resume
from tests.test_sprint16_lifecycle import beni_lab
from tests.test_sprint14_continuation import answer
from tests.s17_artifacts import sprint_artifacts


@pytest.mark.parametrize('missing', [False, True], ids=['ambiguous-two-attachments','missing-then-supplied'])
def test_source_question_is_canonical_visible_and_resumes_once(beni_lab, missing):
    lab, repo = beni_lab
    k, db, store, provider, pump, calls, drain = lab
    conn, pid, engine = connect(lab)
    # This opt-in is restricted by LocalStore to the existing E/K question contract.
    _, config = store.connection(conn)
    config['id'] = conn + '-selection'
    config['bindings']['o1']['select_source'] = True
    store.register(config); conn = config['id']
    event = signal()
    if missing:
        message = EmailMessage(); message.set_content('SYNTHETIC message: nedostaje nalaz, traziti izvor; ne nagadjati.')
        raw = message.as_bytes()
    else:
        raw = mime()
    provider.messages[event['message_id']] = raw
    engine.notify(conn,event,provider.proof(conn,event))
    assert engine.step(conn,'o1') == 'NEEDS_REVIEW'
    if not missing:
        review_and_resume(lab,conn,engine)
        assert engine.step(conn,'o1') == 'NEEDS_REVIEW'
    data = json.loads(store.get(conn,'o1')['data'])
    sid = data['preparation_id']
    state = engine.read_preparation(conn,'o1')
    assert state['state'] == 'WAITING_INPUT' and state['questions'][0]['field'] == 'nalaz_id'
    assert not calls
    assert len(db.tabele['staging_memory']) == 1
    assert not [x for x in db.tabele['staging_memory'] if x['tip'] != 'priprema_zadatka']
    items = k.get('/api/beni',headers=A)
    assert items.status_code == 200,items.text
    item = next(x for x in items.json()['items'] if x['task_id'] == sid)
    assert item['state'] == 'WAITING_INPUT'
    assert k.get('/api/staging/'+sid,headers=B).status_code == 404
    assert answer(k,sid,state['rev'],{'nalaz_id':'nonexistent-source'}).status_code == 200
    # An invalid answer cannot publish a result. Restore neither status nor data:
    # use a distinct delivery below for the authorized positive flow.
    invalid = k.get('/api/staging/'+sid,headers=A).json()['preparation']
    assert invalid['state'] == 'ERROR' and not invalid['result_id'] and not calls


@pytest.mark.parametrize('missing', [False, True], ids=['choose-exact-attachment','supply-missing-source'])
def test_valid_source_resumes_same_preparation_without_duplicate(beni_lab, missing):
    lab, repo = beni_lab
    k, db, store, provider, pump, calls, drain = lab
    conn, pid, engine = connect(lab)
    _, config = store.connection(conn); config['id'] += '-positive'
    config['bindings']['o1']['select_source'] = True
    store.register(config); conn = config['id']; event = signal()
    raw = mime()
    if missing:
        message=EmailMessage(); message.set_content('SYNTHETIC message: dostaviti nedostajuci nalaz.')
        provider.messages[event['message_id']] = message.as_bytes()
    else: provider.messages[event['message_id']] = raw
    engine.notify(conn,event,provider.proof(conn,event))
    assert engine.step(conn,'o1') == 'NEEDS_REVIEW'
    if not missing:
        review_and_resume(lab,conn,engine); assert engine.step(conn,'o1') == 'NEEDS_REVIEW'
    sid=json.loads(store.get(conn,'o1')['data'])['preparation_id']
    before=engine.read_preparation(conn,'o1')
    assert before['state']=='WAITING_INPUT' and not calls
    if missing:
        # Later delivery via the ordinary authorized upload/review/finalize path.
        # Never mutate/reinterpret the original occurrence or fabricate an attachment.
        from email import policy
        from email.parser import BytesParser
        msg=BytesParser(policy=policy.default).parsebytes(raw)
        files=[(p.get_filename(),p.get_payload(decode=True),p.get_content_type()) for p in msg.walk() if p.get_filename()]
        response=engine.bridge.upload(config,files,[str(uuid4()) for _ in files])
        assert response.status_code==202,response.text
        pump()
        for row in response.json()['rezultati']:
            job=row['job_id']
            status=k.get('/api/smart-intake/jobs/'+job,headers=A).json()['job']['status']
            if status=='awaiting_review':assert k.post('/api/smart-intake/jobs/'+job+'/review/resolve',headers=A).status_code==200
            linked=k.post('/api/smart-intake/jobs/'+job+'/finalize',headers={**A,'Idempotency-Key':str(uuid4())},json={'predmet_id':pid,'use_preparation_rules':False})
            assert linked.status_code==200,linked.text
    matter=k.get('/api/predmeti/'+pid,headers=A).json()
    docs=matter['dokumenti'];assert len(docs)==2
    from tests.test_sprint05_expert_vertical import REPORT
    selected=next(d for d in db.tabele['predmet_dokumenti'] if d['predmet_id']==pid and REPORT in d['tekst_sadrzaj'])
    assert not calls and engine.read_preparation(conn,'o1')['state']=='WAITING_INPUT'
    response=answer(k,sid,before['rev'],{'nalaz_id':selected['id']})
    assert response.status_code==200,response.text
    drain(); after=engine.read_preparation(conn,'o1')
    assert after['state']=='READY_FOR_REVIEW' and after['result_id'] and len(calls)==1
    result=k.get('/api/staging/'+after['result_id'],headers=A)
    assert result.status_code==200 and result.json()['predmet_id']==pid
    assert result.json()['expert_review']['structured']['primedbe']==[]
    assert k.get('/api/staging/'+after['result_id'],headers=B).status_code==404
    assert answer(k,sid,before['rev'],{'nalaz_id':selected['id']}).status_code==200
    assert engine.step(conn,'o1')=='NEEDS_REVIEW' and len(calls)==1
    assert engine.read_preparation(conn,'o1')['result_id']==after['result_id']
    items=k.get('/api/beni',headers=A).json()['items']
    assert any(x['task_id']==sid and x['state']=='READY_FOR_REVIEW' for x in items)
    assert len(db.tabele['staging_memory'])==2 and db.s07_effects['smtp_attempts']==0
    store.revoke(conn)
    from tests.s17_email_adapter import RecoveryRequired
    with pytest.raises(RecoveryRequired):engine.read_preparation(conn,'o1')
