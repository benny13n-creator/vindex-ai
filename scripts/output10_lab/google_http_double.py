"""Only the admitted real-service LAB may replace Google HTTP with its host witness.

The application uses the production Gmail transport, sealed grant and DB ledger.
OAuth token/identity and draft HTTP are named local doubles, never real Google.
"""
import base64
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
import secrets
from urllib.parse import parse_qs
from uuid import UUID,uuid5
import httpx
from shared.mailbox_security import TokenCipher,TokenContext
from shared import matter_gmail_transport as gmail
from scripts.output10_lab.test_transport import Adapter

def install(control):
    if os.environ.get('R13_OUTPUT10_ACCEPTANCE')!='1' or os.environ.get('SUPABASE_URL')!='http://api-gw:8000':
        raise ValueError('OUTPUT10_GOOGLE_HTTP_DOUBLE_ENVIRONMENT_REFUSED')
    control=Path(control)
    cfg=json.loads((control/'output10-private.json').read_text())
    if cfg.get('auth')!='REAL_GOTRUE' or cfg.get('transport')!='REAL_POSTGREST' or cfg.get('storage')!='REAL_STORAGE':
        raise ValueError('OUTPUT10_GOOGLE_HTTP_DOUBLE_REAL_SERVICES_REQUIRED')
    actor=cfg['actors'][0];owner=actor['id'];email=actor['email']
    if str(UUID(owner))!=owner or not email.endswith('@example.invalid'):
        raise ValueError('OUTPUT10_GOOGLE_HTTP_DOUBLE_SYNTHETIC_ACTOR_REQUIRED')
    gid=str(uuid5(UUID(owner),'output10-google-http-double'))
    subject='synthetic-google-'+owner
    key=secrets.token_bytes(32);cid='synthetic-output10.apps.googleusercontent.com'
    # New private synthetic material per API process. Stable identity/grant
    # binding allows database readback after restart without reusing c1 state.
    os.environ.update(VINDEX_MATTER_GMAIL_DRAFTS_ENABLED='1',
        VINDEX_MAILBOX_TOKEN_KEYS_JSON=json.dumps({'synthetic':base64.urlsafe_b64encode(key).rstrip(b'=').decode()}),
        VINDEX_MAILBOX_TOKEN_ACTIVE_KEY_ID='synthetic',VINDEX_MAILBOX_GMAIL_CLIENT_ID=cid,
        VINDEX_MAILBOX_GMAIL_CLIENT_SECRET='synthetic-only-client-secret-no-google-account')
    refresh='synthetic-only-refresh-no-google-account'
    payload={'version':1,'purpose':gmail.PURPOSE,'owner_id':owner,'grant_id':gid,
        'account_email':email,'account_sub':subject,'client_id':cid,'refresh_token':refresh}
    envelope=TokenCipher({'synthetic':key},'synthetic').encrypt(json.dumps(payload),TokenContext(owner,gid,'gmail','credentials'))
    os.environ[gmail.ENV]=json.dumps({'version':1,'owner_id':owner,'grant_id':gid,'revision':1,
        'account_email':email,'account_sub':subject,'expires_at':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),
        'credential_envelope':envelope})
    witness=Adapter(control)
    def handle(request):
        url=str(request.url)
        if request.method=='POST' and url==gmail.TOKEN_URL:
            fields=parse_qs(request.content.decode())
            if fields.get('refresh_token')!=[refresh] or fields.get('grant_type')!=['refresh_token']:
                raise ValueError('OUTPUT10_GOOGLE_HTTP_DOUBLE_TOKEN_CONTRACT')
            return httpx.Response(200,json={'access_token':'synthetic-only-access-no-google-account','token_type':'Bearer',
                                           'expires_in':3600,'scope':'openid email '+gmail.COMPOSE})
        if request.headers.get('Authorization')!='Bearer synthetic-only-access-no-google-account':
            raise ValueError('OUTPUT10_GOOGLE_HTTP_DOUBLE_BEARER_CONTRACT')
        if request.method=='GET' and url==gmail.IDENTITY_URL:
            return httpx.Response(200,json={'sub':subject,'email':email,'email_verified':True})
        if request.method=='POST' and url==gmail.DRAFT_URL:
            encoded=json.loads(request.content)['message']['raw']
            raw=base64.urlsafe_b64decode(encoded+'='*(-len(encoded)%4))
            return httpx.Response(200,json={'id':witness.create_draft(raw)})
        if request.method=='GET' and url.startswith(gmail.DRAFT_URL+'/') and request.url.params==httpx.QueryParams({'format':'raw'}):
            identity=request.url.path.rsplit('/',1)[-1]
            if gmail.ID.fullmatch(identity) is None:raise ValueError('OUTPUT10_GOOGLE_HTTP_DOUBLE_ID')
            raw=witness.read_draft(identity)
            return httpx.Response(200,json={'id':identity,'message':{'raw':base64.urlsafe_b64encode(raw).rstrip(b'=').decode()}})
        raise ValueError('OUTPUT10_GOOGLE_HTTP_DOUBLE_SEND_OR_OTHER_OPERATION_DENIED')
    # Installed only in this LAB command. Production gunicorn never calls install.
    gmail.get_client=lambda uid:gmail.GmailDraftClient(uid,transport=httpx.MockTransport(handle))
