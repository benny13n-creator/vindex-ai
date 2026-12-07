// S08 persisted source evidence and receipt_v1 DOM regression. Synthetic loopback HTTP fixture only;
// real Auth/DB/Storage/worker proof is the separate S02 service acceptance.
import assert from 'node:assert/strict';
import { createHash, randomUUID } from 'node:crypto';
import { mkdir, readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { chromium } from 'playwright';
import { pokreniFixture, json } from './fixtures/api-fixture.mjs';
import { napraviPredmete, predmetiRuta, predmetDetaljRuta, kombinuj } from './fixtures/predmeti-api.mjs';

const token='synthetic-s02-manual';
const accounts={ [token]:{id:'s02-A',predmeti:napraviPredmete('s02-A',1)} };
const matter=accounts[token].predmeti[0].id;
const jobs=new Map(),receipts=new Map(),posts=[],outside=[],errors=[];
let mode='normal',checks=0,browser,context,page;
const check=(name,value)=>{assert.ok(value,name);checks++;console.log('PASS '+name);};
async function intake(req,url,res){
  if(!url.pathname.startsWith('/api/smart-intake/'))return false;
  assert.equal(req.headers.authorization,'Bearer '+token);
  if(req.method==='POST'&&url.pathname==='/api/smart-intake/documents'){
    const pieces=[];for await(const x of req)pieces.push(x);
    const form=await new Response(Buffer.concat(pieces),{headers:{'Content-Type':req.headers['content-type']}}).formData();
    const files=form.getAll('files'),ids=form.getAll('receipt_ids');
    assert.equal(ids.length,files.length);assert.ok(ids.every(id=>/^[0-9a-f-]{36}$/.test(id)));
    posts.push([...ids]);
    const results=[];
    for(let i=0;i<files.length;i++){
      const file=files[i],rid=ids[i],hash=createHash('sha256').update(Buffer.from(await file.arrayBuffer())).digest('hex');
      const prior=receipts.get(rid);if(prior)assert.equal(prior.hash,hash);
      const id=prior?.id||randomUUID();
      if(!prior){receipts.set(rid,{id,hash});jobs.set(id,{id,filename:file.name,hash});}
      results.push({filename:file.name,receipt_id:rid,ishod:'prihvaceno',ok:true,job_id:id,already_submitted:!!prior});
    }
    if(mode==='lost'){
      mode='normal';
      // Headers are received, then the body is truncated after commit.
      // A reset before headers can trigger a browser transport retry.
      res.writeHead(202,{'Content-Type':'application/json','Content-Length':'1000','Connection':'close'});res.end('{');return true;
    }
    json(res,202,{idempotency_mode:mode==='legacy'?'legacy_content':'receipt_v1',rezultati:results,ukupno:results.length,nastavlja:false,preostali_fajlovi:[]});return true;
  }
  const original=/^\/api\/smart-intake\/jobs\/([0-9a-f-]+)\/original$/.exec(url.pathname);
  if(original&&req.method==='GET'){
    assert.ok(jobs.has(original[1]));
    res.writeHead(200,{'Content-Type':'application/octet-stream','Cache-Control':'no-store','Content-Disposition':'attachment; filename="synthetic-original.txt"'});
    res.end(Buffer.from('SYNTHETIC SAME ORIGINAL'));return true;
  }
  const match=/^\/api\/smart-intake\/jobs\/([0-9a-f-]+)$/.exec(url.pathname);
  if(match&&req.method==='GET'){
    const job=jobs.get(match[1]);assert.ok(job);
    if(mode==='status-outage'){json(res,503,{detail:'SYNTHETIC READ UNAVAILABLE'});return true;}
    json(res,200,{job:{id:job.id,status:'awaiting_review',attempts:0,last_error:null,original_filename:job.filename,predmet_id:null,prikacivanje:mode==='unknown-link'?'NEPOZNATO':'NIJE_PRIKACENO'},
      dokument:{tip:'other',tip_pouzdanost:.5,ocr_koriscen:true,poreklo:{version:1,ocr_used:true,ocr_language:'eng',source_id:mode==='wrong-source'?randomUUID():job.id,original_sha256:job.hash,unit:mode==='unpaginated'?'document':'page',pages:mode==='unpaginated'?[]:[{number:1},{number:2}]}},entiteti:[{entity_id:'entity-'+job.id,entity_type:'case_number',value:'P 1234/2026',confidence:.95,needs_review:false,corrected:false},{entity_id:'corrected-'+job.id,entity_type:'amount',value:'20.000 dinara',confidence:1,needs_review:false,corrected:true,izvorna_lokacija:{status:'LAWYER_CORRECTED',pages:[]}}],
      potrebna_provera:{razlog:'classification_uncertain',polja:['document_type']},dokumenti:[]});return true;
  }
  return false;
}
const fixture=await pokreniFixture(kombinuj(intake,predmetiRuta(accounts),predmetDetaljRuta(accounts,{})));
try{
  browser=await chromium.launch();context=await browser.newContext({viewport:{width:1440,height:900},reducedMotion:'reduce'});
  await context.route('**/*',route=>{if(new URL(route.request().url()).hostname==='127.0.0.1')return route.continue();outside.push(true);return route.abort();});
  await context.addInitScript(([key,value])=>{if(!sessionStorage.getItem('s02-init')){sessionStorage.setItem('s02-init','1');localStorage.setItem(key,value);}},
    ['sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:token,refresh_token:'synthetic',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'s02-A'}})]);
  page=await context.newPage();page.on('pageerror',e=>errors.push(e.name));
  const url=`http://127.0.0.1:${fixture.port}/?rezim=live#/predmeti/${matter}/prijem`;
  await page.goto(url);await page.locator('#pd-fajlovi').waitFor({state:'visible'});
  const upload=async name=>{
    await page.setInputFiles('#pd-fajlovi',{name,mimeType:'text/plain',buffer:Buffer.from('SYNTHETIC SAME ORIGINAL')});
    // Re-selecting the same physical file keeps its modification time.
    // Playwright's in-memory file otherwise gets a fresh current timestamp.
    await page.locator('#pd-fajlovi').evaluate(input=>Object.defineProperty(input.files[0],'lastModified',{value:1700000000000}));
    await page.click('#pd-otpremi');
  };
  const cards=()=>page.locator('#pd-poslovi .intake');
  await upload('synthetic-original.txt');await cards().first().getByText('Čeka vaš pregled',{exact:true}).waitFor();
  check('persisted exact source displays physical page numbers and original hash',await cards().first().locator('[data-poreklo="s08"]').innerText().then(t=>t.includes('1, 2')&&t.includes(createHash('sha256').update('SYNTHETIC SAME ORIGINAL').digest('hex').slice(0,12))));
  const downloading=page.waitForEvent('download');
  await cards().first().getByRole('button',{name:'Preuzmi original',exact:true}).click();
  const downloaded=await downloading;
  check('original download through actual V2 button preserves exact bytes',
    (await readFile(await downloaded.path())).equals(Buffer.from('SYNTHETIC SAME ORIGINAL')));
  check('manual correction never inherits a false source page',(await cards().first().innerText()).includes('ručna ispravka; lokacija nove vrednosti nije potvrđena'));
  check('actual selected OCR language is explicit',(await cards().first().locator('[data-poreklo="s08"]').innerText()).includes('Jezik OCR čitanja: engleski'));
  check('one explicit upload, one saved receipt/result card',posts.length===1&&jobs.size===1&&await cards().count()===1);
  check('current case and extracted reference are visible',(await cards().first().innerText()).includes('P 1234/2026'));
  mode='unknown-link';await page.reload();await cards().first().getByText('Čeka vaš pregled',{exact:true}).waitFor();
  mode='status-outage';await cards().first().getByRole('button',{name:'Proveri stanje obrade',exact:true}).click();
  await cards().first().getByText(/Stanje posla nije učitano zbog greške/).waitFor();
  if(process.env.S02_SCREENSHOTS){await mkdir(process.env.S02_SCREENSHOTS,{recursive:true});await page.screenshot({path:join(process.env.S02_SCREENSHOTS,'status-outage.png'),fullPage:true});}
  check('unavailable status is explicitly unknown, not a current review state',await cards().first().locator('.intake__state').getAttribute('data-stanje')==='nepoznato');
  check('saved source evidence remains visible during status outage',await cards().first().locator('[data-poreklo="s08"]').isVisible());
  check('unconfirmed cached state cannot authorize review',await cards().first().getByRole('button',{name:'Potvrđujem pregled',exact:true}).isDisabled());
  const oldDownload=page.waitForEvent('download');await cards().first().getByRole('button',{name:'Preuzmi original',exact:true}).click();
  check('independently authorized original remains accessible during status outage',(await readFile(await (await oldDownload).path())).equals(Buffer.from('SYNTHETIC SAME ORIGINAL')));
  check('download does not re-enable stale writes',await cards().first().getByRole('button',{name:'Potvrđujem pregled',exact:true}).isDisabled());
  mode='normal';await cards().first().getByRole('button',{name:'Proveri stanje obrade',exact:true}).click();await cards().first().getByText('Čeka vaš pregled',{exact:true}).waitFor();
  check('fresh confirmed read restores review action',await cards().first().getByRole('button',{name:'Potvrđujem pregled',exact:true}).isEnabled());
  mode='wrong-source';await page.reload();await cards().first().getByText('Čeka vaš pregled',{exact:true}).waitFor();
  check('another source identity never displays provenance as this original',await page.locator('[data-poreklo="s08"]').count()===0);
  mode='unpaginated';await page.reload();await cards().first().getByText('Čeka vaš pregled',{exact:true}).waitFor();
  check('unpaginated source never invents physical pages',(await cards().first().locator('[data-poreklo="s08"]').innerText()).includes('bez fizičke numeracije'));
  mode='normal';await page.reload();await cards().first().getByText('Čeka vaš pregled',{exact:true}).waitFor();
  check('review is explicit and no automatic finalize',await cards().first().getByRole('button',{name:'Potvrđujem pregled',exact:true}).isVisible());
  await upload('synthetic-new-delivery.txt');await page.waitForFunction(()=>document.querySelectorAll('#pd-poslovi .intake__state[data-stanje="awaiting_review"]').length===2);
  check('new delivery of same bytes keeps a separate receipt/job',posts.length===2&&posts[0][0]!==posts[1][0]&&jobs.size===2);
  await page.reload();await page.waitForFunction(()=>document.querySelectorAll('#pd-poslovi .intake__state[data-stanje="awaiting_review"]').length===2);
  check('source evidence survives reopening',await cards().first().locator('[data-poreklo="s08"]').isVisible());
  check('reload reads accepted jobs without another upload',posts.length===2&&await cards().count()===2);
  mode='lost';await upload('synthetic-lost-response.txt');await page.waitForFunction(()=>document.getElementById('pd-poruka').dataset.stanje==='nepoznato');
  check('lost response is unknown and never auto-repeated',posts.length===3&&jobs.size===3);
  await upload('synthetic-lost-response.txt');await page.waitForFunction(()=>document.querySelectorAll('#pd-poslovi .intake__state[data-stanje="awaiting_review"]').length===3);
  check('explicit same-receipt retry resolves one committed job',posts.length===4&&posts[2][0]===posts[3][0]&&jobs.size===3);
  mode='legacy';await upload('synthetic-unsupported-server.txt');await page.waitForFunction(()=>document.getElementById('pd-poruka').dataset.stanje==='nepoznato');
  check('old server protocol is refused explicitly',(await page.locator('#pd-poruka').innerText()).includes('Server nije potvrdio podršku za identitet prijema')&&await cards().count()===3&&posts.length===5);
  for(const width of [1440,390]){
    await page.setViewportSize({width,height:900});
    check('no horizontal overflow at '+width,await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    if(process.env.S02_SCREENSHOTS){await mkdir(process.env.S02_SCREENSHOTS,{recursive:true});await page.screenshot({path:join(process.env.S02_SCREENSHOTS,`manual-${width}.png`),fullPage:true});}
  }
  check('no finalize/send/delete',fixture.zahtevi.every(r=>r.metod==='GET'||r.putanja==='/api/smart-intake/documents'));
  check('no external request or JS exception',outside.length===0&&errors.length===0);
  console.log(JSON.stringify({criterion:'S08_SOURCE_UI',outcome:'PASS',checks,evidence:'actual DOM; synthetic HTTP/auth/storage double, not backend proof',provider_requests:0}));
}catch(error){
  if(page&&process.env.S02_SCREENSHOTS){await mkdir(process.env.S02_SCREENSHOTS,{recursive:true});await page.screenshot({path:join(process.env.S02_SCREENSHOTS,'failure.png'),fullPage:true});console.log(JSON.stringify({diagnostic:await page.locator('body').innerText(),request_paths:fixture.zahtevi.map(r=>[r.metod,r.putanja])}));}
  throw error;
}finally{
  try{await context?.close();await browser?.close();}finally{await fixture.zatvori();console.log(JSON.stringify({own_browser_and_fixture_closed:true}));}
}
