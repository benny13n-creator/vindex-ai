import {join} from 'node:path';
export async function runOffice({page,fixture,BASE,SHOTS,gate,apiRequests,external,jsErrors}){
 if(!fixture.s08)throw new Error('Missing actual office fixture');
 await page.locator('#ag-office summary').click();await page.locator('#office-refresh').click();await page.locator('#office-candidates input').first().waitFor();
 const rows=fixture.s08.examples.pregled_nalaza;
 for(const row of rows)await page.locator('#office-candidates input[value="'+row.id+'"]').check();
 await page.locator('#office-reviewed').check();await page.locator('#office-add').click();
 await page.waitForFunction(()=>document.querySelectorAll('#office-approved li').length===3);
 if(external.length||jsErrors.length)throw new Error('Unexpected egress/JS error');
 await page.locator('#office-approved').scrollIntoViewIfNeeded();await page.screenshot({path:join(SHOTS,'08.2-approved-examples.png'),fullPage:true});
 if(gate!=='08.2'){
  await page.locator('#office-propose').click();await page.waitForFunction(()=>document.querySelector('#office-profile-preview').textContent.includes('PROPOSED'));
  const t=await page.locator('#office-profile-preview').innerText();if(!t.includes('NIJE AKTIVAN')||t.includes('NEPROVERENA_PRESUDA'))throw new Error('Unconfirmed/contaminated profile');
  await page.locator('#office-profile-preview').scrollIntoViewIfNeeded();await page.screenshot({path:join(SHOTS,'08.3-passive-proposal.png'),fullPage:true});
  console.log('PASS 08.3 real UI displays passive OFFICE style-only proposal and3 reviewed source references');
 }
 const profiles={};
 if(Number(gate.split('.')[1])>=4){
  if(gate==='08.4'||gate==='08.8'){
   await page.locator('#office-reject').click();await page.waitForFunction(()=>document.querySelector('#ag-office').currentProfile?.state==='REJECTED');
   await page.screenshot({path:join(SHOTS,'08.4-rejected-proposal.png'),fullPage:true});
   await page.locator('#office-propose').click();await page.waitForFunction(()=>document.querySelector('#ag-office').currentProfile?.state==='PROPOSED'&&document.querySelector('#ag-office').currentProfile.version===2);
  }
  await page.locator('#office-confirm').click();await page.waitForFunction(()=>document.querySelector('#office-profile-preview').textContent.includes('CONFIRMED'));
  await page.locator('#office-profile-preview').scrollIntoViewIfNeeded();await page.screenshot({path:join(SHOTS,'08.4-active-rule.png'),fullPage:true});
  profiles.pregled_nalaza=await page.evaluate(()=>document.querySelector('#ag-office').currentProfile);
  if(gate==='08.4'){
   await page.locator('#office-revoke').click();await page.waitForFunction(()=>document.querySelector('#office-profile-preview').textContent.includes('REVOKED'));
   await page.screenshot({path:join(SHOTS,'08.4-revoked-rule.png'),fullPage:true});
   const peer=await page.context().newPage();await peer.goto(BASE+'/__n10/fixture');
   await peer.evaluate(()=>localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:'tok-B',refresh_token:'synthetic-B',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'uid-B'}})));
   await page.waitForFunction(()=>window.VxSesija.stanje().korisnik==='uid-B');
   const stale=await page.evaluate(()=>({text:document.querySelector('#office-profile-preview').textContent,id:document.querySelector('#ag-office').currentProfile?.id}));
   if(stale.text||stale.id)throw new Error('OFFICE stale session retained prior office profile');
   await peer.close();console.log('PASS 08.4 session switch clears OFFICE state');
  }
  console.log('PASS 08.4 explicit OFFICE confirmation/revocation uses actual API and distinct draft/rule labels');
 }
 if(Number(gate.split('.')[1])>=5){
  for(const purpose of ['odgovor_klijentu','pregled_sudskog_poziva']){
   await page.locator('#office-refresh').click();await page.locator('#office-candidates input[value="'+fixture.s08.examples[purpose][0].id+'"]').waitFor();
   for(const row of fixture.s08.examples[purpose])await page.locator('#office-candidates input[value="'+row.id+'"]').check();
   if(await page.locator('#office-candidates input:checked').count()!==3)throw new Error('Refresh lost selected examples');
   await page.locator('#office-reviewed').check();const count=await page.locator('#office-approved li').count();await page.locator('#office-add').click();await page.waitForFunction(n=>document.querySelectorAll('#office-approved li').length===n,count+3);
   await page.locator('#office-purpose').selectOption(purpose);await page.locator('#office-propose').click();await page.waitForFunction(p=>document.querySelector('#ag-office').currentProfile?.purpose===p&&document.querySelector('#ag-office').currentProfile?.state==='PROPOSED',purpose);
   await page.locator('#office-confirm').click();await page.waitForFunction(()=>document.querySelector('#ag-office').currentProfile?.state==='CONFIRMED');
   profiles[purpose]=await page.evaluate(()=>document.querySelector('#ag-office').currentProfile);
  }
  for(const purpose of ['odgovor_klijentu','pregled_nalaza','pregled_sudskog_poziva']){
   const req=fixture.s08.tasks[purpose];
   await page.goto(BASE+'/app#/predmeti/'+req.predmet_id);await page.reload();await page.locator('#tab-pitanje').click();
   if(purpose==='odgovor_klijentu'){await page.locator('#ag-odgovor-klijentu').check();await page.locator('#ag-poruka-klijenta').fill(req.poruka_klijenta);}
   else if(purpose==='pregled_nalaza'){await page.locator('#ag-expert').check();await page.locator('#ag-expert-report option[value="'+req.nalaz_id+'"]').waitFor({state:'attached'});await page.locator('#ag-expert-report').selectOption(req.nalaz_id);}
   else{await page.locator('#ag-court').check();await page.locator('#ag-court-document option[value="'+req.sudski_dokument_id+'"]').waitFor({state:'attached'});await page.locator('#ag-court-document').selectOption(req.sudski_dokument_id);}
   await page.locator('#ag-zadatak').fill(req.task);
   if(!await page.locator('#ag-office').evaluate(h=>h.open))await page.locator('#ag-office summary').click();await page.locator('#office-refresh').click();
   await page.locator('#office-choice option[value="'+profiles[purpose].id+'"]').waitFor({state:'attached'});await page.locator('#office-choice').selectOption(profiles[purpose].id);await page.locator('#office-use').check();
   const sent=page.waitForResponse(r=>r.request().method()==='POST'&&r.url().endsWith('/api/agents/run'));
   await page.locator('#ag-posalji').click();const response=await sent;
   if(response.request().postDataJSON().office_profile_id!==profiles[purpose].id)throw new Error('Actual UI did not carry OFFICE identity');
   if(response.status()!==200)throw new Error('OFFICE task failed '+response.status()+' '+await response.text());const result=await response.json();
   await page.goto(BASE+'/app#/predmeti/'+req.predmet_id);await page.locator('#tab-nacrt').click();await page.locator('#nc-overa-lista button').filter({hasText:'Otvori i pregledaj'}).first().click();await page.locator('#nc-tekst').waitFor({state:'visible'});
   const value=await page.locator('#nc-tekst').inputValue();if(!value.startsWith('1. ')||value.includes('NEPROVERENA_PRESUDA'))throw new Error('Missing style or old fact transfer');
   if(!(await page.locator('#nc-office-info').innerText()).includes('verzija '+profiles[purpose].version))throw new Error('Missing OFFICE version');
   await page.locator('#nc-tekst').scrollIntoViewIfNeeded();await page.screenshot({path:join(SHOTS,'08.5-'+purpose+'-review.png'),fullPage:true});
   if(Number(gate.split('.')[1])>=6){
    await page.locator('#nc-n06-poredjenje summary').click();
    const peer=await page.context().newPage();await peer.goto(BASE+'/app#/predmeti/'+req.predmet_id);await peer.locator('#tab-nacrt').click();await peer.locator('#nc-overa-lista button').filter({hasText:'Otvori i pregledaj'}).first().click();await peer.locator('#nc-tekst').waitFor({state:'visible'});
    const changes=[' Advokat: proveriti tačnu dostavu pre postupanja.',' Advokat: sačuvati otvorena pitanja; bez slanja.'];
    for(let i=0;i<2;i++){
     const saved=await page.locator('#nc-tekst').inputValue();if(await page.locator('#nc-n06-poredjenje pre').innerText()!==saved)throw new Error('Compare not the stored prior revision');
     await page.locator('#nc-tekst').fill(saved+changes[i]);
     if(i===1)await page.screenshot({path:join(SHOTS,'08.6-'+purpose+'-compare.png'),fullPage:true});
     const patched=page.waitForResponse(r=>r.request().method()==='PATCH'&&r.url().endsWith('/tekst'));await page.locator('#nc-sacuvaj').click();if((await patched).status()!==200)throw new Error('Save failed');
     if(i===0){
      await peer.locator('#nc-tekst').fill('Stari tab pokušava prepisivanje.');const rejected=peer.waitForResponse(r=>r.request().method()==='PATCH'&&r.url().endsWith('/tekst'));await peer.locator('#nc-sacuvaj').click();if((await rejected).status()!==409)throw new Error('Stale tab overwrote saved text');
      await peer.close();
     }
    }
    const final=value+changes.join('');await page.reload();await page.locator('#nc-overa-lista button').filter({hasText:'Otvori i pregledaj'}).first().click();await page.locator('#nc-tekst').waitFor({state:'visible'});
    if(await page.locator('#nc-tekst').inputValue()!==final)throw new Error('Reload lost exact lawyer edits');
    const download=page.waitForEvent('download');await page.locator('#nc-docx').click();const file=await download;if(await file.failure())throw new Error('DOCX failed');await file.saveAs(join(SHOTS,'08.6-'+purpose+'.docx'));
    await page.screenshot({path:join(SHOTS,'08.6-'+purpose+'-reloaded.png'),fullPage:true});
   }
  }
  console.log('PASS 08.5 three unseen manual-intake API cases use UI-confirmed OFFICE profiles and existing V2 review');
 }
 if(gate==='08.8'){
  const headers={Authorization:'Bearer tok-A'},p=profiles.pregled_sudskog_poziva,req=fixture.s08.tasks.pregled_sudskog_poziva;
  const denied=await page.request.get(BASE+'/api/style/office/profiles',{headers:{Authorization:'Bearer tok-B'}});if(denied.status()!==200||(await denied.json()).profiles.length)throw new Error('Office B sees office A profiles');
  const previous=await page.locator('#nc-tekst').inputValue();
  const revoked=await page.request.post(BASE+'/api/style/office/profiles/'+p.id+'/revoke',{headers,data:{version:p.version,sha256:p.sha256}});if(revoked.status()!==200)throw new Error('Revoke failed');
  await page.reload();await page.locator('#nc-overa-lista button').filter({hasText:'Otvori i pregledaj'}).first().click();await page.locator('#nc-tekst').waitFor({state:'visible'});
  if(await page.locator('#nc-tekst').inputValue()!==previous||!(await page.locator('#nc-office-info').innerText()).includes('promenjeno/opozvano'))throw new Error('Revocation rewrote prior lawyer edits or hidden staleness');
  await page.screenshot({path:join(SHOTS,'08.8-revoked-preserved-lawyer-text.png'),fullPage:true});
  const next=await page.request.post(BASE+'/api/agents/run',{headers,data:{...req,task:req.task+' Explicit new review after OFFICE revocation.',office_profile_id:p.id}});if(next.status()!==200)throw new Error('Safe basic task failed');
  const draft=await page.request.get(BASE+'/api/staging/'+(await next.json()).staging_id,{headers});const row=await draft.json();
  if(row.office_profile?.state!=='BASE_FALLBACK'||row.tekst.startsWith('1. ')||row.court_notice.rok.krajnji_datum!==null)throw new Error('Revoked style revived or unknown deadline invented');
  await page.reload();await page.locator('#nc-overa-lista button').filter({hasText:'Otvori i pregledaj'}).first().click();await page.locator('#nc-tekst').waitFor({state:'visible'});
  if(!(await page.locator('#nc-office-info').innerText()).includes('Osnovni stil'))throw new Error('Basic fallback hidden');
  await page.screenshot({path:join(SHOTS,'08.8-basic-after-revocation.png'),fullPage:true});console.log('PASS 08.8 one-session3UI tasks; office B denied A; revoked old draft preserved; next actual API job visibly BASE_FALLBACK; unknown deadline remains unknown');
 }
 if(Number(gate.split('.')[1])>=7){
  await page.goto(BASE+'/__s08/evaluation');if(!(await page.locator('body').innerText()).includes('PASS_SYNTHETIC_STRUCTURE_WITH_CONTENT_PARITY'))throw new Error('Missing current paired API evidence');
  await page.screenshot({path:join(SHOTS,'08.7-paired-artifact-index.png'),fullPage:true});console.log('PASS 08.7 browser inspected current successful API paired artifact index, not human/model quality');
 }
 if(gate==='08.8'){
  const response=await page.request.get(BASE+'/__n10/state');if(response.status()!==200)throw new Error('Missing final runtime state');const state=await response.json();
  if(state.run_id!==fixture.run_id||state.external_attempts.length||external.length||jsErrors.length)throw new Error('Final OFFICE egress/run identity/JS violation');
  if(apiRequests.some(x=>/\/(kalendar|rocista|send-email|send_message|publish)(\/|$)/.test(x.path)))throw new Error('Unexpected outbound/calendar/publication route');
  console.log('PASS 08.8 final runtime identity and observed browser/app egress=0; no outbound/calendar/publication routes');
 }
 console.log('PASS 08.2 real UI selects/reviews three final examples; explicit style-only approval, not legal approval');
}
