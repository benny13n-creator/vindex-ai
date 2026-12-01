"""Derived operational decisions for existing S14/S15 tasks; no AI or commands."""
import copy,asyncio,uuid,logging
from datetime import datetime,timezone
from fastapi import HTTPException
from shared.beni_contract import fingerprint,decision_id,Change,receipt_id
from shared.beni_repository import repository,enabled,complete_rows,MAX_SUPPORTED_ROWS
logger=logging.getLogger(__name__)

class SourceUnavailable(Exception):pass

def derive(parent,draft=None,source_state='UNKNOWN'):
    """Inputs are authoritative readback, never an event's proposed card/status."""
    meta=(parent.get('quality_detail') or {}).get('preparation')
    if not isinstance(meta,dict) or not parent.get('user_id') or not parent.get('predmet_id') or not meta.get('rev'):
        raise SourceUnavailable('Incomplete preparation reference')
    req=meta.get('request') or {}
    if req.get('predmet_id')!=parent['predmet_id']:raise SourceUnavailable('Matter mismatch')
    if req.get('namena') not in ('odgovor_klijentu','pregled_nalaza','pregled_sudskog_poziva'):raise SourceUnavailable('Unsupported preparation')
    result_id=meta.get('result_id');state=meta.get('state');questions=meta.get('questions')
    if not isinstance(questions,list):raise SourceUnavailable('Question state unreadable')
    if state=='WAITING_INPUT' and not questions:raise SourceUnavailable('Waiting task without a question')
    if state in ('PROCESSING','READY_FOR_REVIEW') and questions:raise SourceUnavailable('Inconsistent task state')
    ref=meta.get('preparation_rule') or {};ids=sorted(set(ref.get('source_ids') or []))
    result_rev=None;source_hash=None;delivery_unknown=False
    if draft:
        if draft.get('id')!=result_id or draft.get('predmet_id')!=parent['predmet_id']:raise SourceUnavailable('Result mismatch')
        result_rev=draft.get('rev');detail=draft.get('client_reply') or draft.get('expert_review') or draft.get('court_notice') or {}
        source_hash=detail.get('source_sha256') or detail.get('izvori_sha256')
        delivery_unknown=bool(draft.get('court_notice') and not (detail.get('dostava') or {}).get('izvor'))
    source={'task_id':parent['id'],'task_revision':meta['rev'],'result_id':result_id,'result_revision':result_rev,'document_ids':ids,'source_fingerprint':source_hash,'freshness':source_state}
    base={'task_id':parent['id'],'predmet_id':parent['predmet_id'],'user_id':parent['user_id'],'family':req['namena'],'source':source,'created_at':meta.get('created_at'),'instruction':copy.deepcopy(ref) if ref else None}
    items=[]
    def item(kind,status,what,why,action):
        value={**base,'kind':kind,'state':status,'what':what,'why':why,'active':status!='RESOLVED','action':action,'legal_approval':False}
        value['fingerprint']=fingerprint(value);items.append(value)
    task_action={'kind':'question','target_id':parent['id'],'predmet_id':parent['predmet_id']}
    draft_action={'kind':'draft','target_id':result_id,'predmet_id':parent['predmet_id'],'revision':result_rev}
    if questions or meta.get('answers'):
        item('clarification','WAITING_INPUT' if questions else 'RESOLVED','Potrebna je dopuna zadatka.' if questions else 'Dopuna je sačuvana.','Postojeći posao čeka konkretan podatak.' if questions else 'Postojeći workflow je prihvatio dopunu; ovo nije pravno odobrenje.',task_action)
    if state=='ERROR':
        item('review','FAILED','Priprema nije uspela.','Sačuvani posao zahteva proveru; rezultat nije potvrđen.',task_action)
    elif state=='PROCESSING':
        item('review','PROCESSING','Priprema je u toku.','Sačuvani posao još nema potvrđen rezultat.',task_action)
    elif state=='READY_FOR_REVIEW':
        if not draft or not result_rev:
            item('review','FAILED','Rezultat nije pouzdano dostupan.','Završetak generisanja nije potvrda dostupne sačuvane revizije.',task_action)
        elif source_state!='CURRENT':
            item('review','STALE','Nacrt zahteva ponovni pregled izvora.','Izvor je promenjen ili njegova aktuelnost nije potvrđena.',draft_action)
        elif draft.get('status')!='pending':
            item('review','RESOLVED','Prethodni pregled više nije otvoren.','Autoritativni zapis nacrta više nije na čekanju.',draft_action)
        else:
            item('review','READY_FOR_REVIEW','Nacrt je spreman za pregled.','Sačuvana revizija je dostupna uz proverene aktuelne izvore; pravna ispravnost nije potvrđena.',draft_action)
        if delivery_unknown:
            item('delivery','WAITING_INPUT','Dostava ostaje nepotvrđena.','Nacrt može biti pregledan; bez potvrđene dostave i pravnog osnova nema konačnog roka.',draft_action)
    elif state!='WAITING_INPUT':raise SourceUnavailable('Unknown authoritative task state')
    return items

