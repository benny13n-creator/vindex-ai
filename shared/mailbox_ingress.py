"""Bounded mailbox -> existing Smart Intake bridge, explicitly off by default.

Only an exact, expiring, server-configured SYNTHETIC occurrence admission may
fetch a body. No sender/subject case matching, whole Inbox scan, new queue,
provider write, automatic legal approval or implicit legacy processing policy.
The durable intake link is published BEFORE the existing upload can enqueue.
"""
from __future__ import annotations
import asyncio
import base64
import hashlib
import io
import json
import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from functools import wraps
from pathlib import PurePosixPath
from starlette.requests import Request
from starlette.datastructures import UploadFile, Headers
from shared.mailbox_security import MailboxSecurityError, TokenContext
from shared.mailbox_readers import GmailReader, GraphReader
from shared.mailbox_runtime import enabled, load_runtime

_NS = uuid.UUID('05236d2d-1933-40f5-87d0-f45ff11cb16c')
_FIELDS = {'user_id','connection_id','selection_id','occurrence_id','raw_sha256','matter_id','expires_at','classification','processor_destinations','use_preparation_rules'}

def _sha(raw):return hashlib.sha256(raw).hexdigest()

def admissions():
    """Nonsecret references only. Unknown policy is a body-read denial."""
    if not enabled() or os.getenv('VINDEX_MAILBOX_POLL_ENABLED','')!='1':return []
    try:
        raw=os.getenv('VINDEX_MAILBOX_SYNTHETIC_ADMISSIONS','')
        if len(raw.encode('utf-8'))>65536:raise ValueError()
        pairs=lambda values: _unique(values)
        values=json.loads(raw,object_pairs_hook=pairs)
        if not isinstance(values,list) or not 1<=len(values)<=20:raise ValueError()
        checked=[];seen=set()
        for value in values:
            if type(value) is not dict or set(value)!=_FIELDS or value['classification']!='SYNTHETIC' or type(value['use_preparation_rules']) is not bool:raise ValueError()
            for k in ('user_id','connection_id','matter_id'):
                if str(uuid.UUID(value[k]))!=value[k]:raise ValueError()
            for k in ('selection_id','occurrence_id'):
                if not isinstance(value[k],str) or not 1<=len(value[k])<=512 or any(ord(c)<33 for c in value[k]):raise ValueError()
            if len(value['raw_sha256'])!=64 or any(c not in '0123456789abcdef' for c in value['raw_sha256']):raise ValueError()
            expiry=datetime.fromisoformat(value['expires_at'].replace('Z','+00:00'))
            if expiry.tzinfo is None or expiry<=datetime.now(timezone.utc):raise ValueError()
            targets=value['processor_destinations']
            if not isinstance(targets,list) or not targets or len(targets)>8 or any(type(t) is not list or len(t)!=2 or any(not isinstance(s,str) or not s for s in t) for t in targets):raise ValueError()
            identity=(value['connection_id'],value['occurrence_id'])
            if identity in seen:raise ValueError()
            seen.add(identity);checked.append(value)
        return checked
    except Exception:raise MailboxSecurityError('MAILBOX_PROCESSING_POLICY_UNCONFIRMED') from None

def _unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError()
        result[key]=value
    return result

def admission_hash(value):return _sha(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode())

def find_admission(uid,cid,occurrence,selection):
    found=[g for g in admissions() if (g['user_id'],g['connection_id'],g['occurrence_id'],g['selection_id'])==(uid,cid,occurrence,selection)]
    if len(found)!=1:raise MailboxSecurityError('MAILBOX_REVIEW_REQUIRED')
    return found[0]

def grant_for_link(link):
    grant=find_admission(link['user_id'],link['connection_id'],link['occurrence_id'],link['selection_id'])
    if grant['matter_id']!=link['matter_id'] or admission_hash(grant)!=link['admission_sha256']:
        raise MailboxSecurityError('MAILBOX_PROCESSING_POLICY_UNCONFIRMED')
    return grant

