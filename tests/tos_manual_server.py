"""Owned loopback ToS UI fixture. Real handlers/UI; explicit Auth/memory doubles.

No real consent, Supabase connection or persistent PostgreSQL claim. The SDK
double and CSP apply only in this test process, never in application startup.
"""
import asyncio
import json
import os
import sys
import uvicorn

# Standalone fixture: it must work on main without unpublished S06/S07 code.
_allowed = ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','TIKTOKEN_CACHE_DIR','PYTHONPATH','COMSPEC','PATHEXT')
_environment = {key:os.environ[key] for key in _allowed if key in os.environ}
os.environ.clear()
os.environ.update(_environment)
os.environ.update({
    'PYTHON_DOTENV_DISABLED':'1','PYTHONUTF8':'1',
    'OPENAI_API_KEY':'SYNTHETIC_LOCAL_ONLY','SUPABASE_URL':'https://fake.supabase.co',
    'SUPABASE_SERVICE_KEY':'SYNTHETIC_NOT_A_REAL_KEY','SUPABASE_ANON_KEY':'SYNTHETIC_NOT_A_REAL_KEY',
    'FOUNDER_EMAILS':'ci@example.test','SUPABASE_JWT_SECRET':'synthetic-test-signing-material-never-used',
    'PINECONE_API_KEY':'SYNTHETIC_NOT_A_REAL_KEY','PINECONE_HOST':'https://fake.pinecone.io',
    'FIELD_ENCRYPTION_KEY':'a'*64,'VINDEX_V2_NG_PRIMARY_ENABLED':'1',
    'VINDEX_BENI_OFFICE_ENABLED':'0','VINDEX_MAILBOX_ENABLED':'0','VINDEX_BENI_ELEVEN_TTS_ENABLED':'0',
})
import pytest
from fastapi.responses import HTMLResponse, Response
from fastapi import HTTPException
from shared import deps
from tests import ns005_harness as harness
_mp = pytest.MonkeyPatch()
_client, db = harness.pripremi(_mp, {'tos_acceptances':[]})
import api
from routers import tos

app = api.app
app.dependency_overrides[deps.get_current_user] = app.dependency_overrides[api.get_current_user]
BASE_VERSION = tos.CURRENT_VERSION
_hold_response = False
_response_ready = False
_release = None
_fault_action = None
db.jedinstveno['tos_acceptances'] = ('user_id', 'version')
_table = db.table


def _controlled_table(name):
    q = _table(name)
    execute = q.execute

    def controlled_execute():
        if name == 'tos_acceptances' and _fault_action == q.radnja[0]:
            raise RuntimeError('SYNTHETIC_REPOSITORY_UNAVAILABLE')
        return execute()

    q.execute = controlled_execute
    return q


_mp.setattr(db, 'table', _controlled_table)

# No credentials travel to any external Auth service, including SDK refresh.
SDK = r"""
(function(){
 const K='sb-czsxymueizfqrbbgqqob-auth-token';let callbacks=[];
 function session(){try{return JSON.parse(localStorage.getItem(K));}catch(e){return null;}}
 function notify(e,s){callbacks.forEach(f=>f(e,s));}
 const query=new Proxy({}, {get:(o,k)=>k==='then'?(r)=>Promise.resolve({data:[],error:null}).then(r):()=>query});
 window.supabase={createClient:()=>({from:()=>query,auth:{
  getSession:async()=>({data:{session:session()},error:null}),
  getUser:async()=>({data:{user:session()?.user||null},error:null}),
  onAuthStateChange:f=>{callbacks.push(f);return {data:{subscription:{unsubscribe:()=>{}}}};},
  signInWithPassword:async({email})=>{
   if(!['a@example.test','b@example.test'].includes(email))return {data:{},error:{message:'Invalid login credentials'}};
   let n=email[0].toUpperCase(),s={access_token:'tok-'+n,user:{id:'uid-'+n},expires_at:Math.floor(Date.now()/1000)+3600};
   localStorage.setItem(K,JSON.stringify(s));notify('SIGNED_IN',s);return {data:{session:s,user:s.user},error:null};
  },
  signOut:async()=>{localStorage.removeItem(K);notify('SIGNED_OUT',null);return {error:null};}
 }})};
})();
"""


