import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {start,token,authKey} from './fixtures/night01-intake.mjs';
const f=await start(),browser=await chromium.launch(),ctx=await browser.newContext(),outside=[];
await ctx.route('**/*',r=>{if(new URL(r.request().url()).hostname!=='127.0.0.1'){outside.push('blocked');return r.abort();}return r.continue();});
await ctx.addInitScript(([k,t])=>localStorage.setItem(k,JSON.stringify({access_token:t,refresh_token:'synthetic',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'syntheticA'}})),[authKey,token]);
const p=await ctx.newPage();async function upload(text,confirmed=false){await p.setInputFiles('#pd-fajlovi',{name:'same.txt',mimeType:'text/plain',buffer:Buffer.from(text)});if(confirmed)await p.check('#pd-nova-dostava');await p.click('#pd-otpremi');await p.waitForFunction(()=>!document.getElementById('pd-otpremi').disabled);}
try{
 await p.goto('http://127.0.0.1:'+f.port+'/?rezim=live#/predmeti/'+f.matters[0].id+'/prijem');
 await upload('SYNTHETIC ORIGINAL');assert.equal(Object.keys(f.owner.poslovi).length,1);
 await upload('SYNTHETIC ORIGINAL');assert.equal(Object.keys(f.owner.poslovi).length,1);assert.match(await p.textContent('#pd-poruka'),/Isti original/);
 await upload('SYNTHETIC ORIGINAL',true);assert.equal(Object.keys(f.owner.poslovi).length,2);
 await upload('SYNTHETIC NEW BYTES');assert.equal(Object.keys(f.owner.poslovi).length,3);
 assert.equal(f.calls.model,0);assert.equal(f.calls.ocr,0);assert.equal(outside.length,0);
 console.log('PASS C4 V2 same bytes warn before new admission; explicit new delivery is distinct; different bytes proceed. HTTP/Auth/DB doubles, actual worker counters proved separately.');
}finally{await ctx.close();await browser.close();await f.zatvori();}
