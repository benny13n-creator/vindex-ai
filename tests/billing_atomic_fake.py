"""Named RPC double for existing route tests; NOT PostgreSQL or RLS proof.

Stores one all-or-nothing response instead of emulating separate HTTP writes.
The real canonical SQL and process boundaries are qualified independently.
"""
import copy
from datetime import date,timedelta,datetime,timezone
from decimal import Decimal,ROUND_HALF_UP
from uuid import uuid4

def atomic(db,p):
    with db._billing_lock:
        uid=p['p_actor'];key=p['p_key'];body=p['p_body'];mid=body['predmet_id'];tables=copy.deepcopy(db.tabele)
        def deny(code):raise RuntimeError('BILLING_ATOMIC_'+code)
        if not any(r.get('id')==mid and r.get('user_id')==uid and not r.get('brisanje_zapoceto') for r in tables.get('predmeti',[])):deny('CASE_DENIED')
        known=next((r for r in tables.get('fakture',[]) if r.get('user_id')==uid and r.get('billing_request_key')==key),None)
        if known:
            if known.get('billing_request')!=body:deny('KEY_CONFLICT')
            return {'faktura':known,'stavke':len(known['billing_snapshot']['entries']),'replay':True}
        if p['p_readonly']:return None
        ids=body['entry_ids']
        if len(ids)!=len(set(ids)) or not 1<=len(ids)<=100:deny('ENTRIES_INVALID')
        rows=[r for r in tables.get('billing_entries',[]) if r.get('user_id')==uid and r.get('id') in ids]
        if len(rows)!=len(ids):deny('ENTRIES_NOT_FOUND')
        if any(r.get('predmet_id')!=mid for r in rows):deny('CASE_MISMATCH')
        if any(r.get('obracunato') or r.get('faktura_id') for r in rows):deny('ENTRIES_BILLED')
        if db.greske.get('billing_entries'):raise db.greske['billing_entries']
        if db.greske.get('fakture'):raise db.greske['fakture']
        year=str(date.today().year);prefix='PRF-' if body['is_proforma'] else '';seqs=[]
        for invoice in tables.get('fakture',[]):
            number=invoice.get('broj_fakture','')
            allowed=number.startswith(year+'/') or body['is_proforma'] and number.startswith('PRF-'+year+'/')
            if invoice.get('user_id')==uid and allowed:
                try:seqs.append(int(number.split('/')[1]))
                except (IndexError,ValueError):pass
        number=prefix+year+'/'+str(max(seqs,default=0)+1).zfill(4)
        base=sum((Decimal(str(r['iznos_rsd'])) for r in rows),Decimal(0)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
        vat=(base*Decimal(body['pdv_stopa'])/100).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
        snap={'schema':1,'matter_id':mid,'office_id':None,'entries':[copy.deepcopy(r) for r in rows],
          'base_rsd':float(base),'vat_rsd':float(vat),'total_rsd':float(base+vat),'currency':'RSD',
          'created_at':datetime.now(timezone.utc).isoformat(),'initial_number':number,'initial_is_proforma':body['is_proforma'],
          'audit_action':'faktura_create','audit_reconciliation_required':True}
        invoice={'id':str(uuid4()),'user_id':uid,**{k:v for k,v in body.items() if k not in ('entry_ids','pdv_stopa')},
          'broj_fakture':number,'status':'nacrt','iznos_bez_pdv':float(base),'pdv_iznos':float(vat),'iznos_sa_pdv':float(base+vat),
          'datum_fakture':date.today().isoformat(),'datum_dospeca':body['datum_dospeca'] or (date.today()+timedelta(days=30)).isoformat(),
          'billing_request_key':key,'billing_request':copy.deepcopy(body),'billing_snapshot':snap,'created_at':snap['created_at']}
        tables.setdefault('fakture',[]).append(invoice)
        for row in rows:row.update(faktura_id=invoice['id'],obracunato=True)
        # Publish the validated transaction at the existing fixture's commit
        # boundary. Other normal-route fixtures retain this table catalog;
        # replacing the catalog made their subsequent reads silently stale.
        # No mutation occurs before all validation and failure hooks complete.
        db.tabele.update(tables)
        return {'faktura':copy.deepcopy(invoice),'stavke':len(rows),'replay':False}

def convert(db,p):
    with db._billing_lock:
        row=next((r for r in db.tabele.get('fakture',[]) if r['id']==p['p_invoice'] and r['user_id']==p['p_actor']),None)
        if row is None:raise RuntimeError('BILLING_ATOMIC_ENTRIES_NOT_FOUND')
        if not row.get('is_proforma'):raise RuntimeError('BILLING_ATOMIC_NOT_PROFORMA')
        year=str(date.today().year)
        numbers=[int(r['broj_fakture'].split('/')[1]) for r in db.tabele.get('fakture',[]) if r.get('user_id')==p['p_actor'] and r.get('broj_fakture','').startswith(year+'/')]
        row.update(is_proforma=False,broj_fakture=year+'/'+str(max(numbers,default=0)+1).zfill(4),status='nacrt',
                   datum_fakture=date.today().isoformat(),datum_dospeca=(date.today()+timedelta(days=30)).isoformat())
        return {'success':True,'novi_broj':row['broj_fakture'],'faktura_id':row['id'],'datum_dospeca':row['datum_dospeca']}
