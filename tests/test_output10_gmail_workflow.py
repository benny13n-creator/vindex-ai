"""Normal ASGI route, real encryption/HTTPX/MIME; named Auth/DB/Storage/Google doubles."""
import copy
import threading
from concurrent.futures import ThreadPoolExecutor
import pytest
import httpx
from tests.output10_harness import flow,E
from tests.ns005_harness import zaglavlje
from tests.test_output10_eml import word,body,route
from tests.test_output10_gmail_transport import provision,GoogleDouble
from shared import matter_gmail_transport as g, matter_gmail_drafts as service

@pytest.fixture
def gmail_flow(flow):
    c,b,mp=flow
    provision(mp)
    a=word(c);saved=c.post(route(),headers=zaglavlje('A'),json=body(a))
    assert saved.status_code==200,saved.text
    url=route()+'/'+saved.json()['id']+'/gmail-nacrt'
    provider=GoogleDouble()
    mp.setattr(g,'get_client',lambda uid:g.GmailDraftClient(uid,transport=httpx.MockTransport(provider.handle)))
    def ready(db,args):
        assert args=={'p_actor':E['owner_x'],'p_matter':E['matter_a']}
        return True
    b.rpc_impl['matter_gmail_draft_ready']=ready
    import shared.audit_immutable as audit
    original=audit.log_action;lock=threading.Lock()
    async def unique(action,**kwargs):
        if action in service.ACTIONS:
            with lock:
                if any(x.get('action')==action and x.get('user_id')==kwargs['user_id'] and x.get('resource_type')==kwargs['resource_type']
                       and x.get('resource_id')==kwargs['resource_id'] for x in b.tabele['audit_immutable']):
                    return None
                return await original(action,**kwargs)
        return await original(action,**kwargs)
    mp.setattr(audit,'log_action',unique)
    return c,b,mp,url,provider,a

def rows(db):
    return [r for r in db.tabele['audit_immutable'] if r['action'] in service.ACTIONS]

def test_manual_create_independent_raw_read_and_durable_replay(gmail_flow):
    c,b,mp,url,p,a=gmail_flow;before=copy.deepcopy(b.tabele['staging_memory'])
    preview=c.get(url,headers=zaglavlje('A'))
    assert preview.status_code==200 and preview.json()['state']=='NOT_REQUESTED'
    assert p.requests==[] and rows(b)==[]
    first=c.post(url,headers=zaglavlje('A'),json={})
    assert first.status_code==200,first.text
    value=first.json()
    assert value['state']=='CONFIRMED_GMAIL_DRAFT' and value['live_gmail'] and not value['sent']
    assert value['readback_verified']
    contract=service.mime_contract(p.received[value['draft_id']])
    assert contract['recipient']==E['recipient'] and contract['subject']==E['subject']
    assert contract['attachment_sha256']==a['sha256']
    # A new transport/client is constructed per API request: state is only in DB.
    for _ in range(2):
        assert c.post(url,headers=zaglavlje('A'),json={}).json()['draft_id']==value['draft_id']
        assert c.get(url,headers=zaglavlje('A')).json()['draft_id']==value['draft_id']
    assert p.creates==p.reads==1 and len(rows(b))==3
    assert b.tabele['staging_memory']==before
    assert not any('/send' in u for m,u in p.requests)
    assert all('recipient' not in r['metadata'] and 'body' not in r['metadata'] for r in rows(b))

def test_lost_provider_create_response_never_creates_twice(gmail_flow):
    c,b,mp,url,p,a=gmail_flow;p.fault='create_reply_lost'
    first=c.post(url,headers=zaglavlje('A'),json={})
    assert first.status_code==200 and first.json()['state']=='OUTCOME_UNKNOWN'
    p.fault=None
    assert c.get(url,headers=zaglavlje('A')).json()['state']=='OUTCOME_UNKNOWN'
    assert c.post(url,headers=zaglavlje('A'),json={}).json()['state']=='OUTCOME_UNKNOWN'
    assert p.creates==1 and p.reads==0 and len(rows(b))==1

