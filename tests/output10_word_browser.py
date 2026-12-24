"""Run with an existing Python Playwright installation; no install/network.

OUTPUT10_WORD_FILE: DOCX from the ASGI/OOXML gate. OUTPUT10_EVIDENCE: owned folder.
Optional OUTPUT10_LEGACY_SOURCE is the unmodified JS for the RED control.
HTTP/Auth/DB are explicit local doubles; this is not the real-services gate.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from email import policy
from email.parser import BytesParser
from urllib.request import urlopen, Request
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.output10_lab.source import fingerprint
OUT=Path(os.environ['OUTPUT10_EVIDENCE']);OUT.mkdir(exist_ok=True)
E=json.loads((ROOT/'tests/fixtures/output10/expected.json').read_text(encoding='utf-8'))

def main():
    source=fingerprint()
    child=subprocess.Popen(['node','frontend-v2-ng/tests/fixtures/output10-server.mjs'],cwd=ROOT,
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    browser=None
    try:
        line=child.stdout.readline()
        assert line, 'Local fixture did not report readiness'
        info=json.loads(line);base='http://127.0.0.1:'+str(info['port'])
        blocked=[];errors=[]
        with sync_playwright() as p:
            browser=p.chromium.launch()
            ctx=browser.new_context(viewport={'width':1440,'height':1000},accept_downloads=True,reduced_motion='reduce')
            def route(r):
                if r.request.url.startswith(base+'/') or r.request.url.startswith('blob:'):return r.continue_()
                blocked.append('external');r.abort()
            ctx.route('**/*',route)
            legacy=os.environ.get('OUTPUT10_LEGACY_SOURCE')
            if legacy:ctx.route('**/src/nacrt-predmeta.js',lambda r:r.fulfill(path=legacy,content_type='text/javascript'))
            if os.environ.get('OUTPUT10_MANUAL_ENTRY')!='1':
                ctx.add_init_script("""if(!sessionStorage.getItem('init')){sessionStorage.setItem('init','1');localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:'SYNTHETIC-OUTPUT10-X',refresh_token:'synthetic',expires_at:2000000000,user:{id:'kA'}}));}""")
            page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
            address=base+'/?rezim=live#/predmeti/'+info['matter']+'/nacrt/'+info['draft']
            try:
                if os.environ.get('OUTPUT10_MANUAL_ENTRY')=='1':
                    page.goto(base+'/api/output10-test/enter')
                    page.get_by_role('button',name='Uđi u sintetički predmet A',exact=True).click()
                    page.locator('#predmet-naslov').filter(has_text='SYNTHETIC OUTPUT A').wait_for()
                page.goto(address)
                page.locator('#nc-output-revision').wait_for(timeout=10000)
                assert page.locator('#nc-output-revision').input_value()=='2'
                page.locator('#nc-tekst').fill(E['text_revision_2']+'\nUNSAVED MUST NOT EXPORT')
                with page.expect_download() as event:
                    page.get_by_role('button',name='Preuzmi sačuvanu reviziju na memorandumu',exact=True).click()
                target=OUT/'browser-rev2.docx';event.value.save_as(target)
                expected=Path(os.environ['OUTPUT10_WORD_FILE']).read_bytes()
                assert target.read_bytes()==expected
                page.get_by_text('Preuzeta sačuvana revizija 2. Nacrt nije promenjen.',exact=True).wait_for()
                if os.environ.get('OUTPUT10_EML_FILE'):
                    page.locator('#nc-output-recipient').fill(E['recipient'])
                    page.locator('#nc-output-subject').fill(E['subject'])
                    page.locator('#nc-output-body').fill(E['mail_body'])
                    # An unconfirmed recipient must produce no preparation call.
                    page.get_by_role('button',name='Pripremi poruku (.eml)',exact=True).click()
                    page.get_by_text('Unesite i potvrdite primaoca, naslov i tekst poruke.',exact=True).wait_for()
                    page.locator('#nc-output-confirm-recipient').check()
                    with page.expect_download() as mail:
                        page.get_by_role('button',name='Pripremi poruku (.eml)',exact=True).click()
                    message_path=OUT/'browser-unsent.eml';mail.value.save_as(message_path)
                    assert message_path.read_bytes()==Path(os.environ['OUTPUT10_EML_FILE']).read_bytes()
                    message=BytesParser(policy=policy.default).parsebytes(message_path.read_bytes())
                    assert str(message['To'])==E['recipient'] and str(message['Subject'])==E['subject']
                    attachments=list(message.iter_attachments());assert len(attachments)==1
                    assert attachments[0].get_payload(decode=True)==expected
                    page.get_by_text('Preuzeta je neposlata .eml poruka. Preuzimanje ne pravi Gmail nacrt.',exact=True).wait_for()
                    if os.environ.get('OUTPUT10_TEST_DRAFT')=='1':
                        confirm=page.get_by_role('button',name='Potvrđujem ovaj testni nacrt',exact=True)
                        confirm.wait_for()
                        assert page.get_by_text('Primalac: '+E['recipient'],exact=True).count()==1
                        assert page.get_by_text('Naslov: '+E['subject'],exact=True).count()==1
                        assert page.locator('#nc-output-email pre').inner_text()==E['mail_body']
                        assert hashlib.sha256(expected).hexdigest() in page.locator('#nc-output-email').inner_text()
                        with urlopen(base+'/api/output10-test/observation') as response:initial=json.load(response)
                        assert initial['testCreates']==initial['testReads']==initial['sends']==0
                        confirm.click()
                        unknown=os.environ.get('OUTPUT10_TEST_DRAFT_UNKNOWN')=='1'
                        text='Ishod nacrta nije poznat.' if unknown else 'Testni nacrt je sačuvan i ponovo pročitan.'
                        page.get_by_text(text,exact=False).wait_for()
                        assert confirm.is_disabled()
                        page.screenshot(path=str(OUT/'test-draft-status.png'),full_page=True)
                    if os.environ.get('OUTPUT10_GMAIL_UI')=='1':
                        box=page.locator('[id^="nc-output-gmail-"]')
                        button=box.get_by_role('button')
                        button.wait_for()
                        assert E['recipient'] in box.inner_text() and E['subject'] in box.inner_text()
                        assert box.locator('pre').inner_text()==E['mail_body']
                        assert hashlib.sha256(expected).hexdigest() in box.inner_text()
                        with urlopen(base+'/api/output10-test/observation') as response:initial=json.load(response)
                        assert initial['gmailCreates']==initial['gmailReads']==initial['sends']==0
                        # Same synchronous click stack; disabled protection must hold.
                        button.evaluate('(el)=>{el.click();el.click();}')
                        gmail_unknown=os.environ.get('OUTPUT10_GMAIL_UNKNOWN')=='1'
                        gmail_pending=os.environ.get('OUTPUT10_GMAIL_PENDING')=='1'
                        if gmail_unknown:
                            box.get_by_text('Ishod Gmail pokušaja nije poznat.',exact=False).wait_for()
                            assert button.is_disabled()
                        elif gmail_pending:
                            button=box.get_by_role('button',name='Proveri već napravljeni Gmail nacrt',exact=True)
                            button.wait_for()
                            with urlopen(base+'/api/output10-test/observation') as response:pending=json.load(response)
                            assert pending['gmailCreates']==pending['gmailReads']==1
                            button.click()
                            box.get_by_text('Gmail nacrt je sačuvan i ponovo pročitan.',exact=False).wait_for()
                        else:
                            box.get_by_text('Gmail nacrt je sačuvan i ponovo pročitan.',exact=False).wait_for()
                        box.scroll_into_view_if_needed()
                        page.screenshot(path=str(OUT/'gmail-ui-desktop.png'),full_page=True)
                    page.screenshot(path=str(OUT/'eml-preview.png'),full_page=True)
                page.screenshot(path=str(OUT/'word-desktop.png'),full_page=True)
                page.reload();page.locator('#nc-output-revision').wait_for()
                assert page.locator('#nc-tekst').input_value()==E['text_revision_2']
                if os.environ.get('OUTPUT10_TEST_DRAFT')=='1':
                    page.get_by_text(text,exact=False).wait_for()
                    assert page.get_by_role('button',name='Potvrđujem ovaj testni nacrt',exact=True).is_disabled()
                page.set_viewport_size({'width':390,'height':844})
                page.keyboard.press('Escape')
                page.wait_for_function("getComputedStyle(document.querySelector('.sidenav')).visibility==='hidden'")
                page.locator('#nc-output-revision').scroll_into_view_if_needed()
                geometry=page.evaluate("""() => ({width:innerWidth,scrollX,
                  card:document.querySelector('#nc-saved-output').getBoundingClientRect().toJSON(),
                  shell:getComputedStyle(document.querySelector('.shell')).gridTemplateColumns,
                  view:document.documentElement.dataset})""")
                assert geometry['card']['left']>=0 and geometry['card']['right']<=geometry['width']
                page.screenshot(path=str(OUT/'word-mobile.png'),full_page=True)
                if os.environ.get('OUTPUT10_GMAIL_UI')=='1':
                    box=page.locator('[id^="nc-output-gmail-"]');box.scroll_into_view_if_needed()
                    assert box.get_by_role('button').is_disabled()
                    assert box.evaluate('(el)=>el.scrollWidth<=el.clientWidth'),'GMAIL_PREVIEW_MOBILE_CONTENT_CLIPPED'
                    page.screenshot(path=str(OUT/'gmail-ui-mobile.png'),full_page=True)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                page.goto(base+'/?rezim=live#/predmeti/'+info['other_matter']+'/nacrt/'+info['other_draft'])
                page.locator('#nc-output-revision').wait_for()
                assert page.locator('#nc-tekst').input_value()==E['draft_b_text']
                assert page.locator('#nc-output-revision').input_value()=='1'
                assert page.get_by_role('button',name='Potvrđujem ovaj testni nacrt',exact=True).count()==0
                assert page.locator('[id^="nc-output-gmail-"]').count()==0
                # Unavailability must not fall through to the autosaving legacy action.
                req=Request(base+'/api/output10-test/control',data=b'{"failed":true}',headers={'Content-Type':'application/json'})
                with urlopen(req) as response:assert response.status==200
                page.reload();page.get_by_text('Sačuvani izvoz nije dostupan.',exact=False).wait_for()
                assert page.locator('#nc-docx').is_hidden()
                assert not errors and not blocked
                with urlopen(base+'/api/output10-test/observation') as response:observed=json.load(response)
                assert observed['drafts_unchanged'] and observed['mutations']==0
                assert len(observed['prepares'])==len(observed['downloads'])==1
                assert observed['prepares'][0]['draft']==info['draft']
                if os.environ.get('OUTPUT10_EML_FILE'):
                    assert len(observed['emlPrepares'])==len(observed['emlDownloads'])==1
                if os.environ.get('OUTPUT10_TEST_DRAFT')=='1':
                    assert observed['testCreates']==1 and observed['testReads']==(0 if unknown else 1) and observed['sends']==0
                if os.environ.get('OUTPUT10_GMAIL_UI')=='1':
                    assert observed['gmailCreates']==1 and observed['gmailReads']==(0 if gmail_unknown else 2 if gmail_pending else 1)
                    assert observed['sends']==0
                result={'result':'PASS','boundary':'Chromium V2 with local HTTP/Auth/DB doubles; optional Gmail UI protocol DOUBLE, LIVE_GMAIL_NOT_RUN',
                        'source':source,'source_unchanged_during_run':fingerprint()==source,
                        'download_sha256':hashlib.sha256(expected).hexdigest(),'observed':observed,
                        'external_attempts':len(blocked),'page_errors':errors}
                assert result['source_unchanged_during_run'],'SOURCE_CHANGED_DURING_EXECUTION'
                (OUT/'browser.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
                print('PASS: saved rev2; exact DOCX bytes; 0 autosave; refresh; case B; mobile; unavailable fail-closed; 0 external attempts')
            except BaseException:
                page.screenshot(path=str(OUT/'FAIL.png'),full_page=True)
                raise
            finally:ctx.close();browser.close();browser=None
    finally:
        if browser:browser.close()
        child.terminate()
        try:child.communicate(timeout=10)
        except subprocess.TimeoutExpired:child.kill();child.communicate(timeout=5)

if __name__=='__main__':main()
