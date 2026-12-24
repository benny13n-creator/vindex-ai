"""Mandatory ordinary invoice lost-ack contract, retained from the saved RED.

pytest -q tests/output10_invoice_boundary_probe.py
This ASGI/RPC-double proof is separate from real PG/process-crash evidence.
The new double commits both header/links, loses the reply, and requires one
authoritative read with the same key; zero work cannot satisfy this assertion.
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
    atomic=b.rpc_impl['billing_invoice_atomic'];atomic_calls=[]
    def committed_reply_lost(db,params):
        atomic_calls.append(params['p_readonly'])
        value=atomic(db,params)
        if not params['p_readonly']:
            raise TimeoutError('SYNTHETIC response lost after atomic invoice commit')
        return value
    b.rpc_impl['billing_invoice_atomic']=committed_reply_lost
    async def lost_ack(call):
        result=await original(call)
        if b.tabele['fakture'] and not any(x['obracunato'] for x in b.tabele['billing_entries']):
            raise TimeoutError('SYNTHETIC response lost after invoice insert')
        return result
    mp.setattr(billing,'_db',lost_ack)
    try:
        response=c.post('/billing/faktura',headers=zaglavlje('A'),json={'predmet_id':E['matter_a'],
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
    # The old pre-transaction path still fails the assertion above. The new
    # path must actually commit and lose its reply, not pass by doing nothing.
    assert atomic_calls==[False,True]
    assert response.status_code==200 and response.json()['readback_after_unknown']
    assert (observed['invoices'],observed['linked_entries'],observed['billed_entries'])==(1,1,1)
