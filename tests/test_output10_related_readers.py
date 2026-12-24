"""Case-bound decision/party/financial history; explicit RPC/Auth doubles."""
import copy,io,json
from zipfile import ZipFile
import pytest
from tests.output10_harness import E,flow
from tests.test_output10_archive import case_files,P
from tests.test_output10_scope_review import install_parent_catalog
from tests.ns005_harness import zaglavlje

UID=E['owner_x'];MID=E['matter_a']
INVOICE='00000000-0010-4000-8000-000000006801'
CLIENT='00000000-0010-4000-8000-000000006802'
DECISION={'id':'00000000-0010-4000-8000-000000006803','seq':1,'user_id':UID,
 'action':'rociste_brisanje_zahtev','resource_type':'rociste','resource_id':'SYNTHETIC-DELETED-HEARING',
 'metadata':{'predmet_id':MID,'napomena':'SYNTHETIC preserved human decision'},'created_at':'2030-03-10T00:00:00Z'}

@pytest.fixture
def related(case_files):
    c,b,mp=case_files
    b.tabele['fakture']=[{'id':INVOICE,'user_id':UID,'predmet_id':MID,'broj_fakture':'SYNTHETIC-1',
      'status':'izdata','iznos_sa_pdv':'2400.90'}]
    b.tabele['klijenti']=[{'id':CLIENT,'user_id':UID,'ime':'SYNTHETIC case party'}]
    b.tabele['predmet_klijenti']=[{'predmet_id':MID,'klijent_id':CLIENT,'uloga':'stranka'}]
    b.tabele['sef_log']=[{'id':'00000000-0010-4000-8000-000000006804','user_id':UID,
      'faktura_id':INVOICE,'sef_status':'greska','greska':'SYNTHETIC PRIVATE TRANSPORT'}]
    b.tabele['email_log']=[{'id':'00000000-0010-4000-8000-000000006805','user_id':UID,
      'faktura_id':INVOICE,'status':'greska','poslato_na':'synthetic@example.invalid'}]
    install_parent_catalog(b,('klijenti','sef_log','email_log','audit_immutable'))
    b.rpc_impl['matter_invoice_atomic']=lambda db,p:{'enabled':True}
    b.rpc_impl['matter_archive_decisions']=lambda db,p:{'projection_version':1,'count':1,'rows':[copy.deepcopy(DECISION)]}
    return c,b,mp

def unpack(c):
    r=c.get(P,headers=zaglavlje('A'));assert r.status_code==200,r.text
    r=c.post(P,headers=zaglavlje('A'),json={'snapshot':r.json()['snapshot']})
    assert r.status_code==200,r.text
    return ZipFile(io.BytesIO(r.content))

def test_related_legal_history_keeps_identity_and_never_claims_delivery(related):
    c,b,mp=related
    with unpack(c) as z:
        assert json.loads(z.read('zapisi/case_decision_audit.json'))==[DECISION]
        assert json.loads(z.read('zapisi/case_parties.json'))==b.tabele['klijenti']
        for name in ('sef_log','email_log'):
            rows=json.loads(z.read('zapisi/'+name+'.json'))
            assert len(rows)==1 and rows[0]['faktura_id']==INVOICE
            assert ('sef_status' if name=='sef_log' else 'status') in rows[0]
        assert b'SYNTHETIC PRIVATE TRANSPORT' not in b''.join(z.read(n) for n in z.namelist())
    assert not any(r['radnja'] in ('insert','update','delete') for r in b.dnevnik)

@pytest.mark.parametrize('fault',['unavailable','count','unknown_action','foreign_actor','technical','duplicate','foreign_case'])
def test_incomplete_or_unscoped_decision_projection_stops_export(related,fault):
    c,b,mp=related
    value={'projection_version':1,'count':1,'rows':[copy.deepcopy(DECISION)]}
    if fault=='unavailable':b.greske['rpc:matter_archive_decisions']=RuntimeError('SYNTHETIC')
    elif fault=='count':value['count']=2
    elif fault=='unknown_action':value['rows'][0]['action']='SYNTHETIC_UNCLASSIFIED'
    elif fault=='foreign_actor':value['rows'][0]['user_id']=E['owner_y']
    elif fault=='technical':value['rows'][0]['action']='login_success'
    elif fault=='duplicate':value['count']=2;value['rows']*=2
    else:value['rows'][0]['metadata']['predmet_id']=E['matter_y']
    b.rpc_impl['matter_archive_decisions']=lambda db,p:value
    r=c.get(P,headers=zaglavlje('A'))
    assert r.status_code in (403,409,503) and not r.content.startswith(b'PK')

def test_financial_denial_precedes_body_read(related):
    c,b,mp=related;observed=[];original=b.table
    def table(name):
        q=original(name);execute=q.execute
        def checked():
            if name=='fakture' and 'iznos_sa_pdv' in q.kol:observed.append(name)
            return execute()
        q.execute=checked;return q
    mp.setattr(b,'table',table)
    b.rpc_impl['matter_invoice_atomic']=lambda db,p:{'enabled':False}
    r=c.get(P,headers=zaglavlje('A'));assert r.status_code==403
    assert observed==[]

def test_related_other_invoice_does_not_enter_case(related):
    c,b,mp=related
    b.tabele['sef_log'].append({**b.tabele['sef_log'][0],'id':'SYNTHETIC-FOREIGN',
      'faktura_id':'SYNTHETIC-OTHER-INVOICE','sef_status':'primljeno'})
    with unpack(c) as z:
        assert len(json.loads(z.read('zapisi/sef_log.json')))==1
