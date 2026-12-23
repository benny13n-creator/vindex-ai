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
PAGE=50
MAX_FILE=25*1024*1024
MAX_TOTAL=64*1024*1024
MAX_ZIP=72*1024*1024
MAX_METADATA=2*1024*1024
TABLES={
 'predmet_dokumenti':'id,predmet_id,user_id,naziv_fajla,storage_path,source_intake_job_id,source_intake_job_segment_id,status,velicina_kb,tekst_sadrzaj,content_sha256,redni_broj,tip_dokaza,ai_tags,pravni_elementi,klasifikovan_at,created_at',
 'staging_memory':'id,predmet_id,user_id,kancelarija_id,naziv,tip,status,tekst,quality_detail,confidence_score,is_lawyer_approved,approved_by,approved_at,created_at',
 'predmet_beleske':'id,predmet_id,user_id,sadrzaj,created_at,updated_at',
 'predmet_hronologija':'id,predmet_id,user_id,dogadjaj,datum,datum_iso,vaznost,akter,dokument_naziv,dokument_id,izvor,vrsta,stanje,obaveza_kljuc,dogadjaj_event_id,created_at',
 'rocista':'id,predmet_id,user_id,datum,vreme,sud,broj_predmeta_suda,sudnica,status,napomena,created_at,updated_at',
 'predmet_komentari':'id,predmet_id,user_id,tekst,kreirano,izmenjeno',
 'billing_entries':'id,predmet_id,user_id,opis,tip,tarifa_sifra,tarifa_naziv,bodovi,sati,iznos_rsd,datum,obracunato,faktura_id,created_at,updated_at',
 'fakture':'id,predmet_id,user_id,broj_fakture,datum_fakture,datum_dospeca,is_proforma,klijent_naziv,klijent_adresa,klijent_pib,iznos_bez_pdv,pdv_iznos,iznos_sa_pdv,status,napomena,created_at,updated_at,output10_snapshot,billing_snapshot,recurring_template_id,recurring_period',
 'predmet_istorija':'id,predmet_id,user_id,pitanje,odgovor,confidence,created_at',
 'predmet_dokazi':'id,predmet_id,user_id,dokument_id,tvrdnja,kategorija,snaga,pravni_element,napomena,stranica,paragraf,start_offset,end_offset,identitet,izvor_snage,izvor_tvrdnje,nacin_pronalaska,deleted_at,created_at',
 'timer_sessions':'id,predmet_id,user_id,opis,start_at,stop_at,trajanje_s,aktivan,created_at',
 'case_actions':'id,predmet_id,tip,razlog,dokaz,prioritet,rok,status,kreirao,correlation_id,confidence,izvor_dokumenti,dedupe_key,event_id,created_at,updated_at,closed_at',
 'zadaci':'id,predmet_id,kancelarija_id,kreirao_uid,dodeljen_uid,naziv,opis,prioritet,status,rok_datum,zavrseno_u,komentar,created_at,updated_at',
 'klijent_dokumenti':'id,klijent_id,predmet_id,uploaded_by,storage_key,naziv_fajla_encrypted,mime_type,velicina,tip_dokumenta,uploaded_at,deleted_at',
 'client_portal_uploads':'id,predmet_id,advokat_user_id,fajl_naziv,fajl_velicina,content_type,storage_path,napomena,pregledano,uploaded_at',
 'predmet_klijenti':'predmet_id,klijent_id,uloga,uloga_klijenta,napomena,kreirano',
}
EXCLUDED=[
 {'category':'other_cases_and_offices','reason':'outside_selected_case'},
 {'category':'provider_accounts_tokens_internal_urls_prompts','reason':'not_case_content'},
 {'category':'global_account_finance_and_clients','reason':'outside_selected_case'},
 {'category':'unverified_legacy_originals','reason':'export_is_rejected_if_any_required_original_is_unverifiable'},
 {'category':'system_access_and_provider_internals','reason':'business_history_is_projected; credentials_and_operational_leases_are_not_case_content'},
]
ROOT_FIELDS=tuple('id user_id kancelarija_id naziv opis tip status tuzilac tuzeni rizik vrednost_spora broj_predmeta sud_naziv postupak oblast zahtev faza nasa_stranka_ime nasa_stranka_uloga case_dna observation_version n06_source_revision created_at updated_at'.split())
CASE_SCOPED=frozenset(('case_actions','zadaci','klijent_dokumenti','predmet_klijenti',
 'predmet_beleske','predmet_istorija','predmet_hronologija','predmet_komentari'))
