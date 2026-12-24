"""RPC/HTTP boundary contracts; transaction proof is the separate real PG LAB."""
import asyncio,copy
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import HTTPException
from shared import billing_recurring as r
from tests.test_output10_archive import case_files,P
from tests.output10_harness import flow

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
    assert 'Proverite postojecu fakturu' in failure.value.detail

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

def test_case_archive_preserves_recurring_identity_without_other_case_or_owner(case_files):
    import io,json
    from zipfile import ZipFile
    from tests.output10_harness import E
    from tests.ns005_harness import zaglavlje
    client,db,mp=case_files
    rows=[]
    for n,mid,owner in ((1,E['matter_a'],E['owner_x']),(2,E['matter_b'],E['owner_x']),(3,E['matter_y'],E['owner_y'])):
        rows.append({'id':f'00000000-0010-4000-8000-00000000950{n}','user_id':owner,'predmet_id':mid,
          'broj_fakture':f'2030/000{n}','klijent_naziv':'SYNTHETIC recurring '+str(n),'status':'nacrt',
          'iznos_bez_pdv':0.15,'pdv_iznos':0.01,'iznos_sa_pdv':0.16,
          'datum_fakture':None,'datum_dospeca':None,'is_proforma':None,'klijent_adresa':None,'klijent_pib':None,
          'napomena':None,'created_at':None,'updated_at':None,'output10_snapshot':None,'billing_snapshot':None,
          'recurring_template_id':f'00000000-0010-4000-8000-00000000960{n}','recurring_period':'2030-01-31'})
    db.tabele['fakture']=copy.deepcopy(rows)
    def finance_choices(db,p):
        assert set(p)=={'p_actor','p_body','p_approve'} and p['p_approve'] is False
        assert p['p_body'].get('mode')=='choices'
        mid=p['p_body']['predmet_id'];actor=p['p_actor']
        matter=next((r for r in db.tabele['predmeti'] if r['id']==mid and r['user_id']==actor),None)
        enabled=bool(matter and any(r['id']==matter['kancelarija_id'] and r['admin_uid']==actor for r in db.tabele['kancelarije']))
        return {'enabled':enabled}
    db.rpc_impl['matter_invoice_atomic']=finance_choices # named authority double; real PG proof is separate
    from shared.matter_archive import TABLES
    columns=TABLES['fakture']
    mp.setitem(TABLES,'fakture',','.join(c for c in columns.split(',') if c not in ('recurring_template_id','recurring_period')))
    assert client.get(P,headers=zaglavlje('A')).status_code==409 # old projection cannot claim complete new rows
    mp.setitem(TABLES,'fakture',columns)
    context=client.get(P,headers=zaglavlje('A'));assert context.status_code==200,context.text
    response=client.post(P,headers=zaglavlje('A'),json={'snapshot':context.json()['snapshot']})
    assert response.status_code==200,response.text
    with ZipFile(io.BytesIO(response.content)) as archive:
        actual=json.loads(archive.read('zapisi/fakture.json'))
        assert actual==[rows[0]]
        for row in rows[1:]:assert row['id'].encode() not in b'\n'.join(archive.read(p) for p in archive.namelist())
    assert db.tabele['fakture']==rows
