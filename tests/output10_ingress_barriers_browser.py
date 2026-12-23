"""Controlled Chromium barriers for the actual service_ingress helpers.

HTTP/Auth/DB/OCR are named local doubles. No sleeps, service PASS or provider use.
"""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys

from playwright.async_api import async_playwright, TimeoutError as BrowserTimeout

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.output10_lab.service_ingress import confirm_field,review_then_attach,CONFIRMED_FIELD
from scripts.output10_lab.source import fingerprint

async def scenario(browser,name,out):
    child=subprocess.Popen(['node','--input-type=module','-e',
        "import {start} from './frontend-v2-ng/tests/fixtures/night01-intake.mjs';"
        "const f=await start();console.log(JSON.stringify({port:f.port,matter:f.matters[0].id}));"
        "process.on('SIGTERM',async()=>{await f.zatvori();process.exit(0);});"],
        cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    context=None;pending=None
    release=asyncio.Event();arrived=asyncio.Event();counted=asyncio.Event();calls={'review':0,'finalize':0,'correct':0}
    proof={'scenario':name,'status':'FAIL','calls':calls}
    try:
        info=json.loads(child.stdout.readline());base='http://127.0.0.1:'+str(info['port'])
        context=await browser.new_context(viewport={'width':1440,'height':1000})
        blocked=[]
        async def local(route):
            if route.request.url.startswith(base+'/'):return await route.continue_()
            blocked.append('EXTERNAL_BLOCKED');await route.abort()
        await context.route('**/*',local)
        async def intake(route):
            request=route.request;path=request.url.split(base)[1]
            if path.endswith('/correct'):
                calls['correct']+=1
                if 'confirmation' in name:
                    arrived.set();await asyncio.wait_for(release.wait(),10)
                return await route.continue_()
            if path.endswith('/review/resolve'):calls['review']+=1
            if path.endswith('/finalize'):calls['finalize']+=1
            if '/jobs/' in path and request.method=='GET':
                response=await route.fetch();body=await response.json()
                body['job']['predmet_id']=info['matter'] if calls['finalize'] else None
                body['job']['prikacivanje']='PRIKACENO' if calls['finalize'] else 'NIJE_PRIKACENO'
                if 'control' in name and not arrived.is_set():
                    arrived.set();await asyncio.wait_for(release.wait(),10)
                return await route.fulfill(response=response,json=body)
            return await route.continue_()
        await context.route('**/api/smart-intake/**',intake)
        await context.add_init_script("""if(!sessionStorage.getItem('init')){
            sessionStorage.setItem('init','1');
            localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',
            JSON.stringify({access_token:'night01-local-synthetic-only',refresh_token:'synthetic',
            expires_at:2000000000,user:{id:'syntheticA'}}));}""")
        page=await context.new_page()
        await page.goto(base+'/?rezim=live#/predmeti/'+info['matter']+'/prijem')
        await page.set_input_files('#pd-fajlovi',{'name':name+'.txt','mimeType':'text/plain','buffer':b'SYNTHETIC BARRIER SOURCE'})
        await page.locator('#pd-otpremi').click()
        if 'confirmation' in name:
            field=page.locator('.intake__value[data-polje=case_number]')
            await field.locator('input').wait_for()
            original=await field.locator('input').input_value()
            assert original=='P 999/26'
            legacy="([k,v])=>{const e=document.querySelector('[data-polje=\"'+k+'\"]');return e&&e.textContent.includes(v)&&e.textContent.includes('potvrđeno');}"
            assert await page.evaluate(legacy,['case_number',original]) is True
            assert await page.evaluate(CONFIRMED_FIELD,['case_number',original]) is False
            async def old():
                await field.locator('input').fill(original)
                await field.get_by_role('button',name='Ispravi / potvrdi polje',exact=True).click()
                await page.wait_for_function(legacy,arg=['case_number',original])
            pending=asyncio.create_task(old() if name.startswith('old') else confirm_field(page,'case_number',original))
            await asyncio.wait_for(arrived.wait(),5)
            if name.startswith('old'):
                await asyncio.wait_for(pending,5)
                assert not release.is_set()
                assert await page.evaluate(CONFIRMED_FIELD,['case_number',original]) is False
                proof['red']='OLD_PREDICATE_RETURNED_BEFORE_CONFIRMATION_ACK'
                await page.screenshot(path=str(out/(name+'.png')),full_page=True)
            else:
                assert not pending.done(),'CONFIRMATION_RETURNED_BEFORE_ACK'
                release.set()
                saved=await asyncio.wait_for(pending,8)
                assert saved['corrected_value']==original
                assert await page.evaluate(CONFIRMED_FIELD,['case_number',original]) is True
                proof.update(unchanged_ocr_value=original,positive_marker=True)
            release.set()
        else:
            await asyncio.wait_for(arrived.wait(),5)
            review=page.get_by_role('button',name='Potvrđujem pregled',exact=True)
            assert await review.count()==0
            async def old():
                present=await review.count();counted.set()
                if present:await review.click()
                await page.get_by_role('button',name='Prikači ovom predmetu',exact=True).click(timeout=1500)
            pending=asyncio.create_task(old() if name.startswith('old') else review_then_attach(page,'awaiting_review'))
            if name.startswith('old'):
                # Execute its single count before revealing the queued job read.
                await asyncio.wait_for(counted.wait(),5)
                release.set()
                await review.wait_for()
                try:await pending
                except BrowserTimeout:proof['red']='OLD_SINGLE_COUNT_SKIPPED_LATE_REVIEW_CONTROL'
                else:raise AssertionError('OLD_FLOW_DID_NOT_REPRODUCE')
                assert calls['review']==calls['finalize']==0
            else:
                assert not pending.done()
                release.set()
                await asyncio.wait_for(pending,8)
                assert calls['review']==calls['finalize']==1
                proof['late_review_then_attachment']=True
        assert not blocked
        await page.screenshot(path=str(out/(name+'-final.png')),full_page=True)
        proof.update(status='EXPECTED_RED' if name.startswith('old') else 'PASS',external_attempts=0)
    except BaseException as exc:
        proof['failure']=type(exc).__name__
        if context:await page.screenshot(path=str(out/(name+'-FAIL.png')),full_page=True)
        raise
    finally:
        release.set()
        if pending and not pending.done():
            pending.cancel()
            await asyncio.gather(pending,return_exceptions=True)
        if context:await context.close()
        child.terminate()
        try:child.communicate(timeout=8)
        except subprocess.TimeoutExpired:child.kill();child.communicate(timeout=5)
        proof['fixture_stopped']=child.poll() is not None
        (out/(name+'.json')).write_text(json.dumps(proof,indent=2)+'\n',encoding='utf-8')
    return proof

async def main():
    out=Path(os.environ['OUTPUT10_EVIDENCE']);out.mkdir(parents=True,exist_ok=True)
    proof={'status':'FAIL','source':fingerprint(),'boundary':'REAL_CHROMIUM_WITH_HTTP_AUTH_DB_OCR_DOUBLES','scenarios':[]}
    try:
        async with async_playwright() as pw:
            browser=await pw.chromium.launch()
            try:
                for name in ('old-confirmation','new-confirmation','old-control','new-control'):
                    proof['scenarios'].append(await scenario(browser,name,out))
            finally:await browser.close();proof['chromium_closed']=True
        proof['status']='PASS_RED_GREEN_BARRIERS'
    finally:(out/'result.json').write_text(json.dumps(proof,indent=2)+'\n',encoding='utf-8')
    print('PASS: false substring and late-control RED; acknowledged unchanged field and actual review/attach GREEN; local doubles.')
if __name__=='__main__':asyncio.run(main())

