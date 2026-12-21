"""Actual V2, local HTTP/Auth/DB doubles. Native PG proof is separate, not implied."""
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.request import urlopen
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.output10_lab.source import fingerprint
E=json.loads((ROOT/'tests/fixtures/output10/expected.json').read_text(encoding='utf-8'))
OUT=Path(os.environ['OUTPUT10_EVIDENCE']);OUT.mkdir(exist_ok=True)

def main():
    source=fingerprint()
    child=subprocess.Popen(['node','frontend-v2-ng/tests/fixtures/output10-server.mjs'],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        line=child.stdout.readline();assert line,'OUTPUT10_FIXTURE_START'
        info=json.loads(line);base='http://127.0.0.1:'+str(info['port']);external=[];errors=[]
        with sync_playwright() as p:
            browser=p.chromium.launch();ctx=browser.new_context(viewport={'width':1440,'height':1000},accept_downloads=True,reduced_motion='reduce')
            try:
                def route(r):
                    if r.request.url.startswith(base+'/') or r.request.url.startswith('blob:'):return r.continue_()
                    external.append('blocked');r.abort()
                ctx.route('**/*',route)
                ctx.add_init_script("""if(!sessionStorage.getItem('init')){sessionStorage.setItem('init','1');localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:'SYNTHETIC-OUTPUT10-X',refresh_token:'synthetic',expires_at:2000000000,user:{id:'kA'}}));}""")
                page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
                def observe():
                    with urlopen(base+'/api/output10-test/observation') as r:return json.load(r)
                page.goto(base+'/?rezim=live#/predmeti/'+info['matter']+'/naplata')
                page.get_by_role('heading',name='Pregled i izričito odobrenje fakture',exact=True).wait_for()
                page.locator('#np-stavke input[data-stavka]').first.check()
                page.locator('#np-stavke input[data-stavka]').nth(1).check()
                page.get_by_label('Klijent za izdavanje',exact=True).select_option('00000000-0010-4000-8000-000000000501')
                page.get_by_label('PDV',exact=True).select_option('20')
                page.get_by_label('Datum fakture',exact=True).fill('2030-03-10')
                page.get_by_label('Datum dospeća',exact=True).fill('2030-04-09')
                page.get_by_label('Potvrđeni osnov i stopa PDV-a',exact=True).fill('SYNTHETIC FIXTURE ONLY, NOT TAX ADVICE')
                approve=page.get_by_role('button',name='Odobri prikazani obračun i izdaj fakturu',exact=True)
                assert approve.is_disabled() and not observe()['invoices']
                page.get_by_role('button',name='Pregledaj obračun',exact=True).click()
                page.get_by_text('Pregled je spreman. Faktura i broj još ne postoje.',exact=True).wait_for()
                before=observe();assert len(before['previews'])==1 and not before['invoices'] and not before['approvals']
                assert '2.400,90' in page.locator('#np-output10').inner_text()
                # Editing the note invalidates the approved preview, preserving text.
                page.locator('#np-napomena').fill('SYNTHETIC invoice note')
                assert approve.is_disabled()
                page.get_by_role('button',name='Pregledaj obračun',exact=True).click()
                page.get_by_text('Pregled je spreman. Faktura i broj još ne postoje.',exact=True).wait_for()
                approve.click()
                if os.environ.get('OUTPUT10_LOSE_INVOICE_REPLY')=='1':
                    page.get_by_text('Ishod izdavanja nije potvrđen.',exact=False).wait_for()
                    assert approve.is_disabled()
                else:
                    page.get_by_text('Faktura je sačuvana. Nije poslata i nije plaćena.',exact=True).wait_for()
                after=observe();assert len(after['invoices'])==len(after['approvals'])==1
                fid=after['invoices'][0]['id']
                assert after['approvals'][0]['napomena']=='SYNTHETIC invoice note'
                page.screenshot(path=str(OUT/'invoice-before-reload.png'),full_page=True)
                page.reload();pdf=page.get_by_role('button',name='Preuzmi PDF fakture',exact=True);pdf.wait_for()
                page.locator('#np-fakture .review').wait_for()
                assert page.locator('#np-fakture .review').count()==1
                assert page.locator('#np-fakture button').count()==0,'No payment or status action for this scoped invoice'
                assert len(observe()['invoices'])==len(observe()['approvals'])==1
                with page.expect_download() as event:pdf.click()
                event.value.save_as(OUT/'browser-invoice.pdf')
                with page.expect_download() as event:page.get_by_role('button',name='Preuzmi izveštaj fakture',exact=True).click()
                target=OUT/'browser-invoice.csv';event.value.save_as(target)
                report=target.read_text();assert E['matter_a'] in report and fid in report and '2400.90' in report and 'izdata' in report
                page.set_viewport_size({'width':390,'height':844});page.keyboard.press('Escape')
                page.wait_for_function("getComputedStyle(document.querySelector('.sidenav')).visibility==='hidden'")
                page.locator('#np-output10').scroll_into_view_if_needed();page.screenshot(path=str(OUT/'invoice-mobile.png'),full_page=True)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                page.goto(base+'/?rezim=live#/predmeti/'+info['other_matter']+'/naplata')
                page.get_by_role('heading',name='Pregled i izričito odobrenje fakture',exact=True).wait_for()
                assert page.get_by_role('button',name='Preuzmi PDF fakture',exact=True).count()==0
                assert not external and not errors
                assert fingerprint()==source,'SOURCE_CHANGED_DURING_EXECUTION'
                (OUT/'invoice-browser.json').write_text(json.dumps({'result':'PASS','boundary':'V2 with HTTP/Auth/DB doubles',
                  'source':source,'source_unchanged_during_run':True,'lost_reply':os.environ.get('OUTPUT10_LOSE_INVOICE_REPLY')=='1','before':before,'after':after,'external_attempts':len(external),'errors':errors},indent=2))
                print('PASS V2: preview 0 invoices; explicit approval 1; note invalidates preview; refresh same ID; PDF/report; B isolated; mobile; 0 external attempts')
            except BaseException:
                if 'page' in locals():page.screenshot(path=str(OUT/'invoice-FAIL.png'),full_page=True)
                raise
            finally:ctx.close();browser.close()
    finally:
        child.terminate()
        try:child.communicate(timeout=10)
        except subprocess.TimeoutExpired:child.kill();child.communicate(timeout=5)

if __name__=='__main__':main()