from shared.matter_archive_catalog import UNQUALIFIED,PARENT_GUARDS,reject_unqualified_parent_content,EXCLUDED as EXCLUDED_MODULES

def catalog(supa,uid,mid):
    r=supa.rpc('matter_archive_catalog',{'p_actor':uid,'p_matter':mid}).execute()
    if not isinstance(r.data,list) or not r.data or len(r.data)>150:
        raise HTTPException(503,'Autoritativni katalog spisa nije potvrđen.')
    result={}
    for item in r.data:
        if not isinstance(item,dict) or not isinstance(item.get('table'),str) or not re.fullmatch('[a-z_][a-z0-9_]*',item['table']) or not isinstance(item.get('columns'),list):
            raise HTTPException(503,'Katalog spisa nije čitljiv.')
        name=item['table']
        if name in result or not all(isinstance(c,str) for c in item['columns']):raise HTTPException(503,'Katalog spisa nije jednoznačan.')
        from shared.matter_archive_readers import INSTALLED,SOURCE_RELATIONS
        if name not in TABLES and name not in INSTALLED and name not in SOURCE_RELATIONS and name not in EXCLUDED_MODULES:
            raise HTTPException(409,'Nova ili neklasifikovana kategorija spisa: '+name)
        result[name]=item
    if not {'predmet_dokumenti','staging_memory','billing_entries','fakture'}<=set(result):raise HTTPException(503,'Osnovna šema spisa nije potvrđena.')
    if any(item.get('relation_closure_version')!=2 for item in result.values()):
        raise HTTPException(503,'Potpuni katalog roditeljskih i predmetnih veza nije potvrđen (SQL 176).')
    return result

