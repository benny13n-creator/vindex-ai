"""Saved Word artifacts in existing private Storage and immutable audit.
No legal approval, revision mutation, new queue, invoice or provider.
"""
import asyncio,hashlib,io,json,os,uuid
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field
ACTION='matter_output_prepared'
BUCKET='intake-dokumenti'
MAX_BYTES=2*1024*1024
class Selection(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    revision:int=Field(ge=1)
    text_sha256:str=Field(pattern=r'^[0-9a-f]{64}$')
    memorandum_sha256:str=Field(pattern=r'^[0-9a-f]{64}$')
def enabled(uid=None):
    # Exactly one server-owned canary actor, never an email/request/admin fallback.
    # Missing/malformed policy closes all #10 entrypoints even with the flag ON.
    value=os.environ.get('VINDEX_MATTER_OUTPUTS_TEST_USER_ID','')
    try:
        valid=bool(value) and str(uuid.UUID(value))==value
    except (ValueError,AttributeError):
        valid=False
    return os.environ.get('VINDEX_MATTER_OUTPUTS_ENABLED')=='1' and valid and uid==value

def require(uid=None):
    if not enabled(uid):raise HTTPException(404,'Izlazi spisa nisu uključeni.')
def sha(value):return hashlib.sha256(value.encode('utf-8') if isinstance(value,str) else value).hexdigest()
def digest(value):return sha(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,default=str))
def one(response):
    data=getattr(response,'data',None)
    if not data:raise HTTPException(404,'Predmet ili nacrt nije pronađen.')
    if isinstance(data,dict):return data
    if isinstance(data,list) and len(data)==1:return data[0]
    raise HTTPException(503,'Jednoznačno stanje nije potvrđeno.')
def matter(supa,uid,mid):
    require(uid)
    return one(supa.table('predmeti').select('*').eq('id',mid).eq('user_id',uid).is_('brisanje_zapoceto','null').maybe_single().execute())
def office(supa,uid,case,draft):
    kid=case.get('kancelarija_id') or draft.get('kancelarija_id')
    if case.get('kancelarija_id') and draft.get('kancelarija_id') not in (None,case['kancelarija_id']):
        raise HTTPException(404,'Nacrt ne pripada kancelariji predmeta.')
    q=supa.table('kancelarije').select('id,admin_uid,naziv,settings')
    firm=one((q.eq('id',kid) if kid else q.eq('admin_uid',uid)).maybe_single().execute())
    if str(firm.get('admin_uid'))!=uid:
        member=supa.table('kancelarija_clanovi').select('id').eq('kancelarija_id',firm['id']).eq('user_id',uid).eq('status','ACTIVE').execute()
        if not member.data:raise HTTPException(404,'Aktuelno članstvo nije potvrđeno.')
    from shared.office_memorandum import validate
    memo,_=validate((firm.get('settings') or {}).get('memorandum'))
    return firm,memo
def snapshot(supa,uid,mid,sid,selection=None):
    require(uid)
    case=matter(supa,uid,mid)
    draft=one(supa.table('staging_memory').select('*').eq('id',sid).eq('user_id',uid).eq('predmet_id',mid).maybe_single().execute())
    # Never bypass the existing court-document / N07 gates. This contract is
    # the supported client-reply WORKING draft, not a new legal approval.
    if draft.get('tip')!='odgovor_klijentu' or draft.get('status') not in ('pending','approved'):
        raise HTTPException(409,'Ovaj tip/stanje nacrta nema potvrđenu sačuvanu reviziju za ovaj izvoz.')
    qd=draft.get('quality_detail') or {};rev=qd.get('n06_rev');text=draft.get('tekst')
    if type(rev) is not int or not isinstance(text,str) or sha(text)!=qd.get('n06_text_sha256'):
        raise HTTPException(409,'Sačuvana revizija nije potvrđena.')
    from shared.draft_revisions import history,compare
    revisions=history(qd,text,rev,sha(text));target=selection.revision if selection else rev
    try:selected=compare(revisions,target,target)['target']
    except ValueError:raise HTTPException(409,'Izabrana revizija nije dostupna ili je oštećena.') from None
    firm,memo=office(supa,uid,case,draft);memo_sha=digest(memo)
    if selection and (selected['sha256']!=selection.text_sha256 or memo_sha!=selection.memorandum_sha256):
        raise HTTPException(409,'Revizija ili memorandum su promenjeni. Osvežite pregled.')
    return {'draft':draft,'case':case,'office':firm['id'],'memo':memo,'memo_sha':memo_sha,'selected':selected,
            'row_sha':digest(draft),'current_revision':rev,'revisions':[{'revision':x['rev'],'sha256':x['sha256']} for x in revisions]}
