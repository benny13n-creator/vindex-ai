// Actual V2 form and request body; explicit HTTP/Auth doubles only.
import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {mkdir} from 'node:fs/promises';
import {join} from 'node:path';
import {pokreniFixture,json} from './fixtures/api-fixture.mjs';
import {napraviPredmete,predmetiRuta,predmetDetaljRuta,kombinuj} from './fixtures/predmeti-api.mjs';
import {citajTelo} from './fixtures/pisanje-api.mjs';
const token='S067_SYNTHETIC_SESSION',uid='S067_SYNTHETIC_OWNER',cases=napraviPredmete(uid,1),pid=cases[0].id,key='b'.repeat(64);
const users={[token]:{id:uid,predmeti:cases}},writes=[],outside=[],errors=[];
let saved=false;
const event={id:'HEARING_FIXTURE',predmet_id:pid,sud:'SINTETICKI SUD',datum:'2099-12-10',vreme:'10:00',status:'zakazano',source_review:'REVIEW_REQUIRED'};
async function route(req,url,res){
 if(url.pathname==='/api/rocista/predlozi'){json(res,200,{predlozi:saved?[]:[{...event,kljuc:key,predlog_ref:key,izvori:[{naziv:'Poziv A.pdf',citat:'SINTETICKI CITAT'}]}]});return true;}
 if(url.pathname!=='/api/rocista')return false;
 assert.equal(req.headers.authorization,'Bearer '+token);
 if(req.method==='GET'){json(res,200,{rocista:saved?[event]:[]});return true;}
 const body=JSON.parse(await citajTelo(req));writes.push(body);saved=true;
 json(res,409,{detail:'SYNTHETIC_SOURCE_CHANGED_AFTER_ROW_COMMIT'});return true;
}
const f=await pokreniFixture(kombinuj(route,predmetiRuta(users),predmetDetaljRuta(users,{})));
const browser=await chromium.launch();const context=await browser.newContext({viewport:{width:1440,height:1000}});
let checks=0;const check=(name,ok)=>{assert.ok(ok,name);console.log('PASS '+name);checks++;};
try{
 await context.route('**/*',r=>{if(new URL(r.request().url()).hostname==='127.0.0.1')return r.continue();outside.push(true);return r.abort();});
 await context.addInitScript(({uid,token})=>localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:token,expires_at:Math.floor(Date.now()/1000)+3600,user:{id:uid}})),{uid,token});
 const p=await context.newPage();p.on('pageerror',e=>errors.push(e.message));
 await p.goto(`http://127.0.0.1:${f.port}/?rezim=live#/predmeti/${pid}/rad`);
 await p.getByRole('button',{name:'Proveri i zakaži',exact:true}).click();
 check('selecting proposal does not write',writes.length===0);
 await p.locator('#roc-sacuvaj').click();
 await p.waitForFunction(()=>document.querySelector('#roc-poruka').textContent.includes('upis je možda već sačuvan'));
 check('actual create body retains exact origin key and revision',writes.length===1&&writes[0].predlog_kljuc===key&&writes[0].predlog_ref===key&&writes[0].predmet_id===pid);
 check('partial commit conflict refreshes row with explicit source warning',await p.locator('#roc-lista').innerText().then(t=>t.includes('Potreban je nov pregled')));
 await p.reload();await p.locator('#roc-lista .hearing').waitFor();
 check('reload keeps review reason without a second write',writes.length===1&&await p.locator('#roc-lista').innerText().then(t=>t.includes('izlazne radnje su zaustavljene')));
 await p.locator('#roc-otvori').click();await p.locator('#roc-sud').fill('Ručni sud');await p.locator('#roc-datum').fill('2099-12-11');await p.locator('#roc-sacuvaj').click();
 await p.waitForFunction(()=>document.querySelector('#roc-poruka').textContent.includes('Server je odbio'));
 check('manual form clears prior origin reference',writes.length===2&&!('predlog_ref' in writes[1])&&!('predlog_kljuc' in writes[1]));
 check('no external traffic or browser errors',outside.length===0&&errors.length===0);
 const out=process.env.BENI_EVIDENCE_DIR;if(out){await mkdir(out,{recursive:true});await p.screenshot({path:join(out,'hearing-origin-review.png'),fullPage:true});}
 console.log(`${checks}/${checks} PASS`);
}finally{await context.close();await browser.close();await f.zatvori();}
