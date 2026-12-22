"""One nonempty case across all executable groups; frozen independent oracle.

Real ASGI/ZIP/original bytes; Auth, RPC, DB and Storage are named test doubles.
The legacy table without an original is a separate mandatory rejection probe.
"""
import copy,io,json
from zipfile import ZipFile
import pytest
from tests.output10_harness import E,ROOT,flow,sha
from tests.test_output10_archive import case_files,P
from tests.ns005_harness import zaglavlje
from tests.test_output10_module_readers import modules
from tests.test_output10_office_readers import office
from tests.test_output10_intake_readers import intake
from tests.test_output10_reasoning_readers import reasoning
from tests.test_output10_final_readers import final
from tests.test_output10_linked_originals import linked
from tests.test_output10_case_closure import populated
from tests.test_output10_related_readers import related
from tests.test_output10_parent_history import populate_parent_history

ORACLE=json.loads((ROOT/'whole_inventory_expected.json').read_text(encoding='utf-8'))

@pytest.fixture
def whole(case_files):
    c,b,mp=case_files;clients={};links=[]
    # These existing input builders are independent of the frozen identity/
    # count oracle. No exporter registry or application output creates it.
    for build in (populated,modules,office,intake,reasoning,final,linked,related):
        build.__wrapped__(case_files)
        clients.update({r['id']:copy.deepcopy(r) for r in b.tabele.get('klijenti',[])})
        for row in b.tabele.get('predmet_klijenti',[]):
            if row not in links:links.append(copy.deepcopy(row))
    b.tabele['klijenti']=list(clients.values());b.tabele['predmet_klijenti']=links
    populate_parent_history(case_files)
    uid=E['owner_x'];mid=E['matter_a']
    for table,body in {
        'predmet_beleske':{'sadrzaj':'SYNTHETIC human case note'},
        'predmet_hronologija':{'dogadjaj':'SYNTHETIC confirmed deadline','datum':'2030-04-01','vrsta':'rok','stanje':'potvrdjeno'},
        'rocista':{'datum':'2030-04-02','status':'zakazano','napomena':'SYNTHETIC hearing'},
        'predmet_komentari':{'tekst':'SYNTHETIC collaboration comment'},
        'billing_entries':{'opis':'SYNTHETIC recorded work','iznos_rsd':'1200.50','obracunato':False},
    }.items():
        b.tabele[table]=[{'id':ORACLE['ids'][table][0],'user_id':uid,'predmet_id':mid,**body}]
    b.tabele['predmeti'][0]['case_dna']={'cinjenice':['SYNTHETIC retained case history'],'version':2}
    # System/credential categories remain installed and nonempty; they cannot
    # leak just because they carry a case ID. No actual secret is used.
    for table in ORACLE['excluded']:
        b.tabele[table]=[{'id':'SYNTHETIC-'+table,'predmet_id':mid,'user_id':uid,'token':'SYNTHETIC_EXCLUDED_CREDENTIAL'}]
    return c,b,mp

def get_archive(c):
    response=c.get(P,headers=zaglavlje('A'));assert response.status_code==200,response.text
    assert response.json()['complete'] is True
    result=c.post(P,headers=zaglavlje('A'),json={'snapshot':response.json()['snapshot']})
    assert result.status_code==200,result.text
    return result.content

