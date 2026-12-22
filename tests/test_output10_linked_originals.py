"""Archive route; synthetic Auth/Storage doubles. Real RLS is a separate gate."""
import copy,io,json,os
from pathlib import Path
from zipfile import ZipFile
import pytest
from tests.output10_harness import E,ROOT,flow,sha
from tests.test_output10_archive import case_files,P
from tests.ns005_harness import zaglavlje
F=json.loads((ROOT/'linked_originals_expected.json').read_text(encoding='utf-8'))

@pytest.fixture
def linked(case_files):
    c,b,mp=case_files
    from routers.smart_intake import _encrypt
    from security.crypto import encrypt_field
    uid=E['owner_x'];mid=E['matter_a'];cid=F['client']
    b.tabele['user_roles']=[{'user_id':uid,'rola':'advokat'}]
    b.tabele['klijenti']=[{'id':cid,'user_id':uid,'ime':'SYNTHETIC CLIENT A'}]
    b.tabele['predmet_klijenti']=[{'predmet_id':mid,'klijent_id':cid,'uloga':'stranka','napomena':'SYNTHETIC CASE LINK'}]
    vault='encrypted_blob_00000000-0010-4000-8000-000000000811'
    portal=uid+'/'+mid+'/synthetic_dokaz.pdf'
    b.storage.sadrzaj[('klijent-dokumenti',vault)]=_encrypt((ROOT/F['vault']['file']).read_bytes())
    b.storage.sadrzaj[('portal-uploads',portal)]=(ROOT/F['portal']['file']).read_bytes()
    b.tabele['klijent_dokumenti']=[{'id':F['vault_id'],'klijent_id':cid,'predmet_id':mid,'uploaded_by':uid,
      'storage_key':vault,'naziv_fajla_encrypted':encrypt_field(F['name']),'mime_type':'application/pdf','velicina':1404,'deleted_at':None}]
    b.tabele['client_portal_uploads']=[{'id':F['portal_id'],'predmet_id':mid,'advokat_user_id':uid,
      'storage_path':portal,'fajl_naziv':F['name'],'fajl_velicina':1404,'content_type':'application/pdf','token_hash':'SYNTHETIC PRIVATE TOKEN HASH'}]
    for label,other,actor in (('B',E['matter_b'],uid),('C',E['matter_y'],E['owner_y'])):
        cid_other=E['controls']['client_b_id' if label=='B' else 'client_y_id']
        b.tabele['klijenti'].append({'id':cid_other,'user_id':actor,'ime':'SYNTHETIC '+label})
        b.tabele['predmet_klijenti'].append({'predmet_id':other,'klijent_id':cid_other,'uloga':'stranka'})
        for table in ('klijent_dokumenti','client_portal_uploads'):
            row=copy.deepcopy(b.tabele[table][0]);row['id']=row['id'][:-2]+('91' if label=='B' else '92')
            row.update(predmet_id=other)
            if table=='client_portal_uploads':row['napomena']='SYNTHETIC FOREIGN CONTENT'
            raw=(ROOT/'original-1.pdf').read_bytes()+('\n% SYNTHETIC FOREIGN CONTENT '+label+'\n').encode()
            if table=='client_portal_uploads':
                row['advokat_user_id']=actor;row['fajl_velicina']=len(raw)
                row['storage_path']=actor+'/'+other+'/synthetic_dokaz.pdf'
                b.storage.sadrzaj[('portal-uploads',row['storage_path'])]=raw
            else:
                row['uploaded_by']=actor;row['klijent_id']=cid_other;row['velicina']=len(raw)
                row['storage_key']='encrypted_blob_'+row['id']
                b.storage.sadrzaj[('klijent-dokumenti',row['storage_key'])]=_encrypt(raw)
            b.tabele[table].append(row)
    return c,b,mp

