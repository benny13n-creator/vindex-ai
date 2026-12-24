"""Normal ASGI draft contract with named Auth/DB/Storage/provider doubles."""
import copy,threading,uuid
from email import policy
from email.parser import BytesParser
import pytest
from tests.output10_harness import flow,E
from tests.test_output10_word import prepare as word_prepare
from tests.ns005_harness import zaglavlje

@pytest.fixture
def draft(flow):
    c,b,mp=flow
    from shared import matter_draft_adapter as service
    word=word_prepare(c).json()
    eml=c.post('/api/predmeti/'+E['matter_a']+'/poruke/eml',headers=zaglavlje('A'),json={
      'attachment_id':word['id'],'attachment_sha256':word['sha256'],'recipient':E['recipient'],
      'recipient_confirmed':True,'subject':E['subject'],'body':E['mail_body']})
    assert eml.status_code==200,eml.text
    url='/api/predmeti/'+E['matter_a']+'/poruke/eml/'+eml.json()['id']+'/test-nacrt'
    class Provider:
        kind='LOCAL_TEST_DRAFT_ONLY'
        def __init__(self):self.received={};self.creates=0;self.reads=0;self.sends=0;self.fault=None
        def create_draft(self,raw):
            if self.fault=='before':raise service.DefinitelyNotSent()
            self.creates+=1;key='SYNTHETIC-DRAFT-'+str(uuid.uuid4());self.received[key]=raw
            if self.fault=='after':raise TimeoutError('accepted; reply lost')
            return key
        def read_draft(self,key):self.reads+=1;return self.received[key]
        def send(self,*a):self.sends+=1;raise AssertionError('SEND_FORBIDDEN')
    provider=Provider();mp.setattr(service,'_adapter',provider)
    # Exact semantic constraint of SQL175; lock is a test double, not the DB proof.
    import shared.audit_immutable as audit
    original=audit.log_action;lock=threading.Lock()
    async def unique(action,**kwargs):
        if action in (service.CLAIM,service.RESULT):
            with lock:
                if any(x.get('action')==action and x.get('user_id')==kwargs['user_id'] and x.get('resource_id')==kwargs['resource_id'] for x in b.tabele['audit_immutable']):return None
                return await original(action,**kwargs)
        return await original(action,**kwargs)
    mp.setattr(audit,'log_action',unique)
    return c,b,mp,url,provider,service,word

def test_draft_create_and_independent_readback_same_docx_no_send(draft):
    c,b,mp,url,p,s,word=draft
    before=copy.deepcopy(b.tabele['staging_memory'])
    r=c.post(url,headers=zaglavlje('A'));assert r.status_code==200,r.text
    assert r.json()['state']=='CONFIRMED_TEST_DRAFT' and r.json()['live_gmail'] is False
    for _ in range(2):assert c.post(url,headers=zaglavlje('A')).json()['test_draft_id']==r.json()['test_draft_id']
    assert c.get(url,headers=zaglavlje('A')).json()['test_draft_id']==r.json()['test_draft_id']
    raw=p.read_draft(r.json()['test_draft_id']);contract=s.mime_contract(raw)
    assert contract['recipient']==E['recipient'] and contract['subject']==E['subject']
    assert contract['body'].replace('\r\n','\n').rstrip('\n')==E['mail_body']
    assert contract['attachment_sha256']==word['sha256']
    assert contract['mime']=='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    assert contract['filename']=='Nacrt-rev-2.docx'
    assert p.creates==1 and p.reads==2 and p.sends==0 and b.tabele['staging_memory']==before

@pytest.mark.parametrize('fault,state,creates',[('before','NOT_SENT',0),('after','OUTCOME_UNKNOWN',1)])
def test_provider_outcomes_do_not_blindly_replay(draft,fault,state,creates):
    c,b,mp,url,p,s,word=draft;p.fault=fault
    first=c.post(url,headers=zaglavlje('A'));assert first.status_code==200,first.text
    assert first.json()['state']==state and first.json()['automatic_retry_allowed'] is False
    p.fault=None
    assert c.post(url,headers=zaglavlje('A')).json()['state']==state
    assert c.get(url,headers=zaglavlje('A')).json()['state']==state
    assert p.creates==creates and p.sends==0

