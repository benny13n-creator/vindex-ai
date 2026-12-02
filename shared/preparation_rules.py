"""Confirmed preparation instructions in existing office settings; no access grant.

S08 style and S14 per-event intent remain separate. This module never approves an
output or sends a message. The only configured reviewer is the existing office
administrator acting on their own verified matters.
"""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from uuid import UUID

PURPOSES={'odgovor_klijentu','pregled_nalaza','pregled_sudskog_poziva'}
LABELS={'odgovor_klijentu':'Nacrt odgovora klijentu i pitanja','pregled_nalaza':'Pregled nalaza i pitanja','pregled_sudskog_poziva':'Pregled obaveza, datuma i pitanja'}

class Instruction(BaseModel):
    model_config=ConfigDict(extra='forbid')
    purpose: Literal['odgovor_klijentu','pregled_nalaza','pregled_sudskog_poziva']
    task: str = Field(min_length=3,max_length=2000)
    matter_ids: list[UUID] = Field(min_length=1,max_length=20)
    triggers: list[Literal['manual','email']] = Field(min_length=1,max_length=2)
    expert_action: Literal['pregled','primedbe'] = 'pregled'
    source_scope: Literal['CURRENT_MATTER_REVIEWED'] = 'CURRENT_MATTER_REVIEWED'
    stop: Literal['S14_MISSING_INPUT_OR_CHANGED_CONTEXT'] = 'S14_MISSING_INPUT_OR_CHANGED_CONTEXT'

    @field_validator('task')
    @classmethod
    def task_text(cls,value):
        if len(value.strip())<3:raise ValueError('Unesite konkretan dozvoljeni zadatak.')
        return value.strip()
    @model_validator(mode='after')
    def bounded(self):
        if len(set(self.matter_ids))!=len(self.matter_ids) or len(set(self.triggers))!=len(self.triggers):
            raise ValueError('Opseg i ulazi se ne ponavljaju.')
        if self.expert_action!='pregled' and self.purpose!='pregled_nalaza':
            raise ValueError('Primedbe pripadaju samo postojećem ekspert paketu.')
        return self

def summary(rule):
    c=rule['instruction']
    return {'preparation':LABELS[c['purpose']], 'task':c['task'],
            'triggers':c['triggers'],'matter_ids':c['matter_ids'],
            'sources':'Samo pregledani dozvoljeni izvori potvrđenog predmeta.',
            'stop':'Nedostajući podatak ili promenjen kontekst: sačuvana dopuna/pregled.',
            'reviewer':rule['reviewer_id'],
            'limit':'Nacrt za pregled; bez slanja, kalendarskog upisa ili pravnog odobrenja.',
            'expert_action':c['expert_action']}

# Existing office JSON configuration; preserve unrelated members and use CAS on
# the entire JSONB value (not a process-local lock or a second persistence store).
import asyncio, copy, hashlib, json, uuid
from datetime import datetime, timezone
from fastapi import HTTPException
from contextvars import ContextVar
active_rule=ContextVar('vindex_preparation_rule',default=None)

def output_detail(value):
    ref=active_rule.get()
    return {**value,**({'preparation_rule':copy.deepcopy(ref)} if ref else {})}

async def assert_current(supa,uid,reference=None):
    ref=reference if reference is not None else active_rule.get()
    if not ref:return
    _,_,bank=await read_bank(supa,uid)
    r=next((r for r in bank['items'] if r['id']==ref['id']),None)
    if not r or r['state']!='ACTIVE' or r.get('confirmed_by')!=uid or (r['version'],r['sha256'])!=(ref['version'],ref['sha256']):
        raise HTTPException(409,'Uputstvo je promenjeno ili pauzirano; potreban je pregled sačuvanog posla.')

async def pause(supa,uid,rid,body):
    row,settings,bank=await read_bank(supa,uid);rule=exact(bank,rid,body)
    if rule['state']!='ACTIVE':raise HTTPException(409,'Uputstvo nije aktivno.')
    rule.update(state='PAUSED',paused_at=stamp())
    return await write_bank(supa,row,settings,bank,body.expected_revision)

