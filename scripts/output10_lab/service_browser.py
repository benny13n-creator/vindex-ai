"""Actual V2 -> real GoTrue/PostgREST/Storage; local draft provider witness only."""
import asyncio,csv,hashlib,io,ipaddress,json,re,socket,time
from pathlib import Path
from email import policy
from email.parser import BytesParser
from urllib.parse import urlsplit
from uuid import uuid4
from zipfile import ZipFile

CONTROL=Path('/lab/control');OUT=CONTROL/'output10-evidence';BASE='http://app.localhost:8000'
# APIRequestContext is a separate HTTP client, outside Chromium DNS rules.
API_BASE='http://app:8000'
ROOT=Path(__file__).resolve().parents[2]

def launch_args(address):
    # Chromium considers *.localhost trustworthy. Resolve only the existing
    # owned app service, then map this exact browser alias to that private IP.
    # Real HTTP/Auth/API remain intact; no injected crypto or TLS bypass.
    ip=ipaddress.ip_address(address)
    if ip.version!=4 or not any(ip in ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):
        raise ValueError('OUTPUT10_OWNED_PRIVATE_APP_ADDRESS_REQUIRED')
    return ['--no-sandbox','--host-resolver-rules=MAP app.localhost '+str(ip)]
def require(ok,code):
    if not ok:raise AssertionError(code)
def sha(raw):return hashlib.sha256(raw).hexdigest()

async def reopen(page,url):
    # Chromium treats identical hash navigation as same-document navigation.
    # The recovery proof needs a real refresh, not an unchanged SPA screen.
    if page.url==url:await page.reload()
    else:await page.goto(url)

async def control(action):
    nonce=uuid4().hex;response=CONTROL/'output10-response.json';response.unlink(missing_ok=True)
    pending=CONTROL/'output10-request.pending';pending.write_text(json.dumps({'action':action,'nonce':nonce}));pending.replace(CONTROL/'output10-request.json')
    deadline=time.monotonic()+75
    while not response.is_file():
        if time.monotonic()>deadline:raise TimeoutError('OUTPUT10_CONTROL_TIMEOUT')
        await asyncio.sleep(.05)
    value=json.loads(response.read_text());require(value.get('ok') and value.get('nonce')==nonce,'OUTPUT10_CONTROLLER_FAILED')
    return value

