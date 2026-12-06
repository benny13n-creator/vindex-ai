"""Real V2 browser -> bridge -> scoped API -> real Auth/DB. No push double in browser."""
import asyncio,json,os,sys
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright


async def main():
    cfg=json.loads(Path(sys.argv[1]).read_text());base=cfg['base'];output=Path(cfg['output']);output.mkdir(parents=True,exist_ok=True)
    root=Path(cfg['temp']);os.environ.update(HOME=str(root),TEMP=str(root),TMP=str(root),TMPDIR=str(root),XDG_CONFIG_HOME=str(root/'config'),XDG_CACHE_HOME=str(root/'cache'))
    blocked=[];requests=[]
    async with async_playwright() as p:
        try:browser=await p.chromium.launch(headless=True,args=['--disable-background-networking','--disable-component-update','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
        except Exception as exc:
            print(json.dumps({'browser_start_failed':'UNCLASSIFIED','type':type(exc).__name__}),flush=True);raise SystemExit(1) from None
        context=await browser.new_context(viewport={'width':1440,'height':1000},reduced_motion='reduce',service_workers='block')
        async def fence(route):
            u=urlsplit(route.request.url)
            if u.scheme in ('http','https') and (u.scheme,u.netloc)!=(urlsplit(base).scheme,urlsplit(base).netloc):
                blocked.append(u.hostname);await route.abort();return
            requests.append({'method':route.request.method,'path':u.path})
            assert route.request.method=='GET','S05_BROWSER_UNEXPECTED_WRITE'
            await route.continue_()
        await context.route('**/*',fence)
        await context.add_init_script('localStorage.setItem("sb-czsxymueizfqrbbgqqob-auth-token",'+json.dumps(json.dumps(cfg['session']))+');')
        page=await context.new_page();page.set_default_timeout(25000)
        path='/api/beni/office/notices/'+cfg['notice_id']
        async def check(reload=False):
            async with page.expect_response(lambda response:urlsplit(response.url).path==path and response.status==200) as reply:
                if reload:await page.reload(wait_until='domcontentloaded')
                else:await page.goto(base+'/app#/obavestenja/'+cfg['notice_id'],wait_until='domcontentloaded')
            response=await reply.value
            value=await response.json()
            assert value['result']['source_id']==cfg['source_id'] and value['result']['document']['id']==cfg['document_id']
            await page.get_by_text('Spremno za interni pregled',exact=True).wait_for()
            assert await page.locator('#bn-link').get_attribute('href')=='#/predmeti/'+cfg['matter_id']+'/prijem'
            assert not await page.locator('#bn-result img').count()
        phase='initial_read'
        try:
            await check();phase='reload_read';await check(True)
            phase='screenshots'
            await page.screenshot(path=str(output/'result-desktop.png'),full_page=False)
            await page.set_viewport_size({'width':390,'height':844});await page.screenshot(path=str(output/'result-390.png'),full_page=False)
            print('{"browser_ready_to_revoke":true}',flush=True)
            assert json.loads(sys.stdin.readline())=={'continue':True}
            phase='revocation'
            await page.locator('#bn-refresh').click()
            await page.get_by_text('Obaveštenje trenutno nije dostupno. Posao nije promenjen.',exact=True).wait_for()
            assert await page.locator('#bn-result').inner_text()==''
            assert not await page.locator('#bn-link').is_visible()
            print('{"revoked_observed":true}',flush=True)
            assert json.loads(sys.stdin.readline())=={'continue':True}
            phase='restored_read';await check(True)
            assert not blocked,'S05_BROWSER_EGRESS'
            proof={'outcome':'PASS','real_session':True,'actual_API_DB':True,'same_document_after_reload':True,
                'current_access_revoke_cleared':True,'positive_after_restore':True,'viewports':[1440,390],
                'physical_phone':False,'PWA':'NOT_CLAIMED','browser_version':browser.version,
                'client_uid':os.getuid(),'client_gid':os.getgid(),'service_workers':'blocked in this read test',
                'write_requests':sum(x['method']!='GET' for x in requests),'external_requests':len(blocked)}
            (output/'browser-proof.json').write_text(json.dumps(proof,indent=2)+'\n');print(json.dumps(proof),flush=True)
        except Exception as exc:
            await page.screenshot(path=str(output/'failure.png'),full_page=True)
            print(json.dumps({'browser_failure':type(exc).__name__,'phase':phase}),flush=True)
            raise
        finally:await browser.close()


if __name__=='__main__':asyncio.run(main())