async def load(supa,uid,sid):
    from routers.multi_agent import _zahtevaj_predmet
    from shared.task_continuation import read
    parent=await read(supa,uid,sid)
    await _zahtevaj_predmet(supa,uid,parent['predmet_id'])
    meta=parent['quality_detail']['preparation'];draft=None;freshness='UNKNOWN';current_hash=None;current_ids=[]
    if meta.get('result_id'):
        response=await asyncio.to_thread(lambda:supa.table('staging_memory').select('*').eq('id',meta['result_id']).eq('user_id',uid).maybe_single().execute())
        raw=response.data
        if raw:
            qd=raw.get('quality_detail') or {};draft=copy.deepcopy(raw)
            detail=qd.get('n06_client_reply') or qd.get('expert_review') or qd.get('court_notice') or {}
            draft['rev']=qd.get('n06_rev') or detail.get('rev')
            if raw['tip']=='odgovor_klijentu':
                from routers.drafting import _n06_izvori_svezi
                draft['client_reply']=detail;freshness='CURRENT' if await _n06_izvori_svezi(supa,raw,detail) else 'STALE_OR_UNAVAILABLE'
            else:
                from shared.expert_review import fresh
                draft['court_notice' if raw['tip']=='pregled_sudskog_poziva' else 'expert_review']=detail
                freshness='CURRENT' if await fresh(supa,uid,parent['predmet_id'],detail) else 'STALE_OR_UNAVAILABLE'
    try:
        from shared.expert_review import snapshot
        _,current=await snapshot(supa,uid,parent['predmet_id'],meta['request']['task'])
        current_hash=fingerprint(current)
        current_ids=[d['dokument_id'] for d in current['dokumenti'] if d.get('status') in ('DOSTAVLJEN','DELIMICNO_DOSTAVLJEN')]
        req=meta['request'];ref=meta.get('preparation_rule') or {}
        preferred=[str(x) for x in [req.get('nalaz_id'),req.get('sudski_dokument_id'),*(ref.get('source_ids') or [])] if x]
        current_ids=sorted(current_ids,key=lambda x:(0 if x in preferred else 1,current_ids.index(x)))
    except Exception:
        freshness='UNKNOWN'
    values=derive(parent,draft,freshness)
    for v in values:
        v['source']['current_source_fingerprint']=current_hash
        v['source']['currently_available_document_ids']=current_ids
        v.pop('fingerprint',None);v['fingerprint']=fingerprint(v)
    return parent,values

def item_row(parent,payload):
    uid=parent['user_id'];scope='user:'+uid
    return {'id':decision_id(scope,uid,parent['predmet_id'],parent['id'],payload['kind']),'user_id':uid,'predmet_id':parent['predmet_id'],'task_id':parent['id'],'scope':scope,'record_type':'item','version':1,'payload':payload,'read_version':0}

async def refresh_task(supa,uid,sid):
    """Bounded reread/CAS, never reruns business work. Failure is explicit to caller."""
    if not enabled():return {'status':'DISABLED'}
    try:
        repo=repository(supa)
        for _ in range(4):
            parent,values=await load(supa,uid,sid)
            for payload in values:
                row=item_row(parent,payload);old=await asyncio.to_thread(repo.get,uid,row['id'])
                if old and old['payload']['fingerprint']==payload['fingerprint']:continue
                # Recheck current source before publishing; a lost CAS restarts from source.
                _,again=await load(supa,uid,sid)
                match=next((v for v in again if v['kind']==payload['kind']),None)
                if not match or match['fingerprint']!=payload['fingerprint']:break
                if old:
                    payload={**payload,'previous':{'state':old['payload']['state'],'version':old['version'],'source':old['payload']['source']}}
                    ok=await asyncio.to_thread(repo.cas,uid,row['id'],old['version'],payload)
                else:ok=await asyncio.to_thread(repo.insert,row)
                if not ok:break
            else:
                _,after=await load(supa,uid,sid)
                if fingerprint(values)==fingerprint(after):return {'status':'SYNCHRONIZED','task_id':sid}
        raise SourceUnavailable('Concurrent source change; reconciliation required')
    except Exception:
        # No content/keys/tokens/exception dump. Primary workflow was already committed.
        logger.warning('Beni projection not synchronized; authoritative work preserved, reconciliation required.')
        return {'status':'REFRESH_REQUIRED'}

