import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {chromium} from 'playwright';
const base=process.env.S10_BASE||'http://127.0.0.1:61749';
const origin=new URL(base);assert.equal(origin.hostname,'127.0.0.1');assert.equal(origin.protocol,'http:');assert.ok(origin.port);
const out=process.env.S10_EVIDENCE;assert.ok(out);await mkdir(out,{recursive:true});
const initial=await (await fetch(base+'/__night/state')).json();assert.equal(initial.revision,1);assert.equal(initial.drafts,1);assert.equal(initial.first_model_double_calls,1);
const outside=[],writes=[],errors=[];let browser,page,context;
try{
 browser=await chromium.launch({args:['--disable-background-networking','--disable-component-update','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
 context=await browser.newContext({viewport:{width:1440,height:1000},serviceWorkers:'block',reducedMotion:'reduce'});
 await context.route('**/*',r=>{const u=new URL(r.request().url());if(u.origin!==origin.origin){outside.push(u.origin);return r.abort();}if(r.request().method()!=='GET')writes.push({method:r.request().method(),path:u.pathname});return r.continue();});
 page=await context.newPage();page.on('pageerror',e=>errors.push(e.name));page.setDefaultTimeout(15000);
 await page.goto(base+'/__night');await page.click('#session');await page.click('#draft');
 await page.locator('#nc-instruction-text').waitFor();
 assert.ok(page.url().endsWith('/nacrt/'+initial.draft));assert.ok((await page.locator('#nc-tekst').inputValue()).includes('18.000'));assert.equal(writes.length,0);
 await page.screenshot({path:join(out,'first-draft-desktop.png'),fullPage:true});
 const note='Advokatska napomena ostaje.';
 const value=await page.locator('#nc-tekst').inputValue();await page.locator('#nc-tekst').fill(value+'\n'+note);await page.click('#nc-sacuvaj');
 await page.waitForFunction(()=>document.querySelector('#nc-sacuvaj')&&!document.querySelector('#nc-sacuvaj').disabled);
 // Read the canonical route, not browser state, to establish the saved base.
 let saved=await (await fetch(base+'/__night/state')).json();assert.equal(saved.revision,2);assert.ok(saved.text.includes(note));
 await page.locator('#nc-instruction-text').fill('Ispravi iznos na 20.000 i dodaj obavezu da se pribavi Prilog B. Sacuvaj napomenu.');
 await page.locator('#nc-instruction button').click();
 await page.waitForFunction(()=>document.querySelector('#nc-tekst').value.includes('20.000')&&document.querySelector('#nc-tekst').value.includes('Prilog B'));
 const finalText=await page.locator('#nc-tekst').inputValue();assert.ok(finalText.includes(note));
 await page.locator('#nc-n06-poredjenje summary').click();await page.selectOption('#nc-revision-choice','1');
 await page.locator('#nc-n06-poredjenje pre').filter({hasText:'18.000'}).waitFor();assert.ok((await page.locator('#nc-n06-poredjenje pre').innerText()).includes('20.000'));
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:join(out,'corrected-mobile.png'),fullPage:true});
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.reload();await page.locator('#nc-instruction-text').waitFor();assert.equal(await page.locator('#nc-tekst').inputValue(),finalText);
 const final=await (await fetch(base+'/__night/state')).json();assert.equal(final.draft,initial.draft);assert.equal(final.revision,3);assert.equal(final.drafts,1);assert.equal(final.revision_double_calls,1);assert.equal(final.smtp_attempts,0);assert.equal(final.network.unexpected_outbound_attempts,0);assert.equal(final.network.external_connections_permitted,0);
 assert.equal(writes.length,2);assert.equal(writes[0].method,'PATCH');assert.ok(writes[1].path.endsWith('/instruction'));assert.equal(outside.length,0);assert.equal(errors.length,0);
 const proof={outcome:'PASS',scope:'actual local V2 and API/writer; synthetic Auth/DB/model doubles; not real Gmail/GoTrue/PG or Bojan acceptance',initial_revision:initial.revision,final_revision:final.revision,same_draft:final.draft===initial.draft,note_preserved:final.text.includes(note),first_double_calls:final.first_model_double_calls,revision_double_calls:final.revision_double_calls,writes,viewports:[1440,390],external_browser_requests:outside.length,server_network:final.network,physical_iPhone:'NOT_RUN',Bojan_acceptance:'NOT_RUN'};
 await writeFile(join(out,'browser-proof.json'),JSON.stringify(proof,null,2));console.log(JSON.stringify(proof));
}catch(e){if(page){await page.screenshot({path:join(out,'failure.png'),fullPage:true});await writeFile(join(out,'failure-body.txt'),await page.locator('body').innerText());}throw e;}
finally{await context?.close();await browser?.close();console.log('S10_OWN_BROWSER_CLOSED');}
