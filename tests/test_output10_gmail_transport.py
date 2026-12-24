"""Actual HTTPX Gmail protocol over a named MockTransport, never real Google."""
import base64
from datetime import datetime,timedelta,timezone
from email.message import EmailMessage
from email.policy import SMTP
import json
from urllib.parse import parse_qs
import pytest
import httpx
from fastapi import HTTPException
from shared import matter_gmail_transport as g
from shared.mailbox_security import TokenCipher,TokenContext
from tests.output10_harness import E

OWNER=E['owner_x']
GRANT='00000000-0010-4000-8000-000000009701'
ADDRESS='synthetic-founder@example.invalid'
SUBJECT='synthetic-google-sub-1'

def provision(mp):
    mp.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','1')
    mp.setenv('VINDEX_MATTER_OUTPUTS_TEST_USER_ID',OWNER)
    mp.setenv(g.FLAG,'1')
    key=bytes(range(32));encoded=base64.urlsafe_b64encode(key).rstrip(b'=').decode()
    mp.setenv('VINDEX_MAILBOX_TOKEN_KEYS_JSON',json.dumps({'synthetic':encoded}))
    mp.setenv('VINDEX_MAILBOX_TOKEN_ACTIVE_KEY_ID','synthetic')
    mp.setenv('VINDEX_MAILBOX_GMAIL_CLIENT_ID','synthetic.apps.googleusercontent.com')
    mp.setenv('VINDEX_MAILBOX_GMAIL_CLIENT_SECRET','synthetic-client-secret-no-account')
    payload={'version':1,'purpose':g.PURPOSE,'owner_id':OWNER,'grant_id':GRANT,
             'account_email':ADDRESS,'account_sub':SUBJECT,'client_id':'synthetic.apps.googleusercontent.com',
             'refresh_token':'synthetic-refresh-no-account'}
    cipher=TokenCipher({'synthetic':key},'synthetic')
    def seal(value):
        return cipher.encrypt(json.dumps(value),TokenContext(OWNER,GRANT,'gmail','credentials'))
    config={'version':1,'owner_id':OWNER,'grant_id':GRANT,'revision':1,'account_email':ADDRESS,
            'account_sub':SUBJECT,'expires_at':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),
            'credential_envelope':seal(payload)}
    mp.setenv(g.ENV,json.dumps(config))
    return config,payload,seal

class GoogleDouble:
    def __init__(self):
        self.requests=[];self.creates=0;self.reads=0;self.received={};self.fault=None
        self.scope='openid email '+g.COMPOSE;self.identity={'sub':SUBJECT,'email':ADDRESS,'email_verified':True}
        self.on_create=None;self.on_read=None
    def handle(self,request):
        self.requests.append((request.method,str(request.url)))
        if str(request.url)==g.TOKEN_URL:
            assert request.method=='POST'
            fields=parse_qs(request.content.decode())
            assert fields['grant_type']==['refresh_token'] and fields['refresh_token']==['synthetic-refresh-no-account']
            if self.fault=='redirect':
                return httpx.Response(302,headers={'location':'https://forbidden.invalid/steal'})
            if self.fault=='token_error':return httpx.Response(401,json={'private':'never expose provider details'})
            return httpx.Response(200,json={'access_token':'synthetic-access-no-account','token_type':'Bearer',
                'expires_in':3600,'scope':self.scope})
        assert request.headers['Authorization']=='Bearer synthetic-access-no-account'
        if str(request.url)==g.IDENTITY_URL:
            assert request.method=='GET'
            return httpx.Response(200,json=self.identity)
        if str(request.url)==g.DRAFT_URL:
            assert request.method=='POST'
            encoded=json.loads(request.content)['message']['raw']
            raw=base64.urlsafe_b64decode(encoded+'='*(-len(encoded)%4))
            self.creates+=1;identity='synthetic-draft-'+str(self.creates);self.received[identity]=raw
            if self.on_create:self.on_create()
            if self.fault=='create_reply_lost':raise httpx.ReadTimeout('synthetic accepted, response lost')
            return httpx.Response(200,json={'id':identity,'message':{'id':'synthetic-message'}})
        assert request.method=='GET' and str(request.url).startswith(g.DRAFT_URL+'/synthetic-draft-')
        identity=request.url.path.rsplit('/',1)[-1]
        assert request.url.params==httpx.QueryParams({'format':'raw'})
        self.reads+=1
        if self.on_read:self.on_read()
        if self.fault=='read_unavailable':return httpx.Response(503,json={'error':'synthetic'})
        raw=self.received[identity]
        if self.fault=='wrong_content':raw=raw.replace(b'SYNTHETIC subject',b'OTHER subject')
        return httpx.Response(200,json={'id':identity,'message':{'id':'synthetic-message',
            'raw':base64.urlsafe_b64encode(raw).rstrip(b'=').decode()}})

@pytest.fixture
def configured(monkeypatch):
    config,payload,seal=provision(monkeypatch)
    double=GoogleDouble()
    return monkeypatch,config,payload,seal,double

def client(fixture):
    return g.GmailDraftClient(OWNER,transport=httpx.MockTransport(fixture[-1].handle))

def raw_message():
    m=EmailMessage(policy=SMTP);m['To']='receiver@example.invalid';m['Subject']='SYNTHETIC subject'
    m.set_content('Čuvana napomena — Ћирилица',charset='utf-8')
    m.add_attachment(b'EXACT SYNTHETIC DOCX BYTES',maintype='application',
                     subtype='vnd.openxmlformats-officedocument.wordprocessingml.document',filename='Nacrt-ћирилица.docx')
    return m.as_bytes()

