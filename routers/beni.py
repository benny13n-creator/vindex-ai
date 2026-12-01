"""Personal derived read model only. No approve/send/business-complete endpoint."""
from uuid import UUID
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Query
from pydantic import BaseModel,Field,ConfigDict
from shared.deps import _get_supa,get_current_user
from shared.permissions import PermissionService
from shared import beni
router=APIRouter(prefix='/api/beni',tags=['beni'])

async def actor(user=Depends(get_current_user)):
    if beni.enabled():
        try:return await PermissionService.require('multi_agent')(user=user)
        except HTTPException:raise
        except Exception:raise HTTPException(503,'Pravo pristupa nije pouzdano provereno.') from None
    return user

@router.get('')
async def personal(matter_id:UUID|None=None,history:bool=False,offset:int=Query(0,ge=0),limit:int=Query(30,ge=1,le=100),user=Depends(actor)):
    value=await beni.view(_get_supa(),user['user_id'],str(matter_id) if matter_id else None,history)
    value['total_count']=value['count'];value['items']=value['items'][offset:offset+limit];value['offset']=offset
    return value

@router.get('/items/{item_id}')
async def detail(item_id:UUID,user=Depends(actor)):
    supa=_get_supa();await beni.accessible(supa,user['user_id'],str(item_id))
    value=await beni.view(supa,user['user_id'],history=True)
    row=next((r for r in value['items'] if r['id']==str(item_id)),None)
    if not row:raise HTTPException(404,'Stavka nije dostupna.')
    return row

class ReadVersion(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=1)

@router.post('/items/{item_id}/read')
async def read(item_id:UUID,body:ReadVersion,user=Depends(actor)):
    try:return await beni.mark_read(_get_supa(),user['user_id'],str(item_id),body.version)
    except HTTPException:raise
    except Exception:raise HTTPException(503,'Čitanje stavke nije potvrđeno kao sačuvano.') from None

@router.post('/reconcile')
async def reconcile(matter_id:UUID|None=None,user=Depends(actor)):
    if not beni.enabled():raise HTTPException(404,'Beni nije uključen.')
    return await beni.reconcile(_get_supa(),user['user_id'],str(matter_id) if matter_id else None)

@router.get('/items/{item_id}/action')
async def action(item_id:UUID,kind:Literal['primary','source']='primary',user=Depends(actor)):
    row=await detail(item_id,user=user)
    if not row['action']:raise HTTPException(409,'Najpre osvežite operativni pregled.')
    action=dict(row['action']);action['route']='#/predmeti/'+row['predmet_id']+'/nacrt'
    if kind=='source':
        ids=row['source']['currently_available_document_ids']
        if not ids:raise HTTPException(409,'Trenutno dostupan izvor nije potvrđen.')
        action.update(kind='source',document_id=ids[0],route='#/predmeti/'+row['predmet_id']+'/dokumenti')
    return action