@app.middleware('http')
async def isolate_browser(request, call_next):
    global _response_ready
    # Inspect uncompressed HTML from inner application middleware.
    request.scope['headers'] = [(k,v) for k,v in request.scope['headers'] if k.lower() != b'accept-encoding']
    if request.url.path == '/static/supabase.min.js':
        response = Response(SDK, media_type='application/javascript')
    elif request.url.path == '/sw.js':
        response = Response(status_code=404)  # no cached fixture/automatic SW reload
    else:
        response = await call_next(request)
    response.headers['Content-Security-Policy'] = (
        "default-src 'self' data: blob:; script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
        "style-src 'self' 'unsafe-inline'; font-src 'self' data:; connect-src 'self'; "
        "img-src 'self' data: blob:; frame-src 'none'; form-action 'self'")
    # Synthetic next-version test changes the displayed fixture identity, not
    # legal document content or production configuration.
    if response.headers.get('content-type', '').startswith('text/html') and request.url.path in ('/', '/app-legacy'):
        body = b''.join([chunk async for chunk in response.body_iterator]).decode()
        if tos.CURRENT_VERSION != BASE_VERSION:
            body = body.replace('2026-07-05', tos.CURRENT_VERSION)
        response = HTMLResponse(body, status_code=response.status_code,
            headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-length','content-type')})
    response.headers['Cache-Control'] = 'no-store'
    if request.url.path == '/api/tos/accept' and _hold_response:
        _response_ready = True
        await _release.wait()
    return response


@app.get('/__tos', response_class=HTMLResponse, include_in_schema=False)
async def landing():
    return '''<!doctype html><meta charset="utf-8"><title>Sintetička ToS proba</title>
<style>body{font:18px system-ui;background:#181b1c;color:#eee;max-width:780px;margin:45px auto}button,a{padding:12px;margin:10px;color:#67cfea;background:#222}</style>
<h1>Privatna sintetička proba prihvatanja</h1>
<p>Stvarni interfejs i API. Auth i baza su dublovi u memoriji. Nema pravne saglasnosti za stvarnog korisnika. Ne unosite lične podatke.</p>
<button id="enter-a" onclick="enter('A')">Sintetički korisnik A</button>
<button id="enter-b" onclick="enter('B')">Sintetički korisnik B</button>
<button id="enter-expired" onclick="enter('expired')">Nevažeća sintetička sesija</button>
<p><a href="/app-legacy?posle=app" id="open-ui">Otvori stvarni prozor prijave / V2</a></p><p id="ready"></p>
<script>function enter(n){localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:'tok-'+n,user:{id:'uid-'+n},expires_at:Math.floor(Date.now()/1000)+3600}));document.querySelector('#ready').textContent='Sintetička sesija je spremna.';}</script>'''


@app.get('/__tos/state', include_in_schema=False)
async def state():
    rows = db.tabele.get('tos_acceptances', [])
    return {'storage':'MEMORY_DOUBLE', 'auth':'DOUBLE', 'current_version':tos.CURRENT_VERSION,
        'records':[{'synthetic_user':r['user_id'], 'version':r['version'], 'ai_consent':r['ai_consent']}
                   for r in rows], 'record_count':len(rows), 'response_ready':_response_ready,
        'external_attempts':len(harness.SPOLJNI_POKUSAJI)}


@app.post('/__tos/fault', include_in_schema=False)
async def fault(body: dict):
    global _fault_action
    if body.get('action') not in ('select','insert') or not isinstance(body.get('enabled'), bool):
        raise HTTPException(400, 'Unknown synthetic fault')
    _fault_action = body['action'] if body['enabled'] else None
    return {'ok':True}


@app.post('/__tos/control', include_in_schema=False)
async def control(body: dict):
    global _hold_response, _response_ready, _release, _fault_action
    # Test controls are not installed by production startup.
    mode = body['mode']
    if mode == 'reset':
        db.tabele['tos_acceptances'] = []
        db.greske.pop('tos_acceptances', None)
        tos.CURRENT_VERSION = BASE_VERSION
        _hold_response = _response_ready = False
        _fault_action = None
    elif mode == 'next-version':
        tos.CURRENT_VERSION = BASE_VERSION + '-SYNTHETIC-NEXT'
    elif mode == 'hold-response':
        _hold_response = True
        _response_ready = False
        _release = asyncio.Event()
    elif mode == 'release-response':
        _hold_response = False
        _release.set()
    else:
        raise HTTPException(400, 'Unknown synthetic control')
    return {'ok':True}


if __name__ == '__main__':
    port = int(sys.argv[1])
    assert 1024 <= port <= 65535
    uvicorn.run(app, host='127.0.0.1', port=port, lifespan='off', access_log=False, log_level='warning')
