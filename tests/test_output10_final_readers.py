"""Remaining public/history projections; no activation or provider execution."""
import copy,io,json
from uuid import UUID,uuid5
from zipfile import ZipFile
import pytest
from tests.output10_harness import E,ROOT,flow
from tests.test_output10_archive import case_files,P
from tests.ns005_harness import zaglavlje

F=json.loads((ROOT/'final_records.json').read_text(encoding='utf-8'))
SIMPLE=('recurring_templates','saradnja_audit','vindex_memory','autonomy_work_items','events')

@pytest.fixture
def final(case_files):
    c,b,mp=case_files;expected={};mid=E['matter_a'];uid=E['owner_x']
    client=str(uuid5(UUID(mid),'client-final'))
    b.tabele['klijenti']=[{'id':client,'user_id':uid,'ime':'SYNTHETIC CLIENT A'}]
    for table in SIMPLE:
        row={**copy.deepcopy(F[table]),'id':str(uuid5(UUID(mid),table)),'user_id':uid,'predmet_id':mid}
        if table=='recurring_templates':row['klijent_id']=client
        if table=='saradnja_audit':row['user_id']=E['reader_x'] # case-owner audit includes other actors
        if table=='autonomy_work_items':row['source_refs'][0]['predmet_id']=mid
        expected[table]=copy.deepcopy(row);b.tabele[table]=[row]
        foreign=copy.deepcopy(row);foreign.update(id=str(uuid5(UUID(E['matter_y']),table)),user_id=E['owner_y'],predmet_id=E['matter_y'])
        if table=='events':foreign['payload']['verifikacija_odluka']='SYNTHETIC FOREIGN EVENT'
        if table=='vindex_memory':foreign['sadrzaj']='SYNTHETIC FOREIGN MEMORY'
        b.tabele[table].append(foreign)
    event={**F['source_event'],'id':str(uuid5(UUID(mid),'source-event')),
           'payload':{'intake_job_id':E['originals'][0]['id']}}
    b.tabele['events'].append(event)
    task=str(uuid5(UUID(mid),'preparation-task'));prep=copy.deepcopy(F['preparation'])
    prep['request']['predmet_id']=mid
    b.tabele['staging_memory'].append({'id':task,'user_id':uid,'predmet_id':mid,'tip':'priprema_zadatka',
        'naziv':'SYNTHETIC existing preparation','tekst':'SYNTHETIC missing input',
        'status':'pending','quality_detail':{'preparation':prep,'continuation_rev':1}})
    payload={**copy.deepcopy(F['cached_card']),'predmet_id':mid,'task_id':task,'user_id':uid}
    b.tabele['beni_projection']=[{'id':str(uuid5(UUID(mid),'card')),'user_id':uid,'predmet_id':mid,'task_id':task,
        'record_type':'item','scope':'user:'+uid,'version':2,'read_version':1,'payload':payload}]
    b.tabele['uploaded_documents']=[]
    # Real schema existence is independent of an empty table. Fixture catalog
    # explicitly includes this legacy table; no row is invented as an original.
    from tests.test_output10_scope_review import install_parent_catalog
    install_parent_catalog(b,('uploaded_documents',))
    schema=b.rpc_impl['matter_archive_catalog']
    def metadata(db,params):
        rows=schema(db,params)
        for row in rows:
            if row['table']=='uploaded_documents':
                # Canonical 057 schema, including when there are zero rows.
                row['columns']=['id','user_id','predmet_id','naziv_fajla','tip_fajla','extracted_text','created_at']
        return rows
    b.rpc_impl['matter_archive_catalog']=metadata
    return c,b,mp,expected,task,event

def archive(c):
    ctx=c.get(P,headers=zaglavlje('A'));assert ctx.status_code==200,ctx.text
    response=c.post(P,headers=zaglavlje('A'),json={'snapshot':ctx.json()['snapshot']})
    assert response.status_code==200,response.text
    return ZipFile(io.BytesIO(response.content))

