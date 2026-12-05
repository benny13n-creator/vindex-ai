// Actual V2 DOM; synthetic HTTP/Auth/push doubles. Not an iPhone delivery proof.
import assert from 'node:assert/strict';
import {createECDH,randomUUID} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {chromium} from 'playwright';
import {pokreniFixture,json} from './fixtures/api-fixture.mjs';
import {napraviPredmete,predmetiRuta,predmetDetaljRuta,kombinuj} from './fixtures/predmeti-api.mjs';
const actor=randomUUID(),matter=randomUUID(),source=randomUUID(),notice=randomUUID(),other=randomUUID(),device=randomUUID();
const token='S05_SYNTHETIC_SESSION',accounts={[token]:{id:actor,predmeti:napraviPredmete(actor,1)}};
accounts[token].predmeti[0].id=matter;
const ec=createECDH('prime256v1');ec.setPrivateKey(Buffer.concat([Buffer.alloc(31),Buffer.from([1])]));
const publicKey=ec.getPublicKey().toString('base64url');
let mode='normal',posts=0,deviceActive=false,pending=null,checks=0;const requests=[],errors=[],outside=[];
const expect=(name,ok)=>{assert.ok(ok,name);checks++;console.log('PASS '+name);};
async function api(req,url,res){
  if(!url.pathname.startsWith('/api/beni/office/notices'))return false;
  requests.push({method:req.method,path:url.pathname});
  if(req.headers.authorization!=='Bearer '+token){json(res,401,{});return true;}
  const root='/api/beni/office/notices';
  if(url.pathname===root+'/device-config'){json(res,200,{public_key:publicKey,platform:'apple_web_push',device_ttl_seconds:86400});return true;}
  if(url.pathname.startsWith(root+'/devices/requests/')){json(res,deviceActive?200:404,deviceActive?{id:device,revision:1,active:true,expires_at:'2026-12-07T00:00:00Z'}:{});return true;}
  if(req.method==='POST'&&url.pathname===root+'/devices'){
    posts++;const parts=[];for await(const part of req)parts.push(part);const body=JSON.parse(Buffer.concat(parts));
    assert.equal(body.matter_id,matter);assert.equal(body.consent,true);assert.ok(body.request_id);
    assert.equal(body.subscription.endpoint,'https://web.push.apple.com/SYNTHETIC');deviceActive=true;
    json(res,200,{id:device,revision:1,active:true,expires_at:'2026-12-07T00:00:00Z'});return true;
  }
  if(url.pathname===root+'/'+other){json(res,404,{});return true;}
  if(url.pathname===root+'/'+notice){
    const reply=()=>json(res,200,{id:notice,reason:'ready_for_review',result:{source_id:source,matter_id:matter,
      state:'awaiting_review',ready_for_review:true,document:{id:randomUUID()},entities:[{entity_type:'case_number',value:'P SYNTHETIC 1234/2026'},{entity_type:'test',value:'<img src=x onerror=alert(1)>'},{entity_type:'empty_synthetic',value:null},{entity_type:'zero_synthetic',value:0}],reviews:[{resolved:false}]},
      delivery_status:[{device_id:device,state:'unknown',device_active:true}],process_activity:{intake:{state:'stale'},mailbox:{state:'unknown'}}});
    if(mode==='hold'){pending=reply;return true;}reply();return true;
  }
  json(res,404,{});return true;
}
const fixture=await pokreniFixture(kombinuj(api,predmetiRuta(accounts),predmetDetaljRuta(accounts,{})));
let browser,context;
const evidence=process.env.BENI_EVIDENCE_DIR||join(process.cwd(),'out/s05');
try{
  await mkdir(evidence,{recursive:true});
  browser=await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{});
  context=await browser.newContext({viewport:{width:1440,height:1000},reducedMotion:'reduce'});
  await context.route('**/*',route=>{if(new URL(route.request().url()).hostname==='127.0.0.1')return route.continue();outside.push(true);return route.abort();});
  await context.addInitScript(({actor,token,publicKey})=>{
    if(!sessionStorage.getItem('s05-init')){sessionStorage.setItem('s05-init','1');localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:token,expires_at:Math.floor(Date.now()/1000)+3600,user:{id:actor}}));}
    window.__pushCalls=[];
    Object.defineProperty(window,'Notification',{value:{permission:'default',requestPermission(){window.__pushCalls.push('permission');this.permission='granted';return Promise.resolve('granted');}}});
    Object.defineProperty(window,'PushManager',{value:function(){}});
    Object.defineProperty(navigator,'standalone',{value:true});
    Object.defineProperty(navigator,'serviceWorker',{value:{addEventListener(){},controller:null,getRegistration:async()=>({pushManager:{
      getSubscription:async()=>null,subscribe:async()=>{window.__pushCalls.push('subscribe');return {toJSON:()=>({endpoint:'https://web.push.apple.com/SYNTHETIC',keys:{p256dh:publicKey,auth:btoa('0123456789abcdef').replace(/=/g,'')}})};}
    }})}});
  },{actor,token,publicKey});
  const page=await context.newPage();page.on('pageerror',e=>errors.push(e.name+':'+e.message));
  const base=`http://127.0.0.1:${fixture.port}/?rezim=live`;
  await page.goto(base+'#/obavestenja/'+notice);
  await page.getByText('Spremno za interni pregled',{exact:true}).waitFor();
  expect('same saved result shown',await page.locator('#bn-result').textContent().then(s=>s.includes('P SYNTHETIC 1234/2026')));
  expect('empty facts omitted while zero retained',await page.locator('#bn-result p').filter({hasText:/zero_synthetic.*: 0$/}).count()===1&&! (await page.locator('#bn-result').textContent()).includes('empty_synthetic'));
  expect('open review visible',await page.getByText('Sačuvani posao ima otvorene stavke za proveru. Pregledajte ih u prijemu predmeta.',{exact:true}).count()===1);
  expect('current matter link only',(await page.locator('#bn-link').getAttribute('href'))==='#/predmeti/'+matter+'/prijem');
  expect('unconfirmed activity visible',(await page.locator('#bn-result').textContent()).includes('nije potvrđena'));
  expect('unknown delivery is distinct and never called delivered',(await page.locator('#bn-result').textContent()).includes('Ishod dostave nije poznat. Slanje se ne ponavlja automatski.'));
  expect('source text not HTML',await page.locator('#bn-result img').count()===0);
  await page.locator('#bn-enable:not([disabled])').waitFor();
  expect('no permission on opening',await page.evaluate(()=>window.__pushCalls.length===0)&&posts===0);
  await page.screenshot({path:join(evidence,'notice-desktop.png'),fullPage:true});
  await page.setViewportSize({width:390,height:844});await page.screenshot({path:join(evidence,'notice-390.png'),fullPage:true});
  await page.locator('#bn-enable').click();await page.getByText(/Dozvola uređaja je sačuvana do .*Dostava još nije potvrđena/).waitFor();
  expect('explicit click alone enrolls',posts===1&&JSON.stringify(await page.evaluate(()=>window.__pushCalls))===JSON.stringify(['permission','subscribe']));
  await page.reload();await page.getByText('Spremno za interni pregled',{exact:true}).waitFor();
  expect('reload does not enroll again',posts===1);
  mode='hold';await page.locator('#bn-refresh').click();
  await page.waitForFunction(()=>document.getElementById('bn-state').textContent.includes('Proveravamo'));
  await page.evaluate(id=>{location.hash='#/obavestenja/'+id;},other);
  await page.getByText('Obaveštenje trenutno nije dostupno. Posao nije promenjen.',{exact:true}).waitFor();
  assert.ok(pending);pending();pending=null;
  await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
  expect('late response cannot populate other notice',!(await page.locator('#bn-result').textContent()).includes('P SYNTHETIC'));
  mode='normal';await page.evaluate(id=>{location.hash='#/obavestenja/'+id;},notice);
  await page.getByText('Spremno za interni pregled',{exact:true}).waitFor();
  await page.evaluate(()=>{localStorage.removeItem('sb-czsxymueizfqrbbgqqob-auth-token');window.dispatchEvent(new StorageEvent('storage',{key:'sb-czsxymueizfqrbbgqqob-auth-token'}));});
  await page.getByText('Sesija se promenila. Ponovo otvorite obaveštenje.',{exact:true}).waitFor();
  expect('logout clears content',await page.locator('#bn-result').textContent()==='');
  expect('no business write',requests.filter(x=>x.method!=='GET').every(x=>x.path==='/api/beni/office/notices/devices'));
  expect('no external traffic or JS errors',outside.length===0&&errors.length===0);
  const result={outcome:'PASS',checks,physical_phone:'NOT_RUN',real_Auth:'NOT_RUN',provider_calls:0,enrollment_posts:posts};
  await writeFile(join(evidence,'browser-proof.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}finally{
  if(pending)pending();await context?.close();await browser?.close();await fixture.zatvori();
}