def test_official_create_and_raw_read_decode_same_mime_no_send(configured):
    c=client(configured);d=configured[-1];c.authenticate();raw=raw_message()
    identity=c.create_draft(raw)
    assert c.read_draft(identity)==raw and d.received[identity]==raw
    assert d.creates==d.reads==1
    assert [m for m,u in d.requests]==['POST','GET','POST','GET']
    assert all('/send' not in url and '/messages' not in url and '/history' not in url for _,url in d.requests)
    assert not hasattr(c,'send') and 'synthetic-refresh' not in repr(c) and ADDRESS not in repr(c.grant)

@pytest.mark.parametrize('scope',['', 'openid email https://www.googleapis.com/auth/gmail.readonly',
                                  'openid email '+g.COMPOSE+' https://mail.google.com/'])
def test_missing_or_broader_scope_stops_before_draft(configured,scope):
    configured[-1].scope=scope;c=client(configured)
    with pytest.raises(g.GmailUnavailable,match='SCOPE_UNCONFIRMED'):c.authenticate()
    assert configured[-1].creates==configured[-1].reads==0

@pytest.mark.parametrize('key,value',[('email','wrong@example.invalid'),('sub','other-google-sub'),('email_verified',False),('email_verified',1)])
def test_google_identity_is_authoritative_not_config_alone(configured,key,value):
    configured[-1].identity[key]=value;c=client(configured)
    with pytest.raises(g.GmailUnavailable,match='IDENTITY_UNCONFIRMED'):c.authenticate()
    assert configured[-1].creates==0

@pytest.mark.parametrize('change',['owner','purpose','client','sub','expired','duplicate','missing_flag','wrong_key','readonly_envelope'])
def test_private_grant_and_aad_are_fail_closed(configured,change):
    mp,config,payload,seal,d=configured
    if change=='owner':config['owner_id']=E['owner_y']
    elif change=='purpose':payload['purpose']='CONNECT_ONLY';config['credential_envelope']=seal(payload)
    elif change=='client':payload['client_id']='other.apps.googleusercontent.com';config['credential_envelope']=seal(payload)
    elif change=='sub':payload['account_sub']='other-sub';config['credential_envelope']=seal(payload)
    elif change=='expired':config['expires_at']='2020-01-01T00:00:00Z'
    elif change=='missing_flag':mp.delenv(g.FLAG)
    elif change=='wrong_key':mp.setenv('VINDEX_MAILBOX_TOKEN_KEYS_JSON',json.dumps({'other':base64.urlsafe_b64encode(b'z'*32).decode()}))
    elif change=='readonly_envelope':config['credential_envelope']=seal({'access_token':'readonly','refresh_token':'readonly'})
    if change=='duplicate':mp.setenv(g.ENV,'{"version":1,"version":1}')
    else:mp.setenv(g.ENV,json.dumps(config))
    with pytest.raises(HTTPException) as caught:client(configured)
    assert caught.value.status_code in (404,503) and d.requests==[]

def test_grant_rotation_mid_request_prevents_new_provider_operation(configured):
    c=client(configured);d=configured[-1];c.authenticate()
    mp,config,*_=configured;config['revision']=2;mp.setenv(g.ENV,json.dumps(config))
    with pytest.raises(HTTPException) as caught:c.create_draft(raw_message())
    assert caught.value.status_code==409 and d.creates==0

@pytest.mark.parametrize('identity',['../send','draft?x=y','draft/send','https://evil.invalid','', 'a'*201])
def test_only_known_safe_draft_id_can_be_read(configured,identity):
    c=client(configured);c.authenticate()
    with pytest.raises(g.GmailUnavailable,match='REFERENCE_INVALID'):c.read_draft(identity)
    assert configured[-1].reads==0

def test_even_internal_request_cannot_select_send_endpoint(configured):
    c=client(configured);c.authenticate()
    with pytest.raises(g.GmailUnavailable,match='OPERATION_DENIED'):
        c._request('POST',g.DRAFT_URL+'/send',body={'id':'anything'},token=True)
    assert configured[-1].creates==configured[-1].reads==0

@pytest.mark.parametrize('fault',['redirect','token_error'])
def test_redirect_and_provider_error_are_not_followed_or_exposed(configured,fault):
    configured[-1].fault=fault;c=client(configured)
    with pytest.raises(g.GmailUnavailable) as caught:c.authenticate()
    assert len(configured[-1].requests)==1
    assert 'private' not in str(caught.value) and 'synthetic-refresh' not in str(caught.value)

def test_fresh_access_token_expiry_is_checked_before_create(configured,monkeypatch):
    c=client(configured);c.authenticate()
    monkeypatch.setattr(g,'now',lambda:c._access_until+timedelta(seconds=1))
    with pytest.raises((HTTPException,g.GmailUnavailable)):c.create_draft(raw_message())
    assert configured[-1].creates==0

@pytest.mark.parametrize('fault',['gzip','wrong_type','declared_large','declared_short','invalid_json','duplicate_json','oversized_body'])
def test_bounded_response_failures_do_not_become_valid_tokens(configured,fault):
    c=client(configured);calls=[]
    def response(request):
        calls.append(str(request.url))
        headers={'content-type':'application/json'};raw=b'{}'
        if fault=='gzip':headers['content-encoding']='gzip'
        elif fault=='wrong_type':headers['content-type']='text/html'
        elif fault=='declared_large':headers['content-length']='999999999'
        elif fault=='declared_short':headers['content-length']='1'
        elif fault=='invalid_json':raw=b'{'
        elif fault=='duplicate_json':raw=b'{"scope":"one","scope":"two"}'
        else:raw=b'x'*32769
        return httpx.Response(200,content=raw,headers=headers)
    c._transport=httpx.MockTransport(response)
    with pytest.raises(g.GmailUnavailable):c.authenticate()
    assert calls==[g.TOKEN_URL]