async def worker_actor(supa,uid,*,require_confirmed_email=False):
    """Existing current identity/feature contract; no persisted user bearer."""
    from shared.permissions import PermissionService
    try:
        async with asyncio.timeout(5):
            result=await asyncio.to_thread(supa.auth.admin.get_user_by_id,uid)
            account=result.user
            if str(account.id)!=uid:raise ValueError()
            if require_confirmed_email and (not getattr(account,'email_confirmed_at',None) or getattr(account,'deleted_at',None)):
                raise ValueError()
            banned=getattr(account,'banned_until',None)
            if banned and datetime.fromisoformat(str(banned).replace('Z','+00:00'))>datetime.now(timezone.utc):raise ValueError()
            user={'user_id':uid,'email':getattr(account,'email','') or ''}
            verified=await PermissionService.require('multi_agent')(user=user)
            if verified.get('user_id')!=uid:raise ValueError()
            return user
    except Exception:raise MailboxSecurityError('MAILBOX_ACCESS_UNCONFIRMED') from None

def processor_gate(operation):
    """NEW marked mailbox scope only; passive context is not a transport gate.

    Match the existing direct SDK's server-side destination configuration.
    The existing P candidate accepts only exact approved loopback/local targets,
    so the production cloud defaults fail before dispatch. No global policy or
    legacy intake behavior is changed.
    """
    from shared.ai_provenance import require_processor
    if operation=='ocr':target='local:tesseract'
    elif operation in ('model','embedding'):target=os.getenv('OPENAI_BASE_URL','https://api.openai.com/v1').rstrip('/')
    elif operation=='vector':target=os.getenv('PINECONE_HOST','').rstrip('/')
    else:raise MailboxSecurityError('MAILBOX_PROCESSING_POLICY_UNCONFIRMED')
    require_processor(operation,target)
    return True

def durable_mailbox_job(method):
    """Only new server-marked jobs; old intake paths execute unchanged."""
    @wraps(method)
    async def run(self,job,*args,**kwargs):
        key=job.get('idempotency_key','')
        if not isinstance(key,str) or ':mailbox:v1:' not in key:
            return await method(self,job,*args,**kwargs)
        from shared.deps import _get_supa
        from shared.email_ingress_context import email_authorization
        from shared.ai_provenance import ProcessingPolicy,processing_context,scoped_request_context,bind_processing_scope
        uid=job.get('uploaded_by');supa=_get_supa();runtime=load_runtime(supa)
        await worker_actor(supa,uid)
        link=await asyncio.to_thread(runtime.repository.authorize_intake_sync,uid,job['id'])
        grant=grant_for_link(link)
        def current():
            try:
                latest=runtime.repository.authorize_intake_sync(uid,job['id'])
                return latest==link and grant_for_link(latest)==grant
            except Exception:return False
        async def actor_current():
            try:
                await worker_actor(supa,uid)
                return await asyncio.to_thread(current)
            except Exception:return False
        # Reuse P's existing explicit synthetic processor boundary. It accepts
        # only approved loopback/local destinations; no cloud model grant here.
        from shared.kancelarija_utils import get_kancelarija_id
        tenant=await get_kancelarija_id(supa,uid) or 'user_'+uid
        with scoped_request_context(user_id=uid), email_authorization(current,actor_current,processor_gate), processing_context(ProcessingPolicy(
                uid,tenant,'intake:'+job['id'],frozenset(tuple(t) for t in grant['processor_destinations']),current,admission_hash(grant))):
            bind_processing_scope(uid,tenant,'intake:'+job['id'])
            return await method(self,job,*args,**kwargs)
    return run

