"""Canonical FK histories discovered by real SQL176, not optional categories."""
import io,json
from uuid import UUID,uuid5
from zipfile import ZipFile
import pytest
from tests.output10_harness import E,flow
from tests.test_output10_archive import case_files,P
from tests.test_output10_module_readers import modules
from tests.test_output10_reasoning_readers import reasoning
from tests.test_output10_scope_review import install_parent_catalog
from tests.ns005_harness import zaglavlje

NAMES=('portal_status_log','predmet_issue_labels','predmet_contradictions','predmet_contradiction_claims')
IDS={name:'00000000-0010-4000-8000-'+str(6906+i).zfill(12) for i,name in enumerate(NAMES)}

def populate_parent_history(case_files):
    c,b,mp=case_files;mid=E['matter_a']
    def uid(label):return str(uuid5(UUID(mid),label))
    rows={
      'portal_status_log':{'id':IDS['portal_status_log'],'praceni_predmet_id':uid('praceni_predmeti'),
        'user_id':E['owner_x'],'status_tekst':'SYNTHETIC retained old court status','status_datum':'2030-03-09'},
      'predmet_issue_labels':{'id':IDS['predmet_issue_labels'],'issue_id':uid('predmet_issues'),
        'label':'SYNTHETIC old issue label','izvor':'advokat'},
      'predmet_contradictions':{'id':IDS['predmet_contradictions'],'issue_id':uid('predmet_issues'),
        'relation_type':'cinjenica_cinjenica','state':'REVIEW_REQUIRED','state_reason':'SYNTHETIC human review'},
      'predmet_contradiction_claims':{'id':IDS['predmet_contradiction_claims'],
        'contradiction_id':IDS['predmet_contradictions'],'dokaz_id':uid('saved-evidence'),
        'claim_identitet':'SYNTHETIC historical claim identity','removed_at':'2030-03-10T00:00:00Z','removed_reason':'NOT_OBSERVED'},
    }
    for name,row in rows.items():b.tabele[name]=[row]
    install_parent_catalog(b,NAMES)
    return rows

@pytest.fixture
def history(modules,reasoning):
    c,b,mp=modules[:3];expected=populate_parent_history((c,b,mp))
    return c,b,mp,expected

@pytest.mark.parametrize('table',NAMES)
def test_history_keeps_old_labels_status_and_removed_claim_membership(history,table):
    c,b,mp,expected=history
    r=c.get(P,headers=zaglavlje('A'));assert r.status_code==200,r.text
    r=c.post(P,headers=zaglavlje('A'),json={'snapshot':r.json()['snapshot']});assert r.status_code==200,r.text
    with ZipFile(io.BytesIO(r.content)) as z:
        assert json.loads(z.read('zapisi/'+table+'.json'))==[expected[table]]

@pytest.mark.parametrize('fault',['foreign_status_owner','foreign_evidence','missing_issue_schema','missing_contradiction_schema'])
def test_history_requires_parent_and_evidence_authority(history,fault):
    c,b,mp,expected=history
    if fault=='foreign_status_owner':b.tabele['portal_status_log'][0]['user_id']=E['owner_y']
    elif fault=='foreign_evidence':b.tabele['predmet_contradiction_claims'][0]['dokaz_id']=E['originals'][0]['id']
    else:
        missing='predmet_issues' if fault=='missing_issue_schema' else 'predmet_contradictions'
        original=b.rpc_impl['matter_archive_catalog']
        b.rpc_impl['matter_archive_catalog']=lambda db,p:[r for r in original(db,p) if r['table']!=missing]
    r=c.get(P,headers=zaglavlje('A'))
    assert r.status_code==({'foreign_status_owner':403,'foreign_evidence':403}.get(fault,503))
    assert not r.content.startswith(b'PK')
