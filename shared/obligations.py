"""Current confirmed deadlines/hearings and personal in-app reminder decisions.

Source rows and existing human approvals stay authoritative. Reminder choices
append to the existing audit ledger; no new queue, delivery claim or schema.
"""
import asyncio
import hashlib
import json
import os
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from shared.beni_repository import MAX_SUPPORTED_ROWS

ACTION='obaveza_podsetnik_izabran'
TIMEZONE='Europe/Belgrade'
ZONE=ZoneInfo(TIMEZONE)


def enabled():
    # Same default-OFF gate as the Night01 source/confirmed-field workflow.
    return os.environ.get('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED')=='1'


def now():return datetime.now(timezone.utc)


def _hash(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,default=str).encode()).hexdigest()


def _rows(response,maximum=MAX_SUPPORTED_ROWS):
    rows=getattr(response,'data',None);count=getattr(response,'count',None)
    if not isinstance(rows,list) or type(count) is not int or count!=len(rows) or count>maximum:
        raise HTTPException(503,'Pregled obaveza nije potpun. Osvežite pregled pre izbora podsetnika.')
    return rows


def _one(supa,table,uid,rid):
    rows=_rows(supa.table(table).select('*',count='exact').eq('id',rid).eq('user_id',uid).limit(2).execute(),1)
    if not rows:raise HTTPException(404,'Obaveza nije dostupna.')
    return rows[0]


def target(supa,uid,kind,rid):
    if kind not in ('rok','rociste'):raise HTTPException(422,'Nepoznata vrsta obaveze.')
    table='rocista' if kind=='rociste' else 'predmet_hronologija'
    row=_one(supa,table,uid,rid)
    matter=_one(supa,'predmeti',uid,row.get('predmet_id'))
    if matter.get('brisanje_zapoceto') or matter.get('status') in ('zatvoren','arhiviran','odbijen'):
        raise HTTPException(404,'Obaveza nije dostupna.')
    source_current=True;document_revision=None;decision=None
    if kind=='rociste':
        if (row.get('status') or 'zakazano')!='zakazano':raise HTTPException(409,'Ročište više nije zakazano.')
        from shared.rok_source_approval import hearing_current
        source_current=hearing_current(supa,uid,row)
        label=' · '.join(str(row.get(k) or '') for k in ('sud','sudnica')).strip(' ·') or 'Ročište'
        date_value=row.get('datum');time_value=str(row.get('vreme') or '')[:5]
    else:
        from shared.rok_potvrda import odluke,procitaj_lanac
        if row.get('vrsta')!='rok' or row.get('stanje') in ('izvrsen','otkazan') or odluke([rid],True).get(rid)!='CONFIRMED':
            raise HTTPException(409,'Rok nije aktivan i potvrđen.')
        chain=procitaj_lanac([rid],'id,user_id,seq,action,metadata')
        confirmations=[x for x in chain if x.get('action')=='rok_potvrdjen']
        if not confirmations or confirmations[-1].get('user_id')!=uid:raise HTTPException(409,'Potvrda roka nije dostupna.')
        decision=confirmations[-1]
        from shared.rok_source_approval import execution_current
        source_current=execution_current(row,strict=True)
        label=str(row.get('dogadjaj') or 'Rok');date_value=row.get('datum_iso');time_value=''
        if row.get('dokument_id'):
            docs=_rows(supa.table('predmet_dokumenti').select('*',count='exact').eq('id',row['dokument_id']).eq('predmet_id',matter['id']).limit(2).execute(),1)
            source_current=source_current and bool(docs) and docs[0].get('user_id') in (None,uid)
            document_revision=_hash(docs[0]) if docs else None
    # Exact canonical row/approval/document revision, not a title/date identity.
    revision=_hash({'kind':kind,'row':row,'approval':decision,'document':document_revision})
    return {'kind':kind,'id':str(rid),'key':kind+':'+str(rid),'matter_id':matter['id'],'matter_name':matter.get('naziv') or 'Predmet',
        'label':label,'date':str(date_value or ''),'time':time_value,'source_revision':revision,'source_current':bool(source_current)}


def _metadata(row):
    value=row.get('metadata')
    if isinstance(value,str):value=json.loads(value)
    if not isinstance(value,dict) or set(value)!= {'source_revision','at','timezone'}:
        raise HTTPException(503,'Sačuvani izbor podsetnika nije moguće proveriti.')
    if value['timezone']!=TIMEZONE:raise HTTPException(503,'Vremenska zona podsetnika nije potvrđena.')
    return value


