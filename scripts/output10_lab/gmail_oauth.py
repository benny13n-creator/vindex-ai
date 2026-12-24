"""One-account consent issuer for an explicitly admitted local acceptance LAB.

Inert library and opt-in router factory: never registered by api.py. The host
must supply current server Auth and authorization, private operator config and
an existing isolated LAB. No mailbox CONNECT_ONLY scope or store is modified.
"""
import base64
from dataclasses import dataclass,field
from datetime import datetime,timedelta,timezone
import hashlib,json,os,re,secrets
from pathlib import Path
from urllib.parse import urlencode,urlsplit
from uuid import UUID,uuid4
import httpx
from shared.mailbox_security import ServerActor,TokenContext,TokenCipher
from shared.matter_gmail_transport import SCOPES,PURPOSE,TOKEN_URL,IDENTITY_URL,GmailUnavailable,_opaque,_unique

AUTH_URL='https://accounts.google.com/o/oauth2/v2/auth'
def digest(value):return hashlib.sha256(value.encode()).hexdigest()
def b64(value):return base64.urlsafe_b64encode(value).rstrip(b'=').decode()
def utc():return datetime.now(timezone.utc)
def require(ok,code):
    if not ok:raise GmailUnavailable(code)

@dataclass(frozen=True,repr=False)
class Config:
    owner:str
    email:str=field(repr=False)
    client_id:str=field(repr=False)
    client_secret:str=field(repr=False)
    redirect:str
    personal_approval:bool=False
    def validate(self):
        require(str(UUID(self.owner))==self.owner,'GMAIL_TEST_CONFIG')
        for value in (self.email,self.client_id,self.client_secret):_opaque(value)
        u=urlsplit(self.redirect)
        require(self.email==self.email.casefold() and self.email.count('@')==1 and
          u.scheme=='http' and u.hostname=='127.0.0.1' and u.port is not None and
          u.path=='/__output10/oauth/callback' and not u.query and not u.fragment and not u.username,
          'GMAIL_TEST_CONFIG')
    def binding(self):
        return digest(json.dumps([self.owner,self.email,self.client_id,self.client_secret,self.redirect],separators=(',',':')))
    def __repr__(self):return '<GmailTestOAuthConfig private>'

