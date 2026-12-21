import assert from 'node:assert/strict';
import {readFile,mkdir} from 'node:fs/promises';
import {chromium} from 'playwright';
import {start,token,authKey} from './fixtures/night01-intake.mjs';
const out=process.env.NIGHT01_EVIDENCE;if(!out)throw Error('NIGHT01_EVIDENCE required');await mkdir(out,{recursive:true});
const f=await start({summons:true});const browser=await chromium.launch();const ctx=await browser.newContext();const outside=[];
await ctx.route('**/*',r=>{if(new URL(r.request().url()).hostname!=='127.0.0.1'){outside.push('blocked');return r.abort();}return r.continue();});
await ctx.addInitScript(([k,t])=>localStorage.setItem(k,JSON.stringify({access_token:t,refresh_token:'synthetic',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'syntheticA'}})),[authKey,token]);
const p=await ctx.newPage();
try{
  await p.goto('http://127.0.0.1:'+f.port+'/?rezim=live#/predmeti/'+f.matters[0].id+'/prijem');
  await p.setInputFiles('#pd-fajlovi',{name:'summons.pdf',mimeType:'application/pdf',buffer:await readFile(new URL('../../tests/fixtures/night01/summons.pdf',import.meta.url))});await p.click('#pd-otpremi');
  await p.getByRole('heading',{name:'Sudski poziv — predlog za pregled',exact:true}).waitFor();
  const block=p.locator('.intake__source-review');
  const text=await block.innerText();
  assert.match(text,/2030-03-15 · 10:30 · prostorija 2/);
  assert.match(text,/Nije zakazano ovim pregledom/);
  const relative=await block.locator('.notice').innerText();
  assert.match(relative,/8 dana od prijema/);assert.match(relative,/Datum dostave nije potvrđen/);
  assert.match(relative,/Kalendarski datum nije izračunat/);assert(!/20\d{2}/.test(relative));
  await block.screenshot({path:out+'/B3-summons.png'});
  await p.reload();await block.waitFor();assert.equal(await block.innerText(),text);
  assert(!f.zahtevi.some(r=>r.metod==='POST'&&/rocista|kalendar|potvrdi/.test(r.putanja)));
  assert.equal(f.decisions.length,0);assert.equal(outside.length,0);assert.equal(f.calls.model,0);assert.equal(f.calls.ocr,0);
  console.log('PASS B3 V2: source-bound summons/hearing proposal, relative receipt text without computed date, stable refresh, no decisions/calendar writes or external calls; HTTP/Auth/DB doubles.');
}catch(e){await p.screenshot({path:out+'/B3-FAIL.png',fullPage:true});throw e;}
finally{await ctx.close();await browser.close();await f.zatvori();}
