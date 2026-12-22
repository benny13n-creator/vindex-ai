"""#10 review/negative controls. These are NOT whole-case acceptance tests."""
import io
import json
from zipfile import ZipFile
import pytest
from scripts.output10_lab import scope
from tests.output10_harness import E, ROOT, sha, flow
from tests.test_output10_archive import case_files, P
from tests.test_output10_linked_originals import linked
from tests.ns005_harness import zaglavlje


def matrix():
    return json.loads(scope.MATRIX.read_text(encoding='utf-8'))

@pytest.mark.parametrize('path',['routers/rok_odluka.py','migrations/119_contradiction_v2.sql','migrations/057_active_orphaned_tables.sql'])
def test_review_digest_matches_canonical_git_blob_on_windows_and_ubuntu(path):
    import hashlib,subprocess,os
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_CONFIG_')}
    env.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull)
    raw=subprocess.check_output(['git','-c','safe.directory='+str(scope.ROOT),'-C',str(scope.ROOT),'cat-file','blob','HEAD:'+path],env=env)
    assert scope.digest(path)==hashlib.sha256(raw).hexdigest()


def test_all_62_categories_are_classified_without_promoting_qualification():
    result=scope.check()
    assert result['reviewed']==62 and result['companions']==6
    assert result['classifications']=={
        scope.MANDATORY:35,scope.PROJECTION:20,scope.DERIVED:5,
        scope.UNRESOLVED:2}
    assert result['historically_exported_categories']==16
    assert result['implemented_categories']==62 and result['content_readers']==61
    assert result['required_legacy_original_guard']==1
    assert result['not_yet_qualified']=='STATIC_REVIEW_CANNOT_ESTABLISH_EXECUTED_QUALIFICATION'
    assert result['gate1']=='NOT_ESTABLISHED_BY_STATIC_REVIEW'


@pytest.mark.parametrize('table',scope.CATEGORIES)
def test_every_classification_has_current_schema_and_reader_evidence(table):
    data=matrix();row=next(r for r in data['rows'] if r['table']==table)
    assert row['review_reader_sha256']==scope.digest(row['review_reader'])
    assert row['definition_file_sha256']==scope.digest(row['definition'].rsplit(':',1)[0])
    assert row['review_scope_path']
    if row['review_category'] in (scope.MANDATORY,scope.PROJECTION,scope.DERIVED):
        assert row['export_obligation']=='REQUIRED_WITH_CANONICAL_AUTHORITY'
    assert row['review_proof'].startswith('STATIC_CODE_AND_SCHEMA_ONLY')


@pytest.mark.parametrize('fault',['new_category','missing_category','relabel_content',
    'reader_drift','missing_child','unknown_child','parent_scope','original_rule','paper_pass'])
def test_review_itself_fails_on_uncovered_or_falsified_content(fault):
    data=matrix()
    if fault=='new_category':
        data['rows'].append({'table':'synthetic_new_case_content','scope_field':'predmet_id','status':'EXCLUDED_EXPLICIT'})
    elif fault=='missing_category':
        data['rows']=[r for r in data['rows'] if r['table']!='predmet_beleske']
    elif fault=='missing_child':data['companion_paths'].pop()
    elif fault=='unknown_child':data['companion_paths'].append({'table':'synthetic_workflow_notes'})
    elif fault=='paper_pass':
        next(r for r in data['rows'] if r['table']=='workflow_instances')['status']='EXPORTED'
    else:
        row=next(r for r in data['rows'] if r['table']=='predmet_beleske')
        if fault=='relabel_content':row['review_category']=scope.SYSTEM
        elif fault=='reader_drift':row['review_reader_sha256']='0'*64
        elif fault=='parent_scope':row['review_scope_path']='case id alone grants everything'
        else:row['original_rule']='a reconstructed PDF is an original'
    with pytest.raises(ValueError):scope.check(data)


def test_legacy_text_is_not_enough_to_choose_an_original(case_files):
    import fitz
    c,b,mp=case_files
    candidates=[]
    for item in E['originals']:
        raw=(ROOT/item['file']).read_bytes()
        with fitz.open(stream=raw,filetype='pdf') as pdf:
            text='\n'.join(page.get_text() for page in pdf)
        candidates.append((raw,text,sha(raw)))
    assert candidates[0][1]==candidates[1][1] and candidates[0][1].strip()
    assert candidates[0][0]!=candidates[1][0] and candidates[0][2]!=candidates[1][2]
    # Same complete canonical 057 row for either candidate. There is no
    # source_intake_job_id/storage_path/checksum to authorize a match.
    b.tabele['uploaded_documents']=[{
        'id':'00000000-0010-4000-8000-000000006201',
        'user_id':E['owner_x'],'predmet_id':E['matter_a'],
        'naziv_fajla':'dokaz.pdf','tip_fajla':'pdf','extracted_text':candidates[0][1],
        'created_at':'2030-03-10T12:00:00Z'}]
    response=c.get(P,headers=zaglavlje('A'))
    assert response.status_code==409 and 'uploaded_documents' in response.text
    assert not response.content.startswith(b'PK')
    assert 'extracted_text' not in response.text


