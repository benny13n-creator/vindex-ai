"""S07 opt-in source/version qualification, separate from historical decisions.

The existing rok_potvrda remains the only decision writer/reader. This module
reads its public decision/chain contract and current owned source references.
No decision is deleted or revoked here; no new deadline is calculated.
"""
import hashlib,json,os,re
from uuid import UUID
from fastapi import HTTPException

class SourceUnconfirmed(RuntimeError):pass

def enabled():return os.environ.get('VINDEX_BENI_SOURCE_APPROVAL_ENABLED')=='1'

def matters():
    if not enabled():return set()
    try:
        values=json.loads(os.environ.get('VINDEX_BENI_SOURCE_APPROVAL_MATTERS','[]'))
        if not isinstance(values,list) or not values or len(values)>1000 or any(not isinstance(x,str) for x in values):raise ValueError()
        return {str(UUID(x)) for x in values}
    except (ValueError,TypeError):raise SourceUnconfirmed('SOURCE_APPROVAL_SCOPE_UNCONFIRMED') from None

def fingerprint(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),default=str).encode()).hexdigest()

def load_row(supa,rid,uid=None):
    q=supa.table('predmet_hronologija').select('*').eq('id',str(rid))
    if uid is not None:q=q.eq('user_id',uid)
    row=q.maybe_single().execute().data
    if not isinstance(row,dict):raise SourceUnconfirmed('SOURCE_APPROVAL_ROW_UNCONFIRMED')
    return row

def capture(supa,uid,rid):
    row=load_row(supa,rid,uid)
    if row.get('predmet_id') not in matters():return None
    if not row.get('user_id') or not row.get('dokument_id') or row.get('vrsta')!='rok':
        raise SourceUnconfirmed('SOURCE_APPROVAL_REFERENCE_UNCONFIRMED')
    case=supa.table('predmeti').select('id,user_id,brisanje_zapoceto').eq('id',row['predmet_id']).eq('user_id',uid).maybe_single().execute().data
    if not case or case.get('brisanje_zapoceto'):raise SourceUnconfirmed('SOURCE_APPROVAL_ACCESS_UNCONFIRMED')
    doc=supa.table('predmet_dokumenti').select('id,user_id,predmet_id,content_sha256,tekst_sadrzaj').eq('id',row['dokument_id']).eq('user_id',uid).eq('predmet_id',row['predmet_id']).maybe_single().execute().data
    if not doc or not isinstance(doc.get('tekst_sadrzaj'),str) or not doc['tekst_sadrzaj'].strip() or not re.fullmatch('[0-9a-f]{64}',doc.get('content_sha256') or ''):
        raise SourceUnconfirmed('SOURCE_APPROVAL_CONTENT_UNCONFIRMED')
    source={'id':doc['id'],'owner_id':uid,'matter_id':row['predmet_id'],'content_sha256':doc['content_sha256'],'text_sha256':hashlib.sha256(doc['tekst_sadrzaj'].encode()).hexdigest()}
    row_basis={k:row.get(k) for k in ('id','user_id','predmet_id','datum_iso','vrsta','izvor','dokument_id','obaveza_kljuc')}
    row_basis['description_sha256']=hashlib.sha256(str(row.get('dogadjaj') or '').encode()).hexdigest()
    binding={'version':1,'row':row_basis,'source':source}
    return {'row_id':str(rid),'owner_id':uid,'matter_id':row['predmet_id'],'binding':binding,'snapshot_sha256':fingerprint(binding),'source_sha256':fingerprint(source)}

def validate_expected(supa,uid,rid,expected):
    if not enabled():return None
    try:current=capture(supa,uid,rid)
    except Exception:raise HTTPException(503,'Tačna revizija izvora nije mogla da se potvrdi. Ništa nije odobreno.',headers={'X-Vindex-Source-Reason':'SOURCE_CHECK_UNAVAILABLE'}) from None
    if current is not None and (not isinstance(expected,str) or current['snapshot_sha256']!=expected):
        raise HTTPException(409,'Izvor ili osnov odluke se razlikuje od prikazane verzije. Ponovo otvorite pregled.',headers={'X-Vindex-Source-Reason':'SOURCE_CHANGED'})
    return current

def confirmation_kwargs(current):return {'source_binding':current['binding']} if current is not None else {}

