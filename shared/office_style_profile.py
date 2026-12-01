"""OFFICE style lineage in existing firm_style_profile.stil_data; no new store or legal authority."""
import asyncio,copy,hashlib,json,uuid
from fastapi import HTTPException
from shared.client_reply_style_profile import validate_style,canonical_json
from shared.kancelarija_utils import get_kancelarija_id
PURPOSES={"odgovor_klijentu","pregled_nalaza","pregled_sudskog_poziva"}
def digest(value):return hashlib.sha256(canonical_json(value).encode()).hexdigest()
async def office(supa,uid,admin=False):
    oid=await get_kancelarija_id(supa,uid)
    if not oid:raise HTTPException(403,"Aktivna kancelarija nije potvrđena.")
    row=await asyncio.to_thread(lambda:supa.table("kancelarije").select("id,admin_uid").eq("id",oid).maybe_single().execute())
    if not row.data or (admin and row.data.get("admin_uid")!=uid):raise HTTPException(403,"Potvrdu za kancelariju daje postojeći administrator.")
    return oid,row.data.get("admin_uid")==uid
async def bank(supa,oid,create=False):
    r=await asyncio.to_thread(lambda:supa.table("firm_style_profile").select("id,kancelarija_id,stil_data").eq("kancelarija_id",oid).maybe_single().execute())
    if not r.data and create:
        await asyncio.to_thread(lambda:supa.table("firm_style_profile").insert({"kancelarija_id":oid,"stil_data":{"s08_rev":0,"s08":{"examples":{},"profiles":[]}}}).execute())
        return await bank(supa,oid)
    if not r.data:return None,{"examples":{},"profiles":[]}
    return r.data,copy.deepcopy((r.data.get("stil_data") or {}).get("s08",{"examples":{},"profiles":[]}))
async def save(supa,row,value):
    old=row.get("stil_data") or {};new=copy.deepcopy(old);new["s08_rev"]=old.get("s08_rev",0)+1;new["s08"]=value
    r=await asyncio.to_thread(lambda:supa.table("firm_style_profile").update({"stil_data":new}).eq("id",row["id"]).eq("kancelarija_id",row["kancelarija_id"]).eq("stil_data",canonical_json(old)).execute())
    if not r.data:raise HTTPException(409,"Kancelarijski profil je promenjen; ponovo učitajte tačnu verziju.")
async def sample(supa,uid,sid):
    r=await asyncio.to_thread(lambda:supa.table("staging_memory").select("*").eq("id",sid).eq("user_id",uid).maybe_single().execute())
    row=r.data
    if not row or row.get("tip") not in PURPOSES:raise HTTPException(404,"Primer nije dostupan u podržanom opsegu.")
    q=row.get("quality_detail") or {};meta=q.get({"odgovor_klijentu":"n06_client_reply","pregled_nalaza":"expert_review","pregled_sudskog_poziva":"court_notice"}[row["tip"]])
    if not meta or not row.get("tekst") or digest_text(row["tekst"])!=meta.get("tekst_sha256",meta.get("sha256")):raise HTTPException(409,"Primer nije tačna sačuvana revizija.")
    # Existing source/matter checks are reused, not inferred from the document's name.
    if row["tip"]=="odgovor_klijentu":
        from routers.drafting import _n06_izvori_svezi
        fresh=await _n06_izvori_svezi(supa,row,meta)
    else:
        from shared.expert_review import fresh as check
        fresh=await check(supa,uid,row["predmet_id"],meta)
    if not fresh:raise HTTPException(409,"Izvori ili pravo na primer nisu više važeći.")
    return row,{"staging_id":sid,"owner":uid,"matter":row["predmet_id"],"purpose":row["tip"],"rev":meta["rev"],"sha256":digest_text(row["tekst"])}
def digest_text(text):return hashlib.sha256(text.encode()).hexdigest()

