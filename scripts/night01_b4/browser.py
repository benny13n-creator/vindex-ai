"""Actual V2/GoTrue/normal API scenario; no route fulfil or session injection."""
import asyncio,hashlib,json,re,time,traceback
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4
from scripts.night01_b4.contract import require
CONTROL=Path('/lab/control');OUTPUT=CONTROL/'b4-evidence';BASE='http://app:8000'

async def control(action):
    nonce=uuid4().hex;reply=CONTROL/'b4-response.json';reply.unlink(missing_ok=True)
    pending=CONTROL/'b4-request.pending';pending.write_text(json.dumps({'action':action,'nonce':nonce}));pending.replace(CONTROL/'b4-request.json')
    end=time.monotonic()+100
    while time.monotonic()<end:
        if reply.exists():
            d=json.loads(reply.read_text());require(d.get('ok') and d.get('nonce')==nonce,'B4_CONTROL_NOT_CONFIRMED');return d
        await asyncio.sleep(.1)
    raise ValueError('B4_CONTROL_TIMEOUT')

async def run():
    from playwright.async_api import async_playwright
    OUTPUT.mkdir(exist_ok=True);cfg=json.loads((CONTROL/'b4-private.json').read_text());expected=cfg['expected'];source=json.loads((CONTROL/'b4-source.json').read_text())
    proof={'status':'FAIL','source':source,'steps':{},'external_browser_requests':0,'owner':cfg['actors'][0]['id'],'matter':cfg['matter'],'jobs':{}};phase='LOGIN';page=None
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(channel='chromium',headless=True,args=['--no-sandbox','--unsafely-treat-insecure-origin-as-secure=http://app:8000,http://api-gw:8000']);ctx=await browser.new_context(service_workers='block',accept_downloads=True)
        async def network(route):
            u=urlsplit(route.request.url)
            if (u.scheme,u.hostname,u.port) not in [('http','app',8000),('http','api-gw',8000)]:
                proof['external_browser_requests']+=1;await route.abort();return
            await route.continue_()
        await ctx.route('**/*',network);page=await ctx.new_page();page.set_default_timeout(45000)
        def is_response(r,method,path):return r.request.method==method and urlsplit(r.url).path==path
        async def login(actor):
            await page.goto(BASE+'/__b4/login');require(await page.evaluate('()=>window.isSecureContext && !!window.crypto.subtle'),'B4_WEBCRYPTO_CONTEXT_REQUIRED');await page.locator('#email').fill(actor['email']);await page.locator('#password').fill(actor['password'])
            async with page.expect_response(lambda r:is_response(r,'POST','/auth/v1/token')) as future:await page.get_by_role('button',name='Prijavi se preko GoTrue-a').click()
            r=await future.value;require(r.status==200,'B4_GOTRUE_LOGIN_FAILED');session=await r.json();require(session['user']['id']==actor['id'],'B4_GOTRUE_OWNER_MISMATCH')
            await page.get_by_text('GoTrue prijava potvrđena',exact=True).wait_for();return session
        async def open_intake():
            await page.goto(BASE+'/app#/predmeti/'+cfg['matter']+'/prijem');await page.locator('#pd-forma').wait_for()
        try:
            version=await page.request.get(BASE+'/api/version');v=await version.json();require(v.get('identity_proven') and v.get('commit')==source['execution_sha'],'B4_LIVE_BUILD_MISMATCH')
            session=await login(cfg['actors'][0]);proof['steps']['login']='PASS'
            # Authenticated browser role must not call the service-role writer directly.
            cfg_public=await(await page.request.get(BASE+'/__b4/config')).json()
            denied_before=(await control('snapshot'))['state']
            forbidden=await page.request.post('http://api-gw:8000/rest/v1/rpc/apply_intake_fields',
                headers={'apikey':cfg_public['anon'],'Authorization':'Bearer '+session['access_token']},
                data={'p_actor':cfg['actors'][0]['id'],'p_job':str(uuid4()),'p_expected':None,'p_confirmed':None,'p_replace':[]})
            require(forbidden.status==403 and (await forbidden.json()).get('code')=='42501','B4_UNPRIVILEGED_RPC_NOT_DENIED')
            denied_after=(await control('snapshot'))['state']
            require(denied_before==denied_after,'B4_UNPRIVILEGED_RPC_CHANGED_STATE')
            proof['steps']['rpc_role_denial']='PASS'

            async def get(path):
                r=await page.request.get(BASE+path,headers={'Authorization':'Bearer '+session['access_token']});require(r.status==200,'B4_API_READ_FAILED');return await r.json()
            async def upload(name):
                await open_intake();await page.locator('#pd-ocr-policy').wait_for();await page.locator('#pd-ocr-language').select_option('eng');await page.locator('#pd-fajlovi').set_input_files('tests/night01_b4/'+name)
                async with page.expect_response(lambda r:is_response(r,'POST','/api/smart-intake/documents')) as f:await page.locator('#pd-otpremi').click()
                r=await f.value;require(r.status==202,'B4_UPLOAD_HTTP_FAILED');item=(await r.json())['rezultati'][0];require(item.get('ok') is True,'B4_UPLOAD_NOT_DURABLE');return item['job_id']
            async def job_terminal(job):
                # Read-only status waiting, never another business submission.
                end=time.monotonic()+140
                while time.monotonic()<end:
                    j=await get('/api/smart-intake/jobs/'+job)
                    if j['job']['status'] in ['awaiting_review','completed','failed']:return j
                    await asyncio.sleep(.5)
                raise ValueError('B4_WORKER_TIMEOUT')
            phase='FIELDS';job=await upload('fields.pdf');j=await job_terminal(job);proof['jobs']['fields.pdf']=job
            require(j['job']['status']!='failed' and j.get('dokument'),'B4_FIELDS_PROCESSING_FAILED')
            proof['scan']={'kind':'raster_pdf','ocr_used':j['dokument']['ocr_koriscen'],'language':j['dokument']['poreklo']['ocr_language'],'review_reason':j.get('potrebna_provera')}
            require(proof['scan']['ocr_used'] is True and proof['scan']['language']=='eng','B4_POSITIVE_SCAN_NOT_READ')
            row=page.locator('.intake__value[data-polje=court]');await row.locator('input').wait_for()
            await row.get_by_role('button',name='Prikaži stranu 2 originala',exact=True).click()
            await page.locator('img[data-original-page="2"]').wait_for()
            await page.wait_for_function("""()=>{const e=document.querySelector('img[data-original-page=\"2\"]');return e&&e.complete&&e.naturalWidth>0}""")
            await page.screenshot(path=OUTPUT/'source-page.png',full_page=True);proof['steps']['source_page']='PASS'
            values={'case_number':'P 123/26','plaintiff':'Ana Test','defendant':'Bora Test','court':'Osnovni sud u Beogradu','amount':'18.000,50 dinara'}
            for k,value in values.items():
                e=page.locator('.intake__value[data-polje='+k+']');await e.locator('input').fill(value);await e.get_by_role('button',name='Ispravi / potvrdi polje',exact=True).click()
                await page.wait_for_function("""([k,v])=>{const e=document.querySelector(`[data-polje="${k}"]`);return e&&e.textContent.includes(v)&&e.textContent.includes("potvrđeno");}""",arg=[k,value])
            resolve=page.get_by_role('button',name='Potvrđujem pregled',exact=True)
            if await resolve.count():await resolve.click()
            await page.get_by_role('button',name='Prikači ovom predmetu',exact=True).click()
            await page.get_by_role('button',name='Pregledaj upis potvrđenih polja',exact=True).click()
            for f in ['Broj predmeta','Tužilac','Tuženi','Sud / organ','Vrednost spora']:await page.get_by_label('Upiši '+f,exact=True).check()
            save=page.get_by_role('button',name='Sačuvaj izabrana polja u predmet',exact=True)
            await save.click();await page.get_by_text('Postojeći podatak se razlikuje.',exact=False).wait_for()
            before=(await control('snapshot'))['state'];require(before['field_decisions']==0 and before['fields']['tuzilac']=='MANUAL ORIGINAL','B4_CONFLICT_OVERWROTE_FIELD');proof['steps']['conflict']='PASS'
            await page.get_by_label('Dozvoljavam zamenu: Tužilac',exact=False).check();await save.click();await page.get_by_text('Potvrđena polja su sačuvana.',exact=False).wait_for()
            first=(await control('snapshot'))['state'];require(first['field_decisions']==1 and first['fields']==expected['fields'],'B4_FIRST_CANONICAL_SAVE_FAILED')
            proof['decision_id']=first['decisions'][0]['id'];proof['job_id']=job;proof['steps']['fields']='PASS'
            await save.click();await page.get_by_text('Ova potvrda je ranije zabeležena.',exact=False).wait_for()
            repeat=(await control('snapshot'))['state'];require(repeat['decisions']==first['decisions'] and repeat['fields']==first['fields'],'B4_REPLAY_DUPLICATED_OR_CHANGED_RESULT');proof['steps']['replay']='PASS'
            raw=await page.request.get(BASE+'/api/smart-intake/jobs/'+job+'/original',headers={'Authorization':'Bearer '+session['access_token']});require(raw.status==200,'B4_ORIGINAL_NOT_READABLE')
            require(hashlib.sha256(await raw.body()).hexdigest()==next(x['sha256'] for x in expected['files'] if x['name']=='fields.pdf'),'B4_ORIGINAL_BYTES_CHANGED')
            await page.goto(BASE+'/app#/predmeti/'+cfg['matter']);await page.reload();await page.get_by_text('Osnovni sud u Beogradu',exact=True).wait_for();await page.screenshot(path=OUTPUT/'fields.png',full_page=True)
            phase='POOR_SCAN';poor=await upload('poor-scan.pdf');bad=await job_terminal(poor);proof['jobs']['poor-scan.pdf']=poor
            require(bad['job']['status'] in ['awaiting_review','failed'],'B4_POOR_SCAN_FALSE_READY')
            await page.wait_for_function('()=>/Čeka vaš pregled|Obrada nije uspela/.test(document.getElementById("pd-poslovi").innerText)')
            require((await control('snapshot'))['state']['linked_results']==1,'B4_POOR_SCAN_ATTACHED')
            await page.screenshot(path=OUTPUT/'poor-scan.png',full_page=True);proof['steps']['poor_scan']='PASS'
            phase='SUMMONS';summons=await upload('summons.pdf');notice=await job_terminal(summons);proof['jobs']['summons.pdf']=summons;review=notice['dokument']['pregled_izvora']
            require(review['document_kind']=='court_summons' and not review['delivery_date_confirmed'],'B4_SUMMONS_KIND_OR_DELIVERY_FALSE')
            require(any(all(h[k]==value for k,value in expected['hearing'].items()) for h in review['hearing_proposals']),'B4_HEARING_SOURCE_MISMATCH')
            require(review['relative_deadlines'] and all(d['calendar_date'] is None and d['confirmed_receipt_date'] is None for d in review['relative_deadlines']),'B4_GUESSED_CALENDAR_DATE')
            await page.get_by_text('Datum dostave nije potvrđen',exact=False).wait_for();await page.screenshot(path=OUTPUT/'summons.png',full_page=True);proof['steps']['summons']='PASS'
            phase='RLS';foreign=await login(cfg['actors'][1]);config=await(await page.request.get(BASE+'/__b4/config')).json()
            for token,count in [(session['access_token'],1),(foreign['access_token'],0)]:
                r=await page.request.get('http://api-gw:8000/rest/v1/predmeti',params={'id':'eq.'+cfg['matter'],'select':'id'},headers={'apikey':config['anon'],'Authorization':'Bearer '+token})
                require(r.status==200 and len(await r.json())==count,'B4_REAL_AUTHENTICATED_RLS_MISMATCH')
            denied=await page.request.get(BASE+'/api/smart-intake/jobs/'+job,headers={'Authorization':'Bearer '+foreign['access_token']});require(denied.status==404,'B4_FOREIGN_JOB_LEAK');proof['steps']['RLS']='PASS'
            phase='RESTART';session=await login(cfg['actors'][0]);restart=await control('restart-app');await page.goto(BASE+'/app#/predmeti/'+cfg['matter']);await page.reload();await page.get_by_text('Osnovni sud u Beogradu',exact=True).wait_for()
            final=(await control('snapshot'))['state'];require(final['decisions']==first['decisions'] and final['fields']==first['fields'] and final['foreign_unchanged'],'B4_RESTART_READBACK_CHANGED_RESULT')
            await page.screenshot(path=OUTPUT/'reopened.png',full_page=True);proof['steps']['restart_readback']='PASS'
            phase='NETWORK';events=[json.loads(x) for x in (CONTROL/'s13-egress.jsonl').read_text().splitlines()]
            proof['unexpected_outbound']=sum(e['kind']=='DENIED' for e in events)
            require(proof['unexpected_outbound']==0 and proof['external_browser_requests']==0 and any(e['kind']=='CANARY_DENIED' for e in events) and any(e['kind']=='LOCAL_CONNECT' for e in events),'B4_NETWORK_GUARD_OR_TRAFFIC_FAILURE')
            adapters=[json.loads(x) for x in (CONTROL/'b4-adapters.jsonl').read_text().splitlines()]
            proof['adapter_counts']={k:sum(e['kind']==k for e in adapters) for k in ['LOCAL_CLASSIFY','LOCAL_ENTITIES','LOCAL_VECTOR_NOT_INDEXED','LOCAL_EXTRACT','APP_START','WORKER_START']}
            require(proof['adapter_counts']['LOCAL_EXTRACT']==3 and proof['adapter_counts']['LOCAL_ENTITIES']>=1 and proof['adapter_counts']['APP_START']==2,'B4_PROCESSOR_OR_RESTART_COUNT_MISMATCH')
            proof.update(external_processor_transport='FORBIDDEN_AT_RUNTIME',status='PASS');proof['steps']['network']='PASS'
            (OUTPUT/'network.json').write_text(json.dumps({'app_events':events,'local_adapters':adapters,'scope':'observed Python DNS/TCP and browser requests; Docker internal network independent; not global OS egress audit'}))
        except Exception as e:
            proof['failure']={'phase':phase,'type':type(e).__name__,'code':str(e) if re.fullmatch('B4_[A-Z0-9_]+',str(e)) else 'B4_ASSERTION_OR_TRANSPORT_ERROR','frames':[{'file':Path(f.filename).name,'function':f.name,'line':f.lineno} for f in traceback.extract_tb(e.__traceback__)]}
            if page and phase not in ('LOGIN','RLS') and '/__b4/login' not in page.url:await page.screenshot(path=OUTPUT/'failure.png',full_page=True)
            raise
        finally:
            for file in ['s13-egress.jsonl','b4-adapters.jsonl']:
                p=CONTROL/file
                if p.is_file():
                    values=[json.loads(line) for line in p.read_text().splitlines()]
                    (OUTPUT/(file+'.json')).write_text(json.dumps(values))
            (OUTPUT/'browser.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2));await ctx.close();await browser.close()
if __name__=='__main__':asyncio.run(run())
