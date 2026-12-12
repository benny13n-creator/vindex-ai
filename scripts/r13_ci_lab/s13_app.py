"""LAB envelope around the unchanged application, without its background loops.

Mounting an ASGI app does not run its lifespan. No auth/deps/SDK/handler override.
The browser's LAB login obtains a real GoTrue session, then opens unchanged V2.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import time
import traceback

ROOT = Path(__file__).resolve().parents[2]
CONTROL = Path('/lab/control')


def destination(host, port):
    """Socket callers can pass ASCII bytes/service text for the same endpoint."""
    if isinstance(host, bytes):
        try: host = host.decode('ascii')
        except UnicodeError: return None, None
    if isinstance(port, str) and re.fullmatch('[0-9]{1,5}', port):
        port = int(port)
    if not isinstance(host, str) or type(port) is not int or not 0 < port <= 65535:
        return None, None
    return host, port


def allowed_destination(host, port):
    host, port = destination(host, port)
    return (host == 'api-gw' and port == 8000) or (host in ('127.0.0.1', '::1') and port == 8000)


def allowed_request(method, path):
    if method in ('GET', 'HEAD'):
        return (path in ('/app', '/api/version', '/__s13/login', '/__s13/config')
                or path.startswith(('/v2/', '/static/', '/fonts/', '/src/'))
                or path in ('/manifest.json', '/api/predmeti', '/billing/entries', '/billing/tarifa',
                            '/billing/timer/aktivan', '/billing/faktura', '/billing/report/csv')
                or bool(re.fullmatch(r'/api/(predmeti|zadaci/predmet)/[a-f0-9-]{36}', path)))
    return (method == 'POST' and path in ('/api/zadaci/kreiraj', '/billing/entries')
            or method == 'PATCH' and bool(re.fullmatch(r'/api/zadaci/[a-f0-9-]{36}/status', path)))


def install_network_guard():
    # Python canary proves this boundary; Docker internal network is independent.
    real_dns, real_connect = socket.getaddrinfo, socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    ips = {row[4][0] for row in real_dns('api-gw', 8000, type=socket.SOCK_STREAM)}
    canary = False
    def event(kind, *, host=None, port=None, operation=None):
        detail = {'pid': os.getpid(), 'kind': kind}
        if kind in ('DENIED', 'CANARY_DENIED'):
            normalized, number = destination(host, port)
            detail.update(operation=operation, host_type=type(host).__name__, port_type=type(port).__name__,
                destination_class=('gateway' if normalized == 'api-gw' else
                                   'loopback' if normalized in ('127.0.0.1', '::1') else 'other'),
                port=number, callers=[{'file': Path(x.filename).name, 'function': x.name, 'line': x.lineno}
                                     for x in traceback.extract_stack(limit=6)[:-1]])
        with (CONTROL / 's13-egress.jsonl').open('a') as file:
            file.write(json.dumps(detail) + '\n')
    def dns(host, port, *args, **kwargs):
        if not allowed_destination(host, port):
            event('CANARY_DENIED' if canary else 'DENIED', host=host, port=port, operation='getaddrinfo')
            raise RuntimeError('S13_OUTBOUND_DENIED')
        event('LOCAL_DNS')
        host, port = destination(host, port)
        return real_dns(host, port, *args, **kwargs)
    def connect(sock, address, call=real_connect):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            host, port = destination(address[0], address[1])
            if host not in ips | {'127.0.0.1', '::1'} or port != 8000:
                event('DENIED', host=address[0], port=address[1], operation='connect')
                raise RuntimeError('S13_OUTBOUND_DENIED')
            event('LOCAL_CONNECT')
            address = (host, port, *address[2:])
        return call(sock, address)
    socket.getaddrinfo = dns; socket.socket.connect = connect
    socket.socket.connect_ex = lambda sock, address: connect(sock, address, real_connect_ex)
    # Call the actual installed guard; no actual external lookup/socket occurs.
    try:
        canary = True
        socket.getaddrinfo('forbidden.example.invalid', 443)
    except RuntimeError:
        event('CANARY')
    else:
        raise AssertionError('S13_CANARY_FAILED')
    finally:
        canary = False


def verify_tokenizer_cache():
    """Missing/corrupt build assets fail before importing the real application."""
    spec = json.loads((ROOT / 'scripts/r13_ci_lab/sources.json').read_text())['tokenizer']
    cache = os.environ.get('TIKTOKEN_CACHE_DIR', '')
    if not cache or not Path(cache).is_absolute():
        raise ValueError('S13_TOKENIZER_CACHE_MISSING')
    path = Path(cache) / hashlib.sha1(spec['url'].encode()).hexdigest()
    if not path.is_file():
        raise ValueError('S13_TOKENIZER_CACHE_MISSING')
    if hashlib.sha256(path.read_bytes()).hexdigest() != spec['sha256']:
        raise ValueError('S13_TOKENIZER_CACHE_INVALID')


def make_app():
    assert os.environ.get('R13_S13_ACCEPTANCE') == '1'
    assert os.environ['SUPABASE_URL'] == 'http://api-gw:8000'
    install_network_guard()
    verify_tokenizer_cache()
    import api
    from fastapi import FastAPI, Request
    from fastapi.responses import HTMLResponse, JSONResponse
    assert not api.app.dependency_overrides
    app = FastAPI()

    @app.middleware('http')
    async def scope(request: Request, call_next):
        if not allowed_request(request.method, request.url.path):
            return JSONResponse({'detail': 'S13_ACCEPTANCE_SCOPE_ONLY'}, status_code=403)
        return await call_next(request)

    @app.get('/__s13/config')
    async def config():
        # Anon key is public setup only. Never send service-role key to browser.
        source = (ROOT / 'frontend-v2-ng/src/session.js').read_text(encoding='utf-8')
        url = re.search(r'var SUPABASE_URL = "([^"]+)";', source).group(1)
        from urllib.parse import urlsplit
        ref = urlsplit(url).hostname.split('.')[0]
        return JSONResponse({'gateway': 'http://api-gw:8000', 'anon': os.environ['SUPABASE_ANON_KEY'],
                             'session_key': 'sb-' + ref + '-auth-token'},
                            headers={'Cache-Control': 'no-store'})

    @app.get('/__s13/login', response_class=HTMLResponse)
    async def login():
        # V2 has no login form: this LAB-only screen replaces legacy login UI,
        # not Auth. Credentials reach actual GoTrue; no session injection.
        return HTMLResponse('''<!doctype html><html lang="sr"><meta charset="utf-8">
<title>S13 sintetička GoTrue prijava</title><h1>S13 — samo sintetička prijava</h1>
<form id="login"><label>Email<input id="email" type="email" required></label>
<label>Lozinka<input id="password" type="password" required></label>
<button>Prijavi se preko GoTrue-a</button></form><p id="status"></p>
<script>document.querySelector('#login').onsubmit=async event=>{event.preventDefault();
const cfg=await (await fetch('/__s13/config',{cache:'no-store'})).json();
const response=await fetch(cfg.gateway+'/auth/v1/token?grant_type=password',{
method:'POST',headers:{apikey:cfg.anon,'Content-Type':'application/json'},
body:JSON.stringify({email:document.querySelector('#email').value,password:document.querySelector('#password').value})});
if(!response.ok){document.querySelector('#status').textContent='Prijava nije uspela';return;}
const session=await response.json();if(!session.access_token||!session.user?.id)throw Error('No GoTrue session');
session.expires_at=Math.floor(Date.now()/1000)+session.expires_in;
localStorage.setItem(cfg.session_key,JSON.stringify(session));
document.querySelector('#password').value='';document.querySelector('#status').textContent='GoTrue prijava potvrđena';
};</script></html>''', headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'})

    app.mount('/', api.app)
    # Record process boundary without secrets. The app mount keeps every normal
    # handler/middleware, while legacy startup/worker/warming are never started.
    with (CONTROL / 's13-app-starts.jsonl').open('a') as file:
        file.write(json.dumps({'pid': os.getpid(), 'time': time.time(), 'business_lifespan': 'NOT_STARTED',
                               'auth_overrides': False, 'transport_overrides': False}) + '\n')
    return app


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(make_app(), host='0.0.0.0', port=8000, access_log=False, log_level='critical')