async def approved_samples(supa,oid,b,ids,purpose):
    if purpose not in PURPOSES or not 3<=len(ids)<=5 or len(set(ids))!=len(ids):raise HTTPException(422,"Izaberite3–5 različitih odobrenih primera iste namene.")
    results=[]
    for sid in ids:
        ref=b["examples"].get(sid)
        if not ref or not ref.get("approved_example") or ref.get("office_id")!=oid or ref.get("purpose")!=purpose:raise HTTPException(404,"Odobreni primer nije dostupan u ovom opsegu.")
        owner_office,_=await office(supa,ref["owner"])
        if owner_office!=oid:raise HTTPException(409,"Izvorno ovlašćenje primera više nije važeće.")
        row,current=await sample(supa,ref["owner"],sid)
        if any(current[k]!=ref[k] for k in current):raise HTTPException(409,"Odobrena revizija primera je promenjena.")
        results.append((row,current))
    if sum(len(r[0]["tekst"]) for r in results)>12000:raise HTTPException(413,"Uzorak prelazi postojeću granicu stila.")
    return results

def profile_sha(p):return digest({k:p[k] for k in ('id','office_id','purpose','version','style','examples')})

def selected(b,pid,oid):
    p=next((p for p in b['profiles'] if p['id']==pid),None)
    if not p:raise HTTPException(404,"Profil nije dostupan.")
    if p.get('scope')!='OFFICE' or p.get('office_id')!=oid or p.get('purpose') not in PURPOSES or p.get('sha256')!=profile_sha(p):raise HTTPException(409,"Identitet kancelarijskog profila nije važeći.")
    try:validate_style(p['style'])
    except ValueError as exc:raise HTTPException(409,"Stilski profil sadrži nepodržana pravila.") from exc
    return p
async def resolve(supa,uid,pid,purpose):
    if not pid:return None
    try:
        oid,_=await office(supa,uid);_,b=await bank(supa,oid);p=selected(b,str(pid),oid)
        if p['purpose']!=purpose or p['state']!='CONFIRMED':raise HTTPException(409,'scope/state')
        await approved_samples(supa,oid,b,[e['staging_id'] for e in p['examples']],purpose)
        return copy.deepcopy(p)
    except HTTPException:
        return {'state':'BASE_FALLBACK','reason':'OFFICE_PROFILE_UNAVAILABLE_OR_STALE','requested_id':str(pid)}
async def finish(supa,uid,choice,text):
    if choice is None:return text,None
    if choice['state']=='BASE_FALLBACK':return text,choice
    fresh=await resolve(supa,uid,choice['id'],choice['purpose'])
    if not fresh or fresh['state']!='CONFIRMED' or fresh['version']!=choice['version'] or fresh['sha256']!=choice['sha256']:raise HTTPException(409,"OFFICE pravilo/izvor ili ovlašćenje promenjeni su tokom zadatka. Nacrt nije sačuvan.")
    meta={k:choice[k] for k in ('id','scope','office_id','purpose','version','sha256','style')}
    meta.update(state='APPLIED',office_profile_version=choice['version'],applied_to_generated_revision=1,base_text_sha256=digest_text(text))
    # Deterministic presentation only: preserve every original paragraph verbatim.
    parts=text.split('\n\n');style=validate_style(choice['style'])
    if style['preferira_numerisane_tacke']:text='\n\n'.join(str(i+1)+'. '+p if p else p for i,p in enumerate(parts))
    elif style['preferira_bullet_liste']:text='\n\n'.join('• '+p if p else p for p in parts)
    meta['formatted_text_sha256']=digest_text(text)
    return text,meta

def prompt(choice):
    if not choice or choice['state']!='CONFIRMED':return ''
    from shared.client_reply_style_profile import style_prompt_block
    return style_prompt_block(choice['style']).replace('N09 POTVRĐENI LIČNI STILSKI PROFIL','S08 POTVRĐENI OFFICE STILSKI PROFIL').replace('samo za namenu odgovora klijentu','samo za izabranu namenu '+choice['purpose'])

async def review_state(supa,uid,meta):
    if not meta or meta.get('state')!='APPLIED':return meta
    current=await resolve(supa,uid,meta['id'],meta['purpose'])
    fresh=current and current.get('state')=='CONFIRMED' and current.get('version')==meta['version'] and current.get('sha256')==meta['sha256']
    return {**meta,'review_state':'CURRENT' if fresh else 'PROFILE_CHANGED_OR_REVOKED','text_rewritten':False}
