"""Process-local, fail-fast Python network boundary for owned native LAB."""
import atexit
import json
from pathlib import Path
import socket
import threading

def install(ports,output):
    counts={'unexpected_outbound_attempts':0,'canary_denied':0,'allowed_loopback':0}
    local=threading.local();connect=socket.socket.connect;connect_ex=socket.socket.connect_ex
    dns=socket.getaddrinfo;pair=socket.socketpair
    def deny():
        counts['canary_denied' if getattr(local,'canary',False) else 'unexpected_outbound_attempts']+=1
        raise RuntimeError('OUTPUT10_LAB_OUTBOUND_DENIED')
    def guard(sock,address,original):
        if sock.family in (socket.AF_INET,socket.AF_INET6):
            if getattr(local,'pair',False) and address[0] in ('127.0.0.1','::1'):return original(sock,address)
            if not isinstance(address,tuple) or address[0]!='127.0.0.1' or address[1] not in ports:deny()
            counts['allowed_loopback']+=1
        return original(sock,address)
    socket.socket.connect=lambda s,a:guard(s,a,connect)
    socket.socket.connect_ex=lambda s,a:guard(s,a,connect_ex)
    def local_dns(host,port,*args,**kw):
        if host!='127.0.0.1' or port not in ports:deny()
        return dns(host,port,*args,**kw)
    socket.getaddrinfo=local_dns
    def local_pair(*args,**kw):
        before=getattr(local,'pair',False);local.pair=True
        try:return pair(*args,**kw)
        finally:local.pair=before
    socket.socketpair=local_pair
    local.canary=True
    try:
        for check in (lambda:socket.getaddrinfo('blocked.invalid',443),lambda:socket.create_connection(('192.0.2.1',443))):
            try:check()
            except RuntimeError:pass
            else:raise AssertionError('OUTPUT10_GUARD_FAILED')
    finally:local.canary=False
    assert counts['canary_denied']==2
    atexit.register(lambda:Path(output).write_text(json.dumps(counts)))
    return counts