def normalize(raw):
    """The S07 normalized MIME contract, without its test-only SQLite store."""
    try:
        if not isinstance(raw,bytes) or not 1<=len(raw)<=10*1024*1024:raise ValueError()
        message=BytesParser(policy=policy.default).parsebytes(raw)
        if not message.is_multipart() or message.defects:raise ValueError()
        files=[];body=''
        from routers.smart_intake import _ALLOWED_UPLOAD_SUFFIXES,_POTPIS_SADRZAJA,_MAX_UPLOAD_BYTES
        for part in message.walk():
            if part.defects:raise ValueError()
            if part.is_multipart():continue
            if str(part.get('Content-Transfer-Encoding','')).strip().lower()=='base64':
                encoded=part.get_payload().encode('ascii')
                # MIME permits folding whitespace. Remove only that whitespace;
                # reject corrupt symbols/padding rather than repair the source.
                encoded=encoded.translate(None,b' \t\r\n')
                payload=base64.b64decode(encoded,validate=True)
            else:payload=part.get_payload(decode=True) or b''
            name=part.get_filename()
            # Other decoders may record defects only during payload access.
            if part.defects:raise ValueError()
            if name:files.append((name,payload,part.get_content_type()))
            elif part.get_content_type()=='text/plain':body+=payload.decode(part.get_content_charset() or 'utf-8',errors='strict')
        if not 1<=len(files)<=20 or not body.strip() or len(body)>10000:raise ValueError()
        for name,blob,mime in files:
            suffix=PurePosixPath(name).suffix.lower()
            if len(name)>255 or PurePosixPath(name.replace('\\','/')).name!=name or not blob or len(blob)>_MAX_UPLOAD_BYTES or suffix not in _ALLOWED_UPLOAD_SUFFIXES:raise ValueError()
            if suffix in _POTPIS_SADRZAJA and not _POTPIS_SADRZAJA[suffix](blob):raise ValueError()
        return files
    except Exception:raise MailboxSecurityError('MAILBOX_INPUT_REVIEW_REQUIRED') from None

def receipt_id(cid,occurrence,index):
    # Existing upload requires UUIDv4 shape. Identity is nevertheless stable
    # across restart/lost responses and namespaces each separate delivery.
    value=uuid.uuid5(_NS,cid+'\0'+occurrence+'\0'+str(index))
    return str(uuid.UUID(bytes=value.bytes,version=4))

class IntakeBridge:
    def __init__(self,supa):self.supa=supa

    async def user(self,uid):return await worker_actor(self.supa,uid)

    async def matter(self,user,matter_id):
        # Same owner-bound existing-matter contract as Smart Intake finalize;
        # no delegate qualification or new permission semantics are inferred.
        try:
            async with asyncio.timeout(5):
                result=await asyncio.to_thread(lambda:self.supa.table('predmeti').select('id').eq('id',matter_id).eq('user_id',user['user_id']).maybe_single().execute())
            return type(result.data) is dict and result.data.get('id')==matter_id
        except Exception:raise MailboxSecurityError('MAILBOX_ACCESS_UNCONFIRMED') from None

    async def upload(self,user,files,receipts):
        from routers.smart_intake import upload_intake_documents
        from shared.email_ingress_context import mailbox_receipts
        request=Request({'type':'http','method':'POST','path':'/api/smart-intake/documents','headers':[], 'client':('127.0.0.1',1)})
        uploads=[UploadFile(io.BytesIO(raw),filename=name,headers=Headers({'content-type':mime})) for name,raw,mime in files]
        try:
            with mailbox_receipts(user['user_id'],receipts):
                return await upload_intake_documents(request=request,files=uploads,user=user,receipt_ids=receipts)
        finally:
            for upload in uploads:await upload.close()

    async def job(self,uid,jid):
        result=await asyncio.to_thread(lambda:self.supa.table('intake_jobs').select('id,status,predmet_id').eq('id',jid).eq('uploaded_by',uid).maybe_single().execute())
        if not isinstance(result.data,dict):raise MailboxSecurityError('MAILBOX_INTAKE_OUTCOME_UNCONFIRMED')
        return result.data

    async def finalize(self,user,jid,grant):
        from routers.smart_intake import finalize_intake_job,FinalizeReq
        from fastapi import BackgroundTasks
        request=Request({'type':'http','method':'POST','path':'/api/smart-intake/jobs/'+jid+'/finalize','headers':[], 'client':('127.0.0.1',1)})
        background=BackgroundTasks()
        from shared.mailbox_repository import MailboxRepository
        from shared.email_ingress_context import email_authorization
        from shared.ai_provenance import ProcessingPolicy,processing_context,scoped_request_context,bind_processing_scope
        from shared.kancelarija_utils import get_kancelarija_id
        repo=MailboxRepository(self.supa);uid=user['user_id']
        def current():
            try:return grant_for_link(repo.authorize_intake_sync(uid,jid))==grant
            except Exception:return False
        if not current():raise MailboxSecurityError('MAILBOX_ACCESS_UNCONFIRMED')
        tenant=await get_kancelarija_id(self.supa,uid) or 'user_'+uid
        with scoped_request_context(user_id=uid),email_authorization(current,processor_check=processor_gate),processing_context(ProcessingPolicy(
                uid,tenant,'matter:'+grant['matter_id'],frozenset(tuple(t) for t in grant['processor_destinations']),current,admission_hash(grant))):
            bind_processing_scope(uid,tenant,'matter:'+grant['matter_id'])
            # Existing finalize/preparation may reach each of these external
            # boundaries. Deny first, without relying on a passive context or
            # on a missing/invalid provider configuration to fail by accident.
            for operation in ('model','embedding','vector'):processor_gate(operation)
            result=await finalize_intake_job(jid,request,FinalizeReq(predmet_id=grant['matter_id'],use_preparation_rules=grant['use_preparation_rules']),user=user,background_tasks=background)
            if not result.get('ok') or result.get('predmet_id')!=grant['matter_id']:raise MailboxSecurityError('MAILBOX_LINKING_REVIEW_REQUIRED')
            await background()
        return result

