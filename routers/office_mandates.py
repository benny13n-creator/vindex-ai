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
from shared.office_instance import runtime_instance,user_metadata_client
from shared.office_mandates import OfficeMandates,policy_metadata

router=APIRouter(prefix='/api/beni/office/mandates',tags=['beni-office'])
permission=PermissionService.require('multi_agent')
logger=logging.getLogger('vindex.office')


class SourceRef(BaseModel):
    model_config=ConfigDict(extra='forbid')
    source_id:UUID
    matter_id:UUID


class Issue(SourceRef):request_id:UUID
class Revoke(SourceRef):expected_revision:int=Field(ge=1)


def safe_failure(exc):
    code=getattr(exc,'code',None) or getattr(exc,'sqlstate',None)
    safe_code=code if isinstance(code,str) and re.fullmatch(r'[A-Z0-9]{1,12}',code) else 'UNAVAILABLE'
    logger.warning('OFFICE_CONTROL_FAILURE type=%s code=%s',type(exc).__name__,safe_code)
    if code=='40001':return HTTPException(409,detail='OFFICE_REVISION_CONFLICT')
    if code=='42501':return HTTPException(404,detail='OFFICE_SOURCE_UNAVAILABLE')
    return HTTPException(503,detail='OFFICE_CONTROL_UNAVAILABLE')


async def context(request,user,source,matter):
    instance=runtime_instance()
    if instance is None or instance.kind!='control':raise HTTPException(404,detail='OFFICE_SOURCE_UNAVAILABLE')
    # The live normal auth dependency already verified this user. Repeat its
    # actual Auth check here: uncertainty/revocation must not use a local JWT
    # fallback on this new control path.
    bearer=request.headers.get('Authorization','').removeprefix('Bearer ')
    try:
        verified=instance.client.auth.get_user(bearer)
        if not verified.user or verified.user.id!=user['user_id']:raise ValueError('AUTH_UNCONFIRMED')
        summary=instance.client.rpc('beni_office_source_control',{'a':{
            'id':str(source),'actor_id':user['user_id'],'matter_id':str(matter)}}).execute().data
    except Exception as exc:raise safe_failure(exc) from None
    if not summary:raise HTTPException(404,detail='OFFICE_SOURCE_UNAVAILABLE')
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
        policy=policy_metadata(json.loads(os.environ['VINDEX_BENI_OFFICE_POLICY_JSON']))
        row=OfficeMandates(instance.client).issue(id=identity(instance,user,body.source_id,body.request_id),
            actor_id=user['user_id'],matter_id=str(body.matter_id),source_id=str(body.source_id),
            classification=source['classification'],purpose=source['purpose'],policy=policy)
    except Exception as exc:raise safe_failure(exc) from None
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


def install_routes(app):
    if os.getenv('VINDEX_BENI_OFFICE_ENABLED')=='1':
        runtime_instance()  # fail startup on missing/broad/mismatched identity
        app.include_router(router)