class Selection(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    snapshot:str=Field(pattern=r'^[0-9a-f]{64}$')

def encoded(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,default=str,separators=(',',':')).encode()

def rows(supa,table,uid,mid,columns):
    result=[];total=None
    owner={'client_portal_uploads':'advokat_user_id'}.get(table,'user_id')
    scoped=table not in CASE_SCOPED
    def query():
        q=supa.table(table).select(columns,count='exact').eq('predmet_id',mid)
        if table=='klijent_dokumenti':q=q.is_('deleted_at','null')
        # These two canonical readers authorize the owner of the case and read
        # its rows; neither table has a user_id column (099 and 045 respectively).
        if scoped:q=q.eq(owner,uid)
        return q
    from shared.stranicenje import strana_ili_prazna
    for offset in range(0,MAX_ROWS,PAGE):
        r=strana_ili_prazna(lambda:query().order('klijent_id' if table=='predmet_klijenti' else 'id').range(offset,offset+PAGE-1).execute(),
            lambda:query().limit(1).execute())
        if not isinstance(r.data,list) or type(r.count) is not int or not 0<=r.count<=MAX_ROWS:
            raise HTTPException(503,'Potpun skup spisa nije potvrđen. Izvoz nije napravljen.')
        if total is None:total=r.count
        expected=min(PAGE,max(0,total-offset))
        if r.count!=total or len(r.data)!=expected:
            raise HTTPException(503,'Stranice spisa su nepotpune ili promenjene.')
        if any((scoped and str(x.get(owner))!=uid) or str(x.get('predmet_id'))!=mid for x in r.data):
            raise HTTPException(503,'Pripadnost spisa nije potvrđena.')
        result.extend(copy.deepcopy(r.data))
        if len(result)==total:return result
    raise HTTPException(503,'Spis prelazi potvrđen opseg izvoza.')

def scan(supa,uid,mid):
    out.require(uid);case=out.matter(supa,uid,mid)
    inventory=catalog(supa,uid,mid)
    if set(case)-set(ROOT_FIELDS)-{'brisanje_zapoceto'}:
        raise HTTPException(409,'Neklasifikovana polja osnovnog zapisa predmeta.')
    # Check for finance identities before reading financial bodies. The same
    # canonical RPC is checked again at delivery if this snapshot has finance.
    for table in ('billing_entries','fakture'):
        if table not in inventory:continue
        refs=rows(supa,table,uid,mid,'id,user_id,predmet_id')
        if refs:
            financial_right(supa,uid,mid)
            break
    data={'predmet':{k:case[k] for k in ROOT_FIELDS if k in case},'tables':{}}
    for table,columns in TABLES.items():
        if table in inventory:
            from shared.matter_archive_readers import check_columns
            check_columns(table,inventory[table]['columns'],columns)
            present=set(inventory[table]['columns'])
            columns=','.join(key for key in columns.split(',') if key in present)
            required={'predmet_id','klijent_id'} if table=='predmet_klijenti' else {'id','predmet_id'}
            if table not in CASE_SCOPED:required.add('advokat_user_id' if table=='client_portal_uploads' else 'user_id')
            if not required<=present:raise HTTPException(503,'Identitet osnovne kategorije nije potvrđen: '+table)
        if table=='predmet_klijenti' and table in inventory:
            # Canonical setup and 002 installations have different optional
            # link fields. Intersection narrows this FIXED reviewed allowlist;
            # it never discovers new exportable columns from the database.
            present=set(inventory[table]['columns'])
            if not {'predmet_id','klijent_id'}<=present:
                raise HTTPException(503,'Identitet veze predmeta i klijenta nije potvrđen.')
            columns=','.join(key for key in columns.split(',') if key in present)
        data['tables'][table]=rows(supa,table,uid,mid,columns) if table in inventory else []
    from shared import matter_archive_readers as readers
    data['outputs']=sorted(out.records(supa,uid,mid).values(),key=lambda x:x['id'])
    data['tables'].update(readers.read(supa,uid,mid,inventory,{**data['tables'],'_outputs':data['outputs']}))
    from klijenti.router import _archive_original_rights
    _archive_original_rights(supa,uid,[r for r in data['tables']['klijent_dokumenti'] if not r.get('deleted_at')])
    # Never quietly omit known unqualified business records or another original
    # store. Missing schema/denied reads are not evidence of an empty category.
    for table,binding in UNQUALIFIED.items():
        if table not in inventory or table in data['tables']:continue
        owner=binding['owner']
        query=supa.table(table).select('id',count='exact').eq(binding['scope'],mid)
        if owner:query=query.eq(owner,uid)
        found=query.limit(1).execute()
        if not isinstance(found.data,list) or type(found.count) is not int:
            raise HTTPException(503,'Kompletnost kategorije spisa nije potvrđena: '+table)
        if found.count or found.data:
            raise HTTPException(409,'Spis sadrži još nekvalifikovanu kategoriju: '+table+'. Nema potpunog izvoza.')
    reject_unqualified_parent_content(supa,uid,mid,inventory,MAX_ROWS,qualified=data['tables'])
    aliases={'case_parties':'klijenti','case_decision_audit':'audit_immutable'}
    data['module_inventory']=[{'table':name,'source_relation':aliases.get(name,name),'installed':aliases.get(name,name) in inventory,'disposition':
        'exported' if name in data['tables'] else 'credentials_or_telemetry_excluded' if name in EXCLUDED_MODULES else 'verified_empty_or_blocked_if_present'}
        for name in sorted(set(data['tables'])|set(TABLES)|set(UNQUALIFIED)|set(PARENT_GUARDS)|set(EXCLUDED_MODULES))]
    for draft in data['tables']['staging_memory']:
        q=draft.get('quality_detail') or {}
        # Canonical saved detail includes legal instructions, continuations,
        # source decisions and revision history. Never reduce it to three keys.
        draft['quality_detail']=readers.business_change(q)
    docs=data['tables']['predmet_dokumenti']
    if any(not d.get('source_intake_job_id') and (not str(d.get('storage_path','')).startswith(uid+'/'+mid+'/')) for d in docs):
        raise HTTPException(409,'Original bar jednog dokumenta nema potvrđeno poreklo. Potpun izvoz nije dostupan.')
    jobs=[]
    for jid in sorted({str(d['source_intake_job_id']) for d in docs if d.get('source_intake_job_id')}):
        r=supa.table('intake_jobs').select('id,uploaded_by,predmet_id,storage_path,original_filename,content_sha256').eq('id',jid).eq('uploaded_by',uid).maybe_single().execute()
        j=out.one(r)
        if str(j.get('predmet_id'))!=mid or not re.fullmatch(r'[0-9a-f]{64}',str(j.get('content_sha256',''))):
            raise HTTPException(409,'Poreklo originala nije potvrđeno za ovaj predmet.')
        jobs.append(j)
    data['jobs']=data['tables'].get('intake_jobs',jobs)
    for job in data['jobs']:
        if not re.fullmatch(r'[0-9a-f]{64}',str(job.get('content_sha256',''))):
            raise HTTPException(409,'Otisak originala prijema nije potvrđen.')
    if len(encoded(data))>MAX_METADATA:raise HTTPException(413,'Metapodaci spisa prelaze lokalni limit izvoza.')
    return data,out.sha(encoded(data))

def financial_right(supa,uid,mid):
    result=supa.rpc('matter_invoice_atomic',{'p_actor':uid,'p_body':{'predmet_id':mid,'mode':'choices'},'p_approve':False}).execute()
    if not isinstance(result.data,dict) or result.data.get('enabled') is not True:
        raise HTTPException(403,'Finansijski obuhvat izvoza nije dozvoljen.')

async def context(supa,uid,mid):
    out.require(uid)
    try:data,fp=await asyncio.to_thread(scan,supa,uid,mid)
    except HTTPException:raise
    except Exception:raise HTTPException(503,'Spis trenutno nije moguće potpuno pročitati.') from None
    return {'enabled':True,'complete':True,'scope_version':'complete_authorized_case_v2',
      'snapshot':fp,'documents':sum(len(data['tables'][t]) for t in ('predmet_dokumenti','klijent_dokumenti','client_portal_uploads')),
      'scope':list(data['tables']),'excluded':EXCLUDED,'limits':{'rows_per_category':MAX_ROWS,'file_bytes':MAX_FILE,'total_bytes':MAX_TOTAL}}

def safe_name(name):
    name=str(name or 'dokument').replace('\\','/').rsplit('/',1)[-1]
    name=re.sub(r'[^\w. -]','_',name,flags=re.UNICODE).strip(' .')[:100]
    return name or 'dokument'

def public_metadata(value):
    """Strip application-only metadata keys, including nested module JSON.

    Original bytes and saved document text are never passed through this filter.
    The excluded categories are declared in the archive manifest.
    """
    if isinstance(value,list):return [public_metadata(v) for v in value]
    if not isinstance(value,dict):return value
    clean={}
    for key,item in value.items():
        normalized=str(key).lower().replace('-','_')
        if normalized in ('authorization','password','api_key','apikey','secret','token','prompt','system_prompt',
          'access_token','refresh_token','id_token','token_hash','storage_path','storage_key','storage_url','signed_url','naziv_fajla_encrypted')\
          or normalized.endswith(('_secret','_token','_api_key','_storage_path','_storage_url','_system_prompt')):continue
        clean[key]=public_metadata(item)
    return clean

async def build(supa,uid,mid,selection):
    out.require(uid)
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
            from routers.smart_intake import _case_document_original_bytes
            manual_hashes=[]
            for doc in data['tables']['predmet_dokumenti']:
                source,raw,sha=await _case_document_original_bytes(mid,str(doc['id']),uid,supa,max_bytes=MAX_FILE)
                item=add('originali/'+str(doc['id'])+'--'+safe_name(doc.get('naziv_fajla')),raw)
                originals.append({**item,'id':doc['id'],'source_id':doc.get('source_intake_job_id') or doc['id'],
                  'source_kind':'intake' if doc.get('source_intake_job_id') else 'manual_saved_upload','source_version_sha256':sha})
                if not doc.get('source_intake_job_id'):manual_hashes.append((str(doc['id']),sha))
            from routers.smart_intake import _intake_original_bytes
            linked_jobs={str(d['source_intake_job_id']) for d in data['tables']['predmet_dokumenti'] if d.get('source_intake_job_id')}
            for job in data['jobs']:
                if str(job['id']) in linked_jobs:continue
                _,raw,sha=await _intake_original_bytes(str(job['id']),uid,supa,max_bytes=MAX_FILE)
                item=add('originali/prijem/'+str(job['id'])+'--'+safe_name(job.get('original_filename')),raw)
                originals.append({**item,'id':job['id'],'source_id':job['id'],'source_kind':'accepted_intake_original','source_version_sha256':sha})
            linked=[]
            from klijenti.router import _case_archive_original as vault_original
            from routers.client_portal import _case_archive_original as portal_original
            for kind,table,reader in (('vault','klijent_dokumenti',vault_original),('portal','client_portal_uploads',portal_original)):
                for record in data['tables'][table]:
                    if kind=='vault' and record.get('deleted_at'):continue
                    _,raw,name=await reader(supa,uid,mid,str(record['id']),max_bytes=MAX_FILE)
                    checksum=out.sha(raw)
                    item=add('originali/'+kind+'/'+str(record['id'])+'--'+safe_name(name),raw)
                    originals.append({**item,'id':record['id'],'source_id':record['id'],'source_kind':kind,'source_version_sha256':checksum})
                    linked.append((reader,str(record['id']),checksum))
            add('predmet.json',encoded(data['predmet']))
            for table,records in data['tables'].items():
                records=public_metadata(copy.deepcopy(records))
                add('zapisi/'+table+'.json',encoded(records))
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
            # Old manual originals have no canonical original checksum column.
            # Read them again at the final boundary rather than treating the
            # extracted-text hash as an original hash or trusting a filename.
            for did,checksum in manual_hashes:
                _,_,fresh=await _case_document_original_bytes(mid,did,uid,supa,max_bytes=MAX_FILE)
                if fresh!=checksum:raise HTTPException(409,'Original je promenjen tokom pripreme.')
            for job in data['jobs']:
                _,_,fresh=await _intake_original_bytes(str(job['id']),uid,supa,max_bytes=MAX_FILE)
                if fresh!=job['content_sha256']:raise HTTPException(409,'Original prijema je promenjen tokom pripreme.')
            for reader,did,checksum in linked:
                _,raw,_=await reader(supa,uid,mid,did,max_bytes=MAX_FILE)
                if out.sha(raw)!=checksum:raise HTTPException(409,'Povezani original je promenjen tokom pripreme.')
            after,after_fp=await asyncio.to_thread(scan,supa,uid,mid)
            if after_fp!=fp:raise HTTPException(409,'Spis ili pravo su promenjeni tokom pripreme. Arhiva nije predata.')
            add('manifest.json',encoded({'schema':2,'scope':'complete_authorized_case_v2','complete':True,'matter_id':mid,'snapshot':fp,
              'created_at':datetime.now(timezone.utc).isoformat(),'originals':originals,'files':members.copy(),'excluded':EXCLUDED,
              'module_inventory':data['module_inventory'],
              'delivery':'not_verified','saved_outputs_may_be_historical':True}))
        f.seek(0,2);length=f.tell()
        if length>MAX_ZIP:raise HTTPException(413,'Arhiva prelazi dozvoljenu veličinu.')
        from shared.audit_immutable import log_action
        audit=await log_action('data_export',user_id=uid,resource_type='predmet',resource_id=mid,
          metadata={'scope':'complete_authorized_case_v2','snapshot':fp,'originals':len(originals),'bytes':length,'stage':'archive_generated','delivery':'not_verified'})
        if not audit:raise HTTPException(503,'Evidencija izvoza nije potvrđena.')
        _,final_fp=await asyncio.to_thread(scan,supa,uid,mid)
        if final_fp!=fp:raise HTTPException(409,'Spis je promenjen pre preuzimanja.')
        out.require(uid);f.seek(0);archive_hash=hashlib.sha256()
        while chunk:=f.read(65536):archive_hash.update(chunk)
        f.seek(0)
        async def stream():
            try:
                while True:
                    out.require(uid);await asyncio.to_thread(out.matter,supa,uid,mid)
                    from shared.matter_archive_readers import authorize
                    await asyncio.to_thread(authorize,supa,uid,mid,data['tables'])
                    if data['tables']['klijent_dokumenti']:
                        from klijenti.router import _archive_original_rights
                        await asyncio.to_thread(_archive_original_rights,supa,uid,[r for r in data['tables']['klijent_dokumenti'] if not r.get('deleted_at')])
                    if data['tables']['client_portal_uploads']:
                        from routers.client_portal import _archive_original_rights
                        await asyncio.to_thread(_archive_original_rights,supa,uid,mid,[r['id'] for r in data['tables']['client_portal_uploads']])
                    chunk=f.read(65536)
                    if not chunk:break
                    yield chunk
            finally:f.close()
        return StreamingResponse(stream(),background=BackgroundTask(f.close),media_type='application/zip',headers={
          'Content-Length':str(length),'X-Vindex-Archive-Bytes':str(length),'X-Vindex-Archive-SHA256':archive_hash.hexdigest(),
          'Content-Disposition':'attachment; filename="Spis-'+mid+'.zip"',
          'Cache-Control':'private, no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'})
    except HTTPException:
        f.close();raise
    except Exception:
        f.close();raise HTTPException(503,'Potpunu arhivu trenutno nije moguće pripremiti.') from None
    except BaseException:
        f.close();raise