class MailboxPoller:
    """One bounded page per explicit connection, existing DB lease/cursor."""
    def __init__(self,runtime,bridge,authorize=None,transport=None):
        self.runtime,self.repo,self.bridge,self.transport=runtime,runtime.repository,bridge,transport

    async def tick(self,uid,cid):
        await self.bridge.user(uid)
        row=await self.repo.get_connection(uid,cid)
        if not row or row['state']!='ACTIVE':raise MailboxSecurityError('MAILBOX_CONNECTION_UNAVAILABLE')
        # Refresh is explicit one-attempt orchestration; never use an expired
        # access token or reuse a refresh after an ambiguous write outcome.
        if datetime.fromisoformat(row['token_expires_at'].replace('Z','+00:00'))<=datetime.now(timezone.utc):
            raise MailboxSecurityError('MAILBOX_REFRESH_REQUIRED')
        lease=str(uuid.uuid4());row=await self.repo.claim(uid,cid,row['version'],lease);version=row['version']
        try:
            tokens=json.loads(self.runtime.cipher.decrypt(row['credential_envelope'],TokenContext(uid,cid,row['provider'],'credentials')))
            reader=(GmailReader if row['provider']=='gmail' else GraphReader)(tokens['access_token'],row['granted_scopes'],enabled=True,transport=self.transport)
            cursor=row['cursor'];selection=row['selection']['id']
            if row['provider']=='gmail':
                page=await reader.history_page(cursor['history_id'],selection,cursor.get('page_token'))
                occurrences=sorted({entry['message']['id'] for event in page['history'] for entry in event.get('messagesAdded',[]) if selection in entry['message'].get('labelIds',[])})
                next_cursor={**cursor,'history_id':cursor['history_id'] if page['nextPageToken'] else page['historyId'],'page_token':page['nextPageToken']}
            else:
                since=datetime.fromisoformat(cursor['since'].replace('Z','+00:00'))
                page=await reader.delta_page(selection,cursor.get('delta_link'),since=since)
                occurrences=[item['id'] for item in page['value'] if '@removed' not in item]
                next_cursor={'since':cursor['since'],'delta_link':page['@odata.nextLink'] or page['@odata.deltaLink']}
            if len(occurrences)>20:raise MailboxSecurityError('MAILBOX_PAGE_REVIEW_REQUIRED')
            receipts=[]
            for occurrence in occurrences:
                grant=find_admission(uid,cid,occurrence,selection)
                checked_user=await self.bridge.user(uid)
                if await self.bridge.matter(checked_user,grant['matter_id']) is not True:
                    raise MailboxSecurityError('MAILBOX_ACCESS_UNCONFIRMED')
                current=await self.repo.get_connection(uid,cid)
                if not current or current['state']!='ACTIVE' or current['version']!=version:raise MailboxSecurityError('MAILBOX_ACCESS_UNCONFIRMED')
                if find_admission(uid,cid,occurrence,selection)!=grant:raise MailboxSecurityError('MAILBOX_PROCESSING_POLICY_UNCONFIRMED')
                raw=await (reader.raw_message(occurrence) if row['provider']=='gmail' else reader.raw_message(selection,occurrence))
                if _sha(raw)!=grant['raw_sha256']:raise MailboxSecurityError('MAILBOX_INPUT_REVISION_CHANGED')
                files=normalize(raw);ids=[receipt_id(cid,occurrence,i) for i in range(len(files))]
                links=[{'receipt_id':rid,'matter_id':grant['matter_id'],'occurrence_id':occurrence,'content_sha256':_sha(files[i][1]),'admission_sha256':admission_hash(grant),'expires_at':grant['expires_at']} for i,rid in enumerate(ids)]
                row=await self.repo.register_intake_links(uid,cid,version,lease,links);version=row['version']
                for link in links:await self.repo.authorize_receipt(uid,link['receipt_id'],link['content_sha256'])
                if find_admission(uid,cid,occurrence,selection)!=grant:raise MailboxSecurityError('MAILBOX_PROCESSING_POLICY_UNCONFIRMED')
                user=await self.bridge.user(uid)
                result=await self.bridge.upload(user,files,ids)
                results=result.get('rezultati',[])
                if len(results)!=len(files) or any(r.get('ok') is not True or r.get('receipt_id')!=ids[i] for i,r in enumerate(results)):raise MailboxSecurityError('MAILBOX_INTAKE_OUTCOME_UNCONFIRMED')
                for value in results:
                    # Existing durable job is the receipt, not an expected card.
                    job=await self.bridge.job(uid,value['job_id'])
                    if job['status']!='completed':return {'status':'NEEDS_REVIEW' if job['status'] in ('awaiting_review','failed') else 'INTAKE_PENDING','checkpointed':False}
                    link=await asyncio.to_thread(self.repo.authorize_intake_sync,uid,value['job_id'])
                    if grant_for_link(link)!=grant:raise MailboxSecurityError('MAILBOX_ACCESS_UNCONFIRMED')
                    await self.bridge.finalize(await self.bridge.user(uid),value['job_id'],grant)
                receipts.append({'occurrence_id':occurrence,'fingerprint':_sha(raw)})
            await self.bridge.user(uid)
            next_cursor['last_successful_check']=datetime.now(timezone.utc).isoformat()
            row=await self.repo.commit_page(uid,cid,version,lease,cursor,next_cursor,receipts);version=row['version']
            return {'status':'CHECKPOINTED','checkpointed':True,'occurrences':len(receipts)}
        finally:
            try:await self.repo.release(uid,cid,version,lease)
            except Exception:pass # Unknown write remains unknown; lease expires.