async def apply_change(supa,change):
    """Persist immutable hint identity; always reread current authoritative state."""
    change=Change.model_validate(change)
    if not enabled():return {'status':'DISABLED'}
    try:
        parent,_=await load(supa,change.user_id,str(change.task_id))
        if parent['predmet_id']!=str(change.matter_id):raise SourceUnavailable('Change scope mismatch')
        repo=repository(supa);key=receipt_id(change);h=fingerprint(change.model_dump(mode='json'))
        receipt={'id':key,'user_id':change.user_id,'predmet_id':str(change.matter_id),'task_id':str(change.task_id),'scope':'user:'+change.user_id,'record_type':'receipt','version':1,'payload':{'fingerprint':h},'read_version':0}
        if not await asyncio.to_thread(repo.insert,receipt):
            old=await asyncio.to_thread(repo.get,change.user_id,key)
            if not old or old['payload'].get('fingerprint')!=h:
                logger.warning('Beni event identity conflict; proposed change not accepted.')
                return {'status':'EVENT_CONFLICT'}
        return await refresh_task(supa,change.user_id,str(change.task_id))
    except Exception:
        logger.warning('Beni event refresh failed; authoritative work preserved.')
        return {'status':'REFRESH_REQUIRED'}

async def notify_task(supa,uid,sid):
    if not enabled():return {'status':'DISABLED'}
    try:
        parent,values=await load(supa,uid,sid)
        version=parent['quality_detail']['preparation']['rev']
        event=Change(event_id='task:'+str(sid)+':'+fingerprint(values),user_id=uid,matter_id=parent['predmet_id'],task_id=sid,source_revision=version,kind='TASK_CHANGED')
        return await apply_change(supa,event)
    except Exception:
        logger.warning('Beni change could not be reconciled; completeness unknown.')
        return {'status':'REFRESH_REQUIRED'}

async def accessible(supa,uid,item):
    from routers.multi_agent import _zahtevaj_predmet
    repo=repository(supa)
    if repo is None:raise HTTPException(404,'Beni nije uključen.')
    try:
        row=await asyncio.to_thread(repo.get,uid,str(item))
        if not row or row['record_type']!='item':raise HTTPException(404,'Stavka nije dostupna.')
        await _zahtevaj_predmet(supa,uid,row['predmet_id'])
    except HTTPException:raise
    except Exception:raise HTTPException(503,'Pristup stavci nije pouzdano proveren.') from None
    return repo,row

async def mark_read(supa,uid,item,version):
    from shared.beni_repository import Conflict
    repo,row=await accessible(supa,uid,item)
    _,current=await load(supa,uid,row['task_id'])
    value=next((x for x in current if x['kind']==row['payload']['kind']),None)
    if not value or value['fingerprint']!=row['payload']['fingerprint']:raise HTTPException(409,'Pregled je promenjen; učitajte aktuelno stanje.')
    try:updated=await asyncio.to_thread(repo.mark_read,uid,row['id'],version)
    except Conflict:raise HTTPException(409,'Prikazana verzija je promenjena.') from None
    return {'id':updated['id'],'version':updated['version'],'read_version':updated['read_version'],'resolved':not updated['payload']['active']}

async def supported_tasks(supa,uid,matter=None):
    from routers.multi_agent import _zahtevaj_predmet
    q=supa.table('staging_memory').select('*',count='exact').eq('user_id',uid).eq('tip','priprema_zadatka')
    if matter:
        await _zahtevaj_predmet(supa,uid,matter);q=q.eq('predmet_id',matter)
    result=await asyncio.to_thread(lambda:q.limit(MAX_SUPPORTED_ROWS+1).execute());allowed=[]
    for r in complete_rows(result):
        if r.get('user_id')!=uid or r.get('tip')!='priprema_zadatka' or not isinstance(r.get('predmet_id'),str) or not r['predmet_id'] or (matter and r['predmet_id']!=matter):
            raise SourceUnavailable('Supported task scope is not confirmed')
        try:await _zahtevaj_predmet(supa,uid,r['predmet_id'])
        except HTTPException as exc:
            if exc.status_code in (403,404):continue
            raise
        allowed.append(r)
    return allowed

