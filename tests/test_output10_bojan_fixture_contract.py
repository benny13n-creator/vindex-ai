"""Stable fixture-view contract used by Bojan N1--N7; no real OCR is replaced.

These are the same normal billing routes and lanac fixture, starting at the N5
boundary with an ordinary synthetic matter. PG transaction proof is separate.
"""
import copy
from uuid import uuid4

import pytest
from tests.test_n7_azuriranje_predmeta import lanac,_predmet
from tests.test_osb002_solo_tok import A,solo

@pytest.fixture
def finance_case(lanac):
    client,db=lanac
    stable=db.tabele
    for name in ('billing_entries','fakture','timer_sessions','tarifne_stavke_custom'):
        stable.setdefault(name,[])
    matter=_predmet(client,db)
    entry=client.post('/billing/entries',json={'predmet_id':matter,'opis':'Priprema ročišta','iznos_rsd':6000},headers=A)
    assert entry.status_code==200,entry.text
    body={'predmet_id':matter,'entry_ids':[entry.json()['entry']['id']],'klijent_naziv':'SYNTHETIC','pdv_stopa':20}
    return client,db,stable,body

def test_bojan_n5_same_fixture_view_contains_returned_invoice(finance_case):
    client,db,stable,body=finance_case
    response=client.post('/billing/faktura',json=body,headers=A)
    assert response.status_code==200,response.text
    invoice=response.json()['faktura']
    current=[r for r in db.tabele['fakture'] if r['id']==invoice['id']]
    previous=[r for r in stable['fakture'] if r['id']==invoice['id']]
    print({'same_mapping':db.tabele is stable,'current_matches':len(current),
           'stable_matches':len(previous),'returned_id':invoice['id'],'http':response.status_code})
    assert len(current)==1,'RETURNED_INVOICE_NOT_COMMITTED_TO_FIXTURE'
    assert len(previous)==1,'RETURNED_INVOICE_ABSENT_FROM_STABLE_FIXTURE_VIEW'
    assert previous[0]['iznos_sa_pdv']==7200
    # The historical route contract remains readable through its usual ID.
    saved=client.get('/billing/faktura',headers=A)
    assert saved.status_code==200 and invoice['id'] in saved.text

def test_atomic_commit_keeps_view_and_explicit_replay_identity(finance_case):
    client,db,stable,body=finance_case
    body={**body,'request_key':str(uuid4())}
    first=client.post('/billing/faktura',json=body,headers=A)
    again=client.post('/billing/faktura',json=body,headers=A)
    assert first.status_code==again.status_code==200,(first.text,again.text)
    assert first.json()['faktura']['id']==again.json()['faktura']['id']
    assert first.json()['faktura']['broj_fakture']==again.json()['faktura']['broj_fakture']
    assert again.json()['replay'] is True
    assert db.tabele is stable and len(stable['fakture'])==1
    assert stable['billing_entries'][0]['faktura_id']==first.json()['faktura']['id']
    assert stable['billing_entries'][0]['obracunato'] is True

def test_atomic_validation_failure_does_not_publish_snapshot(finance_case):
    client,db,stable,body=finance_case
    before=copy.deepcopy(stable)
    db.greske['billing_entries']=RuntimeError('SYNTHETIC_LINK_FAILURE')
    response=client.post('/billing/faktura',json={**body,'request_key':str(uuid4())},headers=A)
    assert response.status_code==503
    assert db.tabele is stable
    assert stable['fakture']==before['fakture']
    assert stable['billing_entries']==before['billing_entries']

