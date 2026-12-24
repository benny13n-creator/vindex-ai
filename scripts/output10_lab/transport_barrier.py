"""LAB fault barrier on the actual PostgREST response, never a SQL adapter."""
import json,os,threading,time
from pathlib import Path
_lock=threading.Lock()

def install(control):
    if os.environ.get('R13_OUTPUT10_ACCEPTANCE')!='1' or os.environ.get('SUPABASE_URL')!='http://api-gw:8000':
        raise ValueError('OUTPUT10_RESPONSE_BARRIER_ENV_REFUSED')
    import shared.deps as deps
    session=deps._get_supa().postgrest.session
    import httpx
    if not isinstance(session,httpx.Client):raise ValueError('OUTPUT10_REAL_HTTPX_REQUIRED')
    folder=Path(control)
    def response_hook(response):
        if response.request.method!='POST' or not response.request.url.path.endswith('/rpc/matter_invoice_atomic') or response.status_code!=200:return
        body=json.loads(response.request.content)
        if body.get('p_approve') is not True:return
        with _lock:
            armed=folder/'output10-hold-armed.json';first=folder/'output10-held-first.json'
            if armed.exists():
                armed.unlink();target=first
            else:return
            # The real response has arrived from PostgREST. Buffer its real
            # content, then withhold it from the SDK/application caller.
            response.read();actual=response.json()
            if not isinstance(actual.get('faktura'),dict):raise ValueError('OUTPUT10_REAL_COMMIT_REPLY_REQUIRED')
            target.write_text(json.dumps({'pid':os.getpid(),'key':body['p_body']['key'],'invoice_id':actual['faktura']['id']}))
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            if (folder/'output10-release-reply').exists():return
            time.sleep(.02)
        raise TimeoutError('OUTPUT10_COMMITTED_REPLY_WITHHELD')
    session.event_hooks['response'].append(response_hook)
