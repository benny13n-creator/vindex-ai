import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {chromium} from 'playwright';
const base=process.env.S10_BASE,out=process.env.S10_EVIDENCE;
assert.equal(new URL(base).hostname,'127.0.0.1');await mkdir(out,{recursive:true});
const state=async()=>await(await fetch(base+'/__instruction/state')).json();
const initial=await state(),scenario=initial.scenario;
assert.ok(['amount-only','appendix-only'].includes(scenario));
assert.equal(initial.current.rev,2);assert.equal(initial.revision_double_calls,0);
const command=scenario==='amount-only'?'Promeni samo iznos sa 18.000 na 20.000. Sačuvaj napomenu.':'Dodaj Prilog B. Ostali tekst i napomenu ne menjaj.';
const expected=scenario==='amount-only'?initial.current.tekst.replace('18.000','20.000'):
 initial.current.tekst.replace('Dokument nije poslat.','Potrebno je pribaviti Prilog B. Dokument nije poslat.');
let browser,page;const writes=[],external=[];
try{
 browser=await chromium.launch({args:['--disable-background-networking','--disable-component-update','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
 const context=await browser.newContext({viewport:{width:1440,height:1000},serviceWorkers:'block'});
 await context.route('**/*',r=>{const u=new URL(r.request().url());if(u.origin!==new URL(base).origin){external.push(u.origin);return r.abort();}if(r.request().method()!=='GET')writes.push({method:r.request().method(),path:u.pathname});return r.continue();});
 page=await context.newPage();await page.goto(base+'/__instruction');await page.click('#session');await page.click('#draft');
 await page.locator('#nc-instruction-text').waitFor();assert.ok(page.url().endsWith('/nacrt/'+initial.current.id));
 assert.equal(await page.locator('#nc-tekst').inputValue(),initial.current.tekst);
 await page.locator('#nc-instruction-text').fill(command);await page.locator('#nc-instruction button').click();
 await page.waitForFunction(async()=>{const s=await(await fetch('/__instruction/state')).json();return s.current.rev===3;});
 await page.reload();await page.locator('#nc-instruction-text').waitFor();
 const final=await state();
 await writeFile(join(out,'observed.json'),JSON.stringify({initial,command,expected_entire_text:expected,final},null,2));
 assert.equal(final.current.tekst,expected,'SAVED_TEXT_CHANGED_OUTSIDE_REQUESTED_SCOPE');
 assert.equal(await page.locator('#nc-tekst').inputValue(),expected);
 assert.equal(final.current.id,initial.current.id);assert.equal(final.current.rev,initial.current.rev+1);
 assert.ok(expected.includes('Advokatska napomena ostaje.'));
 assert.equal(final.current.revisions.length,initial.current.revisions.length+1);
 assert.deepEqual(final.current.revisions.slice(0,-1),initial.current.revisions);
 assert.equal(final.revision_double_calls,1);assert.equal(final.first_double_calls,1);
 assert.equal(final.smtp_attempts,0);assert.equal(final.network.unexpected_outbound_attempts,0);
 assert.equal(external.length,0);assert.deepEqual(writes,[{method:'POST',path:'/api/staging/'+initial.current.id+'/instruction'}]);
 await page.locator('#nc-tekst').scrollIntoViewIfNeeded();await page.screenshot({path:join(out,'saved-revision3.png')});
 const proof={status:'PASS_SYNTHETIC',scenario,whole_saved_text_equal:true,same_id:true,
  base_rev:initial.current.rev,target_rev:final.current.rev,one_new_revision:true,note_preserved:true,
  revision_double_calls:final.revision_double_calls,writes,external_requests:external.length,
  scope:final.scope};
 await writeFile(join(out,'browser-proof.json'),JSON.stringify(proof,null,2));console.log(JSON.stringify(proof));
}catch(error){if(page)await page.screenshot({path:join(out,'failure.png')});throw error;}
finally{await browser?.close();}
