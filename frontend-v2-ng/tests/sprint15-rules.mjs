import {writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import http from 'node:http';
async function local(url,method='GET'){
  if(new URL(url).hostname!=='127.0.0.1')throw Error('Only loopback');
  return new Promise((resolve,reject)=>{const q=http.request(url,{method,headers:{Authorization:'Bearer tok-A'}},r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>resolve({status:r.statusCode,json:JSON.parse(b)}));});q.on('error',reject);q.end();});
}

export async function addManual(page,fixture,BASE){
  await page.goto(BASE+'/app#/predmeti/'+fixture.predmet_id);
  await page.locator('#tab-prijem').click();
  await page.locator('#pd-fajlovi').setInputFiles({name:'s15-new-delivery.pdf',mimeType:'application/pdf',buffer:Buffer.from(fixture.s04_pdf_base64,'base64')});
  const uploaded=page.waitForResponse(r=>r.url().endsWith('/api/smart-intake/documents')&&r.request().method()==='POST');
  await page.locator('#pd-otpremi').click();if((await uploaded).status()!==202)throw Error('S15 input upload');
  const processed=await page.request.post(BASE+'/__s04/process');if(processed.status()!==200)throw Error('S15 worker');
  const reviewed=page.getByRole('button',{name:'Potvrđujem pregled',exact:true});
  const attach=page.getByRole('button',{name:'Prikači ovom predmetu',exact:true});
  await Promise.any([reviewed.waitFor({state:'attached',timeout:25000}),attach.waitFor({state:'attached',timeout:25000})]);
  if(await reviewed.isVisible())await reviewed.click();
  await attach.waitFor({state:'visible'});const linked=page.waitForResponse(r=>r.url().endsWith('/finalize')&&r.request().method()==='POST');await attach.click();
  const result=await linked;if(result.status()!==200)throw Error('S15 source link '+await result.text());return result.json();
}
export async function runRules({page,context,browser,fixture,BASE,SHOTS,external,jsErrors,gate,kind,hooks={}}){
  const check=(v,m)=>{if(!v)throw Error('S15 '+m);};
  let inactiveInput=null;
  await page.goto(BASE+'/app#/podesavanja/kancelarija');
  await page.locator('#pr-form').waitFor({state:'visible'});
  if(gate==='15.13'){await page.locator('#pr-status').getByText(/Nema uputstva/).waitFor();await page.screenshot({path:join(SHOTS,'no-instruction.png'),fullPage:true});}
  await page.locator('#pr-matter').selectOption(fixture.predmet_id);
  const purpose=kind==='expert'?'pregled_nalaza':kind==='court'?'pregled_sudskog_poziva':'odgovor_klijentu';
  await page.locator('#pr-purpose').selectOption(purpose);
  await page.locator('#pr-task').fill('S15 SYNTHETIC '+(kind==='expert'?'pregled nalaza i pitanja, bez automatskih primedaba':kind==='court'?'pregled poziva, datuma i pitanja; nepoznata dostava nije rok':'nacrt odgovora klijentu i pitanja')+'; ništa ne slati.');
  const save=page.waitForResponse(r=>r.url().endsWith('/api/kancelarija/priprema')&&r.request().method()==='POST');
  await page.locator('#pr-save').click();check((await save).status()===200,'save proposal');
  await page.locator('#pr-items').getByText(/Čeka potvrdu/).waitFor();
  await page.screenshot({path:join(SHOTS,'inactive-proposal.png'),fullPage:true});
  await page.reload();await page.locator('#pr-items').getByText(/Čeka potvrdu/).waitFor();
  // API readback is also obtained independently through the actual HTTP boundary.
  const response=await page.request.get(BASE+'/api/kancelarija/priprema',{headers:{Authorization:'Bearer tok-A'}});
  check(response.status()===200,'readback');const saved=await response.json();
  check(saved.items.length===1&&saved.items[0].state==='DRAFT'&&!saved.items[0].confirmed_by,'inactive after reload');
  check(!external.length&&!jsErrors.length,'no external calls or JS errors');
  await writeFile(join(SHOTS,'readback.json'),JSON.stringify(saved,null,2));
  console.log('PASS S15 saved inactive proposal through real V2/API/settings adapter; reload agrees');
  if(gate==='15.3')return;
  if(gate==='15.13'){
    inactiveInput=await addManual(page,fixture,BASE);check(inactiveInput.preparation.preparation_rule.reason==='NO_APPLICABLE_ACTIVE_INSTRUCTION','inactive did not dispatch');
    await page.getByText(/Nema odgovarajućeg aktivnog uputstva/).waitFor();await page.screenshot({path:join(SHOTS,'inactive-input-needs-manual.png'),fullPage:true});
    await page.goto(BASE+'/app#/podesavanja/kancelarija');await page.locator('[data-confirm-rule]').waitFor();
  }
  const confirmation=page.waitForResponse(r=>r.url().endsWith('/potvrdi')&&r.request().method()==='POST');
  await page.locator('[data-confirm-rule]').click();check((await confirmation).status()===200,'confirm exact version');
  await page.locator('#pr-items').getByText(/Aktivno/).waitFor();
  await page.screenshot({path:join(SHOTS,'active-instruction.png'),fullPage:true});
  await page.reload();await page.locator('#pr-items').getByText(/Aktivno/).waitFor();
  const active=await (await page.request.get(BASE+'/api/kancelarija/priprema',{headers:{Authorization:'Bearer tok-A'}})).json();
  check(active.items[0].state==='ACTIVE'&&active.items[0].confirmed_by==='uid-A'&&active.items[0].sha256===saved.items[0].sha256,'exact confirmed readback');
  await writeFile(join(SHOTS,'active-readback.json'),JSON.stringify(active,null,2));
  console.log('PASS S15 explicit confirmation/reload without legal approval');
  if(gate==='15.4')return;
  if(gate==='15.13'){
    await page.locator('#pr-matter').selectOption(fixture.predmet_id);await page.locator('#pr-task').fill('S15 SYNTHETIC drugo uputstvo sa istim opsegom; ne birati proizvoljno.');
    const secondSaved=page.waitForResponse(r=>r.url().endsWith('/api/kancelarija/priprema')&&r.request().method()==='POST');await page.locator('#pr-save').click();check((await secondSaved).status()===200,'second proposal');
    const secondConfirmed=page.waitForResponse(r=>r.url().endsWith('/potvrdi')&&r.request().method()==='POST');await page.locator('[data-confirm-rule]').click();check((await secondConfirmed).status()===200,'second confirmation');
    const ambiguous=await addManual(page,fixture,BASE);check(ambiguous.preparation.preparation_rule.reason==='MULTIPLE_INSTRUCTIONS_REQUIRE_CHOICE','ambiguous match stopped');
    await page.getByText(/Više uputstava odgovara ulazu/).waitFor();await page.screenshot({path:join(SHOTS,'ambiguous-input-needs-choice.png'),fullPage:true});
    await page.goto(BASE+'/app#/podesavanja/kancelarija');await page.locator('[data-pause-rule]').first().waitFor();
    for(let i=0;i<2;i++){const paused=page.waitForResponse(r=>r.url().endsWith('/pauziraj')&&r.request().method()==='POST');await page.locator('[data-pause-rule]').first().click();check((await paused).status()===200,'explicit pause');}
    await page.reload();await page.locator('#pr-items').getByText(/Pauzirano/).first().waitFor();
    await page.setViewportSize({width:390,height:844});await page.locator('#pr-settings').scrollIntoViewIfNeeded();
    check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'settings fit 390px');await page.screenshot({path:join(SHOTS,'paused-settings-390.png'),fullPage:true});
    await page.setViewportSize({width:1440,height:1000});await page.goto(BASE+'/app');
    const before=await (await page.request.get(BASE+'/api/predmeti',{headers:{Authorization:'Bearer tok-A'}})).json();
    const picker=page.waitForEvent('filechooser');await page.locator('#a1-dodaj').click();await (await picker).setFiles({name:'s15-unlinked.pdf',mimeType:'application/pdf',buffer:Buffer.from(fixture.s04_pdf_base64,'base64')});
    // Existing canonical home handoff, not the older New Matter wizard.
    await page.locator('#a1-predaja').waitFor({state:'visible'});
    check(await page.locator('#a1-predaja-predmet').inputValue()===''&&await page.locator('#a1-predaja-nastavi').isDisabled(),'unknown destination requires explicit choice');
    const after=await (await page.request.get(BASE+'/api/predmeti',{headers:{Authorization:'Bearer tok-A'}})).json();
    check(JSON.stringify(before)===JSON.stringify(after),'unlinked file choice did not create a matter');
    await page.screenshot({path:join(SHOTS,'unlinked-input-needs-destination.png'),fullPage:true});
    check(!external.length&&!jsErrors.length,'UI exceptions no outbound or JS errors');
    await writeFile(join(SHOTS,'exceptions-report.json'),JSON.stringify({inactive:inactiveInput,ambiguous,unknown_matter_no_case_created:true,selection_only_not_finalized:true,external_attempts:external},null,2));
    console.log('PASS S15 existing V2 no rule/inactive/active/ambiguous/paused/unknown destination and 390px');return;
  }

  if(gate==='15.12'){
    const before=(await local(BASE+'/__s15/state')).json;
    const storage=await context.storageState();await browser.close();
    const one=(await local(BASE+'/__s15/deliver/o1','POST')).json;
    check(one.run_id===fixture.run_id&&one.state==='COMPLETED'&&one.preparation?.state==='READY_FOR_REVIEW','server completion after browser closed');
    check(one.model_calls===before.model_calls+1&&one.jobs===before.jobs+2&&one.staged===before.staged+2,'one event/job/result effect set');
    const replay=(await local(BASE+'/__s15/deliver/o1','POST')).json;
    check(replay.model_calls===one.model_calls&&replay.jobs===one.jobs&&replay.staged===one.staged,'same event replay');
    const two=(await local(BASE+'/__s15/deliver/o2','POST')).json;
    check(two.state==='COMPLETED'&&two.preparation_id!==one.preparation_id&&two.preparation.preparation_rule.event_id!==one.preparation.preparation_rule.event_id,'new delivery same bytes is distinct');
    check(two.model_calls===one.model_calls+1&&two.jobs===one.jobs+2&&two.staged===one.staged+2,'new delivery count');
    const {chromium}=await import(process.env.VX_PLAYWRIGHT_MODULE||'playwright');
    const reopened=await chromium.launch({headless:true,args:['--disable-background-networking','--disable-component-update','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1']});
    try{
      const c=await reopened.newContext({storageState:storage,viewport:{width:1440,height:1000}});
      await c.route('**/*',route=>{const u=new URL(route.request().url());if(u.origin!==BASE){external.push(u.hostname);return route.abort();}return route.continue();});
      const p=await c.newPage();p.on('pageerror',e=>jsErrors.push(String(e)));await p.goto(BASE+'/app#/predmeti/'+fixture.predmet_id+'/nacrt');
      await p.locator('#nc-overa-lista [data-stavka="'+two.preparation.result_id+'"] button').first().click();
      await p.locator('#nc-tekst').waitFor({state:'visible'});await p.locator('#nc-rule-info').waitFor({state:'visible'});
      const readback=(await local(BASE+'/api/staging/'+two.preparation.result_id)).json;
      check(await p.locator('#nc-tekst').inputValue()===readback.tekst,'reopen saved result');
      const after=(await local(BASE+'/__s15/state')).json;check(after.model_calls===two.model_calls&&after.jobs===two.jobs,'reopen is read only');
      await p.locator('#nc-rule-info').scrollIntoViewIfNeeded();await p.screenshot({path:join(SHOTS,'reopened-after-server-preparation.png'),fullPage:true});
      await writeFile(join(SHOTS,'background-report.json'),JSON.stringify({browser_closed_before_event:true,before,one,replay,two,after,readback},null,2));
    }finally{await reopened.close();}
    console.log('PASS S15 browser closed before new normalized event; server prepared; replay/new delivery/reopen counts exact');return;
  }
  if(gate==='15.11'){
    await page.locator('[data-edit-rule]').click();await page.locator('#pr-task').fill('S15 SYNTHETIC izmenjeno ograničeno uputstvo: nacrt i pitanja, obavezno proveriti izvor.');
    const changed=page.waitForResponse(r=>r.url().includes('/api/kancelarija/priprema/')&&r.request().method()==='PATCH');await page.locator('#pr-save').click();check((await changed).status()===200,'edit');
    await page.locator('#pr-items').getByText(/verzija 2 · Čeka potvrdu/).waitFor();await page.reload();await page.locator('#pr-items').getByText(/verzija 2 · Čeka potvrdu/).waitFor();
    await page.screenshot({path:join(SHOTS,'version-2-inactive.png'),fullPage:true});
    const confirmed=page.waitForResponse(r=>r.url().endsWith('/potvrdi')&&r.request().method()==='POST');await page.locator('[data-confirm-rule]').click();check((await confirmed).status()===200,'confirm changed version');
    await page.locator('#pr-items').getByText(/verzija 2 · Aktivno/).waitFor();await page.screenshot({path:join(SHOTS,'version-2-confirmed.png'),fullPage:true});console.log('PASS S15 material edit is new inactive version; explicit reconfirmation');return;
  }
  if(gate==='15.10'){
    const paused=page.waitForResponse(r=>r.url().endsWith('/pauziraj')&&r.request().method()==='POST');await page.locator('[data-pause-rule]').click();check((await paused).status()===200,'pause');
    await page.locator('#pr-items').getByText(/Pauzirano/).waitFor();await page.reload();await page.locator('#pr-items').getByText(/Pauzirano/).waitFor();
    await page.screenshot({path:join(SHOTS,'paused-instruction.png'),fullPage:true});console.log('PASS S15 pause persists; saved history retained');return;
  }
  if(hooks.afterActivation)await hooks.afterActivation({page,active});
  const intake=hooks.intake?await hooks.intake({page,fixture,BASE}):await addManual(page,fixture,BASE);
  const sid=intake.preparation?.staging_id;check(sid&&intake.preparation.preparation.preparation_rule.id===active.items[0].id,'saved rule selected by intake, not task fixture');
  if(hooks.beforeOpen){const swapped=await hooks.beforeOpen({page,sid,intake});if(swapped){page=swapped.page;context=swapped.context;browser=swapped.browser;}}
  else{await page.locator('#tab-nacrt').click();await page.locator('#nc-overa-lista [data-stavka="'+sid+'"] button').first().click();}
  const field=kind==='expert'?'nalaz_id':kind==='court'?'sudski_dokument_id':'poruka_klijenta';
  await page.locator('#nc-dopuna-'+field).waitFor();
  await page.locator('#nc-dopuna').scrollIntoViewIfNeeded();await page.screenshot({path:join(SHOTS,'saved-rule-question.png'),fullPage:true});
  await page.reload();await page.locator('#nc-overa-lista [data-stavka="'+sid+'"] button').first().click();
  if(hooks.beforeSupplement)await hooks.beforeSupplement({page,sid});
  if(kind==='client')await page.locator('#nc-dopuna-'+field).fill('S15 SYNTHETIC novi zahtev za dokumentaciju; nepoznati datum ostaje pitanje.');
  else await page.locator('#nc-dopuna-'+field).selectOption(intake.preparation.preparation.preparation_rule.source_ids[0]);
  const continued=page.waitForResponse(r=>r.url().endsWith('/api/agents/run')&&r.request().method()==='POST');await page.locator('#nc-nastavi').click();check((await continued).status()===200,'S14 supplement');
  if(kind==='court'){
    await page.locator('#nc-dostava-nepoznata').waitFor({state:'visible'});await page.locator('#nc-dostava-nepoznata').check();
    const next=page.waitForResponse(r=>r.url().endsWith('/api/agents/run')&&r.request().method()==='POST');await page.locator('#nc-nastavi').click();check((await next).status()===200,'unknown service recorded');
  }
  const refresh=page.locator('#nc-dopuna button').filter({hasText:'Proveri sačuvano stanje'});
  // A fast server may already have opened the saved result. The transient
  // PROCESSING refresh control is optional; the saved draft is mandatory below.
  await Promise.any([refresh.waitFor({state:'visible'}),page.locator('#nc-tekst').waitFor({state:'visible'})]);
  if(await refresh.isVisible())await refresh.click();
  await page.locator('#nc-tekst').waitFor({state:'visible'});
  const prepared=await (await page.request.get(BASE+'/api/staging/'+sid,{headers:{Authorization:'Bearer tok-A'}})).json();
  check(prepared.preparation.state==='READY_FOR_REVIEW'&&prepared.preparation.preparation_rule.sha256===active.items[0].sha256,'rule version trace');
  const draft=await (await page.request.get(BASE+'/api/staging/'+prepared.preparation.result_id,{headers:{Authorization:'Bearer tok-A'}})).json();
  check(await page.locator('#nc-tekst').inputValue()===draft.tekst&&draft.status==='pending','actual saved draft');
  if(!['15.6','15.7','15.8'].includes(gate)){
    await page.locator('#nc-rule-info').waitFor({state:'visible'});
    check(draft.preparation_rule?.id===active.items[0].id,'draft rule identity separate from source/revision/style');
  }
  check(draft.tip===purpose,'correct confirmed family');
  if(kind==='expert')check(draft.expert_review.radnja==='pregled'&&draft.expert_review.structured.primedbe.length===0,'no automatic objections');
  if(kind==='court')check(draft.tekst.includes('NEIZRAČUNATO')&&draft.tekst.includes('NEPOZNATO'),'unknown service/deadline preserved');
  await page.locator('#nc-tekst').scrollIntoViewIfNeeded();await page.screenshot({path:join(SHOTS,'draft-for-review.png'),fullPage:true});
  await writeFile(join(SHOTS,'lifecycle-readback.json'),JSON.stringify({intake,prepared,draft},null,2));
  console.log('PASS S15 new UI intake resolved saved instruction; S14 question/supplement and saved draft');
  if(hooks.afterDraft)await hooks.afterDraft({page,prepared,draft,active});

  if(gate.startsWith('15.14')){
    const initial=draft.tekst;const additions=['\nS15 ADVOKAT: prva izmena; tačno.','\nS15 ADVOKAT: druga izmena — pitanje?'];
    for(const text of additions){
      await page.locator('#nc-tekst').fill(await page.locator('#nc-tekst').inputValue()+text);
      const save=page.waitForResponse(r=>r.url().endsWith('/tekst')&&r.request().method()==='PATCH');await page.locator('#nc-sacuvaj').click();check((await save).status()===200,'lawyer edit saved');
    }
    const resultId=prepared.preparation.result_id;await page.reload();await page.locator('#nc-overa-lista [data-stavka="'+resultId+'"] button').first().click();await page.locator('#nc-tekst').waitFor({state:'visible'});
    const exact=initial+additions.join('');check(await page.locator('#nc-tekst').inputValue()===exact,'both edits/reload');
    await page.locator('#nc-n06-poredjenje summary').click();await page.locator('#nc-revision-choice').selectOption('1');check(await page.locator('#nc-n06-poredjenje pre').innerText()===initial,'compare original saved revision');
    await page.locator('#nc-revision-choice').selectOption('3');check(await page.locator('#nc-n06-poredjenje pre').innerText()===exact,'compare selected revision');
    await page.locator('#nc-tekst').scrollIntoViewIfNeeded();await page.screenshot({path:join(SHOTS,'two-edits-compare-reload.png'),fullPage:true});
    const download=page.waitForEvent('download');await page.locator('#nc-docx').click();const file=await download;check(!(await file.failure()),'DOCX');await file.saveAs(join(SHOTS,'s15-'+kind+'.docx'));await writeFile(join(SHOTS,'s15-'+kind+'.expected.txt'),exact,'utf8');
    const selected=await (await page.request.get(BASE+'/api/staging/'+resultId,{headers:{Authorization:'Bearer tok-A'}})).json();check(selected.rev===3&&selected.tekst===exact&&selected.preparation_rule.id===active.items[0].id,'API/DOM/rule/version exact');
    const target=await (await page.request.get(BASE+'/__s14/correction-target')).json();
    const corrected=await page.request.post(BASE+'/api/smart-intake/entities/'+target.entity_id+'/correct',{headers:{Authorization:'Bearer tok-A'},data:{corrected_value:'S15 SYNTHETIC nova informacija v2',reason:'S15 source-change regression'}});
    check(corrected.status()===200,'source correction');
    await page.reload();await page.locator('#nc-overa-lista [data-stavka="'+resultId+'"] button').first().click();await page.locator('#nc-tekst').waitFor({state:'visible'});
    check(await page.locator('#nc-tekst').inputValue()===exact&&await page.locator('#nc-tekst').getAttribute('readonly')!==null,'source stale preserves both edits');
    const stale=await (await page.request.get(BASE+'/api/staging/'+resultId,{headers:{Authorization:'Bearer tok-A'}})).json();
    check((stale.client_reply||stale.expert_review||stale.court_notice).stanje_izvora==='PROMENJEN_ILI_NEDOSTUPAN'&&stale.rev===3,'stale source readback');
    await page.locator('#nc-tekst').scrollIntoViewIfNeeded();await page.screenshot({path:join(SHOTS,'source-stale-preserved.png'),fullPage:true});
    await writeFile(join(SHOTS,'final-readback.json'),JSON.stringify({selected,stale,rule:active.items[0],preparation:prepared.preparation,source_change:target.entity_id},null,2));
    check(!external.length&&!jsErrors.length,'no outbound or JavaScript errors');
    console.log('PASS S15 '+kind+' rule activation/new input/S14/two edits/compare/reload/DOCX/source stale exact');
  }
}
