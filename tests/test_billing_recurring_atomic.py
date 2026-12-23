"""RPC/HTTP boundary contracts; transaction proof is the separate real PG LAB."""
import asyncio,copy
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import HTTPException
from shared import billing_recurring as r

OWNER='00000000-0010-4000-8000-000000000011'
TEMPLATE={'id':'00000000-0010-4000-8000-000000000901','iznos_rsd':0.15,'pdv_procenat':10,
 'predmet_id':'00000000-0010-4000-8000-000000000101','naziv':'SYNTHETIC','opis':'SYNTHETIC','sledeci_datum':'2030-01-31'}

def invoke(monkeypatch,headers,actions):
    calls=[]
    class Client:
        def rpc(self,name,p):
            assert name=='billing_recurring_atomic';calls.append(copy.deepcopy(p))
            def execute():return SimpleNamespace(data=actions[len(calls)-1](p))
            return SimpleNamespace(execute=execute)
    async def audit(*a):return True
    monkeypatch.setattr(r,'confirm_audit',audit)
    def call():return asyncio.run(r.run(Client(),OWNER,dict(TEMPLATE),'SYNTHETIC',SimpleNamespace(headers=headers)))
    return call,calls

def saved(p,replay=False):
    return {'replay':replay,'sledeci_datum':'2030-02-28','faktura':{
      'id':'SYNTHETIC-INVOICE','user_id':OWNER,'broj_fakture':'2030/0001','iznos_bez_pdv':0.15,'iznos_sa_pdv':0.16,
      'recurring_template_id':TEMPLATE['id'],'billing_request_key':p['p_key'],'billing_request':p['p_body']['intent'],
      'billing_snapshot':{'kind':'recurring_template'}}}

def test_existing_calculator_exact_quote_and_one_write(monkeypatch):
    key=str(uuid4());call,calls=invoke(monkeypatch,{'idempotency-key':key,'x-vindex-recurring-period':'2030-01-31'},[saved])
    result=call();assert result['faktura_id']=='SYNTHETIC-INVOICE' and result['iznos_sa_pdv']==0.16
    assert len(calls)==1 and calls[0]['p_readonly'] is False and calls[0]['p_key']==key
    quote=calls[0]['p_body']['quote'];assert (quote['iznos_bez_pdv'],quote['pdv_iznos'],quote['iznos_sa_pdv'])==(0.15,0.01,0.16)

def test_lost_reply_only_one_read_no_repeat_write(monkeypatch):
    def lost(p):raise TimeoutError('SYNTHETIC_LOST_RESPONSE')
    call,calls=invoke(monkeypatch,{'x-vindex-recurring-period':'2030-01-31'},[lost,lambda p:saved(p,True)])
    result=call();assert result['readback_after_unknown'] and result['replay']
    assert [p['p_readonly'] for p in calls]==[False,True] and calls[0]['p_key']==calls[1]['p_key']

def test_unconfirmed_read_is_not_known_empty_write(monkeypatch):
    def lost(p):raise TimeoutError('SYNTHETIC_LOST_RESPONSE')
    call,calls=invoke(monkeypatch,{},[lost,lambda p:None])
    with pytest.raises(HTTPException) as failure:call()
    assert failure.value.status_code==503 and len(calls)==2
    call,calls=invoke(monkeypatch,{},[lambda p:None])
    with pytest.raises(HTTPException) as failure:call()
    assert failure.value.status_code==500 and len(calls)==1

@pytest.mark.parametrize('field,value',[('user_id','FOREIGN'),('billing_request_key',str(uuid4())),
 ('recurring_template_id',str(uuid4())),('billing_request',{}),('id',None),('broj_fakture',None)])
def test_wrong_readback_identity_fails_closed(monkeypatch,field,value):
    def wrong(p):
        result=saved(p);result['faktura'][field]=value;return result
    call,calls=invoke(monkeypatch,{'x-vindex-recurring-period':'2030-01-31'},[wrong])
    with pytest.raises(HTTPException) as failure:call()
    assert failure.value.status_code==503 and len(calls)==1

@pytest.mark.parametrize('headers',[{'idempotency-key':'bad'},{'x-vindex-recurring-period':'2030-02-30'},
 {'x-vindex-recurring-period':'2030-01-31','x-vindex-recurring-revision':'bad'}])
def test_bad_intent_no_rpc(monkeypatch,headers):
    call,calls=invoke(monkeypatch,headers,[])
    with pytest.raises(HTTPException) as failure:call()
    assert failure.value.status_code==422 and calls==[]

def test_legacy_client_replay_never_creates_next_period(monkeypatch):
    call,calls=invoke(monkeypatch,{},[lambda p:saved(p,True)])
    with pytest.raises(HTTPException) as failure:call()
    assert failure.value.status_code==409 and len(calls)==1
