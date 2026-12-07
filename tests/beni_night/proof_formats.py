"""S08-04 supported formats, exact Unicode/table text, honest unpaginated sources."""
import hashlib
import io
from pathlib import Path
import pytest
from shared.intake_provenance import evidence,verify_original
from tests.s08_corpus import image_bytes
from tests.beni_night.proof_ocr import native_ocr

TEXT='\u010ca\u010dak: \u0107irilica, \u0161uma, \u017ealba, \u0111ak. \u0421\u0443\u0434: \u043d\u0430\u0446\u0440\u0442 \u043d\u0438\u0458\u0435 \u043f\u043e\u0441\u043b\u0430\u0442.'

@pytest.mark.parametrize('kind',['docx','txt'])
def test_real_text_formats_preserve_diacritics_and_no_physical_page(tmp_path,kind):
    from shared.intake_worker import IntakeWorker
    mime='text/plain'
    if kind=='txt':raw=(TEXT+'\nSYNTHETIC 18.000 dinara.\n').encode()
    else:
        from docx import Document
        doc=Document();doc.add_paragraph(TEXT)
        table=doc.add_table(rows=1,cols=2);table.cell(0,0).text='SYNTHETIC TABLE';table.cell(0,1).text='18.000 dinara'
        output=io.BytesIO();doc.save(output);raw=output.getvalue()
        mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    path=tmp_path/('source.'+kind);path.write_bytes(raw)
    text,failed,ocr,pages,confidence=IntakeWorker._extract_text(path)
    assert not failed and not ocr and pages is None
    assert TEXT in text and '18.000 dinara' in text
    if kind=='docx':assert 'SYNTHETIC TABLE' in text
    job={'id':'synthetic-'+kind,'mime_type':mime,'content_sha256':hashlib.sha256(raw).hexdigest()}
    record=evidence(job,raw,text,pages,ocr)
    assert record['unit']=='document' and record['pages']==[]
    assert path.read_bytes()==raw

@pytest.mark.parametrize('kind,mime,fmt',[('png','image/png','PNG'),('jpg','image/jpeg','JPEG')])
def test_real_image_ocr_has_source_image_and_no_invented_pdf_pages(tmp_path,native_ocr,kind,mime,fmt):
    from shared.intake_worker import IntakeWorker
    from shared.ocr_language import selected
    raw=image_bytes(['NIGHT IMAGE SOURCE','Synthetic source for review.','The draft was NOT sent.'],fmt)
    path=tmp_path/('source.'+kind);path.write_bytes(raw)
    with selected('eng'):text,failed,used,pages,confidence=IntakeWorker._extract_text(path)
    assert used and not failed and len(native_ocr)==1 and 'NIGHT IMAGE SOURCE' in text
    job={'id':'synthetic-'+kind,'mime_type':mime,'content_sha256':hashlib.sha256(raw).hexdigest()}
    record=evidence(job,raw,text,pages,used,'eng')
    assert record['unit']=='image' and record['pages']==[] and pages is None
    assert path.read_bytes()==raw

def test_invalid_utf8_stops_instead_of_losing_original_bytes():
    raw=b'\xff\xfe NOT UTF8'
    with pytest.raises(UnicodeError):verify_original({'mime_type':'text/plain','content_sha256':hashlib.sha256(raw).hexdigest()},raw)
