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
    try:
        u=urlsplit(raw)
        invalid_port=u.port is not None and not 1<=u.port<=65535
    except ValueError:raise RuntimeError('OFFICE_READ_ORIGIN_INVALID') from None
    if any(ch.isspace() for ch in raw) or '?' in raw or '#' in raw or invalid_port or u.scheme not in ('http','https') or not u.hostname or u.username is not None or u.password is not None or u.path not in ('','/'):
        raise RuntimeError('OFFICE_READ_ORIGIN_INVALID')
    if u.scheme=='http' and u.hostname not in ('127.0.0.1','localhost') and not u.hostname.endswith('.internal'):
        raise RuntimeError('OFFICE_READ_ORIGIN_TLS_REQUIRED')
    return raw.rstrip('/')


async def forward(request,path,matter):
    auth=request.headers.get('Authorization','')
    scheme,_,token=auth.partition(' ');token=token.strip()
    if scheme.lower()!='bearer' or not token or any(ch.isspace() for ch in token) or len(auth)>8192:
        raise HTTPException(401,'OFFICE_AUTH_UNCONFIRMED',headers={'Cache-Control':'no-store'})
    auth='Bearer '+token
    try:
        async with httpx.AsyncClient(follow_redirects=False,timeout=15,trust_env=False) as client:
            response=await client.get(configured_origin()+path,params={'matter_id':str(matter)},headers={'Authorization':auth,'Accept':'application/json'})
        if response.status_code not in (200,401,403,404,409,422,429,503):raise ValueError('UNEXPECTED_STATUS')
        value=response.json()
    except Exception:raise HTTPException(503,'OFFICE_READ_UNAVAILABLE',headers={'Cache-Control':'no-store'}) from None
    return JSONResponse(value,status_code=response.status_code,headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})


@router.get('')
async def index(matter_id:UUID,request:Request):return await forward(request,'/api/beni/office/sources',matter_id)


@router.get('/{source_id}/result')
async def result(source_id:UUID,matter_id:UUID,request:Request):
    return await forward(request,'/api/beni/office/sources/'+str(source_id)+'/result',matter_id)
