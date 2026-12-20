"""Explicit local Tesseract; real PG in cold-reader test, Auth/HTTP DB doubles in worker test."""
import hashlib,json,os,subprocess,sys
from pathlib import Path
from uuid import uuid4
import psycopg
from tests.test_osb002_solo_tok import solo,A,_radnik
from tests.test_night01_ocr_admission import storage_metadata,upload
from tests.test_night01_fields_postgres import cluster,data,source_data,source_job

ROOT=Path(__file__).resolve().parents[2]


def native(monkeypatch):
    import pytesseract
    binary=Path(os.environ['NIGHT01_TESSERACT']).resolve();assert binary.is_file()
    monkeypatch.setattr(pytesseract.pytesseract,'tesseract_cmd',str(binary))
    assert 'eng' in pytesseract.get_languages(config='')
    return pytesseract


def test_clear_scan_normal_http_fresh_worker_and_unconfirmed_stops(solo,storage_metadata,monkeypatch):
    from shared.intake_worker import IntakeWorker
    import shared.intake_extract as extraction
    client,db=solo;monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1');tess=native(monkeypatch)
    calls=[];real=tess.image_to_data
    def observed(*a,**kw):calls.append(kw['lang']);return real(*a,**kw)
    monkeypatch.setattr(tess,'image_to_data',observed)
    async def literal(text):
        return {k:(v,.9) for k,v in {'court':'Osnovni sud u Beogradu','plaintiff':'Ana Test','defendant':'Bora Test'}.items() if v in text}
    monkeypatch.setattr(extraction,'extract_free_text_entities',literal)
    raw=(ROOT/'tests/night01_b4/fields.pdf').read_bytes()
    accepted=upload(client,raw,str(uuid4()),'eng').json()['rezultati'][0];assert accepted['ok']
    job=db.tabele['intake_jobs'][0];assert job['ocr_language']=='eng' and job['status']=='received'
    assert _radnik() is True
    read=client.get('/api/smart-intake/jobs/'+job['id'],headers=A).json()
    assert read['job']['id']==accepted['job_id'] and read['dokument']['ocr_koriscen'] is True
    source=read['dokument']['poreklo'];assert source['ocr_language']=='eng' and len(source['pages'])==2
    assert any(e['entity_type']=='court' and e['izvorna_lokacija']['pages']==[2] for e in read['entiteti'])
    assert calls==['eng','eng'] and read['potrebna_provera']['razlog']!='ocr_failed'
    before=len(calls)
    missing=upload(client,raw,str(uuid4())).json()['rezultati'][0];assert missing['ok']
    assert _radnik() is True
    held=client.get('/api/smart-intake/jobs/'+missing['job_id'],headers=A).json()
    assert held['job']['status']=='awaiting_review' and held['dokument']['ocr_koriscen'] is False
    assert held['potrebna_provera']['razlog']=='ocr_failed' and len(calls)==before
    missing_extra=len(calls)-before
    bad_raw=(ROOT/'tests/night01_b4/poor-scan.pdf').read_bytes()
    poor=upload(client,bad_raw,str(uuid4()),'eng').json()['rezultati'][0];assert poor['ok'] and _radnik() is True
    bad=client.get('/api/smart-intake/jobs/'+poor['job_id'],headers=A).json()
    assert bad['job']['status']=='awaiting_review' and bad['potrebna_provera']['razlog']=='ocr_failed'
    assert bad['job'].get('predmet_id') is None and len(calls)==before+1
    print('NATIVE_HTTP_WORKER '+json.dumps({'same_job':True,'ocr_used':True,'pages':2,'physical_tesseract_calls':before,'unconfirmed_additional_tesseract_calls':missing_extra,'poor_scan_extra_tesseract_calls':len(calls)-before,'external_adapters':'EXPLICIT_LOCAL_DOUBLES','scope':'real Tesseract + normal handler/worker; synthetic Auth/DB/Storage doubles'}))


def test_new_process_claim_reads_durable_policy_and_real_ocr(cluster,source_data,tmp_path,monkeypatch):
    native(monkeypatch);d=source_data;raw=ROOT/'tests/night01_b4/fields.pdf'
    with psycopg.connect(**cluster.db,autocommit=True) as c:
        c.execute('SET ROLE service_role');jid=source_job(c,d['actor'],'cold:'+str(uuid4()))
    cfg=tmp_path/'private.json';cfg.write_text(json.dumps({'db':cluster.db,'job':str(jid),'raw':str(raw),'tesseract':os.environ['NIGHT01_TESSERACT']}));cfg.chmod(0o600)
    code=r"""import hashlib,json,sys,socket
from pathlib import Path
import psycopg,pytesseract
from shared.ocr_language import selected
from uploaded_doc.extractor import extract
cfg=json.loads(Path(sys.argv[1]).read_text())
def deny(*a,**k):raise RuntimeError('CHILD_PYTHON_OUTBOUND_REFUSED')
socket.getaddrinfo=deny;socket.socket.connect=deny;socket.socket.connect_ex=deny
pytesseract.pytesseract.tesseract_cmd=cfg['tesseract']
with psycopg.connect(**cfg['db'],autocommit=True) as c:
 c.execute('SET ROLE service_role')
 job=c.execute("SELECT id,ocr_language,mime_type FROM claim_intake_job('received','preprocessing')").fetchone()
 assert str(job[0])==cfg['job'] and job[1]=='eng' and job[2]=='application/pdf'
with selected(job[1],required=True):text,failed,ocr,pages,confidence=extract(Path(cfg['raw']))
assert not failed and ocr and len(pages)==2 and 'Osnovni sud u Beogradu' in pages[1] and '18.000,50' in text
print(json.dumps({'id':str(job[0]),'language':job[1],'ocr':ocr,'pages':len(pages),'text_sha256':hashlib.sha256(text.encode()).hexdigest(),'input_sha256':hashlib.sha256(Path(cfg['raw']).read_bytes()).hexdigest()}))
"""
    try:
        cp=subprocess.run([sys.executable,'-c',code,str(cfg)],cwd=ROOT,capture_output=True,text=True,timeout=90)
        (tmp_path/'child-error.txt').write_text(cp.stderr,encoding='utf-8')
        assert cp.returncode==0,'NATIVE_COLD_READER_FAILED; private stderr saved'
        proof=json.loads(cp.stdout);assert proof['id']==str(jid) and proof['ocr'] is True and proof['input_sha256']==hashlib.sha256(raw.read_bytes()).hexdigest()
        print('NATIVE_PG_COLD_READER '+json.dumps(proof))
    finally:cfg.unlink(missing_ok=True)