class Issuer:
    """Persistent claim before exchange; unknown outcomes never re-exchange.

    Files are private LAB state, never evidence. Only AEAD envelopes contain
    verifier/refresh credentials. No plaintext code/token is persisted.
    """
    def __init__(self,root,config,cipher,authorize,*,transport=None,clock=utc):
        config.validate();require(isinstance(cipher,TokenCipher),'GMAIL_TEST_CONFIG')
        require(not Path(root).is_symlink(),'GMAIL_TEST_OWNED_STATE_REQUIRED')
        self.root=Path(root).resolve();self.config=config;self.cipher=cipher
        self.authorize=authorize;self.transport=transport;self.clock=clock
        require(self.root.is_dir() and not self.root.is_symlink(),'GMAIL_TEST_OWNED_STATE_REQUIRED')
        marker=self.root/'gmail-test-owner.json'
        require(marker.is_file() and not marker.is_symlink(),'GMAIL_TEST_OWNED_STATE_REQUIRED')
        expected={'purpose':'OUTPUT10_GMAIL_TEST_ONLY','owner':config.owner,'binding':config.binding()}
        require(json.loads(marker.read_text())==expected,'GMAIL_TEST_STATE_BINDING')
    @classmethod
    def fresh(cls,root,config,cipher,authorize,**kw):
        config.validate();root=Path(root).absolute()
        from scripts.output10_lab.source import ROOT
        require(not root.is_relative_to(ROOT),'GMAIL_TEST_STATE_OUTSIDE_SOURCE_REQUIRED')
        root.mkdir(mode=0o700,parents=False,exist_ok=False)
        cls._write(root/'gmail-test-owner.json',{'purpose':'OUTPUT10_GMAIL_TEST_ONLY','owner':config.owner,'binding':config.binding()})
        return cls(root,config,cipher,authorize,**kw)
    @staticmethod
    def _write(path,value):
        # Exact new file only. A durable claim remains UNKNOWN after process
        # death, even if a result file never reaches storage.
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w',encoding='utf-8') as out:
            json.dump(value,out,separators=(',',':'));out.flush();os.fsync(out.fileno())
    def actor(self,actor):
        require(isinstance(actor,ServerActor) and actor.user_id==self.config.owner,'GMAIL_TEST_ACTOR_DENIED')
        actor.session_hash()
        require(self.config.personal_approval is True and self.authorize(actor) is True,'GMAIL_TEST_CONSENT_NOT_APPROVED')
    def begin(self,actor):
        self.actor(actor);state=b64(secrets.token_bytes(32));verifier=b64(secrets.token_bytes(64));key=digest(state)
        self._write(self.root/(key+'.pending'),{'owner':actor.user_id,'session':actor.session_hash(),
          'binding':self.config.binding(),'until':(self.clock()+timedelta(minutes=10)).isoformat(),
          'verifier':self.cipher.encrypt(verifier,TokenContext(actor.user_id,key,'gmail','pkce_verifier'))})
        query={'client_id':self.config.client_id,'redirect_uri':self.config.redirect,'response_type':'code',
          'scope':' '.join(sorted(SCOPES)),'state':state,'code_challenge':b64(hashlib.sha256(verifier.encode()).digest()),
          'code_challenge_method':'S256','access_type':'offline','prompt':'consent',
          'include_granted_scopes':'false','login_hint':self.config.email}
        return {'authorization_url':AUTH_URL+'?'+urlencode(query),'expires_in':600}
    def _json(self,method,url,*,data=None,access=None):
        require((method=='POST' and url==TOKEN_URL and access is None) or
          (method=='GET' and url==IDENTITY_URL and access is not None),'GMAIL_TEST_OPERATION_DENIED')
        headers={'Accept':'application/json','Accept-Encoding':'identity'}
        if access is not None:headers['Authorization']='Bearer '+_opaque(access)
        try:
            with httpx.Client(transport=self.transport,timeout=httpx.Timeout(15,connect=5),trust_env=False,follow_redirects=False) as client:
                with client.stream(method,url,data=data,headers=headers) as response:
                    require(response.status_code==200,'GMAIL_TEST_PROVIDER_UNCONFIRMED')
                    require(response.headers.get('content-type','').split(';')[0]=='application/json' and
                      response.headers.get('content-encoding','identity') in ('','identity'),'GMAIL_TEST_RESPONSE_INVALID')
                    raw=bytearray()
                    for part in response.iter_bytes(chunk_size=8192):
                        raw.extend(part);require(len(raw)<=32768,'GMAIL_TEST_RESPONSE_INVALID')
                    value=json.loads(raw,object_pairs_hook=_unique)
                    require(type(value) is dict,'GMAIL_TEST_RESPONSE_INVALID');return value
        except (httpx.HTTPError,ValueError,UnicodeError):raise GmailUnavailable('GMAIL_TEST_PROVIDER_UNCONFIRMED') from None
    def finish(self,actor,state,code=None,error=None):
        self.actor(actor);require(isinstance(state,str) and re.fullmatch('[A-Za-z0-9_-]{43}',state),'GMAIL_TEST_STATE_INVALID')
        key=digest(state);path=self.root/(key+'.pending')
        require(path.is_file() and not path.is_symlink(),'GMAIL_TEST_STATE_INVALID')
        row=json.loads(path.read_text())
        require(row['owner']==actor.user_id and row['session']==actor.session_hash() and row['binding']==self.config.binding(),'GMAIL_TEST_STATE_BINDING')
        require(self.clock()<datetime.fromisoformat(row['until']),'GMAIL_TEST_STATE_EXPIRED')
        claim=self.root/(key+'.claim');result=self.root/(key+'.result')
        if claim.exists():
            if result.is_file():return {'status':json.loads(result.read_text())['status'],'replay':True}
            return {'status':'UNKNOWN','replay':True}
        try:self._write(claim,{'status':'UNKNOWN','owner':actor.user_id})
        except FileExistsError:return {'status':'UNKNOWN','replay':True}
        if error is not None:
            require(code is None and error=='access_denied','GMAIL_TEST_CALLBACK_INVALID')
            self._write(result,{'status':'DENIED'});return {'status':'DENIED','replay':False}
        _opaque(code,4096)
        verifier=self.cipher.decrypt(row['verifier'],TokenContext(actor.user_id,key,'gmail','pkce_verifier'))
        token=self._json('POST',TOKEN_URL,data={'client_id':self.config.client_id,'client_secret':self.config.client_secret,
          'grant_type':'authorization_code','code':code,'redirect_uri':self.config.redirect,'code_verifier':verifier})
        scopes={('email' if s=='https://www.googleapis.com/auth/userinfo.email' else s) for s in str(token.get('scope','')).split()}
        require(scopes==SCOPES and str(token.get('token_type','')).lower()=='bearer' and type(token.get('expires_in')) is int
          and 30<=token['expires_in']<=86400,'GMAIL_TEST_SCOPE_UNCONFIRMED')
        refresh=_opaque(token.get('refresh_token'));identity=self._json('GET',IDENTITY_URL,access=_opaque(token.get('access_token')))
        require(identity.get('email')==self.config.email and identity.get('email_verified') is True,'GMAIL_TEST_IDENTITY_UNCONFIRMED')
        subject=_opaque(identity.get('sub'),512);self.actor(actor)
        grant_id=str(uuid4());until=self.clock()+timedelta(hours=1)
        sealed={'version':1,'purpose':PURPOSE,'owner_id':actor.user_id,'grant_id':grant_id,
          'account_email':self.config.email,'account_sub':subject,'client_id':self.config.client_id,'refresh_token':refresh}
        grant={'version':1,'owner_id':actor.user_id,'grant_id':grant_id,'revision':1,'account_email':self.config.email,
          'account_sub':subject,'expires_at':until.isoformat(),'credential_envelope':self.cipher.encrypt(json.dumps(sealed),TokenContext(actor.user_id,grant_id,'gmail','credentials'))}
        self._write(self.root/(key+'.grant'),grant)
        self._write(result,{'status':'COMPLETE','grant_file':key+'.grant'})
        return {'status':'COMPLETE','replay':False} # Never return credentials to browser.