def verify(raw):
    with ZipFile(io.BytesIO(raw)) as z:
        manifest=json.loads(z.read('manifest.json'))
        assert manifest['complete'] is True and manifest['scope']=='complete_authorized_case_v2'
        expected={'manifest.json','predmet.json'}|{'zapisi/'+t+'.json' for t in ORACLE['ids']}
        expected|={r['path'] for r in ORACLE['originals']}
        assert set(z.namelist())==expected and len(z.namelist())==len(expected)
        assert {r['path'] for r in manifest['files']}==expected-{'manifest.json'}
        for table,ids in ORACLE['ids'].items():
            rows=json.loads(z.read('zapisi/'+table+'.json'))
            actual=[r['id'] if table!='predmet_klijenti' else r['klijent_id'] for r in rows]
            assert sorted(actual)==sorted(ids),(table,actual,ids)
        for item in ORACLE['originals']:
            actual=next(r for r in manifest['originals'] if r['id']==item['id'])
            assert actual['path']==item['path'] and actual['sha256']==item['sha256']
            assert sha(z.read(item['path']))==item['sha256']
            assert z.read(item['path'])==(ROOT/item['file']).read_bytes()
        for item in manifest['files']:
            assert sha(z.read(item['path']))==item['sha256'] and len(z.read(item['path']))==item['bytes']
        content=b'\n'.join(z.read(n) for n in z.namelist())
        assert all(x.encode() not in content for x in ORACLE['forbidden'])
        drafts=json.loads(z.read('zapisi/staging_memory.json'))
        assert next(r['tekst'] for r in drafts if r['id']==E['draft_a'])==E['text_revision_2']
        assert json.loads(z.read('predmet.json'))['case_dna']=={'cinjenice':['SYNTHETIC retained case history'],'version':2}
        assert all(not n.startswith(('/', '\\')) and '..' not in n.split('/') for n in z.namelist())

def test_all_nonempty_executable_categories_match_independent_manifest(whole):
    c,b,mp=whole;raw=get_archive(c);verify(raw)
    import os
    if os.environ.get('NIGHT01_OUTPUT10_EVIDENCE'):
        from pathlib import Path
        (Path(os.environ['NIGHT01_OUTPUT10_EVIDENCE'])/'whole-case.zip').write_bytes(raw)

@pytest.mark.parametrize('fault',['missing','same_count_replacement'])
def test_full_oracle_rejects_missing_or_replaced_business_identity(whole,fault):
    c,b,mp=whole;raw=get_archive(c);changed=io.BytesIO()
    with ZipFile(io.BytesIO(raw)) as src,ZipFile(changed,'w') as dst:
        for name in src.namelist():
            data=src.read(name)
            if name=='zapisi/workflow_steps.json':
                if fault=='missing':continue
                rows=json.loads(data);rows[0]['id']='SYNTHETIC-WRONG-STEP';data=json.dumps(rows).encode()
            dst.writestr(name,data)
    with pytest.raises(AssertionError):verify(changed.getvalue())

def test_nonempty_legacy_original_gap_cannot_be_reclassified_as_optional(whole):
    c,b,mp=whole
    b.tabele['uploaded_documents']=[{'id':'00000000-0010-4000-8000-000000006899','user_id':E['owner_x'],
      'predmet_id':E['matter_a'],'naziv_fajla':'dokaz.pdf','tip_fajla':'pdf','extracted_text':'SYNTHETIC retained text'}]
    response=c.get(P,headers=zaglavlje('A'))
    assert response.status_code==409 and 'LEGACY_ORIGINAL_UNAVAILABLE' in response.text
    assert not response.content.startswith(b'PK')

@pytest.mark.parametrize('table',['predmeti','predmet_hronologija','workflow_steps','reasoning_nodes'])
def test_new_unreviewed_business_field_stops_complete_claim(whole,table):
    c,b,mp=whole
    b.tabele[table][0]['synthetic_new_business_field']='SYNTHETIC UNKNOWN CONTENT'
    response=c.get(P,headers=zaglavlje('A'))
    assert response.status_code==409 and 'SYNTHETIC UNKNOWN CONTENT' not in response.text

def test_legal_decision_changed_after_preview_is_not_silently_exported(whole):
    c,b,mp=whole
    response=c.get(P,headers=zaglavlje('A'));assert response.status_code==200
    original=b.rpc_impl['matter_archive_decisions']
    def changed(db,p):
        value=original(db,p);value['rows'][0]['metadata']['napomena']='SYNTHETIC NEW DECISION';return value
    b.rpc_impl['matter_archive_decisions']=changed
    result=c.post(P,headers=zaglavlje('A'),json={'snapshot':response.json()['snapshot']})
    assert result.status_code==409 and not result.content.startswith(b'PK')
