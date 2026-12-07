"""S08-02: real PDF parsing and ordinary original HTTP route; Auth/DB doubles."""
import copy
import hashlib
from pathlib import Path
from uuid import uuid4
import pytest
from tests.beni_night.corpus import build_night
from shared.intake_provenance import evidence,locate_entities,entity_location,verify_original
from tests.test_osb002_solo_tok import solo,A,B

def parsed(folder):
    from shared.intake_worker import IntakeWorker
    m=build_night(folder)
    row=m['extra'][0]; path=Path(row['path']); raw=path.read_bytes()
    text,failed,ocr,pages,confidence=IntakeWorker._extract_text(path)
    assert not failed and not ocr and len(pages)==3
    job={'id':'synthetic-night-source','content_sha256':row['raw_sha256'],'mime_type':'application/pdf'}
    record=evidence(job,raw,text,pages,ocr)
    entities=[{'entity_type':'source_literal','value':v} for v in row['source_literals']]
    record=locate_entities(record,entities,text,pages)
    return row,job,raw,text,pages,record,entities

def compare_physical_source(row,job,raw,record):
    import fitz
    assert record['source_id']==job['id']
    verify_original(job,raw)
    assert record['original_sha256']==hashlib.sha256(raw).hexdigest()==row['raw_sha256']
    with fitz.open(stream=raw,filetype='pdf') as pdf:
        assert len(pdf)==3
        for n,page in enumerate(pdf):
            source=page.get_text().strip()  # same documented page-boundary strip as the real pypdf extractor
            assert row['source_literals'][n] in source
            assert record['pages'][n]['number']==n+1
            # Compare physical source to persisted parser-page digest, not just a total.
            assert record['pages'][n]['text_sha256']==hashlib.sha256(source.encode()).hexdigest()

def test_digital_three_physical_pages_and_literal_return(tmp_path):
    row,job,raw,text,pages,record,entities=parsed(tmp_path)
    compare_physical_source(row,job,raw,record)
    for n,entity in enumerate(entities):
        location=entity_location(record,entity)
        assert location['status']=='FOUND' and location['pages']==[n+1]
        assert entity['value'] in pages[location['pages'][0]-1]
        assert all(entity['value'] not in p for i,p in enumerate(pages) if i!=n)
    derived={'entity_type':'source_literal','value':'Derived legal conclusion never present in the original'}
    extended=locate_entities(record,[derived],text,pages)
    assert entity_location(extended,derived)['status']=='NOT_LOCATED'
    assert entity_location(extended,derived)['pages']==[]
    assert hashlib.sha256(raw).hexdigest()==row['raw_sha256']

@pytest.mark.parametrize('damage',['different_original','reordered_pages','wrong_source'])
def test_physical_source_oracle_rejects_wrong_return(tmp_path,damage):
    row,job,raw,text,pages,record,entities=parsed(tmp_path)
    changed=copy.deepcopy(record)
    if damage=='different_original':raw=raw+b'\nchanged'
    if damage=='reordered_pages':changed['pages'][0],changed['pages'][1]=changed['pages'][1],changed['pages'][0]
    if damage=='wrong_source':changed['source_id']='other-source'
    with pytest.raises((AssertionError,ValueError)):
        compare_physical_source(row,job,raw,changed)

def test_regular_authenticated_original_http_is_exact_same_pdf(solo,tmp_path,monkeypatch):
    client,db=solo
    # Reuse the existing S07 receipt-v1 Storage fake contract; legacy _Kofa lacks info().
    from tests.ns005_harness import _Kofa
    original=_Kofa.upload;metadata={}
    def upload(self,path,file,file_options=None):
        result=original(self,path,file,file_options)
        metadata[(self._ime,path)]=dict((file_options or {}).get('metadata') or {})
        return result
    def info(self,path):
        if (self._ime,path) not in self._s:
            exc=RuntimeError('synthetic not found');exc.status=404;raise exc
        return {'metadata':metadata.get((self._ime,path),{})}
    monkeypatch.setattr(_Kofa,'upload',upload)
    monkeypatch.setattr(_Kofa,'info',info,raising=False)
    row,job,raw,text,pages,record,entities=parsed(tmp_path)
    receipt=str(uuid4())
    response=client.post('/api/smart-intake/documents',headers=A,
        data={'receipt_ids':receipt},files=[('files',('digital-three-pages.pdf',raw,'application/pdf'))])
    assert response.status_code==202,response.text
    assert response.json()['idempotency_mode']=='receipt_v1'
    jid=response.json()['rezultati'][0]['job_id']
    before=copy.deepcopy(db.tabele['intake_jobs'])
    url=f'/api/smart-intake/jobs/{jid}/original'
    first=client.get(url,headers=A);again=client.get(url,headers=A)
    assert first.status_code==again.status_code==200
    assert first.content==again.content==raw
    assert hashlib.sha256(first.content).hexdigest()==row['raw_sha256']
    assert 'no-store' in first.headers['cache-control']
    assert client.get(url,headers=B).status_code==404
    assert db.tabele['intake_jobs']==before
    assert db.vektori==db.naplate==db.genome_pozivi==db.pipeline_pozivi==[]
    # Regular HTTP bytes reopen to the same physical pages; no stored fake model result.
    compare_physical_source(row,job,first.content,record)
