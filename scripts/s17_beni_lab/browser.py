"""Real Auth/API/PG-backed Beni UI; private runtime session never exported."""
import argparse,asyncio,json,os,tempfile,hashlib
from pathlib import Path
from urllib.parse import urlsplit

async def verify(control,base,output):
    from playwright.async_api import async_playwright
    # Same approved client runtime, executed beside the API inside the owned
    # isolated lab container. No host-forwarding or alternative network path.
    assert os.environ.get('R13_CI_LAB')=='1' and control.resolve()==Path('/lab/control')
    assert urlsplit(base).hostname=='127.0.0.1' and urlsplit(base).port==8000
    output.mkdir(parents=True,exist_ok=True)
    cfg=json.loads((control/'browser-session.json').read_text())
    key='sb-czsxymueizfqrbbgqqob-auth-token'
    assert cfg['session']['user']['id']==cfg['actor_id']
    assert cfg['other_session']['user']['id']==cfg['other_actor_id']
    forbidden=[];errors=[];requests=[];proof={'class':'REAL_AUTH_TARGET_BACKEND_BROWSER','voice_in_release':False,
        'client_runtime':'separate existing Playwright venv inside owned lab app container',
        'transport':'same-container loopback; isolated network unchanged',
        'client_uid':os.getuid(),'client_gid':os.getgid()}
    with tempfile.TemporaryDirectory(prefix='beni-browser-',dir=control) as temp:
        runtime_env={'TEMP':temp,'TMP':temp,'TMPDIR':temp,
            'XDG_CONFIG_HOME':str(Path(temp)/'config'),'XDG_CACHE_HOME':str(Path(temp)/'cache')}
        # This CLI client is its own process. Bind the driver/Node temp before
        # it starts as well as Chromium's environment; HOME and the API process
        # remain unchanged. No files are redirected to a shared host cache.
        os.environ.update(runtime_env)
        env=dict(os.environ)
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(headless=True,env=env,downloads_path=temp,args=['--disable-background-networking','--disable-component-update','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
            context=await browser.new_context(viewport={'width':1440,'height':1000},reduced_motion='reduce')
            entered=asyncio.Event();release=asyncio.Event();drained=asyncio.Event();drained.set();hold={'matter':None}
            async def fence(route):
                u=urlsplit(route.request.url)
                if u.scheme not in ('http','https'):
                    await route.continue_();return
                if (u.scheme,u.netloc)!=(urlsplit(base).scheme,urlsplit(base).netloc):
                    forbidden.append(u.hostname);await route.abort();return
                requests.append({'method':route.request.method,'path':u.path})
                if hold['matter'] is not None and u.path=='/api/beni' and ('matter_id='+hold['matter']) in u.query:
                    hold['matter']=None;drained.clear()
                    try:
                        response=await route.fetch()
                        # Retain the actual response bytes before the barrier;
                        # APIResponse lifetime ends with its request context.
                        status,headers,body=response.status,response.headers,await response.body()
                        entered.set();await release.wait()
                        await route.fulfill(status=status,headers=headers,body=body)
                    finally:drained.set()
                else:await route.continue_()
            await context.route('**/*',fence)
            await context.add_init_script('localStorage.setItem('+json.dumps(key)+','+json.dumps(json.dumps(cfg['session']))+');')
            page=await context.new_page();page.on('pageerror',lambda e:errors.append(type(e).__name__))
            page.set_default_timeout(20000)
            async def opened():
                await page.locator('#beni-button').click();await page.locator('#beni-panel[open]').wait_for();await page.locator('#beni-title[data-beni-working="false"]').wait_for()
            async def closed():
                await page.keyboard.press('Escape');await page.locator('#beni-panel').wait_for(state='hidden');await page.wait_for_function("document.activeElement===document.querySelector('#beni-button')")
            try:
                await page.goto(base+'/app#/predmeti/'+cfg['matter_id']+'/nacrt')
                await page.locator('#predmet-odeljci').wait_for(state='visible')
                await page.locator('#beni-button:not([hidden])[data-beni-working="false"]').wait_for()
                assert await page.locator('#beni-button').count()==1
                await opened();await page.locator('[data-beni-item="'+cfg['question_item_id']+'"]').wait_for()
                response=await page.request.get(base+'/api/beni?matter_id='+cfg['matter_id'],headers={'Authorization':'Bearer '+cfg['session']['access_token']})
                assert response.status==200;data=await response.json();assert data['coverage']=='COMPLETE_SUPPORTED_SCOPE'
                assert len(data['items'])==data['total_count']
                ready=next(x for x in data['items'] if x['source']['result_id']==cfg['ready_draft_id'] and x['state']=='READY_FOR_REVIEW')
                proof.update(matter_id=cfg['matter_id'],question_item_id=cfg['question_item_id'],ready_item_id=ready['id'],source=ready['source'])
                assert await page.locator('#beni-button svg[data-beni-asset="living-sheet"]').count()==1
                assert await page.locator('#beni-title ellipse').count()==2
                assert await page.locator('#beni-title .beni-sheet-fold').count()==1
                assert await page.locator('#beni-voice').count()==0
                assert await page.evaluate("typeof VxBeniVoice==='undefined'")
                await page.screenshot(path=output/'application-desktop.png',full_page=True)
                await page.locator('[data-beni-item="'+ready['id']+'"] [data-beni-action="primary"]').click()
                await page.locator('#nc-tekst').wait_for();original=await page.locator('#nc-tekst').input_value()
                assert 'S17 ADVOKAT: prva izmena; tačno.' in original and 'S17 ADVOKAT: druga izmena — pitanje?' in original
                assert await page.locator('#nc-odobri').is_disabled()
                assert 'Odobravanje nije dostupno u ovom izdanju' in await page.locator('#nc-otvoren-stanje').inner_text()
                await page.screenshot(path=output/'application-review-no-approval.png',full_page=True)
                unsaved=original+'\nS17 UNSAVED — ostaje u editoru.'
                await page.locator('#nc-tekst').fill(unsaved);await opened();await closed()
                assert await page.locator('#nc-tekst').input_value()==unsaved
                saved=await page.request.get(base+'/api/staging/'+cfg['ready_draft_id'],headers={'Authorization':'Bearer '+cfg['session']['access_token']})
                saved_data=await saved.json()
                assert saved.status==200 and saved_data['tekst']==original
                assert saved_data['client_reply']['approval_available'] is False
                await page.locator('#nc-tekst').fill(original);await opened()
                # Retain an actual A response while the route moves to the other
                # permitted matter. Content is never fabricated by this barrier.
                hold['matter']=cfg['matter_id'];entered.clear();release.clear()
                await page.locator('#beni-matter').click();await asyncio.wait_for(entered.wait(),20)
                await page.locator('#beni-title[data-beni-working="true"]').wait_for()
                assert await page.locator('#beni-title .beni-sheet-eyes').evaluate("n=>getComputedStyle(n).display")=='none'
                assert 'Beni radi…' in await page.locator('#beni-header-status').inner_text()
                assert await page.locator('#beni-title svg *').evaluate_all("nodes=>nodes.flatMap(n=>n.getAnimations()).length")==0
                await page.screenshot(path=output/'application-working-back.png',full_page=True)
                await page.evaluate("id=>{location.hash='#/predmeti/'+id+'/nacrt'}",cfg['other_matter_id'])
                await page.locator('#beni-title[data-beni-working="false"]').wait_for()
                await page.wait_for_function("document.querySelectorAll('[data-beni-item]').length===0")
                release.set();await page.wait_for_function("document.querySelector('#beni-matter').getAttribute('aria-pressed')==='true'")
                assert await page.locator('[data-beni-item]').count()==0
                await closed();await page.evaluate("id=>{location.hash='#/predmeti/'+id+'/nacrt'}",cfg['matter_id']);await opened()
                await page.set_viewport_size({'width':390,'height':844})
                await page.locator('[data-beni-item="'+ready['id']+'"]').wait_for()
                assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                await page.screenshot(path=output/'application-390.png',full_page=True)
                await closed()
                # Normal session observation with two fresh real GoTrue logins.
                await page.evaluate("key=>{localStorage.removeItem(key);dispatchEvent(new StorageEvent('storage',{key,newValue:null}))}",key)
                await page.locator('#beni-button').wait_for(state='hidden')
                assert await page.locator('#beni-list').text_content()==''
                await page.evaluate("x=>{location.hash='#/predmeti';const value=JSON.stringify(x.session);localStorage.setItem(x.key,value);dispatchEvent(new StorageEvent('storage',{key:x.key,newValue:value}))}",{'key':key,'session':cfg['other_session']})
                await page.locator('#beni-button:not([hidden])[data-beni-working="false"]').wait_for();await opened()
                assert await page.locator('[data-beni-item="'+ready['id']+'"]').count()==0
                assert await page.locator('[data-beni-item="'+cfg['question_item_id']+'"]').count()==0
                await closed()
                assert not forbidden and not errors
                proof.update(browser_version=browser.version,real_session_isolation=True,actual_A_response_discarded=True,unsaved_preserved=True,saved_revision_unchanged=True,n07_new_approval_unavailable=True,reduced_motion=True,mobile_width=390,focus_return=True,external_attempts=forbidden,javascript_errors=errors,requests=requests)
                proof['status']='PASS'
            except Exception as exc:
                proof.update(status='FAIL',error_type=type(exc).__name__,external_attempts=forbidden,
                    javascript_errors=errors,requests=requests)
                try:await page.screenshot(path=output/'application-failure.png',full_page=True)
                except Exception:pass  # Preserve the original application failure.
                raise
            finally:
                release.set();await asyncio.wait_for(drained.wait(),20);await context.close();await browser.close()
                proof['browser_closed']=True
                proof['screenshots']=[{'file':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(output.glob('*.png'))]
                (output/'browser-proof.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2))
    proof['browser_closed']=True;proof['owned_browser_runtime_removed']=True
    proof['screenshots']=[{'file':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(output.glob('*.png'))]
    (output/'browser-proof.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2))
    print('PASS native target-backed Beni panel, source/revision, editor, A/B, real session,390px and reduced-motion')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--control',type=Path,required=True);p.add_argument('--base',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    asyncio.run(verify(a.control,a.base,a.output))
