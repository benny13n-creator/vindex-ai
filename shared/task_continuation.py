"""Persist a missing-input request in existing staging metadata; reuse /agents/run.

This is preparation for the three existing purposes, never a legal draft or approval.
No new scheduler/storage/auth: FastAPI background work calls the existing task handler.
"""
import asyncio, copy, hashlib, json, uuid
from datetime import datetime, timezone
from fastapi import HTTPException

TIP='priprema_zadatka'
PURPOSES={'odgovor_klijentu','pregled_nalaza','pregled_sudskog_poziva'}
# Exact existing errors raised before charging/staging. Unknown persistence outcomes
# are deliberately excluded: a retry must not silently duplicate a saved result.
RETRYABLE_ERRORS={
    'AI servis trenutno nedostupan.',
    'Pregled nije pripremljen: AI nedostupan ili izlaz nije proverljiv. Nema sačuvanog zaključka.',
    'Pregled nije pripremljen: AI nedostupan ili izlaz nije potpun/proverljiv.',
}

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def now():return datetime.now(timezone.utc).isoformat()

async def read(supa,uid,sid):
    result=await asyncio.to_thread(lambda:supa.table('staging_memory').select('*').eq('id',str(sid)).eq('user_id',uid).maybe_single().execute())
    if not result.data or result.data.get('tip')!=TIP:raise HTTPException(404,'Priprema nije pronađena.')
    return result.data

def questions(req,answers):
    if req['namena']=='odgovor_klijentu' and not (req.get('poruka_klijenta') or '').strip():
        return [{'field':'poruka_klijenta','text':'Koja tačna poruka klijenta pripada ovom predmetu?'}]
    if req['namena']=='odgovor_klijentu' and req.get('prilog_klijenta_potreban') and not req.get('prilog_klijenta_id'):
        return [{'field':'prilog_klijenta_id','text':'Koji dostavljeni dokument je potreban prilog ovoj poruci klijenta?'}]
    if req['namena']=='pregled_nalaza':
        if not req.get('nalaz_id'):return [{'field':'nalaz_id','text':'Koji dostavljeni dokument je nalaz za ovaj zadatak?'}]
        if req.get('radnja_nalaza')=='primedbe' and len(req.get('oslonci_nalaza') or [])<2:
            return [{'field':'oslonci_nalaza','text':'Navedite konkretne doslovne oslonce u nalazu i drugom dokazu. Bez njih nema primedaba.'}]
    if req['namena']=='pregled_sudskog_poziva':
        if not req.get('sudski_dokument_id'):return [{'field':'sudski_dokument_id','text':'Koji dostavljeni dokument je sudski poziv ili nalog?'}]
        if not req.get('potvrdjena_dostava') and not any(x['field']=='dostava_nepoznata' for x in answers):
            return [{'field':'potvrdjena_dostava','text':'Postoji li doslovni izvor dostave? Ako ne postoji, sačuvajte da je dostava nepoznata; rok se ne računa.'}]
    return []

def public(row):
    return {'staging_id':row['id'],'preparation':(row.get('quality_detail') or {})['preparation'],'sent':False,'approved':False}

async def replace(supa,row,meta):
    old=(row['quality_detail'])['preparation']
    qd={'preparation':meta,'continuation_rev':meta['rev']}
    result=await asyncio.to_thread(lambda:supa.table('staging_memory').update({'quality_detail':qd,'tekst':'\n'.join(q['text'] for q in meta['questions']) or 'Priprema potvrđenog zadatka; rezultat još nije nacrt.'}).eq('id',row['id']).eq('user_id',row['user_id']).eq('status','pending').eq('quality_detail->>continuation_rev',str(old['rev'])).execute())
    if not result.data:raise HTTPException(409,'Priprema je već promenjena. Otvorite sačuvano stanje.')
    from shared.beni import notify_task
    await notify_task(supa,row['user_id'],row['id'])
    return result.data[0]

