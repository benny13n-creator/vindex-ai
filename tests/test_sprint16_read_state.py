import asyncio
from fastapi import HTTPException
from tests.test_sprint16_lifecycle import beni_lab,lab,solo
from tests.test_sprint15_ingress import configured,manual
from tests.test_sprint14_continuation import answer
from shared import beni

def test_read_is_personal_not_resolution_and_late_read_does_not_ack_new_version(beni_lab,monkeypatch):
    lab,repo=beni_lab;_,pid,*_=configured(lab,monkeypatch);_,prep=manual(lab,pid);sid=prep['staging_id'];item=repo.list('uid-A')[0]
    r=asyncio.run(beni.mark_read(lab[1],'uid-A',item['id'],1))
    assert r['read_version']==1 and not r['resolved'] and repo.get('uid-A',item['id'])['payload']['active']
    try:asyncio.run(beni.mark_read(lab[1],'uid-B',item['id'],1))
    except HTTPException as exc:assert exc.status_code==404
    else:raise AssertionError('foreign read accepted')
    bad=answer(lab[0],sid,prep['preparation']['rev'],{'poruka_klijenta':' '});assert bad.status_code==422
    assert repo.get('uid-A',item['id'])['payload']['state']=='WAITING_INPUT'
    ok=answer(lab[0],sid,prep['preparation']['rev'],{'poruka_klijenta':'SYNTHETIC message: dopuna prihvaćena.'});assert ok.status_code==200;lab[6]()
    resolved=repo.get('uid-A',item['id']);assert resolved['payload']['state']=='RESOLVED' and resolved['read_version']==1 and resolved['version']>1
    assert resolved['payload']['previous']['state']=='RESOLVED' or resolved['payload']['previous']['state']=='WAITING_INPUT'
    try:asyncio.run(beni.mark_read(lab[1],'uid-A',item['id'],1))
    except HTTPException as exc:assert exc.status_code==409
    else:raise AssertionError('stale read accepted')
    before=repo.get('uid-A',item['id']);asyncio.run(beni.refresh_task(lab[1],'uid-A',sid));assert repo.get('uid-A',item['id'])==before
    assert any(r['payload']['state']=='READY_FOR_REVIEW' and r['read_version']<r['version'] for r in repo.list('uid-A'))
