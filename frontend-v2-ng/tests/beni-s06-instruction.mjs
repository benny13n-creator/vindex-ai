// Actual V2 DOM; explicit HTTP/Auth/model doubles, zero real provider calls.
import assert from 'node:assert/strict';
import {randomUUID,createHash} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {chromium} from 'playwright';
import {pokreniFixture,json} from './fixtures/api-fixture.mjs';
import {napraviPredmete,predmetiRuta,predmetDetaljRuta,kombinuj} from './fixtures/predmeti-api.mjs';
import {nacrtRuta,citajTelo} from './fixtures/pisanje-api.mjs';
const uid=randomUUID(),sid=randomUUID(),token='S06_SYNTHETIC_SESSION',matters=napraviPredmete(uid,1),matter=matters[0].id;
const source=randomUUID(),document=randomUUID();
const users={[token]:{id:uid,predmeti:matters,staging:[]}},sha=x=>createHash('sha256').update(x).digest('hex');
const original='Iznos je 18.000 dinara.\nAdvokatska napomena ostaje.',changed=original.replace('18.000','20.000');
const sidB=randomUUID(),sourceB=randomUUID(),textB='PRIJEM B: zaseban noviji nacrt.';
const rowB=()=>({...row(),id:sidB,naziv:'PRIJEM B',tekst:textB,sha256:sha(textB),rev:1,revisions:[]});
let rev=1,text=original,posts=0,mode='known',commands=[],checks=0;
const expect=(name,ok)=>{assert.ok(ok,name);checks++;console.log('PASS '+name);};
const row=()=>({id:sid,predmet_id:matter,naziv:'Sintetički odgovor',tip:'odgovor_klijentu',status:'pending',tekst:text,rev,sha256:sha(text),instruction_available:true,revision_diff_available:true,
revisions:[{rev:1,tekst:original,sha256:sha(original)},...(rev===2?[{rev:2,tekst:changed,sha256:sha(changed)}]:[])],
client_reply:{stanje_izvora:mode==='staleUnknown'?'PROMENJEN_ILI_NEDOSTUPAN':'AKTUELNI_SNAPSHOT',approval_available:false,evidencija_izvora:{ukljuceni:[],bez_teksta:[],izostavljeni:[]}},instruction:['unknown','staleUnknown'].includes(mode)?{state:'UNKNOWN'}:null});
async function api(req,url,res){
 if(url.pathname==='/api/beni/office/sources'){
  assert.equal(req.headers.authorization,'Bearer '+token);
  json(res,200,{scope:'configured_synthetic_sources',truncated:false,results:[{source_id:source,matter_id:matter,state:'completed',ready_for_review:true,
   document:{id:document,document_type:'other'},entities:[],reviews:[],reply:{state:'DONE',staging_id:sid}},
   {source_id:sourceB,matter_id:matter,state:'completed',ready_for_review:true,document:{id:document,document_type:'other'},entities:[],reviews:[],reply:{state:'DONE',staging_id:sidB}}]});return true;
 }
 if(!url.pathname.startsWith('/api/staging'))return false;
 if(req.headers.authorization!=='Bearer '+token){json(res,401,{});return true;}
 if(url.pathname==='/api/staging/predmet/'+matter){json(res,200,{stavke:[rowB(),row()]});return true;}
 if(url.pathname==='/api/staging/'+sidB){json(res,200,rowB());return true;}
 if(url.pathname==='/api/staging/'+sid){json(res,200,row());return true;}
 if(url.pathname==='/api/staging/'+sid+'/revisions/diff'){json(res,200,{diff:'-Iznos je 18.000 dinara.\n+Iznos je 20.000 dinara.'});return true;}
 if(req.method==='POST'&&url.pathname==='/api/staging/'+sid+'/instruction'){
  posts++;const body=JSON.parse(await citajTelo(req));commands.push(body);assert.equal(body.base_rev,rev);assert.equal(body.base_sha256,sha(text));assert.match(body.request_id,/^[0-9a-f-]{36}$/);
  rev=2;text=changed;json(res,200,{state:'DONE',rev,sha256:sha(text),sent:false,approved:false});return true;
 }
 throw Error('UNEXPECTED_STAGING_WRITE_OR_PATH');
}
let browser,context;const outside=[],errors=[];
const f=await pokreniFixture(kombinuj(api,nacrtRuta(users),predmetiRuta(users),predmetDetaljRuta(users,{})));
const evidence=process.env.BENI_EVIDENCE_DIR||join(process.cwd(),'out/s06');
try{
 await mkdir(evidence,{recursive:true});browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE});context=await browser.newContext({viewport:{width:1440,height:1000},reducedMotion:'reduce'});
 await context.route('**/*',r=>{if(new URL(r.request().url()).hostname==='127.0.0.1')return r.continue();outside.push(true);return r.abort();});
 await context.addInitScript(({uid,token})=>{localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:token,expires_at:Math.floor(Date.now()/1000)+3600,user:{id:uid}}));},{uid,token});
 const p=await context.newPage();p.on('pageerror',e=>errors.push(e.message));
 await p.goto(`http://127.0.0.1:${f.port}/?rezim=live#/predmeti/${matter}/prijem`);
 const link=p.locator('[data-office-source="'+source+'"] a').filter({hasText:'Pregledaj sačuvani nacrt'});await link.waitFor({timeout:5000});
 expect('saved receipt points to exact A draft',await link.getAttribute('href')===`#/predmeti/${matter}/nacrt/${sid}`);
 await link.click();
 await p.locator('#nc-instruction-text').waitFor({timeout:5000});expect('older A opens despite B first in list',await p.locator('#nc-tekst').inputValue()===original);
 await p.reload();await p.locator('#nc-instruction-text').waitFor();expect('A survives reload',await p.locator('#nc-tekst').inputValue()===original);
 await p.goto(`http://127.0.0.1:${f.port}/?rezim=live#/predmeti/${matter}/prijem`);
 await p.locator('[data-office-source="'+sourceB+'"] a').filter({hasText:'Pregledaj sačuvani nacrt'}).click();
 await p.locator('#nc-instruction-text').waitFor();expect('B opens exact B',await p.locator('#nc-tekst').inputValue()===textB);
 await p.reload();await p.locator('#nc-instruction-text').waitFor();expect('B survives reload',await p.locator('#nc-tekst').inputValue()===textB);
 await p.goto(`http://127.0.0.1:${f.port}/?rezim=live#/predmeti/${matter}/nacrt/${sid}`);await p.locator('#nc-instruction-text').waitFor();expect('opening never sends instruction',posts===0);
 await p.fill('#nc-tekst',original+' Nesačuvana izmena.');await p.fill('#nc-instruction-text','Ispravi iznos na 20.000 dinara.');await p.getByRole('button',{name:'Pripremi izmenu po instrukciji',exact:true}).click();
 expect('unsaved lawyer text preserved and blocks request',posts===0&&await p.locator('#nc-tekst').inputValue()===original+' Nesačuvana izmena.');
 await p.fill('#nc-tekst',original);await p.getByRole('button',{name:'Pripremi izmenu po instrukciji',exact:true}).click();await p.waitForFunction(()=>document.querySelector('#nc-tekst').value.includes('20.000'));
 expect('same draft revised without losing lawyer note',await p.locator('#nc-tekst').inputValue()===changed&&posts===1);
 expect('exact base and explicit instruction',commands[0].instruction==='Ispravi iznos na 20.000 dinara.'&&!('tekst' in commands[0]));expect('legal approval still disabled',await p.locator('#nc-odobri').isDisabled());
 await p.locator('#nc-n06-poredjenje summary').click();await p.selectOption('#nc-revision-choice','1');await p.waitForFunction(()=>document.querySelector('#nc-n06-poredjenje pre').textContent.includes('+Iznos je 20.000'));
 expect('stored revision diff visible',await p.locator('#nc-n06-poredjenje pre').textContent().then(x=>x.includes('-Iznos je 18.000')));
 await p.locator('#nc-instruction').scrollIntoViewIfNeeded();await p.screenshot({path:join(evidence,'instruction-desktop.png')});await p.setViewportSize({width:390,height:844});await p.locator('#nc-instruction').scrollIntoViewIfNeeded();await p.screenshot({path:join(evidence,'instruction-390.png')});
 mode='unknown';await p.reload();await p.locator('#nc-instruction-text').waitFor();
 expect('unknown receipt blocks blind resend',await p.getByRole('button',{name:'Pripremi izmenu po instrukciji',exact:true}).isDisabled()&&posts===1);mode='staleUnknown';await p.reload();await p.locator('#nc-instruction-text').waitFor();
 expect('unavailable source retains UNKNOWN warning and disables processing',
   await p.getByRole('button',{name:'Pripremi izmenu po instrukciji',exact:true}).isDisabled()&&posts===1
   &&await p.locator('#nc-instruction').innerText().then(t=>t.includes('Ishod prethodne instrukcije nije potvrđen')&&t.includes('Izvor trenutno nije potvrđen')));
 expect('no outside traffic or JS errors',outside.length===0&&errors.length===0);
 await writeFile(join(evidence,'browser-proof.json'),JSON.stringify({outcome:'PASS',checks,posts,real_auth:false,real_db:false,real_model:false,provider_calls:0},null,2));
}finally{await context?.close();await browser?.close();await f.zatvori();}
