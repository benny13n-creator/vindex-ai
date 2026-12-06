"""Authenticated opaque-reference readback, independently default OFF."""
from uuid import UUID
import base64
from datetime import datetime,timedelta,timezone
import os
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel,ConfigDict,Field,field_validator
from shared.deps import get_current_user
from shared.rate import limiter
from shared.office_notices import OfficeNotices, enabled
from shared.office_notice_watch import status as watch_status
from routers.office_mandates import controller, actor_context, safe_failure

router=APIRouter(prefix='/api/beni/office/notices',tags=['beni-office-notices'])
HEADERS={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'}


async def delivery_status(instance,notice_id,actor_id):
    from shared.office_notice_delivery import OfficeNoticeDeliveries
    return await OfficeNoticeDeliveries(instance).call('status',{'notice_id':str(notice_id),'actor_id':actor_id})


def push_key_shape(value,field_name):
    import re
    if not re.fullmatch(r'[A-Za-z0-9_-]+={0,2}',value):raise ValueError('OFFICE_PUSH_KEY_INVALID')
    try:raw=base64.urlsafe_b64decode(value+'='*((-len(value))%4))
    except Exception:raise ValueError('OFFICE_PUSH_KEY_INVALID') from None
    if field_name=='auth' and len(raw)!=16:raise ValueError('OFFICE_PUSH_KEY_INVALID')
    if field_name=='p256dh':
        from cryptography.hazmat.primitives.asymmetric import ec
        try:ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(),raw)
        except Exception:raise ValueError('OFFICE_PUSH_KEY_INVALID') from None
    return value


class DeviceSubscription(BaseModel):
    model_config=ConfigDict(extra='forbid')
    endpoint:str=Field(max_length=2048)
    p256dh:str=Field(max_length=88)
    auth:str=Field(max_length=24)

    @field_validator('endpoint')
    @classmethod
    def endpoint_is_apple(cls,value):
        from shared.office_notice_push import apple_endpoint
        if not apple_endpoint(value):raise ValueError('OFFICE_PUSH_TARGET_DENIED')
        return value

    @field_validator('p256dh','auth')
    @classmethod
    def key_shape(cls,value,info):
        return push_key_shape(value,info.field_name)


class DeviceEnrollment(BaseModel):
    model_config=ConfigDict(extra='forbid')
    matter_id:UUID
    request_id:UUID
    consent:Literal[True]
    subscription:DeviceSubscription


def ttl_seconds():
    ttl=int(os.environ.get('VINDEX_BENI_OFFICE_NOTICE_DEVICE_TTL_SECONDS','86400'))
    if not 60<=ttl<=2592000:raise ValueError('OFFICE_DEVICE_TTL_INVALID')
    return ttl


@router.get('/device-config')
@limiter.limit('30/minute')
async def device_config(matter_id:UUID,request:Request,response:Response,user=Depends(get_current_user)):
    response.headers.update(HEADERS)
    instance=controller()
    await actor_context(request,user,instance,matter_id)
    if os.environ.get('VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED')!='1':
        raise HTTPException(404,'OFFICE_PUSH_DISABLED',headers=HEADERS)
    try:
        from shared.office_notice_push import configured_transport
        configured_transport()  # validates private presence; no send
        public=os.environ['VAPID_PUBLIC_KEY']
        push_key_shape(public,'p256dh')
        return {'public_key':public,'device_ttl_seconds':ttl_seconds(),'platform':'apple_web_push'}
    except Exception:raise HTTPException(503,'OFFICE_PUSH_CONFIGURATION_UNCONFIRMED',headers=HEADERS) from None


@router.post('/devices')
@limiter.limit('5/minute')
async def enroll(body:DeviceEnrollment,request:Request,response:Response,user=Depends(get_current_user)):
    response.headers.update(HEADERS)
    instance=controller()
    await actor_context(request,user,instance,body.matter_id)
    if os.environ.get('VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED')!='1':
        raise HTTPException(404,'OFFICE_PUSH_DISABLED',headers=HEADERS)
    try:
        from shared.office_notice_delivery import OfficeNoticeDeliveries
        return await OfficeNoticeDeliveries(instance).call('subscribe',{
            'actor_id':user['user_id'],'matter_id':str(body.matter_id),'request_id':str(body.request_id),**body.subscription.model_dump(),
            'expires_at':(datetime.now(timezone.utc)+timedelta(seconds=ttl_seconds())).isoformat()})
    except Exception as exc:
        failure=safe_failure(exc);failure.headers=HEADERS
        raise failure from None


