"""Real V2 -> explicit local proxy -> API -> owned PG; synthetic Auth/native SQL.
Invoked only by the owned legacy_invoice command. No provider calls or reset.
"""
import argparse,json,os,subprocess,time,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
E=json.loads((ROOT/'tests/fixtures/output10/expected.json').read_text())

def main(args):
    out=Path(args.output);out.mkdir(exist_ok=True);child=None;page=None
    result={'status':'FAIL','boundary':'V2_API_PG17; SYNTHETIC_AUTH_NATIVE_SQL_TRANSPORT'}
    try:
        env=dict(os.environ);env['OUTPUT10_NATIVE_BILLING_BASE']=args.api
        env['OUTPUT10_WORD_FILE']=str(ROOT.parent/'output10-evidence/word-rev2.docx')
        for name in ('OUTPUT10_INVOICE_MANIFEST','OUTPUT10_ARCHIVE_FILE'):env.pop(name,None)
        child=subprocess.Popen(['node','frontend-v2-ng/tests/fixtures/output10-server.mjs','--output10-owned-run='+out.parent.name],cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        line=child.stdout.readline()
        if not line:
            error=child.stderr.read()
            result['proxy_start']={'exit':child.wait(timeout=5),'missing_file':'ENOENT' in error,
                'stderr_sha256':__import__('hashlib').sha256(error.encode()).hexdigest()}
            raise RuntimeError('OWNED_BILLING_PROXY_START_FAILED')
        info=json.loads(line);base='http://127.0.0.1:'+str(info['port'])
        with sync_playwright() as p:
            browser=p.chromium.launch();context=browser.new_context(viewport={'width':1440,'height':1000});external=[];errors=[];posts=[]
            try:
                def route(r):
                    if r.request.url.startswith(base+'/') or r.request.url.startswith('blob:'):return r.continue_()
                    external.append('blocked');r.abort()
                context.route('**/*',route)
                context.add_init_script("""if(!sessionStorage.getItem('init')){sessionStorage.setItem('init','1');localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:'SYNTHETIC-OUTPUT10-X',refresh_token:'synthetic',expires_at:2000000000,user:{id:'kA'}}));}""")
                page=context.new_page();page.on('pageerror',lambda e:errors.append(type(e).__name__))
                def response(r):
                    if r.request.method=='POST' and r.url.endswith('/billing/faktura'):posts.append({'request_key':r.request.post_data_json.get('request_key'),'body':r.json(),'status':r.status})
                page.on('response',response)
                page.goto(base+'/?rezim=live#/predmeti/'+E['matter_b']+'/naplata')
                page.locator('#np-faktura-forma').wait_for(state='visible')
                for name in ('entry_1','entry_2'):
                    page.locator('#np-stavke input[data-stavka="'+E['billing'][name]+'"]').check()
                page.locator('#np-klijent').fill('SYNTHETIC recovery');page.locator('#np-pdv').select_option('20')
                page.locator('#np-faktura-forma button[type=submit]').click()
                page.get_by_text('Napravljen je nacrt fakture br.',exact=False).wait_for()
                assert len(posts)==1 and posts[0]['status']==200
                fid=posts[0]['body']['faktura']['id'];key=posts[0]['request_key'];assert key
                page.screenshot(path=str(out/'ordinary-before-restart.png'),full_page=True)
                (out/'browser-ready-restart.json').write_text(json.dumps({'id':fid,'key':key,'invoice':posts[0]['body']['faktura']}))
                deadline=time.monotonic()+45
                while not (out/'api-restarted.json').exists():
                    assert not (out/'parent-abort').exists(),'OWNED_PARENT_ABORT'
                    assert time.monotonic()<deadline,'OWNED_API_RESTART_NOT_CONFIRMED';threading.Event().wait(.05)
                page.reload();page.locator('#np-fakture .review').wait_for()
                assert page.locator('#np-fakture .review').count()==1
                # Exact same intent survives reload; direct API replay uses the
                # same persisted key and body, not a newly generated operation.
                request=posts[0]['body']['faktura']['billing_request'];request={**request,'request_key':key}
                replay=page.request.post(base+'/billing/faktura',headers={'Authorization':'Bearer SYNTHETIC-OUTPUT10-X'},data=request)
                assert replay.status==200 and replay.json()['faktura']['id']==fid and replay.json()['replay'] is True
                assert page.evaluate("Object.keys(localStorage).filter(k=>k.startsWith('vx-billing-intent-v1:')).length")==1
                page.set_viewport_size({'width':390,'height':844});page.keyboard.press('Escape')
                page.locator('#np-fakture').scroll_into_view_if_needed();page.screenshot(path=str(out/'ordinary-after-restart-mobile.png'),full_page=True)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                assert not external and not errors
                result.update(status='PASS',invoice_id=fid,key=key,amount=str(replay.json()['faktura']['iznos_sa_pdv']),external_attempts=len(external),js_errors=errors)
            except BaseException:
                if page:page.screenshot(path=str(out/'ordinary-FAIL.png'),full_page=True)
                raise
            finally:
                context.close();browser.close();result['chromium_closed']=True
    finally:
        if child:
            child.terminate()
            try:child.communicate(timeout=8)
            except subprocess.TimeoutExpired:child.kill();child.communicate(timeout=5)
            result['fixture_stopped']=child.poll() is not None
        (out/'browser.json').write_text(json.dumps(result,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--api',required=True);parser.add_argument('--output',required=True)
    main(parser.parse_args())
