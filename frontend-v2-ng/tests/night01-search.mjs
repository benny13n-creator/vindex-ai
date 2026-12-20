import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {start,token,authKey} from './fixtures/night01-intake.mjs';
const f=await start();f.matters.forEach((p,i)=>Object.assign(p,{naziv:'Јовић',broj_predmeta:'П 123/26',sud_naziv:'Sud '+(i?'B':'A')}));
const before=JSON.stringify(f.matters),browser=await chromium.launch(),ctx=await browser.newContext();const outside=[];
await ctx.route('**/*',r=>{if(new URL(r.request().url()).hostname!=='127.0.0.1'){outside.push('blocked');return r.abort();}return r.continue();});
await ctx.addInitScript(([k,t])=>localStorage.setItem(k,JSON.stringify({access_token:t,refresh_token:'synthetic',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'syntheticA'}})),[authKey,token]);
const p=await ctx.newPage();try{
 await p.goto('http://127.0.0.1:'+f.port+'/?rezim=live#/pretraga');
 for(const q of ['P-123-26','П 123/26','Jović','Jovic','Јовић']){
  await p.fill('#pr-upit',q);await p.locator('#pr-forma').evaluate(e=>e.requestSubmit());
  await p.waitForFunction(()=>document.querySelectorAll('#pr-rezultati .results__item').length===2);
  const links=await p.locator('#pr-rezultati .results__item').evaluateAll(es=>es.map(e=>({href:e.getAttribute('href'),text:e.textContent})));
  assert.equal(new Set(links.map(x=>x.href)).size,2);assert(links.some(x=>x.text.includes('Sud A')));assert(links.some(x=>x.text.includes('Sud B')));
 }
 f.searchControl.legacy=true;await p.fill('#pr-upit','NO_SYNTHETIC_MATCH');await p.locator('#pr-forma').evaluate(e=>e.requestSubmit());
 await p.waitForFunction(()=>document.getElementById('pr-nepotpuno').textContent.includes('Normalizovana pretraga'));
 assert.match(await p.textContent('#pr-nepotpuno'),/ne potvrđuje/);
 assert.equal(JSON.stringify(f.matters),before);assert.equal(outside.length,0);
 console.log('PASS C3 normal V2 search: Cyrillic/Latin/diacritics/number variants, distinct courts remain distinct original IDs. HTTP/Auth/DB doubles.');
}finally{await ctx.close();await browser.close();await f.zatvori();}
