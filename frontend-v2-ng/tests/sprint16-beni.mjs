import {writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {runRules,addManual} from './sprint15-rules.mjs';
export async function runBeni(o){
  if(o.gate==='beni.upgrade'){const {runUpgrade}=await import('./beni-upgrade-browser.mjs');return runUpgrade(o);}
  if(o.gate==='voice.htmlaudio'){const {runAudio}=await import('./beni-audio-browser.mjs');return runAudio(o);}
  if(o.gate.startsWith('17.sheet.')){const {runLivingSheet}=await import('./sprint17-living-sheet.mjs');return runLivingSheet(o);}
  if(o.gate.startsWith('16A.')){const {runVisual}=await import('./sprint16a-visual.mjs');return runVisual(o);}
  if(o.gate.startsWith('16.14')){const {runConnected}=await import('./sprint16-flows.mjs');return runConnected(o);}
  const {page,fixture,BASE,SHOTS}=o;const check=(v,m)=>{if(!v)throw Error('S16 '+m);};
  async function open(){await page.locator('#beni-button').click();await page.locator('#beni-panel[open]').waitFor();}
  async function close(){await page.locator('#beni-close').click();}
  const report={scenario:o.gate,kind:o.kind};
  await runRules({...o,gate:'15.6',hooks:{
    async afterActivation(){
      await page.goto(BASE+'/app#/predmeti/'+fixture.predmet_id+'/nacrt');await page.locator('#beni-button').waitFor({state:'visible'});
      check(await page.locator('#beni-panel').getAttribute('open')===null,'does not pop open');await open();
      await page.locator('#beni-status').getByText(/Nema aktivnih stavki/).waitFor();await page.screenshot({path:join(SHOTS,'beni-empty-current.png'),fullPage:true});
      await page.keyboard.press('Escape');check(await page.locator('#beni-button').evaluate(n=>n===document.activeElement),'Escape returns focus');
      await page.setViewportSize({width:390,height:844});await open();await page.locator('#beni-status').getByText(/Nema aktivnih stavki/).waitFor();check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'390 no overflow');await page.screenshot({path:join(SHOTS,'beni-390-empty.png'),fullPage:true});await close();await page.setViewportSize({width:1440,height:1000});
    },
    async beforeOpen({sid}){
      await open();const card=page.locator('[data-beni-item]').filter({has:page.getByText('Potrebna je dopuna zadatka.',{exact:true})});await card.waitFor();
      const response=await (await page.request.get(BASE+'/api/beni',{headers:{Authorization:'Bearer tok-A'}})).json();check(response.items.some(x=>x.task_id===sid),'backend created item before list opens');report.question=response.items.find(x=>x.task_id===sid);
      await page.screenshot({path:join(SHOTS,'beni-question.png'),fullPage:true});await card.locator('[data-beni-action="primary"]').click();
      await page.locator('#nc-dopuna-poruka_klijenta').waitFor();
    }
  }});
  const exact=await page.locator('#nc-tekst').inputValue();await page.locator('#nc-tekst').fill(exact+'\nS16 UNSAVED; zadržati.');
  const before=await (await page.request.get(BASE+'/__n10/state')).json();await open();await page.locator('[data-state="READY_FOR_REVIEW"]').waitFor();
  await page.screenshot({path:join(SHOTS,'beni-ready-with-unsaved-editor.png'),fullPage:true});
  await page.setViewportSize({width:390,height:844});await page.locator('[data-state="READY_FOR_REVIEW"] [data-beni-action="primary"]').scrollIntoViewIfNeeded();check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'390 populated panel no overflow');await page.screenshot({path:join(SHOTS,'beni-390-ready-actions.png'),fullPage:true});await page.setViewportSize({width:1440,height:1000});
  const read=page.locator('[data-state="READY_FOR_REVIEW"] [data-beni-read]');await read.click();await page.locator('[data-state="READY_FOR_REVIEW"] [data-beni-read]:disabled').waitFor();
  await close();check(await page.locator('#nc-tekst').inputValue()===exact+'\nS16 UNSAVED; zadržati.','panel preserves unsaved text');
  const after=await (await page.request.get(BASE+'/__n10/state')).json();check(before.client_reply_drafts===after.client_reply_drafts&&before.provider_calls.length===after.provider_calls.length,'panel starts no business job');
  if(o.gate==='16.13'||o.gate==='16.15-context'){
    await open();page.once('dialog',dialog=>dialog.dismiss());await page.locator('[data-state="READY_FOR_REVIEW"] [data-beni-action="primary"]').click();
    check(await page.locator('#beni-panel').getAttribute('open')!==null,'cancelled navigation keeps panel');await close();check(await page.locator('#nc-tekst').inputValue()===exact+'\nS16 UNSAVED; zadržati.','cancelled navigation keeps text');
    await page.locator('#nc-tekst').fill(exact);await open();
    const sourceResponse=page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/action')&&new URL(r.url()).searchParams.get('kind')==='source');
    const sourceControl=page.locator('[data-state="READY_FOR_REVIEW"] [data-beni-action="source"]');check(await sourceControl.getAttribute('aria-label')==='Otvori izvor'&&await sourceControl.getAttribute('title')==='Otvori izvor'&&(await sourceControl.textContent()).trim()==='','source icon retains its accessible name and title');await sourceControl.click();const source=(await (await sourceResponse).json());
    await page.locator('#dok-lista [data-dok="'+source.document_id+'"][aria-current="true"]').waitFor();await page.locator('#dok-tekst').filter({hasText:/S04|N10|SYNTHETIC/}).waitFor();
    await page.screenshot({path:join(SHOTS,'beni-exact-source-navigation.png'),fullPage:true});
    const delivered=await addManual(page,fixture,BASE);const task=delivered.preparation.staging_id;
    await open();const list=await (await page.request.get(BASE+'/api/beni',{headers:{Authorization:'Bearer tok-A'}})).json();const question=list.items.find(x=>x.task_id===task&&x.kind==='clarification');check(question,'second real task question');
    await page.locator('[data-beni-item="'+question.id+'"] [data-beni-action="primary"]').click();await page.locator('#nc-dopuna-poruka_klijenta').fill('SYNTHETIC message: sačuvana dopuna iz Benija.');
    const save=page.waitForResponse(r=>r.url().endsWith('/api/agents/run')&&r.request().method()==='POST');await page.locator('#nc-nastavi').click();const saved=await save;check(saved.status()===200,'actual existing supplement endpoint');await saved.json();
    const savedRefresh=page.locator('#nc-dopuna button').filter({hasText:'Proveri sačuvano stanje'});await Promise.any([savedRefresh.waitFor({state:'visible'}),page.locator('#nc-tekst').waitFor({state:'visible'})]);if(await savedRefresh.isVisible())await savedRefresh.click();await page.locator('#nc-tekst').waitFor({state:'visible'});
    const resolved=await (await page.request.get(BASE+'/api/beni/items/'+question.id,{headers:{Authorization:'Bearer tok-A'}})).json();check(resolved.state==='RESOLVED'&&!resolved.active,'same clarification resolved by workflow');
    await open();await page.locator('#beni-history').click();await page.locator('[data-beni-item="'+question.id+'"][data-state="RESOLVED"]').waitFor();await page.screenshot({path:join(SHOTS,'beni-same-question-resolved.png'),fullPage:true});
    const b=await page.request.post(BASE+'/api/predmeti',{headers:{Authorization:'Bearer tok-A'},data:{naziv:'S16 SYNTHETIC predmet B',tip:'Radni spor'}});check(b.status()===200,'real second matter');const bid=(await b.json()).predmet.id;
    let readyResolve,releaseResolve,doneResolve;const ready=new Promise(r=>readyResolve=r),release=new Promise(r=>releaseResolve=r),done=new Promise(r=>doneResolve=r);let hold=true;
    await page.route('**/api/beni?*',async route=>{const u=new URL(route.request().url());if(hold&&u.searchParams.get('matter_id')===fixture.predmet_id){hold=false;const response=await route.fetch();const held={status:response.status(),headers:response.headers(),body:await response.body()};readyResolve();await release;await route.fulfill(held);doneResolve();}else await route.continue();});
    await page.locator('#beni-matter').click();await ready;await page.evaluate(id=>{location.hash='#/predmeti/'+id+'/nacrt';},bid);await page.locator('#beni-status').getByText(/Nema aktivnih stavki/).waitFor();releaseResolve();await done;
    check(await page.locator('[data-beni-item]').count()===0,'late real A response not rendered as B');check(await page.locator('#beni-matter').getAttribute('aria-pressed')==='true','actual B context');await page.screenshot({path:join(SHOTS,'beni-context-B-late-A-discarded.png'),fullPage:true});await close();
    // Existing synthetic auth boundary: observe canonical session removal,
    // rather than invoking the real legacy provider's sign-out SDK.
    await page.evaluate(key=>{const oldValue=localStorage.getItem(key);localStorage.removeItem(key);dispatchEvent(new StorageEvent('storage',{key,oldValue,newValue:null}));},o.AUTH_KEY);
    await page.waitForFunction(()=>VxSesija.stanje().stanje===VxSesija.STANJA.NEPRIJAVLJEN);await page.locator('#beni-button').waitFor({state:'hidden'});check(await page.locator('#beni-list').textContent()==='','observed logout clears personal content');
    await page.evaluate(([key])=>{location.hash='#/predmeti';const value=JSON.stringify({access_token:'tok-B',refresh_token:'synthetic-only',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'uid-B'}});localStorage.setItem(key,value);dispatchEvent(new StorageEvent('storage',{key,newValue:value}));},[o.AUTH_KEY]);
    await page.locator('#beni-button').waitFor({state:'visible'});await open();await page.locator('#beni-status').getByText(/Nema aktivnih stavki/).waitFor();check(await page.locator('[data-beni-item]').count()===0,'new user gets no A items');await page.screenshot({path:join(SHOTS,'beni-new-user-cleared.png'),fullPage:true});await close();
    await writeFile(join(SHOTS,'beni-context-proof.json'),JSON.stringify({source,question_id:question.id,resolved,matter_A:fixture.predmet_id,matter_B:bid,held_actual_response_discarded:true,logout_and_user_change_cleared:true,unsaved_navigation_cancelled:true},null,2));console.log('PASS S16 actual source/question navigation, stale A/B response, logout/user context');return;
  }
  await page.request.post(BASE+'/__s16/store-fault/on');await open();await page.locator('#beni-status').getByText(/nije pouzdano učitan/).waitFor();check(await page.locator('[data-beni-item]').count()===0,'failure clears earlier content');await page.screenshot({path:join(SHOTS,'beni-read-failure.png'),fullPage:true});await close();
  await page.request.post(BASE+'/__s16/store-fault/off');await open();await page.locator('[data-state="READY_FOR_REVIEW"]').waitFor();await close();
  await page.request.post(BASE+'/__s14/model-unavailable');await page.request.post(BASE+'/__s15/deliver/o1');
  await open();await page.locator('[data-state="FAILED"]').waitFor();check(await page.locator('[data-state="FAILED"] [data-beni-action="primary"]').innerText()==='Proveri pripremu','failure action describes existing review');await page.screenshot({path:join(SHOTS,'beni-failed-preparation.png'),fullPage:true});await close();
  await page.request.post(BASE+'/__s16/store-fault/pause-updates');
  const target=await (await page.request.get(BASE+'/__s14/correction-target')).json();
  const changed=await page.request.post(BASE+'/api/smart-intake/entities/'+target.entity_id+'/correct',{headers:{Authorization:'Bearer tok-A'},data:{corrected_value:'S16 SYNTHETIC source v2',reason:'S16 panel stale proof'}});check(changed.status()===200,'real source correction');
  await open();await page.locator('[data-state="REFRESH_REQUIRED"]').first().waitFor();await page.screenshot({path:join(SHOTS,'beni-refresh-required.png'),fullPage:true});
  await page.request.post(BASE+'/__s16/store-fault/resume-updates');await page.locator('#beni-refresh').click();await page.locator('[data-state="STALE"]').waitFor();await page.screenshot({path:join(SHOTS,'beni-stale.png'),fullPage:true});await close();
  check(await page.locator('#nc-tekst').inputValue()===exact+'\nS16 UNSAVED; zadržati.','source projection never remounts editor');
  check(!o.external.length&&!o.jsErrors.length,'no outbound/JS errors');report.unsaved_text_preserved=true;report.no_auto_business_effect=true;
  await writeFile(join(SHOTS,'beni-ui-proof.json'),JSON.stringify(report,null,2));console.log('PASS S16 empty/question/ready/read/failure/390/focus/unsaved preservation');
}