_task=None
_stop=None

def install_lifecycle(app):
    """Existing FastAPI lifecycle; no new process, scheduler or service."""
    @app.on_event('startup')
    async def start():
        global _task,_stop
        if not enabled() or os.getenv('VINDEX_MAILBOX_POLL_ENABLED','')!='1':return
        # Validate fixed policy before scheduling; no API calls at import/start.
        admissions();_stop=asyncio.Event()
        async def loop():
            from shared.deps import _get_supa
            while not _stop.is_set():
                targets=sorted({(g['user_id'],g['connection_id']) for g in admissions()})
                for uid,cid in targets:
                    try:
                        supa=_get_supa();await MailboxPoller(load_runtime(supa),IntakeBridge(supa)).tick(uid,cid)
                    except Exception:
                        # Safe fixed metadata only; never body/token/raw errors.
                        import logging
                        logging.getLogger(__name__).warning('Mailbox tick incomplete; freshness UNKNOWN; checkpoint not asserted.')
                try:await asyncio.wait_for(_stop.wait(),timeout=60)
                except asyncio.TimeoutError:pass
        _task=asyncio.create_task(loop())
    @app.on_event('shutdown')
    async def stop():
        global _task
        if _stop is not None:_stop.set()
        if _task is not None:
            try:await asyncio.wait_for(_task,30)
            except asyncio.TimeoutError:_task.cancel()
            _task=None
