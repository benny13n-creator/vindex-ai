"""Local EML is not a created Gmail draft. Actual MIME/ASGI; named service doubles."""
import copy
import os
from pathlib import Path
from email import policy
from email.parser import BytesParser
import pytest
from tests.output10_harness import flow,E,path,selection,sha
from tests.ns005_harness import zaglavlje

def word(c):
    r=c.post(path()+'/docx-artefakt',headers=zaglavlje('A'),json=selection())
    assert r.status_code==200,r.text
    return r.json()

def body(artifact):
    return {'attachment_id':artifact['id'],'attachment_sha256':artifact['sha256'],
            'recipient':E['recipient'],'recipient_confirmed':True,'subject':E['subject'],'body':E['mail_body']}

def route():return '/api/predmeti/'+E['matter_a']+'/poruke/eml'

def test_eml_exact_same_attachment_and_no_send(flow):
    c,b,mp=flow;artifact=word(c);before=copy.deepcopy(b.tabele['staging_memory'])
    r=c.post(route(),headers=zaglavlje('A'),json=body(artifact));assert r.status_code==200,r.text
    value=r.json()
    assert value['kind']=='eml' and value['gmail_draft_created'] is False and value['sent'] is False
    d=c.get(route()+'/'+value['id'],headers=zaglavlje('A'));assert d.status_code==200,d.text
    message=BytesParser(policy=policy.default).parsebytes(d.content)
    assert str(message['To'])==E['recipient'] and str(message['Subject'])==E['subject']
    assert message['X-Unsent']=='1'
    # RFC 5322 SMTP serialization uses CRLF; compare every decoded text line.
    assert message.get_body().get_content().splitlines()==E['mail_body'].splitlines()
    attached=list(message.iter_attachments());assert len(attached)==1
    a=attached[0];assert a.get_filename()==artifact['filename']
    assert a.get_content_type()=='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    assert sha(a.get_payload(decode=True))==artifact['sha256']
    assert b.tabele['staging_memory']==before
    assert d.headers['cache-control']=='no-store'
    if os.environ.get('NIGHT01_OUTPUT10_EVIDENCE'):
        (Path(os.environ['NIGHT01_OUTPUT10_EVIDENCE'])/'unsent-rev2.eml').write_bytes(d.content)

@pytest.mark.parametrize('bad',['unconfirmed','integer_confirmation','header_injection','missing','stale','other_matter','changed_text','off'])
def test_eml_invalid_scope_no_new_artifact(flow,bad):
    c,b,mp=flow;a=word(c);request=body(a);p=route()
    if bad=='unconfirmed':request['recipient_confirmed']=False
    elif bad=='integer_confirmation':request['recipient_confirmed']=1
    elif bad=='header_injection':request['subject']='hello\r\nBcc: forbidden@example.invalid'
    elif bad=='missing':request['attachment_id']=E['draft_b']
    elif bad=='stale':request['attachment_sha256']='f'*64
    elif bad=='other_matter':p=p.replace(E['matter_a'],E['matter_b'])
    elif bad=='changed_text':b.tabele['staging_memory'][0]['tekst']='CHANGED'
    else:mp.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','0')
    r=c.post(p,headers=zaglavlje('A'),json=request)
    assert r.status_code in (404,409,422),r.text
    assert len(b.storage.sadrzaj)==1 and len(b.tabele['audit_immutable'])==1

def test_eml_replay_after_lost_audit_ack_and_reload(flow):
    c,b,mp=flow;a=word(c)
    import shared.audit_immutable as audit
    original=audit.log_action
    async def lose_ack(*args,**kwargs):
        await original(*args,**kwargs)
        raise TimeoutError('SYNTHETIC after commit')
    mp.setattr(audit,'log_action',lose_ack)
    first=c.post(route(),headers=zaglavlje('A'),json=body(a))
    assert first.status_code==503
    mp.setattr(audit,'log_action',original)
    second=c.post(route(),headers=zaglavlje('A'),json=body(a));assert second.status_code==200,second.text
    third=c.post(route(),headers=zaglavlje('A'),json=body(a));assert third.status_code==200,third.text
    assert second.json()['id']==third.json()['id']
    rows=[x for x in b.tabele['audit_immutable'] if x['metadata']['kind']=='eml']
    assert len(rows)==1 and len(b.storage.sadrzaj)==2
    read=c.get(route()+'/'+second.json()['id'],headers=zaglavlje('A'));assert read.status_code==200

def test_eml_timeout_before_save_can_retry_and_no_false_success(flow):
    c,b,mp=flow;a=word(c)
    from shared import matter_output_eml as eml
    original=eml.put
    async def fail(*args,**kw):raise TimeoutError('SYNTHETIC before save')
    mp.setattr(eml,'put',fail)
    assert c.post(route(),headers=zaglavlje('A'),json=body(a)).status_code==503
    assert len(b.storage.sadrzaj)==1 and len(b.tabele['audit_immutable'])==1
    mp.setattr(eml,'put',original)
    assert c.post(route(),headers=zaglavlje('A'),json=body(a)).status_code==200

def test_concurrent_eml_preparations_have_one_artifact_identity(flow):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    c,b,mp=flow;a=word(c);barrier=Barrier(2,timeout=10)
    def run():
        barrier.wait()
        return c.post(route(),headers=zaglavlje('A'),json=body(a))
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(run) for _ in range(2)]
        results=[future.result(timeout=20) for future in futures]
    assert [r.status_code for r in results]==[200,200]
    assert results[0].json()['id']==results[1].json()['id']
    assert len(b.storage.sadrzaj)==2
    assert len({r['resource_id'] for r in b.tabele['audit_immutable'] if r['metadata']['kind']=='eml'})==1
