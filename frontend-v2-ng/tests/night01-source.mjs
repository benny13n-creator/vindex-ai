import assert from 'node:assert/strict';
import {mkdir,readFile} from 'node:fs/promises';
import {chromium} from 'playwright';
import {start,token,authKey} from './fixtures/night01-intake.mjs';
const out=process.env.NIGHT01_EVIDENCE;if(!out)throw Error('NIGHT01_EVIDENCE required');await mkdir(out,{recursive:true});
const f=await start({sources:true});const browser=await chromium.launch();const ctx=await browser.newContext();const outside=[];
await ctx.route('**/*',r=>{if(new URL(r.request().url()).hostname!=='127.0.0.1'){outside.push('blocked');return r.abort();}return r.continue();});
await ctx.addInitScript(([k,t])=>localStorage.setItem(k,JSON.stringify({access_token:t,refresh_token:'synthetic',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'syntheticA'}})),[authKey,token]);
const page=await ctx.newPage();
try{
  await page.goto('http://127.0.0.1:'+f.port+'/?rezim=live#/predmeti/'+f.matters[0].id+'/prijem');
  await page.setInputFiles('#pd-fajlovi',{name:'synthetic.pdf',mimeType:'application/pdf',buffer:await readFile(new URL('../../tests/fixtures/night01/pages.pdf',import.meta.url))});
  await page.click('#pd-otpremi');
  const court=page.locator('.intake__value[data-polje=court]');
  await court.getByRole('button',{name:'Prikaži stranu 2 originala',exact:true}).click({timeout:4000});
  const frame=page.getByRole('img',{name:'Original — strana 2',exact:true});await frame.waitFor();
  assert.match(await frame.getAttribute('src'),/^blob:/);
  assert.equal(await court.getByRole('button',{name:'Prikaži stranu 2 originala',exact:true}).isEnabled(),true,'source page action must unlock after rendering');
  assert(await frame.evaluate(img=>img.naturalWidth>0&&img.naturalHeight>0&&img.complete));
  const number=page.locator('.intake__value[data-polje=case_number]');
  assert.match(await number.innerText(),/tačna lokacija nije potvrđena/);
  assert.match(await number.innerText(),/predlog, nije potvrđeno/);
  assert.equal(await number.getByRole('button',{name:/Prikaži stranu/}).count(),0);
  assert.equal(f.calls.original,1);assert.equal(f.calls.ocr,0);assert.equal(f.calls.model,0);
  await frame.evaluate(img=>img.scrollIntoView({block:'start'}));
  await frame.screenshot({path:out+'/B2-page2-pixels.png'});
  await page.screenshot({path:out+'/B2-original-page.png',fullPage:true});
  // A mismatched body/header must remove the previous preview and not show a
  // fresh page. No retry, no original replacement and no fact confirmation.
  await page.route('**/original/pages/2',async r=>r.fulfill({status:200,headers:{'Content-Type':'image/png','X-Vindex-Original-SHA256':'b'.repeat(64)},body:await readFile(new URL('../../tests/fixtures/night01/page2.png',import.meta.url))}));
  await court.getByRole('button',{name:'Prikaži stranu 2 originala',exact:true}).click();
  await page.getByText('Strana nije prikazana:',{exact:false}).waitFor();
  assert.equal(await frame.count(),0);
  const job=Object.values(f.owner.poslovi)[0];job.dokument.poreklo.source_id='another-source';
  await page.reload();await court.waitFor();
  assert.equal(await court.getByRole('button',{name:/Prikaži stranu/}).count(),0);
  assert.match(await court.innerText(),/tačna lokacija nije potvrđena/);
  assert.equal(outside.length,0);
  console.log('PASS B2: rendered page 2 image with decoded pixels + original/preview hash; wrong hash denied, foreign source ID denied; uncertain high-confidence number not located/not verified, no guessed crop; no OCR/model/external calls. HTTP/Auth double.');
}catch(e){await page.screenshot({path:out+'/B2-FAIL.png',fullPage:true});throw e;}
finally{await ctx.close();await browser.close();await f.zatvori();}
