// Existing V2 with explicit local HTTP/Auth/DB doubles. No real service claim.
import {readFile,writeFile} from 'node:fs/promises';
import {pokreniFixture,json} from './api-fixture.mjs';
import {napraviPredmete,predmetiRuta,predmetDetaljRuta,kombinuj} from './predmeti-api.mjs';
import {nacrtRuta,naplataRuta,citajTelo} from './pisanje-api.mjs';
import {createHash} from 'node:crypto';
import {gzipSync} from 'node:zlib';
const E=JSON.parse(await readFile(new URL('../../../tests/fixtures/output10/expected.json',import.meta.url),'utf8'));
const sha=b=>createHash('sha256').update(b).digest('hex');
const token='SYNTHETIC-OUTPUT10-X',matters=napraviPredmete('kA',2);
matters[0].id=E.matter_a;matters[1].id=E.matter_b;
matters[0].naziv='SYNTHETIC OUTPUT A';matters[1].naziv='SYNTHETIC OUTPUT B';
const drafts=[{id:E.draft_a,predmet_id:E.matter_a,naziv:'Dopis A',tekst:E.text_revision_2,rev:2,sha256:sha(E.text_revision_2)},
 {id:E.draft_b,predmet_id:E.matter_b,naziv:'Dopis B',tekst:E.draft_b_text,rev:1,sha256:sha(E.draft_b_text)}]
 .map(x=>({...x,tip:'odgovor_klijentu',status:'pending',client_reply:{approval_available:false,stanje_izvora:'AKTUELNI_SNAPSHOT'},created_at:'2030-03-10T08:00:00Z'}));
const users={[token]:{id:'kA',predmeti:matters,staging:drafts}},initial=JSON.stringify(drafts);
users[token].stavke=[1,2].map(n=>({id:E.billing['entry_'+n],user_id:'kA',predmet_id:E.matter_a,
 opis:'SYNTHETIC approved N5 '+n,iznos_rsd:Number(E.billing['entry_'+n+'_rsd']),datum:'2030-03-10',obracunato:false,tip:'ostalo'}));
const INVOICE=process.env.OUTPUT10_INVOICE_MANIFEST?JSON.parse(await readFile(process.env.OUTPUT10_INVOICE_MANIFEST,'utf8')):null;
const invoiceRow=INVOICE?INVOICE.after_restart.invoices[0]:null;
const invoicePdf=INVOICE?await readFile(new URL('invoice.pdf','file:///'+process.env.OUTPUT10_INVOICE_MANIFEST.replaceAll('\\','/'))):null;
let invoices=[],previews=[],approvals=[],loseInvoice=process.env.OUTPUT10_LOSE_INVOICE_REPLY==='1';
let prepares=[],downloads=[],emlPrepares=[],emlDownloads=[],enabled=true,failed=false;
const testDraft=process.env.OUTPUT10_TEST_DRAFT==='1';
let testCreates=0,testReads=0,testState='NOT_REQUESTED';
// UI protocol double only: these counters never call Google or the live adapter.
const gmailUi=process.env.OUTPUT10_GMAIL_UI==='1';
let gmailCreates=0,gmailReads=0,gmailState='NOT_REQUESTED';
// The native billing probe has no Word step. Do not require a stale sibling
// artifact or manufacture a replacement DOCX just to boot its HTTP proxy.
const nativeBilling=Boolean(process.env.OUTPUT10_NATIVE_BILLING_BASE);
const raw=nativeBilling?null:await readFile(process.env.OUTPUT10_WORD_FILE);
const eml=process.env.OUTPUT10_EML_FILE?await readFile(process.env.OUTPUT10_EML_FILE):null;
const archive=process.env.OUTPUT10_ARCHIVE_FILE?await readFile(process.env.OUTPUT10_ARCHIVE_FILE):null;
let archiveRequests=0;
const meta=raw?{id:'00000000-0010-4000-8000-000000000901',kind:'docx',revision:2,text_sha256:sha(E.text_revision_2),
 sha256:sha(raw),bytes:raw.length,filename:'Nacrt-rev-2.docx',memorandum_sha256:'c'.repeat(64)}:null;
