"""Offline orchestration/worker contracts; no real Auth/DB/OAuth/mail proof."""
import asyncio
import copy
import hashlib
import json
from datetime import datetime,timedelta,timezone
from email.message import EmailMessage
from types import SimpleNamespace
import httpx
import pytest
import shared.mailbox_ingress as ingress
from shared.mailbox_security import TokenCipher,TokenContext,MailboxSecurityError
from shared.mailbox_repository import MailboxConflict
from tests.test_mailbox_repository import UID,CID,OTHER,SELECTION,SCOPE,row

JID='55555555-5555-4555-8555-555555555555'
MID='66666666-6666-4666-8666-666666666666'
def run(coro):return asyncio.run(coro)
def mime():
    message=EmailMessage();message['Subject']='Synthetic source';message.set_content('Synthetic explicit test message.')
    message.add_attachment(b'Explicit synthetic attachment.',maintype='text',subtype='plain',filename='synthetic.txt')
    return message.as_bytes()

def grant(raw):return {'user_id':UID,'connection_id':CID,'selection_id':SELECTION['id'],'occurrence_id':'message1',
    'raw_sha256':hashlib.sha256(raw).hexdigest(),'matter_id':MID,'expires_at':(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat(),
    'classification':'SYNTHETIC','processor_destinations':[['model','http://127.0.0.1:4567']],'use_preparation_rules':False}

@pytest.fixture
def setup(monkeypatch):
    raw=mime();g=grant(raw);events=[];cipher=TokenCipher({'k1':b'1'*32},'k1')
    monkeypatch.setenv('VINDEX_MAILBOX_ENABLED','1');monkeypatch.setenv('VINDEX_MAILBOX_POLL_ENABLED','1')
    monkeypatch.setenv('VINDEX_MAILBOX_SYNTHETIC_ADMISSIONS',json.dumps([g]))
    class Repo:
        def __init__(self):
            self.value=row(token_expires_at=g['expires_at'],credential_envelope=cipher.encrypt(json.dumps({'access_token':'synthetic-access','refresh_token':'synthetic-refresh'}),TokenContext(UID,CID,'gmail','credentials')))
            self.links={};self.receipts={};self.jobs={};self.revoked=False
        async def get_connection(self,uid,cid):return copy.deepcopy({**self.value,'state':'REVOKED'} if self.revoked else self.value)
        async def claim(self,uid,cid,v,owner):
            assert v==self.value['version'];self.value.update(version=v+1,lease_owner=owner);events.append('claim');return copy.deepcopy(self.value)
        async def register_intake_links(self,uid,cid,v,owner,links):
            assert self.value['version']==v
            for item in links:
                if item['receipt_id'] in self.links:assert self.links[item['receipt_id']]==item
                self.links[item['receipt_id']]=copy.deepcopy(item)
            self.value['version']+=1;events.append('durable_link');return copy.deepcopy(self.value)
        async def authorize_receipt(self,uid,rid,sha):
            if self.revoked:raise MailboxSecurityError()
            assert self.links[rid]['content_sha256']==sha
            return self.link(rid)
        def link(self,rid):return {**self.links[rid],'connection_id':CID,'user_id':UID,'created_at':'2026-12-03T10:00:00+00:00','selection_id':SELECTION['id']}
        def authorize_intake_sync(self,uid,jid):
            if self.revoked:raise MailboxSecurityError()
            rid=next((k for k,v in self.jobs.items() if v==jid),None)
            if rid is None or rid not in self.links:raise MailboxConflict()
            return self.link(rid)
        async def commit_page(self,uid,cid,v,owner,old,next_,receipts):
            assert self.value['version']==v and self.value['cursor']==old
            self.value['cursor']=copy.deepcopy(next_);self.value['version']+=1
            for receipt in receipts:self.receipts[receipt['occurrence_id']]=receipt['fingerprint']
            events.append('checkpoint');return copy.deepcopy(self.value)
        async def release(self,uid,cid,v,owner):self.value['version']+=1;events.append('release');return copy.deepcopy(self.value)
    repo=Repo()
    class Bridge:
        pending=False;lost=False;matter_allowed=True
        async def user(self,uid):
            if repo.revoked:raise MailboxSecurityError()
            events.append('current_auth');return {'user_id':uid}
        async def matter(self,user,mid):
            assert user['user_id']==UID and mid==MID
            events.append('current_matter')
            return self.matter_allowed
        async def upload(self,user,files,ids):
            assert all(i in repo.links for i in ids);events.append('upload')
            for rid in ids:repo.jobs.setdefault(rid,JID)
            if self.lost:self.lost=False;raise TimeoutError()
            return {'rezultati':[{'ok':True,'receipt_id':rid,'job_id':repo.jobs[rid]} for rid in ids]}
        async def job(self,uid,jid):return {'id':jid,'status':'awaiting_review' if self.pending else 'completed'}
        async def finalize(self,user,jid,approved):assert approved==g;events.append('existing_finalize')
    bridge=Bridge();calls=[]
    def provider(request):
        calls.append(str(request.url))
        if request.url.path.endswith('/history'):
            return httpx.Response(200,json={'history':[{'id':'11','messagesAdded':[{'message':{'id':'message1','labelIds':[SELECTION['id']]}}]}],'historyId':'11'})
        assert request.url.path.endswith('/messages/message1')
        import base64
        return httpx.Response(200,json={'id':'message1','raw':base64.urlsafe_b64encode(raw).rstrip(b'=').decode()})
    runtime=SimpleNamespace(repository=repo,cipher=cipher)
    return SimpleNamespace(raw=raw,grant=g,repo=repo,bridge=bridge,events=events,calls=calls,poller=ingress.MailboxPoller(runtime,bridge,transport=httpx.MockTransport(provider)))

def test_positive_existing_intake_link_precedes_enqueue_and_checkpoint_follows_finalize(setup):
    result=run(setup.poller.tick(UID,CID))
    assert result=={'status':'CHECKPOINTED','checkpointed':True,'occurrences':1}
    assert setup.events.index('durable_link')<setup.events.index('upload')<setup.events.index('existing_finalize')<setup.events.index('checkpoint')
    assert len(setup.repo.jobs)==len(setup.repo.receipts)==1
    assert setup.repo.value['cursor']['history_id']=='11' and setup.repo.value['cursor']['last_successful_check']

def test_unknown_binding_stops_before_body_or_enqueue_or_cursor(setup,monkeypatch):
    monkeypatch.setenv('VINDEX_MAILBOX_SYNTHETIC_ADMISSIONS',json.dumps([{**setup.grant,'occurrence_id':'different'}]))
    before=copy.deepcopy(setup.repo.value['cursor'])
    with pytest.raises(MailboxSecurityError,match='MAILBOX_REVIEW_REQUIRED'):run(setup.poller.tick(UID,CID))
    assert len(setup.calls)==1 and not setup.repo.jobs and setup.repo.value['cursor']==before

def test_revoked_matter_stops_before_first_raw_body_fetch(setup):
    setup.bridge.matter_allowed=False
    with pytest.raises(MailboxSecurityError,match='ACCESS_UNCONFIRMED'):run(setup.poller.tick(UID,CID))
    assert len(setup.calls)==1 and not setup.repo.jobs and not setup.repo.links

@pytest.mark.parametrize('change',[{'classification':'UNKNOWN'},{'expires_at':'2000-01-01T00:00:00Z'},{'raw_sha256':'x'*64},{'use_preparation_rules':'yes'}])
def test_unknown_or_expired_processing_policy_is_not_body_read_authority(setup,monkeypatch,change):
    monkeypatch.setenv('VINDEX_MAILBOX_SYNTHETIC_ADMISSIONS',json.dumps([{**setup.grant,**change}]))
    with pytest.raises(MailboxSecurityError):run(setup.poller.tick(UID,CID))
    assert len(setup.calls)<=1 and not setup.repo.jobs

def test_changed_raw_content_never_reaches_intake(setup,monkeypatch):
    monkeypatch.setenv('VINDEX_MAILBOX_SYNTHETIC_ADMISSIONS',json.dumps([{**setup.grant,'raw_sha256':'0'*64}]))
    with pytest.raises(MailboxSecurityError,match='REVISION_CHANGED'):run(setup.poller.tick(UID,CID))
    assert not setup.repo.links and not setup.repo.jobs

def test_pending_review_does_not_finalize_or_advance_cursor(setup):
    setup.bridge.pending=True
    before=copy.deepcopy(setup.repo.value['cursor'])
    assert run(setup.poller.tick(UID,CID))=={'status':'NEEDS_REVIEW','checkpointed':False}
    assert setup.repo.value['cursor']==before and 'existing_finalize' not in setup.events

def test_lost_upload_reply_reconciles_same_durable_receipt_and_existing_job(setup):
    setup.bridge.lost=True
    with pytest.raises(TimeoutError):run(setup.poller.tick(UID,CID))
    first=copy.deepcopy(setup.repo.jobs)
    assert not setup.repo.receipts
    assert run(setup.poller.tick(UID,CID))['checkpointed'] is True
    assert setup.repo.jobs==first and len(first)==1

def test_new_delivery_same_bytes_retains_different_receipt_identity():
    a=ingress.receipt_id(CID,'delivery-one',0);b=ingress.receipt_id(CID,'delivery-two',0)
    assert a!=b and a==ingress.receipt_id(CID,'delivery-one',0)
    import uuid
    assert uuid.UUID(a).version==4

def test_worker_missing_durable_link_is_denied_before_any_processing(setup,monkeypatch):
    import shared.deps
    monkeypatch.setattr(shared.deps,'_get_supa',lambda:None)
    monkeypatch.setattr(ingress,'load_runtime',lambda _:SimpleNamespace(repository=setup.repo))
    async def actor(*_):return {'user_id':UID}
    monkeypatch.setattr(ingress,'worker_actor',actor)
    seen=[];before=copy.deepcopy((setup.repo.value,setup.repo.links,setup.repo.receipts,setup.repo.jobs))
    @ingress.durable_mailbox_job
    async def process(self,job):seen.append('OCR/model');return False
    # Missing durable bindings must fail with the repository contract, never
    # an accidental StopIteration/RuntimeError or an unbounded executor wait.
    with pytest.raises(MailboxConflict,match='binding changed'):
        run(asyncio.wait_for(process(None,{'id':JID,'uploaded_by':UID,'idempotency_key':UID+':mailbox:v1:'+ingress.receipt_id(CID,'message1',0)}),timeout=2.0))
    assert not seen
    assert (setup.repo.value,setup.repo.links,setup.repo.receipts,setup.repo.jobs)==before

def test_worker_revoke_between_boundaries_stops_without_legacy_fallback(setup,monkeypatch):
    import shared.deps,shared.kancelarija_utils
    run(setup.poller.tick(UID,CID))
    monkeypatch.setattr(shared.deps,'_get_supa',lambda:None)
    monkeypatch.setattr(ingress,'load_runtime',lambda _:SimpleNamespace(repository=setup.repo))
    async def actor(*_):return {'user_id':UID}
    async def office(*_):return None
    monkeypatch.setattr(ingress,'worker_actor',actor);monkeypatch.setattr(shared.kancelarija_utils,'get_kancelarija_id',office)
    stages=[]
    @ingress.durable_mailbox_job
    async def process(self,job):
        from shared.email_ingress_context import ensure_email_allowed
        ensure_email_allowed();stages.append('before-OCR');setup.repo.revoked=True
        ensure_email_allowed();stages.append('model');return False
    with pytest.raises(Exception):run(process(None,{'id':JID,'uploaded_by':UID,'idempotency_key':UID+':mailbox:v1:'+next(iter(setup.repo.jobs))}))
    assert stages==['before-OCR']

def test_existing_nonmailbox_intake_is_unchanged_even_while_mailbox_disabled(monkeypatch):
    monkeypatch.delenv('VINDEX_MAILBOX_ENABLED',raising=False)
    @ingress.durable_mailbox_job
    async def process(self,job):return job['id']
    assert run(process(None,{'id':JID,'idempotency_key':UID+':receipt:v1:'+CID}))==JID

def test_containment_disabled_runtime_blocks_marked_job_before_any_processing(setup,monkeypatch):
    import shared.deps
    monkeypatch.setattr(shared.deps,'_get_supa',lambda:None)
    monkeypatch.delenv('VINDEX_MAILBOX_ENABLED',raising=False)
    seen=[]
    @ingress.durable_mailbox_job
    async def process(self,job):seen.append('Storage/OCR/model');return False
    with pytest.raises(MailboxSecurityError,match='NOT_CONFIGURED'):
        run(process(None,{'id':JID,'uploaded_by':UID,'idempotency_key':UID+':mailbox:v1:'+CID}))
    assert seen==[]
    assert run(process(None,{'id':JID,'uploaded_by':UID,'idempotency_key':UID+':receipt:v1:'+CID})) is False
    assert seen==['Storage/OCR/model']

@pytest.mark.parametrize('boundary',['classify','entities','ocr'])
def test_marked_job_unknown_or_remote_processor_denied_before_leaf_dispatch(setup,monkeypatch,boundary):
    import sys
    from pathlib import Path
    import shared.deps,shared.kancelarija_utils,shared.intake_classify,shared.intake_extract
    from shared.intake_worker import IntakeWorker
    from shared.ai_provenance import ProcessingDenied
    run(setup.poller.tick(UID,CID));seen=[]
    monkeypatch.setattr(shared.deps,'_get_supa',lambda:None)
    monkeypatch.setattr(ingress,'load_runtime',lambda _:SimpleNamespace(repository=setup.repo))
    async def actor(*_):return {'user_id':UID}
    async def office(*_):return None
    async def leaf(*_):seen.append(boundary);return {}
    monkeypatch.setattr(ingress,'worker_actor',actor);monkeypatch.setattr(shared.kancelarija_utils,'get_kancelarija_id',office)
    monkeypatch.setattr(shared.intake_classify,'classify',leaf);monkeypatch.setattr(shared.intake_extract,'extract_all_entities',leaf)
    monkeypatch.setitem(sys.modules,'uploaded_doc.extractor',SimpleNamespace(extract=lambda *_:seen.append('ocr')))
    monkeypatch.setenv('OPENAI_BASE_URL','https://api.openai.com/v1')
    @ingress.durable_mailbox_job
    async def process(self,job):
        if boundary=='classify':return await IntakeWorker._classify('Synthetic approved input')
        if boundary=='entities':return await IntakeWorker._extract_entities('Synthetic approved input')
        return IntakeWorker._extract_text(Path('synthetic.txt'))
    with pytest.raises(ProcessingDenied):run(process(None,{'id':JID,'uploaded_by':UID,'idempotency_key':UID+':mailbox:v1:'+next(iter(setup.repo.jobs))}))
    assert seen==[]

@pytest.mark.parametrize('boundary',['classify','entities','ocr'])
def test_marked_job_explicit_loopback_or_local_processor_positive_control(setup,monkeypatch,boundary):
    import sys
    from pathlib import Path
    import shared.deps,shared.kancelarija_utils,shared.intake_classify,shared.intake_extract
    from shared.intake_worker import IntakeWorker
    setup.grant['processor_destinations'].append(['ocr','local:tesseract'])
    monkeypatch.setenv('VINDEX_MAILBOX_SYNTHETIC_ADMISSIONS',json.dumps([setup.grant]))
    run(setup.poller.tick(UID,CID));seen=[]
    monkeypatch.setattr(shared.deps,'_get_supa',lambda:None)
    monkeypatch.setattr(ingress,'load_runtime',lambda _:SimpleNamespace(repository=setup.repo))
    async def actor(*_):return {'user_id':UID}
    async def office(*_):return None
    async def leaf(*_):seen.append(boundary);return {'actual_leaf_called':True}
    monkeypatch.setattr(ingress,'worker_actor',actor);monkeypatch.setattr(shared.kancelarija_utils,'get_kancelarija_id',office)
    monkeypatch.setattr(shared.intake_classify,'classify',leaf);monkeypatch.setattr(shared.intake_extract,'extract_all_entities',leaf)
    def ocr(*_):seen.append('ocr');return {'actual_leaf_called':True}
    monkeypatch.setitem(sys.modules,'uploaded_doc.extractor',SimpleNamespace(extract=ocr))
    monkeypatch.setenv('OPENAI_BASE_URL','http://127.0.0.1:4567')
    @ingress.durable_mailbox_job
    async def process(self,job):
        if boundary=='classify':return await IntakeWorker._classify('Synthetic approved input')
        if boundary=='entities':return await IntakeWorker._extract_entities('Synthetic approved input')
        return IntakeWorker._extract_text(Path('synthetic.txt'))
    result=run(process(None,{'id':JID,'uploaded_by':UID,'idempotency_key':UID+':mailbox:v1:'+next(iter(setup.repo.jobs))}))
    assert result=={'actual_leaf_called':True} and seen==[boundary]

def test_unmarked_legacy_classify_is_not_given_new_processor_policy(monkeypatch):
    import shared.intake_classify
    from shared.intake_worker import IntakeWorker
    calls=[]
    async def legacy(text):calls.append(text);return {'legacy':True}
    monkeypatch.setattr(shared.intake_classify,'classify',legacy)
    monkeypatch.setenv('OPENAI_BASE_URL','https://api.openai.com/v1')
    assert run(IntakeWorker._classify('Legacy synthetic unit input'))=={'legacy':True}
    assert calls==['Legacy synthetic unit input']

def test_current_matter_lookup_uses_existing_owner_predicate_and_unknown_fails_closed():
    seen=[]
    class Query:
        def select(self,value):seen.append(('select',value));return self
        def eq(self,key,value):seen.append((key,value));return self
        def maybe_single(self):return self
        def execute(self):return SimpleNamespace(data={'id':MID})
    bridge=ingress.IntakeBridge(SimpleNamespace(table=lambda name:(seen.append(('table',name)) or Query())))
    assert run(bridge.matter({'user_id':UID},MID)) is True
    assert seen==[('table','predmeti'),('select','id'),('id',MID),('user_id',UID)]
    class Broken(Query):
        def execute(self):raise TimeoutError()
    with pytest.raises(MailboxSecurityError,match='ACCESS_UNCONFIRMED'):
        run(ingress.IntakeBridge(SimpleNamespace(table=lambda _:Broken())).matter({'user_id':UID},MID))

@pytest.mark.parametrize('approved',[False,True])
def test_real_bridge_finalize_gates_processors_before_existing_handler(setup,monkeypatch,approved):
    import shared.mailbox_repository,shared.kancelarija_utils,routers.smart_intake
    from shared.ai_provenance import ProcessingDenied
    for operation in ('embedding','vector'):
        setup.grant['processor_destinations'].append([operation,'http://127.0.0.1:4567'])
    monkeypatch.setenv('VINDEX_MAILBOX_SYNTHETIC_ADMISSIONS',json.dumps([setup.grant]))
    run(setup.poller.tick(UID,CID));seen=[]
    monkeypatch.setattr(shared.mailbox_repository,'MailboxRepository',lambda _:setup.repo)
    async def office(*_):return None
    async def finalized(*args,**kwargs):seen.append('existing-handler');return {'ok':True,'predmet_id':MID}
    monkeypatch.setattr(shared.kancelarija_utils,'get_kancelarija_id',office)
    monkeypatch.setattr(routers.smart_intake,'finalize_intake_job',finalized)
    monkeypatch.setenv('OPENAI_BASE_URL','http://127.0.0.1:4567' if approved else 'https://api.openai.com/v1')
    monkeypatch.setenv('PINECONE_HOST','http://127.0.0.1:4567')
    task=ingress.IntakeBridge(None).finalize({'user_id':UID},JID,setup.grant)
    if approved:
        assert run(task)=={'ok':True,'predmet_id':MID} and seen==['existing-handler']
    else:
        with pytest.raises(ProcessingDenied):run(task)
        assert seen==[]

def test_existing_lifecycle_runs_bounded_tick_without_browser_then_stops(setup,monkeypatch):
    import shared.deps
    handlers={};calls=[]
    class App:
        def on_event(self,name):
            def register(fn):handlers[name]=fn;return fn
            return register
    class Poller:
        def __init__(self,*_):pass
        async def tick(self,uid,cid):
            calls.append((uid,cid));ingress._stop.set()
    monkeypatch.setattr(shared.deps,'_get_supa',lambda:None)
    monkeypatch.setattr(ingress,'load_runtime',lambda _:None)
    monkeypatch.setattr(ingress,'MailboxPoller',Poller)
    ingress.install_lifecycle(App())
    async def scenario():
        await handlers['startup']()
        await asyncio.wait_for(ingress._task,1)
        await handlers['shutdown']()
    run(scenario())
    assert calls==[(UID,CID)] and ingress._task is None

def test_disabled_lifecycle_starts_no_mail_task_or_private_config_read(monkeypatch):
    monkeypatch.delenv('VINDEX_MAILBOX_ENABLED',raising=False)
    handlers={}
    class App:
        def on_event(self,name):
            def register(fn):handlers[name]=fn;return fn
            return register
    monkeypatch.setattr(ingress,'load_runtime',lambda *_:(_ for _ in ()).throw(AssertionError('private config touched')))
    ingress.install_lifecycle(App())
    async def scenario():
        await handlers['startup']();await handlers['shutdown']()
    run(scenario())
    assert ingress._task is None

def test_real_decorated_upload_accepts_bridge_request_and_retains_normal_rate_limit():
    from fastapi import HTTPException
    from slowapi.errors import RateLimitExceeded
    from shared.rate import limiter
    limiter.reset() # Existing test-isolation API; wrapper and20/min limit stay active.
    bridge=ingress.IntakeBridge(None)
    try:
        for _ in range(20):
            with pytest.raises(HTTPException) as error:
                run(bridge.upload({'user_id':UID},[],[]))
            # Reaches actual route's first input check, before DB/Storage/OCR.
            assert error.value.status_code==422
        with pytest.raises(RateLimitExceeded):run(bridge.upload({'user_id':UID},[],[]))
    finally:limiter.reset()

def test_mailbox_idempotency_marker_cannot_be_created_from_normal_receipt_context():
    from shared.email_ingress_context import email_receipts,mailbox_receipts,intake_receipt_key,intake_source
    with email_receipts(UID,[CID]):assert intake_receipt_key(UID,CID)==UID+':receipt:v1:'+CID
    with mailbox_receipts(UID,[CID]):
        assert intake_receipt_key(UID,CID)==UID+':mailbox:v1:'+CID and intake_source(UID,[CID])=='email'
        with pytest.raises(Exception):intake_receipt_key(OTHER,CID)
    assert intake_source(UID,None)=='dropzone'

def test_mime_html_only_or_path_traversal_is_not_accepted():
    message=EmailMessage();message.set_content('<b>not plain</b>',subtype='html');message.add_attachment(b'attachment',maintype='text',subtype='plain',filename='../unsafe.txt')
    with pytest.raises(MailboxSecurityError):ingress.normalize(message.as_bytes())


def test_future_gmail_checkpoint_preserves_the_one_time_read_marker(setup):
    setup.repo.value["cursor"]["manual_test_read_v1"] = True
    result = run(setup.poller.tick(UID, CID))
    assert result["checkpointed"] and setup.repo.value["cursor"]["manual_test_read_v1"] is True
