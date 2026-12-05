"""Optional read-only bridge from the existing web UI to ONE Office control.

No Office worker/control identity or service key is forwarded. The user's
Bearer is checked again by the scoped controller. No write/processing route,
redirect, request-selected destination or fallback is supported. Default OFF.
"""
import os
from urllib.parse import urlsplit
from uuid import UUID
import httpx
from fastapi import APIRouter,HTTPException,Request
from fastapi.responses import JSONResponse

router=APIRouter(prefix='/api/beni/office/sources',tags=['beni-office-read'])


def configured_origin():
    raw=os.environ.get('VINDEX_BENI_OFFICE_READ_ORIGIN','')
    u=urlsplit(raw)
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ('','/'):
        raise RuntimeError('OFFICE_READ_ORIGIN_INVALID')
    if u.scheme=='http' and u.hostname not in ('127.0.0.1','localhost') and not u.hostname.endswith('.internal'):
        raise RuntimeError('OFFICE_READ_ORIGIN_TLS_REQUIRED')
    return raw.rstrip('/')


async def forward(request,path,matter):
    auth=request.headers.get('Authorization','')
    if not auth.startswith('Bearer ') or len(auth)>8192:raise HTTPException(401,'OFFICE_AUTH_UNCONFIRMED')
    try:
        async with httpx.AsyncClient(follow_redirects=False,timeout=15) as client:
            response=await client.get(configured_origin()+path,params={'matter_id':str(matter)},headers={'Authorization':auth,'Accept':'application/json'})
        if response.status_code not in (200,401,403,404,409,422,429,503):raise ValueError('UNEXPECTED_STATUS')
        value=response.json()
    except Exception:raise HTTPException(503,'OFFICE_READ_UNAVAILABLE') from None
    return JSONResponse(value,status_code=response.status_code,headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})


@router.get('')
async def index(matter_id:UUID,request:Request):return await forward(request,'/api/beni/office/sources',matter_id)


@router.get('/{source_id}/result')
async def result(source_id:UUID,matter_id:UUID,request:Request):
    return await forward(request,'/api/beni/office/sources/'+str(source_id)+'/result',matter_id)
