"""Bounded, content-free source evidence. No inferred physical DOCX/TXT pages."""
import hashlib
import os


def enabled():
    return os.environ.get('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED') == '1'


def digest(value):
    return hashlib.sha256(value).hexdigest()


def verify_original(job, raw):
    if digest(raw) != job.get('content_sha256'):
        raise ValueError('INTAKE_ORIGINAL_HASH_MISMATCH')


def evidence(job, raw, text, pages, ocr_used):
    verify_original(job, raw)
    if pages is not None and len(pages) > 2000:
        raise ValueError('INTAKE_PAGE_EVIDENCE_LIMIT')
    mime = job.get('mime_type', '')
    unit = 'page' if mime == 'application/pdf' and pages is not None else (
        'image' if mime in ('image/png', 'image/jpeg') else 'document')
    return {
        'version': 1, 'source_id': job['id'], 'original_sha256': digest(raw),
        'text_sha256': digest(text.encode('utf-8')), 'unit': unit,
        'ocr_used': bool(ocr_used),
        'pages': [{'number': i + 1, 'text_sha256': digest(p.encode('utf-8')),
                   'characters': len(p)} for i, p in enumerate(pages or [])],
    }


def public_evidence(value):
    """Only a structurally valid persisted record is presented as evidence."""
    if not isinstance(value, dict) or value.get('version') != 1:
        return None
    return value
