"""One-account Gmail draft create/read transport. No send, list, mailbox or retry API.

Credentials reuse TokenCipher with a separate, purpose-bound server grant.
Nothing runs at import/startup. No existing CONNECT_ONLY connection is modified.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
import re
from uuid import UUID

import httpx
from fastapi import HTTPException
from shared import matter_output_docx as word
from shared.mailbox_runtime import _unique
from shared.mailbox_security import TokenCipher, TokenContext, MailboxSecurityError

COMPOSE = 'https://www.googleapis.com/auth/gmail.compose'
SCOPES = frozenset((COMPOSE, 'openid', 'email'))
PURPOSE = 'matter_gmail_draft_v1'
ENV = 'VINDEX_MATTER_GMAIL_GRANT_JSON'
FLAG = 'VINDEX_MATTER_GMAIL_DRAFTS_ENABLED'
TOKEN_URL = 'https://oauth2.googleapis.com/token'
IDENTITY_URL = 'https://openidconnect.googleapis.com/v1/userinfo'
DRAFT_URL = 'https://gmail.googleapis.com/gmail/v1/users/me/drafts'
MAX_MIME = 4 * 1024 * 1024
MAX_RESPONSE = ((MAX_MIME + 2) // 3) * 4 + 65536
ID = re.compile(r'[A-Za-z0-9_-]{1,200}')

class GmailUnavailable(Exception):
    """Fixed classifications only; no provider body, IDs or credentials in errors."""
    def __init__(self, code='GMAIL_UNAVAILABLE'):
        self.code = code
        super().__init__(code)

def now():
    return datetime.now(timezone.utc)

def _opaque(value, maximum=16384):
    if not isinstance(value, str) or not 1 <= len(value) <= maximum or any(ord(c)<33 or ord(c)>126 for c in value):
        raise GmailUnavailable('GMAIL_GRANT_UNCONFIRMED')
    return value

def _uuid(value):
    if not isinstance(value,str) or str(UUID(value)) != value:
        raise GmailUnavailable('GMAIL_GRANT_UNCONFIRMED')
    return value

def _json(value):
    if not isinstance(value,str) or not 1<=len(value.encode())<=32768:
        raise GmailUnavailable('GMAIL_GRANT_UNCONFIRMED')
    return json.loads(value,object_pairs_hook=_unique)

def _email(value):
    _opaque(value,254)
    if value.count('@')!=1 or value!=value.casefold():
        raise GmailUnavailable('GMAIL_GRANT_UNCONFIRMED')
    return value

def _cipher():
    values=_json(os.environ.get('VINDEX_MAILBOX_TOKEN_KEYS_JSON',''))
    active=os.environ.get('VINDEX_MAILBOX_TOKEN_ACTIVE_KEY_ID','')
    if not isinstance(values,dict) or not 1<=len(values)<=4:
        raise GmailUnavailable('GMAIL_GRANT_UNCONFIRMED')
    keys={}
    for kid,encoded in values.items():
        _opaque(encoded,128)
        raw=base64.b64decode(encoded+'='*(-len(encoded)%4),altchars=b'-_',validate=True)
        if len(raw)!=32 or base64.urlsafe_b64encode(raw).rstrip(b'=').decode()!=encoded.rstrip('='):
            raise GmailUnavailable('GMAIL_GRANT_UNCONFIRMED')
        keys[kid]=raw
    return TokenCipher(keys,active)

@dataclass(frozen=True,repr=False)
class Grant:
    owner: str
    grant_id: str
    revision: int
    email: str = field(repr=False)
    subject: str = field(repr=False)
    client_id: str = field(repr=False)
    client_secret: str = field(repr=False)
    refresh_token: str = field(repr=False)
    until: datetime
    binding: str

    def __repr__(self):
        return '<GmailDraftGrant private>'

def load_grant(uid):
    word.require(uid)
    if os.environ.get(FLAG)!='1':
        raise HTTPException(503,'Odobren Gmail draft grant nije podešen.')
    try:
        config=_json(os.environ.get(ENV,''))
        if type(config) is not dict or set(config)!={'version','owner_id','grant_id','revision','account_email','account_sub','expires_at','credential_envelope'}:
            raise ValueError()
        if type(config['version']) is not int or config['version']!=1 or _uuid(config['owner_id'])!=uid:
            raise ValueError()
        _uuid(config['grant_id'])
        if type(config['revision']) is not int or config['revision']<1:
            raise ValueError()
        email=_email(config['account_email']);subject=_opaque(config['account_sub'],512)
        until=datetime.fromisoformat(config['expires_at'].replace('Z','+00:00'))
        if until.tzinfo is None or until<=now():
            raise ValueError()
        client_id=_opaque(os.environ.get('VINDEX_MAILBOX_GMAIL_CLIENT_ID',''),512)
        secret=_opaque(os.environ.get('VINDEX_MAILBOX_GMAIL_CLIENT_SECRET',''),4096)
        payload=_json(_cipher().decrypt(config['credential_envelope'],
            TokenContext(uid,config['grant_id'],'gmail','credentials')))
        expected={'version':1,'purpose':PURPOSE,'owner_id':uid,'grant_id':config['grant_id'],
                  'account_email':email,'account_sub':subject,'client_id':client_id}
        if type(payload) is not dict or set(payload)!=set(expected)|{'refresh_token'} or any(payload.get(k)!=v for k,v in expected.items()):
            raise ValueError()
        refresh=_opaque(payload['refresh_token'])
        # Bind all private inputs for in-flight rotation detection; never persist
        # this private-input digest in the audit or expose it in responses.
        material=[os.environ.get(k,'') for k in (ENV,'VINDEX_MAILBOX_TOKEN_KEYS_JSON',
            'VINDEX_MAILBOX_TOKEN_ACTIVE_KEY_ID','VINDEX_MAILBOX_GMAIL_CLIENT_ID','VINDEX_MAILBOX_GMAIL_CLIENT_SECRET')]
        binding=hashlib.sha256(json.dumps(material,separators=(',',':')).encode()).hexdigest()
        return Grant(uid,config['grant_id'],config['revision'],email,subject,client_id,secret,refresh,until,binding)
    except (ValueError,TypeError,KeyError,AttributeError,MailboxSecurityError,GmailUnavailable):
        raise HTTPException(503,'Odobren Gmail draft grant nije potvrđen; potrebna je provera prijave i dozvole.') from None

def available(uid):
    if not word.enabled(uid) or os.environ.get(FLAG)!='1':
        return False
    try:
        load_grant(uid)
        return True
    except HTTPException:
        return False

class GmailDraftClient:
    """Fixed official HTTPS endpoints, bounded bodies, no redirects/proxies/retries."""
    def __init__(self,uid,*,transport=None):
        self.uid=uid
        self.grant=load_grant(uid)
        self._transport=transport
        self._access=None
        self._access_until=None
        # Same privacy floor as the existing office mailbox transport.
        for name in ('httpx','httpcore'):
            logging.getLogger(name).setLevel(logging.WARNING)

    def __repr__(self):
        return '<GmailDraftClient credentials=private>'

    def guard(self):
        current=load_grant(self.uid)
        if current.binding!=self.grant.binding:
            raise HTTPException(409,'Gmail grant je promenjen; osvežite stanje.')
        if self._access_until is not None and now()>=self._access_until:
            raise GmailUnavailable('GMAIL_ACCESS_EXPIRED')

    def _request(self,method,url,*,data=None,body=None,maximum=32768,token=False):
        self.guard()
        # No URL, scope, destination or method can come from a request body.
        allowed=(method=='POST' and url==TOKEN_URL and data is not None and not token
            or method=='GET' and url==IDENTITY_URL and token
            or method=='POST' and url==DRAFT_URL and body is not None and token
            or method=='GET' and token and url.startswith(DRAFT_URL+'/')
              and re.fullmatch(r'https://gmail\.googleapis\.com/gmail/v1/users/me/drafts/[A-Za-z0-9_-]{1,200}\?format=raw',url) is not None)
        if not allowed:
            raise GmailUnavailable('GMAIL_OPERATION_DENIED')
        headers={'Accept':'application/json','Accept-Encoding':'identity'}
        if token:
            if not self._access:raise GmailUnavailable('GMAIL_AUTH_UNCONFIRMED')
            headers['Authorization']='Bearer '+self._access
        try:
            with httpx.Client(transport=self._transport,timeout=httpx.Timeout(20.0,connect=5.0),
                              follow_redirects=False,trust_env=False) as client:
                with client.stream(method,url,headers=headers,data=data,json=body) as response:
                    if response.status_code!=200:
                        raise GmailUnavailable('GMAIL_REQUEST_UNCONFIRMED')
                    if response.headers.get('content-type','').split(';')[0].strip().lower()!='application/json':
                        raise GmailUnavailable('GMAIL_RESPONSE_INVALID')
                    if response.headers.get('content-encoding','identity').lower() not in ('','identity'):
                        raise GmailUnavailable('GMAIL_RESPONSE_INVALID')
                    size=response.headers.get('content-length')
                    if size is not None and (not size.isdigit() or int(size)>maximum):
                        raise GmailUnavailable('GMAIL_RESPONSE_INVALID')
                    raw=bytearray()
                    for part in response.iter_bytes(chunk_size=65536):
                        raw.extend(part)
                        if len(raw)>maximum:raise GmailUnavailable('GMAIL_RESPONSE_INVALID')
                    if size is not None and len(raw)!=int(size):
                        raise GmailUnavailable('GMAIL_RESPONSE_INVALID')
                    result=json.loads(raw,object_pairs_hook=_unique)
                    if type(result) is not dict:raise GmailUnavailable('GMAIL_RESPONSE_INVALID')
                    return result
        except (httpx.HTTPError,ValueError,UnicodeError):
            raise GmailUnavailable('GMAIL_TRANSPORT_UNCONFIRMED') from None

    def authenticate(self):
        token=self._request('POST',TOKEN_URL,data={'client_id':self.grant.client_id,
            'client_secret':self.grant.client_secret,'grant_type':'refresh_token','refresh_token':self.grant.refresh_token})
        aliases={'https://www.googleapis.com/auth/userinfo.email':'email'}
        scope=token.get('scope')
        scopes={aliases.get(s,s) for s in scope.split()} if isinstance(scope,str) else set()
        expiry=token.get('expires_in')
        if scopes!=SCOPES or str(token.get('token_type','')).casefold()!='bearer' or type(expiry) is not int or not 30<=expiry<=86400:
            raise GmailUnavailable('GMAIL_SCOPE_UNCONFIRMED')
        # Unexpected refresh-token rotation requires explicit private recovery,
        # not dropping the replacement or silently rewriting a secret.
        if token.get('refresh_token',self.grant.refresh_token)!=self.grant.refresh_token:
            raise GmailUnavailable('GMAIL_REAUTH_REQUIRED')
        from datetime import timedelta
        self._access=_opaque(token.get('access_token'))
        self._access_until=now()+timedelta(seconds=expiry)
        identity=self._request('GET',IDENTITY_URL,token=True)
        if (identity.get('sub')!=self.grant.subject or identity.get('email')!=self.grant.email
                or identity.get('email_verified') is not True):
            raise GmailUnavailable('GMAIL_IDENTITY_UNCONFIRMED')
        self.guard()

    def create_draft(self,raw):
        if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_MIME:
            raise GmailUnavailable('GMAIL_MIME_INVALID')
        result=self._request('POST',DRAFT_URL,body={'message':{'raw':base64.urlsafe_b64encode(raw).rstrip(b'=').decode()}},token=True)
        identity=result.get('id')
        if not isinstance(identity,str) or ID.fullmatch(identity) is None:
            raise GmailUnavailable('GMAIL_RESPONSE_INVALID')
        return identity

    def read_draft(self,identity):
        if not isinstance(identity,str) or ID.fullmatch(identity) is None:
            raise GmailUnavailable('GMAIL_REFERENCE_INVALID')
        result=self._request('GET',DRAFT_URL+'/'+identity+'?format=raw',token=True,maximum=MAX_RESPONSE)
        if result.get('id')!=identity or type(result.get('message')) is not dict:
            raise GmailUnavailable('GMAIL_RESPONSE_INVALID')
        encoded=result['message'].get('raw')
        if not isinstance(encoded,str) or len(encoded)>MAX_RESPONSE or re.fullmatch(r'[A-Za-z0-9_-]+={0,2}',encoded) is None:
            raise GmailUnavailable('GMAIL_RESPONSE_INVALID')
        try:
            raw=base64.b64decode(encoded+'='*(-len(encoded)%4),altchars=b'-_',validate=True)
            if not 0<len(raw)<=MAX_MIME or base64.urlsafe_b64encode(raw).rstrip(b'=').decode()!=encoded.rstrip('='):
                raise ValueError()
        except ValueError:
            raise GmailUnavailable('GMAIL_RESPONSE_INVALID') from None
        self.guard()
        return raw

def get_client(uid):
    return GmailDraftClient(uid)
