"""Independent expected business records; not derived from exporter TABLES."""
import io,json
from zipfile import ZipFile
from pathlib import Path
import pytest
from tests.test_output10_archive import case_files,P
from tests.output10_harness import E,ROOT,flow,sha
from tests.ns005_harness import zaglavlje
EXPECTED=json.loads((ROOT/'closure_expected.json').read_text(encoding='utf-8'))
LINKED_LAYOUT=json.loads((ROOT/'linked_originals_expected.json').read_text(encoding='utf-8'))

def verify_archive(z):
    manifest=json.loads(z.read('manifest.json'))
    expected={'manifest.json','predmet.json','zapisi/intake_jobs.json'}|{'zapisi/'+t+'.json' for t in EXPECTED['archive_record_types']+LINKED_LAYOUT['new_categories']}|{
        'originali/'+d['id']+'--dokaz.pdf' for d in E['originals']+[EXPECTED['manual_original']]}
    assert set(z.namelist())==expected and len(z.namelist())==len(expected)
    assert set(x['path'] for x in manifest['files'])==expected-{'manifest.json'}
    for record in manifest['files']:
        assert sha(z.read(record['path']))==record['sha256'] and len(z.read(record['path']))==record['bytes']
    for table,count in EXPECTED['record_counts'].items():
        rows=json.loads(z.read('zapisi/'+table+'.json'));assert len(rows)==count
        if table in EXPECTED['expected_records']:assert sorted(x['id'] for x in rows)==sorted(EXPECTED['expected_records'][table])
    for table in LINKED_LAYOUT['new_categories']:assert json.loads(z.read('zapisi/'+table+'.json'))==[]
    whole=b'\n'.join(z.read(n) for n in z.namelist())
    assert all(x.encode() not in whole for x in EXPECTED['forbidden'])
    assert all(x.encode() in whole for x in EXPECTED['must_preserve'])

@pytest.fixture
def populated(case_files):
    c,b,mp=case_files
    uid=E['owner_x'];mid=E['matter_a'];ids=EXPECTED['expected_records']
    b.tabele['predmet_istorija']=[{'id':ids['predmet_istorija'][0],'predmet_id':mid,'user_id':uid,'pitanje':'SYNTHETIC question','odgovor':'SYNTHETIC HUMAN DECISION'}]
    b.tabele['case_actions']=[{'id':ids['case_actions'][0],'predmet_id':mid,'tip':'PRIBAVITI_DOKAZ','razlog':'SYNTHETIC EXPECTED SUPPLEMENT','status':'open','dokaz':{'document_id':E['originals'][0]['id']},'dedupe_key':'synthetic-case-action'}]
    b.tabele['zadaci']=[{'id':ids['zadaci'][0],'predmet_id':mid,'kreirao_uid':uid,'kancelarija_id':E['office_x'],'naziv':'SYNTHETIC TASK','status':'ceka','opis':'SYNTHETIC EXPECTED SUPPLEMENT'}]
    b.tabele['predmet_dokazi']=[{'id':ids['predmet_dokazi'][0],'predmet_id':mid,'user_id':uid,'dokument_id':E['originals'][0]['id'],'tvrdnja':'SYNTHETIC FACT','kategorija':'cinjenica','deleted_at':None}]
    b.tabele['timer_sessions']=[{'id':ids['timer_sessions'][0],'predmet_id':mid,'user_id':uid,'opis':'SYNTHETIC WORK','aktivan':False,'trajanje_s':90}]
    return c,b,mp

def get_zip(c):
    context=c.get(P,headers=zaglavlje('A'));assert context.status_code==200,context.text
    r=c.post(P,headers=zaglavlje('A'),json={'snapshot':context.json()['snapshot']});assert r.status_code==200,r.text
    return r,ZipFile(io.BytesIO(r.content))

def test_business_module_records_not_silently_missing(populated):
    c,b,mp=populated;r,z=get_zip(c)
    with z:
        for table in ('predmet_istorija','case_actions','zadaci','predmet_dokazi','timer_sessions'):
            records=json.loads(z.read('zapisi/'+table+'.json'))
            assert [x['id'] for x in records]==EXPECTED['expected_records'][table]


def test_complete_claim_requires_the_current_closed_catalog(populated):
    c,b,mp=populated
    response=c.get(P,headers=zaglavlje('A'))
    assert response.status_code==200
    assert response.json()['complete'] is True
    assert response.json()['scope_version']=='complete_authorized_case_v2'
    original=b.rpc_impl['matter_archive_catalog']
    b.rpc_impl['matter_archive_catalog']=lambda db,p:[{**r,'relation_closure_version':1} for r in original(db,p)]
    assert c.get(P,headers=zaglavlje('A')).status_code==503

