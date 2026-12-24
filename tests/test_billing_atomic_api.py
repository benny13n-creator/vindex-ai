"""Real ASGI route; explicit DB/Auth doubles, not PG transaction proof."""
import copy
from uuid import uuid4
import pytest
from tests.output10_harness import flow,E
from tests.ns005_harness import zaglavlje

def body(key=None):
    value={'predmet_id':E['matter_a'],'entry_ids':[E['billing']['entry_1']],
      'klijent_naziv':'SYNTHETIC','pdv_stopa':20,'datum_dospeca':'2030-04-09'}
    if key is not None:value['request_key']=key
    return value

@pytest.fixture
def ordinary(flow):
    c,b,mp=flow;mp.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','0')
    b.tabele['billing_entries']=[{'id':E['billing']['entry_1'],'user_id':E['owner_x'],'predmet_id':E['matter_a'],
      'opis':'SYNTHETIC work','iznos_rsd':1200.50,'obracunato':False,'faktura_id':None}]
    b.tabele['fakture']=[]
    return c,b,mp

def test_ordinary_off_creates_one_draft_and_explicit_key_replays(ordinary):
    c,b,mp=ordinary;request=body(str(uuid4()))
    first=c.post('/billing/faktura',headers=zaglavlje('A'),json=request)
    assert first.status_code==200,first.text
    row=first.json()['faktura'];assert row['status']=='nacrt' and row['iznos_sa_pdv']==1440.60
    again=c.post('/billing/faktura',headers=zaglavlje('A'),json=request)
    assert again.status_code==200 and again.json()['replay'] and again.json()['faktura']['id']==row['id']
    assert len(b.tabele['fakture'])==1 and b.tabele['billing_entries'][0]['faktura_id']==row['id']
    assert not any(x['radnja']=='delete' for x in b.dnevnik)

def test_key_conflict_and_legacy_repeat_never_make_second_invoice(ordinary):
    c,b,mp=ordinary;request=body(str(uuid4()))
    assert c.post('/billing/faktura',headers=zaglavlje('A'),json=request).status_code==200
    assert c.post('/billing/faktura',headers=zaglavlje('A'),json={**request,'napomena':'CHANGED'}).status_code==409
    assert c.post('/billing/faktura',headers=zaglavlje('A'),json=body()).status_code==409
    assert len(b.tabele['fakture'])==1

def test_lost_commit_reply_uses_one_exact_read_without_write_retry(ordinary):
    c,b,mp=ordinary;original=b.rpc_impl['billing_invoice_atomic'];calls=[]
    def lose(db,params):
        calls.append(params['p_readonly']);value=original(db,params)
        if not params['p_readonly']:raise TimeoutError('SYNTHETIC committed response lost')
        return value
    b.rpc_impl['billing_invoice_atomic']=lose
    r=c.post('/billing/faktura',headers=zaglavlje('A'),json=body(str(uuid4())))
    assert r.status_code==200 and r.json()['readback_after_unknown']
    assert calls==[False,True] and len(b.tabele['fakture'])==1
    assert b.tabele['billing_entries'][0]['faktura_id']==r.json()['faktura']['id']

def test_missing_protocol_is_fail_closed_without_old_multi_write_fallback(ordinary):
    c,b,mp=ordinary;b.rpc_impl.pop('billing_invoice_atomic')
    r=c.post('/billing/faktura',headers=zaglavlje('A'),json=body())
    assert r.status_code==503 and b.tabele['fakture']==[] and not b.tabele['billing_entries'][0]['obracunato']
    assert not any(x['radnja'] in ('insert','update','delete') and x['tabela'] in ('fakture','billing_entries') for x in b.dnevnik)

@pytest.mark.parametrize('fault',['foreign','missing','duplicate','other_case'])
def test_bad_entry_set_has_no_partial_effect(ordinary,fault):
    c,b,mp=ordinary;request=body(str(uuid4()));row=b.tabele['billing_entries'][0]
    if fault=='foreign':row['user_id']=E['owner_y']
    elif fault=='missing':b.tabele['billing_entries']=[]
    elif fault=='duplicate':request['entry_ids']*=2
    else:row['predmet_id']=E['matter_b']
    before=copy.deepcopy(b.tabele['billing_entries'])
    assert c.post('/billing/faktura',headers=zaglavlje('A'),json=request).status_code in (400,404,422)
    assert b.tabele['fakture']==[] and b.tabele['billing_entries']==before