async def view(supa,uid,matter=None,history=False):
    if not enabled():return {'enabled':False,'items':[],'count':0,'coverage':'DISABLED'}
    try:
        repo=repository(supa);stored=await asyncio.to_thread(repo.list,uid)
        tasks=await supported_tasks(supa,uid,matter);expected={};limitations=[];names={}
        for parent in tasks:
            try:
                _,values=await load(supa,uid,parent['id'])
                for value in values:
                    key=item_row(parent,value)['id'];expected[key]=value
                    if value['source']['current_source_fingerprint'] is None:limitations.append('Aktuelnost izvora nije potvrđena.')
            except SourceUnavailable:limitations.append('Podržani zapis nije pouzdano pročitan.')
            row=await asyncio.to_thread(lambda:supa.table('predmeti').select('naziv').eq('id',parent['predmet_id']).eq('user_id',uid).maybe_single().execute())
            if not row.data:raise SourceUnavailable('Current matter not available')
            names[parent['predmet_id']]=row.data.get('naziv') or 'Predmet'
        owned={r['id']:r for r in stored if r['task_id'] in {p['id'] for p in tasks}}
        synchronized=not limitations and set(expected)==set(owned)
        cards=[]
        for key,current in expected.items():
            row=owned.get(key)
            if not row:synchronized=False;continue
            p=row['payload'];same=p['fingerprint']==current['fingerprint']
            if not same:synchronized=False
            if not history and not current['active']:continue
            cards.append({'id':key,'version':row['version'],'read_version':row['read_version'],'unread':row['read_version']<row['version'],'task_id':row['task_id'],'predmet_id':row['predmet_id'],'predmet_naziv':names[row['predmet_id']],'kind':current['kind'],'state':current['state'] if same else 'REFRESH_REQUIRED','active':current['active'],'what':current['what'] if same else 'Operativni pregled čeka osvežavanje.','why':current['why'] if same else 'Primarni posao je sačuvan; izvedeni pogled nije potvrđen kao ažuran.','source':current['source'],'action':current['action'] if same else None,'previous':{k:p['previous'][k] for k in ('state','version')} if p.get('previous') else None,'created_at':current.get('created_at'),'legal_approval':False})
        cards.sort(key=lambda c:(c.get('created_at') or '',c['id']))
        return {'enabled':True,'items':cards,'count':len(cards),'unread_count':sum(c['unread'] for c in cards),'coverage':'COMPLETE_SUPPORTED_SCOPE' if synchronized else 'REFRESH_REQUIRED','scope':'S14/S15 poslovi dodeljeni ovom korisniku; redosled prikaza nije pravna hitnost.','last_successful_source_check':datetime.now(timezone.utc).isoformat() if not limitations else None,'last_received_change':max((p['quality_detail']['preparation'].get('finished_at') or p['quality_detail']['preparation'].get('created_at') or '' for p in tasks),default=None),'synthetic_email_freshness':'UNKNOWN — stvarni mailbox nije povezan','limitations':limitations}
    except HTTPException:raise
    except Exception:raise HTTPException(503,'Beni pregled nije pouzdano učitan. Ovo ne znači da nema obaveza.') from None

async def reconcile(supa,uid,matter=None):
    try:
        tasks=await supported_tasks(supa,uid,matter)
        results=[await refresh_task(supa,uid,p['id']) for p in tasks]
        return {'status':'SYNCHRONIZED' if all(r['status']=='SYNCHRONIZED' for r in results) else 'REFRESH_REQUIRED','business_jobs_started':0}
    except Exception:raise HTTPException(503,'Osvežavanje pregleda nije potvrđeno.') from None

async def refresh_matter(supa,uid,matter):
    if not enabled():return {'status':'DISABLED'}
    try:
        rows=await asyncio.to_thread(lambda:supa.table('staging_memory').select('id').eq('user_id',uid).eq('predmet_id',matter).eq('tip','priprema_zadatka').execute())
        results=[await refresh_task(supa,uid,r['id']) for r in rows.data or []]
        return {'status':'SYNCHRONIZED' if all(r['status']=='SYNCHRONIZED' for r in results) else 'REFRESH_REQUIRED'}
    except Exception:
        logger.warning('Beni supported-source refresh failed; completeness unknown.')
        return {'status':'REFRESH_REQUIRED'}