def test_manual_upload_original_uses_exact_saved_bytes(populated):
    c,b,mp=populated
    from routers.smart_intake import _encrypt
    source=EXPECTED['manual_original'];path=E['owner_x']+'/'+E['matter_a']+'/synthetic-original.pdf'
    b.storage.sadrzaj[('intake-dokumenti',path)]=_encrypt((ROOT/source['input_file']).read_bytes())
    b.tabele['predmet_dokumenti'].append({'id':source['id'],'user_id':E['owner_x'],'predmet_id':E['matter_a'],
      'naziv_fajla':source['name'],'storage_path':path,'source_intake_job_id':None})
    r,z=get_zip(c)
    with z:
        verify_archive(z)
        manifest=json.loads(z.read('manifest.json'));items=manifest['originals']
        assert len(items)==EXPECTED['originals_in_this_probe']
        manual=next(x for x in items if x['id']==source['id'])
        assert z.read(manual['path'])==(ROOT/source['input_file']).read_bytes()
        assert manual['sha256']==source['sha256']

@pytest.mark.parametrize('fault',['missing','same_count_replacement'])
def test_independent_manifest_rejects_corrupted_copy(populated,fault):
    c,b,mp=populated
    from routers.smart_intake import _encrypt
    m=EXPECTED['manual_original'];path=E['owner_x']+'/'+E['matter_a']+'/synthetic-original.pdf'
    b.storage.sadrzaj[('intake-dokumenti',path)]=_encrypt((ROOT/m['input_file']).read_bytes())
    b.tabele['predmet_dokumenti'].append({'id':m['id'],'user_id':E['owner_x'],'predmet_id':E['matter_a'],'naziv_fajla':m['name'],'storage_path':path})
    r,z=get_zip(c)
    with z:
        broken=io.BytesIO()
        with ZipFile(broken,'w') as dst:
            for name in z.namelist():
                raw=z.read(name)
                if name=='zapisi/case_actions.json':
                    if fault=='missing':continue
                    rows=json.loads(raw);rows[0]['id']='00000000-0010-4000-8000-000000009999';raw=json.dumps(rows).encode()
                dst.writestr(name,raw)
    with ZipFile(io.BytesIO(broken.getvalue())) as bad:
        with pytest.raises(AssertionError):verify_archive(bad)

@pytest.mark.parametrize('table',EXPECTED['must_block_nonempty_unqualified'])
def test_unqualified_nonempty_module_prevents_whole_case_claim(populated,table):
    c,b,mp=populated
    b.tabele[table]=[{'id':'00000000-0010-4000-8000-000000000799','predmet_id':E['matter_a'],'user_id':E['owner_x']}]
    r=c.get(P,headers=zaglavlje('A'))
    assert r.status_code==409 and table in r.text

def test_more_than_one_page_preserves_all_expected_ids(populated):
    c,b,mp=populated
    expected=['00000000-0010-4000-8000-'+str(i).zfill(12) for i in range(801,924)]
    b.tabele['predmet_beleske']=[{'id':i,'user_id':E['owner_x'],'predmet_id':E['matter_a'],'sadrzaj':'SYNTHETIC PAGE '+i} for i in expected]
    r,z=get_zip(c)
    with z:assert [x['id'] for x in json.loads(z.read('zapisi/predmet_beleske.json'))]==expected

def test_nested_module_metadata_cannot_export_credentials_or_prompts(populated):
    c,b,mp=populated
    b.tabele['case_actions'][0]['dokaz'].update(system_prompt='SYNTHETIC_SYSTEM_PROMPT_DO_NOT_EXPORT',
      nested={'Authorization':'SYNTHETIC_CREDENTIAL','storage_url':'SYNTHETIC_PRIVATE_STORAGE_URL'})
    r,z=get_zip(c)
    with z:
        contents=b'\n'.join(z.read(n) for n in z.namelist())
        for forbidden in ('SYNTHETIC_SYSTEM_PROMPT_DO_NOT_EXPORT','SYNTHETIC_CREDENTIAL','SYNTHETIC_PRIVATE_STORAGE_URL'):
            assert forbidden.encode() not in contents
        assert E['originals'][0]['id'].encode() in z.read('zapisi/case_actions.json')
