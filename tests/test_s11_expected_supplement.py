"""Existing recorded internal task -> sole Case Actions writer. No intake/AI continuation."""
import asyncio,json
from datetime import date
from uuid import uuid4
import pytest
from tests.ns006_fake import pripremi,ocisti,zaglavlje
from tests.test_ns006_t8_case_actions import _tabele,PA


@pytest.fixture
def setup(monkeypatch):
    tables=_tabele(dokazi=[{'id':str(uuid4()),'predmet_id':PA,'snaga':'jaka','izvor_snage':'covek','kategorija':'dokument','deleted_at':None}])
    tables['predmeti'][0]['tip']='ostalo'
    k,db=pripremi(monkeypatch,tables)
    created=k.post('/api/zadaci/kreiraj',headers=zaglavlje('A'),json={
        'naziv':'SYNTHETIC: cekamo Prilog B','opis':'Evidentirano ocekivanje dopune; nije pravni rok.',
        'predmet_id':PA,'dodeljen_uid':'uid-A','rok_datum':'2030-03-15'})
    assert created.status_code==200,created.text
    task=created.json()['zadatak']
    assert k.patch('/api/zadaci/'+task['id']+'/status',headers=zaglavlje('A'),json={'status':'ceka'}).status_code==200
    monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_ENABLED','1')
    monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_SYNTHETIC_TASK_IDS',json.dumps([task['id']]))
    yield k,db,task
    ocisti()


def tick(monkeypatch,day):
    import datetime
    class Clock(date):
        @classmethod
        def today(cls):return date.fromisoformat(day)
    monkeypatch.setattr(datetime,'date',Clock)
    from services.event_bus import dispatch_pending_events
    result=asyncio.run(dispatch_pending_events())
    assert not result['greske'],result


def followups(db):
    return [a for a in db.tabele['case_actions'] if a.get('dokaz',{}).get('kind')=='expected_supplement' and a['status']=='open']


def test_before_after_replay_and_on_time_supplement(setup,monkeypatch):
    k,db,task=setup
    tick(monkeypatch,'2030-03-14');assert not db.tabele['case_actions']
    tick(monkeypatch,'2030-03-15');assert not db.tabele['case_actions']
    tick(monkeypatch,'2030-03-16');first=followups(db)
    assert len(first)==1
    assert len(db.tabele['case_actions'])==1
    original=first[0]['id'];assert first[0]['rok'] is None
    assert first[0]['dokaz']['task_id']==task['id'] and first[0]['dokaz']['legal_deadline'] is False
    tick(monkeypatch,'2030-03-16');assert [a['id'] for a in followups(db)]==[original]
    view=k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('A'))
    assert view.status_code==200 and any(a['id']==original for a in view.json()['akcije'])
    assert k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('B')).status_code==404
    assert not db.tabele['rocista'] and not db.tabele.get('staging_memory',[]) and not db.tabele.get('proactive_alerts',[])


def test_recorded_on_time_completion_prevents_followup(setup,monkeypatch):
    k,db,task=setup
    tick(monkeypatch,'2030-03-14');assert not followups(db)
    done=k.patch('/api/zadaci/'+task['id']+'/status',headers=zaglavlje('A'),json={'status':'zavrseno','komentar':'SYNTHETIC: dopuna primljena i evidentirana pre ocekivanog datuma.'})
    assert done.status_code==200,done.text
    tick(monkeypatch,'2030-03-16');assert not followups(db)
    tick(monkeypatch,'2030-03-17');assert not followups(db)
    assert not db.tabele['rocista'] and not db.tabele.get('staging_memory',[])


def test_disabled_preserves_existing_and_does_not_enqueue(setup,monkeypatch):
    _,db,_=setup
    tick(monkeypatch,'2030-03-16');original=followups(db)[0]['id']
    events=len(db.tabele['events'])
    monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_ENABLED','0')
    tick(monkeypatch,'2030-03-17')
    assert len(db.tabele['events'])==events
    assert [a['id'] for a in followups(db)]==[original]


def test_missing_source_preserves_obligation(setup,monkeypatch):
    _,db,_=setup
    tick(monkeypatch,'2030-03-16');original=followups(db)[0]['id']
    db.tabele['zadaci'].clear()
    from services.case_evolution import _consequence_refresh_case_actions
    from services.event_bus import Event,EventType
    with pytest.raises(RuntimeError,match='FOLLOWUP_SOURCE_UNAVAILABLE'):
        asyncio.run(_consequence_refresh_case_actions(Event(type=EventType.INTERNAL_EXPECTATION_CHECK,user_id='uid-A',predmet_id=PA,payload={})))
    assert [a['id'] for a in followups(db)]==[original]


def test_source_change_before_publication_is_rejected(setup,monkeypatch):
    _,db,task=setup
    from shared import beni_followup
    action=asyncio.run(beni_followup.targets(db,PA,'uid-A',date(2030,3,16)))[0]
    db.tabele['zadaci'][0]['status']='zavrseno'
    with pytest.raises(RuntimeError,match='FOLLOWUP_SOURCE_CHANGED'):
        asyncio.run(beni_followup.assert_current(db,PA,'uid-A',action))
    assert not db.tabele['case_actions']


def test_unrelated_event_preserves_expectation_and_existing_channels_ignore_it(setup,monkeypatch):
    _,db,_=setup
    tick(monkeypatch,'2030-03-16');original=followups(db)[0]['id']
    from services.case_evolution import _consequence_refresh_case_actions,_consequence_project_case_actions_to_notifications
    from services.event_bus import Event,EventType
    event=Event(type=EventType.SOURCE_INVALIDATED,user_id='uid-A',predmet_id=PA,payload={})
    asyncio.run(_consequence_refresh_case_actions(event))
    asyncio.run(_consequence_project_case_actions_to_notifications(event))
    assert [a['id'] for a in followups(db)]==[original]
    assert not db.tabele.get('notifications',[]) and not db.tabele.get('proactive_alerts',[])
