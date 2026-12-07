"""Fail-fast process-local network guard for the local-only night proof."""
import json
import os
from pathlib import Path
import socket
import threading

os.environ['PYTHON_DOTENV_DISABLED']='1'
# Drop inherited DB credentials before test collection; never print values.
for key in ('SUPABASE_URL','SUPABASE_SERVICE_KEY','SUPABASE_ANON_KEY','SUPABASE_KEY','SUPABASE_DB_URL','DATABASE_URL','VINDEX_TEST_ALLOW_NETWORK','VINDEX_TEST_ALLOW_PROD_DB'):
    os.environ.pop(key,None)

class OutboundBlocked(BaseException):
    pass

counts={'blocked_canary_attempts':0,'unexpected_outbound_attempts':0,'allowed_socketpair_connections':0}
_local=threading.local()
forwarded_tcp=[]

def snapshot():
    # Derived from intercepted, actually forwarded TCP operations, not a constant zero.
    return {**counts,'forwarded_tcp_attempts':len(forwarded_tcp),
            'loopback_tcp_forwarded':sum(x['loopback'] for x in forwarded_tcp),
            'immediate_successful_loopback_tcp':sum(x['success'] and x['loopback'] for x in forwarded_tcp),
            'external_connections_permitted':sum(not x['loopback'] for x in forwarded_tcp)}
_dns=socket.getaddrinfo
_connect=socket.socket.connect
_connect_ex=socket.socket.connect_ex
_pair=socket.socketpair

def _deny():
    key='blocked_canary_attempts' if getattr(_local,'canary',False) else 'unexpected_outbound_attempts'
    counts[key]+=1
    raise OutboundBlocked('BENI_NIGHT_OUTBOUND_BLOCKED')

def _gai(host,*args,**kwargs):
    # No remote DNS, including fake service domains. All service doubles are in-process.
    return _deny()

def _dial(sock,address,original):
    if sock.family not in (socket.AF_INET,socket.AF_INET6):
        return original(sock,address)
    if getattr(_local,'socketpair',False) and isinstance(address,tuple) and address[0] in ('127.0.0.1','::1'):
        counts['allowed_socketpair_connections']+=1
        observation={'loopback':address[0] in ('127.0.0.1','::1'),'success':False}
        forwarded_tcp.append(observation)
        result=original(sock,address)
        observation['success']=result is None or result==0
        return result
    return _deny()

def _socketpair(*args,**kwargs):
    before=getattr(_local,'socketpair',False)
    _local.socketpair=True
    try:return _pair(*args,**kwargs)
    finally:_local.socketpair=before

socket.getaddrinfo=_gai
socket.socket.connect=lambda self,address:_dial(self,address,_connect)
socket.socket.connect_ex=lambda self,address:_dial(self,address,_connect_ex)
socket.socketpair=_socketpair

def _canary_connect():
    with socket.socket() as sock:sock.connect(('192.0.2.1',443))

def prove_guard():
    before=counts['blocked_canary_attempts']
    _local.canary=True
    try:
        for action in (lambda:socket.getaddrinfo('outbound-canary.invalid',443),_canary_connect):
            try:action()
            except OutboundBlocked:pass
            else:raise AssertionError('OFFLINE_GUARD_FAILED')
    finally:_local.canary=False
    assert counts['blocked_canary_attempts']==before+2

prove_guard()

def pytest_sessionfinish(session,exitstatus):
    output=os.environ.get('BENI_NIGHT_NETWORK_EVIDENCE')
    if output:
        result={**snapshot(),'pytest_exitstatus':int(exitstatus),'scope':'Python DNS/TCP guards; ASGI doubles in-process; only stdlib socketpair may use loopback. Not a global OS firewall.'}
        Path(output).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    if counts['unexpected_outbound_attempts']:
        session.exitstatus=1
