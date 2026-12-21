// Actual V2 Chromium UI; local HTTP/Auth/storage doubles. No provider transport.
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';
import {pokreniFixture,json} from './fixtures/api-fixture.mjs';
import {napraviPredmete,predmetiRuta,predmetDetaljRuta,kombinuj} from './fixtures/predmeti-api.mjs';
import {rokoviRuta,citajTelo} from './fixtures/pisanje-api.mjs';
const out=process.env.NIGHT01_EVIDENCE;assert.ok(out);await mkdir(out,{recursive:true});
const token='SYNTHETIC-OBLIGATIONS-A',key='sb-czsxymueizfqrbbgqqob-auth-token';
const matters=napraviPredmete('kA',1),KOR={[token]:{id:'kA',predmeti:matters,rokovi:[],dogadjaji:[]}};
const item=(kind,id,label,date)=>({kind,id,key:kind+':'+id,matter_id:matters[0].id,matter_name:matters[0].naziv,label,date,time:kind==='rociste'?'10:00':'',source_revision:'a'.repeat(64),source_current:true,reminder:{state:'UNSET',at:null,decision_id:null}});
const H='00000000-0000-4000-8000-00000000e903',R='00000000-0000-4000-8000-00000000e904';
let items=[item('rociste',H,'SYNTHETIC HEARING','2030-03-15'),item('rok',R,'SYNTHETIC CONFIRMED DEADLINE','2030-03-14')];
let enabled=true,failed=false,unknown=false,reads=0,writes=0,decisions=[],readAt='2030-03-10T08:00:00+00:00';
const handler=async(req,url,res)=>{
 if(url.pathname==='/api/workspace' && req.headers.authorization==='Bearer '+token){
  json(res,200,{danas:[],kriticno:[],predstojece:[],za_pregled:[],na_cekanju:[],zavrseno_nedavno:[],ukupno_aktivnih:0,degradirani_izvori:[],provera_potpuna:true});return true;
 }
 if(!url.pathname.startsWith('/api/obaveze'))return false;
 if(req.headers.authorization!=='Bearer '+token){json(res,401,{detail:'Synthetic unauthorized'});return true;}
 if(req.method==='GET'){
  reads++;if(failed){json(res,503,{detail:'Synthetic unavailable'});return true;}
  json(res,200,enabled?{enabled:true,timezone:'Europe/Belgrade',read_at:readAt,items}: {enabled:false});return true;
 }
 assert.equal(req.method,'POST');writes++;
 if(unknown){json(res,503,{detail:'Synthetic unconfirmed'});return true;}
 const body=JSON.parse(await citajTelo(req)),selected=items.find(i=>url.pathname.includes('/'+i.id+'/'));
 assert.ok(selected);assert.equal(body.source_revision,selected.source_revision);
 assert.equal(body.previous_decision_id,selected.reminder.decision_id);
 decisions.push({body:structuredClone(body),id:selected.id});
 selected.reminder={decision_id:'synthetic-decision-'+decisions.length,at:body.local_time?body.local_time+':00+01:00':null,state:body.local_time?'SCHEDULED':'CANCELLED'};
 json(res,200,{ok:true,reminder:selected.reminder});return true;
};
const f=await pokreniFixture(kombinuj(handler,rokoviRuta(KOR),predmetiRuta(KOR),predmetDetaljRuta(KOR,{})));
const browser=await chromium.launch(),ctx=await browser.newContext({viewport:{width:1440,height:1000},reducedMotion:'reduce'}),external=[],errors=[];
await ctx.route('**/*',r=>{if(new URL(r.request().url()).hostname!=='127.0.0.1'){external.push('blocked');return r.abort();}return r.continue();});
await ctx.addInitScript(([k,t])=>{if(!sessionStorage.getItem('init')){sessionStorage.setItem('init','1');localStorage.setItem(k,JSON.stringify({access_token:t,refresh_token:'synthetic',expires_at:2000000000,user:{id:'kA'}}));}},[key,token]);
const p=await ctx.newPage();p.on('pageerror',e=>errors.push(e.message));
await p.clock.install({time:new Date('2030-03-10T08:00:00Z')});
const base='http://127.0.0.1:'+f.port+'/?rezim=live#/danas';
const hearing=()=>p.locator('#da-obaveze .today__item').filter({hasText:'SYNTHETIC HEARING'});
const refresh=async()=>{const n=reads;await p.reload();await p.waitForFunction(()=>document.querySelectorAll('#da-obaveze input[type=datetime-local]').length===2);assert.ok(reads>n);};
try{
 await p.goto(base);await p.getByLabel('Vreme podsetnika: SYNTHETIC HEARING',{exact:true}).waitFor();
 assert.equal(await p.locator('#da-obaveze .today__item').count(),2);
 assert.equal(await p.locator('#da-kalendar').isVisible(),false);
 await hearing().locator('input').fill('2030-03-12T09:30');await hearing().getByRole('button',{name:'Sačuvaj podsetnik',exact:true}).click();
 await hearing().getByText(/2030-03-12 09:30/).waitFor();assert.equal(decisions.length,1);
 await refresh();assert.equal(await hearing().locator('input').inputValue(),'2030-03-12T09:30');assert.equal(decisions.length,1);
 await p.screenshot({path:out+'/09-desktop-saved.png',fullPage:true});
 // Same choice after reload changes no business source. Readback, not localStorage, owns it.
 const audit=structuredClone(decisions);
 readAt='2030-03-12T08:29:00+00:00';await refresh();const beforeTimer=reads;
 items[0].reminder.state='DUE';readAt='2030-03-12T08:30:01+00:00';await p.clock.runFor(61000);
 await hearing().getByText('Vreme je za podsetnik u aplikaciji.',{exact:true}).waitFor();assert.deepEqual(decisions,audit);
 assert.ok(reads>beforeTimer,'Open view automatically re-reads at chosen time');
 await hearing().getByRole('button',{name:'Ukloni podsetnik',exact:true}).click();
 await hearing().getByText('Podsetnik je uklonjen; obaveza ostaje otvorena.',{exact:true}).waitFor();assert.equal(decisions.length,2);
 // Source changed after the view was loaded; stale server response cannot claim success.
 unknown=true;await hearing().locator('input').fill('2030-03-13T10:00');await hearing().getByRole('button',{name:'Sačuvaj podsetnik',exact:true}).click();
 await p.getByText(/Izbor nije potvrđen\. Pregled se ponovo čita/).waitFor();assert.equal(decisions.length,2);unknown=false;
 items[0].source_current=false;await refresh();assert.equal(await hearing().getByRole('button',{name:'Sačuvaj podsetnik',exact:true}).isDisabled(),true);
 await p.screenshot({path:out+'/09-source-changed.png',fullPage:true});
 // Postponed hearing is replaced, not retitled/reused with its old reminder.
 items[0]=item('rociste','00000000-0000-4000-8000-00000000e906','SYNTHETIC REPLACEMENT','2030-03-20');await refresh();
 assert.equal(await hearing().count(),0);const replacement=p.locator('#da-obaveze .today__item').filter({hasText:'SYNTHETIC REPLACEMENT'});
 assert.equal(await replacement.locator('input').inputValue(),'');assert.equal(decisions.length,2);
 await p.setViewportSize({width:390,height:844});
 await p.keyboard.press('Escape');
 await replacement.locator('input').scrollIntoViewIfNeeded();
 await p.screenshot({path:out+'/09-mobile-replacement.png',fullPage:true});
 assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,'No mobile horizontal overflow');
 // Unavailable is not an empty/successful day; feature OFF exposes no chooser.
 failed=true;await p.reload();await p.getByText(/izbori podsetnika nisu učitani/).waitFor();
 await p.screenshot({path:out+'/09-unavailable.png',fullPage:true});failed=false;enabled=false;await p.reload();
 await p.waitForFunction(()=>document.querySelector('#da-stanje').dataset.stanje!=='ucitavanje');
 assert.equal(await p.locator('#da-obaveze input[type=datetime-local]').count(),0);
 assert.equal(await p.locator('#da-kalendar').evaluate(e=>!e.closest('section').hidden),true);
 assert.deepEqual(errors,[]);assert.equal(external.length,0);
 assert.equal(f.zahtevi.filter(z=>/email|sms|viber|whatsapp|push|posalji|ics/.test(z.putanja)).length,0);
 await writeFile(out+'/browser.json',JSON.stringify({result:'PASS',boundary:'V2 Chromium with HTTP/Auth/DB doubles',reads,writes,decisions,external_attempts:external.length,page_errors:errors,sources:items},null,2));
 console.log('PASS #9: unified 2 sources; chosen time/readback/reload; due/cancel; unknown write; source changed; postponed replacement; mobile; unavailable; OFF; 0 external attempts. HTTP/Auth/DB doubles.');
}catch(e){await p.screenshot({path:out+'/09-FAIL.png',fullPage:true});throw e;}
finally{await ctx.close();await browser.close();await f.zatvori();}