def test_removed_memory_table_is_not_silently_treated_as_an_empty_cache(case_files):
    c,b,mp=case_files
    b.tabele['vindex_memory']=[{'id':'00000000-0010-4000-8000-000000006202',
        'predmet_id':E['matter_a'],'user_id':E['owner_x'],'sadrzaj':'SYNTHETIC HISTORICAL CASE TEXT'}]
    response=c.get(P,headers=zaglavlje('A'))
    assert response.status_code==200
    result=c.post(P,headers=zaglavlje('A'),json={'snapshot':response.json()['snapshot']})
    assert result.status_code==200,result.text
    with ZipFile(io.BytesIO(result.content)) as archive:
        assert json.loads(archive.read('zapisi/vindex_memory.json'))==b.tabele['vindex_memory']


def test_link_projection_does_not_automatically_include_new_columns(linked):
    c,b,mp=linked
    b.tabele['predmet_klijenti'][0]['internal_access_decision']='SYNTHETIC PRIVATE LINK COLUMN'
    context=c.get(P,headers=zaglavlje('A'));assert context.status_code==409,context.text
    assert 'SYNTHETIC PRIVATE LINK COLUMN' not in context.text
    del b.tabele['predmet_klijenti'][0]['internal_access_decision']
    context=c.get(P,headers=zaglavlje('A'));assert context.status_code==200,context.text
    response=c.post(P,headers=zaglavlje('A'),json={'snapshot':context.json()['snapshot']})
    assert response.status_code==200,response.text
    with ZipFile(io.BytesIO(response.content)) as archive:
        records=json.loads(archive.read('zapisi/predmet_klijenti.json'))
        assert b'SYNTHETIC PRIVATE LINK COLUMN' not in archive.read('zapisi/predmet_klijenti.json')
        assert records==[{'predmet_id':E['matter_a'],'klijent_id':b.tabele['klijenti'][0]['id'],
                         'uloga':'stranka','uloga_klijenta':None,'kreirano':None,'napomena':'SYNTHETIC CASE LINK'}]
    from shared.matter_archive import TABLES
    assert all('*' not in columns for columns in TABLES.values())


def test_unknown_relevant_category_is_rejected_before_archive(case_files):
    c,b,mp=case_files
    b.tabele['synthetic_new_case_content']=[{'id':'00000000-0010-4000-8000-000000006203',
        'predmet_id':E['matter_a'],'user_id':E['owner_x'],'text':'SYNTHETIC UNCLASSIFIED CONTENT'}]
    response=c.get(P,headers=zaglavlje('A'))
    assert response.status_code==409 and 'synthetic_new_case_content' in response.text
    assert 'SYNTHETIC UNCLASSIFIED CONTENT' not in response.text


def test_implemented_closed_catalog_is_separate_from_static_review(linked):
    c,b,mp=linked
    response=c.get(P,headers=zaglavlje('A'))
    assert response.status_code==200 and response.json()['complete'] is True
    assert scope.check()['gate1']=='NOT_ESTABLISHED_BY_STATIC_REVIEW'


def install_parent_catalog(db,names):
    baseline=db.rpc_impl['matter_archive_catalog']
    def metadata(b,params):
        old=baseline(b,params);present={r['table'] for r in old}
        for name in names:
            if name not in present:
                columns=sorted({'id'}|{key for row in b.tabele.get(name,[]) for key in row})
                old.append({'table':name,'columns':columns,'rls':True,'relation_closure_version':2})
        return old
    db.rpc_impl['matter_archive_catalog']=metadata


@pytest.mark.parametrize('table',['intake_audit_log','intake_documents','intake_review_queue',
    'intake_processing_outcomes','intake_job_segments','extracted_entities'])
