"""Unfinished input only; not a matter, work queue, credential or approval."""
import asyncio
from uuid import UUID
from fastapi import HTTPException

FIELDS={"nov-naziv":300,"nov-tip":60,"nov-opis":4000,"npo-opis":4000,
        **{"nov-tax-"+k:v for k,v in {"postupak":40,"oblast":100,"zahtev":160,"faza":100,"nasa_stranka_ime":300,"nasa_stranka_uloga":40}.items()}}

def validate(content):
    if not isinstance(content,dict) or set(content)!={"fields","jobs"}:raise HTTPException(422,"Neispravan prijem.")
    f=content['fields'];jobs=content['jobs']
    if not isinstance(f,dict) or set(f)-set(FIELDS):raise HTTPException(422,"Nepodržano polje prijema.")
    if any(not isinstance(v,str) or len(v)>FIELDS[k] or '\x00' in v for k,v in f.items()):raise HTTPException(422,"Neispravan unos.")
    if not isinstance(jobs,list) or len(jobs)>50:raise HTTPException(422,"Previše poslova.")
    try:
        if len(set(jobs))!=len(jobs):raise ValueError()
        for j in jobs:UUID(j)
    except (ValueError,TypeError,AttributeError):raise HTTPException(422,"Neispravna veza prijema.") from None
    return content

async def draft(supa,actor,expected=None,content=None):
    try:UUID(str(actor))
    except (ValueError,TypeError):raise HTTPException(401,"Ponovo se prijavite.") from None
    if content is not None:
        validate(content)
        if not isinstance(expected,int) or isinstance(expected,bool) or expected<0:raise HTTPException(422,"Nedostaje verzija prijema.")
    try:
        r=await asyncio.to_thread(lambda:supa.rpc('intake_draft',{'p_actor':str(actor),'p_expected':expected,'p_content':content}).execute())
    except Exception as e:
        code=str(getattr(e,'code',''))
        if code=='P0002':raise HTTPException(404,"Prijem nije dostupan.") from None
        if code=='40001':raise HTTPException(409,"Druga izmena je sačuvana. Ponovo učitajte prijem pre pisanja.") from None
        if code=='22023':raise HTTPException(422,"Podaci prijema nisu ispravni.") from None
        raise HTTPException(503,"Čuvanje nije potvrđeno. Proverite sačuvani prijem pre ponavljanja.") from None
    if not r or not isinstance(r.data,dict) or r.data.get('ok') is not True:raise HTTPException(503,"Čuvanje nije potvrđeno.")
    return r.data
