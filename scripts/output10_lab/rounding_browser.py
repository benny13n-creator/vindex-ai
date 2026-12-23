"""Real V2 rendering of independently observed PG amounts, local HTTP doubles.
Read-only: no financial action, model, real session or outside connection.
"""
import argparse,json,os,subprocess
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from scripts.output10_lab.source import ROOT,fingerprint

def run(manifest,output):
    from playwright.sync_api import sync_playwright
    data=json.loads(Path(manifest).read_text(encoding='utf-8'))
    assert data['status']=='PASS_MEASUREMENT_POLICY_REVIEW_REQUIRED' and data['source_unchanged']
    target=Path(output).resolve();assert not target.exists() and not target.is_relative_to(ROOT);target.mkdir(parents=True)
    expected=json.loads((ROOT/'tests/fixtures/output10/expected.json').read_text(encoding='utf-8'))
    source=fingerprint();rows=[]
    for case in data['cases']:
        for kind in ('ordinary','converted','recurring'):
            row=case[kind];rows.append({'id':row['id'],'predmet_id':expected['matter_a'],'broj_fakture':row['number'],
              'klijent_naziv':'SYNTHETIC '+case['case']+' '+kind,'iznos_bez_pdv':float(row['amounts'][0]),
              'pdv_iznos':float(row['amounts'][1]),'iznos_sa_pdv':float(row['amounts'][2]),'status':'nacrt',
              'is_proforma':False,'datum_dospeca':'2030-04-09'})
    # Existing general fixture requires a Word buffer even for a read-only
    # billing list. This inert buffer is never downloaded or called a DOCX.
    placeholder=target/'unused-server-buffer.fixture';placeholder.write_bytes(b'UNUSED READ_ONLY BILLING FIXTURE')
    env={k:v for k,v in os.environ.items() if not k.startswith('OUTPUT10_')};env['OUTPUT10_WORD_FILE']=str(placeholder)
    child=subprocess.Popen(['node','frontend-v2-ng/tests/fixtures/output10-server.mjs'],cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    result={'status':'FAIL','source':source,'pg_manifest':str(Path(manifest).resolve()),'boundary':'REAL_V2_INVOICE_LIST_ONLY_WITH_AUTH_HTTP_DB_DOUBLES; LIST_USES_PREVIOUS_REAL_PG_READBACK; OTHER_FIXTURE_PANELS_NOT_READBACK_QUALIFIED; NOT_REAL_SERVICE_ACCEPTANCE'}
    outside=[];writes=[]
    try:
        info=json.loads(child.stdout.readline());base='http://127.0.0.1:'+str(info['port'])
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True);ctx=browser.new_context(service_workers='block')
            try:
                def route(r):
                    path=urlsplit(r.request.url).path
                    if not r.request.url.startswith(base+'/'):outside.append(path);r.abort();return
                    if r.request.method not in ('GET','HEAD'):writes.append(path);r.abort();return
                    if path=='/billing/faktura':r.fulfill(json={'fakture':rows});return
                    if path.endswith('/izdavanje'):r.fulfill(json={'enabled':False});return
                    r.continue_()
                ctx.route('**/*',route)
                ctx.add_init_script("localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:'SYNTHETIC-OUTPUT10-X',refresh_token:'synthetic',expires_at:2000000000,user:{id:'kA'}}));")
                page=ctx.new_page();page.goto(base+'/?rezim=live#/predmeti/'+info['matter']+'/naplata')
                page.locator('#np-fakture .review').first.wait_for()
                assert page.locator('#np-fakture .review').count()==len(rows)==24
                for row in rows:
                    item=page.locator('#np-fakture .review').filter(has_text=row['klijent_naziv'])
                    value=format(Decimal(str(row['iznos_sa_pdv'])),',.2f').replace(',','X').replace('.',',').replace('X','.')
                    assert item.count()==1 and value in item.locator('.review__meta').inner_text(),'ROUNDING_V2_AMOUNT_MISMATCH'
                page.reload();page.locator('#np-fakture .review').first.wait_for()
                assert page.locator('#np-fakture .review').count()==24
                page.locator('#np-fakture .review').first.scroll_into_view_if_needed()
                page.screenshot(path=str(target/'rounding-v2.png'),full_page=True)
                page.locator('#np-fakture .review').filter(has_text='SYNTHETIC half_015 ordinary').screenshot(path=str(target/'ordinary-half.png'))
                page.locator('#np-fakture .review').filter(has_text='SYNTHETIC half_015 recurring').screenshot(path=str(target/'recurring-half.png'))
                assert not outside and not writes
                result.update(status='PASS_V2_DISPLAY_SCOPED',displayed_ids=[r['id'] for r in rows],rows=24,refresh=True,external_requests=0,business_writes=0)
            finally:browser.close()
    except BaseException as exc:result['failure']={'class':type(exc).__name__,'code':str(exc) if str(exc).startswith('ROUNDING_') else 'ROUNDING_BROWSER_FAILED'}
    finally:
        child.terminate()
        try:child.wait(timeout=8)
        except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)
        result['server_stopped']=child.poll() is not None;result['source_unchanged']=source==fingerprint()
        placeholder.unlink(missing_ok=True)
        if not result['source_unchanged']:result['status']='FAIL'
        (target/'manifest.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'status':result['status'],'manifest':str(target/'manifest.json'),'failure':result.get('failure')}))
    return 0 if result['status'].startswith('PASS_') else 1

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--manifest',required=True);p.add_argument('--output',required=True);a=p.parse_args();raise SystemExit(run(a.manifest,a.output))