def test_nonempty_intake_children_cannot_be_silently_omitted(case_files,table):
    c,b,mp=case_files
    job=E['originals'][0]['id'];doc='00000000-0010-4000-8000-000000006221'
    row={'id':'00000000-0010-4000-8000-000000006222',
         'intake_job_id':job,'document_id':doc,'sadrzaj':'SYNTHETIC CHILD CONTENT'}
    if table=='extracted_entities':
        b.tabele['intake_documents']=[{'id':doc,'intake_job_id':job}]
        row.pop('intake_job_id')
        install_parent_catalog(b,('intake_documents',table))
    else:install_parent_catalog(b,(table,))
    b.tabele[table]=[row]
    response=c.get(P,headers=zaglavlje('A'))
    assert response.status_code==409  # undeclared synthetic content column must not be silently dropped
    assert 'SYNTHETIC CHILD CONTENT' not in response.text
    assert not response.content.startswith(b'PK')


def test_children_of_other_case_do_not_block_or_leak_into_this_case(case_files):
    c,b,mp=case_files
    job='00000000-0010-4000-8000-000000006223'
    b.tabele['intake_jobs'].append({'id':job,'predmet_id':E['matter_b'],'uploaded_by':E['owner_x']})
    b.tabele['intake_documents']=[{'id':'00000000-0010-4000-8000-000000006224',
        'intake_job_id':job,'suggested_filename':'SYNTHETIC FOREIGN CHILD'}]
    install_parent_catalog(b,('intake_documents',))
    response=c.get(P,headers=zaglavlje('A'))
    assert response.status_code==200 and response.json()['complete'] is True
    response=c.post(P,headers=zaglavlje('A'),json={'snapshot':response.json()['snapshot']})
    assert response.status_code==200
    with ZipFile(io.BytesIO(response.content)) as archive:
        assert all(b'SYNTHETIC FOREIGN CHILD' not in archive.read(name) for name in archive.namelist())


@pytest.mark.parametrize('fault',['missing_parent','unavailable_parent','truncated_parent'])
def test_unknown_or_incomplete_parent_state_never_means_empty(case_files,fault):
    c,b,mp=case_files
    install_parent_catalog(b,('intake_documents',))
    if fault=='missing_parent':
        original=b.rpc_impl['matter_archive_catalog']
        b.rpc_impl['matter_archive_catalog']=lambda db,p:[r for r in original(db,p) if r['table']!='intake_jobs']
    elif fault=='unavailable_parent':b.greske['intake_jobs']=RuntimeError('SYNTHETIC PARENT UNAVAILABLE')
    else:
        original=b.table
        def table(name):
            query=original(name)
            if name=='intake_jobs':
                execute=query.execute
                def truncated():
                    r=execute();r.data=r.data[:1];return r
                query.execute=truncated
            return query
        mp.setattr(b,'table',table)
    response=c.get(P,headers=zaglavlje('A'))
    assert response.status_code==503


def test_entity_scoped_memory_requires_office_and_cannot_be_omitted(case_files):
    c,b,mp=case_files
    b.tabele['memory_entries']=[{'id':'00000000-0010-4000-8000-000000006225',
        'kancelarija_id':E['office_x'],'entity_type':'predmet','entity_id':E['matter_a'],
        'sadrzaj':'SYNTHETIC REQUIRED MEMORY'}]
    install_parent_catalog(b,('memory_entries',))
    response=c.get(P,headers=zaglavlje('A'))
    assert response.status_code==200,response.text
    result=c.post(P,headers=zaglavlje('A'),json={'snapshot':response.json()['snapshot']})
    assert result.status_code==200,result.text
    with ZipFile(io.BytesIO(result.content)) as archive:
        assert json.loads(archive.read('zapisi/memory_entries.json'))==b.tabele['memory_entries']
    b.tabele['kancelarije'][0]['admin_uid']=E['owner_y']
    response=c.get(P,headers=zaglavlje('A'))
    assert response.status_code==503


def test_workflow_child_guard_keeps_the_authorized_parent(case_files):
    from shared.matter_archive_catalog import reject_unqualified_parent_content
    from fastapi import HTTPException
    c,b,mp=case_files
    parent='00000000-0010-4000-8000-000000006226'
    b.tabele['workflow_instances']=[{'id':parent,'predmet_id':E['matter_a'],'kancelarija_id':E['office_x']}]
    b.tabele['workflow_steps']=[{'id':'00000000-0010-4000-8000-000000006227','workflow_id':parent,
        'kancelarija_id':E['office_x'],'opis':'SYNTHETIC SAVED STEP'}]
    inventory={'workflow_instances':{},'workflow_steps':{}}
    with pytest.raises(HTTPException) as error:
        reject_unqualified_parent_content(b,E['owner_x'],E['matter_a'],inventory,200)
    assert error.value.status_code==409 and 'workflow_steps' in error.value.detail
    b.tabele['workflow_instances'][0]['predmet_id']=E['matter_b']
    reject_unqualified_parent_content(b,E['owner_x'],E['matter_a'],inventory,200)
