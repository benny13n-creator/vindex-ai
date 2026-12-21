"""Mandatory #10 invoice gate, explicit invocation while the writer is blocked.

pytest -q tests/output10_invoice_boundary_probe.py
This RED is not a PostgreSQL/process-crash proof and must not be counted as PASS.
It preserves the canonical writer's observed handling of a lost insert response.
"""
import copy
import json
import os
from pathlib import Path
import pytest
from tests.output10_harness import flow,E
from tests.ns005_harness import zaglavlje

def test_invoice_lost_insert_ack_requires_atomic_recovery(flow):
    c,b,mp=flow
    b.tabele['billing_entries']=[{'id':E['billing']['entry_1'],'user_id':E['owner_x'],
      'predmet_id':E['matter_a'],'iznos_rsd':1200.50,'obracunato':False,'faktura_id':None}]
    b.tabele['fakture']=[]
    import routers.billing as billing
    original=billing._db
    async def lost_ack(call):
        result=await original(call)
        if b.tabele['fakture'] and not any(x['obracunato'] for x in b.tabele['billing_entries']):
            raise TimeoutError('SYNTHETIC response lost after invoice insert')
        return result
    mp.setattr(billing,'_db',lost_ack)
    try:
        c.post('/billing/faktura',headers=zaglavlje('A'),json={'predmet_id':E['matter_a'],
          'entry_ids':[E['billing']['entry_1']],'klijent_naziv':E['client_a'],'pdv_stopa':20,
          'datum_dospeca':'2030-04-09'})
    except TimeoutError:
        pass
    observed={'phase':'AFTER_INSERT_COMMIT_BEFORE_ENTRY_LINK','boundary':'ASGI/DB double, not real process crash',
      'invoices':len(b.tabele['fakture']),'linked_entries':sum(bool(x.get('faktura_id')) for x in b.tabele['billing_entries']),
      'billed_entries':sum(x['obracunato'] for x in b.tabele['billing_entries']),
      'atomic_recovery_expected':True,'production_incident_claimed':False}
    if os.environ.get('NIGHT01_OUTPUT10_EVIDENCE'):
        (Path(os.environ['NIGHT01_OUTPUT10_EVIDENCE'])/'invoice-RED.json').write_text(json.dumps(observed,indent=2)+'\n')
    assert (observed['invoices'],observed['linked_entries']) in ((0,0),(1,1)),observed
