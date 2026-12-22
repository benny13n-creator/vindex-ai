"""Independent local OOXML/PDF reader; never invokes application renderers."""
import json,hashlib
from pathlib import Path
from zipfile import ZipFile
from defusedxml import ElementTree as ET

def run():
    root=Path('/lab/control/output10-evidence');cfg=json.loads(Path('/lab/control/output10-private.json').read_text())
    e=cfg['expected'];proof=json.loads((root/'browser.json').read_text())
    assert proof['status']=='PASS','OUTPUT10_BROWSER_NOT_PASSED'
    with ZipFile(root/'word.docx') as z:
        assert 'SYNTHETIC OFFICE X' in z.read('word/header1.xml').decode()
        assert 'SYNTHETIC OFFICE X' in z.read('word/footer1.xml').decode() and b'PAGE' in z.read('word/footer1.xml')
        media=[n for n in z.namelist() if n.startswith('word/media/')]
        assert len(media)==1 and hashlib.sha256(z.read(media[0])).hexdigest()==e['logo_sha256']
        xml=ET.fromstring(z.read('word/document.xml'));ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        text='\n'.join(''.join(t.itertext()) for t in xml.findall('.//w:t',ns))
        assert all(value in text for value in ('20.000','Advokatska napomena ostaje.','ћирилица','čćžšđ'))
        assert all(value not in text for value in ('18.000','SYNTHETIC B ONLY','UNSAVED MUST NOT EXPORT'))
        assert len(xml.findall('.//w:br[@w:type="page"]',ns))==1
        assert not any(b'TargetMode="External"' in z.read(n) for n in z.namelist() if n.endswith('.rels'))
    import pymupdf
    with pymupdf.open(root/'invoice.pdf') as pdf:text='\n'.join(page.get_text() for page in pdf)
    for value in (proof['invoice_id'],proof['invoice_number'],e['matter_a'],e['client_a'],'2.400,90','RSD','izdata'):
        assert value in text,'OUTPUT10_INDEPENDENT_PDF_CONTENT'
    result={'status':'PASS','word':'OOXML/header/footer/logo/page break/selected saved content','pdf':'independent PyMuPDF matches committed identity, total, currency and status','source':proof['source']}
    (root/'file-inspection.json').write_text(json.dumps(result,indent=2)+'\n')

if __name__=='__main__':run()
