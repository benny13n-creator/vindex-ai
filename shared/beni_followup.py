"""Bounded synthetic follow-up over recorded zadaci; no C/E/K continuation or sending.

The server admission explicitly identifies existing tasks as supplement expectations.
Neither a title nor email/model text selects a task. Dates remain operational.
"""
import asyncio,json,os,uuid
from datetime import date


def admitted():
    if os.getenv('VINDEX_BENI_FOLLOWUP_ENABLED')!='1':return []
    try:
        values=json.loads(os.environ['VINDEX_BENI_FOLLOWUP_SYNTHETIC_TASK_IDS'])
        if not isinstance(values,list) or not values or len(values)>50:raise ValueError()
        return sorted({str(uuid.UUID(x)) for x in values})
    except (ValueError,TypeError,KeyError):raise RuntimeError('FOLLOWUP_SCOPE_UNAVAILABLE') from None


def today():
    from datetime import date
    return date.today()


def is_followup(row):return (row.get('dokaz') or {}).get('kind')=='expected_supplement'


async def targets(supa,matter,owner,day):
    ids=admitted()
    if not ids:return []
    if not owner:raise RuntimeError('FOLLOWUP_OWNER_UNAVAILABLE')
    result=await asyncio.to_thread(lambda:supa.table('zadaci').select('id,predmet_id,kreirao_uid,dodeljen_uid,status,rok_datum,updated_at').in_('id',ids).eq('predmet_id',matter).eq('kreirao_uid',owner).execute())
    from services.case_evolution import _stable_key
    rows=[]
    for task in result.data or []:
        if task.get('status')!='ceka':continue
        try:expected=date.fromisoformat(task['rok_datum'])
        except (ValueError,KeyError,TypeError):raise RuntimeError('FOLLOWUP_DATE_UNAVAILABLE') from None
        if day<=expected:continue
        rows.append({'tip':'PRIBAVITI_DOKAZ','razlog':'Proveriti očekivanu dopunu. Datum očekivanja je prošao; nije pravni rok.',
            'prioritet':'medium','rok':None,'dedupe_key':_stable_key('expected_supplement',task['id']),
            'dokaz':{'kind':'expected_supplement','task_id':task['id'],'expected_date':task['rok_datum'],
                     'source_updated_at':task.get('updated_at'),'legal_deadline':False,'notification_delivery':'NOT_REQUESTED'},
            'izvor_dokumenti':[]})
    return rows


async def assert_current(supa,matter,owner,action):
    proof=action['dokaz']
    if proof['task_id'] not in admitted():raise RuntimeError('FOLLOWUP_DISABLED_OR_SCOPE_CHANGED')
    found=await asyncio.to_thread(lambda:supa.table('zadaci').select('id,status,rok_datum,updated_at').eq('id',proof['task_id']).eq('predmet_id',matter).eq('kreirao_uid',owner).maybe_single().execute())
    task=found.data
    if not task:raise RuntimeError('FOLLOWUP_SOURCE_UNAVAILABLE')
    if task.get('status')!='ceka' or task.get('rok_datum')!=proof['expected_date'] or task.get('updated_at')!=proof['source_updated_at']:
        raise RuntimeError('FOLLOWUP_SOURCE_CHANGED')


async def assert_closable(supa,matter,owner,action):
    """Missing evidence is not evidence that the obligation was completed."""
    proof=action['dokaz']
    found=await asyncio.to_thread(lambda:supa.table('zadaci').select('id,status,rok_datum').eq('id',proof['task_id']).eq('predmet_id',matter).eq('kreirao_uid',owner).maybe_single().execute())
    task=found.data
    if not task:raise RuntimeError('FOLLOWUP_SOURCE_UNAVAILABLE')
    if task.get('status') in ('zavrseno','otkazano'):return
    if task.get('status')!='ceka':raise RuntimeError('FOLLOWUP_STATE_REQUIRES_REVIEW')
    try:expected=date.fromisoformat(task['rok_datum'])
    except (ValueError,KeyError,TypeError):raise RuntimeError('FOLLOWUP_DATE_UNAVAILABLE') from None
    if today()>expected:raise RuntimeError('FOLLOWUP_RECONCILIATION_CHANGED')


async def enqueue_checks(supa):
    ids=admitted()
    if not ids:return 0
    result=await asyncio.to_thread(lambda:supa.table('zadaci').select('id,predmet_id,kreirao_uid,status,rok_datum,updated_at').in_('id',ids).execute())
    from services.event_bus import emit_durable,EventType
    count=0
    for task in result.data or []:
        mid,owner=task.get('predmet_id'),task.get('kreirao_uid')
        if not mid or not owner:raise RuntimeError('FOLLOWUP_SOURCE_UNAVAILABLE')
        pred=await asyncio.to_thread(lambda:supa.table('predmeti').select('id').eq('id',mid).eq('user_id',owner).maybe_single().execute())
        if not pred.data:continue
        key=json.dumps([task['id'],task.get('status'),task.get('rok_datum'),task.get('updated_at'),today().isoformat()],separators=(',',':'))
        await emit_durable(EventType.INTERNAL_EXPECTATION_CHECK,owner,mid,{'task_id':task['id']},supa=supa,event_id=str(uuid.uuid5(uuid.NAMESPACE_URL,'s11:'+key)))
        count+=1
    return count
