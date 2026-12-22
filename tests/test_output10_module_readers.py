"""Nonempty independent module input -> ordinary authenticated archive route.

Auth/DB/Storage are named doubles here; real service acceptance is separate.
"""
import copy,io,json
from uuid import UUID,uuid5
from zipfile import ZipFile
import pytest
from tests.output10_harness import E,ROOT,flow
from tests.test_output10_archive import case_files,P
from tests.ns005_harness import zaglavlje

F=json.loads((ROOT/'module_records.json').read_text(encoding='utf-8'))

@pytest.fixture
def modules(case_files):
    c,b,mp=case_files
    expected={}
    for group,owned in (('owner_case_records',True),('case_records',False)):
        for table,body in F[group].items():
            row={**copy.deepcopy(body),'id':str(uuid5(UUID(E['matter_a']),table)),
                 'predmet_id':E['matter_a']}
            if owned:row['user_id']=E['owner_x']
            expected[table]=copy.deepcopy(row)
            b.tabele[table]=[row]
            for mid,uid,label in ((E['matter_b'],E['owner_x'],'SYNTHETIC_OTHER_CASE'),
                                 (E['matter_y'],E['owner_y'],'SYNTHETIC_OTHER_OFFICE')):
                other=copy.deepcopy(row);other.update(id=str(uuid5(UUID(mid),table)),predmet_id=mid)
                if owned:other['user_id']=uid
                for key,value in body.items():
                    if isinstance(value,str):other[key]=label
                b.tabele[table].append(other)
    return c,b,mp,expected


def archive(c):
    context=c.get(P,headers=zaglavlje('A'));assert context.status_code==200,context.text
    response=c.post(P,headers=zaglavlje('A'),json={'snapshot':context.json()['snapshot']})
    assert response.status_code==200,response.text
    return ZipFile(io.BytesIO(response.content))


@pytest.mark.parametrize('table',tuple(F['owner_case_records'])+tuple(F['case_records']))
def test_saved_module_result_and_identity_reach_archive(modules,table):
    c,b,mp,expected=modules
    before=copy.deepcopy(b.tabele)
    with archive(c) as z:
        assert json.loads(z.read('zapisi/'+table+'.json'))==[expected[table]]
        whole=b'\n'.join(z.read(name) for name in z.namelist())
        assert all(marker.encode() not in whole for marker in F['forbidden'])
    # Canonical export audit may append; saved case/module results cannot change.
    for name in expected:assert b.tabele[name]==before[name]


def test_module_read_failure_is_not_empty_success(modules):
    c,b,mp,expected=modules;b.greske['user_knowledge']=RuntimeError('SYNTHETIC UNAVAILABLE')
    response=c.get(P,headers=zaglavlje('A'))
    assert response.status_code==503 and not response.content.startswith(b'PK')


def test_module_pages_versions_and_stale_snapshot(modules):
    c,b,mp,expected=modules
    rows=[]
    for version in range(1,124):
        row=copy.deepcopy(expected['predmet_genome_history'])
        row.update(id=str(uuid5(UUID(E['matter_a']),'genome:'+str(version))),verzija=version)
        rows.append(row)
    b.tabele['predmet_genome_history']=rows
    context=c.get(P,headers=zaglavlje('A'));assert context.status_code==200,context.text
    with archive(c) as z:
        saved=json.loads(z.read('zapisi/predmet_genome_history.json'))
        assert {r['id']:r['verzija'] for r in saved}=={r['id']:r['verzija'] for r in rows}
    b.tabele['predmet_genome_history'][0]['genome_data']={'cinjenice':['SYNTHETIC CHANGED']}
    response=c.post(P,headers=zaglavlje('A'),json={'snapshot':context.json()['snapshot']})
    assert response.status_code==409 and not response.content.startswith(b'PK')


def test_owner_filter_is_not_replaced_by_shared_case_id(modules):
    c,b,mp,expected=modules
    b.tabele['user_knowledge'][0]['user_id']=E['owner_y']
    with archive(c) as z:
        assert json.loads(z.read('zapisi/user_knowledge.json'))==[]


def test_module_off_constructs_no_client(modules):
    c,b,mp,expected=modules
    mp.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','0')
    import routers.data_export as route
    def forbidden():raise AssertionError('OFF_CLIENT_CREATED')
    mp.setattr(route,'_get_supa',forbidden)
    assert c.get(P,headers=zaglavlje('A')).json()=={'enabled':False}
    assert c.post(P,headers=zaglavlje('A'),json={'snapshot':'a'*64}).status_code==404
