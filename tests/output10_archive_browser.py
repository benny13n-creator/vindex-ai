"""Actual V2 download and independent ZIP inspection; HTTP/Auth/DB doubles."""
import hashlib,json,os,subprocess,sys
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.output10_lab.source import fingerprint
E=json.loads((ROOT/'tests/fixtures/output10/expected.json').read_text(encoding='utf-8'))

def main():
    source=fingerprint();out=Path(os.environ['OUTPUT10_EVIDENCE']);out.mkdir(exist_ok=True)
    with ZipFile(os.environ['OUTPUT10_ARCHIVE_FILE']) as z:
        scope=json.loads(z.read('manifest.json'))
        assert scope.get('complete') is True and scope.get('scope')=='complete_authorized_case_v2'
    os.environ['OUTPUT10_COMPLETE_ARCHIVE']='0' if os.environ.get('OUTPUT10_UNQUALIFIED_CONTEXT')=='1' else '1'
    child=subprocess.Popen(['node','frontend-v2-ng/tests/fixtures/output10-server.mjs'],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        line=child.stdout.readline();assert line,'FIXTURE_READY';info=json.loads(line)
        base='http://127.0.0.1:'+str(info['port']);errors=[];external=[];downloads=[]
        with sync_playwright() as p:
            browser=p.chromium.launch();ctx=browser.new_context(viewport={'width':1440,'height':1000},accept_downloads=True,reduced_motion='reduce')
            try:
                def route(r):
                    if r.request.url.startswith(base+'/') or r.request.url.startswith('blob:'):return r.continue_()
                    external.append('blocked');r.abort()
                ctx.route('**/*',route)
                ctx.add_init_script("""if(!sessionStorage.getItem('init')){sessionStorage.setItem('init','1');localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:'SYNTHETIC-OUTPUT10-X',refresh_token:'synthetic',expires_at:2000000000,user:{id:'kA'}}));}""")
                page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.on('download',lambda d:downloads.append(d))
                page.goto(base+'/?rezim=live#/predmeti/'+E['matter_a'])
                if os.environ.get('OUTPUT10_UNQUALIFIED_CONTEXT')=='1':
                    page.get_by_text('Potpun izvoz nije dostupan. Originali i pregled spisa moraju biti potvrđeni.',exact=True).wait_for()
                    assert page.get_by_role('button',name='Preuzmi spis sa originalima',exact=True).count()==0
                    assert downloads==[] and external==[] and errors==[]
                    with urlopen(base+'/api/output10-test/observation') as response:observed=json.load(response)
                    assert observed['archiveRequests']==0
                    page.screenshot(path=str(out/'unqualified-context.png'),full_page=True)
                    (out/'archive-browser.json').write_text(json.dumps({'status':'PASS','source':source,'boundary':'V2_HTTP_AUTH_DB_DOUBLES','unqualified_context':True,'archive_requests':0}))
                    print('PASS unqualified context: no complete export button or download');return
                button=page.get_by_role('button',name='Preuzmi spis sa originalima',exact=True);button.wait_for()
                page.get_by_text('Proveren je dozvoljeni obuhvat ovog spisa:',exact=False).wait_for()
                if os.environ.get('OUTPUT10_CORRUPT_ARCHIVE')=='1' or os.environ.get('OUTPUT10_TRUNCATE_ARCHIVE')=='1' or os.environ.get('OUTPUT10_CORRUPT_LENGTH')=='1':
                    button.click()
                    expected='Izvoz nije dovršen. Osvežite predmet i proverite dostupnost originala. Nema potvrde potpunog izvoza.' if os.environ.get('OUTPUT10_TRUNCATE_ARCHIVE')=='1' else 'Arhiva nije primljena cela ili integritet nije potvrđen. Fajl nije preuzet.'
                    page.get_by_text(expected,exact=True).wait_for()
                    assert not downloads
                else:
                    with page.expect_download() as event:button.click()
                    file=out/'browser-case-a.zip';event.value.save_as(file)
                    assert file.read_bytes()==Path(os.environ['OUTPUT10_ARCHIVE_FILE']).read_bytes()
                    with ZipFile(file) as z:
                        manifest=json.loads(z.read('manifest.json'));assert manifest['matter_id']==E['matter_a']
                        expected=list(E['originals'])
                        if os.environ.get('OUTPUT10_LINKED_ARCHIVE')=='1':
                            linked=json.loads((ROOT/'tests/fixtures/output10/linked_originals_expected.json').read_text(encoding='utf-8'))
                            expected+=[{'id':linked[kind+'_id'],**linked[kind]} for kind in ('vault','portal')]
                        assert {x['id'] for x in manifest['originals']}=={x['id'] for x in expected}
                        assert len(manifest['originals'])==len(expected)
                        for got,want in zip(sorted(manifest['originals'],key=lambda x:x['id']),sorted(expected,key=lambda x:x['id'])):
                            assert hashlib.sha256(z.read(got['path'])).hexdigest()==want['sha256']
                            assert z.read(got['path'])==(ROOT/'tests/fixtures/output10'/want['file']).read_bytes()
                        target=out/'unpacked';target.mkdir(exist_ok=True)
                        assert all(not Path(n).is_absolute() and '..' not in n.split('/') for n in z.namelist())
                        z.extractall(target)
                    page.reload();button.wait_for()
                page.locator('#spis-output10').scroll_into_view_if_needed();page.screenshot(path=str(out/'archive-desktop.png'),full_page=True)
                page.set_viewport_size({'width':390,'height':844});page.keyboard.press('Escape')
                page.wait_for_function("getComputedStyle(document.querySelector('.sidenav')).visibility==='hidden'")
                page.locator('#spis-output10').scroll_into_view_if_needed();page.screenshot(path=str(out/'archive-mobile.png'),full_page=True)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                page.goto(base+'/?rezim=live#/predmeti/'+E['matter_b'])
                page.get_by_text('Potpun izvoz nije dostupan. Originali i pregled spisa moraju biti potvrđeni.',exact=True).wait_for()
                assert page.get_by_role('button',name='Preuzmi spis sa originalima',exact=True).count()==0
                with urlopen(base+'/api/output10-test/observation') as r:observation=json.load(r)
                assert observation['archiveRequests']==1 and observation['drafts_unchanged'] and observation['mutations']==0
                assert not external and not errors and fingerprint()==source
                (out/'archive-browser.json').write_text(json.dumps({'status':'PASS','source':source,'boundary':'V2_HTTP_AUTH_DB_DOUBLES',
                  'corrupt_header':os.environ.get('OUTPUT10_CORRUPT_ARCHIVE')=='1','truncated_http':os.environ.get('OUTPUT10_TRUNCATE_ARCHIVE')=='1',
                  'gzip':os.environ.get('OUTPUT10_GZIP_ARCHIVE')=='1','corrupt_unencoded_length':os.environ.get('OUTPUT10_CORRUPT_LENGTH')=='1',
                  'downloads':len(downloads),'observation':observation,'external_attempts':len(external)},indent=2),encoding='utf-8')
                print('PASS archive V2: '+('incomplete/corrupt response blocked, zero downloads' if os.environ.get('OUTPUT10_CORRUPT_ARCHIVE')=='1' or os.environ.get('OUTPUT10_TRUNCATE_ARCHIVE')=='1' else 'exact original bytes, independent extraction, refresh')+'; B fail-closed, desktop/mobile, zero external attempts')
            except BaseException:
                if 'page' in locals():page.screenshot(path=str(out/'archive-FAIL.png'),full_page=True)
                raise
            finally:ctx.close();browser.close()
    finally:
        child.terminate()
        try:child.communicate(timeout=10)
        except subprocess.TimeoutExpired:child.kill();child.communicate(timeout=5)

if __name__=='__main__':main()
