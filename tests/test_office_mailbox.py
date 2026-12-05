"""Transport contract only. Real Auth/PG/Storage are separate S04 LAB nodes."""
import asyncio
import base64
from email.message import EmailMessage
import hashlib
import json
from types import SimpleNamespace
from uuid import uuid4
import httpx
import pytest
from shared.office_instance import OfficeDenied
from shared.office_mailbox import OfficeMailboxIngress, OfficeMailboxes, configured_cipher, enabled, source_id
from shared.mailbox_security import TokenCipher, TokenContext


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.setenv('VINDEX_BENI_OFFICE_ENABLED','1');monkeypatch.setenv('VINDEX_BENI_OFFICE_MAILBOX_ENABLED','1')
    actor,cid,sid=[str(uuid4()) for _ in range(3)];cipher=TokenCipher({'s04':b't'*32},'s04')
    plain=b'%PDF-1.7\nSYNTHETIC attachment; not a real matter.\n%%EOF'
    mail=EmailMessage();mail.set_content('Synthetic body');mail.add_attachment(plain,maintype='application',subtype='pdf',filename='synthetic.pdf');raw=mail.as_bytes()
    row={'id':sid,'actor_id':actor,'connection_id':cid,'selection_id':'Label-S04','occurrence_id':'event1','connection_version':2,
         'raw_sha256':hashlib.sha256(raw).hexdigest(),'content_sha256':hashlib.sha256(plain).hexdigest(),'mime_type':'application/pdf',
         'cursor':{'history_id':'10','page_token':None},'storage_path':'beni-office/'+str(uuid4())+'/'+sid,
         'granted_scopes':['https://www.googleapis.com/auth/gmail.readonly'],
         'credential_envelope':cipher.encrypt(json.dumps({'access_token':'synthetic-only'}),TokenContext(actor,cid,'gmail','credentials'))}
    state={'calls':[],'uploads':[],'notes':[],'ingested':False,'checks':0,'history_status':200,'raw_status':200}
    class Bucket:
        def upload(self,path,wire,options):
            state['uploads'].append(wire)
            if state.get('upload_response_lost'):raise TimeoutError()
        def download(self,path):return state['uploads'][-1]
    client=SimpleNamespace(storage=SimpleNamespace(from_=lambda name:Bucket()))
    instance=SimpleNamespace(kind='control',client=client)
    def transport(request):
        state['calls'].append(request.url.path)
        if state.get('timeout'):raise httpx.ReadTimeout('synthetic timeout')
        if request.url.path.endswith('/history'):
            if state['history_status']!=200:return httpx.Response(state['history_status'])
            labels=['Label-S04'] if not state.get('unselected') else ['OTHER']
            return httpx.Response(200,json={'historyId':'11','history':[{'id':'11','messagesAdded':[{'message':{'id':'event1','labelIds':labels}}]}]})
        if state['raw_status']!=200:return httpx.Response(state['raw_status'])
        return httpx.Response(200,json={'id':'event1','raw':base64.urlsafe_b64encode(raw).decode()})
    ingress=OfficeMailboxIngress(instance,cipher,b'f'*32,transport=httpx.MockTransport(transport))
    async def call(action,args):
        if action=='lease':return {'ingested':True} if state['ingested'] else dict(row)
        if action=='check':
            state['checks']+=1
            if state.get('revoke_after_history') and state['calls']:raise OfficeDenied('REVOKED')
            return dict(row)
        if action=='note':state['notes'].append(args['issue']);return {}
        if action=='received':
            state['ingested']=True
            if state.get('commit_response_lost'):raise TimeoutError()
            return {'ingested':True,'source_id':sid}
        if action=='readback':return {'ingested':state['ingested'],'source_id':sid}
        raise AssertionError(action)
    monkeypatch.setattr(ingress.store,'acall',call)
    return ingress,row,state


def run(fixture):
    ingress,row,state=fixture
    return asyncio.run(ingress.tick(row['id'],1))


