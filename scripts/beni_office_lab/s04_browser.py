"""Actual V2 UI with real GoTrue session; no route/DB/Auth response doubles."""
import asyncio,json,os,sys
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

async def main():
    cfg=json.loads(Path(sys.argv[1]).read_text());base=cfg['base'];output=Path(cfg['output']);output.mkdir(parents=True,exist_ok=True)
    root=Path(cfg['temp']);os.environ.update(HOME=str(root),TEMP=str(root),TMP=str(root),TMPDIR=str(root),XDG_CONFIG_HOME=str(root/'config'),XDG_CACHE_HOME=str(root/'cache'))
    blocked=[];requests=[]
    async with async_playwright() as p:
        try:
            browser=await p.chromium.launch(headless=True,args=['--disable-background-networking','--disable-component-update','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
        except Exception as exc:
            # Never export raw browser stderr, paths or a session/config.
            message=str(exc)
            reason='CRASHPAD_HOME' if '--database is required' in message else 'PERMISSION' if 'Permission denied' in message else 'MISSING_EXECUTABLE' if "Executable doesn't exist" in message else 'UNCLASSIFIED'
            print(json.dumps({'browser_start_failed':reason,'type':type(exc).__name__}),flush=True)
            raise SystemExit(1) from None
        context=await browser.new_context(viewport={'width':1440,'height':1000},reduced_motion='reduce',service_workers='block')
        async def fence(route):
            u=urlsplit(route.request.url)
            if u.scheme in ('http','https') and (u.scheme,u.netloc)!=(urlsplit(base).scheme,urlsplit(base).netloc):
                blocked.append(u.hostname);await route.abort();return
            requests.append({'method':route.request.method,'path':u.path})
            assert route.request.method=='GET','S04_BROWSER_UNEXPECTED_WRITE'
            await route.continue_()
        await context.route('**/*',fence)
        await context.add_init_script('localStorage.setItem("sb-czsxymueizfqrbbgqqob-auth-token",'+json.dumps(json.dumps(cfg['session']))+');')
        page=await context.new_page();page.set_default_timeout(25000)
        url=base+'/app#/predmeti/'+cfg['matter_id']+'/prijem'
        card='#pd-office-results [data-office-source="'+cfg['source_id']+'"]'
        try:
            await page.goto(url,wait_until='domcontentloaded')
            await page.locator(card).wait_for()
            assert await page.locator(card).count()==1
            assert await page.locator(card).get_attribute('data-office-document')==cfg['document_id']
            assert 'P 1234/2026' in await page.locator(card).inner_text()
            await page.reload(wait_until='domcontentloaded');await page.locator(card).wait_for()
            assert await page.locator(card).get_attribute('data-office-document')==cfg['document_id']
            await page.locator(card).scroll_into_view_if_needed()
            await page.screenshot(path=str(output/'result-desktop.png'),full_page=False)
            await page.set_viewport_size({'width':390,'height':844})
            await page.locator(card).scroll_into_view_if_needed()
            await page.screenshot(path=str(output/'result-390.png'),full_page=False)
            print('{"browser_ready_to_revoke":true}',flush=True)
            assert json.loads(sys.stdin.readline())=={'continue':True}
            await page.locator('#pd-office-results button').click()
            await page.locator('#pd-office-results').wait_for(state='detached')
            async with page.expect_response(lambda response:urlsplit(response.url).path=='/api/predmeti/'+cfg['matter_id'] and response.status==404):
                await page.reload(wait_until='domcontentloaded')
            await page.wait_for_function('!document.querySelector("#pd-office-results")')
            assert await page.locator(card).count()==0
            print('{"revoked_observed":true}',flush=True)
            assert json.loads(sys.stdin.readline())=={'continue':True}
            await page.reload(wait_until='domcontentloaded');await page.locator(card).wait_for()
            assert await page.locator(card).get_attribute('data-office-document')==cfg['document_id']
            assert not blocked,'S04_BROWSER_EGRESS'
            proof={'outcome':'PASS','real_session':True,'actual_API_DB':True,'same_document_after_reload':True,'case_revoke_cleared':True,'positive_after_restore':True,'viewports':[1440,390],'physical_phone':False,'PWA':'NOT_CLAIMED','browser_version':browser.version,'client_uid':os.getuid(),'client_gid':os.getgid(),'service_workers':'blocked in this browser test','write_requests':sum(x['method']!='GET' for x in requests),'external_requests':len(blocked)}
            (output/'browser-proof.json').write_text(json.dumps(proof,indent=2)+'\n')
            print(json.dumps(proof),flush=True)
        except Exception:
            await page.screenshot(path=str(output/'failure.png'),full_page=True)
            raise
        finally:await browser.close()

if __name__=='__main__':asyncio.run(main())
