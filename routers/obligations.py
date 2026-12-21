"""Existing Obaveze view; default-off, current actor, append-only personal choices."""
import asyncio
import logging
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Request
from pydantic import BaseModel,ConfigDict,Field
from shared.deps import _get_supa,get_current_user
from shared.rate import limiter
from shared import obligations

router=APIRouter(tags=['obaveze'])
logger=logging.getLogger('vindex.obaveze')


class Choice(BaseModel):
    model_config=ConfigDict(extra='forbid')
    local_time:str|None=Field(None,max_length=16)
    source_revision:str=Field(pattern=r'^[0-9a-f]{64}$')
    previous_decision_id:str|None=Field(None,pattern=r'^[A-Za-z0-9_-]{1,64}$')


@router.get('/api/obaveze')
@limiter.limit('60/minute')
async def get_obligations(request:Request,user:dict=Depends(get_current_user)):
    if not obligations.enabled():return {'enabled':False}
    try:return await asyncio.to_thread(obligations.overview,_get_supa(),user['user_id'])
    except HTTPException:raise
    except Exception:
        logger.warning('Obligations read unavailable; no empty success published.')
        raise HTTPException(503,'Obaveze ili njihovi podsetnici nisu potpuno učitani. Pokušajte ponovo.') from None


@router.post('/api/obaveze/{kind}/{rid}/podsetnik')
@limiter.limit('30/minute')
async def choose_reminder(kind:Literal['rok','rociste'],rid:str,body:Choice,request:Request,user:dict=Depends(get_current_user)):
    if not obligations.enabled():raise HTTPException(404,'Izbor podsetnika nije uključen.')
    if not rid or len(rid)>64 or any(not(c.isalnum() or c in '_-') for c in rid):raise HTTPException(422,'Neispravan identitet obaveze.')
    try:return await obligations.choose(_get_supa(),user['user_id'],kind,rid,body)
    except HTTPException:raise
    except Exception:
        logger.warning('Obligation reminder write unconfirmed; readback required.')
        raise HTTPException(503,'Izbor podsetnika nije potvrđen. Osvežite pregled pre ponovnog pokušaja.') from None
