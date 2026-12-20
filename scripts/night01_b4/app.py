"""Private LAB envelope; real auth/deps/PostgREST, normal queue and worker.
No production route, Auth/DB replacement or additional assistant engine.
"""
import json,os,re,time
from pathlib import Path
from scripts.r13_ci_lab import s13_app as shared_envelope
CONTROL=Path('/lab/control')

def event(kind,**data):
    with (CONTROL/'b4-adapters.jsonl').open('a') as f:f.write(json.dumps({'kind':kind,'pid':os.getpid(),**data})+'\n')

def allowed(method,path):
    if method in ('GET','HEAD'):
        return path in ('/app','/api/version','/__b4/login','/__b4/config','/manifest.json','/api/predmeti','/api/predmeti/forma-opcije','/api/smart-intake/capabilities') or path.startswith(('/v2/','/static/','/fonts/','/src/')) or bool(re.fullmatch(r'/api/(smart-intake/(jobs/[a-f0-9-]{36}(?:/fields|/original(?:/pages/[0-9]+)?)?|draft)|predmeti/[a-f0-9-]{36}(?:/[a-z-]+)?)',path))
    return method=='POST' and (path=='/api/smart-intake/documents' or bool(re.fullmatch(r'/api/smart-intake/(jobs/[a-f0-9-]{36}/(fields|finalize|review/resolve)|entities/[a-f0-9-]{36}/correct|draft)',path)))

def make_app():
    assert os.environ.get('R13_NIGHT01_B4')=='1' and os.environ['SUPABASE_URL']=='http://api-gw:8000'
    shared_envelope.install_network_guard();shared_envelope.verify_tokenizer_cache()
    import api
    assert not api.app.dependency_overrides
    import shared.intake_classify as classification
    import shared.intake_extract as extraction
    from shared.intake_worker import IntakeWorker
    import uploaded_doc.ingest as vector
    async def local_classify(text):event('LOCAL_CLASSIFY');return 'other',0.1
    async def local_entities(text):
        event('LOCAL_ENTITIES')
        values={'court':'Osnovni sud u Beogradu','plaintiff':'Ana Test','defendant':'Bora Test'}
        return {k:(v,.9) for k,v in values.items() if v in text}
    def no_index(*args,**kwargs):event('LOCAL_VECTOR_NOT_INDEXED');return 0
    classification.classify_llm=local_classify;extraction.extract_free_text_entities=local_entities;vector.ingest_session=no_index
    original=IntakeWorker._extract_text
    def measured(path):
        result=original(path);event('LOCAL_EXTRACT',ocr_used=result[2],characters=len(result[0] or ''),pages=len(result[3] or []));return result
    IntakeWorker._extract_text=staticmethod(measured)
    from fastapi import FastAPI,Request
    from fastapi.responses import JSONResponse,HTMLResponse
    app=FastAPI();worker=IntakeWorker(worker_id='night01-b4-owned')
    @app.middleware('http')
    async def scope(request:Request,call_next):
        if not allowed(request.method,request.url.path):return JSONResponse({'detail':'B4_SCOPE_ONLY'},status_code=403)
        return await call_next(request)
    @app.get('/__b4/config')
    async def config():
        s=Path('frontend-v2-ng/src/session.js').read_text(encoding='utf-8');url=re.search(r'var SUPABASE_URL = "([^"]+)";',s).group(1)
        from urllib.parse import urlsplit
        return JSONResponse({'gateway':'http://api-gw:8000','anon':os.environ['SUPABASE_ANON_KEY'],'session_key':'sb-'+urlsplit(url).hostname.split('.')[0]+'-auth-token'},headers={'Cache-Control':'no-store'})
    @app.get('/__b4/login',response_class=HTMLResponse)
    async def login():
        return HTMLResponse('''<!doctype html><html lang="sr"><meta charset="utf-8"><h1>B4 sintetička GoTrue prijava</h1><form id="login"><input id="email" type="email" required><input id="password" type="password" required><button>Prijavi se preko GoTrue-a</button></form><p id="status"></p><script>document.querySelector('#login').onsubmit=async e=>{e.preventDefault();const c=await(await fetch('/__b4/config',{cache:'no-store'})).json();const r=await fetch(c.gateway+'/auth/v1/token?grant_type=password',{method:'POST',headers:{apikey:c.anon,'Content-Type':'application/json'},body:JSON.stringify({email:document.querySelector('#email').value,password:document.querySelector('#password').value})});if(!r.ok){document.querySelector('#status').textContent='Prijava odbijena';return;}const s=await r.json();if(!s.access_token||!s.user?.id)throw Error('NO_GOTRUE_SESSION');s.expires_at=Math.floor(Date.now()/1000)+s.expires_in;localStorage.setItem(c.session_key,JSON.stringify(s));document.querySelector('#password').value='';document.querySelector('#status').textContent='GoTrue prijava potvrđena';};</script></html>''',headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})
    @app.on_event('startup')
    async def startup():worker.start();event('WORKER_START')
    @app.on_event('shutdown')
    async def stop():await worker.stop();event('WORKER_STOP')
    app.mount('/',api.app)
    event('APP_START',auth_overrides=False,transport_overrides=False,other_business_lifespan=False)
    return app
if __name__=='__main__':
    import uvicorn
    uvicorn.run(make_app(),host='0.0.0.0',port=8000,access_log=False,log_level='critical')
