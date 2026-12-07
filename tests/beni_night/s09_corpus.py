"""S09 frozen physical input bytes; expectations never come from application rows."""
import hashlib,io,json
from pathlib import Path
from uuid import uuid4

FORMATS=('pdf','scan','docx','txt','png','jpg','txt','pdf','txt','error')

def build(folder):
    import fitz
    from PIL import Image,ImageDraw,ImageFont
    from docx import Document
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);rows=[]
    def raster(marker,fmt):
        image=Image.new('RGB',(1000,700),'white');draw=ImageDraw.Draw(image)
        font=ImageFont.load_default(size=30)
        for n,text in enumerate([marker,'SYNTHETIC INPUT ONLY.','Amount 18000 dinara.','Not sent.']):draw.text((35,40+65*n),text,font=font,fill='black')
        b=io.BytesIO();image.save(b,format=fmt);return b.getvalue()
    for i in range(500):
        kind=FORMATS[i%10];marker=f'NIGHT BATCH SOURCE {i:04d}';pages=None;outcome='review';duplicate=None
        if kind in ('pdf','scan'):
            doc=fitz.open();pages=1+i%3 if kind=='pdf' else 1
            for n in range(pages):
                page=doc.new_page()
                if kind=='scan':page.insert_image(page.rect,stream=raster(marker,'PNG'))
                else:page.insert_text((45,60),marker+f' PAGE {n+1}\n'+('Synthetic local source statement.\n'*(2+i%12)),fontsize=13)
            raw=doc.tobytes(no_new_id=True);doc.close();ext='pdf';mime='application/pdf'
        elif kind=='docx':
            doc=Document();doc.add_paragraph(marker);doc.add_paragraph('Synthetic paragraph. '*(1+i%20));table=doc.add_table(rows=1,cols=2);table.cell(0,0).text='Amount';table.cell(0,1).text='18000 dinara'
            b=io.BytesIO();doc.save(b);raw=b.getvalue();ext='docx';mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        elif kind in ('png','jpg'):
            ext=kind;mime='image/png' if kind=='png' else 'image/jpeg';raw=raster(marker,'PNG' if kind=='png' else 'JPEG')
        elif kind=='txt':ext='txt';mime='text/plain';raw=(marker+'\nSynthetic source. '*(1+i%120)).encode()
        else:
            case=(i//10)%5
            if case==0:ext='txt';mime='text/plain';raw=b'';outcome='rejected'
            elif case==1:ext='zip';mime='application/zip';raw=b'PK\x03\x04NIGHT UNSUPPORTED '+str(i).encode();outcome='rejected'
            elif case==2:ext='pdf';mime='application/pdf';raw=b'%PDF-1.7\nNIGHT CORRUPTED '+str(i).encode();outcome='failed'
            elif case==3:ext='txt';mime='text/plain';raw=b'\xff\xfe\xffNIGHT INVALID UTF8 '+str(i).encode();outcome='failed'
            else:ext='pdf';mime='application/pdf';raw=b'NOT A PDF '+str(i).encode();outcome='rejected'
        # A genuinely new delivery repeats bytes, not the source receipt. It has its own physical file.
        if i%50==36:
            previous=rows[i-10];raw=Path(previous['path']).read_bytes();ext=previous['extension'];mime=previous['mime'];pages=previous['physical_pages'];duplicate=previous['input_id']
        path=folder/f'{i:04d}'/f'same-name-{i%7}.{ext}';path.parent.mkdir(exist_ok=True);path.write_bytes(raw)
        rows.append(dict(input_id=f'I{i:04d}',index=i,path=str(path.resolve()),filename=path.name,extension=ext,mime=mime,byte_count=len(raw),sha256=hashlib.sha256(raw).hexdigest(),physical_pages=pages,expect=outcome,duplicate_of=duplicate,
                         receipt_A=str(uuid4()),receipt_B=str(uuid4()),matter_A='TEST-01' if outcome=='review' else None,matter_B=None if outcome!='review' or i%17==0 else ('TEST-01','TEST-02','TEST-03')[i%3],owner_B='B' if i%11==0 else 'A'))
    link_expectations(rows)
    manifest=dict(version=1,frozen_before_app=True,events=rows,total_bytes=sum(x['byte_count'] for x in rows),defined_pdf_pages=sum(x['physical_pages'] or 0 for x in rows),image_files=sum(x['extension'] in ('png','jpg') for x in rows),distinct_hashes=len({x['sha256'] for x in rows}))
    (folder/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    return manifest

def reconcile(expected,observed):
    assert len(observed)==len(expected),'S09_CARDINALITY'
    actual={x['input_id']:x for x in observed};assert len(actual)==len(observed),'S09_DUPLICATE_ID'
    assert set(actual)=={x['input_id'] for x in expected},'S09_IDENTITIES'
    for row in expected:
        got=actual[row['input_id']]
        assert got['outcome']==row['expect'],('S09_OUTCOME',row['input_id'],got['outcome'],row['expect'])
        assert got['sha256']==row['sha256'],'S09_SOURCE_CHANGED'
        if row['expect']!='rejected':assert got.get('job_id'),'S09_MISSING_JOB'
    jobs=[x['job_id'] for x in observed if x.get('job_id')];assert len(set(jobs))==len(jobs),'S09_DUPLICATE_JOB'
    return True


def link_expectations(rows):
    """Freeze the existing cross-case duplicate rule before application calls."""
    seen={}
    for row in rows:
        key=(row['owner_B'],row['sha256']);matter=row['matter_B']
        row['link_expect_B']='none' if matter is None else ('review_duplicate' if key in seen and seen[key]!=matter else 'linked')
        if row['expect']=='review' and matter and row['link_expect_B']=='linked':seen[key]=matter
    return rows
