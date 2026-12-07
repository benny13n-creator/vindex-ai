"""Actual digital parsers plus bounded provenance; OCR is a service-LAB proof."""
import hashlib
from pathlib import Path
import pytest
from shared.intake_worker import IntakeWorker
from shared.intake_provenance import evidence, enabled, verify_original, locate_entities, entity_location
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


def test_ocr_ambiguity_stays_for_review_without_fact_rewriting():
    from shared.intake_worker import _ocr_entiteti_na_pregled
    rows=_ocr_entiteti_na_pregled([{'entity_type':'case_number','value':'508','confidence':.99}],True)
    assert rows[0]['value']=='508'  # never silently convert it to S08
    assert rows[0]['confidence']<.90


def test_excessive_page_evidence_never_silently_truncates():
    with pytest.raises(ValueError,match='INTAKE_PAGE_EVIDENCE_LIMIT'):
        evidence({'id':'synthetic','content_sha256':hashlib.sha256(b'x').hexdigest(),
                  'mime_type':'text/plain'},b'x','', ['']*2001,False)


@pytest.mark.parametrize('mime,raw', [('application/pdf', b'not PDF'),
    ('image/png', b'not PNG'), ('image/jpeg', b'not JPEG'),
    ('text/plain', b'\xff\xfe')])
def test_wrong_format_or_unreadable_utf8_stops_before_ocr(mime,raw):
    with pytest.raises((ValueError,UnicodeError)):
        verify_original({'mime_type':mime,'content_sha256':hashlib.sha256(raw).hexdigest()},raw)


def test_literal_excerpt_location_never_guesses_normalized_value_page():
    entities=[{'entity_type':'amount','value':'18.000 dinara'},
              {'entity_type':'case_number','value':'P 1/2026'},
              {'entity_type':'deadline','value':'2026-12-15'}]
    pages=['P 1/2026, 18.000 dinara','P 1/2026, 15. decembar 2026.']
    record=locate_entities({},entities,'\n'.join(pages),pages)
    assert entity_location(record,entities[0])['pages']==[1]
    assert entity_location(record,entities[1])['status']=='AMBIGUOUS'
    assert entity_location(record,entities[1])['pages']==[1,2]
    assert entity_location(record,entities[2])['status']=='NOT_LOCATED'
    assert entity_location(record,entities[2])['pages']==[]
    assert '18.000' not in str(record)  # hashes/locations, no duplicated excerpt
    corrected={**entities[0],'corrected_value':'20.000 dinara'}
    assert entity_location(record,corrected)['status']=='LAWYER_CORRECTED'
    assert entity_location(record,corrected)['pages']==[]


@pytest.mark.asyncio
async def test_office_bundle_keeps_one_original_and_review_without_legacy_writer(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from uuid import uuid4
    from shared.office_execution import execution
    from shared import intake_documents,intake_segments
    import shared.intake_worker as module
    jid=str(uuid4());raw=b'%PDF-synthetic controlled boundary'
    monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
    monkeypatch.setattr(intake_segments,'get_segments_for_job',AsyncMock(return_value=[]))
    monkeypatch.setattr(intake_documents,'get_job_result',AsyncMock(return_value={'document':None}))
    create=AsyncMock(return_value='synthetic-document'); review=AsyncMock(); outcome=AsyncMock()
    monkeypatch.setattr(intake_documents,'create_document',create)
    monkeypatch.setattr(intake_documents,'create_review_queue_entry',review)
    monkeypatch.setattr(intake_documents,'write_processing_outcome',outcome)
    worker=IntakeWorker()
    monkeypatch.setattr(worker,'_download_and_decrypt',AsyncMock(return_value=raw))
    def extracted(path):
        assert path.suffix=='.pdf'  # caption is not a decoder selector
        return ('first\nsecond',False,False,['first','second'],None)
    monkeypatch.setattr(worker,'_extract_text',extracted)
    monkeypatch.setattr(worker,'_nepotpuno_procitano',lambda *args:[])
    monkeypatch.setattr(module,'segment_document',lambda _:[SimpleNamespace(start_page=1,end_page=1),SimpleNamespace(start_page=2,end_page=2)])
    classify=AsyncMock(side_effect=AssertionError('bundle sent to model'))
    legacy=AsyncMock(side_effect=AssertionError('legacy segment writer called'))
    monkeypatch.setattr(worker,'_classify',classify);monkeypatch.setattr(worker,'_process_segments',legacy)
    monkeypatch.setattr('pytesseract.get_languages',lambda **kw:['eng'])
    source=SimpleNamespace(source_id=jid)
    with execution(source):
        assert await worker._process({'id':jid,'beni_office_instance_id':str(uuid4()),
            'content_sha256':hashlib.sha256(raw).hexdigest(),'storage_path':'beni-office/test',
            'mime_type':'application/pdf','ocr_language':'eng','original_filename':'caption.txt'}) is True
    assert create.await_count==1 and outcome.await_count==1
    assert review.await_args.args[2]=='segmentation_uncertain'
    assert len(create.await_args.kwargs['source_provenance']['pages'])==2
    classify.assert_not_awaited();legacy.assert_not_awaited()
