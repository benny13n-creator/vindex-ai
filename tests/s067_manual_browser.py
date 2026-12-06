"""Verify the exact local handoff Benny will use, then restore revision1."""
import argparse,asyncio,json
from pathlib import Path
from playwright.async_api import async_playwright,expect
PID='00000000-0000-4000-8000-000000000701'
A='00000000-0000-4000-8000-000000000611'
B='00000000-0000-4000-8000-000000000612'

async def run(base,out,keep_state=False):
    out.mkdir(parents=True,exist_ok=True);external=[];errors=[]
    async with async_playwright() as p:
        browser=await p.chromium.launch()
        context=await browser.new_context(viewport={'width':1440,'height':1000},reduced_motion='reduce',service_workers='block')
        async def fence(route):
            if route.request.url.startswith(base+'/'):return await route.continue_()
            external.append(True);await route.abort()
        await context.route('**/*',fence)
        page=await context.new_page();page.set_default_timeout(10000);page.on('pageerror',lambda error:errors.append(str(error)))
        try:
            assert (await context.request.post(base+'/__s067/reset')).status==200
            await page.goto(base+'/__s067');await page.locator('#session').click()
            await page.get_by_role('link',name='Nacrt A (stariji)',exact=True).click()
            await page.locator('#nc-instruction-text').wait_for()
            original=await page.locator('#nc-tekst').input_value();assert 'PRIJEM A' in original and '18.000' in original
            await page.goto(base+'/app#/predmeti/'+PID+'/nacrt/'+B)
            await expect(page.locator('#nc-tekst')).to_have_value(__import__('re').compile('PRIJEM B'))
            await page.reload();await expect(page.locator('#nc-tekst')).to_have_value(__import__('re').compile('PRIJEM B'))
            await page.goto(base+'/app#/predmeti/'+PID+'/nacrt/'+A);await page.locator('#nc-instruction-text').wait_for()
            await page.locator('#nc-tekst').fill(original+'\nAdvokatska napomena ostaje.')
            await page.locator('#nc-sacuvaj').click()
            await expect(page.locator('#nc-otvoren-stanje')).to_contain_text('sačuvan')
            await page.locator('#nc-instruction-text').fill('Ispravi iznos na 20.000 dinara. Sačuvaj napomenu.')
            await page.get_by_role('button',name='Pripremi izmenu po instrukciji',exact=True).click()
            await expect(page.locator('#nc-tekst')).to_have_value(original.replace('18.000','20.000')+'\nAdvokatska napomena ostaje.')
            await page.locator('#nc-n06-poredjenje summary').click();await page.select_option('#nc-revision-choice','2')
            await expect(page.locator('#nc-n06-poredjenje pre')).to_contain_text('18.000')
            await expect(page.locator('#nc-n06-poredjenje pre')).to_contain_text('20.000')
            await page.screenshot(path=str(out/'manual-S06-desktop.png'),full_page=True)
            await page.set_viewport_size({'width':390,'height':844});await page.screenshot(path=str(out/'manual-S06-390.png'),full_page=True)
            await page.reload();await expect(page.locator('#nc-tekst')).to_have_value(__import__('re').compile('20.000'))
            await page.set_viewport_size({'width':1440,'height':1000});await page.goto(base+'/app#/danas')
            row=page.locator('.review[data-rok="00000000-0000-4000-8000-000000000702"]')
            await row.get_by_role('button',name='Potvrdi rok:',exact=False).click()
            await expect(page.locator('#da-poruka')).to_contain_text('je potvrđen')
            assert (await context.request.post(base+'/__s07/change',data={'mode':'text'})).status==200
            await page.reload();await expect(page.locator('#da-obaveze')).to_contain_text('Potvrda je sačuvana, ali aktuelni izvor')
            state=await (await context.request.get(base+'/__s07/state')).json()
            assert state['decision']=='CONFIRMED' and not any(state['external_allowed'].values())
            await page.screenshot(path=str(out/'manual-S07-stale.png'),full_page=True)
            # Preserve the already-saved A rev3 and B rev1 while the exact
            # document-table outage that previously blocked the matter is active.
            assert (await context.request.post(base+'/__s07/change',data={'mode':'unavailable'})).status==200
            for sid,expected_text,revision in ((A,original.replace('18.000','20.000')+'\nAdvokatska napomena ostaje.',3),
                                               (B,'PRIJEM B — noviji nacrt\nPoštovani, iznos je 18.000 dinara. Dokument nije poslat.',1)):
                await page.goto(base+'/app#/predmeti/'+PID+'/nacrt/'+sid)
                await expect(page.locator('#nc-tekst')).to_have_value(expected_text)
                await expect(page.locator('#predmet-izvori-upozorenje')).to_contain_text('Sačuvani nacrti ostaju dostupni')
                await expect(page.locator('#nc-otvoren-stanje')).to_contain_text('Ova verzija je sačuvana za pregled')
                assert await page.locator('#nc-tekst').evaluate('(e)=>e.readOnly')
                assert await page.locator('#nc-sacuvaj').is_disabled()
                assert await page.get_by_role('button',name='Pripremi izmenu po instrukciji',exact=True).is_disabled()
                await page.reload();await expect(page.locator('#nc-tekst')).to_have_value(expected_text)
                saved=await (await context.request.get(base+'/api/staging/'+sid,headers={'Authorization':'Bearer tok-A'})).json()
                assert saved['id']==sid and saved['rev']==revision and saved['tekst']==expected_text
                await page.screenshot(path=str(out/('outage-'+str(revision)+'-'+sid[-3:]+'.png')),full_page=True)
            await page.get_by_role('link',name='Dokumenti ?',exact=True).click()
            await expect(page.locator('#dok-prazno')).to_contain_text('Dokumenti trenutno nisu dostupni')
            assert 'Predmet nema dokumenata' not in await page.locator('#dok-prazno').inner_text()
            assert not external and not errors
            proof={'outcome':'PASS','actual_V2_API':True,'auth':'DOUBLE','database':'MEMORY_DOUBLE','model':'CONTROLLED_DOUBLE',
                'draft_A_B_and_reload':True,'outage_saved_A_rev3_B_rev1_readable_with_warning':True,'outage_has_no_false_empty_document_claim':True,'outage_new_processing_disabled':True,'manual_note_instruction_rev3_diff':True,'source_change_history_preserved':True,
                'external_browser_requests':len(external),'real_provider_calls':0,'first_Office_prepare':'NOT_RUN','physical_phone':False}
            (out/'manual-browser-proof.json').write_text(json.dumps(proof,indent=2),encoding='utf-8');print(json.dumps(proof))
        except Exception:
            await page.screenshot(path=str(out/'manual-failure.png'),full_page=True)
            raise
        finally:
            if not keep_state:await context.request.post(base+'/__s067/reset')
            await context.close();await browser.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--base',default='http://127.0.0.1:61739');parser.add_argument('--evidence',required=True);parser.add_argument('--keep-state',action='store_true');args=parser.parse_args()
    assert args.base.startswith('http://127.0.0.1:')
    asyncio.run(run(args.base,Path(args.evidence),args.keep_state))
