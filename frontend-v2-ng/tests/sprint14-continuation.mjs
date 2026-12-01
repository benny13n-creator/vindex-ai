import {join} from 'node:path';
import {writeFile} from 'node:fs/promises';
import http from 'node:http';
const {chromium}=await import(process.env.VX_PLAYWRIGHT_MODULE||'playwright');
async function localRequest(url,method='GET',data=null){return await new Promise((resolve,reject)=>{
  const r=http.request(url,{method,headers:{Authorization:'Bearer tok-A','Content-Type':'application/json'}},res=>{let body='';res.on('data',b=>body+=b);res.on('end',()=>resolve({status:res.statusCode,json:JSON.parse(body)}));});r.on('error',reject);r.end(data?JSON.stringify(data):undefined);
});}
export async function runContinuation({page,fixture,BASE,SHOTS,external,jsErrors,gate,kind='client'}){
  const assert=(v,msg)=>{if(!v)throw new Error('S14 '+msg);};
  let sourceChange=null;
  if(gate==='14.11'){
    await page.goto(BASE+'/app');
    const before=(await localRequest(BASE+'/api/predmeti')).json;
    await page.locator('#a1-dodaj').waitFor({state:'visible'});
    await page.screenshot({path:join(SHOTS,gate+'-home.png'),fullPage:true});
    const chooser=page.waitForEvent('filechooser');await page.locator('#a1-dodaj').click();await (await chooser).setFiles([]);
    const after=(await localRequest(BASE+'/api/predmeti')).json;
    assert(JSON.stringify(before)===JSON.stringify(after),'opening file picker created a matter');
    await page.locator('a[href="#/predmeti/'+fixture.predmet_id+'"]').first().click();
    await page.locator('#tab-pitanje').click();
  }
  if(kind==='client'){
    await page.locator('#ag-odgovor-klijentu').check();
    await page.locator('#ag-n10-profile-choice').selectOption('basic');
  }else{
    await page.locator(kind==='expert'?'#ag-expert':'#ag-court').check();
    await page.locator(kind==='expert'?'#ag-expert-report':'#ag-court-document').selectOption('');
  }
  const task='S14 SYNTHETIC: '+(kind==='client'?'pripremi odgovor klijentu':kind==='expert'?'pregledaj nalaz bez automatskih primedaba':'pregledaj poziv; nepoznata dostava i pravni osnov ostaju pitanje')+' uz izvore i pitanja, bez slanja.';
  await page.locator('#ag-zadatak').fill(task);
  if(kind==='client')await page.locator('#ag-poruka-klijenta').fill('');
  const created=page.waitForResponse(r=>r.url().endsWith('/api/agents/run')&&r.request().method()==='POST');
  await page.locator('#ag-forma button[type=submit]').click();
  const response=await created;assert(response.status()===200,'initial task failed');
  const first=await response.json();assert(first.preparation?.state==='WAITING_INPUT','no persisted question');
  const sid=first.staging_id;
  await page.locator('#tab-nacrt').click();
  await page.locator('#nc-overa-lista [data-stavka="'+sid+'"] button').first().click();
  if(gate==='14.11')assert((await page.locator('#nc-overa-lista [data-stavka="'+sid+'"]').innerText()).includes('Čeka dopunu'),'waiting status hidden');
  const field=kind==='client'?'poruka_klijenta':kind==='expert'?'nalaz_id':'sudski_dokument_id';
  await page.locator('#nc-dopuna-'+field).waitFor();
  assert(!(await page.locator('#nc-odobri').isVisible()),'waiting input looked like approval');
  await page.locator('#nc-dopuna').scrollIntoViewIfNeeded();
  await page.screenshot({path:join(SHOTS,gate+'-question.png'),fullPage:true});
  if(gate.startsWith('14.13')){
    await page.setViewportSize({width:390,height:844});await page.locator('#nc-dopuna').scrollIntoViewIfNeeded();
    const width=await page.evaluate(()=>({width:innerWidth,scroll:document.documentElement.scrollWidth}));assert(width.scroll<=width.width,'clarification overflows at390px');
    await page.screenshot({path:join(SHOTS,gate+'-question-390.png'),fullPage:true});await page.setViewportSize({width:1440,height:1000});
  }
  await page.reload();
  await page.locator('#nc-overa-lista [data-stavka="'+sid+'"] button').first().click();
  if(kind==='client')await page.locator('#nc-dopuna-'+field).fill('S14 SYNTHETIC: molim odgovor o dokumentaciji ovog predmeta. Nepoznata informacija ostaje pitanje.');
  else await page.locator('#nc-dopuna-'+field).selectOption({label:kind==='expert'?'s05-nalaz.pdf':'s06-synthetic-notice.pdf'});
  const continued=page.waitForResponse(r=>r.url().endsWith('/api/agents/run')&&r.request().method()==='POST');
  await page.locator('#nc-nastavi').click();
  assert((await continued).status()===200,'saved supplement failed');
  if(gate==='14.10'){
    let before;
    for(let i=0;i<40;i++){before=(await localRequest(BASE+'/__s14/background-state')).json;if(before.entered)break;await new Promise(r=>setTimeout(r,25));}
    assert(before.entered&&!before.released&&before.preparations.find(p=>p.id===sid)?.state==='PROCESSING','background did not enter controlled barrier');
    await page.context().browser().close();
    await localRequest(BASE+'/__s14/release','POST');
    let after;
    for(let i=0;i<80;i++){after=(await localRequest(BASE+'/__s14/background-state')).json;if(after.preparations.find(p=>p.id===sid)?.state==='READY_FOR_REVIEW')break;await new Promise(r=>setTimeout(r,25));}
    const completed=after.preparations.find(p=>p.id===sid);assert(completed?.result_id&&completed.state==='READY_FOR_REVIEW','server failed without browser');
    const count=after.model_calls;
    const replay=await localRequest(BASE+'/api/agents/run','POST',{task:'',nastavak_id:sid,nastavak_rev:first.preparation.rev,dopuna:{poruka_klijenta:'S14 SYNTHETIC: molim odgovor o dokumentaciji ovog predmeta. Nepoznata informacija ostaje pitanje.'}});
    assert(replay.status===200,'same answer replay rejected');
    assert((await localRequest(BASE+'/__s14/background-state')).json.model_calls===count,'replay regenerated');
    const reopened=await chromium.launch({headless:true,args:['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1']});
    try{
      const context=await reopened.newContext({viewport:{width:1440,height:1000}});
      await context.route('**/*',r=>{const u=new URL(r.request().url());if(!['127.0.0.1','localhost'].includes(u.hostname)){external.push(u.hostname);return r.abort();}return r.continue();});
      await context.addInitScript(()=>localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:'tok-A',refresh_token:'synthetic',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'uid-A'}})));
      const fresh=await context.newPage();await fresh.goto(BASE+'/app#/predmeti/'+fixture.predmet_id+'/nacrt');
      await fresh.locator('#nc-overa-lista [data-stavka="'+completed.result_id+'"] button').first().click();await fresh.locator('#nc-tekst').waitFor({state:'visible'});
      assert((await fresh.locator('#nc-tekst').inputValue()).length>20,'reopened result missing');
      await fresh.locator('#nc-tekst').scrollIntoViewIfNeeded();await fresh.screenshot({path:join(SHOTS,gate+'-reopened.png'),fullPage:true});
      await writeFile(join(SHOTS,'report.json'),JSON.stringify({gate,browser_closed_while_processing:true,server_completion_after_close:true,result_id:completed.result_id,model_calls_before_replay:count,model_calls_after_replay:count,run_id:after.run_id,external_attempts:external},null,2));
    }finally{await reopened.close();}
    console.log('PASS S14 browser process closed at model barrier; server completed; new browser read same result; replay made zero new model calls');return;
  }
  if(kind==='court'){
    await page.locator('#nc-dostava-nepoznata').check();
    await page.locator('#nc-nastavi').click();
  }
  await page.locator('#nc-dopuna button').filter({hasText:'Proveri sačuvano stanje'}).waitFor({state:'visible'});
  await page.locator('#nc-dopuna button').filter({hasText:'Proveri sačuvano stanje'}).click();
  await page.locator('#nc-tekst').waitFor({state:'visible'});
  const body=await page.locator('#nc-tekst').inputValue();assert(body.length>20,'missing saved draft');
  const result=await page.request.get(BASE+'/api/staging/'+sid,{headers:{Authorization:'Bearer tok-A'}});
  const saved=(await result.json()).preparation;
  assert(saved.state==='READY_FOR_REVIEW'&&saved.original_request.task===task&&saved.answers.length===(kind==='court'?2:1),'task/source/answer identity');
  if(kind==='expert')assert(body.includes('Pitanja')&&!body.includes('PRIMEDBE:'),'unsupported expert objections');
  if(kind==='court')assert(body.includes('NEIZRAČUNATO')&&body.includes('NEPOZNATO'),'invented service/deadline');
  if(gate==='14.12'){
    await localRequest(BASE+'/__s14/model-unavailable','POST');
    const failed=await localRequest(BASE+'/api/agents/run','POST',{agent:'drafting',namena:'odgovor_klijentu',predmet_id:fixture.predmet_id,task,sacuvaj_pripremu:true,poruka_klijenta:'S14 SYNTHETIC potvrđen zahtev, poznati izvori, bez slanja.'});
    assert(failed.status===200,'controlled error request rejected');
    const failedId=failed.json.staging_id;let state;
    for(let i=0;i<80;i++){state=(await localRequest(BASE+'/api/staging/'+failedId)).json.preparation;if(state.state==='ERROR')break;await new Promise(r=>setTimeout(r,25));}
    assert(state.state==='ERROR'&&state.retry_allowed&&!state.result_id,'error falsely completed');
    const failedRev=state.rev;
    await page.reload();await page.locator('#nc-overa-lista [data-stavka="'+failedId+'"] button').first().click();await page.locator('#nc-ponovi').waitFor({state:'visible'});
    assert(!(await page.locator('#nc-odobri').isVisible())&&!(await page.locator('#nc-docx').isVisible()),'missing result allowed approval/export');
    await page.locator('#nc-dopuna').scrollIntoViewIfNeeded();await page.screenshot({path:join(SHOTS,gate+'-error.png'),fullPage:true});
    await localRequest(BASE+'/__s14/model-available','POST');
    await page.locator('#nc-ponovi').click();await page.locator('#nc-dopuna button').filter({hasText:'Proveri sačuvano stanje'}).click();await page.locator('#nc-tekst').waitFor({state:'visible'});
    const retry=await localRequest(BASE+'/api/agents/run','POST',{task:'',nastavak_id:failedId,nastavak_rev:failedRev,dopuna:{retry:true}});assert(retry.status===200,'retry replay failed');
    const counters=(await localRequest(BASE+'/__s14/model-available','POST')).json;assert(counters.attempts===3,'replay duplicated model work');
    await page.locator('#nc-tekst').scrollIntoViewIfNeeded();await page.screenshot({path:join(SHOTS,gate+'-recovered.png'),fullPage:true});
  }
  if(gate==='14.8'||gate.startsWith('14.13')){
    const additions=['\nS14 ADVOKAT: prva izmena; tačno.','\nS14 ADVOKAT: druga izmena — pitanje?'];
    for(const addition of additions){
      const before=await page.locator('#nc-tekst').inputValue();
      await page.locator('#nc-tekst').fill(before+addition);
      const patch=page.waitForResponse(r=>r.url().endsWith('/tekst')&&r.request().method()==='PATCH');
      await page.locator('#nc-sacuvaj').click();assert((await patch).status()===200,'lawyer edit failed');
    }
    await page.reload();await page.locator('#nc-overa-lista [data-stavka="'+saved.result_id+'"] button').first().click();
    await page.locator('#nc-tekst').waitFor({state:'visible'});
    assert(await page.locator('#nc-tekst').inputValue()===body+additions.join(''),'edits lost on reload');
    await page.locator('#nc-n06-poredjenje summary').click();
    await page.locator('#nc-revision-choice').selectOption('1');
    assert(await page.locator('#nc-n06-poredjenje pre').innerText()===body,'historical revision unavailable');
    if(gate.startsWith('14.13')){
      await page.locator('#nc-revision-choice').selectOption('3');
      assert(await page.locator('#nc-n06-poredjenje pre').innerText()===body+additions.join(''),'selected saved revision differs');
      await page.locator('#nc-tekst').scrollIntoViewIfNeeded();await page.locator('#nc-tekst').evaluate(e=>{e.scrollTop=e.scrollHeight;});await page.screenshot({path:join(SHOTS,gate+'-compare-reload.png'),fullPage:true});
      const download=page.waitForEvent('download');await page.locator('#nc-docx').click();const file=await download;assert(!(await file.failure()),'DOCX failed');
      await file.saveAs(join(SHOTS,'s14-'+kind+'.docx'));await writeFile(join(SHOTS,'s14-'+kind+'.expected.txt'),body+additions.join(''),'utf8');
      const current=(await localRequest(BASE+'/api/staging/'+saved.result_id)).json;assert(current.rev===3&&current.tekst===body+additions.join(''),'DOM/API revision mismatch');
      await writeFile(join(SHOTS,'s14-'+kind+'-readback.json'),JSON.stringify(current,null,2));
    }
    const target=await (await page.request.get(BASE+'/__s14/correction-target')).json();
    const corrected=await page.request.post(BASE+'/api/smart-intake/entities/'+target.entity_id+'/correct',{headers:{Authorization:'Bearer tok-A'},data:{corrected_value:'S14 SYNTHETIC novi podatak v2',reason:'S14 SYNTHETIC dopuna izvora'}});
    assert(corrected.status()===200,'source supplement was not saved');
    await page.reload();await page.locator('#nc-overa-lista [data-stavka="'+saved.result_id+'"] button').first().click();
    await page.locator('#nc-tekst').waitFor({state:'visible'});
    assert(await page.locator('#nc-tekst').inputValue()===body+additions.join(''),'source change replaced edits');
    assert(await page.locator('#nc-tekst').getAttribute('readonly')!==null,'stale draft remained editable');
    const stale=(await localRequest(BASE+'/api/staging/'+saved.result_id)).json;
    const provenance=stale.client_reply||stale.expert_review||stale.court_notice;
    assert(provenance.stanje_izvora==='PROMENJEN_ILI_NEDOSTUPAN'&&stale.rev===3,'source freshness not reflected in app');
    sourceChange={entity_id:target.entity_id,stale:true,preserved_revision:3,preserved_both_edits:stale.tekst===body+additions.join('')};
    await page.locator('#nc-tekst').scrollIntoViewIfNeeded();
    await page.locator('#nc-tekst').evaluate(e=>{e.scrollTop=e.scrollHeight;});
    await page.screenshot({path:join(SHOTS,gate+'-stale-preserved.png'),fullPage:true});
  }
  const serverState=(await localRequest(BASE+'/__n10/state')).json;
  assert(!external.length&&!jsErrors.length&&!serverState.external_attempts.length,'egress or JS errors');
  await page.locator('#nc-tekst').scrollIntoViewIfNeeded();
  await page.screenshot({path:join(SHOTS,gate+'-resumed.png'),fullPage:true});
  await writeFile(join(SHOTS,'report.json'),JSON.stringify({gate,scenario:kind+'-CLARIFICATION',preparation_id:sid,result_id:saved.result_id,original_task_preserved:true,answers:saved.answers.length,state:saved.state,state_phase:'AFTER_INITIAL_RESUME',source_change:sourceChange,actual_app_path:true,external_attempts:external,server_external_attempts:serverState.external_attempts,js_errors:jsErrors},null,2));
  console.log('PASS S14 persisted question → reload → saved scoped supplement → actual background task → saved draft; model/auth/DB boundaries SYNTHETIC');
}
