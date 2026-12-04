// Full local FastAPI routes; Auth/DB are the existing synthetic memory harness.
import { chromium } from 'playwright';
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import assert from 'node:assert/strict';

const repo = fileURLToPath(new URL('../..', import.meta.url));
const port = Number(process.env.VX_PORT || 51610), base = `http://127.0.0.1:${port}`;
const out = process.env.VX_SNIMCI || await mkdtemp(join(tmpdir(),'vindex-s01-'));
await mkdir(out, {recursive:true});
const server = spawn(process.env.VX_PYTHON || 'python', ['tests/ns2_rok_odluka_server.py', String(port)],
  {cwd:repo, env:{...process.env, PYTHONUTF8:'1', PYTHONDONTWRITEBYTECODE:'1'}, stdio:['ignore','pipe','pipe']});
let serverLog=''; server.stdout.on('data',x=>serverLog+=x);server.stderr.on('data',x=>serverLog+=x);
const request = async (path, body) => {
  const r = await fetch(base+path, {method:body?'POST':'GET', headers:{'Content-Type':'application/json'}, body:body?JSON.stringify(body):undefined});
  assert.equal(r.status,200,`test control ${path}`);return r.json();
};
let browser, activePage;
const proof={level:'LOCAL_FASTAPI_REAL_ROUTES_MEMORY_DB_FAKE_AUTH', runtime:{node:process.version,serverPid:server.pid,port}, scenarios:[], external:[]};
try {
  let ready=false;
  for(let n=0;n<180;n++){try{if((await fetch(base+'/app')).status===200){ready=true;break;}}catch{}
    if(server.exitCode!==null)throw Error('Local server exited');await new Promise(r=>setTimeout(r,250));}
  assert.ok(ready,'local server readiness');
  browser=await chromium.launch(process.env.VX_CHROMIUM ? {executablePath:process.env.VX_CHROMIUM} : {});
  proof.runtime.chromium=browser.version();
  for(const mode of (process.env.S01_CASES||'valid,withdrawn,unavailable').split(',')){
    const initial=mode.startsWith('initial-');
    await request('/__s01/seed',{mixed:initial});
    if(initial)await request('/__s01/source',{mode:mode.slice(8)});
    const ctx=await browser.newContext({viewport:{width:Number(process.env.S01_WIDTH||1440),height:1000},reducedMotion:'reduce'});
    await ctx.route('**/*',r=>{if(new URL(r.request().url()).hostname!=='127.0.0.1'){proof.external.push(r.request().url());return r.abort();}return r.continue();});
    await ctx.addInitScript(()=>{
      const OriginalDate=Date, frozen=new OriginalDate(2027,2,1,12).getTime();
      window.Date=class extends OriginalDate{constructor(...args){super(...(args.length?args:[frozen]));}static now(){return frozen;}};
      localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:'tok-A',refresh_token:'r',expires_at:Math.floor(frozen/1000)+3600,user:{id:'uid-A'}}));
    });
    let page=await ctx.newPage();activePage=page;
    const posts=[],reads=[];
    ctx.on('request',r=>{const path=new URL(r.url()).pathname;if(r.method()==='POST'&&/^\/api\/rokovi\//.test(path))posts.push(path);if(r.method()==='GET'&&path==='/api/rokovi/kandidati')reads.push(path);});
    await page.goto(base+'/app#/danas');
    let row=page.locator('.review[data-rok="s01-genome-D1-p2"]');
    if(initial){
      await row.waitFor();
      const text=await row.innerText(),aggregate=await page.locator('#da-stanje').innerText();
      if(mode==='initial-withdrawn'){
        assert.match(text,/Izvor ovog predloga više nije prepoznatljiv/);
        assert.equal(await row.getByRole('button',{name:'Potvrdi rok:',exact:false}).isVisible(),false);
        assert.equal(aggregate,'');
      } else {
        assert.match(aggregate,/provera izvora predloga i potvrđenih rokova nije dostupna/);
        assert.ok(!/uklonjen|obrisan/.test(text+aggregate));
      }
      const valid=page.locator('.review[data-rok="s01-valid-D2"]');
      assert.ok(await valid.getByRole('button',{name:'Potvrdi rok:',exact:false}).isVisible());
      assert.equal(posts.length,0);
      proof.scenarios.push({mode,text,aggregate,posts:posts.length,state:await request('/__s01/state')});
      await page.screenshot({path:join(out,`s01-${mode}.png`),fullPage:true});
      await ctx.close();activePage=null;continue;
    }
    await row.getByRole('button',{name:'Potvrdi rok:',exact:false}).waitFor();
    assert.match(await row.innerText(),/Dopuna iz D1/);
    const action=process.env.S01_ACTION||'potvrdi';
    async function clickAction(p, target){
      if(action==='ispravi'){
        await target.getByRole('button',{name:'Ispravi datum roka:',exact:false}).click();
        await target.getByLabel('Tačan datum roka:',{exact:false}).fill('2027-03-16');
        await target.getByRole('button',{name:'Sačuvaj tačan datum',exact:true}).click();
      } else await target.getByRole('button',{name:'Potvrdi rok:',exact:false}).click();
    }
    if(['double','navigate','session','lost'].includes(mode)){
      // The decisive POST still executes in FastAPI. Only delivery is held/lost.
      let delivered, release;
      const reached=new Promise(r=>delivered=r), hold=new Promise(r=>release=r);
      await page.route(`**/api/rokovi/s01-genome-D1-p2/${action}`,async route=>{
        const response=await route.fetch();await response.body();delivered(response.status());
        await hold;
        if(mode==='lost')await route.abort('failed');else await route.fulfill({response});
      });
      await clickAction(page,row);assert.equal(await reached,200);
      if(mode==='double'){
        await row.getByRole('button',{name:action==='ispravi'?'Sačuvaj tačan datum':'Potvrdi rok:',exact:false}).dispatchEvent('click');
      }
      if(mode==='navigate'){
        await page.evaluate(()=>location.hash='#/predmeti');
        await page.waitForFunction(()=>document.getElementById('danas-pogled').hidden && location.hash==='#/predmeti');
      }
      if(mode==='session'){
        await page.evaluate(()=>{
          const key='sb-czsxymueizfqrbbgqqob-auth-token',oldValue=localStorage.getItem(key);
          const newValue=JSON.stringify({access_token:'tok-B',refresh_token:'r',expires_at:Date.now()/1000+3600,user:{id:'uid-B'}});
          localStorage.setItem(key,newValue);window.dispatchEvent(new StorageEvent('storage',{key,oldValue,newValue}));
        });
        await page.waitForFunction(()=>!document.querySelector('.review[data-rok="s01-genome-D1-p2"]'));
      }
      release();
      if(mode==='lost'){
        await page.waitForFunction(()=>document.getElementById('da-poruka').textContent.includes('nije poznat'));
        assert.ok(await page.getByRole('button',{name:'Osveži pregled',exact:true}).isVisible());
      } else if(mode==='double')await page.waitForFunction(()=>document.getElementById('da-poruka').textContent.includes('potvrđen'));
      else {
        // Fence has already changed; flush the delivered response before reading UI.
        await page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/'+action));
        assert.ok(!(await page.locator('#da-poruka').innerText()).includes('Dopuna iz D1'));
      }
      const state=await request('/__s01/state');assert.equal(posts.length,1);
      assert.equal(state.odluke.filter(x=>x.akcija==='rok_potvrdjen').length,1);
      assert.equal(state.hronologija.length,action==='ispravi'?2:1);
      proof.scenarios.push({mode,action,posts:posts.length,state,message:await page.locator('#da-poruka').textContent()});
      await page.screenshot({path:join(out,`s01-${mode}-${action}.png`),fullPage:true});
      await ctx.close();activePage=null;continue;
    }
    let partialBefore;
    if(mode==='partial'){
      assert.equal(action,'ispravi');
      const p2=await ctx.newPage();await p2.goto(base+'/app#/danas');
      await p2.locator('.review[data-rok="s01-genome-D1-p2"]').waitFor();
      await request('/__s01/confirm-fault',{enabled:true});
      const first=page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/s01-genome-D1-p2/ispravi'));
      await clickAction(page,row);assert.equal((await first).status(),503);
      await page.waitForFunction(()=>document.getElementById('da-stanje').dataset.stanje!=='ucitavanje');
      partialBefore=await request('/__s01/state');
      assert.equal(partialBefore.hronologija.length,2);assert.equal(partialBefore.odluke.length,1);
      assert.equal(partialBefore.odluke[0].akcija,'rok_odbijen');
      await request('/__s01/confirm-fault',{enabled:false});
      page=p2;activePage=page;row=page.locator('.review[data-rok="s01-genome-D1-p2"]');
    }
    if(mode!=='valid')await request('/__s01/source',{mode:mode==='partial'?'withdrawn':mode});
    const readBefore=reads.length;
    const postBefore=posts.length;
    const responsePromise=page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/s01-genome-D1-p2/'+action));
    await clickAction(page,row);
    const response=await responsePromise;
    await page.waitForFunction(()=>!document.getElementById('da-poruka').hidden);
    await page.waitForFunction(()=>document.getElementById('da-stanje').dataset.stanje!=='ucitavanje');
    const message=await page.locator('#da-poruka').innerText();
    const state=await request('/__s01/state');
    proof.scenarios.push({mode,action,status:response.status(),message,posts:posts.length-postBefore,readCycles:reads.length-readBefore,state,partialBefore});
    await page.screenshot({path:join(out,`s01-${mode}-${process.env.S01_WIDTH||1440}.png`),fullPage:true});
    assert.equal(posts.length-postBefore,1);
    assert.equal(reads.length-readBefore,1,'one automatic refresh cycle');
    if(mode==='valid'){
      assert.equal(response.status(),200);assert.match(message,action==='potvrdi'?/je potvrđen/:/i potvrđen/);
      assert.equal(state.odluke.length,action==='potvrdi'?1:2);
      assert.equal(state.odluke.at(-1).akcija,'rok_potvrdjen');
      assert.match(await page.locator('#da-kalendar').innerText(),/Dopuna iz D1/);
    } else {
      assert.equal(response.status(),mode==='unavailable'?503:409);
      assert.equal(state.odluke.length,mode==='partial'?1:0);assert.equal(state.hronologija.length,mode==='partial'?2:1);assert.equal(state.notification_hooks,0);
      if(mode==='partial'){assert.deepEqual(state.odluke,partialBefore.odluke);assert.deepEqual(state.hronologija,partialBefore.hronologija);assert.match(message,/Ranija nepotvrđena ispravka.*nije poništena/);}
      assert.match(message,mode==='unavailable'?/Provera izvora ovog predloga.*nedostupna/:/Izvor ovog predloga.*povučen/);
      assert.ok(await page.getByText('Otvori predmet',{exact:true}).count());
      const manualBefore=reads.length, refresh=page.getByRole('button',{name:'Osveži pregled',exact:true});
      const manualRead=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/rokovi/kandidati');
      await refresh.click();await manualRead;
      await page.waitForFunction(()=>document.getElementById('da-stanje').dataset.stanje!=='ucitavanje');
      assert.equal(reads.length-manualBefore,1);assert.ok(await refresh.isEnabled());
      assert.equal(posts.length-postBefore,1,'manual refresh never repeats the POST');
      proof.scenarios.at(-1).manualRefresh=true;
      if(mode==='withdrawn'){
        await row.getByRole('button',{name:'Odbij rok:',exact:false}).waitFor();
        const rejected=page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/s01-genome-D1-p2/odbij'));
        await row.getByRole('button',{name:'Odbij rok:',exact:false}).click();
        assert.equal((await rejected).status(),200);
        const after=await request('/__s01/state');assert.equal(after.odluke.length,1);assert.equal(after.odluke[0].akcija,'rok_odbijen');
        proof.scenarios.at(-1).rejectionControl=true;
      }
    }
    await ctx.close();activePage=null;
  }
  assert.equal(proof.external.length,0);proof.verdict='PASS';
}catch(e){proof.verdict='FAIL';proof.reason=e.message;if(activePage)await activePage.screenshot({path:join(out,'s01-failure.png'),fullPage:true}).catch(()=>{});process.exitCode=1;}
finally{
  await browser?.close();server.kill();
  for(let n=0;n<100 && server.exitCode===null && server.signalCode===null;n++)await new Promise(r=>setTimeout(r,50));
  proof.cleanup=server.exitCode!==null || server.signalCode!==null;
  if(!proof.cleanup){proof.verdict='FAIL';proof.reason='Owned server did not stop';process.exitCode=1;}
  await writeFile(join(out,'proof.json'),JSON.stringify(proof,null,2));
  if(proof.reason)console.error(proof.reason);
  if(serverLog)await writeFile(join(out,'server.log'),serverLog);
  console.log(JSON.stringify({verdict:proof.verdict,scenarios:proof.scenarios.length,cleanup:proof.cleanup,reason:proof.reason}));
}