@router.post('/devices/{device_id}/revoke')
@limiter.limit('5/minute')
async def revoke_device(device_id:UUID,request:Request,response:Response,user=Depends(get_current_user)):
    response.headers.update(HEADERS)
    instance=controller()
    scheme,_,bearer=request.headers.get('Authorization','').partition(' ')
    try:
        if scheme.lower()!='bearer' or not bearer:raise ValueError('AUTH')
        verified=instance.client.auth.get_user(bearer)
        if not verified.user or verified.user.id!=user['user_id']:raise ValueError('AUTH')
    except Exception:raise HTTPException(401,'OFFICE_AUTH_UNCONFIRMED',headers=HEADERS) from None
    try:
        from shared.office_notice_delivery import OfficeNoticeDeliveries
        value=await OfficeNoticeDeliveries(instance).call('revoke',{'id':str(device_id),'actor_id':user['user_id']})
        if value is None:raise HTTPException(404,'OFFICE_DEVICE_UNAVAILABLE',headers=HEADERS)
        return value
    except HTTPException:raise
    except Exception as exc:
        failure=safe_failure(exc);failure.headers=HEADERS
        raise failure from None


@router.get('/devices/requests/{request_id}')
@limiter.limit('30/minute')
async def device_request_status(request_id:UUID,matter_id:UUID,request:Request,response:Response,user=Depends(get_current_user)):
    response.headers.update(HEADERS)
    instance=controller()
    await actor_context(request,user,instance,matter_id)
    try:
        from shared.office_notice_delivery import OfficeNoticeDeliveries
        value=await OfficeNoticeDeliveries(instance).call('request_status',{'request_id':str(request_id),'actor_id':user['user_id']})
        if value is None:raise HTTPException(404,'OFFICE_DEVICE_UNAVAILABLE',headers=HEADERS)
        return value
    except HTTPException:raise
    except Exception as exc:
        failure=safe_failure(exc);failure.headers=HEADERS
        raise failure from None


@router.get('/{notice_id}')
@limiter.limit('30/minute')
async def resolve(notice_id:UUID,request:Request,response:Response,user=Depends(get_current_user)):
    response.headers['Cache-Control']='no-store'
    response.headers['Referrer-Policy']='no-referrer'
    if not enabled(): raise HTTPException(404,'OFFICE_NOTICE_UNAVAILABLE',headers=HEADERS)
    instance=controller()
    scheme,_,bearer=request.headers.get('Authorization','').partition(' ')
    if scheme.lower()!='bearer' or not bearer: raise HTTPException(401,'OFFICE_AUTH_UNCONFIRMED',headers=HEADERS)
    try:
        verified=instance.client.auth.get_user(bearer)
        if not verified.user or verified.user.id!=user['user_id']:
            raise HTTPException(401,'OFFICE_AUTH_UNCONFIRMED')
        ledger=OfficeNotices(instance)
        meta=ledger.locate(str(notice_id),user['user_id'])
        if not meta: raise HTTPException(404,'OFFICE_NOTICE_UNAVAILABLE')
        await actor_context(request,user,instance,UUID(meta['matter_id']))
        # Recheck current source/actor again at content read, not just locate.
        value=ledger.resolve(str(notice_id),user['user_id'])
        if not value: raise HTTPException(404,'OFFICE_NOTICE_UNAVAILABLE')
        status=await delivery_status(instance,notice_id,user['user_id'])
        if status is None:raise HTTPException(404,'OFFICE_NOTICE_UNAVAILABLE')
        value['delivery_status']=status['deliveries']
        try:value['process_activity']=watch_status(instance)
        except Exception:
            value['process_activity']={'intake':{'state':'unknown'},'mailbox':{'state':'unknown'}}
        return value
    except HTTPException as exc:
        exc.headers={**(exc.headers or {}),**HEADERS}
        raise
    except Exception as exc:
        failure=safe_failure(exc);failure.headers=HEADERS
        raise failure from None


def install(app):
    if enabled():
        app.include_router(router)
        from shared.office_notice_reconciler import install_lifecycle
        install_lifecycle(app)
