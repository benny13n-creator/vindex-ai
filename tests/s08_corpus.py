"""Independent, predeclared source inventory; never derives truth from the app."""
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

EXPECTATIONS = Path(__file__).parent / 'fixtures' / 'beni_s08' / 'expectations.json'


def image_bytes(lines, fmt='PNG', *, legacy=False):
    from PIL import Image, ImageDraw, ImageFont
    image = Image.new('RGB', (1800, 1200), 'white')
    draw = ImageDraw.Draw(image)
    if legacy:
        font=ImageFont.load_default(size=42)
    else:
        # Legible print control. Same literal text; legacy rendering remains a
        # reproducible negative fixture, never silently rewritten after OCR.
        try:font=ImageFont.truetype('DejaVuSansMono-Bold.ttf',size=52)
        except OSError:font=ImageFont.truetype('arialbd.ttf',size=52)
    for n, line in enumerate(lines):
        draw.text((80, 80 + n * 95), line, fill='black', font=font)
    out = io.BytesIO(); image.save(out, format=fmt)
    return out.getvalue()


def pdf_bytes(lines, scanned=False, *, legacy=False):
    import fitz
    doc = fitz.open()
    for line in lines:
        page = doc.new_page()
        if scanned:
            page.insert_image(page.rect, stream=image_bytes([line, 'Synthetic document for archive qualification.',
                'Case P 1234/2026. Amount 18.000 dinara.', 'This is not a real client document.'],legacy=legacy))
        else:
            page.insert_text((60, 80), line + '\nSynthetic source, case P 1234/2026.\nAmount 18.000 dinara.', fontsize=14)
    try:return doc.tobytes(no_new_id=True)
    finally:doc.close()


def docx_bytes():
    from docx import Document
    from datetime import datetime, timezone
    document = Document()
    document.core_properties.created = document.core_properties.modified = datetime(2000, 1, 1, tzinfo=timezone.utc)
    document.add_paragraph('S08 DOCX PARAGRAPH')
    document.add_paragraph('Čačak — sintetička dokumentacija, iznos nije potvrđen.')
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = 'S08 TABLE CELL'; table.cell(0, 1).text = '18.000 dinara'
    raw = io.BytesIO(); document.save(raw)
    stable = io.BytesIO()
    with ZipFile(io.BytesIO(raw.getvalue())) as src, ZipFile(stable, 'w', ZIP_DEFLATED) as dst:
        for name in sorted(src.namelist()):
            info = ZipInfo(name, date_time=(2000, 1, 1, 0, 0, 0)); info.compress_type = ZIP_DEFLATED
            dst.writestr(info, src.read(name))
    return stable.getvalue()


def build(root):
    root = Path(root); root.mkdir(parents=True, exist_ok=True)
    expected = json.loads(EXPECTATIONS.read_text(encoding='utf-8'))
    files = {
        ('A', 'digital.pdf'): pdf_bytes(['S08 DIGITAL PAGE ONE', 'S08 DIGITAL PAGE TWO']),
        ('B', 'digital.pdf'): pdf_bytes(['S08 OFFICE B PAGE ONE', 'S08 OFFICE B PAGE TWO']),
        ('A', 'scan.pdf'): pdf_bytes(['S08 SCANNED PAGE ONE', 'S08 SCANNED PAGE TWO'], scanned=True),
        ('A', 'contract.docx'): docx_bytes(),
        ('A', 'notes.txt'): 'S08 TXT SOURCE\nČačak — iznos nije potvrđen.\n'.encode(),
        ('A', 'photo.png'): image_bytes(['S08 IMAGE SOURCE', 'Synthetic source for review.', 'Amount 18.000 dinara.']),
        ('A', 'photo.jpg'): image_bytes(['S08 IMAGE SOURCE', 'Synthetic source for review.', 'Amount 18.000 dinara.'], 'JPEG'),
        ('A', 'broken.pdf'): b'%PDF-1.7\nS08 synthetic corrupt PDF, missing object table.',
        ('A', 'bundle.zip'): b'PK\x03\x04S08 unsupported synthetic archive'
    }
    for event in expected['events']:
        data = files[event['office'], event['file']]
        path = root / event['office'] / event['event'].split('/')[1] / event['file']
        path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(data)
        event.update(path=str(path), byte_count=len(data), raw_sha256=hashlib.sha256(data).hexdigest())
    (root / 'frozen-expectations.json').write_text(json.dumps(expected, ensure_ascii=False, indent=2), encoding='utf-8')
    return expected


def reconcile(expected, observed):
    """Compare identity sets and per-event facts, not just matching totals."""
    rows = expected['events']
    if len(observed) != len(rows) or len({x['event'] for x in observed}) != len(rows):
        raise AssertionError('S08_INVENTORY_CARDINALITY')
    actual = {x['event']: x for x in observed}
    if set(actual) != {x['event'] for x in rows}:raise AssertionError('S08_INVENTORY_IDENTITIES')
    for event in rows:
        result = actual[event['event']]
        if result['state'] != event['expect']:raise AssertionError('S08_UNEXPECTED_STATE_' + event['event'])
        if event['expect'] != 'rejected':
            if result['raw_sha256'] != event['raw_sha256']:raise AssertionError('S08_ORIGINAL_CHANGED')
            if result['office'] != event['office'] or result['matter'] != event['matter']:raise AssertionError('S08_WRONG_OWNER_OR_MATTER')
    accepted = [x for x in observed if x['state'] != 'rejected']
    if len({x['job_id'] for x in accepted}) != expected['accepted_jobs']:raise AssertionError('S08_DUPLICATE_JOB')
    return True
