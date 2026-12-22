"""Opt-in #10 path in the existing invoice writer; never sends or marks paid."""
import asyncio
from datetime import date
from decimal import Decimal
import re
from typing import Optional
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,field_validator
from shared import matter_output_docx as outputs

class Approval(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    client_id:str=Field(pattern=r'^[0-9a-f-]{36}$')
    tax_basis:str=Field(min_length=1,max_length=500)
    invoice_date:str=Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    expected_fingerprint:Optional[str]=Field(default=None,pattern=r'^[0-9a-f]{64}$')
    key:Optional[str]=Field(default=None,pattern=r'^[0-9a-f-]{36}$')
    explicit_approval:bool=False

    @field_validator('invoice_date')
    @classmethod
    def valid_date(cls,value):
        date.fromisoformat(value);return value

def choices_response(value):
    """No unavailable/malformed source is interpreted as an empty client list."""
    if not isinstance(value,dict) or value.get('enabled') is not True:
        raise HTTPException(503,'Pregled izdavanja nije potvrđen.')
    for key in ('clients','invoices'):
        rows=value.get(key)
        if not isinstance(rows,list) or len(rows)>100 or any(not isinstance(row,dict) or not isinstance(row.get('id'),str) for row in rows):
            raise HTTPException(503,'Potpun pregled izdavanja nije potvrđen.')
    clients=[];invoices=[]
    for row in value['clients']:
        if not isinstance(row.get('name'),str) or not row['name'].strip() or type(row.get('eligible')) is not bool:
            raise HTTPException(503,'Podaci klijenta za pregled nisu potvrđeni.')
        clients.append({k:row[k] for k in ('id','name','eligible')})
    for row in value['invoices']:
        total=row.get('total_rsd')
        if not isinstance(row.get('number'),str) or row.get('status') not in ('izdata','placena','stornirana')\
           or isinstance(total,bool) or not isinstance(total,(int,float,Decimal)) or not Decimal(str(total)).is_finite():
            raise HTTPException(503,'Podaci sačuvane fakture nisu potvrđeni.')
        invoices.append({k:row[k] for k in ('id','number','status','total_rsd')})
    return {'enabled':True,'clients':clients,'invoices':invoices}

async def confirm_audit(supa,uid,invoice):
    """Reconcile the canonical audit after commit/readback, never issue again."""
    def read():
        r=supa.table('audit_immutable').select('id').eq('user_id',uid).eq('action','matter_invoice_approved')\
          .eq('resource_type','faktura').eq('resource_id',invoice['id']).limit(1).execute()
        return bool(r.data)
    try:
        if await asyncio.to_thread(read):return True
        from shared.audit_immutable import log_action
        await log_action('matter_invoice_approved',user_id=uid,resource_type='faktura',resource_id=invoice['id'],
                         metadata={'durable_approval':True,'approved_at':invoice['output10_snapshot']['approved_at'],
                                   'fingerprint':invoice['output10_snapshot']['fingerprint']})
        return await asyncio.to_thread(read)
    except Exception:return False

def payload(body,approve):
    extra=body.output10
    if extra is None or body.is_proforma or not body.datum_dospeca or 'pdv_stopa' not in body.model_fields_set:
        raise HTTPException(409,'Za izdavanje su potrebni klijent, izričit PDV/osnov i oba datuma. Pregledajte obračun.')
    if body.klijent_pib is not None:
        raise HTTPException(409,'Poreski identitet klijenta nije kvalifikovan u ovom uskom režimu.')
    try:due=date.fromisoformat(body.datum_dospeca)
    except ValueError:raise HTTPException(422,'Datum dospeća nije potvrđen.') from None
    if approve and (not extra.explicit_approval or not extra.key or not extra.expected_fingerprint):
        raise HTTPException(409,'Potrebno je izričito odobrenje tačno pregledane verzije obračuna.')
    if not approve and (extra.explicit_approval or extra.key or extra.expected_fingerprint):
        raise HTTPException(422,'Pregled ne izdaje fakturu.')
    return {'predmet_id':body.predmet_id,'entry_ids':sorted(body.entry_ids),'client_id':extra.client_id,
            'klijent_naziv':body.klijent_naziv,'klijent_adresa':body.klijent_adresa,'pdv_stopa':str(Decimal(str(body.pdv_stopa))),
            'tax_basis':extra.tax_basis,'datum_fakture':extra.invoice_date,'datum_dospeca':due.isoformat(),
            'napomena':body.napomena,'key':extra.key,'explicit_approval':extra.explicit_approval,
            'expected_fingerprint':extra.expected_fingerprint}

async def run(supa,uid,body,approve):
    outputs.require(uid);data=payload(body,approve)
    await asyncio.to_thread(outputs.matter,supa,uid,body.predmet_id)
    try:
        result=await asyncio.to_thread(lambda:supa.rpc('matter_invoice_atomic',{'p_actor':uid,'p_body':data,'p_approve':approve}).execute())
    except Exception as exc:
        # Safe DB codes only. No SQL/arguments, credentials or provider body in UI.
        code=re.search(r'OUTPUT10_[A-Z_]+',str(exc))
        if code:
            name=code.group()
            if name in ('OUTPUT10_ROLE_DENIED','OUTPUT10_CASE_DENIED','OUTPUT10_FINANCE_DENIED'):
                raise HTTPException(403,'Ovlašćenje za ovu finansijsku radnju nije potvrđeno.') from None
            raise HTTPException(409,'Obračun ili podaci za izdavanje nisu potvrđeni ('+name+'). Osvežite pregled.') from None
        if approve:
            # Unknown commit response: only read this owner/key, never issue again.
            try:
                await asyncio.to_thread(outputs.matter,supa,uid,body.predmet_id)
                r=await asyncio.to_thread(lambda:supa.table('fakture').select('*').eq('user_id',uid).eq('predmet_id',body.predmet_id).eq('output10_key',data['key']).maybe_single().execute())
                row=r.data if r else None
                if row and row.get('output10_request')=={k:v for k,v in data.items() if k!='key'}:
                    return {'faktura':row,'replay':True,'readback_after_unknown':True}
            except Exception:
                pass
        raise HTTPException(503,'Ishod baze nije potvrđen. Proverite sačuvanu fakturu pre ponavljanja. Ništa nije poslato.') from None
    value=result.data
    if not isinstance(value,dict) or (approve and not isinstance(value.get('faktura'),dict)):
        raise HTTPException(503,'Odgovor finansijskog upisa nije potvrđen.')
    outputs.require(uid)
    await asyncio.to_thread(outputs.matter,supa,uid,body.predmet_id)
    return value

def pdf(faktura):
    """Existing invoice PDF route, immutable new-mode snapshot; no external assets."""
    import io
    from html import escape
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer
    snap=faktura['output10_snapshot'];buf=io.BytesIO();styles=getSampleStyleSheet()
    story=[]
    def line(value):story.append(Paragraph(escape(str(value)),styles['Normal']));story.append(Spacer(1,5))
    def amount(value):return format(Decimal(str(value)),',.2f').replace(',','X').replace('.',',').replace('X','.')+' RSD'
    if snap['tax_basis'].startswith('SYNTHETIC'):line('SYNTHETIC LAB — nije stvarna faktura')
    line('Faktura '+faktura['broj_fakture']);line('ID '+str(faktura['id']))
    line('Predmet '+snap['matter_name']+' · '+snap['matter_id'])
    line('Izdavalac: '+snap['issuer']['name']+' · PIB '+snap['issuer']['pib'])
    line(snap['issuer']['address']+' · '+snap['issuer']['city'])
    line('Klijent: '+snap['client']['name']+' · '+snap['client']['address'])
    line('Datum: '+snap['invoice_date']+' · Dospeće: '+snap['due_date'])
    for item in snap['entries']:line(item['opis']+' · '+amount(item['iznos_rsd']))
    line('Osnovica: '+amount(faktura['iznos_bez_pdv']))
    line('PDV: '+amount(faktura['pdv_iznos']));line('Ukupno: '+amount(faktura['iznos_sa_pdv']))
    line('Status: '+faktura['status']);line('Osnov PDV: '+snap['tax_basis'])
    if snap.get('note'):line(snap['note'])
    SimpleDocTemplate(buf,pagesize=A4).build(story)
    return buf.getvalue()
