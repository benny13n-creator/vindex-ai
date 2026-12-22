"""One private canary owner; real ASGI, synthetic Auth/DB/Storage doubles."""
import pytest
from tests.output10_harness import flow,E,path
from tests.ns005_harness import zaglavlje
from tests.test_output10_invoice import request as invoice_request
from tests.test_output10_archive import case_files,P

ENV='VINDEX_MATTER_OUTPUTS_TEST_USER_ID'

@pytest.mark.parametrize('value',[None,'','*',E['owner_x']+','+E['owner_y'],'not-a-user'])
def test_missing_or_invalid_single_owner_closes_context_before_database(flow,value):
    c,b,mp=flow
    if value is None:mp.delenv(ENV,raising=False)
    else:mp.setenv(ENV,value)
    import routers.drafting as route
    def denied():raise AssertionError('CANARY_MUST_DENY_BEFORE_DATABASE')
    mp.setattr(route,'_get_supa',denied)
    r=c.get(path()+'/izvoz',headers=zaglavlje('A'))
    assert r.status_code==200 and r.json()=={'enabled':False}

def test_other_authenticated_owner_cannot_enable_feature_with_own_case(flow):
    c,b,mp=flow;mp.setenv(ENV,E['owner_x'])
    import routers.data_export as route
    def denied():raise AssertionError('FOREIGN_CANARY_DATABASE')
    mp.setattr(route,'_get_supa',denied)
    r=c.get('/api/export/predmet/'+E['matter_y'],headers=zaglavlje('B'))
    assert r.status_code==200 and r.json()=={'enabled':False}

@pytest.mark.parametrize('actor',['B','C'])
def test_non_canary_actor_word_post_is_denied_before_db_factory(flow,actor):
    c,b,mp=flow;mp.setenv(ENV,E['owner_x'])
    import routers.drafting as route
    def denied():raise AssertionError('NON_CANARY_DATABASE_FACTORY')
    mp.setattr(route,'_get_supa',denied)
    from tests.output10_harness import selection
    r=c.post(path()+'/docx-artefakt',headers=zaglavlje(actor),json=selection())
    assert r.status_code==404
    assert not b.tabele['audit_immutable']

def test_only_canary_owner_can_use_explicit_financial_mode(flow):
    c,b,mp=flow;mp.setenv(ENV,E['owner_x'])
    import routers.billing as route
    def denied():raise AssertionError('NON_CANARY_FINANCIAL_DATABASE')
    mp.setattr(route,'_get_supa',denied)
    r=c.post('/billing/faktura',headers=zaglavlje('B'),json=invoice_request(True))
    assert r.status_code==404

def test_plain_legacy_invoice_is_not_redirected_to_output10_by_global_flag(flow):
    c,b,mp=flow;mp.setenv(ENV,E['owner_x'])
    body=invoice_request();body.pop('output10')
    calls=[]
    def ordinary(db,params):
        calls.append(params)
        raise RuntimeError('BILLING_ATOMIC_ENTRIES_NOT_FOUND')
    def forbidden(db,params):raise AssertionError('LEGACY_REDIRECTED_TO_OUTPUT10')
    b.rpc_impl['billing_invoice_atomic']=ordinary;b.rpc_impl['matter_invoice_atomic']=forbidden
    r=c.post('/billing/faktura',headers=zaglavlje('A'),json=body)
    assert r.status_code==404 and r.json()['detail']=='Radnje nisu pronađene.'
    assert len(calls)==1 and calls[0]['p_readonly'] is False
    assert not b.tabele.get('fakture') and not b.tabele['audit_immutable']

def test_revoke_canary_access_after_saved_docx_prevents_read(flow):
    c,b,mp=flow;mp.setenv(ENV,E['owner_x'])
    from tests.test_output10_word import prepare
    saved=prepare(c);assert saved.status_code==200,saved.text
    before=len(b.tabele['audit_immutable'])
    mp.setenv(ENV,E['owner_y'])
    r=c.get('/api/predmeti/'+E['matter_a']+'/izlazi/'+saved.json()['id'],headers=zaglavlje('A'))
    assert r.status_code==404
    assert len(b.tabele['audit_immutable'])==before

@pytest.mark.parametrize('kind',[None,False,True])
def test_archive_explicitly_preserves_legacy_invoice_kind_and_due_date(case_files,kind):
    import io,json
    from zipfile import ZipFile
    c,b,mp=case_files
    b.rpc_impl['matter_invoice_atomic']=lambda db,params:{'enabled':True}
    b.tabele['fakture']=[{'id':'00000000-0010-4000-8000-000000009704','user_id':E['owner_x'],
        'predmet_id':E['matter_a'],'broj_fakture':'SYNTHETIC','status':'nacrt','is_proforma':kind,
        'datum_dospeca':'2030-04-09','iznos_sa_pdv':'1200.50'}]
    preview=c.get(P,headers=zaglavlje('A'));assert preview.status_code==200,preview.text
    result=c.post(P,headers=zaglavlje('A'),json={'snapshot':preview.json()['snapshot']})
    assert result.status_code==200,result.text
    with ZipFile(io.BytesIO(result.content)) as archive:
        saved=json.loads(archive.read('zapisi/fakture.json'))
    assert len(saved)==1 and saved[0]['id']==b.tabele['fakture'][0]['id']
    assert saved[0]['is_proforma'] is kind and saved[0]['datum_dospeca']=='2030-04-09'
    assert saved[0]['iznos_sa_pdv']=='1200.50'

def test_archive_preserves_ordinary_business_snapshot_without_request_protocol(case_files):
    import io,json
    from zipfile import ZipFile
    c,b,mp=case_files
    b.rpc_impl['matter_invoice_atomic']=lambda db,params:{'enabled':True}
    snapshot={'schema':1,'matter_id':E['matter_a'],'currency':'RSD','total_rsd':'2400.90',
      'entries':[{'id':E['billing']['entry_1'],'iznos_rsd':'1200.50'}],'initial_number':'2030/0001'}
    b.tabele['fakture']=[{'id':'00000000-0010-4000-8000-000000009704','user_id':E['owner_x'],
      'predmet_id':E['matter_a'],'broj_fakture':'2030/0001','status':'nacrt','billing_snapshot':snapshot,
      'billing_request_key':'00000000-0010-4000-8000-000000009705','billing_request':{'technical':'DO_NOT_EXPORT_PROTOCOL'}}]
    context=c.get(P,headers=zaglavlje('A'));assert context.status_code==200
    response=c.post(P,headers=zaglavlje('A'),json={'snapshot':context.json()['snapshot']});assert response.status_code==200
    with ZipFile(io.BytesIO(response.content)) as archive:
        row=json.loads(archive.read('zapisi/fakture.json'))[0]
    assert row['billing_snapshot']==snapshot
    assert 'billing_request_key' not in row and 'billing_request' not in row

