"""Parent/source-bound records and originals through the ordinary archive API."""
import copy,io,json
from uuid import UUID,uuid5
from zipfile import ZipFile
import pytest
from tests.output10_harness import E,ROOT,flow,sha
from tests.test_output10_archive import case_files,P
from tests.test_output10_scope_review import install_parent_catalog
from tests.ns005_harness import zaglavlje

F=json.loads((ROOT/'intake_records.json').read_text(encoding='utf-8'))
TABLES=('intake_documents','extracted_entities','intake_review_queue','intake_processing_outcomes',
        'intake_job_segments','intake_audit_log','intake_field_applications')

@pytest.fixture
def intake(case_files):
    c,b,mp=case_files;expected={t:[] for t in TABLES}
    for job in b.tabele['intake_jobs']:
        jid=job['id'];ids={t:str(uuid5(UUID(jid),t)) for t in TABLES}
        job['status']='completed';job['assimilation_complete']=True
        for table in TABLES:
            row={**copy.deepcopy(F[table]),'id':ids[table]}
            if table=='extracted_entities':row['document_id']=ids['intake_documents']
            elif table=='intake_field_applications':
                row.update(job_id=jid,predmet_id=E['matter_a'],actor_id=E['owner_x'],source_hash=job['content_sha256'],
                    confirmed=[{'id':ids['extracted_entities'],'raw':'20.000 dinara'}],
                    provenance=[{'entity_id':ids['extracted_entities'],'document_id':ids['intake_documents']}])
            else:row['intake_job_id']=jid
            if table in ('intake_review_queue','intake_job_segments'):row['document_id']=ids['intake_documents']
            if table=='intake_review_queue':row['resolved_by']=E['owner_x']
            if table=='intake_processing_outcomes':row['segment_id']=ids['intake_job_segments']
            expected[table].append(copy.deepcopy(row))
            b.tabele.setdefault(table,[]).append(row)
    # A different case in the same office cannot donate children by filename.
    foreign='00000000-0010-4000-8000-000000006301'
    b.tabele['intake_jobs'].append({'id':foreign,'uploaded_by':E['owner_x'],'predmet_id':E['matter_b']})
    for table in TABLES:
        row=copy.deepcopy(b.tabele[table][0]);row['id']=str(uuid5(UUID(foreign),table))
        if 'intake_job_id' in row:row['intake_job_id']=foreign
        if 'predmet_id' in row:row['predmet_id']=E['matter_b']
        if 'job_id' in row:row['job_id']=foreign
        if table=='extracted_entities':row['document_id']=str(uuid5(UUID(foreign),'intake_documents'))
        marker='SYNTHETIC FOREIGN CHILD'
        field={'intake_documents':'suggested_filename','extracted_entities':'value',
          'intake_review_queue':'reason','intake_processing_outcomes':'correction_reason',
          'intake_job_segments':'segmentation_reason'}.get(table)
        if field:row[field]=marker
        elif table=='intake_audit_log':row['after']={'synthetic_note':marker}
        else:row['before_values']={'opis':marker}
        b.tabele[table].append(row)
    install_parent_catalog(b,TABLES)
    return c,b,mp,expected

def archive(c):
    ctx=c.get(P,headers=zaglavlje('A'));assert ctx.status_code==200,ctx.text
    r=c.post(P,headers=zaglavlje('A'),json={'snapshot':ctx.json()['snapshot']})
    assert r.status_code==200,r.text
    return ZipFile(io.BytesIO(r.content))

@pytest.mark.parametrize('table',TABLES)
def test_every_intake_child_preserves_legal_values_and_parent_ids(intake,table):
    c,b,mp,expected=intake
    with archive(c) as z:
        saved=json.loads(z.read('zapisi/'+table+'.json'))
        assert sorted(saved,key=lambda r:r['id'])==sorted(expected[table],key=lambda r:r['id'])
        assert all(b'SYNTHETIC FOREIGN CHILD' not in z.read(name) for name in z.namelist())
        jobs=json.loads(z.read('zapisi/intake_jobs.json'))
        assert {r['id'] for r in jobs}=={item['id'] for item in E['originals']}
        assert all('storage_path' not in r for r in jobs)

