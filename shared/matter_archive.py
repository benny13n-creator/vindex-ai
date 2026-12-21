"""Bounded, private case snapshot. Originals reuse the canonical B4 reader."""
import asyncio
import copy
from datetime import datetime,timezone
import hashlib
import json
import re
import tempfile
from zipfile import ZipFile,ZIP_DEFLATED
from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask
from pydantic import BaseModel,ConfigDict,Field
from shared import matter_output_docx as out

# Review limits, not a new canonical capacity promise. No truncated success.
MAX_ROWS=200
MAX_FILE=25*1024*1024
MAX_TOTAL=64*1024*1024
MAX_ZIP=72*1024*1024
MAX_METADATA=2*1024*1024
TABLES={
 'predmet_dokumenti':'id,predmet_id,user_id,naziv_fajla,source_intake_job_id,status,created_at',
 'staging_memory':'id,predmet_id,user_id,naziv,tip,status,tekst,quality_detail',
 'predmet_beleske':'id,predmet_id,user_id,sadrzaj,created_at',
 'predmet_hronologija':'id,predmet_id,user_id,dogadjaj,datum_iso,vaznost,akter',
 'rocista':'id,predmet_id,user_id,datum,vreme,sud,sudnica,status,napomena',
 'predmet_komentari':'id,predmet_id,user_id,tekst,kreirano',
 'billing_entries':'id,predmet_id,user_id,opis,iznos_rsd,datum,obracunato,faktura_id',
 'fakture':'id,predmet_id,user_id,broj_fakture,datum_fakture,klijent_naziv,klijent_adresa,iznos_bez_pdv,pdv_iznos,iznos_sa_pdv,status,napomena,output10_snapshot',
}
EXCLUDED=[
 {'category':'other_cases_and_offices','reason':'outside_selected_case'},
 {'category':'provider_accounts_tokens_internal_urls_prompts','reason':'not_case_content'},
 {'category':'global_account_finance_and_clients','reason':'outside_selected_case'},
 {'category':'unverified_legacy_originals','reason':'export_is_rejected_if_any_required_original_is_unverifiable'},
 {'category':'other_product_modules','reason':'not_qualified_by_this_local_case_snapshot_contract'},
]