@pytest.mark.parametrize('table',SIMPLE)
def test_remaining_historical_business_content_is_exported(final,table):
    c,b,mp,expected,task,event=final
    with archive(c) as z:
        records=json.loads(z.read('zapisi/'+table+'.json'))
        row=next(r for r in records if r['id']==expected[table]['id'])
        if table=='autonomy_work_items':
            # Canonical public detail has an explicit, stable nullable shape.
            assert all(row[k]==v for k,v in expected[table].items())
        else:assert row==expected[table]
        assert all(b'SYNTHETIC FOREIGN' not in z.read(name) for name in z.namelist())

def test_intake_event_with_null_case_and_actor_keeps_its_canonical_parent(final):
    c,b,mp,expected,task,event=final
    with archive(c) as z:
        events=json.loads(z.read('zapisi/events.json'))
        assert event in events and len(events)==2

def test_beni_card_is_historical_and_current_task_truth_is_separate(final):
    c,b,mp,expected,task,event=final
    before=copy.deepcopy(b.tabele['beni_projection'])
    with archive(c) as z:
        rows=json.loads(z.read('zapisi/beni_projection.json'));assert len(rows)==1
        row=rows[0]
        assert row['task_id']==task and row['version']==2 and row['read_version']==1
        assert row['stored_projection']['state']=='READY_FOR_REVIEW'
        assert row['stored_projection_is_current'] is False
        assert row['current_authoritative_items'][0]['state']=='WAITING_INPUT'
        assert row['source_observation']=='READ_ONLY_PRIMARY_TASK_READBACK'
        tasks=json.loads(z.read('zapisi/staging_memory.json'))
        parent=next(r for r in tasks if r['id']==task)
        assert parent['quality_detail']['preparation']['request']['task']==F['preparation']['request']['task']
    assert b.tabele['beni_projection']==before

@pytest.mark.parametrize('fault',['foreign_client','autonomy_other_case','event_parent','event_case','beni_task','beni_payload_case','legacy_original'])
def test_projection_scope_and_missing_original_fail_closed(final,fault):
    c,b,mp,expected,task,event=final
    foreign='00000000-0010-4000-8000-000000006599'
    if fault=='foreign_client':b.tabele['klijenti'][0]['user_id']=E['owner_y']
    elif fault=='autonomy_other_case':b.tabele['autonomy_work_items'][0]['source_refs'][0]['predmet_id']=E['matter_y']
    elif fault=='event_parent':b.tabele['events'][0]['payload']['intake_job_id']=foreign
    elif fault=='event_case':b.tabele['events'][-1]['predmet_id']=E['matter_y']
    elif fault=='beni_task':b.tabele['beni_projection'][0]['task_id']=E['draft_b']
    elif fault=='beni_payload_case':b.tabele['beni_projection'][0]['payload']['predmet_id']=E['matter_y']
    else:
        b.tabele['uploaded_documents']=[{'id':foreign,'user_id':E['owner_x'],'predmet_id':E['matter_a'],
            'naziv_fajla':'dokaz.pdf','tip_fajla':'pdf','extracted_text':'SYNTHETIC legacy text'}]
    r=c.get(P,headers=zaglavlje('A'))
    assert r.status_code in (403,404,409) and not r.content.startswith(b'PK')
    if fault=='legacy_original':assert 'LEGACY_ORIGINAL_UNAVAILABLE' in r.text

def test_no_sender_or_processor_is_called_and_saved_work_is_unchanged(final):
    c,b,mp,expected,task,event=final
    before=copy.deepcopy(b.tabele)
    with archive(c):pass
    for table in (*SIMPLE,'beni_projection','staging_memory'):assert b.tabele[table]==before[table]
    assert not any(r['radnja'] in ('insert','update','delete') and r['tabela'] not in ('audit_immutable',) for r in b.dnevnik)
