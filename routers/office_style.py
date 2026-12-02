"""Explicit OFFICE style review in existing storage. Real DB/RLS verification is separate."""
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,ConfigDict
from shared.deps import _get_supa,get_current_user
from shared import office_style_profile as office
import asyncio,json,uuid,re
from shared.permissions import PermissionService
router=APIRouter(prefix="/api/style/office",tags=["style_checker"])
class ExampleApproval(BaseModel):
    model_config=ConfigDict(extra="forbid")
    staging_id:str
    rev:int
    sha256:str
    reviewed_final_version:bool
    share_style_only:bool
@router.get("/examples")
async def examples(user=Depends(PermissionService.require("style_checker"))):
    s=_get_supa();oid,admin=await office.office(s,user["user_id"]);_,b=await office.bank(s,oid)
    r=await asyncio.to_thread(lambda:s.table("staging_memory").select("id,tip,naziv,tekst,quality_detail").eq("user_id",user["user_id"]).in_("tip",list(office.PURPOSES)).execute())
    candidates=[]
    for row in r.data or []:
        try:
            _,ref=await office.sample(s,user["user_id"],row["id"])
            candidates.append({**ref,"text":row["tekst"],"label":row.get("naziv") or row["tip"]})
        except HTTPException:continue
    return {"office_id":oid,"can_confirm":admin,"candidates":candidates,"approved_examples":list(b["examples"].values())}
@router.post("/examples")
async def approve_example(body:ExampleApproval,user=Depends(PermissionService.require("style_checker"))):
    if body.reviewed_final_version is not True or body.share_style_only is not True:raise HTTPException(422,"Potvrdite tačnu završnu reviziju i deljenje isključivo stila.")
    s=_get_supa();uid=user["user_id"];oid,_=await office.office(s,uid);_,ref=await office.sample(s,uid,body.staging_id)
    if (ref["rev"],ref["sha256"])!=(body.rev,body.sha256):raise HTTPException(409,"Prikazana revizija više nije važeća.")
    row,b=await office.bank(s,oid,create=True)
    if body.staging_id in b["examples"]:raise HTTPException(409,"Primer je već evidentiran; nema nove promocije.")
    b["examples"][body.staging_id]={**ref,"office_id":oid,"approved_example":True,"approved_by":uid,"style_only":True}
    await office.save(s,row,b)
    return b["examples"][body.staging_id]
@router.post("/examples/{sid}/revoke")
async def revoke_example(sid:str,user=Depends(PermissionService.require("style_checker"))):
    s=_get_supa();uid=user["user_id"];oid,admin=await office.office(s,uid);row,b=await office.bank(s,oid);ref=b["examples"].get(sid)
    if not ref or (ref["owner"]!=uid and not admin):raise HTTPException(404,"Primer nije dostupan.")
    ref.update(approved_example=False,revoked_by=uid);await office.save(s,row,b);return ref

class Proposal(BaseModel):
    model_config=ConfigDict(extra="forbid")
    purpose:str
    example_ids:list[str]
@router.get("/profiles")
async def profiles(user=Depends(get_current_user)):
    s=_get_supa();oid,admin=await office.office(s,user["user_id"]);_,b=await office.bank(s,oid)
    return {"office_id":oid,"can_confirm":admin,"profiles":b["profiles"]}
@router.post("/profiles")
async def propose_profile(body:Proposal,user=Depends(PermissionService.require("style_checker"))):
    s=_get_supa();oid,_=await office.office(s,user["user_id"]);row,b=await office.bank(s,oid)
    from shared.ai_provenance import bind_processing_actor
    await bind_processing_actor(s,user['user_id'],'office:'+oid)
    samples=await office.approved_samples(s,oid,b,body.example_ids,body.purpose)
    # Conflicting observable list structure is not silently turned into a firm rule.
    text="\n".join(r[0]["tekst"] for r in samples)
    if re.search(r"(?m)^\s*[-•] ",text) and re.search(r"(?m)^\s*\d+[.)] ",text):raise HTTPException(422,"Konflikt stilskih struktura; izaberite usklađene završne primere.")
    from routers.style_checker import _N09_PROFILE_SYSTEM,_pozovi_style_api
    from security.prompt_guard import zapakuj_nepoverljivo,IZVOR_DOKUMENT,granica_autoriteta
    import openai
    try:
        result=await _pozovi_style_api(openai.AsyncOpenAI(),model="gpt-4o",messages=[{"role":"system","content":_N09_PROFILE_SYSTEM.replace("buduće odgovore klijentu","buduće dokumente izabrane namene")+"\nOFFICE stil za "+body.purpose+"\n"+granica_autoriteta()},{"role":"user","content":"\n".join(zapakuj_nepoverljivo(r[0]["tekst"],IZVOR_DOKUMENT) for r in samples)}],response_format={"type":"json_object"},temperature=0.2)
        if result.choices[0].finish_reason!='stop':raise ValueError('incomplete')
        style=office.validate_style(json.loads(result.choices[0].message.content))
    except Exception as exc:raise HTTPException(502,"Stilski predlog nije validan; ništa nije aktivirano ni sačuvano.") from exc
    await office.approved_samples(s,oid,b,body.example_ids,body.purpose)
    refs=[r[1] for r in samples]
    version=max([p['version'] for p in b['profiles'] if p['purpose']==body.purpose] or [0])+1
    p={"id":str(uuid.uuid4()),"scope":"OFFICE","office_id":oid,"purpose":body.purpose,"version":version,"style":style,"examples":refs,"state":"PROPOSED","proposed_by":user['user_id'],"sample_size":len(refs),"limitation":"Mali odobren uzorak; ljudska potvrda ne dokazuje kvalitet modela.","lineage":{key:[r['staging_id'] for r in refs] for key in style}}
    p['sha256']=office.profile_sha(p)
    for old in b['profiles']:
        if old['purpose']==body.purpose and old['state']=='PROPOSED':old['state']='SUPERSEDED'
    b['profiles'].append(p);await office.save(s,row,b);return p

