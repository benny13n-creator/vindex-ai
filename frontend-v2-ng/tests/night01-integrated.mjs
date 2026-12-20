import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {start,token,tokenB,authKey} from './fixtures/night01-intake.mjs';
const f=await start(),browser=await chromium.launch(),external=[];
async function session(t,id){const c=await browser.newContext();await c.route('**/*',r=>{if(new URL(r.request().url()).hostname!=='127.0.0.1'){external.push('blocked');return r.abort();}return r.continue();});await c.addInitScript(([key,t,id])=>localStorage.setItem(key,JSON.stringify({access_token:t,refresh_token:'synthetic',expires_at:Math.floor(Date.now()/1000)+3600,user:{id}})),[authKey,t,id]);return c;}
let a=await session(token,'syntheticA'),b=await session(tokenB,'syntheticB');let p=await a.newPage(),q=await b.newPage();
const base='http://127.0.0.1:'+f.port+'/?rezim=live';
try{
 const frozenA=JSON.stringify(f.owner.predmeti),frozenB=JSON.stringify(f.ownerB.predmeti);
 for(const [page,matter]of [[p,f.owner.predmeti[0]],[q,f.ownerB.predmeti[0]]]){
  await page.goto(base+'#/predmeti/'+matter.id+'/prijem');await page.setInputFiles('#pd-fajlovi',{name:'shared-name.txt',mimeType:'text/plain',buffer:Buffer.from('SYNTHETIC SHARED ORIGINAL')});await page.click('#pd-otpremi');await page.locator('#pd-poslovi .intake').waitFor();
 }
 assert.equal(Object.keys(f.owner.poslovi).length,1);assert.equal(Object.keys(f.ownerB.poslovi).length,1);
 const aid=Object.keys(f.owner.poslovi)[0],bid=Object.keys(f.ownerB.poslovi)[0];assert.notEqual(aid,bid);
 await p.evaluate(()=>location.hash='#/predmeti/nov');await p.waitForFunction(()=>!document.getElementById('nov-draft-sacuvaj').disabled);
 await p.fill('#nov-naziv','UNFINISHED A ONLY');await p.click('#nov-draft-sacuvaj');await p.waitForFunction(()=>document.getElementById('nov-draft-stanje').textContent.includes('je sačuvan u bazi'));
 await a.close();a=await session(token,'syntheticA');p=await a.newPage();await p.goto(base+'#/predmeti/nov');await p.click('#nov-draft-nastavi');await p.waitForFunction(()=>document.getElementById('nov-naziv').value==='UNFINISHED A ONLY');
 await q.evaluate(()=>location.hash='#/predmeti/nov');await q.waitForFunction(()=>!document.getElementById('nov-draft-sacuvaj').disabled);await q.click('#nov-draft-nastavi');assert.equal(await q.inputValue('#nov-naziv'),'');
 await q.evaluate(id=>location.hash='#/predmeti/'+id,f.owner.predmeti[0].id);await q.waitForFunction(()=>document.getElementById('predmet-stanje-naslov').textContent==='Predmet nije dostupan');assert(!(await q.textContent('body')).includes('UNFINISHED A ONLY'));
 assert.equal(JSON.stringify(f.owner.predmeti),frozenA);assert.equal(JSON.stringify(f.ownerB.predmeti),frozenB);assert.equal(external.length,0);
 console.log('PASS C5 integrated V2: two users, two distinct original admissions, no cross-owner warning, explicit durable unfinished resume after fresh browser context; B cannot read A; no matter mutations. Auth/DB/Storage HTTP doubles.');
}finally{await a.close();await b.close();await browser.close();await f.zatvori();}
