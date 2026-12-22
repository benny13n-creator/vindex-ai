"""Actual archive group path and canonical office/endpoint guards; named DB double."""
import asyncio,copy,hashlib,io,json
from uuid import UUID,uuid5
from zipfile import ZipFile
import pytest
from tests.output10_harness import E,ROOT,flow
from tests.test_output10_archive import case_files,P
from tests.ns005_harness import zaglavlje
from tests.test_output10_scope_review import install_parent_catalog

F=json.loads((ROOT/'office_records.json').read_text(encoding='utf-8'))
NAMES=('ai_corrections','workflow_instances','workflow_steps','memory_entries','memory_graph_edges')

@pytest.fixture
def office(case_files):
    c,b,mp=case_files;expected={}
    b.tabele['klijenti']=[]
    for key,actor,kid,label in (('matter_a',E['owner_x'],E['office_x'],'A'),
        ('matter_b',E['owner_x'],E['office_x'],'B'),('matter_y',E['owner_y'],E['office_y'],'C')):
        mid=E[key];ids={t:str(uuid5(UUID(mid),t)) for t in NAMES}
        cid=str(uuid5(UUID(mid),'client'))
        b.tabele['klijenti'].append({'id':cid,'user_id':actor,'ime':'SYNTHETIC client '+label})
        for table in NAMES:
            row={**copy.deepcopy(F[table]),'id':ids[table],'kancelarija_id':kid}
            if table in ('ai_corrections','workflow_instances','memory_graph_edges'):row['predmet_id']=mid
            if table=='ai_corrections':row['user_id']=actor
            if table=='workflow_instances':row['kreirao_uid']=actor
            if table=='workflow_steps':row['workflow_id']=ids['workflow_instances']
            if table=='memory_entries':row.update(entity_id=mid,user_id=actor)
            if table=='memory_graph_edges':row.update(from_id=mid,to_id=cid)
            if label!='A':
                for field in ('naziv','sadrzaj','original_output','from_naziv','kontekst'):
                    if field in row:row[field]='SYNTHETIC FOREIGN '+label
            b.tabele.setdefault(table,[]).append(row)
            if label=='A':expected[table]=copy.deepcopy(row)
    install_parent_catalog(b,NAMES)
    return c,b,mp,expected

def get_zip(c):
    ctx=c.get(P,headers=zaglavlje('A'));assert ctx.status_code==200,ctx.text
    r=c.post(P,headers=zaglavlje('A'),json={'snapshot':ctx.json()['snapshot']})
    assert r.status_code==200,r.text
    return ZipFile(io.BytesIO(r.content))

@pytest.mark.parametrize('table',NAMES)
def test_office_saved_content_and_parent_identity(office,table):
    c,b,mp,expected=office
    with get_zip(c) as z:
        assert json.loads(z.read('zapisi/'+table+'.json'))==[expected[table]]
        assert all(b'SYNTHETIC FOREIGN' not in z.read(name) for name in z.namelist())

def test_graph_scope_includes_entity_link_without_direct_case_column(office):
    c,b,mp,expected=office
    b.tabele['memory_graph_edges'][0]['predmet_id']=None
    with get_zip(c) as z:
        rows=json.loads(z.read('zapisi/memory_graph_edges.json'))
        assert len(rows)==1 and rows[0]['id']==expected['memory_graph_edges']['id']
        assert rows[0]['predmet_id'] is None and rows[0]['from_id']==E['matter_a']

@pytest.mark.parametrize('fault',['office_revoked','foreign_client','foreign_case_endpoint','step_office','correction_office','acl_unavailable','workflow_office','memory_office','edge_office'])
def test_office_and_endpoint_denial_precedes_body_read(office,fault):
    c,b,mp,expected=office
    if fault=='office_revoked':b.tabele['kancelarije'][0]['admin_uid']=E['owner_y']
    elif fault=='foreign_client':b.tabele['klijenti'][0]['user_id']=E['owner_y']
    elif fault=='foreign_case_endpoint':
        b.tabele['memory_graph_edges'][0].update(to_type='predmet',to_id=E['matter_y'])
    elif fault=='step_office':b.tabele['workflow_steps'][0]['kancelarija_id']=E['office_y']
    elif fault=='correction_office':b.tabele['ai_corrections'][0]['kancelarija_id']=E['office_y']
    elif fault=='workflow_office':b.tabele['workflow_instances'][0]['kancelarija_id']=E['office_y']
    elif fault=='memory_office':b.tabele['memory_entries'][0]['kancelarija_id']=E['office_y']
    elif fault=='edge_office':b.tabele['memory_graph_edges'][0]['kancelarija_id']=E['office_y']
    else:b.greske['klijenti']=RuntimeError('SYNTHETIC ACL UNAVAILABLE')
    original=b.table;body=[]
    def table(name):
        query=original(name)
        if name=='memory_graph_edges':
            execute=query.execute
            def checked():
                if 'from_naziv' in query.kol:body.append(name)
                return execute()
            query.execute=checked
        return query
    mp.setattr(b,'table',table)
    r=c.get(P,headers=zaglavlje('A'))
    assert r.status_code in (403,503) and not r.content.startswith(b'PK')
    assert not body

def test_office_revocation_during_download_stops_next_bytes(office):
    from shared import matter_archive as archive
    c,b,mp,expected=office
    b.tabele['memory_entries'][0]['sadrzaj']=''.join(hashlib.sha256(str(i).encode()).hexdigest() for i in range(4000))
    async def scenario():
        context=await archive.context(b,E['owner_x'],E['matter_a'])
        response=await archive.build(b,E['owner_x'],E['matter_a'],archive.Selection(snapshot=context['snapshot']))
        assert int(response.headers['content-length'])>65536
        iterator=response.body_iterator
        try:
            assert len(await anext(iterator))==65536
            b.tabele['kancelarije'][0]['admin_uid']=E['owner_y']
            with pytest.raises(archive.HTTPException):await anext(iterator)
        finally:await iterator.aclose()
    asyncio.run(scenario())

def test_missing_child_parent_schema_is_not_empty_success(office):
    c,b,mp,expected=office
    original=b.rpc_impl['matter_archive_catalog']
    b.rpc_impl['matter_archive_catalog']=lambda db,p:[r for r in original(db,p) if r['table']!='workflow_instances']
    r=c.get(P,headers=zaglavlje('A'))
    assert r.status_code==503