async def run():
    from playwright.async_api import async_playwright
    cfg=json.loads((CONTROL/'output10-private.json').read_text());e=cfg['expected']
    identity=json.loads((CONTROL/'output10-source.json').read_text());OUT.mkdir(exist_ok=False)
    proof={'status':'FAIL','source':identity,'steps':{},'external_browser_requests':0};phase='LOGIN';page=None
    requests=[];invoice_requests=[];replies=[];js_errors=[]
    async with async_playwright() as p:
        browser=await p.chromium.launch(headless=True,args=launch_args(socket.gethostbyname('app')))
        context=await browser.new_context(accept_downloads=True,service_workers='block',viewport={'width':1440,'height':1000},reduced_motion='reduce')
        async def network(route):
            u=urlsplit(route.request.url)
            if (u.scheme,u.hostname,u.port) not in (('http','app.localhost',8000),('http','api-gw',8000)):
                proof['external_browser_requests']+=1;await route.abort();return
            await route.continue_()
        await context.route('**/*',network);page=await context.new_page()
        def record(request):
            path=urlsplit(request.url).path
            if request.method=='POST' and path=='/billing/faktura':invoice_requests.append(request.post_data_json)
            # Content-free route counters, never auth headers/session payload.
            requests.append((request.method,path))
        page.on('request',record)
        page.on('response',lambda response:replies.append({'method':response.request.method,'path':urlsplit(response.url).path,'status':response.status}))
        def js_error(error):
            # Only fixed JS failure classes/properties, never arbitrary text,
            # stack, response bodies or session values.
            message=str(error)
            null=re.search(r"Cannot read properties of (?:null|undefined) \(reading '([A-Za-z0-9_]+)'\)",message)
            missing=re.search(r'\b([A-Za-z_][A-Za-z0-9_]*) is not defined\b',message)
            js_errors.append({'kind':'NULL_PROPERTY','property':null[1]} if null else
                {'kind':'UNDEFINED_NAME','name':missing[1]} if missing else {'kind':'OTHER_JS_ERROR'})
        page.on('pageerror',js_error)
        async def login(actor):
            await page.goto(BASE+'/__s13/login')
            require(await page.evaluate("isSecureContext && typeof crypto.randomUUID==='function'"),'OUTPUT10_BROWSER_SECURE_CONTEXT_REQUIRED')
            await page.locator('#email').fill(actor['email']);await page.locator('#password').fill(actor['password'])
            async with page.expect_response(lambda r:r.request.method=='POST' and urlsplit(r.url).path=='/auth/v1/token') as token:
                await page.get_by_role('button',name='Prijavi se preko GoTrue-a',exact=True).click()
            result=await token.value;require(result.status==200,'OUTPUT10_REAL_LOGIN_FAILED')
            session=await result.json();require(session['user']['id']==actor['id'],'OUTPUT10_REAL_AUTH_IDENTITY')
            await page.locator('#status').filter(has_text='GoTrue prijava potvrđena').wait_for()
            return session
        async def get(path,session,**kwargs):return await page.request.get(API_BASE+path,headers={'Authorization':'Bearer '+session['access_token']},**kwargs)
        async def open_section(suffix):
            await reopen(page,BASE+'/app#/predmeti/'+e['matter_a']+suffix)
            await page.locator('#predmet-naslov').filter(has_text='SYNTHETIC OUTPUT A').wait_for()
        async def download(button,name):
            async with page.expect_download() as event:await button.click()
            value=await event.value;await value.save_as(OUT/name)
            return (OUT/name).read_bytes()
        try:
            owner=await login(cfg['actors'][0]);proof['owner']=owner['user']['id'];proof['steps']['login']='PASS'
            version=await get('/api/version',owner);version=await version.json()
            require(version.get('identity_proven') and version.get('commit')==identity['execution_sha'],'OUTPUT10_RUNNING_API_SHA')
            before=(await control('snapshot'))['state'];require(before['invoices']==before['linked_entries']==0,'OUTPUT10_PRECREATED_INVOICE')
            phase='AGENT_ACCESS_CONTROLS'
            from scripts.output10_lab.service_access import negative_browser
            owner=await negative_browser(page,login,control,cfg,API_BASE,OUT)
            proof['steps']['agent_access_controls']='PASS'
            phase='REAL_SCAN_TO_SAVED_DRAFT'
            from scripts.output10_lab.service_ingress import run as ingress
            proof['ingress']=await ingress(page,owner,e,cfg,control,BASE,API_BASE,OUT)
            proof['steps']['scan_to_saved_draft']='PASS'
            # Ingress has just created A/rev2. Compare subsequent read/export/
            # replay with this committed state, never the empty pre-ingress A.
            draft_baseline=(await control('snapshot'))['state']
            phase='WORD_CONTEXT'
            word_context=await get('/api/predmeti/'+e['matter_a']+'/nacrti/'+e['draft_a']+'/izvoz',owner)
            require(word_context.status==200,'OUTPUT10_WORD_CONTEXT_HTTP_'+str(word_context.status))
            word_context=await word_context.json()
            require(word_context.get('enabled') is True and word_context.get('current_revision')==2,'OUTPUT10_WORD_CONTEXT_CONTRACT')
            phase='WORD'
            await open_section('/nacrt/'+e['draft_a']);await page.locator('#nc-output-revision').wait_for()
            require(await page.locator('#nc-output-revision').input_value()=='2','OUTPUT10_SELECTED_REVISION')
            await page.locator('#nc-tekst').fill(e['text_revision_2']+'\nUNSAVED MUST NOT EXPORT')
            word=await download(page.get_by_role('button',name='Preuzmi sačuvanu reviziju na memorandumu',exact=True),'word.docx')
            require(word.startswith(b'PK'),'OUTPUT10_WORD_BYTES')
            await page.screenshot(path=OUT/'word.png',full_page=True);proof['steps']['word']='PASS'
            phase='DRAFT_ADAPTER'
            await page.locator('#nc-output-recipient').fill(e['recipient']);await page.locator('#nc-output-subject').fill(e['subject']);await page.locator('#nc-output-body').fill(e['mail_body'])
            await page.get_by_role('button',name='Pripremi poruku (.eml)',exact=True).click()
            await page.get_by_text('Unesite i potvrdite primaoca, naslov i tekst poruke.',exact=True).wait_for()
            require((await control('provider'))['counts']['creates']==0,'OUTPUT10_UNCONFIRMED_RECIPIENT_CALL')
            await page.locator('#nc-output-confirm-recipient').check()
            mail=await download(page.get_by_role('button',name='Pripremi poruku (.eml)',exact=True),'message.eml')
            parsed=BytesParser(policy=policy.default).parsebytes(mail);attachments=list(parsed.iter_attachments())
            require(str(parsed['To'])==e['recipient'] and str(parsed['Subject'])==e['subject'],'OUTPUT10_MIME_HEADERS')
            require(len(attachments)==1 and attachments[0].get_payload(decode=True)==word,'OUTPUT10_IDENTICAL_ATTACHMENT')
            require(attachments[0].get_content_type()=='application/vnd.openxmlformats-officedocument.wordprocessingml.document','OUTPUT10_ATTACHMENT_MIME')
            confirm=page.get_by_role('button',name='Potvrđujem pravljenje Gmail nacrta',exact=True)
            await confirm.click();await page.get_by_text('Gmail nacrt je sačuvan i ponovo pročitan.',exact=False).wait_for()
            require(await confirm.is_disabled(),'OUTPUT10_DUPLICATE_DRAFT_BUTTON')
            require((await control('provider'))['counts']=={'creates':1,'reads':1,'sends':0},'OUTPUT10_CREATE_READ_NO_SEND')
            await page.reload();await page.locator('#nc-output-revision').wait_for()
            require((await control('provider'))['counts']['creates']==1,'OUTPUT10_DRAFT_REFRESH_DUPLICATE')
            saved_context=await (await get('/api/predmeti/'+e['matter_a']+'/nacrti/'+e['draft_a']+'/izvoz',owner)).json()
            saved_emls=[a for a in saved_context['artifacts'] if a['kind']=='eml']
            require(len(saved_emls)==1,'OUTPUT10_ONE_SAVED_EML_REQUIRED')
            gmail_path='/api/predmeti/'+e['matter_a']+'/poruke/eml/'+saved_emls[0]['id']+'/gmail-nacrt'
            initial_gmail=await (await get(gmail_path,owner)).json()
            require(initial_gmail.get('state')=='CONFIRMED_GMAIL_DRAFT' and initial_gmail.get('sent') is False,'OUTPUT10_GMAIL_STATUS_NOT_CONFIRMED')
            proof['gmail_client']='PRODUCTION_TRANSPORT_WITH_LOCAL_GOOGLE_HTTP_DOUBLE'
            await page.screenshot(path=OUT/'draft.png',full_page=True);proof['steps']['draft_adapter']='PASS'
            phase='PREVIEW'
            await open_section('/naplata');await page.get_by_role('heading',name='Pregled i izričito odobrenje fakture',exact=True).wait_for()
            await page.locator('#np-stavke input[data-stavka]').first.check();await page.locator('#np-stavke input[data-stavka]').nth(1).check()
            await page.get_by_label('Klijent za izdavanje',exact=True).select_option(e['controls']['client_a_id'])
            await page.get_by_label('PDV',exact=True).select_option('20')
            await page.get_by_label('Datum fakture',exact=True).fill(e['billing']['date']);await page.get_by_label('Datum dospeća',exact=True).fill(e['billing']['due'])
            await page.get_by_label('Potvrđeni osnov i stopa PDV-a',exact=True).fill('SYNTHETIC ONLY; NOT TAX ADVICE')
            approve=page.get_by_role('button',name='Odobri prikazani obračun i izdaj fakturu',exact=True)
            require(await approve.is_disabled(),'OUTPUT10_APPROVAL_WITHOUT_PREVIEW')
            await page.get_by_role('button',name='Pregledaj obračun',exact=True).click()
            await page.get_by_text('Pregled je spreman. Faktura i broj još ne postoje.',exact=True).wait_for()
            require((await control('snapshot'))['state']['invoices']==0,'OUTPUT10_PREVIEW_WROTE_INVOICE')
            require('2.400,90' in await page.locator('#np-output10').inner_text(),'OUTPUT10_INDEPENDENT_TOTAL')
            proof['steps']['preview_zero']='PASS';phase='COMMITTED_REPLY_LOSS'
            await control('arm-commit-loss');await approve.click()
            lost=await control('resolve-held');committed=lost['committed_before_kill']
            require(committed['invoices']==1 and committed['linked_entries']==2 and committed['gross']=='2400.90','OUTPUT10_COMMIT_BEFORE_ACK')
            proof['commit_before_kill']=committed;proof['invoice_id']=committed['id'];proof['invoice_number']=committed['number'];proof['steps']['invoice']='PASS'
            require(len(invoice_requests)==1,'OUTPUT10_FIRST_APPROVAL_COUNT');body=invoice_requests[0]
            await open_section('/naplata');await page.get_by_role('button',name='Preuzmi PDF fakture',exact=True).wait_for()
            async def replay():
                response=await page.request.post(API_BASE+'/billing/faktura',headers={'Authorization':'Bearer '+owner['access_token']},data=body)
                require(response.status==200,'OUTPUT10_PARALLEL_REPLAY_HTTP')
                value=await response.json();require(value['faktura']['id']==committed['id'] and value['faktura']['broj_fakture']==committed['number'],'OUTPUT10_REPLAY_IDENTITY')
            await asyncio.gather(replay(),replay())
            await control('restart-app');await open_section('/naplata');await page.get_by_role('button',name='Preuzmi PDF fakture',exact=True).wait_for()
            after=(await control('snapshot'))['state']
            gmail_replay=await page.request.post(API_BASE+gmail_path,headers={'Authorization':'Bearer '+owner['access_token']},data={})
            require(gmail_replay.status==200,'OUTPUT10_GMAIL_REPLAY_AFTER_RESTART_HTTP')
            replayed_gmail=await gmail_replay.json()
            require(replayed_gmail.get('draft_id')==initial_gmail['draft_id'] and replayed_gmail.get('state')=='CONFIRMED_GMAIL_DRAFT','OUTPUT10_GMAIL_REPLAY_IDENTITY')
            require((await control('provider'))['counts']=={'creates':1,'reads':1,'sends':0},'OUTPUT10_GMAIL_RESTART_CREATED_DUPLICATE')
            require(all(after.get(k)==1 for k in ('gmail_attempts','gmail_created','gmail_verified')),'OUTPUT10_GMAIL_DB_LEDGER_MISMATCH')
            proof['gmail_replay_after_api_restart']=True
            require(after['id']==committed['id'] and after['number']==committed['number'] and after['invoices']==1 and after['linked_entries']==2 and after['approvals']==1,'OUTPUT10_RESTART_REPLAY_DUPLICATE')
            require(after['drafts']==draft_baseline['drafts'],'OUTPUT10_SAVED_DRAFT_CHANGED')
            proof['steps']['restart_replay']='PASS';phase='PDF_REPORT'
            await download(page.get_by_role('button',name='Preuzmi PDF fakture',exact=True),'invoice.pdf')
            report=await download(page.get_by_role('button',name='Preuzmi izveštaj fakture',exact=True),'invoice.csv')
            text=report.decode('utf-8-sig')
            require(all(str(x) in text for x in (e['matter_a'],committed['id'],committed['number'],'2400.90','izdata')),'OUTPUT10_REPORT_DB_IDENTITY')
            require('placena' not in text.lower(),'OUTPUT10_FALSE_PAID_STATUS')
            proof['steps']['pdf_report']='PASS';await page.screenshot(path=OUT/'invoice.png',full_page=True)
            phase='COMPLETE_ZIP';await open_section('')
            await download(page.get_by_role('button',name='Preuzmi spis sa originalima',exact=True),'case.zip')
            with ZipFile(OUT/'case.zip') as z:
                manifest=json.loads(z.read('manifest.json'))
                require(manifest.get('complete') is True and manifest.get('scope')=='complete_authorized_case_v2','OUTPUT10_PARTIAL_ZIP')
                linked=json.loads((ROOT/'tests/fixtures/output10/linked_originals_expected.json').read_text())
                originals=e['originals']+[{'id':linked[k+'_id'],**linked[k]} for k in ('vault','portal')]
                require({r['id'] for r in manifest['originals']}=={r['id'] for r in originals},'OUTPUT10_ORIGINAL_SET')
                require(len(z.namelist())==len(set(z.namelist())),'OUTPUT10_ZIP_NAME_COLLISION')
                for item in originals:
                    actual=next(r for r in manifest['originals'] if r['id']==item['id'])
                    source=ROOT/item['source_file'] if 'source_file' in item else ROOT/'tests/fixtures/output10'/item['file']
                    require(z.read(actual['path'])==source.read_bytes() and sha(z.read(actual['path']))==item['sha256'],'OUTPUT10_ORIGINAL_BYTES')
                require(word in [z.read(n) for n in z.namelist() if n.startswith('izlazi/')],'OUTPUT10_ZIP_WORD_MISSING')
                require(mail in [z.read(n) for n in z.namelist() if n.startswith('izlazi/')],'OUTPUT10_ZIP_MAIL_MISSING')
                invoices=json.loads(z.read('zapisi/fakture.json'));require(len(invoices)==1 and invoices[0]['id']==committed['id'],'OUTPUT10_ZIP_INVOICE_IDENTITY')
                require(all(not n.startswith(('/','\\')) and '..' not in n.split('/') for n in z.namelist()),'OUTPUT10_UNSAFE_ZIP_PATH')
                require(all(b'SYNTHETIC B ONLY' not in z.read(n) and b'storage_path' not in z.read(n) for n in z.namelist()),'OUTPUT10_PRIVATE_OR_FOREIGN_ZIP_CONTENT')
                for item in manifest['files']:require(sha(z.read(item['path']))==item['sha256'] and len(z.read(item['path']))==item['bytes'],'OUTPUT10_MANIFEST_MEMBER_HASH')
            proof['steps']['complete_zip']='PASS';proof['archive_scope']='COMPLETE_CASE_VERIFIED'
            await page.set_viewport_size({'width':390,'height':844});await page.keyboard.press('Escape');await page.locator('#spis-output10').scroll_into_view_if_needed()
            require(await page.evaluate('document.documentElement.scrollWidth<=innerWidth'),'OUTPUT10_MOBILE_OVERFLOW')
            await page.screenshot(path=OUT/'archive.png',full_page=True)
            phase='ISOLATION'
            a='/api/export/predmet/'+e['matter_a'];b='/api/export/predmet/'+e['matter_b']
            other=await get(b,owner);require(other.status==200,'OUTPUT10_OWN_OTHER_CASE_CONTEXT')
            require(committed['id'] not in json.dumps(await other.json()),'OUTPUT10_OTHER_CASE_INVOICE_CONTEXT')
            await page.goto(BASE+'/app#/predmeti/'+e['matter_b'])
            await page.locator('#predmet-naslov').filter(has_text='SYNTHETIC OUTPUT B').wait_for()
            await download(page.get_by_role('button',name='Preuzmi spis sa originalima',exact=True),'other-case.zip')
            with ZipFile(OUT/'other-case.zip') as z:
                require(json.loads(z.read('manifest.json'))['originals']==[],'OUTPUT10_OTHER_CASE_ORIGINAL_LEAK')
                require(json.loads(z.read('zapisi/fakture.json'))==[],'OUTPUT10_OTHER_CASE_INVOICE_LEAK')
                drafts=json.loads(z.read('zapisi/staging_memory.json'))
                require(len(drafts)==1 and drafts[0]['id']==e['draft_b'] and drafts[0]['tekst']==e['draft_b_text'],'OUTPUT10_OTHER_CASE_DRAFT_LEAK')
            foreign=await login(cfg['actors'][1]);denied=await get(a,foreign)
            require(denied.status==200 and (await denied.json())=={'enabled':False},'OUTPUT10_NON_CANARY_CONTEXT_NOT_DISABLED')
            denied=await page.request.post(API_BASE+a,headers={'Authorization':'Bearer '+foreign['access_token']},data={'snapshot':'0'*64})
            require(denied.status==404,'OUTPUT10_FOREIGN_CASE_DENIED')
            for item in proof['ingress']['inputs']:
                for suffix in ('','/original'):
                    denied=await get('/api/smart-intake/jobs/'+item['job']+suffix,foreign)
                    require(denied.status==404,'OUTPUT10_FOREIGN_INGRESS_DENIED')
            proof['ingress']['foreign_denied']=True
            require((await control('snapshot'))['state']['invoices']==1,'OUTPUT10_FOREIGN_BUSINESS_EFFECT');proof['steps']['foreign']='PASS'
            reader=await login(cfg['actors'][2]);denied=await page.request.post(API_BASE+'/billing/faktura',headers={'Authorization':'Bearer '+reader['access_token']},data=body)
            require(denied.status in (403,404),'OUTPUT10_READONLY_APPROVAL_DENIED')
            owner=await login(cfg['actors'][0]);await control('finance-readonly')
            case_read=await get('/api/predmeti/'+e['matter_a'],owner);require(case_read.status==200,'OUTPUT10_CASE_READ_WITHOUT_FINANCE')
            denied=await page.request.post(API_BASE+'/billing/faktura',headers={'Authorization':'Bearer '+owner['access_token']},data=body)
            require(denied.status==403,'OUTPUT10_SAME_CASE_WITHOUT_FINANCE_DENIED')
            require((await control('snapshot'))['state']['invoices']==1,'OUTPUT10_READONLY_BUSINESS_EFFECT')
            await control('finance-restore');proof['steps']['readonly']='PASS'
            phase='OFF';await control('OFF')
            disabled=await get(a,owner);require(disabled.status==200 and (await disabled.json())=={'enabled':False},'OUTPUT10_OFF_READ')
            denied=await page.request.post(API_BASE+'/billing/faktura',headers={'Authorization':'Bearer '+owner['access_token']},data=body);require(denied.status==404,'OUTPUT10_OFF_WRITE')
            require((await control('snapshot'))['state']['invoices']==1,'OUTPUT10_OFF_BUSINESS_EFFECT');proof['off']='PASS'
            phase='ORDINARY_OFF_ATOMIC'
            await page.goto(BASE+'/app?rezim=live#/predmeti/'+e['matter_b']+'/naplata')
            await page.locator('#np-faktura-forma').wait_for(state='visible')
            for eid in ('00000000-0010-4000-8000-000000009301','00000000-0010-4000-8000-000000009302'):
                await page.locator('#np-stavke input[data-stavka="'+eid+'"]').check()
            await page.locator('#np-klijent').fill('SYNTHETIC ordinary OFF')
            await page.locator('#np-pdv').select_option('20')
            async with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/billing/faktura')) as event:
                await page.locator('#np-faktura-forma button[type=submit]').click()
            response=await event.value;require(response.status==200,'OUTPUT10_ORDINARY_OFF_CREATE')
            saved=await response.json();ordinary_id=saved['faktura']['id'];ordinary_number=saved['faktura']['broj_fakture']
            ordinary_request=response.request.post_data_json
            require(ordinary_request.get('request_key') is not None,'OUTPUT10_ORDINARY_DURABLE_INTENT_REQUIRED')
            await control('restart-app');await page.reload();await page.locator('#np-fakture .review').wait_for()
            require(await page.locator('#np-fakture .review').count()==1,'OUTPUT10_ORDINARY_REFRESH_DUPLICATE')
            responses=await asyncio.gather(*[page.request.post(API_BASE+'/billing/faktura',headers={'Authorization':'Bearer '+owner['access_token']},data=ordinary_request) for _ in range(2)])
            for replay in responses:
                value=await replay.json();require(replay.status==200 and value['faktura']['id']==ordinary_id
                  and value['faktura']['broj_fakture']==ordinary_number,'OUTPUT10_ORDINARY_PARALLEL_REPLAY')
            actual=(await control('snapshot'))['state'];ordinary=actual['ordinary']
            require(ordinary=={'count':1,'id':ordinary_id,'number':ordinary_number,'gross':'2400.90','status':'nacrt'}
              and actual['ordinary_links']==2 and actual['ordinary_audits']==1 and actual['broken_billing_links']==0,'OUTPUT10_ORDINARY_DB_OR_AUDIT_MISMATCH')
            proof['ordinary_id']=ordinary_id;proof['ordinary_number']=ordinary_number;proof['steps']['ordinary_off_atomic']='PASS'
            phase='RECURRING_OFF_ATOMIC'
            recurring_path='/billing/recurring/00000000-0010-4000-8000-000000009401/generisi'
            recurring_headers={'Authorization':'Bearer '+owner['access_token'],'Idempotency-Key':str(uuid4()),'X-Vindex-Recurring-Period':'2030-01-31'}
            created=await page.request.post(API_BASE+recurring_path,headers=recurring_headers)
            require(created.status==201,'OUTPUT10_RECURRING_CREATE_HTTP');recurring=await created.json()
            require(recurring['iznos_sa_pdv']==0.16,'OUTPUT10_RECURRING_CANONICAL_ROUNDING')
            await control('restart-app')
            replays=await asyncio.gather(*[page.request.post(API_BASE+recurring_path,headers=recurring_headers) for _ in range(2)])
            for response in replays:
                value=await response.json();require(response.status==201 and value['faktura_id']==recurring['faktura_id']
                  and value['broj_fakture']==recurring['broj_fakture'],'OUTPUT10_RECURRING_RESTART_REPLAY')
            foreign_attempt=await page.request.post(API_BASE+recurring_path,headers={**recurring_headers,'Authorization':'Bearer '+foreign['access_token']})
            require(foreign_attempt.status==404,'OUTPUT10_RECURRING_FOREIGN_DENIED')
            actual=(await control('snapshot'))['state'];observed=actual['recurring']
            require(observed=={'count':1,'id':recurring['faktura_id'],'number':recurring['broj_fakture'],'gross':'0.16','status':'nacrt'}
              and actual['recurring_date']=='2030-02-28' and actual['recurring_audits']==1
              and observed['number']!=ordinary_number,'OUTPUT10_RECURRING_INDEPENDENT_DB')
            proof['recurring_id']=recurring['faktura_id'];proof['recurring_number']=recurring['broj_fakture'];proof['steps']['recurring_off_atomic']='PASS'
            events=[json.loads(line) for line in (CONTROL/'s13-egress.jsonl').read_text().splitlines()]
            proof['unexpected_outbound']=sum(r['kind']=='DENIED' for r in events)
            # The admitted network guard permits only owned local services.
            # Any physical Google attempt would be DENIED and counted here;
            # this is an observed socket boundary, not a configuration zero.
            proof['real_google_requests']=proof['unexpected_outbound']
            proof['google_counter_scope']='PROHIBITED_EXTERNAL_SOCKET_ATTEMPTS; GOOGLE_HTTP_IS_LOCAL_DOUBLE'
            proof['google_mock_counts']=(await control('provider'))['counts']
            require(proof['unexpected_outbound']==proof['external_browser_requests']==0 and any(r['kind']=='LOCAL_CONNECT' for r in events),'OUTPUT10_NETWORK_PROOF')
            require(not any('send' in path for method,path in requests if method=='POST'),'OUTPUT10_SEND_ROUTE_ATTEMPT')
            proof['steps']['network']='PASS';proof['status']='PASS'
        except BaseException as exc:
            proof['failure']={'phase':phase,'class':type(exc).__name__,'assertion':str(exc) if str(exc).startswith('OUTPUT10_') else 'OUTPUT10_BROWSER_STEP_FAILED'}
            proof['failure']['transport_code']=next((code for code in ('ECONNREFUSED','ENOTFOUND','ERR_NAME_NOT_RESOLVED') if code in str(exc)),None)
            proof['failure']['waited_selectors']=sorted(set(re.findall(r'#[A-Za-z][A-Za-z0-9_-]*',str(exc))))
            if page:await page.screenshot(path=OUT/'failure.png',full_page=True)
            raise
        finally:
            proof['http_statuses']=replies;proof['js_errors']=js_errors
            (OUT/'browser.json').write_text(json.dumps(proof,indent=2)+'\n')
            await browser.close()

def early_failure(exc):
    # Preserve failures before the inner browser try/finally too. Never emit
    # credentials, exception text, URLs or arbitrary subprocess output.
    if (OUT/'browser.json').exists():return
    OUT.mkdir(exist_ok=True)
    code=str(exc) if re.fullmatch('OUTPUT10_[A-Z_]+',str(exc)) else 'OUTPUT10_BROWSER_INITIALIZATION_FAILED'
    (OUT/'browser.json').write_text(json.dumps({'status':'FAIL','steps':{},
        'failure':{'phase':'BROWSER_INITIALIZE','class':type(exc).__name__,'assertion':code}})+'\n')

if __name__=='__main__':
    try:asyncio.run(run())
    except BaseException as error:early_failure(error);raise