def test_claim_commit_with_unknown_ack_has_zero_provider_calls(draft):
    c,b,mp,url,p,s,word=draft
    import shared.audit_immutable as audit
    original=audit.log_action
    async def lose_ack(action,**kwargs):
        result=await original(action,**kwargs)
        return None if action==s.CLAIM else result
    mp.setattr(audit,'log_action',lose_ack)
    assert c.post(url,headers=zaglavlje('A')).json()['state']=='OUTCOME_UNKNOWN'
    assert c.post(url,headers=zaglavlje('A')).json()['state']=='OUTCOME_UNKNOWN'
    assert p.creates==p.reads==p.sends==0

def test_other_case_off_and_missing_adapter_are_closed(draft):
    c,b,mp,url,p,s,word=draft
    assert c.post(url.replace(E['matter_a'],E['matter_b']),headers=zaglavlje('A')).status_code==404
    mp.setattr(s,'_adapter',None)
    assert c.post(url,headers=zaglavlje('A')).status_code==404
    mp.setattr(s,'_adapter',p);mp.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','0')
    assert c.post(url,headers=zaglavlje('A')).status_code==404
    assert p.creates==p.sends==0

def test_no_environment_can_silently_enable_a_live_writer(monkeypatch):
    from shared import matter_draft_adapter as s
    monkeypatch.delenv('R13_OUTPUT10_ACCEPTANCE',raising=False)
    with pytest.raises(ValueError,match='ENVIRONMENT_REFUSED'):s.configure_test_adapter(object())


def test_concurrent_clicks_have_one_claim_and_one_provider_create(draft):
    from concurrent.futures import ThreadPoolExecutor
    c,b,mp,url,p,s,word=draft
    entered=threading.Event();release=threading.Event();original=p.create_draft
    def held(raw):
        entered.set()
        assert release.wait(5),'TEST_PROVIDER_BARRIER_TIMEOUT'
        return original(raw)
    mp.setattr(p,'create_draft',held)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(c.post,url,headers=zaglavlje('A'))
        try:
            assert entered.wait(5),'TEST_PROVIDER_NOT_ENTERED'
            second=pool.submit(c.post,url,headers=zaglavlje('A')).result(timeout=5)
            assert second.status_code==200 and second.json()['state']=='OUTCOME_UNKNOWN'
        finally:release.set()
        result=first.result(timeout=5)
    assert result.status_code==200 and result.json()['state']=='CONFIRMED_TEST_DRAFT'
    assert p.creates==p.reads==1 and p.sends==0
    assert sum(x['action']==s.CLAIM for x in b.tabele['audit_immutable'])==1
    assert sum(x['action']==s.RESULT for x in b.tabele['audit_immutable'])==1


def test_result_commit_lost_ack_is_read_back_without_create(draft):
    c,b,mp,url,p,s,word=draft
    import shared.audit_immutable as audit
    original=audit.log_action
    async def lose_ack(action,**kwargs):
        actual=await original(action,**kwargs)
        return None if action==s.RESULT else actual
    mp.setattr(audit,'log_action',lose_ack)
    first=c.post(url,headers=zaglavlje('A')).json()
    assert first['state']=='CONFIRMED_TEST_DRAFT'
    assert c.get(url,headers=zaglavlje('A')).json()['test_draft_id']==first['test_draft_id']
    assert c.post(url,headers=zaglavlje('A')).json()['test_draft_id']==first['test_draft_id']
    assert p.creates==p.reads==1 and p.sends==0


def test_wrong_provider_readback_is_not_confirmed_or_repeated(draft):
    c,b,mp,url,p,s,word=draft
    original=p.read_draft
    def wrong(identity):
        message=BytesParser(policy=policy.SMTP).parsebytes(original(identity))
        message.replace_header('Subject','WRONG SUBJECT')
        return message.as_bytes()
    mp.setattr(p,'read_draft',wrong)
    assert c.post(url,headers=zaglavlje('A')).json()['state']=='OUTCOME_UNKNOWN'
    assert c.post(url,headers=zaglavlje('A')).json()['state']=='OUTCOME_UNKNOWN'
    assert p.creates==p.reads==1 and p.sends==0
