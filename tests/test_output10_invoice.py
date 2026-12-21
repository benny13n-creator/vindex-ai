"""ASGI contract and negative controls. PG atomicity is in output10_lab.invoice."""
import copy
import pytest
from fastapi import HTTPException
from routers.billing import FakturaReq
from shared.matter_invoice import choices_response,payload
from tests.output10_harness import flow,E
from tests.ns005_harness import zaglavlje

def request(approve=False):
    extra={'client_id':'00000000-0010-4000-8000-000000000501','tax_basis':'SYNTHETIC ONLY','invoice_date':'2030-03-10'}
    if approve:extra.update(explicit_approval=True,key='00000000-0010-4000-8000-000000000601',expected_fingerprint='d'*64)
    return {'predmet_id':E['matter_a'],'entry_ids':[E['billing']['entry_1'],E['billing']['entry_2']],
            'klijent_naziv':E['client_a'],'pdv_stopa':20,'datum_dospeca':'2030-04-09','output10':extra}

@pytest.mark.parametrize('value',[None,[],{}, {'enabled':True}, {'enabled':True,'clients':None,'invoices':[]},
 {'enabled':True,'clients':[],'invoices':[None]}, {'enabled':True,'clients':[{}],'invoices':[]},
 {'enabled':True,'clients':[{'id':'x'}]*101,'invoices':[]}])
def test_unavailable_or_partial_choices_never_become_empty_success(value):
    with pytest.raises(HTTPException) as caught:choices_response(value)
    assert caught.value.status_code==503

def test_valid_empty_choices_are_distinct_from_unavailable():
    value={'enabled':True,'clients':[],'invoices':[]}
    assert choices_response(value)==value

def test_output10_off_is_read_write_closed_before_database(flow):
    c,b,mp=flow;mp.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','0')
    b.greske['predmeti']=AssertionError('OFF must not query')
    assert c.get('/billing/predmet/'+E['matter_a']+'/izdavanje',headers=zaglavlje('A')).json()=={'enabled':False}
    for route in ('/billing/faktura','/billing/faktura/pregled'):
        assert c.post(route,headers=zaglavlje('A'),json=request(True)).status_code==404
    assert c.get('/billing/report/faktura/x.csv',params={'predmet_id':E['matter_a']},headers=zaglavlje('A')).status_code==404
    assert not b.dnevnik

def test_preview_off_does_not_construct_database_client(flow):
    c,b,mp=flow;mp.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','0')
    import routers.billing as router
    def forbidden():raise AssertionError('OFF_DATABASE_FACTORY_CALLED')
    mp.setattr(router,'_get_supa',forbidden)
    assert c.post('/billing/faktura/pregled',headers=zaglavlje('A'),json=request()).status_code==404

def test_no_approval_no_financial_effect(flow):
    c,b,mp=flow
    assert c.post('/billing/faktura',headers=zaglavlje('A'),json=request()).status_code==409
    assert not b.tabele.get('fakture') and not b.dnevnik

@pytest.mark.parametrize('committed',[False,True])
def test_unknown_db_outcome_reads_key_once_never_reissues(flow,committed):
    c,b,mp=flow;body=request(True);data=payload(FakturaReq.model_validate(body),True);calls=[]
    def rpc(db,params):
        calls.append(copy.deepcopy(params))
        if committed:
            db.tabele['fakture']=[{'id':'00000000-0010-4000-8000-000000000701','user_id':E['owner_x'],
              'predmet_id':E['matter_a'],'output10_key':data['key'],'output10_request':{k:v for k,v in data.items() if k!='key'},
              'output10_snapshot':{'approved_at':'2030-03-10T08:00:00Z','fingerprint':'d'*64},'status':'izdata'}]
        raise TimeoutError('SYNTHETIC DB response unknown')
    b.rpc_impl['matter_invoice_atomic']=rpc
    r=c.post('/billing/faktura',headers=zaglavlje('A'),json=body)
    assert len(calls)==1
    if committed:
        assert r.status_code==200,r.text
        assert r.json()['readback_after_unknown'] and r.json()['audit_confirmed']
        assert len(b.tabele['fakture'])==1
    else:
        assert r.status_code==503 and not b.tabele.get('fakture')
