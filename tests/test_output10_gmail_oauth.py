"""Supported test-only grant issuer, real HTTP protocol with local doubles.
No Google account/consent is used; actual acceptance remains BLOCKED.
"""
from dataclasses import replace
from datetime import datetime,timedelta,timezone
import json
from urllib.parse import parse_qs,urlsplit
import httpx,pytest
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from shared.mailbox_security import ServerActor,TokenCipher,TokenContext
from shared.matter_gmail_transport import GmailUnavailable,SCOPES,PURPOSE
from scripts.output10_lab.gmail_oauth import Issuer,Config,router

U='00000000-0010-4000-8000-000000000001';V='00000000-0010-4000-8000-000000000002'
A=ServerActor(U,'synthetic-session-one');B=ServerActor(U,'synthetic-session-two')

@pytest.fixture
def flow(tmp_path):
    calls=[];clock=[datetime(2030,1,1,tzinfo=timezone.utc)];authorized=[True]
    options={'email':'synthetic@example.invalid','scope':' '.join(SCOPES),'token_status':200,'verified':True,'refresh':True}
    def handler(request):
        calls.append((request.method,request.url.path))
        if request.url.path=='/token':
            fields=parse_qs(request.content.decode());assert fields['grant_type']==['authorization_code']
            assert fields['redirect_uri']==['http://127.0.0.1:61799/__output10/oauth/callback']
            assert len(fields['code_verifier'][0])>=43 and fields['code']==['synthetic-code']
            token={'access_token':'synthetic-access','scope':options['scope'],'expires_in':3600,'token_type':'Bearer'}
            if options['refresh']:token['refresh_token']='synthetic-refresh'
            return httpx.Response(options['token_status'],json=token)
        assert request.url.path=='/v1/userinfo'
        return httpx.Response(200,json={'email':options['email'],'email_verified':options['verified'],'sub':'synthetic-sub'})
    config=Config(U,'synthetic@example.invalid','synthetic-client','synthetic-secret','http://127.0.0.1:61799/__output10/oauth/callback',True)
    cipher=TokenCipher({'test':b'T'*32},'test')
    args={'transport':httpx.MockTransport(handler),'clock':lambda:clock[0]}
    auth=lambda actor:authorized[0]
    issuer=Issuer.fresh(tmp_path/'owned',config,cipher,auth,**args)
    return issuer,calls,clock,authorized,options,args,auth

def state(i):return parse_qs(urlsplit(i.begin(A)['authorization_url']).query)['state'][0]

def test_explicit_scopes_pkce_state_only_private_encrypted_storage(flow):
    i,c,*_=flow;value=i.begin(A);q=parse_qs(urlsplit(value['authorization_url']).query)
    assert set(q['scope'][0].split())==SCOPES and q['code_challenge_method']==['S256']
    assert q['include_granted_scopes']==['false'] and q['access_type']==['offline']
    assert len(q['state'][0])==43 and len(q['code_challenge'][0])==43 and not c
    assert q['state'][0] not in ''.join(p.read_text() for p in i.root.iterdir())

def test_supported_http_flow_persists_consumer_compatible_grant_restart_replay_once(flow,monkeypatch):
    i,c,clock,authorized,o,args,auth=flow;s=state(i)
    app=FastAPI();app.include_router(router(i,lambda:A));client=TestClient(app)
    response=client.post('/__output10/oauth/finish',json={'state':s,'code':'synthetic-code'})
    assert response.status_code==200 and response.json()=={'status':'COMPLETE','replay':False}
    assert len(c)==2
    fresh=Issuer(i.root,i.config,i.cipher,auth,**args)
    assert fresh.finish(A,s,'synthetic-code')=={'status':'COMPLETE','replay':True} and len(c)==2
    grant=json.loads(next(i.root.glob('*.grant')).read_text())
    payload=json.loads(i.cipher.decrypt(grant['credential_envelope'],TokenContext(U,grant['grant_id'],'gmail','credentials')))
    assert payload['purpose']==PURPOSE and payload['refresh_token']=='synthetic-refresh'
    assert payload['owner_id']==U and payload['account_sub']=='synthetic-sub'
    from shared import matter_gmail_transport as consumer
    from scripts.output10_lab.gmail_oauth import b64
    monkeypatch.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','1');monkeypatch.setenv('VINDEX_MATTER_OUTPUTS_TEST_USER_ID',U)
    monkeypatch.setenv(consumer.FLAG,'1');monkeypatch.setenv(consumer.ENV,json.dumps(grant))
    monkeypatch.setenv('VINDEX_MAILBOX_GMAIL_CLIENT_ID',i.config.client_id);monkeypatch.setenv('VINDEX_MAILBOX_GMAIL_CLIENT_SECRET',i.config.client_secret)
    monkeypatch.setenv('VINDEX_MAILBOX_TOKEN_KEYS_JSON',json.dumps({'test':b64(b'T'*32)}));monkeypatch.setenv('VINDEX_MAILBOX_TOKEN_ACTIVE_KEY_ID','test')
    monkeypatch.setattr(consumer,'now',lambda:clock[0])
    assert consumer.load_grant(U).refresh_token=='synthetic-refresh'
    all_files=''.join(p.read_text() for p in i.root.iterdir())
    for secret in ('synthetic-refresh','synthetic-access','synthetic-code','synthetic-secret'):assert secret not in all_files
    assert all(path not in '/send' for method,path in c)

