import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {chromium} from 'playwright';
import {start,token,authKey} from './fixtures/night01-intake.mjs';
const out=process.env.NIGHT01_EVIDENCE;if(!out)throw Error('NIGHT01_EVIDENCE required');await mkdir(out,{recursive:true});
const f=await start(),browser=await chromium.launch(),ctx=await browser.newContext();const outside=[];
await ctx.route('**/*',r=>{if(new URL(r.request().url()).hostname!=='127.0.0.1'){outside.push('blocked');return r.abort();}return r.continue();});
await ctx.addInitScript(([k,t])=>localStorage.setItem(k,JSON.stringify({access_token:t,refresh_token:'synthetic',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'syntheticA'}})),[authKey,token]);
const p=await ctx.newPage(),url='http://127.0.0.1:'+f.port+'/?rezim=live#/predmeti/nov';
async function ready(){await p.waitForFunction(()=>!document.getElementById('nov-draft-sacuvaj').disabled);}
try{
  await p.goto(url);await ready();const before=JSON.stringify(f.matters);
  await p.fill('#nov-naziv','UNFINISHED SYNTHETIC');await p.fill('#nov-opis','Sačuvana napomena C2.');
  assert.match(await p.textContent('#nov-draft-stanje'),/nije sačuvana/);
  await p.click('#nov-draft-sacuvaj');await p.waitForFunction(()=>document.getElementById('nov-draft-stanje').textContent.includes('je sačuvan u bazi'));
  assert.equal(f.drafts.get('syntheticA').version,1);assert.equal(JSON.stringify(f.matters),before);
  await p.reload();await ready();assert.equal(await p.inputValue('#nov-naziv'),'');
  await p.click('#nov-draft-nastavi');await p.waitForFunction(()=>document.getElementById('nov-naziv').value==='UNFINISHED SYNTHETIC');
  assert.equal(await p.inputValue('#nov-opis'),'Sačuvana napomena C2.');
  await p.evaluate(id=>location.hash='#/predmeti/'+id,f.matters[1].id);await p.locator('#predmet-naslov').waitFor();
  await p.evaluate(()=>location.hash='#/predmeti/nov');await ready();await p.click('#nov-draft-nastavi');
  await p.waitForFunction(()=>document.getElementById('nov-naziv').value==='UNFINISHED SYNTHETIC');
  f.draftControl.fail=true;await p.fill('#nov-opis','NESAČUVANO');await p.click('#nov-draft-sacuvaj');
  await p.waitForFunction(()=>document.getElementById('nov-draft-stanje').textContent.includes('NIJE potvrđeno'));
  assert.equal(f.drafts.get('syntheticA').saved.fields['nov-opis'],'Sačuvana napomena C2.');
  f.draftControl.fail=false;await p.click('#nov-draft-nastavi');await ready();assert.equal(await p.inputValue('#nov-opis'),'Sačuvana napomena C2.');
  await p.click('#nov-rezim-dokument');
  await p.setInputFiles('#nd-fajlovi',{name:'C2.txt',mimeType:'text/plain',buffer:Buffer.from('SYNTHETIC unfinished source')});await p.click('#nd-otpremi');
  await p.locator('#nd-poslovi .intake').waitFor();
  await p.click('#nov-draft-sacuvaj');await p.waitForFunction(()=>document.getElementById('nov-draft-stanje').textContent.includes('je sačuvan u bazi'));
  const ids=f.drafts.get('syntheticA').saved.jobs;assert.equal(ids.length,1);
  await p.reload();await ready();await p.click('#nov-draft-nastavi');
  await p.locator('#nd-poslovi .intake').waitFor();assert.equal(await p.locator('#nd-poslovi .intake').getAttribute('data-posao'),ids[0]);
  await p.locator('#nov-predmet').screenshot({path:out+'/C2-resumed.png'});
  assert.equal(JSON.stringify(f.matters),before);assert.equal(f.calls.model,0);assert.equal(f.calls.ocr,0);assert.equal(outside.length,0);
  console.log('PASS C2 V2 explicit save/readback, refresh, other matter navigation, same raw input and no final matter; failed write is not saved. HTTP/Auth/DB doubles.');
}catch(e){await p.screenshot({path:out+'/C2-FAIL.png',fullPage:true});throw e;}
finally{await ctx.close();await browser.close();await f.zatvori();}
