"""Frozen bytes and source expectations independent of application outcomes."""
import hashlib
import io
import json
from pathlib import Path
from tests.s08_corpus import build, image_bytes

def build_night(folder):
    import fitz
    from PIL import Image,ImageDraw
    folder=Path(folder)
    base=build(folder/'base')
    doc=fitz.open()
    literals=[]
    for n in range(1,4):
        marker=f'NIGHT SOURCE PAGE {n} ONLY'
        literals.append(marker)
        page=doc.new_page()
        page.insert_text((55,70),marker+'\n'+('Synthetic source statement, no legal decision.\n'*12),fontsize=12)
    digital=doc.tobytes(no_new_id=True);doc.close()
    clear=image_bytes(['NIGHT CLEAR PAGE ONE','Synthetic scan for local review.','The draft was NOT sent.'])
    weak=Image.new('RGB',(1800,1200),'white');draw=ImageDraw.Draw(weak)
    draw.text((80,80),'NIGHT WEAK PAGE TWO',fill=(254,254,254))
    weakraw=io.BytesIO();weak.save(weakraw,format='PNG')
    blank=Image.new('RGB',(1800,1200),'white');blankraw=io.BytesIO();blank.save(blankraw,format='PNG')
    scan=fitz.open()
    for raw in (clear,weakraw.getvalue(),blankraw.getvalue()):
        page=scan.new_page();page.insert_image(page.rect,stream=raw)
    scanned=scan.tobytes(no_new_id=True);scan.close()
    extra=[('N/D1','digital-three-pages.pdf',digital,3,'REVIEW_WITH_THREE_SOURCE_PAGES',literals),
           ('N/S1','clear-weak-blank.pdf',scanned,3,'PARTIAL_REVIEW_NOT_COMPLETE',['NIGHT CLEAR PAGE ONE','NIGHT WEAK PAGE TWO','']),
           ('N/Z1','empty.txt',b'',None,'REJECTED_EMPTY',[]),
           ('N/L1','too-large.txt',b'x'*(25*1024*1024+1),None,'REJECTED_SIZE',[])]
    rows=[]
    for identity,name,raw,pages,outcome,markers in extra:
        path=folder/'extra'/name;path.parent.mkdir(exist_ok=True);path.write_bytes(raw)
        rows.append({'event':identity,'file':name,'path':str(path),'raw_sha256':hashlib.sha256(raw).hexdigest(),'byte_count':len(raw),'physical_pages':pages,'expectation':outcome,'source_literals':markers,'office':'A','matter':'TEST-01'})
    manifest={'version':1,'basis':'predeclared test inputs, not application readback','base':base,'extra':rows,
              'scan_page_expectations':['literal must be found','unreliable/absent text requires explicit review','blank must never invent source text'],
              'source_vs_derived':'source_literals are original fixture facts; generated output is independently checked, never used to create this manifest'}
    (folder/'night-frozen-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return manifest
