import assert from 'node:assert/strict';
import {mkdir,readFile} from 'node:fs/promises';
import {chromium} from 'playwright';
import {start,token,authKey} from './fixtures/night01-intake.mjs';
const out=process.env.NIGHT01_EVIDENCE;if(!out)throw Error('NIGHT01_EVIDENCE required');await mkdir(out,{recursive:true});
const f=await start();const browser=await chromium.launch();const ctx=await browser.newContext();let enabled=true,unknown=false;const bodies=[],external=[];
await ctx.route('**/*',r=>{if(new URL(r.request().url()).hostname!=='127.0.0.1'){external.push('blocked');return r.abort();}return r.continue();});
await ctx.route('**/api/smart-intake/capabilities',r=>r.fulfill({status:200,json:{ocr_language_confirmation:enabled,ocr_languages:enabled?['eng','srp+eng','srp_latn+eng']:[]}}));
await ctx.route('**/api/smart-intake/documents',r=>{bodies.push(r.request().postDataBuffer().toString('latin1'));if(unknown)return r.fulfill({status:200,json:{idempotency_mode:'legacy_content',rezultati:[]}});return r.continue();});
await ctx.addInitScript(([key,t])=>localStorage.setItem(key,JSON.stringify({access_token:t,refresh_token:'synthetic',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'syntheticA'}})),[authKey,token]);
const page=await ctx.newPage();page.setDefaultTimeout(15000);
try{
 const base='http://127.0.0.1:'+f.port+'/?rezim=live';
 await page.goto(base+'#/predmeti/'+f.matters[0].id+'/prijem');await page.locator('#pd-ocr-policy').waitFor();
 assert.equal(await page.locator('#pd-ocr-language').inputValue(),'');
 await page.locator('#pd-ocr-language').selectOption('eng');await page.screenshot({path:out+'/OCR-explicit-language.png',fullPage:true});
 const pdf=await readFile(new URL('../../tests/night01_b4/fields.pdf',import.meta.url));
 await page.setInputFiles('#pd-fajlovi',{name:'readable-scan.pdf',mimeType:'application/pdf',buffer:pdf});
 await page.click('#pd-otpremi');await page.waitForFunction(()=>document.querySelector('#pd-poruka').textContent.includes('Dokumenti su primljeni'));
 assert.match(bodies[0],/name="ocr_language"\r\n\r\neng\r\n/);assert.equal(await page.locator('#pd-ocr-language').inputValue(),'');
 unknown=true;await page.locator('#pd-ocr-language').selectOption('eng');
 await page.setInputFiles('#pd-fajlovi',{name:'unknown-scan.pdf',mimeType:'application/pdf',buffer:pdf});await page.click('#pd-otpremi');
 await page.getByText('Server nije potvrdio podršku za identitet prijema.',{exact:false}).waitFor();
 const count=bodies.length;await page.locator('#pd-ocr-language').selectOption('srp+eng');await page.click('#pd-otpremi');
 await page.getByText('Jezik prethodnog pokušaja je promenjen.',{exact:false}).waitFor();assert.equal(bodies.length,count);
 await page.locator('#pd-ocr-language').selectOption('eng');await page.click('#pd-otpremi');
 await page.getByText('Server nije potvrdio podršku za identitet prijema.',{exact:false}).waitFor();assert.equal(bodies.length,count+1);
 assert.equal(/name="receipt_ids"\r\n\r\n([^\r]+)/.exec(bodies[count-1])[1],/name="receipt_ids"\r\n\r\n([^\r]+)/.exec(bodies[count])[1]);
 enabled=false;unknown=false;const cap=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/smart-intake/capabilities');await page.goto(base+'#/predmeti/'+f.matters[1].id+'/prijem');
 await cap;
 assert.equal(await page.locator('#pd-ocr-policy').isVisible(),false);
 await page.setInputFiles('#pd-fajlovi',{name:'legacy.txt',mimeType:'text/plain',buffer:Buffer.from('SYNTHETIC LEGACY')});await page.click('#pd-otpremi');
 await page.waitForFunction(()=>document.querySelector('#pd-poruka').textContent.includes('Dokumenti su primljeni'));
 assert(!bodies.at(-1).includes('name="ocr_language"'));assert(!bodies.at(-1).includes('name="check_original_duplicates"'));assert(!bodies.at(-1).includes('name="reviewed_fields_only"'));assert.equal(external.length,0);
 console.log('PASS OCR UI: explicit selection -> actual multipart; blank default/reset; changed unknown receipt policy blocked; same policy preserves receipt; CODE_OFF hidden/legacy unchanged; external requests 0. Auth/DB/OCR doubles, not services proof.');
}catch(e){await page.screenshot({path:out+'/OCR-UI-FAIL.png',fullPage:true});throw e;}
finally{await ctx.close();await browser.close();await f.zatvori();}
