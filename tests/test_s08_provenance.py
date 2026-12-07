"""Actual digital parsers plus bounded provenance; OCR is a service-LAB proof."""
import hashlib
from pathlib import Path
import pytest
from shared.intake_worker import IntakeWorker
from shared.intake_provenance import evidence, enabled, verify_original
from tests.s08_corpus import build


@pytest.mark.parametrize('file', ['digital.pdf', 'contract.docx', 'notes.txt'])
def test_actual_parser_preserves_markers_and_physical_page_meaning(tmp_path, file):
    manifest = build(tmp_path)
    event = next(x for x in manifest['events'] if x['office']=='A' and x['file']==file)
    path = Path(event['path']); raw = path.read_bytes()
    text, failed, ocr, pages, confidence = IntakeWorker._extract_text(path)
    assert not failed and not ocr
    for marker in event['markers']:assert marker in text
    record = evidence({'id':'synthetic-source', 'mime_type':event['mime'],
                       'content_sha256':event['raw_sha256']}, raw, text, pages, ocr)
    assert record['original_sha256']==event['raw_sha256']
    assert record['text_sha256']==hashlib.sha256(text.encode()).hexdigest()
    if file.endswith('.pdf'):
        assert len(pages)==2 and record['unit']=='page'
        assert [p['number'] for p in record['pages']]==[1,2]
        for n,p in enumerate(pages):assert event['markers'][n] in p
    else:assert pages is None and record['unit']=='document' and record['pages']==[]


def test_original_mismatch_is_denied_before_content_processing():
    with pytest.raises(ValueError,match='INTAKE_ORIGINAL_HASH_MISMATCH'):
        verify_original({'content_sha256':hashlib.sha256(b'original').hexdigest()},b'changed')


@pytest.mark.parametrize('value', [None, '', '0', 'true', '1'])
def test_new_provenance_contract_requires_explicit_flag(monkeypatch,value):
    if value is None:monkeypatch.delenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED',raising=False)
    else:monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED',value)
    assert enabled() is (value=='1')


def test_excessive_page_evidence_never_silently_truncates():
    with pytest.raises(ValueError,match='INTAKE_PAGE_EVIDENCE_LIMIT'):
        evidence({'id':'synthetic','content_sha256':hashlib.sha256(b'x').hexdigest(),
                  'mime_type':'application/pdf'},b'x','', ['']*2001,False)
