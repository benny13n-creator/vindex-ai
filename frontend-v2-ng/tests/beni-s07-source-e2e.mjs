// Real V2 -> local FastAPI decision routes; inherited Auth/DB doubles.
import {chromium} from 'playwright';
import {spawn} from 'node:child_process';
import {createServer} from 'node:net';
import {mkdir,writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import assert from 'node:assert/strict';
const repo=fileURLToPath(new URL('../..',import.meta.url));
const probe=createServer();await new Promise(r=>probe.listen(0,'127.0.0.1',r));const port=probe.address().port;await new Promise(r=>probe.close(r));const base='http://127.0.0.1:'+port;
const env={};for(const k of ['PATH','SYSTEMROOT','WINDIR','TEMP','TMP','TIKTOKEN_CACHE_DIR','PYTHONPATH'])if(process.env[k])env[k]=process.env[k];
Object.assign(env,{PYTHONUTF8:'1',PYTHON_DOTENV_DISABLED:'1',PYTHONDONTWRITEBYTECODE:'1'});
const server=spawn(process.env.VX_PYTHON||'python',['tests/s07_source_server.py',String(port)],{cwd:repo,env,stdio:['ignore','pipe','pipe']});
let serverText='';server.stdout.on('data',b=>serverText+=b);server.stderr.on('data',b=>serverText+=b);
const out=process.env.BENI_EVIDENCE_DIR;assert.ok(out,'explicit owned evidence directory required');await mkdir(out,{recursive:true});
let browser,context,page,checks=0;const external=[],errors=[];const expect=(name,ok)=>{assert.ok(ok,name);checks++;console.log('PASS '+name);};
async function control(path,body){const r=await fetch(base+path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});assert.equal(r.status,200);return r.json();}
async function open(){
 context=await browser.newContext({viewport:{width:1440,height:1000},reducedMotion:'reduce'});
 await context.route('**/*',r=>{if(new URL(r.request().url()).hostname==='127.0.0.1')return r.continue();external.push(true);return r.abort();});
 await context.addInitScript(()=>{localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:'tok-A',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'uid-A'}}));});
 page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));await page.goto(base+'/app#/danas');
 return page.locator('.review[data-rok="00000000-0000-4000-8000-000000000702"]');
}
try{
 let ready=false;for(let i=0;i<120;i++){try{if((await fetch(base+'/app')).status===200){ready=true;break;}}catch{}if(server.exitCode!==null)throw Error('LOCAL_SERVER_START_FAILED');await new Promise(r=>setTimeout(r,250));}assert.ok(ready);
 browser=await chromium.launch(process.env.VX_CHROMIUM?{executablePath:process.env.VX_CHROMIUM}:{});
 await control('/__s07/seed',{});let row=await open();await row.getByRole('button',{name:'Potvrdi rok:',exact:false}).waitFor();
 await control('/__s07/change',{mode:'text'});await row.getByRole('button',{name:'Potvrdi rok:',exact:false}).click();
 await page.getByText('Izvor ili osnov odluke više ne odgovara prikazanoj verziji.',{exact:false}).waitFor();
 let state=await control('/__s07/state');expect('stale displayed source cannot write approval',state.audit_count===0&&Object.values(state.external_allowed).every(x=>x===false));await context.close();
 await control('/__s07/seed',{});row=await open();await row.getByRole('button',{name:'Potvrdi rok:',exact:false}).click();
 await page.waitForFunction(()=>document.querySelector('#da-poruka').textContent.includes('je potvrđen'));
 state=await control('/__s07/state');expect('exact displayed version approved once',state.audit_count===1&&state.decision==='CONFIRMED'&&state.external_allowed.ACTION===true);
 await control('/__s07/change',{mode:'text'});await page.reload();await page.locator('#da-obaveze').getByText('Potvrda je sačuvana, ali aktuelni izvor ili njegova revizija nisu potvrđeni.',{exact:false}).waitFor();expect('same source warning in calendar',await page.locator('#da-kalendar').getByText('Potvrda je sačuvana, ali aktuelni izvor ili njegova revizija nisu potvrđeni.',{exact:false}).count()===1);
 state=await control('/__s07/state');expect('history preserved while all external uses stop',state.audit_count===1&&state.decision==='CONFIRMED'&&Object.values(state.external_allowed).every(x=>x===false));
 await page.screenshot({path:join(out,'source-stale-desktop.png')});await page.setViewportSize({width:390,height:844});await page.screenshot({path:join(out,'source-stale-390.png')});await context.close();
 await control('/__s07/seed',{});await control('/__s07/change',{mode:'unavailable'});row=await open();await row.waitFor();
 expect('unknown source disables approval and correction',await row.getByRole('button',{name:'Potvrdi rok:',exact:false}).isDisabled()&&await row.getByRole('button',{name:'Ispravi datum roka:',exact:false}).isDisabled());
 await row.getByRole('button',{name:'Odbij rok:',exact:false}).click();await page.waitForFunction(()=>document.querySelector('#da-poruka').textContent.includes('je odbijen'));
 state=await control('/__s07/state');expect('rejection still available without source',state.decision==='REJECTED'&&state.local_delivery_double_calls===0);
 expect('no external traffic or browser errors',external.length===0&&errors.length===0);
 await writeFile(join(out,'browser-proof.json'),JSON.stringify({outcome:'PASS',checks,real_routes:true,real_auth:false,real_db:false,real_provider_calls:0},null,2));
}catch(error){if(page)await page.screenshot({path:join(out,'failure.png')}).catch(()=>{});await writeFile(join(out,'failure.json'),JSON.stringify({type:error.name,message:error.message,server_tail:serverText.slice(-2000)},null,2));throw error;}
finally{await context?.close();await browser?.close();if(server.exitCode===null&&server.signalCode===null){const stopped=new Promise(r=>server.once('exit',r));server.kill();await Promise.race([stopped,new Promise((_,reject)=>setTimeout(()=>reject(Error('OWNED_SERVER_SHUTDOWN_TIMEOUT')),5000))]);}}