def records(supa,uid,mid):
    # Canonical log_action may store JSONB string metadata. Scope by the stable
    # compound resource identity, not JSON-object operators on that string.
    r=supa.table('audit_immutable').select('resource_id,metadata',count='exact').eq('user_id',uid).eq('action',ACTION).eq('resource_type','matter_output').like('resource_id',mid+'/%').limit(501).execute()
    rows=r.data
    if not isinstance(rows,list) or type(r.count) is not int or r.count!=len(rows) or len(rows)>500:
        raise HTTPException(503,'Potpun pregled izlaza nije dostupan.')
    out={}
    for row in rows:
        meta=row.get('metadata')
        if isinstance(meta,str):
            if len(meta)>16000:raise HTTPException(503,'Dokaz izlaza prelazi dozvoljeni obim.')
            try:meta=json.loads(meta)
            except (TypeError,ValueError):raise HTTPException(503,'Dokaz izlaza nije čitljiv.') from None
        if not isinstance(meta,dict) or meta.get('matter_id')!=mid or mid+'/'+str(meta.get('id'))!=row.get('resource_id'):
            raise HTTPException(503,'Poreklo izlaza nije potvrđeno.')
        if meta['id'] in out and out[meta['id']]!=meta:raise HTTPException(503,'Konflikt dokaza izlaza.')
        out[meta['id']]=meta
    return out
def public(meta,uid=None):
    value={k:meta[k] for k in ('id','kind','filename','revision','text_sha256','sha256','bytes','memorandum_sha256')}
    if meta['kind']=='eml':
        from shared.matter_draft_adapter import get_adapter
        value['test_draft_adapter_available']=get_adapter() is not None
        from shared.matter_gmail_transport import available
        value['gmail_draft_adapter_available']=available(uid)
    return value
def stable_docx(raw):
    result=io.BytesIO()
    with ZipFile(io.BytesIO(raw)) as src,ZipFile(result,'w',ZIP_DEFLATED) as dst:
        for name in src.namelist():
            info=ZipInfo(name,date_time=(2000,1,1,0,0,0));info.compress_type=ZIP_DEFLATED;info.external_attr=0o600<<16
            dst.writestr(info,src.read(name))
    return result.getvalue()
async def load_bytes(storage_path):
    from shared.intake_worker import worker
    return await worker._download_and_decrypt(storage_path)
async def put_bytes(supa,path,raw):
    from routers.smart_intake import _encrypt
    encrypted=await asyncio.to_thread(_encrypt,raw)
    try:
        await asyncio.to_thread(lambda:supa.storage.from_(BUCKET).upload(path=path,file=encrypted,file_options={'content-type':'application/octet-stream','upsert':'false'}))
    except Exception:
        # Unknown or duplicate Storage outcome: read this exact stable path.
        try:existing=await load_bytes(path)
        except Exception:raise HTTPException(503,'Čuvanje DOCX-a nije potvrđeno. Proverite izlaze pre ponavljanja.') from None
        if existing!=raw:raise HTTPException(503,'Sačuvani artefakt nije isti. Potreban je pregled.') from None
    check=await load_bytes(path)
    if check!=raw:raise HTTPException(503,'Sačuvani DOCX bajtovi nisu potvrđeni.')
