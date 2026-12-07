"""Real local Tesseract; never replace native output or skip missing engine."""
import hashlib
import json
import os
from tests.beni_night.paths import session_root
from pathlib import Path
import pytest

@pytest.fixture
def native_ocr(monkeypatch):
    import pytesseract
    home=session_root()/'runtime/ocr'
    binary=Path(os.environ['BENI_NIGHT_TESSERACT']) if os.environ.get('BENI_NIGHT_TESSERACT') else home/'Library/bin/tesseract.exe'
    assert binary.is_file(),'LOCAL_TESSERACT_EXECUTABLE_UNAVAILABLE'
    data=next((p for p in (home/'Library/share/tessdata',home/'share/tessdata',home/'Library/bin/tessdata') if (p/'eng.traineddata').is_file()),None)
    if not os.environ.get('BENI_NIGHT_TESSERACT'):
        assert data is not None,'LOCAL_ENG_MODEL_UNAVAILABLE'
    monkeypatch.setenv('PATH',str(binary.parent)+os.pathsep+os.environ.get('PATH',''))
    if data is not None:monkeypatch.setenv('TESSDATA_PREFIX',str(data))
    monkeypatch.setattr(pytesseract.pytesseract,'tesseract_cmd',str(binary))
    assert pytesseract.get_tesseract_version()
    assert 'eng' in pytesseract.get_languages(config='')
    calls=[];original=pytesseract.pytesseract.run_tesseract
    def invoke(*args,**kw):
        calls.append({'language':kw.get('lang'),'native':True})
        return original(*args,**kw)
    monkeypatch.setattr(pytesseract.pytesseract,'run_tesseract',invoke)
    return calls

def test_real_scan_clear_weak_blank_never_claims_complete(native_ocr):
    from shared.intake_worker import IntakeWorker
    from shared.ocr_language import selected
    root=session_root()
    manifest=json.loads((root/'runtime/frozen/night-frozen-manifest.json').read_text(encoding='utf-8'))
    source=next(x for x in manifest['extra'] if x['event']=='N/S1')
    path=Path(source['path']);raw=path.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==source['raw_sha256']
    with selected('eng'):
        text,failed,used,pages,confidence=IntakeWorker._extract_text(path)
        warnings=IntakeWorker._nepotpuno_procitano(path,pages,used,confidence,text)
    assert used and len(native_ocr)==3 and len(pages)==3
    assert 'NIGHT CLEAR PAGE ONE' in pages[0]
    assert not pages[2].strip(),'blank page invented text'
    if 'NIGHT WEAK PAGE TWO' not in pages[1]:
        assert any('strana 2:' in x for x in warnings),'UNREAD_WEAK_PAGE_NOT_IDENTIFIED'
    assert warnings or failed,'PARTIAL_SCAN_FALSE_COMPLETE'
    assert path.read_bytes()==raw
    proof={'id':'S08-03','ocr_engine':'real Tesseract','native_calls':len(native_ocr),'external_provider_calls':0,
        'page_count':len(pages),'clear_marker_found':True,'weak_marker_found':'NIGHT WEAK PAGE TWO' in pages[1],
        'blank_text_empty':not pages[2].strip(),'warning_pages':[i for i in (1,2,3) if any(f'strana {i}:' in w for w in warnings)],
        'review_required':bool(warnings or failed),'page_text_sha256':[hashlib.sha256(x.encode()).hexdigest() for x in pages],
        'original_preserved':True}
    (root/'evidence/S08-03-real-ocr.json').write_text(json.dumps(proof,indent=2)+'\n',encoding='utf-8')


def test_faint_page_review_is_scoped_and_uniform_blank_stays_blank():
    from shared.ocr_language import selected
    from uploaded_doc.extractor import necitljive_strane_pdf
    path=session_root()/'runtime/frozen/extra/clear-weak-blank.pdf'
    pages=['A sufficiently long already read clear source page.','','']
    assert necitljive_strane_pdf(path,pages)==[]  # unchanged legacy pixel threshold
    with selected('eng'):
        assert necitljive_strane_pdf(path,pages)==[2]


@pytest.mark.asyncio
async def test_actual_worker_keeps_faint_native_scan_in_review(native_ocr,monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4
    from unittest.mock import AsyncMock
    from shared.office_execution import execution
    from shared import intake_documents,intake_segments
    from shared.intake_worker import IntakeWorker
    root=session_root()
    raw=(root/'runtime/frozen/extra/clear-weak-blank.pdf').read_bytes()
    jid=str(uuid4());checks=[]
    source=SimpleNamespace(source_id=jid,check=lambda *args:checks.append(args))
    monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
    monkeypatch.setattr(intake_documents,'get_job_result',AsyncMock(return_value={'document':None}))
    monkeypatch.setattr(intake_segments,'get_segments_for_job',AsyncMock(return_value=[]))
    create=AsyncMock(return_value=str(uuid4()));review=AsyncMock()
    monkeypatch.setattr(intake_documents,'create_document',create)
    monkeypatch.setattr(intake_documents,'insert_entities',AsyncMock(return_value=[]))
    monkeypatch.setattr(intake_documents,'create_review_queue_entry',review)
    monkeypatch.setattr(intake_documents,'write_processing_outcome',AsyncMock())
    worker=IntakeWorker()
    monkeypatch.setattr(worker,'_download_and_decrypt',AsyncMock(return_value=raw))
    classify=AsyncMock(return_value={'document_type':'other','confidence':.99,'method':'heuristic'})
    extract=AsyncMock(return_value=[])
    monkeypatch.setattr(worker,'_classify',classify);monkeypatch.setattr(worker,'_extract_entities',extract)
    with execution(source):
        needs_review=await worker._process({'id':jid,'beni_office_instance_id':str(uuid4()),'mime_type':'application/pdf',
            'content_sha256':hashlib.sha256(raw).hexdigest(),'ocr_language':'eng','storage_path':'beni-office/synthetic/native'})
    assert needs_review is True and len(native_ocr)==3
    assert any(call.args[2]=='ocr_failed' and any('strana 2:' in s for s in call.args[3]) for call in review.await_args_list)
    assert create.await_args.kwargs['ocr_used'] is True
    assert len(create.await_args.kwargs['source_provenance']['pages'])==3
    assert classify.await_count==extract.await_count==1
    assert checks  # existing source-processor checks still reached
