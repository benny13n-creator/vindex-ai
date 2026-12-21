// Synthetic HTTP/UI contract double, NOT GoTrue/PostgREST or OCR quality.
import { pokreniFixture, json } from './api-fixture.mjs';
import { napraviPredmete, predmetiRuta, predmetDetaljRuta, kombinuj } from './predmeti-api.mjs';
import { prijemRuta, novPredmetRuta, pretragaRuta } from './pisanje-api.mjs';
import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';

export const token='night01-local-synthetic-only';
export const tokenB='night01-local-synthetic-B-only';
export const authKey='sb-czsxymueizfqrbbgqqob-auth-token';
export async function start({sources=false,summons=false,manual=false}={}) {
  if(summons)sources=true;
  const pageNo=summons?1:2;
  const pdf=sources?await readFile(new URL('../../../tests/fixtures/night01/'+(summons?'summons.pdf':'pages.pdf'),import.meta.url)):null;
  const pdfHash=pdf?createHash('sha256').update(pdf).digest('hex'):null;
  const png=sources?await readFile(new URL('../../../tests/fixtures/night01/'+(summons?'summons-page1.png':'page2.png'),import.meta.url)):null;
  const matters=napraviPredmete('syntheticA',2);
  for(const p of matters) Object.assign(p,{broj_predmeta:null,tuzilac:null,tuzeni:null,sud_naziv:null,vrednost_spora:null});
  matters[0].tuzilac='MANUAL ORIGINAL';
  const owner={id:'syntheticA',predmeti:matters};
  const ownerB={id:"syntheticB",predmeti:napraviPredmete("syntheticB",2)};
  const users={[token]:owner,[tokenB]:ownerB};
  const searchControl={legacy:false};
  const drafts=new Map();const draftControl={fail:false};
  const decisions=[];const calls={ocr:0,model:0,external:0};
  const mapping={case_number:'broj_predmeta',plaintiff:'tuzilac',defendant:'tuzeni',court:'sud_naziv',amount:'vrednost_spora'};
  const intake=prijemRuta(users,{receiptV1:true,napreduj(job){
    if(job.dokument)return;
    job.status='awaiting_review';job.dokument={tip:'lawsuit',tip_pouzdanost:.99,ocr_koriscen:false};
    job.entiteti=Object.keys(mapping).map((type,i)=>({entity_id:'ent-'+i,entity_type:type,
      value:type==='case_number'?'P 999/26':'SYNTHETIC WRONG',confidence:.99,needs_review:false,corrected:false}));
    job.provera={razlog:'Potrebna pojedinačna potvrda polja'};
    if(sources){
      job.dokument.poreklo={version:1,source_id:job.id,original_sha256:pdfHash,unit:'page',pages:summons?[{number:1}]:[{number:1},{number:2}]};
      job.entiteti.forEach(e=>{e.izvorna_lokacija=e.entity_type==='court'?{status:'FOUND',pages:[pageNo]}:{status:'NOT_LOCATED',pages:[]};});
      job.entiteti.find(e=>e.entity_type==='court').value='Osnovni sud u Beogradu';
    }
    if(summons){
      job.dokument.tip='other';job.dokument.tip_pouzdanost=.4;
      job.dokument.pregled_izvora={version:1,source_id:job.id,original_sha256:pdfHash,document_kind:'court_summons',truncated:false,
        hearing_proposals:[{date:'2030-03-15',time:'10:30',room:'2',source_quote:'Rociste 15.03.2030. u 10:30, sala 2.',state:'PROPOSED'}],
        relative_deadlines:[{text:'8 dana',trigger_text:'od prijema',confirmed_receipt_date:null,calendar_date:null,source_quote:'Dopuna u roku od 8 dana od prijema.',state:'NEEDS_LAWYER_REVIEW'}]};
    }
  }});
  const f=await pokreniFixture(kombinuj(async(req,url,res)=>{
    if(manual && req.method==='GET' && url.pathname==='/api/__night01'){
      const enter=(t,id,path)=>'localStorage.setItem('+JSON.stringify(authKey)+',JSON.stringify('+JSON.stringify({access_token:t,refresh_token:'synthetic-only',expires_at:Math.floor(Date.now()/1000)+3600,user:{id}})+'));location.href='+JSON.stringify('/?rezim=live'+path)+';';
      const a=enter(token,owner.id,'#/predmeti/'+matters[0].id+'/prijem'),b=enter(tokenB,ownerB.id,'#/predmeti/'+ownerB.predmeti[0].id+'/prijem');
      res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'});
      res.end('<!doctype html><html lang="sr"><meta charset="utf-8"><title>Night 01 lokalna proba</title><h1>Samo sintetički HTTP/Auth/DB dvojnici</h1><p>Nema stvarnog Auth, PostgreSQL, OCR ili modela u ovoj ručnoj instanci. Ne unosite stvarne podatke.</p><button id="enter-a">Uđi kao sintetički A</button> <button id="enter-b">Uđi kao sintetički B</button><p><a href="/api/__night01/source">Preuzmi sintetički PDF sa dve strane</a></p><p>Otpremite taj PDF. Otvorite stranu uz polje suda, ispravite i potvrdite polja pojedinačno. Na Nov predmet proverite odvojena polja i Sačuvaj/Učitaj prijem. Pretraga i duplikati rade bez obrađivača.</p><script>document.getElementById("enter-a").onclick=function(){'+a+'};document.getElementById("enter-b").onclick=function(){'+b+'};</script></html>');return true;
    }
    if(manual && req.method==='GET' && url.pathname==='/api/__night01/source'){
      res.writeHead(200,{'Content-Type':'application/pdf','Content-Disposition':'attachment; filename="synthetic-pages.pdf"','Cache-Control':'no-store'});res.end(pdf);return true;
    }
    if(url.pathname==='/api/smart-intake/capabilities'){json(res,200,{ocr_language_confirmation:true,ocr_languages:['eng','srp+eng','srp_latn+eng']});return true;}
    if(url.pathname==='/api/smart-intake/draft'){
      const u=users[(req.headers.authorization||'').replace(/^Bearer /,'')];
      if(!u){json(res,401,{});return true;}
      let row=drafts.get(u.id)||{ok:true,version:0,saved:null};
      if(req.method==='POST'){
        const chunks=[];for await(const b of req)chunks.push(b);const x=JSON.parse(Buffer.concat(chunks));
        if(draftControl.fail){json(res,503,{});return true;}
        if(x.expected!==row.version && JSON.stringify(row.saved)!==JSON.stringify(x.content)){json(res,409,{});return true;}
        if(JSON.stringify(row.saved)!==JSON.stringify(x.content))row={ok:true,version:row.version+1,saved:x.content};
        drafts.set(u.id,row);
      }
      json(res,200,row);return true;
    }
    if(sources&&/\/api\/smart-intake\/jobs\/[^/]+\/original(?:\/pages\/[12])?$/.test(url.pathname)){
      const caller=users[(req.headers.authorization||'').replace(/^Bearer /,'')];
      if(!caller){json(res,401,{});return true;}
      if(!caller.poslovi?.[url.pathname.split('/')[4]]){json(res,404,{});return true;}
      calls.original=(calls.original||0)+1;
      const preview=/\/pages\/[12]$/.test(url.pathname);
      if(preview&&!url.pathname.endsWith('/pages/'+pageNo)){json(res,422,{});return true;}
      res.writeHead(200,{'Content-Type':preview?'image/png':'application/octet-stream','X-Vindex-Original-SHA256':pdfHash,
        ...(preview?{'X-Vindex-Original-Page':String(pageNo),'X-Vindex-Preview-SHA256':createHash('sha256').update(png).digest('hex')}:{})});res.end(preview?png:pdf);return true;
    }
    if(!/\/api\/smart-intake\/jobs\/[^/]+\/fields$/.test(url.pathname))return false;
    const k=users[String(req.headers.authorization||'').replace(/^Bearer /,'')];
    if(!k){json(res,401,{});return true;}
    const id=url.pathname.split('/')[4], job=k.poslovi?.[id];
    if(!job?.predmet_id){json(res,404,{});return true;}
    const matter=k.predmeti.find(p=>p.id===job.predmet_id);
    const current=Object.fromEntries(Object.values(mapping).map(key=>[key,matter[key]??null]));
    const reviewed=job.entiteti.filter(e=>e.corrected).map(e=>({id:e.entity_id,raw:e.value,field:mapping[e.entity_type]}));
    if(req.method==='GET'){json(res,200,{ok:true,predmet_id:matter.id,current,source_hash:'a'.repeat(64),reviewed});return true;}
    const chunks=[];for await(const c of req)chunks.push(c);
    const body=JSON.parse(Buffer.concat(chunks));
    if(body.expected._source_hash!=='a'.repeat(64)){json(res,409,{});return true;}
    const old=decisions.find(d=>d.actor===k.id && d.job===id && JSON.stringify(d.confirmed)===JSON.stringify(body.confirmed));
    if(old){json(res,200,{ok:true,decision_id:old.id,replayed:true});return true;}
    const changes={};
    for(const x of body.confirmed){
      const e=reviewed.find(e=>e.id===x.id&&e.raw===x.raw);
      if(!e){json(res,409,{});return true;}
      if(body.expected[e.field]!==current[e.field]){json(res,409,{});return true;}
      let value=e.field==='vrednost_spora'?Number(e.raw.replace(/\./g,'').replace(',','.').replace(/ dinara$/,'')).toFixed(2):e.raw;
      if(current[e.field]&&current[e.field]!==value&&!body.replace.includes(e.field)){
        json(res,200,{ok:true,conflict:true,current});return true;
      }
      changes[e.field]=value;
    }
    Object.assign(matter,changes);const d={id:'synthetic-decision-'+decisions.length,actor:k.id,job:id,confirmed:body.confirmed};decisions.push(d);
    json(res,200,{ok:true,decision_id:d.id,replayed:false});return true;
  },intake,novPredmetRuta(users),pretragaRuta(users,searchControl),predmetiRuta(users),predmetDetaljRuta(users,{})));
  return {...f,owner,ownerB,matters,decisions,calls,pdfHash,drafts,draftControl,searchControl};
}

if(process.argv.includes('--serve')) {
  const f=await start();
  console.log('SYNTHETIC HTTP DOUBLE: http://127.0.0.1:'+f.port+'/?rezim=live#/predmeti/'+f.matters[0].id+'/prijem');
  console.log('Use the documented browser setup; no production login. Ctrl+C stops this owned fixture.');
  process.on('SIGINT',async()=>{await f.zatvori();process.exit(0);});
}
