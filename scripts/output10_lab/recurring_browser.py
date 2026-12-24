"""Real Chromium, existing recurring UI function, named HTTP/Auth doubles only."""
import argparse,asyncio,hashlib,json,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from scripts.output10_lab.source import ROOT,fingerprint

async def run(out):
    from playwright.async_api import async_playwright
    source=fingerprint();raw=(ROOT/'static/vindex.js').read_text(encoding='utf-8')
    start=raw.index('async function billing_generi');end=raw.index('\nasync function billing_deactivateRecurring',start)
    function=raw[start:end];name=function.split('function ',1)[1].split('(',1)[0]
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers();self.wfile.write(b'<!doctype html><title>SYNTHETIC recurring intent</title>')
        def log_message(self,*a):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    checks={};external=[]
    try:
        async with async_playwright() as p:
            browser=await p.chromium.launch(headless=True)
            try:
                for mobile in (False,True):
                    context=await browser.new_context(viewport={'width':390 if mobile else 1280,'height':844},is_mobile=mobile)
                    page=await context.new_page();origin='http://127.0.0.1:'+str(server.server_port)
                    async def guard(route):
                        if route.request.url.startswith(origin+'/'):await route.continue_()
                        else:external.append('DENIED');await route.abort()
                    await page.route('**/*',guard);await page.goto(origin)
                    setup="""window.event={target:null};window.currentSession={user:{id:'SYNTHETIC-X'},access_token:'SYNTHETIC'};
                    window.BASE_URL='';window.billing_recurringRows={T:{id:'T',sledeci_datum:'2030-01-31',updated_at:'2030-01-01T00:00:00Z'}};
                    window.showToast=()=>{};window.billing_loadRecurring=()=>{};window.billing_loadEntries=()=>{};
                    window.calls=[];window.fetch=async(u,p)=>{calls.push(p.headers);throw Error('SYNTHETIC_LOST_REPLY')};"""
                    await page.evaluate(setup+function+';void 0;');await page.evaluate(name+"('T')")
                    first=await page.evaluate('calls[0]');await page.reload()
                    await page.evaluate(setup+function+';void 0;')
                    await page.evaluate("billing_recurringRows.T.sledeci_datum='2030-02-28';billing_recurringRows.T.updated_at='2030-02-01T00:00:00Z';fetch=async(u,p)=>{calls.push(p.headers);return {ok:true,json:async()=>({sledeci_datum:'2030-02-28'})}};void 0;")
                    await page.evaluate(name+"('T')");second=await page.evaluate('calls[0]')
                    assert first==second,'REFRESH_REPLACED_UNKNOWN_INTENT'
                    await page.evaluate(name+"('T')");third=await page.evaluate('calls[1]')
                    assert third['X-Vindex-Recurring-Period']=='2030-02-28' and third['Idempotency-Key']!=first['Idempotency-Key']
                    checks['mobile' if mobile else 'desktop']='PASS_LOST_REPLY_REFRESH_EXACT_OLD_INTENT_THEN_EXPLICIT_NEXT_PERIOD'
                    await page.screenshot(path=out/('mobile.png' if mobile else 'desktop.png'))
                    await context.close()
            finally:await browser.close()
    finally:server.shutdown();server.server_close();thread.join(timeout=5)
    assert not thread.is_alive() and not external and source==fingerprint()
    result={'status':'PASS_LOCAL_BROWSER_INTENT','source':source,'checks':checks,'ui_function_sha256':hashlib.sha256(function.encode()).hexdigest(),
      'external_browser_requests':len(external),'boundary':'existing JS function in real Chromium; named in-process negative/positive HTTP and synthetic session doubles; not GoTrue/PostgREST'}
    (out/'browser.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args();out=Path(a.output).resolve();out.mkdir(exist_ok=False,parents=True)
    asyncio.run(run(out))