class Selection(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    snapshot:str=Field(pattern=r'^[0-9a-f]{64}$')

def encoded(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,default=str,separators=(',',':')).encode()

def rows(supa,table,uid,mid,columns):
    r=supa.table(table).select(columns,count='exact').eq('user_id',uid).eq('predmet_id',mid).order('id').limit(MAX_ROWS+1).execute()
    if not isinstance(r.data,list) or type(r.count) is not int or r.count!=len(r.data) or len(r.data)>MAX_ROWS:
        raise HTTPException(503,'Potpun skup spisa nije potvrđen. Izvoz nije napravljen.')
    if any(str(x.get('user_id'))!=uid or str(x.get('predmet_id'))!=mid for x in r.data):
        raise HTTPException(503,'Pripadnost spisa nije potvrđena.')
    return copy.deepcopy(r.data)

def scan(supa,uid,mid):
    out.require();case=out.matter(supa,uid,mid)
    data={'predmet':{k:case.get(k) for k in ('id','naziv','broj_predmeta','sud_naziv','status','opis','created_at','updated_at')},'tables':{}}
    for table,columns in TABLES.items():data['tables'][table]=rows(supa,table,uid,mid,columns)
    if data['tables']['billing_entries'] or data['tables']['fakture']:
        # A case read is not an implicit financial permission. Reuse the same
        # server-side financial authority as the invoice preview.
        result=supa.rpc('matter_invoice_atomic',{'p_actor':uid,'p_body':{'predmet_id':mid,'mode':'choices'},'p_approve':False}).execute()
        if not isinstance(result.data,dict) or result.data.get('enabled') is not True:
            raise HTTPException(403,'Finansijski obuhvat izvoza nije dozvoljen.')
    for draft in data['tables']['staging_memory']:
        q=draft.get('quality_detail') or {}
        # Preserve saved revisions/notes without exporting model/system metadata.
        draft['quality_detail']={k:q[k] for k in ('n06_rev','n06_text_sha256','revision_history') if k in q}
        for rev in draft['quality_detail'].get('revision_history',[]):
            for key in list(rev):
                if key not in ('rev','tekst','sha256'):del rev[key]
    docs=data['tables']['predmet_dokumenti']
    if any(not d.get('source_intake_job_id') for d in docs):
        raise HTTPException(409,'Original bar jednog dokumenta nema potvrđeno poreklo. Potpun izvoz nije dostupan.')
    jobs=[]
    for jid in sorted({str(d['source_intake_job_id']) for d in docs}):
        r=supa.table('intake_jobs').select('id,uploaded_by,predmet_id,storage_path,original_filename,content_sha256').eq('id',jid).eq('uploaded_by',uid).maybe_single().execute()
        j=out.one(r)
        if str(j.get('predmet_id'))!=mid or not re.fullmatch(r'[0-9a-f]{64}',str(j.get('content_sha256',''))):
            raise HTTPException(409,'Poreklo originala nije potvrđeno za ovaj predmet.')
        jobs.append(j)
    data['jobs']=jobs
    data['outputs']=sorted(out.records(supa,uid,mid).values(),key=lambda x:x['id'])
    if len(encoded(data))>MAX_METADATA:raise HTTPException(413,'Metapodaci spisa prelaze lokalni limit izvoza.')
    return data,out.sha(encoded(data))

async def context(supa,uid,mid):
    out.require()
    try:data,fp=await asyncio.to_thread(scan,supa,uid,mid)
    except HTTPException:raise
    except Exception:raise HTTPException(503,'Spis trenutno nije moguće potpuno pročitati.') from None
    return {'enabled':True,'snapshot':fp,'documents':len(data['tables']['predmet_dokumenti']),
      'scope':list(TABLES),'excluded':EXCLUDED,'limits':{'rows_per_category':MAX_ROWS,'file_bytes':MAX_FILE,'total_bytes':MAX_TOTAL}}

def safe_name(name):
    name=str(name or 'dokument').replace('\\','/').rsplit('/',1)[-1]
    name=re.sub(r'[^\w. -]','_',name,flags=re.UNICODE).strip(' .')[:100]
    return name or 'dokument'

async def build(supa,uid,mid,selection):
    out.require()
    try:data,fp=await asyncio.to_thread(scan,supa,uid,mid)
    except HTTPException:raise
    except Exception:raise HTTPException(503,'Potpun izvoz spisa nije dostupan.') from None
    if fp!=selection.snapshot:raise HTTPException(409,'Spis je promenjen. Osvežite pregled izvoza.')
    f=tempfile.TemporaryFile(mode='w+b');total=0;members=[];originals=[]
    try:
        with ZipFile(f,'w',ZIP_DEFLATED,allowZip64=False) as z:
            def add(path,raw):
                nonlocal total
                total+=len(raw)
                if len(raw)>MAX_FILE or total>MAX_TOTAL:raise HTTPException(413,'Spis prelazi dozvoljenu veličinu. Nema delimičnog izvoza.')
                z.writestr(path,raw)
                if f.tell()>MAX_ZIP:raise HTTPException(413,'Arhiva prelazi dozvoljenu veličinu.')
                item={'path':path,'bytes':len(raw),'sha256':out.sha(raw)};members.append(item);return item
            from routers.smart_intake import _intake_original_bytes
            for doc in data['tables']['predmet_dokumenti']:
                job,raw,sha=await _intake_original_bytes(str(doc['source_intake_job_id']),uid,supa,max_bytes=MAX_FILE)
                if str(job.get('predmet_id'))!=mid:raise HTTPException(409,'Predmet izvora je promenjen.')
                item=add('originali/'+str(doc['id'])+'--'+safe_name(doc.get('naziv_fajla')),raw)
                originals.append({**item,'id':doc['id'],'source_id':job['id'],'source_version_sha256':sha})
            add('predmet.json',encoded(data['predmet']))
            for table,records in data['tables'].items():add('zapisi/'+table+'.json',encoded(records))
            from shared.intake_worker import worker
            for meta in data['outputs']:
                kind=meta.get('kind');aid=str(meta.get('id'))
                if kind not in ('docx','eml') or not re.fullmatch(r'[0-9a-f-]{36}',aid):raise HTTPException(503,'Nepoznat izlaz spisa.')
                expected=uid+'/output10/'+aid+'.'+kind
                if meta.get('storage_path')!=expected or type(meta.get('bytes')) is not int or not 0<meta['bytes']<=MAX_FILE:
                    raise HTTPException(503,'Poreklo izlaza nije potvrđeno.')
                raw=await worker._download_and_decrypt(expected,max_bytes=MAX_FILE)
                if len(raw)!=meta['bytes'] or out.sha(raw)!=meta.get('sha256'):raise HTTPException(503,'Izlaz je nepotpun ili izmenjen.')
                add('izlazi/'+aid+'.'+kind,raw)
            # Existing renderer, immutable saved approval; no sending/issuing.
            from shared.matter_invoice import pdf
            for invoice in data['tables']['fakture']:
                if invoice.get('output10_snapshot'):
                    add('fakture/'+str(invoice['id'])+'.pdf',await asyncio.to_thread(pdf,invoice))
            after,after_fp=await asyncio.to_thread(scan,supa,uid,mid)
            if after_fp!=fp:raise HTTPException(409,'Spis ili pravo su promenjeni tokom pripreme. Arhiva nije predata.')
            add('manifest.json',encoded({'schema':1,'scope':'qualified_case_snapshot_v1','matter_id':mid,'snapshot':fp,
              'created_at':datetime.now(timezone.utc).isoformat(),'originals':originals,'files':members.copy(),'excluded':EXCLUDED,
              'delivery':'not_verified','saved_outputs_may_be_historical':True}))
        f.seek(0,2);length=f.tell()
        if length>MAX_ZIP:raise HTTPException(413,'Arhiva prelazi dozvoljenu veličinu.')
        from shared.audit_immutable import log_action
        audit=await log_action('data_export',user_id=uid,resource_type='predmet',resource_id=mid,
          metadata={'scope':'qualified_case_snapshot_v1','snapshot':fp,'originals':len(originals),'bytes':length,'stage':'archive_generated','delivery':'not_verified'})
        if not audit:raise HTTPException(503,'Evidencija izvoza nije potvrđena.')
        _,final_fp=await asyncio.to_thread(scan,supa,uid,mid)
        if final_fp!=fp:raise HTTPException(409,'Spis je promenjen pre preuzimanja.')
        out.require();f.seek(0);archive_hash=hashlib.sha256()
        while chunk:=f.read(65536):archive_hash.update(chunk)
        f.seek(0)
        async def stream():
            try:
                while True:
                    out.require();await asyncio.to_thread(out.matter,supa,uid,mid)
                    chunk=f.read(65536)
                    if not chunk:break
                    yield chunk
            finally:f.close()
        return StreamingResponse(stream(),background=BackgroundTask(f.close),media_type='application/zip',headers={
          'Content-Length':str(length),'X-Vindex-Archive-SHA256':archive_hash.hexdigest(),
          'Content-Disposition':'attachment; filename="Spis-'+mid+'.zip"',
          'Cache-Control':'private, no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'})
    except HTTPException:
        f.close();raise
    except Exception:
        f.close();raise HTTPException(503,'Potpunu arhivu trenutno nije moguće pripremiti.') from None
    except BaseException:
        f.close();raise
