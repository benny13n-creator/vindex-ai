"""Explicit local OCR language for a registered source, never text rewriting."""
from contextlib import contextmanager
from contextvars import ContextVar

class OCRLanguageUnconfirmed(ValueError):
    pass


LANGUAGES=frozenset({'eng','srp_latn+eng','srp+eng'})
_selected=ContextVar('source_ocr_language',default=None)


def current():
    state=_selected.get()
    return state[0] if state is not None else None


def active():
    return _selected.get() is not None


def resolve():
    value=current()
    if value not in LANGUAGES:raise OCRLanguageUnconfirmed('OCR_SOURCE_LANGUAGE_UNCONFIRMED')
    import pytesseract
    try:available=set(pytesseract.get_languages(config=''))
    except Exception:raise OCRLanguageUnconfirmed('OCR_SOURCE_LANGUAGE_UNAVAILABLE') from None
    if not set(value.split('+')).issubset(available):
        raise OCRLanguageUnconfirmed('OCR_SOURCE_LANGUAGE_UNAVAILABLE')
    return value


@contextmanager
def selected(value, *, required=False):
    if value is None and not required:
        yield
        return
    if value is not None and (not isinstance(value,str) or value not in LANGUAGES):
        raise OCRLanguageUnconfirmed('OCR_SOURCE_LANGUAGE_UNCONFIRMED')
    # Validate installed packs only when OCR is actually needed. Digital PDF,
    # DOCX and TXT must not depend on a Tesseract installation/language pack.
    token=_selected.set((value,))
    try:yield
    finally:_selected.reset(token)