def correction_kwargs(supa,uid,rid,original):
    if original is None:return {}
    try:
        still=capture(supa,uid,original['row_id']);target=capture(supa,uid,rid)
        if still is None or target is None or still['snapshot_sha256']!=original['snapshot_sha256'] or target['source_sha256']!=original['source_sha256']:
            raise SourceUnconfirmed()
    except Exception:raise HTTPException(409,'Izvor ispravke više ne odgovara pregledanoj verziji. Ispravka nije potvrđena.') from None
    return confirmation_kwargs(target)

def binding_matches(current):
    from shared.rok_potvrda import odluke,procitaj_lanac,AKCIJA_POTVRDA,STANJE_POTVRDJEN
    rid=current['row_id']
    if odluke([rid],True).get(rid)!=STANJE_POTVRDJEN:return False
    chain=procitaj_lanac([rid],'action,resource_id,user_id,seq,metadata')
    confirmations=[r for r in chain if r.get('action')==AKCIJA_POTVRDA]
    if not confirmations:return False
    last=confirmations[-1]
    from shared.rok_ispravka import _metadata
    binding=_metadata(last).get('source_binding_v1')
    return last.get('user_id')==current['owner_id'] and binding==current['binding']

def deadline_signature(row):
    return fingerprint({k:row.get(k) for k in ('id','user_id','predmet_id','datum_iso','dogadjaj','vrsta','izvor','dokument_id','obaveza_kljuc','updated_at')})


def execution_current(red,*,strict=False):
    if not enabled():return True
    try:
        from shared.deps import _get_supa
        supa=_get_supa();row=load_row(supa,red.get('id'))
        if row.get('predmet_id') not in matters():return True
        if red.get('source_row_sha256') and red['source_row_sha256']!=deadline_signature(row):return False
        current=capture(supa,row['user_id'],row['id'])
        matches=all(str(red[k] or '')==str(row.get(k) or '') for k in ('predmet_id','datum_iso','dogadjaj','dokument_id','izvor','updated_at') if k in red)
        ok=current is not None and matches and binding_matches(current)
        if ok:_remember_delivery('deadline',supa,row['user_id'],row)
        return ok
    except Exception:
        if strict:raise SourceUnconfirmed('DEADLINE_SOURCE_UNCONFIRMED') from None
        return False

def view(supa,uid,rid,decision):
    if not enabled():return {}
    try:
        current=capture(supa,uid,rid)
        if current is None:return {}
        return {'source_snapshot_sha256':current['snapshot_sha256'],'source_approval_current':binding_matches(current) if decision=='CONFIRMED' else None,
                'source_approval_scope':'SOURCE_BOUND_V1'}
    except Exception:
        return {'source_snapshot_sha256':None,'source_approval_current':False if decision=='CONFIRMED' else None,'source_approval_scope':'UNCONFIRMED'}


def readback_view(rid,decision):
    if not enabled():return {}
    try:
        from shared.deps import _get_supa
        supa=_get_supa();row=load_row(supa,rid)
        return view(supa,row['user_id'],rid,decision)
    except Exception:return {'source_approval_current':False,'source_approval_scope':'UNCONFIRMED'}


def visibility(supa,uid,row):
    if not enabled():return True,True
    try:
        if row.get('predmet_id') not in matters():return True,True
        case=supa.table('predmeti').select('id,user_id,brisanje_zapoceto').eq('id',row['predmet_id']).eq('user_id',uid).maybe_single().execute().data
        return bool(case and not case.get('brisanje_zapoceto')),True
    except Exception:return False,False


