"""Bounded, content-free source evidence. No inferred physical DOCX/TXT pages."""
import hashlib
import os


def enabled():
    return os.environ.get('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED') == '1'


def digest(value):
    return hashlib.sha256(value).hexdigest()


def render_original_page(raw, page):
    """Existing local PDF library only; no OCR, extraction or model call.

    The output is a view, never a new original or a verified field.
    """
    import fitz
    if type(page) is not int or not 1 <= page <= 2000 or len(raw)>25*1024*1024 or not raw.startswith(b'%PDF-'):
        raise ValueError('ORIGINAL_VIEW_UNAVAILABLE')
    with fitz.open(stream=raw, filetype='pdf') as pdf:
        if pdf.needs_pass or page>len(pdf):raise IndexError('ORIGINAL_PAGE_UNAVAILABLE')
        p=pdf[page-1]
        if p.rect.width*p.rect.height*1.25**2>16_000_000:
            raise ValueError('ORIGINAL_VIEW_LIMIT')
        return p.get_pixmap(matrix=fitz.Matrix(1.25,1.25),alpha=False).tobytes('png')


def verify_original(job, raw):
    if digest(raw) != job.get('content_sha256'):
        raise ValueError('INTAKE_ORIGINAL_HASH_MISMATCH')
    mime = job.get('mime_type')
    signatures = {'application/pdf': b'%PDF-', 'image/png': b'\x89PNG\r\n\x1a\n',
                  'image/jpeg': b'\xff\xd8\xff',
                  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': b'PK\x03\x04'}
    if mime in signatures and not raw.startswith(signatures[mime]):
        raise ValueError('INTAKE_ORIGINAL_FORMAT_MISMATCH')
    if mime == 'text/plain':
        raw.decode('utf-8')  # strict; never discard unreadable original bytes


def evidence(job, raw, text, pages, ocr_used, ocr_language=None):
    verify_original(job, raw)
    if pages is not None and len(pages) > 2000:
        raise ValueError('INTAKE_PAGE_EVIDENCE_LIMIT')
    mime = job.get('mime_type', '')
    unit = 'page' if mime == 'application/pdf' and pages is not None else (
        'image' if mime in ('image/png', 'image/jpeg') else 'document')
    return {
        'version': 1, 'source_id': job['id'], 'original_sha256': digest(raw),
        'text_sha256': digest(text.encode('utf-8')), 'unit': unit,
        'ocr_used': bool(ocr_used), 'ocr_language': ocr_language if ocr_used else None,
        'pages': [{'number': i + 1, 'text_sha256': digest(p.encode('utf-8')),
                   'characters': len(p)} for i, p in enumerate(pages or [])],
    }


def locate_entities(record, entities, text, pages):
    """Literal matches only. Normalized/absent values never get invented pages."""
    locations=[]
    for entity in entities:
        value=entity.get('value')
        value=value if isinstance(value,str) and value else None
        matches=[i+1 for i,p in enumerate(pages or []) if value and value in p]
        found=bool(value and value in text)
        locations.append({'entity_type':entity['entity_type'],
            'value_sha256':digest(value.encode()) if value else None,
            'pages':matches,
            'status':'NO_VALUE' if not value else ('AMBIGUOUS' if len(matches)>1 else ('FOUND' if found else 'NOT_LOCATED'))})
    return {**record,'entity_locations':locations}


def entity_location(record,entity):
    if not isinstance(record,dict):return None
    corrected=entity.get('corrected_value')
    if isinstance(corrected,str) and corrected and corrected!=entity.get('value'):
        return {'status':'LAWYER_CORRECTED','pages':[]}
    value=entity.get('value'); sha=digest(value.encode()) if isinstance(value,str) and value else None
    matches=[x for x in record.get('entity_locations',[]) if x.get('entity_type')==entity.get('entity_type') and x.get('value_sha256')==sha]
    return matches[0] if len(matches)==1 else None