class Version(BaseModel):
    model_config=ConfigDict(extra="forbid")
    version:int
    sha256:str
class Edit(Version):
    style:dict

def require_version(p,body,state):
    if p['state']!=state or (p['version'],p['sha256'])!=(body.version,body.sha256):raise HTTPException(409,"Izabrana verzija/stanje profila je promenjeno.")
@router.patch("/profiles/{pid}")
async def edit_profile(pid:str,body:Edit,user=Depends(PermissionService.require("style_checker"))):
    s=_get_supa();uid=user['user_id'];oid,admin=await office.office(s,uid);row,b=await office.bank(s,oid);old=office.selected(b,pid,oid);require_version(old,body,'PROPOSED')
    if old['proposed_by']!=uid and not admin:raise HTTPException(403,"Izmenu predloga daje predlagač ili administrator kancelarije.")
    try:style=office.validate_style(body.style)
    except ValueError as exc:raise HTTPException(422,"Nepodržano stilsko pravilo.") from exc
    await office.approved_samples(s,oid,b,[e['staging_id'] for e in old['examples']],old['purpose'])
    import copy
    p=copy.deepcopy(old);p.update(id=str(uuid.uuid4()),version=old['version']+1,style=style,proposed_by=uid);p['sha256']=office.profile_sha(p)
    old['state']='SUPERSEDED';b['profiles'].append(p);await office.save(s,row,b);return p
@router.post("/profiles/{pid}/confirm")
async def confirm_profile(pid:str,body:Version,user=Depends(PermissionService.require("style_checker"))):
    s=_get_supa();uid=user['user_id'];oid,_=await office.office(s,uid,admin=True);row,b=await office.bank(s,oid);p=office.selected(b,pid,oid);require_version(p,body,'PROPOSED')
    await office.approved_samples(s,oid,b,[e['staging_id'] for e in p['examples']],p['purpose'])
    for other in b['profiles']:
        if other['purpose']==p['purpose'] and other['state']=='CONFIRMED':other['state']='SUPERSEDED'
    import datetime
    p.update(state='CONFIRMED',confirmed_by=uid,confirmed_at=datetime.datetime.now(datetime.timezone.utc).isoformat());await office.save(s,row,b);return p
@router.post("/profiles/{pid}/revoke")
async def revoke_profile(pid:str,body:Version,user=Depends(PermissionService.require("style_checker"))):
    s=_get_supa();uid=user['user_id'];oid,_=await office.office(s,uid,admin=True);row,b=await office.bank(s,oid);p=office.selected(b,pid,oid);require_version(p,body,'CONFIRMED')
    import datetime
    p.update(state='REVOKED',revoked_by=uid,revoked_at=datetime.datetime.now(datetime.timezone.utc).isoformat());await office.save(s,row,b);return p

@router.post("/profiles/{pid}/reject")
async def reject_profile(pid:str,body:Version,user=Depends(PermissionService.require("style_checker"))):
    s=_get_supa();uid=user['user_id'];oid,admin=await office.office(s,uid);row,b=await office.bank(s,oid);p=office.selected(b,pid,oid)
    if p['proposed_by']!=uid and not admin:raise HTTPException(403,"Predlog odbacuje predlagač ili administrator kancelarije.")
    require_version(p,body,'PROPOSED')
    p.update(state='REJECTED',rejected_by=uid)
    await office.save(s,row,b);return p
