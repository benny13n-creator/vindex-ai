"""Owned child HTTP app; synthetic Auth and native SQL transport are doubles."""
import json
import os
from pathlib import Path
import sys
import threading
import traceback

config_path=Path(sys.argv[1]).resolve()
assert config_path.name=='app.json' and config_path.parent.name=='runtime'
config=json.loads(config_path.read_text())
owner=json.loads((config_path.parent/'postgres/owner.json').read_text())
assert owner['run_id']==config_path.parent.parent.name
assert owner['kind']=='S13_OWNED_POSTGRES'
assert Path(owner['home']).resolve()==config_path.parent/'postgres'
assert config['scope']=='OUTPUT10_SYNTHETIC_OWNED'
os.environ['PYTHON_DOTENV_DISABLED']='1';os.environ['VINDEX_MATTER_OUTPUTS_ENABLED']=config.get('outputs_enabled','1')
canary=config.get('canary_uid',config['users']['SYNTHETIC-X'])
assert canary in config['users'].values(),'OUTPUT10_LAB_CANARY_ACTOR_REFUSED'
os.environ['VINDEX_MATTER_OUTPUTS_TEST_USER_ID']=canary
from scripts.output10_lab.network import install
# Guard before application imports; libpq target is separately ownership-attested.
counts=install({config['runtime_db']['port']},config_path.parent/'network.json')
from scripts.output10_lab.tls import prepare
prepare()
import uvicorn
from fastapi import FastAPI,Depends
from fastapi.responses import JSONResponse
import shared.deps as deps
from routers import billing,billing_reports,recurring
import api as canonical_api
from scripts.output10_lab.pg import Client

def after_commit(value):
    if config.get('hold_after_commit') and not value.get('replay'):
        temporary=config_path.parent/'committed.tmp'
        temporary.write_text(json.dumps({'id':value['faktura']['id'],'key':value['faktura'].get('output10_key') or value['faktura'].get('billing_request_key')}))
        temporary.replace(config_path.parent/'committed.json')
        if not threading.Event().wait(45):raise TimeoutError('OUTPUT10_LAB_COMMIT_REPLY_WITHHELD')

def before_commit(value):
    if config.get('hold_before_commit') and isinstance(value,dict) and isinstance(value.get('faktura'),dict) and not value.get('replay'):
        target=config_path.parent/'uncommitted.json'
        target.write_text(json.dumps({'id':value['faktura']['id']}))
        if not threading.Event().wait(45):raise TimeoutError('OUTPUT10_LAB_UNCOMMITTED_REPLY_WITHHELD')

claim_barrier=threading.Barrier(2,timeout=15);claim_attempts=[];claim_lock=threading.Lock()
def before_call(params):
    current=json.loads(config_path.read_text())
    writing=params.get('p_approve') is True or params.get('p_readonly') is False
    key=params.get('p_body',{}).get('key') or params.get('p_key')
    if writing and key in current.get('barrier_keys',[]):
        with claim_lock:
            claim_attempts.append(threading.get_ident())
            temp=config_path.parent/'claim.tmp';temp.write_text(json.dumps({'arrivals':len(claim_attempts)}))
            temp.replace(config_path.parent/'claim.json')
        claim_barrier.wait()

client=Client(config['runtime_db'],after_commit=after_commit,before_call=before_call,before_commit=before_commit)
deps._get_supa=lambda:client
canonical_api._get_supa=lambda:client
for module in (billing,billing_reports,recurring):module._get_supa=lambda:client
deps._verify_token=lambda token:({'sub':uid,'email':'synthetic@example.invalid'} if (uid:=config['users'].get(token)) else None)
app=FastAPI();billing.limiter.enabled=False
app.include_router(billing.router);app.include_router(billing_reports.router);app.include_router(recurring.router)
recurring.limiter.enabled=False

@app.exception_handler(Exception)
async def diagnostic(request,exc):
    (config_path.parent/'exception.json').write_text(json.dumps({'class':type(exc).__name__,
      'sqlstate':getattr(exc,'sqlstate',None),'network':dict(counts),
      'locations':[{'file':Path(t.filename).name,'line':t.lineno,'function':t.name} for t in traceback.extract_tb(exc.__traceback__)[-6:]]}))
    return JSONResponse({'detail':'OUTPUT10_LAB_APPLICATION_ERROR'},status_code=500)

@app.middleware('http')
async def scope(request,call_next):
    p=request.url.path
    allowed=(p in ('/__output10/observation','/__output10/reaper-observation') and request.method=='GET'
             or p.startswith('/billing/recurring/') and p.endswith('/generisi') and request.method=='POST'
             or p=='/billing/faktura' and request.method in ('GET','POST')
             or p=='/billing/faktura/pregled' and request.method=='POST'
             or p=='/billing/entries' and request.method=='GET'
             or p.startswith('/billing/predmet/') and p.endswith('/izdavanje') and request.method=='GET'
             or p=='/billing/report/csv' and request.method=='GET'
             or p.startswith('/billing/report/faktura/') and p.endswith('.csv') and request.method=='GET'
             or p.startswith('/billing/faktura/') and p.endswith('/pdf') and request.method=='GET')
    if not allowed:return JSONResponse({'detail':'OUTPUT10_LAB_SCOPE_ONLY'},status_code=403)
    return await call_next(request)

@app.get('/__output10/observation')
async def observe(user=Depends(deps.get_current_user)):
    return {'pid':os.getpid(),'auth':'SYNTHETIC_DOUBLE_NOT_GOTRUE','transport':'NATIVE_SQL_NOT_POSTGREST','network':dict(counts)}

@app.get('/__output10/reaper-observation')
async def observe_reaper(user=Depends(deps.get_current_user)):
    return await billing.reap_orphan_fakture(stale_after_seconds=0)

uvicorn.run(app,host='127.0.0.1',port=config['port'],access_log=False,log_level='critical')