def hearing_current(supa,uid,row,*,strict=False):
    """Fresh canonical hearing state, NOT a document-derived legal approval.

    Existing hearing writer remains authoritative. This adds no confirmation or
    permission: it only rejects stale/cancelled/inaccessible outbound snapshots.
    """
    if not enabled():return True
    try:
        scope=matters()
        if not row.get('predmet_id') or not row.get('id'):return False
        if row['predmet_id'] not in scope:return True
        case=supa.table('predmeti').select('id,user_id,brisanje_zapoceto').eq('id',row['predmet_id']).eq('user_id',uid).maybe_single().execute().data
        if not case or case.get('brisanje_zapoceto'):return False
        current=supa.table('rocista').select('*').eq('id',row['id']).eq('user_id',uid).eq('predmet_id',row['predmet_id']).maybe_single().execute().data
        if not current or current.get('status')!='zakazano':return False
        from shared.hearing_source_binding import current as origin_current
        if not origin_current(supa,uid,current):return False
        if current.get('updated_at') is not None and 'updated_at' not in row:
            raise SourceUnconfirmed('HEARING_REVISION_MISSING')
        def normalized(key,value):
            if key=='vreme':return str(value or '')[:5]
            if key=='datum':return str(value or '')[:10]
            return value
        keys=('predmet_id','datum','vreme','sud','sudnica','status','broj_predmeta_suda','napomena','updated_at')
        matches=all(normalized(k,current.get(k))==normalized(k,row.get(k)) for k in keys if k in row)
        if strict and not matches:raise SourceUnconfirmed('HEARING_SNAPSHOT_CHANGED')
        return matches
    except Exception:
        if strict:raise SourceUnconfirmed('HEARING_SOURCE_UNCONFIRMED') from None
        return False


def filter_hearings(supa,uid,rows):
    result=[r for r in rows or [] if hearing_current(supa,uid,r,strict=True)]
    for row in result:_remember_delivery('hearing',supa,uid,row)
    return result


# Request-local proof only. Never persisted, serialized, or shared by users.
from contextvars import ContextVar
from functools import wraps
import inspect
_delivery=ContextVar('s07_delivery_snapshot',default=None)

def delivery_scope(fn):
    @wraps(fn)
    async def asynchronous(*args,**kwargs):
        if not enabled():return await fn(*args,**kwargs)
        token=_delivery.set({'items':{},'checking':False})
        try:return await fn(*args,**kwargs)
        finally:_delivery.reset(token)
    @wraps(fn)
    def synchronous(*args,**kwargs):
        if not enabled():return fn(*args,**kwargs)
        token=_delivery.set({'items':{},'checking':False})
        try:return fn(*args,**kwargs)
        finally:_delivery.reset(token)
    return asynchronous if inspect.iscoroutinefunction(fn) else synchronous

def _hearing_signature(row):
    return fingerprint({k:row.get(k) for k in ('id','predmet_id','datum','vreme','sud','sudnica','status','broj_predmeta_suda','napomena','updated_at')})

def _remember_delivery(kind,supa,uid,row):
    scope=_delivery.get()
    if scope is None or scope['checking'] or row.get('predmet_id') not in matters():return
    if kind=='hearing':
        # Briefings intentionally project fewer columns. Record the canonical
        # row after validating that projection, not a hash with missing fields.
        canonical=supa.table('rocista').select('*').eq('id',row['id']).eq('user_id',uid).eq('predmet_id',row['predmet_id']).maybe_single().execute().data
        if not canonical or not hearing_current(supa,uid,row,strict=True):raise SourceUnconfirmed('HEARING_PROJECTION_CHANGED')
        digest=_hearing_signature(canonical)
    else:digest=deadline_signature(row)
    scope['items'][(kind,uid,str(row['id']))]=(supa,digest)

def require_delivery_current(uid=None,ids=None):
    """Last application handoff, after composition; no provider/DB mutation."""
    scope=_delivery.get()
    if not enabled() or scope is None:return
    scope['checking']=True
    try:
        for (kind,actor,rid),(supa,digest) in tuple(scope['items'].items()):
            if uid is not None and actor!=uid:continue
            if ids is not None and rid not in ids:continue
            if kind=='deadline':
                row=load_row(supa,rid,actor)
                ok=deadline_signature(row)==digest and execution_current({'id':rid},strict=True)
            else:
                row=supa.table('rocista').select('*').eq('id',rid).eq('user_id',actor).maybe_single().execute().data
                ok=bool(row and _hearing_signature(row)==digest and hearing_current(supa,actor,row,strict=True))
            if not ok:raise SourceUnconfirmed()
    except Exception:raise HTTPException(503,'Aktuelni izvori nisu potvrđeni; sadržaj nije predat.') from None
    finally:scope['checking']=False

def event_delivery_current(supa,uid,event):
    """Compare the actual email payload snapshot, not just its logical ID."""
    if not enabled():return True
    try:
        if event['tip']=='rociste':return hearing_current(supa,uid,event['red'],strict=True)
        return execution_current(event['red'],strict=True)
    except Exception:return False
