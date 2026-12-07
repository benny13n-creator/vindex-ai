import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {chromium} from 'playwright';
const base=process.env.S10_BASE, out=process.env.S10_EVIDENCE;
assert.ok(base&&out);assert.equal(new URL(base).hostname,'127.0.0.1');await mkdir(out,{recursive:true});
const state=async()=>await (await fetch(base+'/__question/state')).json();
const initial=await state();assert.equal(initial.preparation.state,'WAITING_INPUT');assert.equal(initial.draft_calls,0);
const selector='#nc-dopuna-'+(initial.question_field||'nalaz_id');
let browser,page;const external=[],writes=[];
try{
 browser=await chromium.launch({args:['--disable-background-networking','--disable-component-update','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
 const context=await browser.newContext({viewport:{width:1440,height:1000},serviceWorkers:'block',reducedMotion:'reduce'});
 await context.route('**/*',r=>{const u=new URL(r.request().url());if(u.origin!==new URL(base).origin){external.push(u.origin);return r.abort();}if(r.request().method()!=='GET')writes.push(u.pathname);return r.continue();});
 page=await context.newPage();await page.goto(base+'/__question');await page.click('#session');await page.click('#draft');
 await page.locator(selector).waitFor();assert.equal(await page.locator(selector).inputValue(),'');
 assert.equal((await state()).draft_calls,0);assert.equal(writes.length,0);
 await page.screenshot({path:join(out,'waiting-desktop.png'),fullPage:true});
 await page.reload();await page.locator(selector).waitFor();
 await page.selectOption(selector,initial.selected_source);await page.click('#nc-nastavi');
 // The ordinary continuation is background work. Observe its canonical commit,
 // then reopen; do not pretend the POST response already contains a result.
 await page.waitForFunction(async()=>{const r=await fetch('/__question/state');return (await r.json()).preparation.state==='READY_FOR_REVIEW';});
 await page.reload();
 await page.locator('#nc-tekst').waitFor({state:'visible'});
 assert.ok((await page.locator('#nc-tekst').inputValue()).trim());
 const current=await state();assert.equal(current.preparation.state,'READY_FOR_REVIEW');assert.equal(current.draft_calls,1);assert.equal(current.staging_count,2);
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:join(out,'ready-mobile.png'),fullPage:true});
 await page.reload();await page.locator('#nc-tekst').waitFor({state:'visible'});
 const final=await state();assert.equal(final.preparation.result_id,current.preparation.result_id);assert.equal(final.draft_calls,1);
 assert.ok(final.beni.items.some(x=>x.task_id===initial.preparation_id&&x.state==='READY_FOR_REVIEW'));
 assert.equal(final.smtp_attempts,0);assert.equal(final.network.unexpected_outbound_attempts,0);assert.equal(external.length,0);assert.deepEqual(writes,['/api/agents/run']);
 const proof={outcome:'PASS',scope:final.scope,question_field:initial.question_field||'nalaz_id',known_message_preserved:!initial.preparation.request.poruka_klijenta||final.preparation.request.poruka_klijenta===initial.preparation.request.poruka_klijenta,waiting_survived_reload:true,explicit_source_choice:true,same_result_after_reload:true,draft_calls:final.draft_calls,staging_rows:final.staging_count,writes,external_requests:external.length,network:final.network,viewports:[1440,390]};
 assert.equal(proof.known_message_preserved,true);
 await writeFile(join(out,'browser-proof.json'),JSON.stringify(proof,null,2));console.log(JSON.stringify(proof));
}catch(e){if(page)await page.screenshot({path:join(out,'failure.png'),fullPage:true});throw e;}
finally{await browser?.close();}
