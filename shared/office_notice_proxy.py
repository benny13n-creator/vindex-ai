"""Explicit S05 bridge to the same fixed scoped control as Office readback.

Only notification read/device-consent routes. No source, mailbox, model or
business-job writes. A user Bearer is reverified by the control API.
"""
import os
from uuid import UUID
import httpx
from fastapi import APIRouter,HTTPException,Request
from fastapi.responses import JSONResponse
from shared.office_read_proxy import configured_origin
from routers.office_notices import DeviceEnrollment,HEADERS

router=APIRouter(prefix='/api/beni/office/notices',tags=['beni-office-notice-bridge'])


async def forward(request,path,*,params=None,body=None):
    auth=request.headers.get('Authorization','')
    scheme,_,token=auth.partition(' ');token=token.strip()
    if scheme.lower()!='bearer' or not token or any(ch.isspace() for ch in token) or len(auth)>8192:
        raise HTTPException(401,'OFFICE_AUTH_UNCONFIRMED',headers=HEADERS)
    try:
        async with httpx.AsyncClient(follow_redirects=False,timeout=15,trust_env=False) as client:
            kwargs={'headers':{'Authorization':'Bearer '+token,'Accept':'application/json'}}
            if params:kwargs['params']=params
            if body is not None:
                reply=await client.post(configured_origin()+path,json=body,**kwargs)
            else:reply=await client.get(configured_origin()+path,**kwargs)
        if reply.status_code not in (200,401,403,404,409,422,429,503):raise ValueError('STATUS')
        value=reply.json()
    except Exception:raise HTTPException(503,'OFFICE_NOTICE_UNAVAILABLE',headers=HEADERS) from None
    return JSONResponse(value,status_code=reply.status_code,headers=HEADERS)


@router.get('/device-config')
async def config(matter_id:UUID,request:Request):
    return await forward(request,'/api/beni/office/notices/device-config',params={'matter_id':str(matter_id)})


@router.post('/devices')
async def enroll(body:DeviceEnrollment,request:Request):
    return await forward(request,'/api/beni/office/notices/devices',body=body.model_dump(mode='json'))


@router.post('/devices/{device_id}/revoke')
async def revoke(device_id:UUID,request:Request):
    return await forward(request,'/api/beni/office/notices/devices/'+str(device_id)+'/revoke',body={})


@router.get('/devices/requests/{request_id}')
async def request_status(request_id:UUID,matter_id:UUID,request:Request):
    return await forward(request,'/api/beni/office/notices/devices/requests/'+str(request_id),params={'matter_id':str(matter_id)})


@router.get('/{notice_id}')
async def resolve(notice_id:UUID,request:Request):
    return await forward(request,'/api/beni/office/notices/'+str(notice_id))


def install(app):
    if os.environ.get('VINDEX_BENI_OFFICE_NOTICES_PROXY_ENABLED')=='1':
        configured_origin()  # no request-selected host, no fallback
        app.include_router(router)