@pytest.mark.parametrize('actor',[ServerActor(V,'synthetic-session-one'),B])
def test_wrong_owner_or_session_rejected_before_provider(flow,actor):
    i,c,*_=flow;s=state(i)
    with pytest.raises(GmailUnavailable):i.finish(actor,s,'synthetic-code')
    assert c==[] and not list(i.root.glob('*.claim'))

def test_unauthenticated_http_cannot_begin_or_consume(flow):
    i,c,*_=flow
    def denied():raise HTTPException(401,'SYNTHETIC auth missing')
    app=FastAPI();app.include_router(router(i,denied));client=TestClient(app)
    assert client.post('/__output10/oauth/begin').status_code==401
    assert c==[] and not list(i.root.glob('*.pending'))

def test_personal_approval_is_not_inferred_from_general_work_order(flow):
    i,c,*_=flow;i.config=replace(i.config,personal_approval=False)
    with pytest.raises(GmailUnavailable,match='CONSENT_NOT_APPROVED'):i.begin(A)
    assert c==[]

def test_denied_grant_is_terminal_no_exchange(flow):
    i,c,*_=flow;s=state(i)
    assert i.finish(A,s,error='access_denied')['status']=='DENIED'
    assert i.finish(A,s,'synthetic-code')['status']=='DENIED' and c==[]

def test_expired_state_and_current_authorization_revocation(flow):
    i,c,clock,authorized,*_=flow;s=state(i);authorized[0]=False
    with pytest.raises(GmailUnavailable):i.finish(A,s,'synthetic-code')
    authorized[0]=True;clock[0]+=timedelta(minutes=11)
    with pytest.raises(GmailUnavailable,match='STATE_EXPIRED'):i.finish(A,s,'synthetic-code')
    assert c==[]

@pytest.mark.parametrize('name,value',[('email','other@example.invalid'),('verified',False),('scope','openid email'),('refresh',False),('token_status',403)])
def test_bad_identity_scope_missing_refresh_or_revoked_grant_never_issued(flow,name,value):
    i,c,_,_,options,*_=flow;options[name]=value;s=state(i)
    with pytest.raises(GmailUnavailable):i.finish(A,s,'synthetic-code')
    assert not list(i.root.glob('*.grant'))
    before=len(c);assert i.finish(A,s,'synthetic-code')['status']=='UNKNOWN' and len(c)==before

def test_provider_timeout_and_process_cut_claim_survive_restart_no_blind_exchange(flow):
    i,c,_,_,_,args,auth=flow;s=state(i)
    def timeout(req):c.append(('POST','/token'));raise httpx.ReadTimeout('SYNTHETIC')
    i.transport=httpx.MockTransport(timeout)
    with pytest.raises(GmailUnavailable):i.finish(A,s,'synthetic-code')
    fresh=Issuer(i.root,i.config,i.cipher,auth,**args)
    assert fresh.finish(A,s,'synthetic-code')['status']=='UNKNOWN' and len(c)==1

def test_config_rotation_or_foreign_owned_directory_refused(flow):
    i,c,_,_,_,args,auth=flow
    with pytest.raises(GmailUnavailable,match='STATE_BINDING'):
        Issuer(i.root,replace(i.config,client_secret='synthetic-replacement'),i.cipher,auth,**args)
    assert c==[]

def test_no_send_endpoint_or_production_registration(flow):
    i,c,*_=flow
    with pytest.raises(GmailUnavailable,match='OPERATION_DENIED'):
        i._json('POST','https://gmail.googleapis.com/gmail/v1/users/me/messages/send',data={})
    from pathlib import Path
    assert 'output10_lab.gmail_oauth' not in Path('api.py').read_text(encoding='utf-8')
    assert c==[]

def test_callback_bridge_has_no_reflection_external_resources_or_auth_bypass(flow):
    i,c,*_=flow;app=FastAPI();app.include_router(router(i,lambda:A,auth_storage_key='sb-synthetic-auth-token'))
    client=TestClient(app);r=client.get('/__output10/oauth/callback?code=DO_NOT_REFLECT&state=SECRET_STATE')
    assert r.status_code==200 and 'DO_NOT_REFLECT' not in r.text and 'SECRET_STATE' not in r.text
    assert 'history.replaceState' in r.text and 'location.origin' in r.text
    assert r.headers['cache-control']=='no-store' and r.headers['referrer-policy']=='no-referrer'
    assert "default-src 'none'" in r.headers['content-security-policy']
    page=client.get('/__output10/oauth/consent')
    assert page.status_code==200 and 'Započni lično odobreno povezivanje' in page.text
    assert 'localStorage' in page.text and not c and not list(i.root.glob('*.pending'))