def test_vault_and_portal_originals_exact_bytes_and_identity(linked):
    c,b,mp=linked
    context=c.get(P,headers=zaglavlje('A'));assert context.status_code==200,context.text
    result=c.post(P,headers=zaglavlje('A'),json={'snapshot':context.json()['snapshot']})
    assert result.status_code==200,result.text
    with ZipFile(io.BytesIO(result.content)) as z:
        manifest=json.loads(z.read('manifest.json'));assert len(manifest['originals'])==F['original_count']
        expected_ids={x['id'] for x in E['originals']}|{F['vault_id'],F['portal_id']}
        assert {x['id'] for x in manifest['originals']}==expected_ids
        expected_files={'predmet.json','manifest.json'}|{'zapisi/'+table+'.json' for table in (
          'predmet_dokumenti','staging_memory','predmet_beleske','predmet_hronologija','rocista','predmet_komentari',
          'billing_entries','fakture','predmet_istorija','predmet_dokazi','timer_sessions','case_actions','zadaci',
          'klijent_dokumenti','client_portal_uploads','predmet_klijenti','intake_jobs')}
        expected_files|={'originali/'+x['id']+'--dokaz.pdf' for x in E['originals']}
        expected_files|={'originali/'+kind+'/'+F[kind+'_id']+'--dokaz.pdf' for kind in ('vault','portal')}
        assert set(z.namelist())==expected_files
        assert {item['path'] for item in manifest['files']}==expected_files-{'manifest.json'}
        for item in manifest['files']:
            raw=z.read(item['path']);assert len(raw)==item['bytes'] and sha(raw)==item['sha256']
        for table in F['new_categories']:
            assert len(json.loads(z.read('zapisi/'+table+'.json')))==1
        for kind in ('vault','portal'):
            item=next(x for x in manifest['originals'] if x['id']==F[kind+'_id'] and x['source_kind']==kind)
            assert z.read(item['path'])==(ROOT/F[kind]['file']).read_bytes()
            assert item['sha256']==F[kind]['sha256']
        contents=b'\n'.join(z.read(name) for name in z.namelist())
        assert all(term.encode() not in contents for term in F['forbidden'])
        assert len(z.namelist())==len(set(z.namelist()))
    assert any(x['akcija']=='DOWNLOAD' and x['entitet_id']==F['vault_id'] for x in b.tabele['klijenti_audit'])
    if os.environ.get('NIGHT01_OUTPUT10_EVIDENCE'):
        (Path(os.environ['NIGHT01_OUTPUT10_EVIDENCE'])/'linked-case-a.zip').write_bytes(result.content)

@pytest.mark.parametrize('fault',['role','role_unavailable','client','foreign_matter','missing','path','size'])
def test_linked_source_failures_never_return_partial_zip(linked,fault):
    c,b,mp=linked
    if fault=='role':b.tabele['user_roles'][0]['rola']='sekretarica'
    elif fault=='role_unavailable':b.greske['user_roles']=RuntimeError('SYNTHETIC ROLE UNAVAILABLE')
    elif fault=='client':b.tabele['klijenti'][0]['user_id']=E['owner_y']
    elif fault=='foreign_matter':b.tabele['predmeti'][0]['user_id']=E['owner_y']
    elif fault=='missing':b.storage.sadrzaj.pop(('portal-uploads',b.tabele['client_portal_uploads'][0]['storage_path']))
    elif fault=='path':b.tabele['client_portal_uploads'][0]['storage_path']=E['owner_y']+'/'+E['matter_y']+'/foreign.pdf'
    else:b.tabele['client_portal_uploads'][0]['fajl_velicina']=1405
    context=c.get(P,headers=zaglavlje('A'))
    if context.status_code==200:
        response=c.post(P,headers=zaglavlje('A'),json={'snapshot':context.json()['snapshot']})
    else:response=context
    assert response.status_code in (403,404,409,503)
    assert not response.content.startswith(b'PK')


def test_deleted_vault_document_is_hidden_by_existing_reader_policy(linked):
    c,b,mp=linked;b.tabele['klijent_dokumenti'][0]['deleted_at']='2030-03-11'
    context=c.get(P,headers=zaglavlje('A'));assert context.status_code==200,context.text
    response=c.post(P,headers=zaglavlje('A'),json={'snapshot':context.json()['snapshot']})
    assert response.status_code==200,response.text
    with ZipFile(io.BytesIO(response.content)) as z:
        assert json.loads(z.read('zapisi/klijent_dokumenti.json'))==[]
        assert all(x['id']!=F['vault_id'] for x in json.loads(z.read('manifest.json'))['originals'])


@pytest.mark.parametrize('kind',['vault','portal'])
def test_revocation_during_stream_stops_remaining_chunks(linked,kind):
    import asyncio
    from shared import matter_archive as archive
    c,b,mp=linked
    async def scenario():
        context=await archive.context(b,E['owner_x'],E['matter_a'])
        response=await archive.build(b,E['owner_x'],E['matter_a'],archive.Selection(snapshot=context['snapshot']))
        iterator=response.body_iterator
        try:
            assert await anext(iterator)
            if kind=='vault':b.tabele['klijent_dokumenti'][0]['deleted_at']='2030-03-11'
            else:b.tabele['client_portal_uploads'][0]['advokat_user_id']=E['owner_y']
            with pytest.raises(archive.HTTPException):await anext(iterator)
        finally:await iterator.aclose()
    asyncio.run(scenario())


