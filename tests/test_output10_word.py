"""Saved revision + real OOXML. No model, provider or real Auth/Storage claim."""
import copy,hashlib,io,os
from pathlib import Path
from zipfile import ZipFile
from defusedxml import ElementTree as ET
import pytest
from tests.output10_harness import flow,E,MEMO,ROOT,selection,path,sha,digest
from tests.ns005_harness import zaglavlje
NS={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
def assert_docx(raw):
    with ZipFile(io.BytesIO(raw)) as z:
        assert 'word/header1.xml' in z.namelist()
        header=z.read('word/header1.xml').decode();footer=z.read('word/footer1.xml').decode()
        assert 'SYNTHETIC OFFICE X' in header and 'SYNTHETIC OFFICE X' in footer
        assert b'PAGE' in z.read('word/footer1.xml')
        media=[n for n in z.namelist() if n.startswith('word/media/')]
        assert len(media)==1 and hashlib.sha256(z.read(media[0])).hexdigest()==E['logo_sha256']
        doc=ET.fromstring(z.read('word/document.xml'))
        text='\n'.join(''.join(t.itertext()) for t in doc.findall('.//w:t',NS))
        for x in ('20.000','Advokatska napomena ostaje.','ћирилица','čćžšđ'):assert x in text
        assert '18.000' not in text and 'SYNTHETIC B ONLY' not in text
        assert len(doc.findall('.//w:br[@w:type="page"]',NS))==1
        assert not any(b'TargetMode="External"' in z.read(n) for n in z.namelist() if n.endswith('.rels'))
def prepare(c,body=None,matter=None,draft=None):
    r=c.post(path(matter,draft)+'/docx-artefakt',headers=zaglavlje('A'),json=body or selection())
    return r
def test_exact_saved_revision_memorandum_and_no_mutation(flow):
    c,b,mp=flow;before=copy.deepcopy(b.tabele['staging_memory'])
    r=prepare(c);assert r.status_code==200,r.text
    out=r.json();assert out['revision']==2 and out['text_sha256']==sha(E['text_revision_2'])
    d=c.get('/api/predmeti/'+E['matter_a']+'/izlazi/'+out['id'],headers=zaglavlje('A'))
    assert d.status_code==200,d.text
    assert d.headers['cache-control']=='no-store' and d.headers['x-draft-revision']=='2'
    assert_docx(d.content)
    assert sha(d.content)==out['sha256']
    assert b.tabele['staging_memory']==before
    if os.environ.get('NIGHT01_OUTPUT10_EVIDENCE'):
        (Path(os.environ['NIGHT01_OUTPUT10_EVIDENCE'])/'word-rev2.docx').write_bytes(d.content)
def test_context_refresh_and_replay_same_artifact(flow):
    c,b,mp=flow
    a=prepare(c);assert a.status_code==200,a.text
    second=prepare(c);assert second.status_code==200,second.text
    assert a.json()['id']==second.json()['id'] and a.json()['sha256']==second.json()['sha256']
    r=c.get(path()+'/izvoz',headers=zaglavlje('A'));assert r.status_code==200,r.text
    assert r.json()['current_revision']==2 and r.json()['memorandum']['sha256']==digest(MEMO)
    assert any(x['id']==a.json()['id'] for x in r.json()['artifacts'])
@pytest.mark.parametrize('bad',['case','owner','memo','version','digest','missing_memo','external_logo'])
def test_fail_closed_scope_and_snapshot(flow,bad):
    c,b,mp=flow;body=selection();m=None;d=None;headers=zaglavlje('A')
    if bad=='case':m=E['matter_b']
    elif bad=='owner':headers=zaglavlje('B')
    elif bad=='memo':body['memorandum_sha256']='a'*64
    elif bad=='version':body['revision']=99
    elif bad=='digest':body['text_sha256']='b'*64
    elif bad=='missing_memo':b.tabele['kancelarije'][0]['settings']={}
    else:b.tabele['kancelarije'][0]['settings']['memorandum']['logo_url']='https://forbidden.invalid/logo.png'
    r=c.post(path(m,d)+'/docx-artefakt',headers=headers,json=body)
    assert r.status_code in (404,409,422),r.text
    assert not b.storage.sadrzaj and not b.tabele['audit_immutable']
def test_changed_source_during_preparation_stops_before_storage(flow):
    c,b,mp=flow
    import routers.drafting as router
    original=router._nacrt_to_docx
    def change(*a,**kw):
        result=original(*a,**kw);b.tabele['staging_memory'][0]['tekst']='changed';return result
    mp.setattr(router,'_nacrt_to_docx',change)
    r=prepare(c);assert r.status_code==409,r.text
    assert not b.storage.sadrzaj
def test_off_does_not_read_or_write(flow):
    c,b,mp=flow;mp.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','0')
    b.greske['predmeti']=AssertionError('OFF must not query')
    assert c.get(path()+'/izvoz',headers=zaglavlje('A')).json()=={'enabled':False}
    assert prepare(c).status_code==404
    assert not b.dnevnik and not b.storage.sadrzaj

def test_off_during_render_stops_before_storage(flow):
    c,b,mp=flow
    import routers.drafting as router
    original=router._nacrt_to_docx
    def stop(*a,**kw):
        raw=original(*a,**kw);mp.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','0');return raw
    mp.setattr(router,'_nacrt_to_docx',stop)
    assert prepare(c).status_code==404
    assert not b.storage.sadrzaj and not b.tabele['audit_immutable']

@pytest.mark.parametrize('change',['revocation','memorandum','draft','off'])
def test_last_download_boundary_rechecks_current_state(flow,change):
    c,b,mp=flow
    r=prepare(c);assert r.status_code==200,r.text
    from shared import matter_output_docx as output
    original=output.load_bytes
    async def mutate(path):
        raw=await original(path)
        if change=='revocation':b.tabele['predmeti'][0]['brisanje_zapoceto']='2030-03-10T08:01:00Z'
        elif change=='memorandum':b.tabele['kancelarije'][0]['settings']['memorandum']['naziv']='CHANGED'
        elif change=='draft':b.tabele['staging_memory'][0]['tekst']='CHANGED'
        else:mp.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','0')
        return raw
    mp.setattr(output,'load_bytes',mutate)
    d=c.get('/api/predmeti/'+E['matter_a']+'/izlazi/'+r.json()['id'],headers=zaglavlje('A'))
    assert d.status_code in (404,409)
    assert not d.headers.get('content-type','').startswith('application/vnd.openxmlformats')
    assert len(b.tabele['audit_immutable'])==1

def test_explicit_historical_revision_is_preserved(flow):
    c,b,mp=flow
    body={**selection(),'revision':1,'text_sha256':sha(E['text_revision_1'])}
    r=prepare(c,body);assert r.status_code==200,r.text
    d=c.get('/api/predmeti/'+E['matter_a']+'/izlazi/'+r.json()['id'],headers=zaglavlje('A'))
    assert d.status_code==200 and d.headers['x-draft-revision']=='1'
    with ZipFile(io.BytesIO(d.content)) as z:
        xml=z.read('word/document.xml').decode()
        assert '18.000' in xml and '20.000' not in xml and 'Advokatska napomena ostaje.' in xml
    assert b.tabele['staging_memory'][0]['quality_detail']['n06_rev']==2

def test_canonical_audit_json_string_metadata_readback(flow):
    import json
    import shared.audit_immutable as audit
    c,b,mp=flow;original=audit.log_action
    async def canonical_metadata(*a,**kw):
        result=await original(*a,**kw)
        # log_action json.dumps metadata; PostgREST stores that JSON string.
        b.tabele['audit_immutable'][-1]['metadata']=json.dumps(b.tabele['audit_immutable'][-1]['metadata'])
        return result
    mp.setattr(audit,'log_action',canonical_metadata)
    r=prepare(c);assert r.status_code==200,r.text
