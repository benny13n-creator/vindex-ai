import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { chromium } from 'playwright';
import {start,token,authKey} from './fixtures/night01-intake.mjs';
const out=process.env.NIGHT01_EVIDENCE;if(!out)throw Error('NIGHT01_EVIDENCE required');
await mkdir(out,{recursive:true});
const f=await start();const browser=await chromium.launch();
const ctx=await browser.newContext();const external=[];
await ctx.route('**/*',r=>{if(new URL(r.request().url()).hostname!=='127.0.0.1'){external.push('blocked');return r.abort();}return r.continue();});
await ctx.addInitScript(([key,t])=>{localStorage.setItem(key,JSON.stringify({access_token:t,refresh_token:'synthetic',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'syntheticA'}}));},[authKey,token]);
const page=await ctx.newPage();
try {
  const base='http://127.0.0.1:'+f.port+'/?rezim=live';const path='#/predmeti/'+f.matters[0].id;
  await page.goto(base+path+'/prijem');
  await page.setInputFiles('#pd-fajlovi',{name:'synthetic.txt',mimeType:'text/plain',buffer:Buffer.from('SYNTHETIC SOURCE P 123/26')});
  await page.click('#pd-otpremi');
  await page.locator('.intake__value[data-polje=case_number] input').waitFor();
  assert.match(await page.locator('.intake__value[data-polje=case_number]').innerText(),/predlog, nije potvrđeno/);
  const expected={case_number:'P 123/26',plaintiff:'Ana Test',defendant:'Bora Test',court:'Osnovni sud u Beogradu',amount:'18.000,50 dinara'};
  for(const [k,v] of Object.entries(expected)){
    const row=page.locator('.intake__value[data-polje='+k+']');
    await row.locator('input').fill(v);await row.getByRole('button').click();
    await page.waitForFunction(([k,v])=>{const row=document.querySelector('.intake__value[data-polje='+k+']');return row?.textContent.includes(v)&&row.textContent.includes('potvrđeno');},[k,v]);
  }
  await page.getByRole('button',{name:'Potvrđujem pregled',exact:true}).click();
  await page.getByRole('button',{name:'Prikači ovom predmetu',exact:true}).click();
  await page.getByRole('button',{name:'Pregledaj upis potvrđenih polja',exact:true}).click();
  for(const field of ['Broj predmeta','Tužilac','Tuženi','Sud / organ','Vrednost spora'])await page.getByLabel('Upiši '+field,{exact:true}).check();
  const save=page.getByRole('button',{name:'Sačuvaj izabrana polja u predmet',exact:true});
  await save.click();await page.getByText('Postojeći podatak se razlikuje.',{exact:false}).waitFor();
  assert.equal(f.decisions.length,0);assert.equal(f.matters[0].tuzilac,'MANUAL ORIGINAL');
  await page.screenshot({path:out+'/B1-conflict.png',fullPage:true});
  await page.getByLabel('Dozvoljavam zamenu: Tužilac',{exact:false}).check();await save.click();
  await page.getByText('Potvrđena polja su sačuvana.',{exact:false}).waitFor();
  await save.click();assert.equal(f.decisions.length,1);
  await page.goto(base+path);await page.reload();
  await page.getByText('Osnovni sud u Beogradu',{exact:true}).waitFor();
  assert.equal(f.matters[0].vrednost_spora,'18000.50');assert.equal(f.matters[1].broj_predmeta,null);
  await page.screenshot({path:out+'/B1-reopened.png',fullPage:true});
  assert.equal(external.length,0);assert.deepEqual(f.calls,{ocr:0,model:0,external:0});
  console.log('PASS: five fields, high-confidence correction, explicit conflict, one decision on replay, refresh/readback, other matter unchanged; 0 processor/external calls. HTTP/Auth/DB doubles.');
} catch(e){await page.screenshot({path:out+'/B1-FAIL.png',fullPage:true});throw e;}
finally{await ctx.close();await browser.close();await f.zatvori();}
