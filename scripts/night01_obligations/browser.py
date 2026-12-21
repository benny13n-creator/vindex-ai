"""Real V2/GoTrue/PostgREST #9 acceptance; no session/route/DB fulfilment."""
import asyncio,json,re,traceback
from pathlib import Path
from urllib.parse import urlsplit
from scripts.night01_b4.browser import control
from scripts.night01_obligations.contract import require
CONTROL=Path('/lab/control');OUTPUT=CONTROL/'b4-evidence';BASE='http://app:8000'

async def run():
    from playwright.async_api import async_playwright
    OUTPUT.mkdir(exist_ok=True);cfg=json.loads((CONTROL/'b4-private.json').read_text());source=json.loads((CONTROL/'b4-source.json').read_text())
    proof={'status':'FAIL','source':source,'steps':{},'external_browser_requests':0};phase='LOGIN';page=None
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(channel='chromium',headless=True,args=['--no-sandbox','--unsafely-treat-insecure-origin-as-secure=http://app:8000,http://api-gw:8000'])
        ctx=await browser.new_context(service_workers='block');page=await ctx.new_page();page.set_default_timeout(45000)
        async def network(route):
            u=urlsplit(route.request.url)
            if (u.scheme,u.hostname,u.port) not in [('http','app',8000),('http','api-gw',8000)]:proof['external_browser_requests']+=1;await route.abort()
            else:await route.continue_()
        await ctx.route('**/*',network)
        async def login(actor):
            await page.goto(BASE+'/__s13/login');await page.locator('#email').fill(actor['email']);await page.locator('#password').fill(actor['password'])
            async with page.expect_response(lambda r:r.request.method=='POST' and urlsplit(r.url).path=='/auth/v1/token') as future:await page.get_by_role('button',name='Prijavi se preko GoTrue-a').click()
            response=await future.value;require(response.status==200,'OB_GOTRUE_LOGIN_FAILED');session=await response.json()
            require(session['user']['id']==actor['id'],'OB_GOTRUE_ACTOR_MISMATCH');await page.get_by_text('GoTrue prijava potvrđena',exact=True).wait_for();return session
        session=None
        async def get():
            r=await page.request.get(BASE+'/api/obaveze',headers={'Authorization':'Bearer '+session['access_token']})
            require(r.status==200,'OB_AUTHENTICATED_READ_FAILED');return await r.json()
        async def request(method,path,body,expected=200):
            r=await page.request.fetch(BASE+path,method=method,headers={'Authorization':'Bearer '+session['access_token']},data=body)
            require(r.status==expected,'OB_HTTP_'+str(r.status)+'_EXPECTED_'+str(expected));return await r.json()
        def hearing():return page.locator('#da-obaveze .today__item').filter(has_text='SYNTHETIC #9 COURT')
        try:
            version=await(await page.request.get(BASE+'/api/version')).json();require(version.get('identity_proven') and version['commit']==source['execution_sha'],'OB_LIVE_BUILD_MISMATCH')
            session=await login(cfg['actors'][0]);proof['steps']['login']='PASS'
            phase='CONFIRMED_SOURCES'
            before=await get();require({x['id'] for x in before['items']}=={cfg['hearing']},'OB_UNCONFIRMED_DEADLINE_VISIBLE')
            await request('POST','/api/rokovi/'+cfg['deadline']+'/potvrdi',{})
            current=await get();require({(x['kind'],x['id']) for x in current['items']}=={('rociste',cfg['hearing']),('rok',cfg['deadline'])},'OB_CONFIRMED_SOURCES_MISMATCH')
            require((await control('snapshot'))['state']['reminder_rows']==0,'OB_PREEXISTING_CHOICE');proof['steps']['confirmed_sources']='PASS'
            original=next(x for x in current['items'] if x['id']==cfg['hearing'])
            path='/api/obaveze/rociste/'+cfg['hearing']+'/podsetnik'
            body={'local_time':cfg['local_time'],'source_revision':original['source_revision'],'previous_decision_id':None}
            await page.goto(BASE+'/app#/danas');await hearing().locator('input').wait_for();await hearing().locator('input').fill(cfg['local_time'])
            async with page.expect_response(lambda r:r.request.method=='POST' and urlsplit(r.url).path==path) as future:await hearing().get_by_role('button',name='Sačuvaj podsetnik',exact=True).click()
            saved=await future.value;require(saved.status==200,'OB_UI_CHOICE_NOT_SAVED');choice=(await saved.json())['reminder'];proof['first_choice']=choice['decision_id']
            await hearing().get_by_text('Podsetnik u aplikaciji:',exact=False).wait_for()
            require((await control('snapshot'))['state']['reminder_rows']==1,'OB_CHOICE_NOT_DURABLE');proof['steps']['choose']='PASS'
            replay=await request('POST',path,body);require(replay['reminder']==choice and (await control('snapshot'))['state']['reminder_rows']==1,'OB_REPLAY_DUPLICATED_CHOICE');proof['steps']['replay']='PASS'
            await page.reload();await hearing().locator('input').wait_for();require(await hearing().locator('input').input_value()==cfg['local_time'],'OB_RELOAD_LOST_TIME')
            await page.screenshot(path=OUTPUT/'saved.png',full_page=True);proof['steps']['refresh']='PASS'
            await control('restart-app');after=await get();reopened=next(x for x in after['items'] if x['id']==cfg['hearing'])
            require(reopened['reminder']==choice,'OB_RESTART_LOST_CHOICE')
            replay=await request('POST',path,body);require(replay['reminder']==choice and (await control('snapshot'))['state']['reminder_rows']==1,'OB_RESTART_REPLAY_DUPLICATED')
            await page.reload();await hearing().locator('input').wait_for();await page.screenshot(path=OUTPUT/'reopened.png',full_page=True);proof['steps']['restart']='PASS'
            phase='SOURCE_CHANGE';await request('PATCH','/api/rocista/'+cfg['hearing'],{'vreme':'11:00'})
            await request('POST',path,body,409)
            updated=next(x for x in (await get())['items'] if x['id']==cfg['hearing']);require(updated['reminder']['state']=='SOURCE_CHANGED','OB_OLD_REMINDER_STILL_ACTIVE')
            require((await control('snapshot'))['state']['reminder_rows']==1,'OB_STALE_CHOICE_WRITTEN');proof['steps']['source_changed']='PASS'
            cancelled=await request('POST',path,{'local_time':None,'source_revision':updated['source_revision'],'previous_decision_id':choice['decision_id']})
            require(cancelled['reminder']['state']=='CANCELLED','OB_CANCELLATION_NOT_PERSISTED');proof['cancelled_choice']=cancelled['reminder']['decision_id']
            await request('PATCH','/api/rocista/'+cfg['hearing'],{'status':'odlozeno'})
            created=(await request('POST','/api/rocista',cfg['replacement_body']))['rociste'];require(created.get('id'),'OB_REPLACEMENT_ID_REQUIRED');proof['replacement_id']=created['id']
            items=(await get())['items'];require(cfg['hearing'] not in [i['id'] for i in items],'OB_POSTPONED_STILL_ACTIVE')
            replacement=next(i for i in items if i['id']==created['id']);require(replacement['reminder']=={'state':'UNSET','at':None,'decision_id':None},'OB_REPLACEMENT_INHERITED_TIME')
            await page.reload();await page.get_by_label('Vreme podsetnika: SYNTHETIC #9 REPLACEMENT',exact=True).wait_for();await page.screenshot(path=OUTPUT/'postponed.png',full_page=True);proof['steps']['postponement']='PASS'
            phase='RLS';owner=session;session=await login(cfg['actors'][1]);require((await get())['items']==[],'OB_FOREIGN_ITEMS_DISCLOSED');await request('POST',path,body,404)
            config=await(await page.request.get(BASE+'/__s13/config')).json()
            for token,count in [(owner['access_token'],1),(session['access_token'],0)]:
                response=await page.request.get('http://api-gw:8000/rest/v1/rocista',params={'id':'eq.'+cfg['hearing'],'select':'id'},headers={'apikey':config['anon'],'Authorization':'Bearer '+token})
                require(response.status==200 and len(await response.json())==count,'OB_AUTHENTICATED_RLS_MISMATCH')
            proof['steps']['RLS']='PASS';session=await login(cfg['actors'][0])
            phase='OFF';before=(await control('snapshot'))['state'];await control('OFF');require(await get()=={'enabled':False},'OB_OFF_READ_NOT_DISABLED');await request('POST',path,body,404)
            require((await control('snapshot'))['state']==before,'OB_OFF_CHANGED_DATA');await page.goto(BASE+'/app#/danas')
            await page.wait_for_function("()=>document.getElementById('da-stanje').dataset.stanje!=='ucitavanje'")
            require(await page.locator('#da-obaveze input[type=datetime-local]').count()==0,'OB_OFF_CHOOSER_EXPOSED');await page.screenshot(path=OUTPUT/'off.png',full_page=True);proof['steps']['OFF']='PASS'
            phase='NETWORK';events=[json.loads(x) for x in (CONTROL/'s13-egress.jsonl').read_text().splitlines()]
            proof['unexpected_outbound']=sum(e['kind']=='DENIED' for e in events)
            require(proof['unexpected_outbound']==0 and proof['external_browser_requests']==0 and any(e['kind']=='CANARY_DENIED' for e in events) and any(e['kind']=='LOCAL_CONNECT' for e in events),'OB_NETWORK_BOUNDARY_FAILED')
            (OUTPUT/'network.json').write_text(json.dumps({'events':events,'scope':'observed Python and browser; independent Docker internal network; no paid transports'}))
            proof['steps']['network']='PASS';proof['status']='PASS'
        except Exception as exc:
            proof['failure']={'phase':phase,'type':type(exc).__name__,'code':str(exc) if re.fullmatch('OB_[A-Z0-9_]+',str(exc)) else 'OB_ASSERTION_OR_TRANSPORT_ERROR',
                'frames':[{'file':Path(f.filename).name,'function':f.name,'line':f.lineno} for f in traceback.extract_tb(exc.__traceback__)]}
            if phase not in ('LOGIN','RLS') and '/__s13/login' not in page.url:await page.screenshot(path=OUTPUT/'failure.png',full_page=True)
            raise
        finally:
            (OUTPUT/'browser.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2));await ctx.close();await browser.close()

if __name__=='__main__':asyncio.run(run())