@pytest.mark.parametrize('case,actor,label',[('matter_b','A','B'),('matter_y','B','C')])
def test_control_case_has_own_originals_and_no_a_content(linked,case,actor,label):
    c,b,mp=linked;path='/api/export/predmet/'+E[case]
    # Separate admitted synthetic actor, preserving the positive Y export and
    # the existing reader's case isolation independently of the canary gate.
    mp.setenv('VINDEX_MATTER_OUTPUTS_TEST_USER_ID',E['owner_x'] if actor=='A' else E['owner_y'])
    context=c.get(path,headers=zaglavlje(actor));assert context.status_code==200,context.text
    response=c.post(path,headers=zaglavlje(actor),json={'snapshot':context.json()['snapshot']})
    assert response.status_code==200,response.text
    with ZipFile(io.BytesIO(response.content)) as z:
        manifest=json.loads(z.read('manifest.json'));assert len(manifest['originals'])==2
        for record in manifest['originals']:
            assert ('SYNTHETIC FOREIGN CONTENT '+label).encode() in z.read(record['path'])
            assert record['id'] not in (F['vault_id'],F['portal_id'])
    mp.setenv('VINDEX_MATTER_OUTPUTS_TEST_USER_ID',E['owner_y'])
    assert c.get(P,headers=zaglavlje('B')).status_code==404


@pytest.mark.parametrize('fault',['source','revoked','audit'])
def test_linked_change_during_preparation_and_failed_audit_are_closed(linked,fault):
    c,b,mp=linked
    context=c.get(P,headers=zaglavlje('A'));assert context.status_code==200
    if fault=='audit':
        b.greske['klijenti_audit']=RuntimeError('SYNTHETIC AUDIT UNAVAILABLE')
    else:
        from shared import intake_storage_bounded as bounded
        original=bounded.download;calls=[]
        def change(bucket,path,limit):
            raw=original(bucket,path,limit)
            if bucket._ime=='portal-uploads' and not calls:
                calls.append(1)
                if fault=='source':b.storage.sadrzaj[('portal-uploads',path)]=(ROOT/'original-1.pdf').read_bytes()
                else:b.tabele['user_roles'][0]['rola']='sekretarica'
            return raw
        mp.setattr(bounded,'download',change)
    result=c.post(P,headers=zaglavlje('A'),json={'snapshot':context.json()['snapshot']})
    assert result.status_code in (403,409,503) and not result.content.startswith(b'PK')


@pytest.mark.parametrize('kind,table',[('vault','klijent_dokumenti'),('portal','client_portal_uploads')])
def test_linked_originals_across_two_pages_keep_every_identity(linked,kind,table):
    c,b,mp=linked;template=copy.deepcopy(b.tabele[table][0]);expected=[];rows=[]
    key='storage_key' if kind=='vault' else 'storage_path'
    bucket='klijent-dokumenti' if kind=='vault' else 'portal-uploads'
    original=b.storage.sadrzaj[(bucket,template[key])]
    for number in range(1001,1053):
        did='00000000-0010-4000-8000-'+str(number).zfill(12);expected.append(did)
        row={**template,'id':did}
        row[key]='encrypted_blob_'+did if kind=='vault' else E['owner_x']+'/'+E['matter_a']+'/'+did+'_dokaz.pdf'
        b.storage.sadrzaj[(bucket,row[key])]=original;rows.append(row)
    b.tabele[table]=rows
    context=c.get(P,headers=zaglavlje('A'));assert context.status_code==200,context.text
    response=c.post(P,headers=zaglavlje('A'),json={'snapshot':context.json()['snapshot']})
    assert response.status_code==200,response.text
    with ZipFile(io.BytesIO(response.content)) as z:
        manifest=json.loads(z.read('manifest.json'))
        actual=[x for x in manifest['originals'] if x['source_kind']==kind]
        assert sorted(x['id'] for x in actual)==expected and len(actual)==52
        assert [x['id'] for x in json.loads(z.read('zapisi/'+table+'.json'))]==expected
        assert all(sha(z.read(x['path']))==F[kind]['sha256'] for x in actual)
