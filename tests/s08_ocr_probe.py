"""Small real OCR gate on generated public synthetic fixtures, no app/model."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from tests.s08_corpus import build
from uploaded_doc.extractor import extract, _detect_ocr_lang


def run():
    results=[]
    with TemporaryDirectory(prefix='s08-parser-') as folder:
        corpus=build(folder)
        for event in corpus['events']:
            if event['file'] not in ('scan.pdf','photo.png','photo.jpg'):continue
            path=Path(event['path'])
            assert hashlib.sha256(path.read_bytes()).hexdigest()==event['raw_sha256']
            text,failed,ocr,pages,confidence=extract(path)
            matches=[marker in text for marker in event['markers']]
            # Only this module's generated, predeclared synthetic source. No
            # user input, account, file argument, private data or raw app log.
            first_lines=[p.strip().splitlines()[0][:80] if p.strip() else '' for p in (pages or [text])]
            result={'file':event['file'],'ocr_language':_detect_ocr_lang(),'ocr_used':ocr,'unreadable':failed,
                'markers_found':matches,'page_count':len(pages) if pages else None,
                'generated_fixture_first_lines':first_lines,'text_sha256':hashlib.sha256(text.encode()).hexdigest()}
            results.append(result)
            print('S08_GENERATED_OCR '+json.dumps(result),flush=True)
    assert len(results)==3 and all(x['ocr_used'] and not x['unreadable'] and all(x['markers_found']) for x in results),'S08_GENERATED_OCR_MARKER_MISMATCH'


if __name__=='__main__':run()
