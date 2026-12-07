"""Bounded real local engine readiness. BLOCKED is exit 2, never SKIP or PASS."""
import json
import os
from pathlib import Path
import shutil
import sys
from tests.beni_night import offline


def main():
    import pytesseract
    candidates=[Path(__file__).resolve().parents[3]/'runtime/ocr/Library/bin/tesseract.exe',
                Path('C:/Program Files/Tesseract-OCR/tesseract.exe'),
                Path('C:/Users/Benny/AppData/Local/Programs/Tesseract-OCR/tesseract.exe'),
                Path(sys.prefix)/'Library/bin/tesseract.exe']
    found=shutil.which('tesseract')
    if not found:
        found=next((str(p) for p in candidates if p.is_file()),None)
    if found:
        pytesseract.pytesseract.tesseract_cmd=found
        binary=Path(found)
        os.environ['PATH']=str(binary.parent)+os.pathsep+os.environ.get('PATH','')
        data=binary.parents[2]/'share/tessdata'
        if (data/'eng.traineddata').is_file():os.environ['TESSDATA_PREFIX']=str(data)
    result={'id':'S08-03','outcome':'BLOCKED','real_ocr':'NOT_RUN',
            'engine_probe_attempts':0,'engine_probe_succeeded':False,
            'configured_engine_found':bool(found),
            'checked_known_paths':{str(p):p.is_file() for p in candidates},
            'required_fixture':'runtime/frozen/extra/clear-weak-blank.pdf',
            'fixture_ocr_results':None,'reason':None,
            'historical_ci':'retained; prior clear-source OCR proof does not execute this new three-page local case'}
    try:
        result['engine_probe_attempts']+=1
        result['engine_version']=str(pytesseract.get_tesseract_version())
        result['engine_probe_succeeded']=True
        languages=pytesseract.get_languages(config='')
        result['eng_available']='eng' in languages
        if not result['eng_available']:result['reason']='LOCAL_ENG_MODEL_UNAVAILABLE'
        else:
            result['outcome']='READY_FOR_REAL_OCR_TEST'
            result['reason']='ENGINE_ONLY; scan acceptance remains NOT_RUN'
    except pytesseract.TesseractNotFoundError:
        result['reason']='LOCAL_TESSERACT_EXECUTABLE_UNAVAILABLE'
    except Exception as exc:
        result['reason']='LOCAL_ENGINE_PROBE_FAILED'
        result['safe_error_type']=type(exc).__name__
    result['network']=offline.snapshot()
    target=Path('../evidence/S08-03-readiness.json')
    target.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))
    return 0 if result['outcome']=='READY_FOR_REAL_OCR_TEST' else 2

if __name__=='__main__':raise SystemExit(main())