def test_known_id_after_failed_read_resumes_read_only_from_database(gmail_flow):
    c,b,mp,url,p,a=gmail_flow;p.fault='read_unavailable'
    first=c.post(url,headers=zaglavlje('A'),json={})
    assert first.status_code==200 and first.json()['state']=='READBACK_PENDING'
    identity=first.json()['draft_id'];assert p.creates==1 and p.reads==1
    p.fault=None
    second=c.post(url,headers=zaglavlje('A'),json={})
    assert second.json()['state']=='CONFIRMED_GMAIL_DRAFT' and second.json()['draft_id']==identity
    assert p.creates==1 and p.reads==2 and len(rows(b))==3

@pytest.mark.parametrize('action',[service.CLAIM,service.CREATED,service.RESULT])
def test_unknown_internal_audit_ack_uses_exact_readback_not_new_create(gmail_flow,action):
    c,b,mp,url,p,a=gmail_flow
    import shared.audit_immutable as audit
    original=audit.log_action
    async def lose_ack(name,**kwargs):
        await original(name,**kwargs)
        if name==action:raise TimeoutError('synthetic commit ack lost')
        return 'synthetic-ack'
    mp.setattr(audit,'log_action',lose_ack)
    result=c.post(url,headers=zaglavlje('A'),json={})
    assert result.status_code==200,result.text
    expected='OUTCOME_UNKNOWN' if action==service.CLAIM else 'CONFIRMED_GMAIL_DRAFT'
    assert result.json()['state']==expected
    assert c.post(url,headers=zaglavlje('A'),json={}).json()['state']==expected
    assert p.creates==(0 if action==service.CLAIM else 1)

def test_parallel_clicks_have_one_claim_one_google_create(gmail_flow):
    c,b,mp,url,p,a=gmail_flow
    entered=threading.Event();release=threading.Event()
    def hold():
        entered.set()
        assert release.wait(5),'PROVIDER_BARRIER_TIMEOUT'
    p.on_create=hold
    with ThreadPoolExecutor(max_workers=2) as pool:
        one=pool.submit(c.post,url,headers=zaglavlje('A'),json={})
        try:
            assert entered.wait(5),'PROVIDER_NOT_REACHED'
            other=pool.submit(c.post,url,headers=zaglavlje('A'),json={}).result(timeout=5)
            assert other.json()['state']=='OUTCOME_UNKNOWN'
        finally:release.set()
        result=one.result(timeout=5)
    assert result.json()['state']=='CONFIRMED_GMAIL_DRAFT'
    assert p.creates==p.reads==1 and len(rows(b))==3

@pytest.mark.parametrize('bad',['missing_schema','wrong_scope','wrong_identity','other_actor','other_case','body_injection'])
def test_denied_operations_have_no_google_draft_or_claim(gmail_flow,bad):
    c,b,mp,url,p,a=gmail_flow;headers=zaglavlje('A');data={}
    if bad=='missing_schema':b.rpc_impl['matter_gmail_draft_ready']=lambda db,args:False
    elif bad=='wrong_scope':p.scope='openid email https://www.googleapis.com/auth/gmail.readonly'
    elif bad=='wrong_identity':p.identity['email']='someone-else@example.invalid'
    elif bad=='other_actor':headers=zaglavlje('B')
    elif bad=='other_case':url=url.replace(E['matter_a'],E['matter_b'])
    else:data={'token':'forbidden','url':'https://forbidden.invalid'}
    response=c.post(url,headers=headers,json=data)
    assert response.status_code in (404,409,422,503),response.text
    assert p.creates==p.reads==0 and rows(b)==[]

def test_changed_readback_cannot_be_confirmed_or_recreated(gmail_flow):
    c,b,mp,url,p,a=gmail_flow
    # Replace serialized subject after create, before provider GET.
    def change():
        key=next(iter(p.received))
        p.received[key]=p.received[key].replace(E['subject'].encode(),b'WRONG')
    # UTF-8 MIME subject may be encoded; use parsed message for exact control.
    from email.parser import BytesParser
    from email import policy
    def replace():
        key=next(iter(p.received));msg=BytesParser(policy=policy.SMTP).parsebytes(p.received[key])
        msg.replace_header('Subject','WRONG');p.received[key]=msg.as_bytes()
    p.on_create=replace
    assert c.post(url,headers=zaglavlje('A'),json={}).json()['state']=='READBACK_PENDING'
    assert c.post(url,headers=zaglavlje('A'),json={}).json()['state']=='READBACK_PENDING'
    assert p.creates==1 and len(rows(b))==2

