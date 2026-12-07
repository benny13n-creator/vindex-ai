"""Explicit source policy; real OCR quality is a separate native/service gate."""
import asyncio
from PIL import Image
import pytest
from shared.ocr_language import current, selected
from uploaded_doc.extractor import _detect_ocr_lang, _ocr_image


@pytest.mark.parametrize('value',['eng','srp_latn+eng','srp+eng'])
def test_source_selects_exact_installed_language_without_rewriting(monkeypatch,value):
    monkeypatch.setattr('pytesseract.get_languages',lambda **kw:['eng','srp','srp_latn'])
    with selected(value):assert _detect_ocr_lang()==value
    assert current() is None


@pytest.mark.parametrize('value',[None,'sr','https://example.invalid','eng+srp',''])
def test_missing_unknown_or_unapproved_source_language_is_denied(value):
    with pytest.raises(ValueError,match='OCR_SOURCE_LANGUAGE_UNCONFIRMED'):
        with selected(value,required=True):_detect_ocr_lang()
    assert current() is None


def test_missing_language_pack_never_substitutes_english(monkeypatch):
    monkeypatch.setattr('pytesseract.get_languages',lambda **kw:['eng'])
    with pytest.raises(ValueError,match='OCR_SOURCE_LANGUAGE_UNAVAILABLE'):
        with selected('srp+eng'):_detect_ocr_lang()


def test_selected_transport_failure_never_retries_another_language(monkeypatch):
    monkeypatch.setattr('pytesseract.get_languages',lambda **kw:['eng','srp'])
    calls=[]
    def failure(*args,**kwargs):
        calls.append(kwargs['lang']);raise RuntimeError('synthetic local OCR timeout')
    monkeypatch.setattr('pytesseract.image_to_data',failure)
    with selected('srp+eng'):
        assert _ocr_image(Image.new('RGB',(50,50),'white'),'srp+eng')==('',None)
    assert calls==['srp+eng'] and current() is None


@pytest.mark.asyncio
async def test_parallel_source_contexts_do_not_change_each_other(monkeypatch):
    monkeypatch.setattr('pytesseract.get_languages',lambda **kw:['eng','srp'])
    async def read(language):
        with selected(language):return await asyncio.to_thread(_detect_ocr_lang)
    assert await asyncio.gather(read('eng'),read('srp+eng'))==['eng','srp+eng']
    assert current() is None


def test_sufficient_digital_pdf_does_not_require_ocr_language_or_installation(tmp_path,monkeypatch):
    from tests.s08_corpus import pdf_bytes
    from uploaded_doc.extractor import extract
    path=tmp_path/'digital.pdf';path.write_bytes(pdf_bytes(['S08 TEXT PAGE with sufficient genuine digital text to avoid the scanned-document threshold.']))
    def forbidden(**kwargs):raise AssertionError('OCR lookup for digital text')
    monkeypatch.setattr('pytesseract.get_languages',forbidden)
    with selected(None,required=True):text,failed,ocr,pages,confidence=extract(path)
    assert not failed and not ocr and 'S08 TEXT PAGE' in text and len(pages)==1


def test_short_digital_text_is_retained_for_review_if_ocr_policy_unknown(tmp_path,monkeypatch):
    from tests.s08_corpus import pdf_bytes
    from uploaded_doc.extractor import extract
    path=tmp_path/'short.pdf';path.write_bytes(pdf_bytes(['S08 TEXT PAGE']))
    def forbidden(**kwargs):raise AssertionError('Unapproved OCR language lookup')
    monkeypatch.setattr('pytesseract.get_languages',forbidden)
    with selected(None,required=True):text,failed,ocr,pages,confidence=extract(path)
    assert failed and not ocr and 'S08 TEXT PAGE' in text and len(pages)==1


def test_confirmed_english_source_does_not_claim_missing_serbian_packs(monkeypatch):
    from uploaded_doc.extractor import upozorenje_jezika_ocr
    monkeypatch.setattr('pytesseract.get_languages',lambda **kw:['eng'])
    assert upozorenje_jezika_ocr() is not None  # legacy contract unchanged
    with selected('eng'):assert upozorenje_jezika_ocr() is None
    assert upozorenje_jezika_ocr() is not None
