"""Ordinary canonical invoice transaction; no #10 flag, send or payment action.

Only the DB function writes financial rows. An unknown reply permits one exact
read, never another create. Its saved snapshot is the durable audit outbox.
"""
import asyncio
from datetime import date
from decimal import Decimal
import re
from uuid import UUID,uuid5
from fastapi import HTTPException

NAMESPACE=UUID('f4429752-e732-44fc-a1fb-86b20c0478d8')
FIELDS=('predmet_id','entry_ids','klijent_naziv','klijent_adresa','klijent_pib','pdv_stopa','napomena','is_proforma','datum_dospeca')

def payload(body):
    if len(body.entry_ids)>100 or len(set(body.entry_ids))!=len(body.entry_ids):
        raise HTTPException(422,'Izaberite najviše 100 različitih stavki.')
    if body.datum_dospeca:
        try:date.fromisoformat(body.datum_dospeca)
        except ValueError:raise HTTPException(422,'Datum dospeća nije ispravan.') from None
    result={k:getattr(body,k) for k in FIELDS}
    result['entry_ids']=sorted(result['entry_ids'])
    result['pdv_stopa']=str(Decimal(str(body.pdv_stopa)))
    return result

def identity(uid,body):
    if body.request_key is not None:
        try:
            key=str(UUID(body.request_key))
            if key!=body.request_key:raise ValueError()
        except ValueError:raise HTTPException(422,'Ključ zahteva nije ispravan.') from None
        return key,True
    # A legacy caller cannot create a second invoice after losing a reply or
    # clearing transport state. Changed content with these entries conflicts.
    return str(uuid5(NAMESPACE,uid+'|'+body.predmet_id+'|'+','.join(sorted(body.entry_ids)))),False

def failure(exc):
    match=re.search(r'BILLING_ATOMIC_[A-Z_]+',str(exc))
    if not match:return None
    code=match.group()
    if code=='BILLING_ATOMIC_ENTRIES_NOT_FOUND':return HTTPException(404,'Radnje nisu pronađene.')
    status=404 if code in ('BILLING_ATOMIC_CASE_DENIED','BILLING_ATOMIC_ENTRIES_NOT_FOUND') else (
      403 if code in ('BILLING_ATOMIC_ROLE_DENIED','BILLING_ATOMIC_OFFICE_DENIED') else
      400 if code in ('BILLING_ATOMIC_CASE_MISMATCH','BILLING_ATOMIC_NOT_PROFORMA') else
      422 if code in ('BILLING_ATOMIC_REQUEST_INVALID','BILLING_ATOMIC_ENTRIES_INVALID','BILLING_ATOMIC_FINANCE_INVALID') else 409)
    return HTTPException(status,'Faktura nije napravljena: '+code+'. Osvežite predmet i proverite podatke.')

def value(result,uid,data,key):
    if not isinstance(result,dict) or type(result.get('replay')) is not bool or type(result.get('stavke')) is not int:
        raise HTTPException(503,'Potvrda finansijskog upisa nije dostupna; proverite sačuvanu fakturu.')
    invoice=result.get('faktura')
    if (not isinstance(invoice,dict) or str(invoice.get('user_id'))!=uid or invoice.get('predmet_id')!=data['predmet_id']
        or invoice.get('billing_request_key')!=key or invoice.get('billing_request')!=data
        or not isinstance(invoice.get('billing_snapshot'),dict) or not isinstance(invoice.get('id'),str)
        or not isinstance(invoice.get('broj_fakture'),str) or not isinstance(invoice['billing_snapshot'].get('entries'),list)
        or result['stavke']!=len(data['entry_ids'])
        or sorted(str(e.get('id')) for e in invoice['billing_snapshot']['entries'])!=data['entry_ids']):
        raise HTTPException(503,'Identitet i potpuni skup finansijskog upisa nisu potvrđeni.')
    return result

async def confirm_audit(supa,uid,invoice):
    if not isinstance(invoice.get('billing_snapshot'),dict):return None
    def read():
        response=supa.table('audit_immutable').select('id').eq('user_id',uid).eq('action','faktura_create')\
          .eq('resource_type','faktura').eq('resource_id',invoice['id']).limit(2).execute()
        if (not isinstance(response.data,list) or len(response.data)>1 or
            any(not isinstance(row,dict) or not isinstance(row.get('id'),str) or not row['id'] for row in response.data)):
            raise ValueError('BILLING_AUDIT_NOT_UNIQUE')
        return len(response.data)==1
    try:
        if await asyncio.to_thread(read):return True
        from shared.audit_immutable import log_action
        await log_action('faktura_create',user_id=uid,resource_type='faktura',resource_id=invoice['id'],
          metadata={'billing_protocol':1,'created_at':invoice['billing_snapshot']['created_at'],
                    'initial_number':invoice['billing_snapshot']['initial_number']})
        return await asyncio.to_thread(read)
    except Exception:return False

async def run(supa,uid,body):
    data=payload(body);key,explicit=identity(uid,body)
    params={'p_actor':uid,'p_key':key,'p_body':data,'p_readonly':False}
    recovered=False
    try:
        response=await asyncio.to_thread(lambda:supa.rpc('billing_invoice_atomic',params).execute())
        result=value(response.data,uid,data,key)
    except HTTPException:raise
    except Exception as exc:
        known=failure(exc)
        if known:raise known from None
        # No compensating DELETE and no write retry. The same DB key can be
        # read after reconnect even when the COMMIT acknowledgement was lost.
        try:
            response=await asyncio.to_thread(lambda:supa.rpc('billing_invoice_atomic',{**params,'p_readonly':True}).execute())
            result=value(response.data,uid,data,key);recovered=True
        except Exception:
            raise HTTPException(503,'Ishod nije poznat. Sačuvajte isti ključ i proverite postojeću fakturu; ništa nije ponovo izdato.') from None
    if result['replay'] and not explicit and not recovered:
        raise HTTPException(409,'Stavke su već na sačuvanoj fakturi. Otvorite njen postojeći zapis; nova faktura nije napravljena.')
    audit=await confirm_audit(supa,uid,result['faktura'])
    return {'success':True,**result,'audit_confirmed':audit,'readback_after_unknown':recovered}

async def convert(supa,uid,invoice_id):
    try:
        response=await asyncio.to_thread(lambda:supa.rpc('billing_invoice_convert',{'p_actor':uid,'p_invoice':invoice_id}).execute())
    except Exception as exc:
        known=failure(exc)
        if known:raise known from None
        raise HTTPException(503,'Ishod promene profakture nije poznat. Otvorite sačuvanu fakturu pre novog pokušaja.') from None
    result=response.data
    if not isinstance(result,dict) or result.get('success') is not True or result.get('faktura_id')!=invoice_id:
        raise HTTPException(503,'Sačuvana konverzija nije potvrđena.')
    return result