def test_flag_revocation_during_create_preserves_id_without_new_read(gmail_flow):
    c,b,mp,url,p,a=gmail_flow
    p.on_create=lambda:mp.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','0')
    assert c.post(url,headers=zaglavlje('A'),json={}).status_code==404
    assert p.creates==1 and p.reads==0
    assert any(r['action']==service.CREATED for r in b.tabele['audit_immutable'])
    p.on_create=None;mp.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','1')
    assert c.post(url,headers=zaglavlje('A'),json={}).json()['state']=='CONFIRMED_GMAIL_DRAFT'
    assert p.creates==1 and p.reads==1

def test_case_revocation_after_read_blocks_publication_but_preserves_attempt(gmail_flow):
    c,b,mp,url,p,a=gmail_flow
    p.on_read=lambda:b.tabele['predmeti'][0].update(user_id=E['owner_y'])
    assert c.post(url,headers=zaglavlje('A'),json={}).status_code==404
    assert p.creates==p.reads==1
    assert not any(r['action']==service.RESULT for r in b.tabele['audit_immutable'])

@pytest.mark.parametrize('fault',['bcc','cc','duplicate_to','from','extra_html','message_id'])
def test_unreviewed_mime_changes_are_not_verified(gmail_flow,fault):
    c,b,mp,url,p,a=gmail_flow
    from email.parser import BytesParser
    from email import policy
    def change():
        key=next(iter(p.received));msg=BytesParser(policy=policy.SMTP).parsebytes(p.received[key])
        if fault in ('bcc','cc'):msg[fault]='hidden@example.invalid'
        elif fault=='duplicate_to':
            raw=msg.as_bytes();p.received[key]=b'To: hidden@example.invalid\r\n'+raw;return
        elif fault=='from':msg['From']='someone-else@example.invalid'
        elif fault=='message_id':msg.replace_header('Message-ID','<other@local.invalid>')
        else:
            from email.message import EmailMessage
            extra=EmailMessage();extra.set_content('<p>unreviewed HTML</p>',subtype='html');msg.attach(extra)
        p.received[key]=msg.as_bytes()
    p.on_create=change
    result=c.post(url,headers=zaglavlje('A'),json={})
    assert result.status_code==200 and result.json()['state']=='READBACK_PENDING'
    assert p.creates==1 and not any(r['action']==service.RESULT for r in rows(b))

def test_bad_confirmation_json_is_422_before_google(gmail_flow):
    c,b,mp,url,p,a=gmail_flow
    result=c.post(url,headers={**zaglavlje('A'),'Content-Type':'application/json'},content=b'{')
    assert result.status_code==422 and p.requests==[] and rows(b)==[]

def test_account_rebinding_cannot_replay_old_claim_on_another_google_account(gmail_flow):
    c,b,mp,url,p,a=gmail_flow;p.fault='read_unavailable'
    assert c.post(url,headers=zaglavlje('A'),json={}).json()['state']=='READBACK_PENDING'
    import json
    config=json.loads(__import__('os').environ[g.ENV]);config['grant_id']='00000000-0010-4000-8000-000000009799'
    mp.setenv(g.ENV,json.dumps(config))
    result=c.post(url,headers=zaglavlje('A'),json={})
    assert result.status_code==503 and p.creates==1 and p.reads==1

def test_revocation_at_result_commit_blocks_response_without_deleting_evidence(gmail_flow):
    c,b,mp,url,p,a=gmail_flow
    import shared.audit_immutable as audit
    original=audit.log_action
    async def revoke(action,**kwargs):
        value=await original(action,**kwargs)
        if action==service.RESULT:b.tabele['predmeti'][0]['user_id']=E['owner_y']
        return value
    mp.setattr(audit,'log_action',revoke)
    assert c.post(url,headers=zaglavlje('A'),json={}).status_code==404
    assert p.creates==p.reads==1 and len(rows(b))==3