def router(issuer,current_actor,*,auth_storage_key=None):
    """Mount only in the already-admitted LAB, with its real Auth dependency.
    No callback GET consumes a code; the authenticated parent posts the result.
    """
    from fastapi import APIRouter,Depends,HTTPException
    from pydantic import BaseModel,ConfigDict,Field
    class Finish(BaseModel):
        model_config=ConfigDict(extra='forbid')
        state:str=Field(min_length=43,max_length=43)
        code:str|None=Field(default=None,max_length=4096)
        error:str|None=Field(default=None,max_length=32)
    r=APIRouter(prefix='/__output10/oauth')
    def safe(call):
        try:return call()
        except GmailUnavailable as exc:raise HTTPException(409,exc.code) from None
    @r.post('/begin')
    def begin(actor=Depends(current_actor)):return safe(lambda:issuer.begin(actor))
    @r.post('/finish')
    def finish(body:Finish,actor=Depends(current_actor)):return safe(lambda:issuer.finish(actor,body.state,body.code,body.error))
    # Optional one-time LAB page uses the already-established V2 GoTrue session.
    # It neither invents a JWT nor accepts credentials in query strings/chat.
    if auth_storage_key is not None:
        require(re.fullmatch(r'sb-[A-Za-z0-9_-]{1,100}-auth-token',auth_storage_key) is not None,'GMAIL_TEST_CONFIG')
        from fastapi.responses import HTMLResponse
        def html(body):
            nonce=b64(secrets.token_bytes(18))
            return HTMLResponse('<!doctype html><meta charset="utf-8"><title>Sintetički Gmail test</title>'+body.replace('NONCE',nonce),headers={
              'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff',
              'Content-Security-Policy':"default-src 'none'; script-src 'nonce-"+nonce+"'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})
        @r.get('/callback')
        def callback():
            # Provider query values are never reflected into server HTML/logs.
            return html('''<p>Povratak u lokalnu probu. Ovaj prozor možete zatvoriti.</p>
<script nonce="NONCE">const q=new URLSearchParams(location.search);
history.replaceState(null,'',location.pathname);
if(window.opener)window.opener.postMessage({kind:'vindex-test-consent',state:q.get('state'),code:q.get('code'),error:q.get('error')},location.origin);
window.close();</script>''')
        @r.get('/consent')
        def consent():
            key=json.dumps(auth_storage_key)
            return html('''<h1>Samo odobreni sintetički Gmail test</h1>
<p>Prvo se prijavite kroz V2 ovog izolovanog LAB-a. Google gmail.compose dozvoljava i slanje; Vindexov testni adapter dopušta samo create/read nacrta. Ništa se ne šalje.</p>
<button id="start">Započni lično odobreno povezivanje</button><p id="status" role="status"></p>
<script nonce="NONCE">let popup=null,busy=false;const key='''+key+''';
const status=document.querySelector('#status');
function token(){const v=JSON.parse(localStorage.getItem(key)||'null');if(!v||!v.access_token)throw Error('LOGIN_REQUIRED');return v.access_token;}
async function call(path,body){const r=await fetch('/__output10/oauth/'+path,{method:'POST',headers:{Authorization:'Bearer '+token(),'Content-Type':'application/json'},body:JSON.stringify(body)});if(!r.ok)throw Error('UNCONFIRMED');return r.json();}
document.querySelector('#start').onclick=async()=>{if(busy)return;busy=true;try{token();popup=window.open('about:blank','vindex-gmail-test');if(!popup)throw Error('POPUP_REQUIRED');const r=await call('begin',{});popup.location.href=r.authorization_url;status.textContent='Pročitajte Google saglasnost.';}catch(e){if(popup)popup.close();busy=false;status.textContent='Povezivanje nije potvrđeno. Proverite lokalnu prijavu i odobrenje; ništa nije poslato.';}};
addEventListener('message',async e=>{if(e.origin!==location.origin||e.source!==popup||e.data?.kind!=='vindex-test-consent')return;popup=null;try{const b={state:e.data.state};if(e.data.code)b.code=e.data.code;if(e.data.error)b.error=e.data.error;const r=await call('finish',b);status.textContent=r.status==='COMPLETE'?'Testni grant je sačuvan privatno. Nacrt još nije napravljen.':r.status==='DENIED'?'Saglasnost je odbijena.':'Ishod nije poznat. Ne ponavljajte povezivanje naslepo.';}catch(e){status.textContent='Ishod nije potvrđen. Potrebna je provera privatnog stanja; ništa se ne ponavlja automatski.';}finally{busy=false;}});</script>''')
    return r
