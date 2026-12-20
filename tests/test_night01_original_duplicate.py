from tests.test_osb002_solo_tok import solo,A,B,_pdf,_radnik
from uuid import uuid4
from unittest.mock import AsyncMock

def test_identical_original_stops_before_processing_and_new_bytes_do_not(solo,monkeypatch):
    from shared.intake_worker import IntakeWorker
    import shared.intake_extract as extractor
    k,b=solo
    b.rpc_impl['intake_original_seen']=lambda db,p:any(x['uploaded_by']==p['p_actor'] and x['content_sha256']==p['p_hash'] for x in db.tabele['intake_jobs'])
    local_model=AsyncMock(return_value={});monkeypatch.setattr(extractor,'extract_free_text_entities',local_model)
    # Existing SOLO Storage double predates receipt_v1 metadata. Extend only
    # this test instance, keeping immutable objects and conflict behavior.
    from tests.ns005_harness import _Kofa
    metadata={};upload=_Kofa.upload
    def upload_meta(self,path,file,file_options=None):
        result=upload(self,path,file,file_options);metadata[(self._ime,path)]=(file_options or {}).get('metadata',{});return result
    def info(self,path):
        if (self._ime,path) not in self._s:
            e=Exception('LOCAL_NOT_FOUND');e.status=404;raise e
        return {'metadata':metadata[(self._ime,path)]}
    monkeypatch.setattr(_Kofa,'upload',upload_meta);monkeypatch.setattr(_Kofa,'info',info,raising=False)
    original=IntakeWorker._extract_text;physical=[]
    def extract(*a,**kw):physical.append('local-read');return original(*a,**kw)
    monkeypatch.setattr(IntakeWorker,'_extract_text',staticmethod(extract))
    raw=_pdf();receipt=str(uuid4())
    def send(raw,receipt,h=A,confirm=False,name='same.pdf'):
        return k.post('/api/smart-intake/documents',headers=h,data={'receipt_ids':receipt,'check_original_duplicates':'true','confirm_duplicate_originals':str(confirm).lower()},files=[('files',(name,raw,'application/pdf'))])
    first=send(raw,receipt).json()['rezultati'][0];assert first['ok']
    assert _radnik() is True
    assert len(physical)==1 and local_model.await_count==1
    before=(len(b.tabele['intake_jobs']),len(physical),local_model.await_count,len(b.naplate),len(b.storage.sadrzaj))
    replay=send(raw,receipt).json()['rezultati'][0];assert replay['job_id']==first['job_id'] and replay['already_submitted']
    duplicate=send(raw,str(uuid4()),name='renamed.pdf').json()['rezultati'][0]
    assert duplicate['ok'] is False and duplicate['duplicate_original'] is True
    assert 'job_id' not in duplicate and _radnik() is False
    assert (len(b.tabele['intake_jobs']),len(physical),local_model.await_count,len(b.naplate),len(b.storage.sadrzaj))==before
    # Explicit new delivery is a different business event; never silently merged.
    new=send(raw,str(uuid4()),confirm=True).json()['rezultati'][0];assert new['ok'] and new['job_id']!=first['job_id']
    changed=raw+b'\n% synthetic version metadata only\n'
    from pypdf import PdfReader
    from io import BytesIO
    assert raw!=changed and [p.extract_text() for p in PdfReader(BytesIO(raw)).pages]==[p.extract_text() for p in PdfReader(BytesIO(changed)).pages]
    newbytes=send(changed,str(uuid4())).json()['rezultati'][0];assert newbytes['ok'] and newbytes['job_id']!=first['job_id']
    foreign=send(raw,str(uuid4()),h=B).json()['rezultati'][0];assert foreign['ok'] and 'duplicate_original' not in foreign

    count=len(b.tabele['intake_jobs'])
    def unavailable(*a):raise RuntimeError('LOCAL_DB_DOWN')
    b.rpc_impl['intake_original_seen']=unavailable
    blocked=send(raw+b' different',str(uuid4())).json()['rezultati'][0]
    assert blocked['ok'] is False and blocked['ishod']=='nepoznato'
    assert len(b.tabele['intake_jobs'])==count