const handler=async(req,url,res)=>{
 const p=url.pathname;
 if(process.env.OUTPUT10_NATIVE_BILLING_BASE &&
    (p==='/billing/faktura'||p==='/billing/entries'||/^\/billing\/predmet\/[A-Fa-f0-9-]+\/izdavanje$/.test(p))){
  const base=new URL(process.env.OUTPUT10_NATIVE_BILLING_BASE);
  if(base.protocol!=='http:'||base.hostname!=='127.0.0.1'||!base.port||base.pathname!=='/'||base.search||base.username||base.password)throw new Error('OWNED_LOOPBACK_REQUIRED');
  if(req.headers.authorization!=='Bearer '+token){json(res,401,{});return true;}
  if(!['GET','POST'].includes(req.method)||req.method==='POST'&&p!=='/billing/faktura'){json(res,403,{});return true;}
  const body=req.method==='POST'?await citajTelo(req):undefined;
  const response=await fetch(new URL(p+url.search,base),{method:req.method,body,
   headers:{'Content-Type':'application/json',Authorization:'Bearer SYNTHETIC-X'},redirect:'error',signal:AbortSignal.timeout(12000)});
  const value=await response.text();if(Buffer.byteLength(value)>4*1024*1024)throw new Error('OWNED_RESPONSE_LIMIT');
  json(res,response.status,value);return true;
 }
 if(p==='/api/output10-test/enter'){
  res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','Referrer-Policy':'no-referrer'});
  res.end(`<!doctype html><meta charset="utf-8"><h1>#10 — samo lokalna sintetička proba</h1>
   <p>Auth, HTTP, baza i transport su testni dvojnici. Gmail i produkcija nisu povezani. Ništa se ne šalje.</p>
   <button id="enter">Uđi u sintetički predmet A</button><script>document.querySelector('#enter').onclick=()=>{
    localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',JSON.stringify({access_token:${JSON.stringify(token)},refresh_token:'synthetic',expires_at:2000000000,user:{id:'kA'}}));
    location.href='/?rezim=live#/predmeti/${E.matter_a}';};</script>`);return true;
 }
 if(p==='/api/output10-test/control'){
  const b=JSON.parse(await citajTelo(req));enabled=b.enabled??enabled;failed=b.failed??failed;json(res,200,{ok:true});return true;
 }
 if(p==='/api/output10-test/observation'){
  json(res,200,{prepares,downloads,emlPrepares,emlDownloads,invoices,previews,approvals,archiveRequests,testCreates,testReads,testState,gmailCreates,gmailReads,gmailState,sends:0,drafts_unchanged:JSON.stringify(drafts)===initial,mutations:mutations.length});return true;
 }
 if(p.startsWith('/api/export/predmet/')){
  if(req.headers.authorization!=='Bearer '+token){json(res,401,{});return true;}
  if(!archive||!enabled){json(res,200,{enabled:false});return true;}
  if(p!=='/api/export/predmet/'+E.matter_a){json(res,409,{detail:'SYNTHETIC_UNVERIFIED_ORIGINAL'});return true;}
  if(req.method==='GET'){json(res,200,{enabled:true,complete:process.env.OUTPUT10_COMPLETE_ARCHIVE==='1',scope_version:'complete_authorized_case_v2',snapshot:sha(archive),documents:2});return true;}
  const b=JSON.parse(await citajTelo(req));if(b.snapshot!==sha(archive)){json(res,409,{});return true;}
  archiveRequests++;
  const payload=process.env.OUTPUT10_GZIP_ARCHIVE==='1'?gzipSync(archive):archive;
  res.writeHead(200,{'Content-Type':'application/zip','Content-Length':payload.length,
    ...(process.env.OUTPUT10_GZIP_ARCHIVE==='1'?{'Content-Encoding':'gzip'}:{}),
    'X-Vindex-Archive-Bytes':process.env.OUTPUT10_CORRUPT_LENGTH==='1'?archive.length+1:archive.length,
    'X-Vindex-Archive-SHA256':process.env.OUTPUT10_CORRUPT_ARCHIVE==='1'?'0'.repeat(64):sha(archive),
    'Content-Disposition':'attachment; filename="Spis-A.zip"','Cache-Control':'private, no-store'});
  res.end(process.env.OUTPUT10_TRUNCATE_ARCHIVE==='1'?payload.subarray(0,payload.length-20):payload);return true;
 }
 if(p==='/api/workspace'){json(res,200,{danas:[],kriticno:[],predstojece:[],za_pregled:[],na_cekanju:[],zavrseno_nedavno:[],ukupno_aktivnih:0,degradirani_izvori:[],provera_potpuna:true});return true;}
 if(p.startsWith('/billing/predmet/')&&p.endsWith('/izdavanje')){
  if(!INVOICE){json(res,200,{enabled:false});return true;}
  json(res,200,{enabled:true,clients:p.includes(E.matter_a)?[{id:'00000000-0010-4000-8000-000000000501',name:E.client_a,eligible:true}]:[],invoices:p.includes(E.matter_a)?invoices:[]});return true;
 }
 if(p==='/billing/faktura/pregled'&&INVOICE){
  const b=JSON.parse(await citajTelo(req));previews.push(b);
  if(b.predmet_id!==E.matter_a||b.output10.explicit_approval){json(res,409,{});return true;}
  json(res,200,{invoice_created:false,fingerprint:'d'.repeat(64),preview:{base_rsd:2000.75,vat_rsd:400.15,total_rsd:2400.90,currency:'RSD'}});return true;
 }
 if(p==='/billing/faktura'&&req.method==='POST'&&INVOICE){
  const b=JSON.parse(await citajTelo(req));approvals.push(b);
  if(b.predmet_id!==E.matter_a||b.output10?.explicit_approval!==true||b.output10.expected_fingerprint!=='d'.repeat(64)||!b.output10.key){json(res,409,{});return true;}
  const f={id:invoiceRow[0],user_id:'kA',predmet_id:E.matter_a,broj_fakture:invoiceRow[1],number:invoiceRow[1],status:'izdata',iznos_sa_pdv:2400.90,output10_key:b.output10.key};
  if(!invoices.length)invoices.push(f);
  users[token].fakture=invoices;
  for(const e of users[token].stavke){e.faktura_id=f.id;e.obracunato=true;}
  if(loseInvoice){loseInvoice=false;json(res,503,{detail:'SYNTHETIC_COMMIT_REPLY_LOST'});return true;}
  json(res,200,{success:true,faktura:f,sent:false,paid:false});return true;
 }
 if(INVOICE&&p==='/billing/faktura/'+invoiceRow[0]+'/pdf'){
  res.writeHead(200,{'Content-Type':'application/pdf','Content-Disposition':'attachment; filename="Faktura.pdf"'});res.end(invoicePdf);return true;
 }
 if(INVOICE&&p==='/billing/report/faktura/'+invoiceRow[0]+'.csv'){
  if(url.searchParams.get('predmet_id')!==E.matter_a){json(res,404,{});return true;}
  res.writeHead(200,{'Content-Type':'text/csv','Content-Disposition':'attachment; filename="Izvestaj.csv"'});
  res.end('Predmet ID;Faktura ID;Ukupno RSD;Valuta;Status\n'+E.matter_a+';'+invoiceRow[0]+';2400.90;RSD;izdata\n');return true;
 }
 if(!p.includes('/izvoz')&&!p.includes('/docx-artefakt')&&!p.includes('/izlazi/')&&!p.includes('/poruke/eml'))return false;
 if(nativeBilling){json(res,503,{detail:'Word/mail outputs are outside this native billing probe.'});return true;}
 if(req.headers.authorization!=='Bearer '+token){json(res,401,{});return true;}
 if(failed){json(res,503,{});return true;}
 const emlId='00000000-0010-4000-8000-000000000902';
 const emlMeta={...meta,id:emlId,kind:'eml',gmail_draft_created:false,sent:false,test_draft_adapter_available:testDraft,gmail_draft_adapter_available:gmailUi};
 if(p==='/api/predmeti/'+E.matter_a+'/poruke/eml/'+emlId+'/gmail-nacrt'&&eml&&gmailUi){
  if(req.method==='POST'){
   const b=JSON.parse(await citajTelo(req));if(JSON.stringify(b)!=='{}'){json(res,422,{});return true;}
   if(gmailState==='NOT_REQUESTED'){
    gmailCreates++;
    gmailState=process.env.OUTPUT10_GMAIL_UNKNOWN==='1'?'OUTCOME_UNKNOWN':process.env.OUTPUT10_GMAIL_PENDING==='1'?'READBACK_PENDING':'CONFIRMED_GMAIL_DRAFT';
    if(gmailState!=='OUTCOME_UNKNOWN')gmailReads++;
   }else if(gmailState==='READBACK_PENDING'){gmailReads++;gmailState='CONFIRMED_GMAIL_DRAFT';}
  }
  json(res,200,{state:gmailState,live_gmail:true,sent:false,automatic_retry_allowed:false,
   can_verify_existing:gmailState==='READBACK_PENDING',readback_verified:gmailState==='CONFIRMED_GMAIL_DRAFT',
   draft_id:gmailCreates?'SYNTHETIC-UI-DRAFT':null,
   preview:{recipient:E.recipient,subject:E.subject,body:E.mail_body,filename:'Nacrt-rev-2.docx',
    mime:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',attachment_sha256:meta.sha256}});return true;
 }
 if(p==='/api/predmeti/'+E.matter_a+'/poruke/eml/'+emlId+'/test-nacrt'&&eml&&testDraft){
  if(req.method==='POST'&&testState==='NOT_REQUESTED'){
   testCreates++;testState=process.env.OUTPUT10_TEST_DRAFT_UNKNOWN==='1'?'OUTCOME_UNKNOWN':'CONFIRMED_TEST_DRAFT';
   if(testState==='CONFIRMED_TEST_DRAFT')testReads++;
  }
  json(res,200,{state:testState,live_gmail:false,sent:false,automatic_retry_allowed:false,
    test_draft_id:testState==='CONFIRMED_TEST_DRAFT'?'SYNTHETIC-DRAFT-ONE':null,
    preview:{recipient:E.recipient,subject:E.subject,body:E.mail_body,filename:'Nacrt-rev-2.docx',
     mime:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',attachment_sha256:meta.sha256}});return true;
 }
 if(p==='/api/predmeti/'+E.matter_a+'/poruke/eml'&&eml){
  const b=JSON.parse(await citajTelo(req));
  if(b.attachment_id!==meta.id||b.attachment_sha256!==meta.sha256||b.recipient!==E.recipient||b.recipient_confirmed!==true||b.subject!==E.subject||b.body!==E.mail_body){json(res,409,{});return true;}
  emlPrepares.push(b);json(res,200,emlMeta);return true;
 }
 if(p==='/api/predmeti/'+E.matter_a+'/poruke/eml/'+emlId&&eml){emlDownloads.push(emlId);res.writeHead(200,{'Content-Type':'message/rfc822','Content-Disposition':'attachment; filename="Neposlata-poruka.eml"','Cache-Control':'no-store'});res.end(eml);return true;}
 const draft=drafts.find(x=>p.includes('/'+x.predmet_id+'/nacrti/'+x.id));
 if(p.endsWith('/izvoz')&&draft){json(res,200,enabled?{enabled:true,current_revision:draft.rev,
  revisions:[{revision:draft.rev,sha256:draft.sha256}],memorandum:{naziv:'SYNTHETIC OFFICE X',sha256:'c'.repeat(64)},artifacts:draft.id===E.draft_a&&prepares.length?[meta,...(emlPrepares.length?[emlMeta]:[])]:[]}:{enabled:false});return true;}
 if(p.endsWith('/docx-artefakt')&&draft){
  const b=JSON.parse(await citajTelo(req));
  if(!enabled||b.revision!==draft.rev||b.text_sha256!==draft.sha256||b.memorandum_sha256!=='c'.repeat(64)){json(res,409,{});return true;}
  prepares.push({matter:draft.predmet_id,draft:draft.id,body:b});json(res,200,meta);return true;
 }
 if(p==='/api/predmeti/'+E.matter_a+'/izlazi/'+meta.id&&enabled){downloads.push(meta.id);res.writeHead(200,{'Content-Type':'application/vnd.openxmlformats-officedocument.wordprocessingml.document','Content-Disposition':'attachment; filename="Nacrt-rev-2.docx"','Cache-Control':'no-store'});res.end(raw);return true;}
 json(res,404,{});return true;
};
const mutations=[];
const f=await pokreniFixture(kombinuj(handler,nacrtRuta(users,{upisano:(p,b)=>mutations.push({p,b})}),naplataRuta(users),predmetiRuta(users),predmetDetaljRuta(users,{})));
console.log(JSON.stringify({port:f.port,token,matter:E.matter_a,draft:E.draft_a,other_matter:E.matter_b,other_draft:E.draft_b}));
let stopping=false;
async function stop(){if(stopping)return;stopping=true;await f.zatvori();process.exit(0);}
process.on('SIGTERM',stop);process.on('SIGINT',stop);