async def complete(supa,uid,sid,rev,request,user):
    """Existing handler performs current matter/source/profile checks before effects."""
    from routers import multi_agent as ma
    from fastapi import BackgroundTasks
    row=await read(supa,uid,sid);meta=row['quality_detail']['preparation']
    if meta['rev']!=rev or meta['state']!='PROCESSING':return
    updated=copy.deepcopy(meta)
    from shared.preparation_rules import active_rule
    rule_token=active_rule.set(meta.get('preparation_rule'))
    try:
        req=ma.AgentReq.model_validate(meta['request'])
        from shared.preparation_rules import assert_current
        await assert_current(supa,uid)
        result=await ma.run_agent(req,request,background_tasks=BackgroundTasks(),user=user)
        if not result.get('staging_id'):raise HTTPException(503,'Rezultat nije pouzdano sačuvan.')
        updated.update(state='READY_FOR_REVIEW',result_id=result['staging_id'],reason=None,retry_allowed=False)
    except Exception as exc:
        retryable=isinstance(exc,HTTPException) and exc.status_code==503 and isinstance(exc.detail,str) and exc.detail in RETRYABLE_ERRORS
        updated.update(state='ERROR',reason='SOURCE_OR_CONTEXT_CHANGED' if isinstance(exc,HTTPException) and exc.status_code==409 else 'PREPARATION_UNAVAILABLE',retry_allowed=retryable)
    finally:active_rule.reset(rule_token)
    updated.update(rev=rev+1,finished_at=now())
    # CAS prevents late completion from replacing another generation of the request.
    try:await replace(supa,row,updated)
    except HTTPException:return