def test_archived_user_label_no_inbox_and_replay(fixture):
    assert run(fixture)['ingested']
    _,_,state=fixture;assert len(state['calls'])==2 and len(state['uploads'])==1
    assert run(fixture)['ingested'];assert len(state['calls'])==2 and len(state['uploads'])==1


@pytest.mark.parametrize('phase,status,issue',[('history',429,'rate_limited'),('history',410,'history_expired'),('history',401,'reauth_required'),('history',500,'temporary'),('raw',403,'reauth_required')])
def test_provider_error_visible_without_admission(fixture,phase,status,issue):
    _,_,state=fixture;state[phase+'_status']=status
    assert run(fixture)=={'stopped':True,'issue':issue}
    assert not state['ingested'] and not state['uploads'] and state['notes']==[issue]


def test_unselected_message_body_never_fetched(fixture):
    _,_,state=fixture;state['unselected']=True
    assert run(fixture)['waiting'];assert len(state['calls'])==1 and not state['uploads']


def test_revoke_between_metadata_and_body(fixture):
    _,_,state=fixture;state['revoke_after_history']=True
    assert run(fixture)['stopped'];assert len(state['calls'])==1 and not state['uploads']


@pytest.mark.parametrize('field',['raw_sha256','content_sha256'])
def test_changed_immutable_fingerprint_stops(fixture,field):
    _,row,state=fixture;row[field]='f'*64
    assert run(fixture)['issue']=='revision_conflict' and not state['uploads'] and not state['ingested']


@pytest.mark.parametrize('lost',['upload_response_lost','commit_response_lost'])
def test_known_internal_commit_readback_without_duplicate(fixture,lost):
    _,_,state=fixture;state[lost]=True
    assert run(fixture)['ingested'];assert len(state['uploads'])==1 and len(state['calls'])==2


def test_disabled_without_rpc(monkeypatch):
    monkeypatch.delenv('VINDEX_BENI_OFFICE_MAILBOX_ENABLED',raising=False)
    instance=SimpleNamespace(kind='control',client=None)
    assert not enabled()
    with pytest.raises(OfficeDenied):OfficeMailboxes(instance).call('lease',{})


@pytest.mark.parametrize('keys,active',[({},'x'),({'x':'bad'},'x'),({'x':base64.urlsafe_b64encode(b'x'*32).decode(),'y':'bad'},'x')])
def test_only_one_scoped_valid_key(monkeypatch,keys,active):
    monkeypatch.setenv('VINDEX_BENI_OFFICE_MAILBOX_TOKEN_KEYS_JSON',json.dumps(keys));monkeypatch.setenv('VINDEX_BENI_OFFICE_MAILBOX_TOKEN_ACTIVE_KEY_ID',active)
    with pytest.raises(OfficeDenied):configured_cipher()


def test_source_identity_is_event_not_content():
    office,cid=str(uuid4()),str(uuid4())
    assert source_id(office,cid,'event1')==source_id(office,cid,'event1')
    assert source_id(office,cid,'event1')!=source_id(office,cid,'event2')


def test_timeout_is_visible_no_admission(fixture):
    _,_,state=fixture;state['timeout']=True
    assert run(fixture)=={'stopped':True,'issue':'temporary'}
    assert len(state['calls'])==1 and not state['ingested'] and not state['uploads']


def test_competing_legacy_poller_disables_new_path(monkeypatch):
    monkeypatch.setenv('VINDEX_BENI_OFFICE_ENABLED','1')
    monkeypatch.setenv('VINDEX_BENI_OFFICE_MAILBOX_ENABLED','1')
    monkeypatch.setenv('VINDEX_MAILBOX_POLL_ENABLED','1')
    assert not enabled()


def test_private_envelope_rebind_rejected_without_transport(fixture,caplog):
    _,row,state=fixture;row['connection_id']=str(uuid4())
    assert run(fixture)=={'stopped':True,'issue':'reauth_required'}
    assert state['calls']==[] and not state['uploads']
    text=caplog.text
    assert row['credential_envelope'] not in text and 'synthetic-only' not in text