def stamp():return datetime.now(timezone.utc).isoformat()
def fingerprint(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
async def read_bank(supa,uid):
    from routers.kancelarija import _require_firma_admin
    row=await asyncio.to_thread(_require_firma_admin,supa,uid)
    raw=row.get('settings')
    if raw is not None and not isinstance(raw,dict):raise HTTPException(503,'Postavke kancelarije nisu čitljive.')
    settings=copy.deepcopy(raw or {})
    bank=copy.deepcopy(settings.get('preparation_rules',{'revision':0,'items':[]}))
    if not isinstance(bank,dict) or not isinstance(bank.get('revision'),int) or not isinstance(bank.get('items'),list):
        raise HTTPException(503,'Uputstva trenutno nisu pouzdano čitljiva.')
    return row,settings,bank

async def write_bank(supa,row,settings,bank,expected):
    if bank['revision']!=expected:raise HTTPException(409,'Uputstva su promenjena; otvorite sačuvano stanje.')
    bank=copy.deepcopy(bank);bank['revision']+=1
    fresh={**settings,'preparation_rules':bank}
    q=supa.table('kancelarije').update({'settings':fresh}).eq('id',row['id']).eq('admin_uid',row['admin_uid'])
    q=q.is_('settings','null') if row.get('settings') is None else q.eq('settings',json.dumps(settings,ensure_ascii=False))
    try:result=await asyncio.to_thread(lambda:q.execute())
    except Exception:raise HTTPException(503,'Čuvanje uputstva nije potvrđeno. Otvorite ponovo sačuvano stanje.') from None
    if not result.data:raise HTTPException(409,'Postavke su promenjene; ništa nije prepisano.')
    return public_bank(bank)

def public_bank(bank):
    return {**bank,'can_manage':True,'items':[{**r,'summary':summary(r)} for r in bank['items']]}

class Proposal(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0)
    instruction: Instruction

async def propose(supa,uid,body):
    from routers.multi_agent import _zahtevaj_predmet
    row,settings,bank=await read_bank(supa,uid)
    for mid in body.instruction.matter_ids:await _zahtevaj_predmet(supa,uid,str(mid))
    inst=body.instruction.model_dump(mode='json')
    rule={'id':str(uuid.uuid4()),'version':1,'instruction':inst,'state':'DRAFT','reviewer_id':uid,'confirmed_by':None,'confirmed_at':None,'created_at':stamp()}
    rule['sha256']=fingerprint({'instruction':inst,'reviewer_id':uid,'version':1})
    bank['items'].append(rule)
    return await write_bank(supa,row,settings,bank,body.expected_revision)

class Version(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0)
    version: int = Field(ge=1)
    sha256: str = Field(pattern=r'^[0-9a-f]{64}$')

class Edit(Version):
    instruction: Instruction

async def revise(supa,uid,rid,body):
    from routers.multi_agent import _zahtevaj_predmet
    row,settings,bank=await read_bank(supa,uid);old=exact(bank,rid,body)
    if old['state']=='SUPERSEDED':raise HTTPException(409,'Otvorite noviju verziju uputstva.')
    for mid in body.instruction.matter_ids:await _zahtevaj_predmet(supa,uid,str(mid))
    inst=body.instruction.model_dump(mode='json')
    old['state']='SUPERSEDED'
    new={'id':str(uuid.uuid4()),'lineage_id':old.get('lineage_id',old['id']),'version':old['version']+1,'instruction':inst,'state':'DRAFT','reviewer_id':uid,'confirmed_by':None,'confirmed_at':None,'created_at':stamp()}
    new['sha256']=fingerprint({'instruction':inst,'reviewer_id':uid,'version':new['version']})
    bank['items'].append(new)
    return await write_bank(supa,row,settings,bank,body.expected_revision)

def exact(bank,rid,body):
    rule=next((r for r in bank['items'] if r['id']==rid),None)
    if not rule:raise HTTPException(404,'Uputstvo nije pronađeno.')
    if (rule['version'],rule['sha256'])!=(body.version,body.sha256) or bank['revision']!=body.expected_revision:
        raise HTTPException(409,'Potvrdite tačno prikazanu važeću verziju uputstva.')
    return rule

async def confirm(supa,uid,rid,body):
    from routers.multi_agent import _zahtevaj_predmet
    row,settings,bank=await read_bank(supa,uid);rule=exact(bank,rid,body)
    if rule['state'] not in ('DRAFT','PAUSED'):raise HTTPException(409,'Uputstvo ne čeka potvrdu.')
    Instruction.model_validate(rule['instruction'])
    for mid in rule['instruction']['matter_ids']:await _zahtevaj_predmet(supa,uid,mid)
    rule.update(state='ACTIVE',confirmed_by=uid,confirmed_at=stamp())
    rule.setdefault('confirmations',[]).append({'by':uid,'at':rule['confirmed_at'],'sha256':rule['sha256']})
    return await write_bank(supa,row,settings,bank,body.expected_revision)

def stopped(reason):
    return {'preparation_rule':{'state':'NEEDS_REVIEW','reason':reason},'sent':False,'approved':False}

async def record_linkage(supa,uid,jid,result):
    """Keep the actual finalize relationship in the existing append-only intake
    journal. Content deduplication need not rewrite source_intake_job_id.
    Only the server's finalize result supplies these references, never input text.
    This contains identifiers only; missing evidence does not prove a relationship.
    """
    refs=sorted({d['predmet_dokument_id'] for d in result.get('dokumenti',[]) if d.get('povezan') and d.get('predmet_dokument_id')})
    if not refs:return
    try:
        await asyncio.to_thread(lambda:supa.table('intake_audit_log').insert({'intake_job_id':jid,'event_type':'preparation_source_linkage','actor':'system','after':{'actor_id':uid,'matter_id':result['predmet_id'],'document_ids':refs}}).execute())
    except Exception:
        # Preserve the successful original upload. The resolver will require the
        # absent relationship and return review, not invent a reference.
        return

async def dispatch(req,request,user,supa,background_tasks):
    """Select once from current office settings for a verified existing intake.
    Event identity comes from actual intake jobs; no approved flag from an input.
    Missing semantic inputs remain the existing S14 questions.
    """
    from routers import multi_agent as ma
    from shared import task_continuation as continuation
    uid=user['user_id']
    if req.task.strip():return stopped('EXPLICIT_TASK_USE_EXISTING_MANUAL_PATH')
    if not req.predmet_id:return stopped('MATTER_REQUIRED')
    await ma._zahtevaj_predmet(supa,uid,req.predmet_id)
    jobs=[];documents=[]
    for jid in sorted(set(str(x) for x in req.prijem_jobovi)):
        jr=await asyncio.to_thread(lambda:supa.table('intake_jobs').select('*').eq('id',jid).eq('uploaded_by',uid).maybe_single().execute())
        if not jr.data or jr.data.get('status')!='completed' or not jr.data.get('assimilation_complete') or jr.data.get('predmet_id')!=req.predmet_id:
            raise HTTPException(409,'Prijem nije završen za ovu pripremu.')
        linked=await asyncio.to_thread(lambda:supa.table('predmet_dokumenti').select('id,predmet_id').eq('source_intake_job_id',jid).eq('user_id',uid).execute())
        linked_rows=linked.data or []
        if not linked_rows:
            journal=await asyncio.to_thread(lambda:supa.table('intake_audit_log').select('after').eq('intake_job_id',jid).eq('event_type','preparation_source_linkage').execute())
            sets={tuple(sorted(a['after']['document_ids'])) for a in journal.data or [] if isinstance(a.get('after'),dict) and a['after'].get('actor_id')==uid and a['after'].get('matter_id')==req.predmet_id and a['after'].get('document_ids')}
            if len(sets)==1:
                refs=list(next(iter(sets)))
                rr=await asyncio.to_thread(lambda:supa.table('predmet_dokumenti').select('id,predmet_id').in_('id',refs).eq('user_id',uid).eq('predmet_id',req.predmet_id).execute())
                if {str(d['id']) for d in rr.data or []}==set(refs):linked_rows=rr.data
        if not linked_rows or any(d.get('predmet_id')!=req.predmet_id for d in linked_rows):
            raise HTTPException(409,'Nedostaje potvrđena veza izvora i predmeta.')
        jobs.append(jr.data);documents.extend(str(d['id']) for d in linked_rows)
    event=fingerprint({'user':uid,'matter':req.predmet_id,'jobs':[j['id'] for j in jobs]})
    sid=str(uuid.uuid5(uuid.NAMESPACE_URL,uid+':s14:s15:'+event))
    prior=await asyncio.to_thread(lambda:supa.table('staging_memory').select('*').eq('id',sid).eq('user_id',uid).maybe_single().execute())
    if prior.data:return continuation.public(prior.data)
    try:_,_,bank=await read_bank(supa,uid)
    except HTTPException as exc:
        if exc.status_code==403:return stopped('NO_APPLICABLE_ACTIVE_INSTRUCTION')
        raise
    triggers={'email' if j.get('source')=='email' else 'manual' for j in jobs}
    candidates=[]
    for r in bank['items']:
        c=r['instruction']
        if r['state']!='ACTIVE' or r.get('confirmed_by')!=uid or req.predmet_id not in c['matter_ids'] or not triggers<=set(c['triggers']):continue
        try:
            confirmed=datetime.fromisoformat(r['confirmed_at'])
            if any(datetime.fromisoformat(j['created_at'].replace('Z','+00:00'))<confirmed for j in jobs):continue
        except (ValueError,KeyError,TypeError):continue
        candidates.append(r)
    if not candidates:return stopped('NO_APPLICABLE_ACTIVE_INSTRUCTION')
    if len(candidates)!=1:return stopped('MULTIPLE_INSTRUCTIONS_REQUIRE_CHOICE')
    from shared.permissions import PermissionService
    user=await PermissionService.require('multi_agent')(user=user)
    r=candidates[0];c=r['instruction']
    reference={'id':r['id'],'version':r['version'],'sha256':r['sha256'],'reviewer_id':uid,'event_id':event,'job_ids':[j['id'] for j in jobs],'source_ids':documents}
    selected=ma.AgentReq(agent='drafting',task=c['task'],namena=c['purpose'],predmet_id=req.predmet_id,sacuvaj_pripremu=True,radnja_nalaza=c['expert_action'],office_profile_id=req.office_profile_id,profil_stila_odgovora_id=req.profil_stila_odgovora_id,poruka_klijenta=req.poruka_klijenta if c['purpose']=='odgovor_klijentu' else None)
    # Derive a stable per-delivery key without changing the caller's real request.
    from starlette.requests import Request
    scope=dict(request.scope);scope['headers']=[(k,v) for k,v in scope.get('headers',[]) if k.lower()!=b'idempotency-key']+[(b'idempotency-key',('s15:'+event).encode())]
    return await continuation.handle(selected,Request(scope),user,supa,background_tasks,rule_reference=reference)