async def handle(req,request,user,supa,background_tasks,rule_reference=None):
    from routers import multi_agent as ma
    uid=user['user_id']
    async def bind_existing(matter):
        from shared.ai_provenance import bind_processing_actor,ProcessingDenied
        try:await bind_processing_actor(supa,uid,'matter:'+str(matter))
        except ProcessingDenied:raise HTTPException(503,'Obrada je zaustavljena: procesorska granica ili opseg nisu potvrđeni.') from None
    if req.nastavak_id:
        row=await read(supa,uid,req.nastavak_id);meta=copy.deepcopy(row['quality_detail']['preparation'])
        await ma._zahtevaj_predmet(supa,uid,meta['request']['predmet_id'])
        await bind_existing(meta['request']['predmet_id'])
        from shared.preparation_rules import assert_current
        await assert_current(supa,uid,meta.get('preparation_rule'))
        values=req.dopuna or {};fingerprint=digest(values)
        if req.nastavak_rev!=meta['rev']:
            if meta.get('accepted_rev')==req.nastavak_rev and meta.get('answer_sha256')==fingerprint:return public(row)
            raise HTTPException(409,'Dopuna je zastarela; otvorite sačuvano stanje.')
        if meta['state']=='ERROR' and meta.get('retry_allowed') and values=={'retry':True}:
            meta.update(state='PROCESSING',reason=None,retry_allowed=False,accepted_rev=meta['rev'],answer_sha256=fingerprint,rev=meta['rev']+1,retry_requested_at=now())
            row=await replace(supa,row,meta)
            background_tasks.add_task(complete,supa,uid,row['id'],meta['rev'],request,dict(user))
            return public(row)
        if meta['state']!='WAITING_INPUT':raise HTTPException(409,'Priprema ne čeka ovu dopunu.')
        allowed={q['field'] for q in meta['questions']}
        if 'potvrdjena_dostava' in allowed:allowed.add('dostava_nepoznata')
        if not values or not set(values)<=allowed:raise HTTPException(422,'Dopuna može rešiti samo prikazani nedostatak.')
        if 'dostava_nepoznata' in values and 'potvrdjena_dostava' in values:
            raise HTTPException(422,'Dostava ne može istovremeno biti potvrđena i nepoznata. Razjasnite dopunu.')
        if any(isinstance(v,str) and not v.strip() for v in values.values()):raise HTTPException(422,'Dopuna je prazna.')
        if 'dostava_nepoznata' in values and values['dostava_nepoznata'] is not True:raise HTTPException(422,'Potvrdite da dostava nije poznata.')
        changed={**meta['request'],**{k:v for k,v in values.items() if k!='dostava_nepoznata'}}
        try:changed=ma.AgentReq.model_validate(changed).model_dump(mode='json')
        except ValueError:raise HTTPException(422,'Dopuna nema potrebnu strukturu.') from None
        if 'prilog_klijenta_id' in values:
            # Validate the selected reference before consuming the question/CAS.
            # Model context and its current revision are checked again by run_agent.
            try:
                source=await asyncio.to_thread(lambda:supa.table('predmet_dokumenti').select('id').eq('id',changed['prilog_klijenta_id']).eq('predmet_id',changed['predmet_id']).eq('user_id',uid).maybe_single().execute())
            except Exception:raise HTTPException(503,'Izvor trenutno nije dostupan. Dopuna nije sačuvana.') from None
            if not source.data:raise HTTPException(404,'Izabrani prilog nije dostupan u ovom predmetu.')
        additions=[{'field':k,'value':v,'origin':'LAWYER_SUPPLEMENT','at':now(),'matter_id':changed['predmet_id']} for k,v in values.items()]
        meta.update(request=changed,answers=meta['answers']+additions,accepted_rev=meta['rev'],answer_sha256=fingerprint,rev=meta['rev']+1)
        meta['questions']=questions(changed,meta['answers'])
        meta['state']='WAITING_INPUT' if meta['questions'] else 'PROCESSING'
        row=await replace(supa,row,meta)
    else:
        if req.agent!='drafting' or req.namena not in PURPOSES or not req.predmet_id or not req.task.strip():
            raise HTTPException(422,'Potvrdite predmet i podržani zadatak pre pripreme.')
        await ma._zahtevaj_predmet(supa,uid,req.predmet_id)
        await bind_existing(req.predmet_id)
        # Existing request idempotency header identifies an action, not content/delivery equality.
        key=request.headers.get('Idempotency-Key');sid=str(uuid.uuid5(uuid.NAMESPACE_URL,uid+':s14:'+key)) if key else str(uuid.uuid4())
        stored=req.model_dump(mode='json');stored.update(sacuvaj_pripremu=False,nastavak_id=None,nastavak_rev=None,dopuna=None)
        meta={'version':1,'rev':1,'request':stored,'original_request':copy.deepcopy(stored),'answers':[],'result_id':None,'created_at':now()}
        if rule_reference:meta['preparation_rule']=copy.deepcopy(rule_reference)
        meta['questions']=questions(stored,[]);meta['state']='WAITING_INPUT' if meta['questions'] else 'PROCESSING'
        existing=await asyncio.to_thread(lambda:supa.table('staging_memory').select('*').eq('id',sid).eq('user_id',uid).maybe_single().execute())
        if existing.data:
            original=existing.data.get('quality_detail',{}).get('preparation',{}).get('original_request',{})
            original={'prilog_klijenta_potreban':False,'prilog_klijenta_id':None,**original}
            if existing.data.get('tip')!=TIP or original!=stored:raise HTTPException(409,'Identitet zahteva je već upotrebljen za drugi zadatak.')
            return public(existing.data)
        row={'id':sid,'user_id':uid,'predmet_id':req.predmet_id,'tip':TIP,'naziv':'Dopuna / '+req.namena,'tekst':'\n'.join(q['text'] for q in meta['questions']) or 'Priprema potvrđenog zadatka.','status':'pending','quality_detail':{'preparation':meta,'continuation_rev':1}}
        saved=await asyncio.to_thread(lambda:supa.table('staging_memory').insert(row).execute())
        if not saved.data:raise HTTPException(503,'Priprema nije sačuvana.')
        row=saved.data[0]
        from shared.beni import notify_task
        await notify_task(supa,uid,row['id'])
    if meta['state']=='PROCESSING':background_tasks.add_task(complete,supa,uid,row['id'],meta['rev'],request,dict(user))
    return public(row)
