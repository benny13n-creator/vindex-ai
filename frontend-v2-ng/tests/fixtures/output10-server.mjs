// Existing V2 with explicit local HTTP/Auth/DB doubles. No real service claim.
import {readFile,writeFile} from 'node:fs/promises';
import {pokreniFixture,json} from './api-fixture.mjs';
import {napraviPredmete,predmetiRuta,predmetDetaljRuta,kombinuj} from './predmeti-api.mjs';
import {nacrtRuta,citajTelo} from './pisanje-api.mjs';
import {createHash} from 'node:crypto';
const E=JSON.parse(await readFile(new URL('../../../tests/fixtures/output10/expected.json',import.meta.url),'utf8'));
const sha=b=>createHash('sha256').update(b).digest('hex');
const token='SYNTHETIC-OUTPUT10-X',matters=napraviPredmete('kA',2);
matters[0].id=E.matter_a;matters[1].id=E.matter_b;
matters[0].naziv='SYNTHETIC OUTPUT A';matters[1].naziv='SYNTHETIC OUTPUT B';
const drafts=[{id:E.draft_a,predmet_id:E.matter_a,naziv:'Dopis A',tekst:E.text_revision_2,rev:2,sha256:sha(E.text_revision_2)},
 {id:E.draft_b,predmet_id:E.matter_b,naziv:'Dopis B',tekst:E.draft_b_text,rev:1,sha256:sha(E.draft_b_text)}]
 .map(x=>({...x,tip:'odgovor_klijentu',status:'pending',client_reply:{approval_available:false,stanje_izvora:'AKTUELNI_SNAPSHOT'},created_at:'2030-03-10T08:00:00Z'}));
const users={[token]:{id:'kA',predmeti:matters,staging:drafts}},initial=JSON.stringify(drafts);
let prepares=[],downloads=[],emlPrepares=[],emlDownloads=[],enabled=true,failed=false;
const raw=await readFile(process.env.OUTPUT10_WORD_FILE);
const eml=process.env.OUTPUT10_EML_FILE?await readFile(process.env.OUTPUT10_EML_FILE):null;
const meta={id:'00000000-0010-4000-8000-000000000901',kind:'docx',revision:2,text_sha256:sha(E.text_revision_2),
 sha256:sha(raw),bytes:raw.length,filename:'Nacrt-rev-2.docx',memorandum_sha256:'c'.repeat(64)};
const handler=async(req,url,res)=>{
 const p=url.pathname;
 if(p==='/api/output10-test/control'){
  const b=JSON.parse(await citajTelo(req));enabled=b.enabled??enabled;failed=b.failed??failed;json(res,200,{ok:true});return true;
 }
 if(p==='/api/output10-test/observation'){
  json(res,200,{prepares,downloads,emlPrepares,emlDownloads,drafts_unchanged:JSON.stringify(drafts)===initial,mutations:mutations.length});return true;
 }
 if(p==='/api/workspace'){json(res,200,{danas:[],kriticno:[],predstojece:[],za_pregled:[],na_cekanju:[],zavrseno_nedavno:[],ukupno_aktivnih:0,degradirani_izvori:[],provera_potpuna:true});return true;}
 if(!p.includes('/izvoz')&&!p.includes('/docx-artefakt')&&!p.includes('/izlazi/')&&!p.includes('/poruke/eml'))return false;
 if(req.headers.authorization!=='Bearer '+token){json(res,401,{});return true;}
 if(failed){json(res,503,{});return true;}
 const emlId='00000000-0010-4000-8000-000000000902';
 if(p==='/api/predmeti/'+E.matter_a+'/poruke/eml'&&eml){
  const b=JSON.parse(await citajTelo(req));
  if(b.attachment_id!==meta.id||b.attachment_sha256!==meta.sha256||b.recipient!==E.recipient||b.recipient_confirmed!==true||b.subject!==E.subject||b.body!==E.mail_body){json(res,409,{});return true;}
  emlPrepares.push(b);json(res,200,{...meta,id:emlId,kind:'eml',gmail_draft_created:false,sent:false});return true;
 }
 if(p==='/api/predmeti/'+E.matter_a+'/poruke/eml/'+emlId&&eml){emlDownloads.push(emlId);res.writeHead(200,{'Content-Type':'message/rfc822','Content-Disposition':'attachment; filename="Neposlata-poruka.eml"','Cache-Control':'no-store'});res.end(eml);return true;}
 const draft=drafts.find(x=>p.includes('/'+x.predmet_id+'/nacrti/'+x.id));
 if(p.endsWith('/izvoz')&&draft){json(res,200,enabled?{enabled:true,current_revision:draft.rev,
  revisions:[{revision:draft.rev,sha256:draft.sha256}],memorandum:{naziv:'SYNTHETIC OFFICE X',sha256:'c'.repeat(64)},artifacts:prepares.length?[meta]:[]}:{enabled:false});return true;}
 if(p.endsWith('/docx-artefakt')&&draft){
  const b=JSON.parse(await citajTelo(req));
  if(!enabled||b.revision!==draft.rev||b.text_sha256!==draft.sha256||b.memorandum_sha256!=='c'.repeat(64)){json(res,409,{});return true;}
  prepares.push({matter:draft.predmet_id,draft:draft.id,body:b});json(res,200,meta);return true;
 }
 if(p==='/api/predmeti/'+E.matter_a+'/izlazi/'+meta.id&&enabled){downloads.push(meta.id);res.writeHead(200,{'Content-Type':'application/vnd.openxmlformats-officedocument.wordprocessingml.document','Content-Disposition':'attachment; filename="Nacrt-rev-2.docx"','Cache-Control':'no-store'});res.end(raw);return true;}
 json(res,404,{});return true;
};
const mutations=[];
const f=await pokreniFixture(kombinuj(handler,nacrtRuta(users,{upisano:(p,b)=>mutations.push({p,b})}),predmetiRuta(users),predmetDetaljRuta(users,{})));
console.log(JSON.stringify({port:f.port,token,matter:E.matter_a,draft:E.draft_a,other_matter:E.matter_b,other_draft:E.draft_b}));
let stopping=false;
async function stop(){if(stopping)return;stopping=true;await f.zatvori();process.exit(0);}
process.on('SIGTERM',stop);process.on('SIGINT',stop);
