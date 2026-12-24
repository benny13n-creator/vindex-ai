"""Saved reasoning versions and complete referential closure, without generation."""
import copy,io,json
from uuid import UUID,uuid5
from zipfile import ZipFile
import pytest
from tests.output10_harness import E,ROOT,flow
from tests.test_output10_archive import case_files,P
from tests.ns005_harness import zaglavlje

F=json.loads((ROOT/'reasoning_records.json').read_text(encoding='utf-8'))
TABLES=('reasoning_graph','reasoning_nodes','reasoning_edges','reasoning_evidence','reasoning_sources','reasoning_confidence')

@pytest.fixture
def reasoning(case_files):
    c,b,mp=case_files;expected={t:[] for t in TABLES}
    evidence_id=str(uuid5(UUID(E['matter_a']),'saved-evidence'))
    b.tabele['predmet_dokazi']=[{'id':evidence_id,'predmet_id':E['matter_a'],'user_id':E['owner_x'],
        'dokument_id':E['originals'][0]['id'],'tvrdnja':'SYNTHETIC saved evidence'}]
    for graph in F['graphs']:
        gid=str(uuid5(UUID(E['matter_a']),'reasoning:'+str(graph['verzija'])))
        scope={'predmet_id':E['matter_a'],'user_id':E['owner_x']}
        expected['reasoning_graph'].append({**copy.deepcopy(graph),'id':gid,**scope})
        ids={kind:str(uuid5(UUID(gid),kind)) for kind in ('fact','norm','claim')}
        for kind in ids:expected['reasoning_nodes'].append({**copy.deepcopy(F[kind]),'id':ids[kind],'graph_id':gid,**scope})
        expected['reasoning_edges'].append({**F['edge'],'id':str(uuid5(UUID(gid),'edge')),'graph_id':gid,
            'from_node_id':ids['claim'],'to_node_id':ids['fact'],**scope})
        expected['reasoning_evidence'].append({**F['evidence'],'id':str(uuid5(UUID(gid),'evidence')),
            'node_id':ids['fact'],'dokaz_id':evidence_id,'dokument_id':E['originals'][0]['id'],**scope})
        expected['reasoning_sources'].append({**F['source'],'id':str(uuid5(UUID(gid),'source')),'node_id':ids['norm'],**scope})
        expected['reasoning_confidence'].append({**F['confidence'],'id':str(uuid5(UUID(gid),'confidence')),'node_id':ids['claim'],**scope})
    for table,rows in expected.items():
        b.tabele[table]=copy.deepcopy(rows)
        other=copy.deepcopy(rows[0]);other.update(id=str(uuid5(UUID(E['matter_y']),table)),predmet_id=E['matter_y'],user_id=E['owner_y'])
        b.tabele[table].append(other)
    return c,b,mp,expected

def archive(c):
    ctx=c.get(P,headers=zaglavlje('A'));assert ctx.status_code==200,ctx.text
    r=c.post(P,headers=zaglavlje('A'),json={'snapshot':ctx.json()['snapshot']})
    assert r.status_code==200,r.text
    return ZipFile(io.BytesIO(r.content))

@pytest.mark.parametrize('table',TABLES)
def test_all_saved_reasoning_versions_and_values_are_exported(reasoning,table):
    c,b,mp,expected=reasoning
    with archive(c) as z:
        rows=json.loads(z.read('zapisi/'+table+'.json'))
        assert sorted(rows,key=lambda r:r['id'])==sorted(expected[table],key=lambda r:r['id'])
        assert all(r['user_id']==E['owner_x'] and r['predmet_id']==E['matter_a'] for r in rows)
        assert {r['verzija'] for r in json.loads(z.read('zapisi/reasoning_graph.json'))}=={1,2}

@pytest.mark.parametrize('fault',['orphan_node','cross_graph_edge','foreign_document','foreign_evidence','orphan_source','orphan_confidence','missing_nodes_schema'])
def test_broken_reasoning_provenance_blocks_archive(reasoning,fault):
    c,b,mp,expected=reasoning;foreign='00000000-0010-4000-8000-000000006499'
    if fault=='orphan_node':b.tabele['reasoning_nodes'][0]['graph_id']=foreign
    elif fault=='cross_graph_edge':b.tabele['reasoning_edges'][0]['to_node_id']=b.tabele['reasoning_nodes'][3]['id']
    elif fault=='foreign_document':b.tabele['reasoning_evidence'][0]['dokument_id']=foreign
    elif fault=='foreign_evidence':b.tabele['reasoning_evidence'][0]['dokaz_id']=foreign
    elif fault=='orphan_source':b.tabele['reasoning_sources'][0]['node_id']=foreign
    elif fault=='orphan_confidence':b.tabele['reasoning_confidence'][0]['node_id']=foreign
    else:
        original=b.rpc_impl['matter_archive_catalog']
        b.rpc_impl['matter_archive_catalog']=lambda db,p:[r for r in original(db,p) if r['table']!='reasoning_nodes']
    r=c.get(P,headers=zaglavlje('A'))
    assert r.status_code in (403,409,503) and not r.content.startswith(b'PK')

def test_failed_graph_stays_failed_without_raw_transport_error(reasoning):
    c,b,mp,expected=reasoning
    b.tabele['reasoning_graph'][0].update(status='failed',greska='SYNTHETIC_RAW_CREDENTIAL https://internal.invalid/private')
    with archive(c) as z:
        rows=json.loads(z.read('zapisi/reasoning_graph.json'))
        row=next(r for r in rows if r['id']==expected['reasoning_graph'][0]['id'])
        assert row['status']=='failed' and row['processing_note'] and 'greska' not in row
        assert all(b'SYNTHETIC_RAW_CREDENTIAL' not in z.read(name) for name in z.namelist())

def test_reasoning_change_after_preview_is_a_visible_conflict(reasoning):
    c,b,mp,expected=reasoning
    ctx=c.get(P,headers=zaglavlje('A'));assert ctx.status_code==200
    b.tabele['reasoning_nodes'][0]['label']='SYNTHETIC CHANGED FACT'
    r=c.post(P,headers=zaglavlje('A'),json={'snapshot':ctx.json()['snapshot']})
    assert r.status_code==409 and not r.content.startswith(b'PK')
