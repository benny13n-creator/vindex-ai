"""Exact case originals through the ordinary authenticated route; named doubles."""
import copy,io,json,os
from pathlib import Path
from zipfile import ZipFile
import pytest
from tests.output10_harness import flow,E,ROOT,sha
from tests.ns005_harness import zaglavlje

P='/api/export/predmet/'+E['matter_a']
SCHEMA=json.loads((ROOT/'base_schema.json').read_text(encoding='utf-8'))

@pytest.fixture
def case_files(flow):
    c,b,mp=flow
    # Named metadata-RPC double. This schema is a test fixture, not read from
    # the exporter's TABLES or used to generate expected ZIP contents.
    schema=('predmet_dokumenti','staging_memory','predmet_beleske','predmet_hronologija','rocista','predmet_komentari',
      'billing_entries','fakture','predmet_istorija','predmet_dokazi','timer_sessions','case_actions','zadaci')
    def metadata(db,params):
        return [{'table':name,'columns':sorted(set(SCHEMA.get(name,('id','predmet_id')))|{k for r in db.tabele.get(name,[]) for k in r}), 'rls':True,'relation_closure_version':2}
                for name in sorted(set(schema)|{n for n,records in db.tabele.items() if any('predmet_id' in r for r in records)})]
    b.rpc_impl['matter_archive_catalog']=metadata
    from routers.smart_intake import _encrypt
    from shared import intake_storage_bounded
    def bounded(bucket,path,limit):
        # Named Storage double with actual byte accounting; real SDK transport
        # is covered independently below, not pretended by this dictionary.
        raw=bucket.download(path)
        return intake_storage_bounded.collect((raw[i:i+65536] for i in range(0,len(raw),65536)),4*((limit+30)//3)+4)
    mp.setattr(intake_storage_bounded,'download',bounded)
    b.tabele['predmet_dokumenti']=[];b.tabele['intake_jobs']=[]
    for item in E['originals']:
        jid=item['id'];path=E['owner_x']+'/'+jid+'/original.enc'
        raw=(ROOT/item['file']).read_bytes()
        b.storage.sadrzaj[('intake-dokumenti',path)]=_encrypt(raw)
        b.tabele['predmet_dokumenti'].append({'id':item['id'],'user_id':E['owner_x'],'predmet_id':E['matter_a'],
          'source_intake_job_id':jid,'naziv_fajla':item['display_name'],'storage_path':'session/derived-not-original'})
        b.tabele['intake_jobs'].append({'id':jid,'uploaded_by':E['owner_x'],'predmet_id':E['matter_a'],
          'storage_path':path,'original_filename':item['display_name'],'content_sha256':item['sha256']})
    yield c,b,mp

def test_case_zip_exact_originals_and_scope(case_files):
    c,b,mp=case_files
    before=copy.deepcopy(b.tabele)
    context=c.get(P,headers=zaglavlje('A'));assert context.status_code==200,context.text
    out=c.post(P,headers=zaglavlje('A'),json={'snapshot':context.json()['snapshot']})
    assert out.status_code==200,out.text
    with ZipFile(io.BytesIO(out.content)) as z:
        manifest=json.loads(z.read('manifest.json'))
        assert manifest['matter_id']==E['matter_a'] and len(manifest['originals'])==2
        assert len(z.namelist())==len(set(z.namelist()))
        for item,expected in zip(sorted(manifest['originals'],key=lambda x:x['id']),E['originals']):
            raw=z.read(item['path'])
            assert raw==(ROOT/expected['file']).read_bytes()
            assert sha(raw)==expected['sha256']==item['sha256'] and len(raw)==item['bytes']
        assert all(not n.startswith(('/', '\\')) and '..' not in n.split('/') for n in z.namelist())
        all_data=b'\n'.join(z.read(n) for n in z.namelist())
        assert b'SYNTHETIC B ONLY' not in all_data and b'storage_path' not in all_data
    assert b.tabele['staging_memory']==before['staging_memory']
    if os.environ.get('NIGHT01_OUTPUT10_EVIDENCE'):
        (Path(os.environ['NIGHT01_OUTPUT10_EVIDENCE'])/'case-a.zip').write_bytes(out.content)

def test_case_zip_declares_unencoded_bytes_through_real_gzip_middleware(case_files):
    c,b,mp=case_files
    context=c.get(P,headers=zaglavlje('A')).json()
    out=c.post(P,headers={**zaglavlje('A'),'Accept-Encoding':'gzip'},json={'snapshot':context['snapshot']})
    assert out.status_code==200 and out.headers.get('content-encoding')=='gzip'
    # HTTP clients decode content-coding; wire Content-Length is not ZIP size.
    assert out.headers.get('content-length') is None or int(out.headers['content-length'])!=len(out.content)
    assert out.headers['x-vindex-archive-sha256']==sha(out.content)
    assert out.headers.get('x-vindex-archive-bytes')==str(len(out.content)),'OUTPUT10_UNENCODED_ARCHIVE_SIZE_MISSING'

@pytest.mark.parametrize('fault',['missing','changed','unverified','wrong_case','batch','metadata','audit'])
def test_no_partial_archive(case_files,fault):
    c,b,mp=case_files
    from shared import matter_archive as archive
    context=c.get(P,headers=zaglavlje('A'));assert context.status_code==200
    if fault=='missing':b.storage.sadrzaj.clear()
    elif fault=='changed':
        from routers.smart_intake import _encrypt
        key=next(iter(b.storage.sadrzaj));b.storage.sadrzaj[key]=_encrypt(b'SYNTHETIC REPLACED')
    elif fault=='unverified':b.tabele['predmet_dokumenti'][0]['source_intake_job_id']=None
    elif fault=='wrong_case':b.tabele['intake_jobs'][0]['predmet_id']=E['matter_b']
    elif fault=='batch':
        original=archive.rows
        def shortened(supa,table,*args):
            if table=='predmet_dokumenti':raise archive.HTTPException(503,'incomplete batch')
            return original(supa,table,*args)
        mp.setattr(archive,'rows',shortened)
    elif fault=='metadata':b.greske['predmet_beleske']=RuntimeError('SYNTHETIC_UNAVAILABLE')
    else:
        import shared.audit_immutable as audit
        async def failed(*a,**k):return None
        mp.setattr(audit,'log_action',failed)
    r=c.post(P,headers=zaglavlje('A'),json={'snapshot':context.json()['snapshot']})
    assert r.status_code=={'missing':503,'changed':503,'unverified':409,'wrong_case':409,'batch':503,'metadata':503,'audit':503}[fault]
    assert 'application/zip' not in r.headers.get('content-type','')
    assert not r.content.startswith(b'PK')

def test_stale_snapshot_and_revocation_on_final_boundary(case_files):
    c,b,mp=case_files
    from shared import matter_archive as archive
    context=c.get(P,headers=zaglavlje('A')).json()
    b.tabele['staging_memory'][0]['tekst']+='SYNTHETIC CHANGED'
    r=c.post(P,headers=zaglavlje('A'),json={'snapshot':context['snapshot']});assert r.status_code==409
    context=c.get(P,headers=zaglavlje('A')).json();original=archive.scan;calls=[]
    def revoke(*args):
        calls.append(1)
        if len(calls)==2:b.tabele['predmeti'][0]['brisanje_zapoceto']='2030-03-10'
        return original(*args)
    mp.setattr(archive,'scan',revoke)
    r=c.post(P,headers=zaglavlje('A'),json={'snapshot':context['snapshot']})
    assert r.status_code==404 and not r.content.startswith(b'PK')

def test_size_limits_and_temp_cleanup(case_files):
    c,b,mp=case_files
    from shared import matter_archive as archive
    original=archive.tempfile.TemporaryFile;opened=[]
    def tracked(*a,**k):
        f=original(*a,**k);opened.append(f);return f
    mp.setattr(archive.tempfile,'TemporaryFile',tracked)
    context=c.get(P,headers=zaglavlje('A')).json()
    mp.setattr(archive,'MAX_TOTAL',100)
    assert c.post(P,headers=zaglavlje('A'),json={'snapshot':context['snapshot']}).status_code==413
    assert opened and all(x.closed for x in opened)
    mp.setattr(archive,'MAX_TOTAL',64*1024*1024)
    assert c.post(P,headers=zaglavlje('A'),json={'snapshot':context['snapshot']}).status_code==200
    assert all(x.closed for x in opened)

def test_foreign_and_off_no_db(case_files):
    c,b,mp=case_files
    # Admit B to the private feature first, so this remains an actual foreign
    # case denial rather than merely the non-canary disabled context.
    mp.setenv('VINDEX_MATTER_OUTPUTS_TEST_USER_ID',E['owner_y'])
    assert c.get(P,headers=zaglavlje('B')).status_code==404
    mp.setenv('VINDEX_MATTER_OUTPUTS_TEST_USER_ID',E['owner_x'])
    mp.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','0');before=len(b.dnevnik)
    assert c.get(P,headers=zaglavlje('A')).json()=={'enabled':False}
    assert c.post(P,headers=zaglavlje('A'),json={'snapshot':'a'*64}).status_code==404
    assert len(b.dnevnik)==before

def test_archive_off_does_not_construct_database_client(case_files):
    c,b,mp=case_files;mp.setenv('VINDEX_MATTER_OUTPUTS_ENABLED','0')
    import routers.data_export as router
    def forbidden():raise AssertionError('OFF_DATABASE_FACTORY_CALLED')
    mp.setattr(router,'_get_supa',forbidden)
    assert c.post(P,headers=zaglavlje('A'),json={'snapshot':'a'*64}).status_code==404

def test_other_owned_case_has_its_own_snapshot_only(case_files):
    c,b,mp=case_files;path='/api/export/predmet/'+E['matter_b']
    context=c.get(path,headers=zaglavlje('A'));assert context.status_code==200
    r=c.post(path,headers=zaglavlje('A'),json={'snapshot':context.json()['snapshot']});assert r.status_code==200
    with ZipFile(io.BytesIO(r.content)) as z:
        assert json.loads(z.read('manifest.json'))['originals']==[]
        saved=json.loads(z.read('zapisi/staging_memory.json'))
        assert len(saved)==1 and saved[0]['id']==E['draft_b'] and saved[0]['tekst']==E['draft_b_text']
        assert not any(n.startswith(('originali/','izlazi/')) for n in z.namelist())

def test_truncated_actual_query_result_is_not_complete(case_files):
    c,b,mp=case_files;original=b.table
    def table(name):
        q=original(name)
        if name=='predmet_dokumenti':
            execute=q.execute
            def shortened():
                result=execute();assert result.count==2
                result.data=result.data[:1];return result
            q.execute=shortened
        return q
    mp.setattr(b,'table',table)
    assert c.get(P,headers=zaglavlje('A')).status_code==503

def test_saved_outputs_and_revision_history_not_regenerated(case_files):
    c,b,mp=case_files
    from tests.test_output10_word import prepare
    word=prepare(c);assert word.status_code==200
    meta=word.json()
    message=c.post('/api/predmeti/'+E['matter_a']+'/poruke/eml',headers=zaglavlje('A'),json={
      'attachment_id':meta['id'],'attachment_sha256':meta['sha256'],'recipient':E['recipient'],
      'recipient_confirmed':True,'subject':E['subject'],'body':E['mail_body']})
    assert message.status_code==200,message.text
    context=c.get(P,headers=zaglavlje('A')).json()
    r=c.post(P,headers=zaglavlje('A'),json={'snapshot':context['snapshot']});assert r.status_code==200,r.text
    with ZipFile(io.BytesIO(r.content)) as z:
        assert sha(z.read('izlazi/'+meta['id']+'.docx'))==meta['sha256']
        assert sha(z.read('izlazi/'+message.json()['id']+'.eml'))==message.json()['sha256']
        saved=json.loads(z.read('zapisi/staging_memory.json'))[0]
        assert saved['tekst']==E['text_revision_2']
        assert saved['quality_detail']['revision_history'][0]['tekst']==E['text_revision_1']

def test_stream_abort_closes_temp_and_rechecks_right(case_files):
    c,b,mp=case_files
    import asyncio
    from shared import matter_archive as archive
    original=archive.tempfile.TemporaryFile;opened=[]
    def tracked(*a,**k):
        f=original(*a,**k);opened.append(f);return f
    mp.setattr(archive.tempfile,'TemporaryFile',tracked)
    async def exercise():
        context=await archive.context(b,E['owner_x'],E['matter_a'])
        response=await archive.build(b,E['owner_x'],E['matter_a'],archive.Selection(snapshot=context['snapshot']))
        iterator=response.body_iterator
        assert await anext(iterator)
        b.tabele['predmeti'][0]['brisanje_zapoceto']='2030-03-10'
        with pytest.raises(archive.HTTPException):await anext(iterator)
        await iterator.aclose()
    asyncio.run(exercise())
    assert all(x.closed for x in opened)
