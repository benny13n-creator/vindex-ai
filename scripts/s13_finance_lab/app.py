"""Private child app: existing N5/N6 handlers, native local PostgreSQL transport.

Auth boundary is an explicit local signed-JWT stand-in, NOT GoTrue. Database
calls use the existing service-role application contract; direct authenticated
role probes qualify canonical RLS separately. No new business writer/route.
"""
import json
import os
from pathlib import Path
import socket
import sys
import threading

config_path=Path(sys.argv[1])
assert config_path.name=='app.json' and not config_path.is_symlink()
assert config_path.parent.name=='runtime'
owner=json.loads((config_path.parent/'postgres'/'owner.json').read_text(encoding='utf-8'))
assert owner['run_id']==config_path.parent.parent.name and owner['kind']=='S13_OWNED_POSTGRES'
assert Path(owner['home']).resolve()==(config_path.parent/'postgres').resolve()
config=json.loads(config_path.read_text(encoding='utf-8'))
assert config['scope']=='S13_SYNTHETIC_LOCAL_ONLY'
assert config['runtime_db']['port']==config['db_port']
allowed_ports={config['db_port']}
counts={'denied':0,'canary_denied':0,'allowed_loopback':0,'socketpair':0}
local=threading.local()
def deny():
    counts['canary_denied' if getattr(local,'canary',False) else 'denied']+=1
    raise RuntimeError('S13_OUTBOUND_DENIED')
original=socket.socket.connect; original_ex=socket.socket.connect_ex
def guarded(sock,address,call):
    if sock.family in (socket.AF_INET,socket.AF_INET6):
        if getattr(local,'pair',False) and address[0] in ('127.0.0.1','::1'):
            counts['socketpair']+=1
            return call(sock,address)
        if not isinstance(address,tuple) or address[0]!='127.0.0.1' or address[1] not in allowed_ports:
            deny()
        counts['allowed_loopback']+=1
    return call(sock,address)
socket.socket.connect=lambda s,a:guarded(s,a,original)
socket.socket.connect_ex=lambda s,a:guarded(s,a,original_ex)
old_pair=socket.socketpair
def pair(*args,**kwargs):
    local.pair=True
    try:return old_pair(*args,**kwargs)
    finally:local.pair=False
socket.socketpair=pair
old_dns=socket.getaddrinfo
def local_dns(host,port,*args,**kwargs):
    if host!='127.0.0.1' or port not in allowed_ports:
        deny()
    return old_dns(host,port,*args,**kwargs)
socket.getaddrinfo=local_dns
def tcp_canary():
    with socket.socket() as sock:sock.connect(('192.0.2.1',443))

local.canary=True
for check in (lambda:socket.getaddrinfo('synthetic-denied.invalid',443),
              tcp_canary):
    try:check()
    except RuntimeError:pass
    else:raise RuntimeError('S13_GUARD_CANARY_FAILED')
local.canary=False

from fastapi import FastAPI,Depends
from fastapi.responses import JSONResponse
import jwt
import uvicorn
from shared import deps
from shared.idempotency import IdempotencyMiddleware
from routers import billing,billing_reports,zadaci,drafting
from scripts.s13_finance_lab.pg_transport import Client

internal=Client(config['runtime_db'])
def verify(token):
    try:
        claims=jwt.decode(token,config['jwt_secret'],algorithms=['HS256'],audience='authenticated',issuer='vindex-s13-local')
        if claims.get('role')!='authenticated' or claims.get('sub') not in config['users']:return None
        return claims
    except jwt.PyJWTError:return None
deps._verify_token=verify
deps._get_supa=lambda:internal
for module in (billing,billing_reports,zadaci,drafting):module._get_supa=lambda:internal

app=FastAPI()
app.state.limiter=billing.limiter
app.add_middleware(IdempotencyMiddleware)
for module in (billing,billing_reports,zadaci,drafting):app.include_router(module.router)

@app.middleware('http')
async def local_scope(request,call_next):
    p=request.url.path
    permitted=(p=='/__s13/observation' and request.method=='GET'
        or p=='/billing/entries' and request.method in ('GET','POST')
        or p=='/billing/report/csv' and request.method=='GET'
        or p.startswith('/api/staging/') and request.method=='GET'
        or p.startswith('/api/zadaci/') and request.method in ('GET','PATCH'))
    if not permitted:return JSONResponse({'detail':'S13_LOCAL_SCOPE_ONLY'},status_code=403)
    return await call_next(request)

@app.get('/__s13/observation')
async def observation(user=Depends(deps.get_current_user)):
    return {'pid':os.getpid(),'network':dict(counts),'auth_scope':'SIGNED_SYNTHETIC_JWT_NOT_GOTRUE'}

try:
    uvicorn.run(app,host='127.0.0.1',port=config['api_port'],access_log=False,log_level='critical')
finally:
    Path(config['network_file']).write_text(json.dumps(counts),encoding='utf-8')
