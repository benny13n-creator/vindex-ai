"""Canonical recurring quote, source-checked transactional commit and readback."""
import asyncio
from uuid import UUID,uuid5
from fastapi import HTTPException
from shared.billing_invoice import confirm_audit,failure

NAMESPACE=UUID('97020ff5-84ef-4435-8a18-e1d47a6f500e')

async def run(supa,uid,template,name,request):
    period=request.headers.get('x-vindex-recurring-period')
    revision=request.headers.get('x-vindex-recurring-revision')
    supplied=request.headers.get('idempotency-key')
    try:
        if period:
            from datetime import date,datetime
            if date.fromisoformat(period).isoformat()!=period:raise ValueError()
            if revision:datetime.fromisoformat(revision.replace('Z','+00:00'))
        if supplied and str(UUID(supplied))!=supplied:raise ValueError()
    except ValueError:raise HTTPException(422,'Neispravan identitet recurring namere.') from None
    key=supplied or str(uuid5(NAMESPACE,uid+'|'+str(template['id'])+'|'+(period or 'legacy-first-intent')))
    intent={'template_id':template['id'],'period':period,'revision':revision}
    from routers.recurring import _build_faktura_row
    # Existing sole calculator stays intact. Clients cannot supply quote money.
    quote=_build_faktura_row(template,uid,'SERVER_ASSIGNED',name)
    params={'p_actor':uid,'p_key':key,'p_body':{'intent':intent,'source':template,'quote':quote},'p_readonly':False}
    recovered=False
    try:
        r=await asyncio.to_thread(lambda:supa.rpc('billing_recurring_atomic',params).execute())
        value=r.data
    except Exception as exc:
        known=failure(exc)
        if known:raise known from None
        try:
            r=await asyncio.to_thread(lambda:supa.rpc('billing_recurring_atomic',{**params,'p_readonly':True}).execute())
            value=r.data;recovered=True
        except Exception:raise HTTPException(503,'Recurring ishod nije potvrđen. Proverite postojeću fakturu; ništa se ne ponavlja automatski.') from None
    f=value.get('faktura') if isinstance(value,dict) else None
    if value is None and not recovered:
        # Preserve the existing known-empty write contract, distinct from an
        # unconfirmed transport outcome after the one permitted readback.
        raise HTTPException(500,'Potvrda finansijskog zapisa nije dostupna. Proverite postojecu fakturu.')
    if (not isinstance(f,dict) or f.get('user_id')!=uid or f.get('billing_request')!=intent
        or f.get('billing_request_key')!=key or not isinstance(f.get('id'),str) or not isinstance(f.get('broj_fakture'),str)
        or f.get('recurring_template_id')!=template['id'] or not isinstance(f.get('billing_snapshot'),dict)
        or f['billing_snapshot'].get('kind')!='recurring_template' or type(value.get('replay')) is not bool):
        raise HTTPException(503,'Trajni recurring zapis nije potvrđen.')
    if value['replay'] and not period and not recovered:
        raise HTTPException(409,'Namera je već sačuvana. Otvorite postojeću fakturu; za novi period osvežite ažurirani klijent.')
    audit=await confirm_audit(supa,uid,f)
    return {'status':'generisano','faktura_id':f['id'],'sledeci_datum':value['sledeci_datum'],
      'iznos_bez_pdv':f['iznos_bez_pdv'],'iznos_sa_pdv':f['iznos_sa_pdv'],'broj_fakture':f['broj_fakture'],
      'replay':value['replay'],'audit_confirmed':audit,'readback_after_unknown':recovered}