def test_accepted_unfinalized_original_is_not_lost(intake):
    c,b,mp,expected=intake
    from routers.smart_intake import _encrypt
    jid='00000000-0010-4000-8000-000000006302';path=E['owner_x']+'/'+jid+'/original.enc'
    raw=(ROOT/E['originals'][0]['file']).read_bytes()+F['orphan_original_suffix'].encode()
    b.tabele['intake_jobs'].append({'id':jid,'uploaded_by':E['owner_x'],'predmet_id':E['matter_a'],
        'storage_path':path,'original_filename':'prijem.pdf','content_sha256':sha(raw),'status':'awaiting_review','assimilation_complete':False})
    b.storage.sadrzaj[('intake-dokumenti',path)]=_encrypt(raw)
    with archive(c) as z:
        manifest=json.loads(z.read('manifest.json'))
        item=next(i for i in manifest['originals'] if i['id']==jid)
        assert item['source_kind']=='accepted_intake_original' and item['sha256']==sha(raw)
        assert z.read(item['path'])==raw
        assert len(manifest['originals'])==3

@pytest.mark.parametrize('fault',['review_document','segment_document','outcome_segment','application_source','application_entity','application_document','parent_revoked'])
def test_intake_cross_parent_and_revoked_source_never_export(intake,fault):
    c,b,mp,expected=intake
    foreign='00000000-0010-4000-8000-000000006399'
    if fault=='review_document':b.tabele['intake_review_queue'][0]['document_id']=foreign
    elif fault=='segment_document':b.tabele['intake_job_segments'][0]['document_id']=foreign
    elif fault=='outcome_segment':b.tabele['intake_processing_outcomes'][0]['segment_id']=foreign
    elif fault=='application_source':b.tabele['intake_field_applications'][0]['source_hash']='0'*64
    elif fault=='application_entity':b.tabele['intake_field_applications'][0]['confirmed'][0]['id']=foreign
    elif fault=='application_document':b.tabele['intake_field_applications'][0]['provenance'][0]['document_id']=foreign
    else:b.tabele['intake_jobs'][0]['uploaded_by']=E['owner_y']
    r=c.get(P,headers=zaglavlje('A'))
    assert r.status_code in (403,404,409) and not r.content.startswith(b'PK')

def test_intake_audit_human_values_survive_operational_error_redaction(intake):
    c,b,mp,expected=intake
    b.tabele['intake_audit_log'][0]['after']['error']='SYNTHETIC_RAW_CREDENTIAL'
    with archive(c) as z:
        records=json.loads(z.read('zapisi/intake_audit_log.json'))
        target=next(r for r in records if r['id']==expected['intake_audit_log'][0]['id'])
        assert target['after']['value']=='20.000 dinara' and target['before']['value']=='18.000 dinara'
        assert target['after']['omitted_operational_fields']==['error']
        assert b'SYNTHETIC_RAW_CREDENTIAL' not in z.read('zapisi/intake_audit_log.json')

def test_intake_omission_canary_is_detected(intake):
    c,b,mp,expected=intake
    from shared import matter_archive_readers as readers
    original=readers.read_intake
    mp.setattr(readers,'read_intake',lambda *a:{})
    # This is deliberately the old nonexporting path. The positive assertion
    # must fail; neither omission nor a rejecting guard is a complete export.
    with pytest.raises(AssertionError):
        with archive(c) as z:assert json.loads(z.read('zapisi/intake_documents.json'))==expected['intake_documents']
    mp.setattr(readers,'read_intake',original)
    with archive(c) as z:assert len(json.loads(z.read('zapisi/intake_documents.json')))==2
