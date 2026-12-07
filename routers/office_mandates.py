"""Opt-in controls for the one-office synthetic path. No processing trigger."""
import json
import os
import logging
import re
from uuid import UUID,uuid5
from fastapi import APIRouter,Depends,HTTPException,Request,Response
from pydantic import BaseModel,ConfigDict,Field
from supabase import create_client,ClientOptions
from shared.deps import get_current_user
from shared.permissions import PermissionService
from shared.office_instance import runtime_instance,user_metadata_client,OfficeDenied
from shared.office_mandates import OfficeMandates,policy_metadata
from shared.office_queue import OfficeQueue
from typing import Literal

router=APIRouter(prefix='/api/beni/office/mandates',tags=['beni-office'])
sources_router=APIRouter(prefix='/api/beni/office/sources',tags=['beni-office'])
permission=PermissionService.require('multi_agent')
logger=logging.getLogger('vindex.office')


class SourceRef(BaseModel):
    model_config=ConfigDict(extra='forbid')
    source_id:UUID
    matter_id:UUID


class Issue(SourceRef):request_id:UUID
class Revoke(SourceRef):expected_revision:int=Field(ge=1)


class RegisteredSyntheticSource(BaseModel):
    model_config=ConfigDict(extra='forbid')
    source_id:UUID
    event_id:UUID
    actor_id:UUID
    matter_id:UUID
    content_sha256:str=Field(pattern=r'^[0-9a-f]{64}$')
    storage_path:str
    original_filename:str|None=Field(default=None,max_length=180)
    ocr_language:Literal['eng','srp_latn+eng','srp+eng']|None=None
    classification:Literal['SYNTHETIC']
    mime_type:Literal['text/plain','image/png','image/jpeg','application/pdf',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document']='text/plain'


def safe_failure(exc,*,issuing=False):
    code=getattr(exc,'code',None) or getattr(exc,'sqlstate',None)
    safe_code=code if isinstance(code,str) and re.fullmatch(r'[A-Z0-9]{1,12}',code) else 'UNAVAILABLE'
    logger.warning('OFFICE_CONTROL_FAILURE type=%s code=%s',type(exc).__name__,safe_code)
    if code in ('40001','PT409'):return HTTPException(409,detail='OFFICE_REVISION_CONFLICT')
    # The existing partial unique index deliberately keeps one active flag.
    # Expiry does not authorize silent renewal/revocation of that saved row.
    message=getattr(exc,'message',None)
    constraint=getattr(getattr(exc,'diag',None),'constraint_name',None)
    active_conflict=constraint=='beni_processing_one_active' or (isinstance(message,str) and '"beni_processing_one_active"' in message)
    if issuing and code=='23505' and active_conflict:
        return HTTPException(409,detail='OFFICE_ACTIVE_MANDATE_REQUIRES_REVOKE')
    if code=='42501':return HTTPException(404,detail='OFFICE_SOURCE_UNAVAILABLE')
    return HTTPException(503,detail='OFFICE_CONTROL_UNAVAILABLE')


def controller():
    try:instance=runtime_instance()
    except Exception as exc:raise safe_failure(exc) from None
    if instance is None or instance.kind!='control':raise HTTPException(404,detail='OFFICE_SOURCE_UNAVAILABLE')
    return instance


async def actor_context(request,user,instance,matter):
    # The live normal auth dependency already verified this user. Repeat its
    # actual Auth check here: uncertainty/revocation must not use a local JWT
    # fallback on this new control path.
    scheme,_,bearer=request.headers.get('Authorization','').partition(' ')
    if scheme.lower()!='bearer':raise HTTPException(401,detail='OFFICE_AUTH_UNCONFIRMED')
    try:
        verified=instance.client.auth.get_user(bearer)
        if not verified.user or verified.user.id!=user['user_id']:raise ValueError('AUTH_UNCONFIRMED')
        instance.actor_access(user['user_id'],str(matter))
    except OfficeDenied:raise HTTPException(404,detail='OFFICE_SOURCE_UNAVAILABLE') from None
    except Exception as exc:raise safe_failure(exc) from None
    # Use the existing user RLS/entitlement path, with the real user token.
    # No broad metadata grants to the office controller, and no auto-heal.
    client=create_client(os.environ['SUPABASE_URL'],os.environ['SUPABASE_ANON_KEY'],options=ClientOptions(
        headers={'Authorization':'Bearer '+bearer},persist_session=False,auto_refresh_token=False))
    try:
        with user_metadata_client(client):
            if not client.table('profiles').select('id').eq('id',user['user_id']).execute().data:
                raise HTTPException(503,detail='OFFICE_PROFILE_UNCONFIRMED')
            if not client.table('user_credits').select('user_id').eq('user_id',user['user_id']).execute().data:
                raise HTTPException(503,detail='OFFICE_PROFILE_UNCONFIRMED')
            await permission(user=user)
    except HTTPException:raise
    except Exception as exc:raise safe_failure(exc) from None


async def context(request,user,source,matter):
    instance=controller()
    await actor_context(request,user,instance,matter)
    try:
        summary=instance.client.rpc('beni_office_source_control',{'a':{
            'id':str(source),'actor_id':user['user_id'],'matter_id':str(matter)}}).execute().data
    except Exception as exc:raise safe_failure(exc) from None
    if not summary:raise HTTPException(404,detail='OFFICE_SOURCE_UNAVAILABLE')
    return instance,summary


def identity(instance,user,source,request_id):
    return str(uuid5(UUID(instance.instance_id),user['user_id']+'|'+str(source)+'|'+str(request_id)))


def public(row,request_id):
    if not row:raise HTTPException(404,detail='OFFICE_SOURCE_UNAVAILABLE')
    return {k:row[k] for k in ('id','source_id','matter_id','revision','active','expires_at')}|{'request_id':str(request_id)}


@router.post('')
async def issue(body:Issue,request:Request,response:Response,user=Depends(get_current_user)):
    response.headers['Cache-Control']='no-store'
    instance,source=await context(request,user,body.source_id,body.matter_id)
    if source['classification']!='SYNTHETIC' or source['purpose']!='document_preparation':
        raise HTTPException(403,detail='OFFICE_PROCESSING_NOT_ALLOWED')
    try:
        policy=policy_metadata(json.loads(os.environ['VINDEX_BENI_OFFICE_POLICY_JSON']),instance.resource_origin)
        row=OfficeMandates(instance.client).issue(id=identity(instance,user,body.source_id,body.request_id),
            actor_id=user['user_id'],matter_id=str(body.matter_id),source_id=str(body.source_id),
            classification=source['classification'],purpose=source['purpose'],policy=policy)
    except Exception as exc:raise safe_failure(exc,issuing=True) from None
    return public(row,body.request_id)


@router.get('/{request_id}')
async def status(request_id:UUID,source_id:UUID,matter_id:UUID,request:Request,response:Response,user=Depends(get_current_user)):
    response.headers['Cache-Control']='no-store'
    instance,_=await context(request,user,source_id,matter_id)
    try:row=OfficeMandates(instance.client).status(identity(instance,user,source_id,request_id))
    except Exception as exc:raise safe_failure(exc) from None
    return public(row,request_id)


@router.post('/{request_id}/revoke')
async def revoke(request_id:UUID,body:Revoke,request:Request,response:Response,user=Depends(get_current_user)):
    response.headers['Cache-Control']='no-store'
    instance,_=await context(request,user,body.source_id,body.matter_id)
    try:row=OfficeMandates(instance.client).revoke(identity(instance,user,body.source_id,request_id),body.expected_revision)
    except Exception as exc:raise safe_failure(exc) from None
    return public(row,request_id)


@router.post('/{request_id}/prepare')
async def prepare(request_id:UUID,body:Revoke,request:Request,response:Response,user=Depends(get_current_user)):
    response.headers['Cache-Control']='no-store'
    instance,_=await context(request,user,body.source_id,body.matter_id)
    try:
        from shared.office_reply import configured,admit
        recipe=configured(body.source_id)
        if recipe is not None:
            return admit(instance,str(body.source_id),identity(instance,user,body.source_id,request_id),body.expected_revision,user['user_id'],recipe)
        return OfficeQueue(instance).admit(str(body.source_id),identity(instance,user,body.source_id,request_id),body.expected_revision,user['user_id'])
    except Exception as exc:raise safe_failure(exc) from None


@sources_router.post('/{reference_id}/receive')
async def receive(reference_id:UUID,request:Request,response:Response,user=Depends(get_current_user)):
    response.headers['Cache-Control']='no-store'
    instance=controller()
    try:
        manifest=json.loads(os.environ.get('VINDEX_BENI_OFFICE_SYNTHETIC_SOURCES','{}'))
        entry=manifest.get(str(reference_id))
        if entry is None:raise HTTPException(404,detail='OFFICE_SOURCE_UNAVAILABLE')
        source=RegisteredSyntheticSource.model_validate(entry)
    except HTTPException:raise
    except Exception as exc:raise safe_failure(exc) from None
    if str(source.actor_id)!=user['user_id']:raise HTTPException(404,detail='OFFICE_SOURCE_UNAVAILABLE')
    await actor_context(request,user,instance,source.matter_id)
    try:return OfficeQueue(instance).receive(source.model_dump(mode='json',exclude_none=True))
    except Exception as exc:raise safe_failure(exc) from None


@sources_router.get('')
async def configured_results(matter_id:UUID,request:Request,response:Response,user=Depends(get_current_user)):
    """Discovery only in the existing explicitly configured synthetic scope.

    Config supplies references, never authoritative job/result status or text.
    Each row is independently read through the existing rights-checked RPC.
    This is not an all-history/mailbox index or a processing trigger.
    """
    response.headers['Cache-Control']='no-store'
    instance=controller()
    await actor_context(request,user,instance,matter_id)
    try:
        raw=os.environ.get('VINDEX_BENI_OFFICE_SYNTHETIC_SOURCES')
        if not raw:raise ValueError('SOURCE_SCOPE_UNCONFIRMED')
        manifest=json.loads(raw)
        if not isinstance(manifest,dict):raise ValueError('SOURCE_SCOPE_UNCONFIRMED')
        ids=[]
        for entry in manifest.values():
            ref=RegisteredSyntheticSource.model_validate(entry)
            if str(ref.actor_id)==user['user_id'] and ref.matter_id==matter_id and str(ref.source_id) not in ids:ids.append(str(ref.source_id))
        mail_issues={}
        from shared.office_mailbox import enabled as mailbox_enabled, OfficeMailboxes
        if mailbox_enabled():
            mail_rows=await OfficeMailboxes(instance).acall('sources',{'actor_id':user['user_id'],'matter_id':str(matter_id)})
            for mail in mail_rows:
                sid=str(UUID(mail['source_id']))
                if sid not in ids:ids.append(sid)
                mail_issues[sid]=mail.get('last_issue')
        results=[]
        for source_id in ids[:50]:
            args={'id':source_id,'actor_id':user['user_id'],'matter_id':str(matter_id)}
            summary=instance.client.rpc('beni_office_source_control',{'a':args}).execute().data
            if summary is None:continue
            if summary.get('classification')!='SYNTHETIC' or summary.get('purpose')!='document_preparation':
                raise OfficeDenied('OFFICE_SOURCE_SCOPE_CHANGED')
            row=instance.client.rpc('beni_office_user_result',{'a':args}).execute().data
            if row is not None:
                from shared.office_reply import public_status
                reply=public_status(instance,user['user_id'],source_id)
                if reply is not None:row['reply']=reply
                if source_id in mail_issues:row['mailbox_issue']=mail_issues[source_id]
                results.append(row)
        return {'results':results,'scope':'configured_synthetic_sources','truncated':len(ids)>50}
    except Exception as exc:raise safe_failure(exc) from None


@sources_router.get('/{source_id}/result')
async def result(source_id:UUID,matter_id:UUID,request:Request,response:Response,user=Depends(get_current_user)):
    response.headers['Cache-Control']='no-store'
    instance,_=await context(request,user,source_id,matter_id)
    try:
        row=instance.client.rpc('beni_office_user_result',{'a':{
            'id':str(source_id),'actor_id':user['user_id'],'matter_id':str(matter_id)}}).execute().data
    except Exception as exc:raise safe_failure(exc) from None
    if not row:raise HTTPException(404,detail='OFFICE_SOURCE_UNAVAILABLE')
    from shared.office_reply import public_status
    try:
        reply=public_status(instance,user['user_id'],str(source_id))
        if reply is not None:row['reply']=reply
    except Exception as exc:raise safe_failure(exc) from None
    return row


def install_routes(app):
    if os.getenv('VINDEX_BENI_OFFICE_ENABLED')=='1':
        runtime_instance()  # fail startup on missing/broad/mismatched identity
        app.include_router(router)
        app.include_router(sources_router)
        from routers.office_mailboxes import install as install_mailboxes
        install_mailboxes(app)
        from routers.office_notices import install as install_notices
        install_notices(app)
    elif os.environ.get('VINDEX_BENI_OFFICE_READ_ORIGIN'):
        from shared.office_read_proxy import router as read_router, configured_origin
        configured_origin()  # reject invalid private configuration at startup
        app.include_router(read_router)
        from shared.office_notice_proxy import install as install_notice_proxy
        install_notice_proxy(app)
