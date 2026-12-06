"""Actual V2 receipt -> existing N06 editor/diff, real session and backend."""
import asyncio,json,os,sys
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

async def main():
    cfg=json.loads(Path(sys.argv[1]).read_text());base=cfg['base'];output=Path(cfg['output']);output.mkdir(parents=True,exist_ok=True)
    root=Path(cfg['temp']);os.environ.update(HOME=str(root),TEMP=str(root),TMP=str(root),TMPDIR=str(root),XDG_CONFIG_HOME=str(root/'config'),XDG_CACHE_HOME=str(root/'cache'))
    outside=[];writes=[];phase='browser_start';page_errors=[]
    async with async_playwright() as p:
        browser=await p.chromium.launch(headless=True,args=['--disable-background-networking','--disable-component-update','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
        try:
            context=await browser.new_context(viewport={'width':1440,'height':1000},reduced_motion='reduce',service_workers='block')
            async def fence(route):
                target=urlsplit(route.request.url)
                if target.scheme in ('http','https') and target.netloc!=urlsplit(base).netloc:
                    outside.append(True);await route.abort();return
                if route.request.method!='GET':writes.append(True);await route.abort();return
                await route.continue_()
            await context.route('**/*',fence)
            await context.add_init_script('localStorage.setItem("sb-czsxymueizfqrbbgqqob-auth-token",'+json.dumps(json.dumps(cfg['session']))+');')
            page=await context.new_page();page.set_default_timeout(25000)
            page.on('pageerror',lambda _:page_errors.append(True))
            card='#pd-office-results [data-office-source="'+cfg['source_id']+'"]'
            phase='receipt_render'
            await page.goto(base+'/app#/predmeti/'+cfg['matter_id']+'/prijem',wait_until='domcontentloaded')
            await page.locator(card).wait_for();assert await page.locator(card).count()==1
            phase='saved_draft_link'
            await page.locator(card).get_by_role('link',name='Pregledaj sačuvani nacrt',exact=True).click()
            phase='editor'
            await page.locator('#nc-overa-lista button').filter(has_text='Otvori').first.click()
            await page.locator('#nc-instruction-text').wait_for()
            text=await page.locator('#nc-tekst').input_value()
            assert '20.000' in text and 'Advokatska napomena ostaje.' in text
            assert await page.locator('#nc-odobri').is_disabled()
            phase='diff'
            await page.locator('#nc-n06-poredjenje summary').click();await page.select_option('#nc-revision-choice','2')
            await page.wait_for_function('document.querySelector("#nc-n06-poredjenje pre").textContent.includes("18.000")')
            await page.locator('#nc-instruction').scroll_into_view_if_needed();await page.screenshot(path=str(output/'result-desktop.png'))
            await page.set_viewport_size({'width':390,'height':844});await page.locator('#nc-instruction').scroll_into_view_if_needed();await page.screenshot(path=str(output/'result-390.png'))
            phase='reload'
            await page.reload(wait_until='domcontentloaded');await page.locator('#nc-overa-lista button').filter(has_text='Otvori').first.click()
            await page.locator('#nc-instruction-text').wait_for();assert await page.locator('#nc-tekst').input_value()==text
            assert not outside and not writes and not page_errors
            proof={'outcome':'PASS','real_session':True,'real_API_DB':True,'receipt_link_editor_diff_reload':True,'new_writes':len(writes),'external_requests':len(outside),'viewports':[1440,390],'physical_phone':False,'browser_version':browser.version}
            (output/'browser-proof.json').write_text(json.dumps(proof,indent=2));print(json.dumps(proof),flush=True)
        except Exception as exc:
            if 'page' in locals():await page.screenshot(path=str(output/'failure.png'))
            print(json.dumps({'outcome':'FAIL','phase':phase,'type':type(exc).__name__,'page_error_count':len(page_errors)}),flush=True)
            raise
        finally:await browser.close()
if __name__=='__main__':asyncio.run(main())
