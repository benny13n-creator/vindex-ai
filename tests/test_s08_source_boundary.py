"""Actual normal HTTP routes; inherited explicit Auth/DB/Storage doubles."""
import hashlib
from uuid import uuid4
import pytest
from tests.test_osb002_solo_tok import solo, A, B, _novi_predmet, _otpremi
from routers.office_mandates import RegisteredSyntheticSource


@pytest.mark.parametrize('mime',[
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'image/jpeg'])
def test_registered_synthetic_source_supports_existing_supported_formats(mime):
    value={key:str(uuid4()) for key in ('source_id','event_id','actor_id','matter_id')}
    value.update(content_sha256='a'*64,storage_path='beni-office/synthetic/test',classification='SYNTHETIC',mime_type=mime)
    assert RegisteredSyntheticSource.model_validate(value).mime_type==mime


@pytest.mark.parametrize('revocation',['owner_changed','case_tombstone'])
def test_original_rechecks_current_case_before_releasing_bytes(solo,revocation):
    client,db=solo
    _,pid=_novi_predmet(client,db)
    raw=b'S08 synthetic exact original, no client data.'
    response=_otpremi(client,raw,ime='source.txt')
    assert response.status_code==202,response.text
    jid=response.json()['rezultati'][0]['job_id']
    job=next(x for x in db.tabele['intake_jobs'] if x['id']==jid)
    job['predmet_id']=pid
    url='/api/smart-intake/jobs/'+jid+'/original'
    first=client.get(url,headers=A)
    assert first.status_code==200,first.text
    assert first.content==raw and hashlib.sha256(first.content).hexdigest()==job['content_sha256']
    assert first.headers['X-Vindex-Original-SHA256']==hashlib.sha256(first.content).hexdigest()
    assert 'no-store' in first.headers['cache-control']
    assert client.get(url,headers=B).status_code==404
    case=next(x for x in db.tabele['predmeti'] if x['id']==pid)
    if revocation=='owner_changed':case['user_id']='uid-B'
    else:case['brisanje_zapoceto']='2026-12-07T00:00:00Z'
    denied=client.get(url,headers=A)
    assert denied.status_code==404,denied.text
    assert raw not in denied.content


def test_revocation_during_original_download_stops_final_byte_handoff(solo,monkeypatch):
    client,db=solo
    _,pid=_novi_predmet(client,db)
    raw=b'S08 original revoked while decrypting.'
    response=_otpremi(client,raw,ime='source.txt')
    jid=response.json()['rezultati'][0]['job_id']
    next(x for x in db.tabele['intake_jobs'] if x['id']==jid)['predmet_id']=pid
    case=next(x for x in db.tabele['predmeti'] if x['id']==pid)
    from shared.intake_worker import worker
    original=worker._download_and_decrypt
    calls=[]
    async def revoke(path):
        result=await original(path)
        calls.append(True)
        case['user_id']='uid-B'
        return result
    monkeypatch.setattr(worker,'_download_and_decrypt',revoke)
    denied=client.get('/api/smart-intake/jobs/'+jid+'/original',headers=A)
    assert denied.status_code==404 and calls==[True]
    assert raw not in denied.content
