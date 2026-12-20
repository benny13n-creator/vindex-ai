// Synthetic HTTP/UI contract double, NOT GoTrue/PostgREST or OCR quality.
import { pokreniFixture, json } from './api-fixture.mjs';
import { napraviPredmete, predmetiRuta, predmetDetaljRuta, kombinuj } from './predmeti-api.mjs';
import { prijemRuta } from './pisanje-api.mjs';

export const token='night01-local-synthetic-only';
export const authKey='sb-czsxymueizfqrbbgqqob-auth-token';
export async function start() {
  const matters=napraviPredmete('syntheticA',2);
  for(const p of matters) Object.assign(p,{broj_predmeta:null,tuzilac:null,tuzeni:null,sud_naziv:null,vrednost_spora:null});
  matters[0].tuzilac='MANUAL ORIGINAL';
  const owner={id:'syntheticA',predmeti:matters};
  const users={[token]:owner};
  const decisions=[];const calls={ocr:0,model:0,external:0};
  const mapping={case_number:'broj_predmeta',plaintiff:'tuzilac',defendant:'tuzeni',court:'sud_naziv',amount:'vrednost_spora'};
  const intake=prijemRuta(users,{receiptV1:true,napreduj(job){
    if(job.dokument)return;
    job.status='awaiting_review';job.dokument={tip:'lawsuit',tip_pouzdanost:.99,ocr_koriscen:false};
    job.entiteti=Object.keys(mapping).map((type,i)=>({entity_id:'ent-'+i,entity_type:type,
      value:type==='case_number'?'P 999/26':'SYNTHETIC WRONG',confidence:.99,needs_review:false,corrected:false}));
    job.provera={razlog:'Potrebna pojedinačna potvrda polja'};
  }});
  const f=await pokreniFixture(kombinuj(async(req,url,res)=>{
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
    const old=decisions.find(d=>JSON.stringify(d.confirmed)===JSON.stringify(body.confirmed));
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
    Object.assign(matter,changes);const d={id:'synthetic-decision-'+decisions.length,confirmed:body.confirmed};decisions.push(d);
    json(res,200,{ok:true,decision_id:d.id,replayed:false});return true;
  },intake,predmetiRuta(users),predmetDetaljRuta(users,{})));
  return {...f,owner,matters,decisions,calls};
}

if(process.argv.includes('--serve')) {
  const f=await start();
  console.log('SYNTHETIC HTTP DOUBLE: http://127.0.0.1:'+f.port+'/?rezim=live#/predmeti/'+f.matters[0].id+'/prijem');
  console.log('Use the documented browser setup; no production login. Ctrl+C stops this owned fixture.');
  process.on('SIGINT',async()=>{await f.zatvori();process.exit(0);});
}
