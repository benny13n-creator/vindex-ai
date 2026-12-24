"""Explicit real local Tesseract test. Normal HTTP/worker/context; Auth/DB/Storage remain named doubles."""
import hashlib,os,shutil
from pathlib import Path
from tests.test_output10_confirmed_context import exercise,solo,storage_metadata
def test_real_ocr_finalizer_uses_the_worker_language(solo,storage_metadata,monkeypatch):
    import pytesseract
    import uploaded_doc.extractor as extractor
    from shared.ocr_language import current,selected
    binary=shutil.which('tesseract') or str(Path('C:/Users/Benny/.codex/visualizations/2026/12/05/01a2450f-30b6-7152-baa2-d30098692158/night-01-scan-intake/runtime/ocr-tools/Library/bin/tesseract.exe'))
    assert Path(binary).is_file(),'REAL_TESSERACT_REQUIRED'
    if os.name=='nt':
        monkeypatch.setenv('PATH',str(Path(binary).parent)+os.pathsep+os.environ['PATH'])
        monkeypatch.setenv('TESSDATA_PREFIX',str(Path(binary).parents[2]/'share/tessdata'))
    monkeypatch.setattr(pytesseract.pytesseract,'tesseract_cmd',binary)
    assert {'eng','srp','srp_latn'}.issubset(pytesseract.get_languages(config='')),'THREE_REAL_LANGUAGE_PACKS_REQUIRED'
    real=extractor.extract
    texts=[]
    def probe(path):
        result=real(path);assert not result[1] and result[2] and len(result[3])==2
        texts.append(result[0])
        return result
    # Compare real output, not the sentinel's exact spelling.
    import tests.test_output10_confirmed_context as common
    frozen=Path(__file__).resolve().parents[2]/'tests/night01_b4/fields.pdf'
    with selected('eng',required=True):baseline=real(frozen)[0]
    monkeypatch.setattr(common,'LATIN',baseline)
    proof=exercise(solo,monkeypatch,extractor_probe=probe)
    assert texts==[baseline,baseline]
    print('REAL_OCR_LANGUAGE_CONTINUITY',{'languages':proof['languages'],'original_hash_same':proof['source_hash_same'],
      'prompt_case':proof['prompt_case'],'prompt_court':proof['prompt_court'],'text_sha256':hashlib.sha256(baseline.encode()).hexdigest()})