async def context(supa,uid,mid,sid):
    require(uid)
    snap=await asyncio.to_thread(snapshot,supa,uid,mid,sid)
    saved=await asyncio.to_thread(records,supa,uid,mid)
    return {'enabled':True,'current_revision':snap['current_revision'],'revisions':snap['revisions'],
            'memorandum':{'sha256':snap['memo_sha'],'naziv':snap['memo']['naziv']},
            'artifacts':[public(x,uid) for x in saved.values() if x.get('staging_id')==sid]}
async def prepare(supa,uid,mid,sid,selection,render):
    require(uid)
    snap=await asyncio.to_thread(snapshot,supa,uid,mid,sid,selection)
    identity={'uid':uid,'matter':mid,'staging':sid,'revision':selection.revision,'text':selection.text_sha256,
              'memo':snap['memo_sha'],'row':snap['row_sha'],'format':'memorandum-v1'}
    aid=str(uuid.uuid5(uuid.NAMESPACE_URL,digest(identity)))
    found=(await asyncio.to_thread(records,supa,uid,mid)).get(aid)
    if found:
        await download(supa,uid,mid,aid)
        return public(found,uid)
    raw=await asyncio.to_thread(render,snap['selected']['tekst'],snap['draft'].get('naziv') or 'Nacrt',None,False,snap['memo'])
    raw=stable_docx(raw)
    if len(raw)>MAX_BYTES:raise HTTPException(413,'DOCX prelazi dozvoljenu veličinu.')
    after=await asyncio.to_thread(snapshot,supa,uid,mid,sid,selection)
    if after['row_sha']!=snap['row_sha']:raise HTTPException(409,'Nacrt je promenjen tokom pripreme. Ništa nije predato.')
    path=uid+'/output10/'+aid+'.docx'
    require(uid)
    await put_bytes(supa,path,raw)
    require(uid)
    meta={'schema':1,'id':aid,'kind':'docx','matter_id':mid,'staging_id':sid,'revision':selection.revision,
          'text_sha256':selection.text_sha256,'memorandum_sha256':snap['memo_sha'],'row_sha256':snap['row_sha'],
          'sha256':sha(raw),'bytes':len(raw),'filename':'Nacrt-rev-'+str(selection.revision)+'.docx','storage_path':path}
    from shared.audit_immutable import log_action
    await log_action(ACTION,user_id=uid,resource_type='matter_output',resource_id=mid+'/'+aid,metadata=meta)
    saved=(await asyncio.to_thread(records,supa,uid,mid)).get(aid)
    if saved!=meta:raise HTTPException(503,'Ishod evidencije DOCX-a nije potvrđen. Proverite izlaze.')
    await download(supa,uid,mid,aid)
    return public(saved,uid)
async def download(supa,uid,mid,aid):
    require(uid)
    await asyncio.to_thread(matter,supa,uid,mid)
    meta=(await asyncio.to_thread(records,supa,uid,mid)).get(aid)
    if not meta or meta.get('kind')!='docx':raise HTTPException(404,'DOCX nije pronađen.')
    selection=Selection(revision=meta['revision'],text_sha256=meta['text_sha256'],memorandum_sha256=meta['memorandum_sha256'])
    snap=await asyncio.to_thread(snapshot,supa,uid,mid,meta['staging_id'],selection)
    if snap['row_sha']!=meta['row_sha256']:raise HTTPException(409,'Nacrt je promenjen. Izaberite i pripremite važeću verziju.')
    if meta.get('storage_path')!=uid+'/output10/'+aid+'.docx':raise HTTPException(503,'Putanja izlaza nije potvrđena.')
    try:raw=await load_bytes(meta['storage_path'])
    except Exception:raise HTTPException(503,'Sačuvani DOCX trenutno nije dostupan.') from None
    if len(raw)!=meta['bytes'] or sha(raw)!=meta['sha256']:raise HTTPException(503,'Integritet DOCX-a nije potvrđen.')
    final=await asyncio.to_thread(snapshot,supa,uid,mid,meta['staging_id'],selection)
    if final['row_sha']!=snap['row_sha']:raise HTTPException(409,'Pravo ili nacrt su promenjeni pre preuzimanja.')
    require(uid)
    return meta,raw