def choices(supa,uid,keys):
    if not keys:return {}
    rows=_rows(supa.table('audit_immutable').select('id,seq,user_id,resource_id,metadata',count='exact')
        .eq('user_id',uid).eq('resource_type','obaveza').eq('action',ACTION).in_('resource_id',keys)
        .order('seq').limit(MAX_SUPPORTED_ROWS+1).execute())
    result={};previous=-1
    for r in rows:
        if type(r.get('seq')) is not int or r['seq']<=previous or r.get('user_id')!=uid or r.get('resource_id') not in keys or not r.get('id'):
            raise HTTPException(503,'Istorija podsetnika nije potpuna.')
        previous=r['seq'];_metadata(r);result[r['resource_id']]=r
    return result


def reminder(item,choice):
    if not choice:return {'state':'UNSET','at':None,'decision_id':None}
    meta=_metadata(choice);at=meta['at']
    state='CANCELLED' if at is None else 'SCHEDULED'
    if at is not None:
        try:instant=datetime.fromisoformat(at)
        except (ValueError,TypeError):raise HTTPException(503,'Vreme sačuvanog podsetnika nije potvrđeno.') from None
        if instant.tzinfo is None:raise HTTPException(503,'Vremenska zona podsetnika nije potvrđena.')
        if instant<=now():state='DUE'
    if meta['source_revision']!=item['source_revision'] or not item['source_current']:state='SOURCE_CHANGED'
    return {'state':state,'at':at,'decision_id':choice['id']}


def overview(supa,uid):
    day=now().astimezone(ZONE).date();start=day-timedelta(days=90);end=day+timedelta(days=30)
    items=[]
    for kind,table,column in (('rok','predmet_hronologija','datum_iso'),('rociste','rocista','datum')):
        rows=_rows(supa.table(table).select('id',count='exact').eq('user_id',uid).gte(column,start.isoformat()).lte(column,end.isoformat())
            .order(column).limit(MAX_SUPPORTED_ROWS+1).execute())
        for row in rows:
            try:items.append(target(supa,uid,kind,str(row['id'])))
            except HTTPException as exc:
                if exc.status_code not in (404,409):raise
    selected=choices(supa,uid,[i['key'] for i in items])
    for item in items:item['reminder']=reminder(item,selected.get(item['key']))
    items.sort(key=lambda x:(x['date'],x['time'],x['key']))
    return {'enabled':True,'timezone':TIMEZONE,'read_at':now().isoformat(),'from':start.isoformat(),'to':end.isoformat(),'items':items}


def instant(local_time):
    if local_time is None:return None
    try:
        naive=datetime.strptime(local_time,'%Y-%m-%dT%H:%M')
        candidates={}
        for fold in (0,1):
            aware=naive.replace(tzinfo=ZONE,fold=fold)
            utc=aware.astimezone(timezone.utc)
            if utc.astimezone(ZONE).replace(tzinfo=None)==naive:candidates[utc]=True
        if len(candidates)!=1:raise ValueError('DST')
        result=next(iter(candidates))
        if result<=now():raise ValueError('PAST')
        return result.isoformat()
    except (ValueError,TypeError):
        raise HTTPException(422,'Izaberite buduće, jednoznačno vreme u zoni Europe/Belgrade. Vreme pri promeni sata može biti nedostupno ili dvosmisleno.') from None


async def record_choice(uid,key,metadata):
    from shared.audit_immutable import log_action
    return await log_action(ACTION,user_id=uid,resource_type='obaveza',resource_id=key,metadata=metadata)


async def choose(supa,uid,kind,rid,body):
    current=await asyncio.to_thread(target,supa,uid,kind,rid)
    if not current['source_current'] or current['source_revision']!=body.source_revision:
        raise HTTPException(409,'Obaveza ili njen izvor su promenjeni. Osvežite pregled i ponovo izaberite vreme.')
    at=instant(body.local_time)
    metadata={'source_revision':current['source_revision'],'at':at,'timezone':TIMEZONE}
    old=(await asyncio.to_thread(choices,supa,uid,[current['key']])).get(current['key'])
    if old and _metadata(old)==metadata:return {'ok':True,'reminder':reminder(current,old)}
    if (old['id'] if old else None)!=body.previous_decision_id:
        raise HTTPException(409,'Izbor podsetnika je promenjen. Osvežite pregled.')
    # No provider or long transaction. Lost acknowledgement is resolved by readback.
    try:ack=await record_choice(uid,current['key'],metadata)
    except Exception:ack=None
    latest=(await asyncio.to_thread(choices,supa,uid,[current['key']])).get(current['key'])
    again=await asyncio.to_thread(target,supa,uid,kind,rid)
    if again['source_revision']!=current['source_revision'] or not again['source_current']:
        raise HTTPException(409,'Obaveza je promenjena tokom izbora. Potreban je nov pregled.')
    if not latest or _metadata(latest)!=metadata or (ack is not None and latest['id']!=ack):
        raise HTTPException(503,'Izbor podsetnika nije potvrđen. Osvežite pregled pre ponovnog pokušaja.')
    return {'ok':True,'reminder':reminder(again,latest)}
