"""Current canonical hearing basis, never inferred document approval.

Actual ICS HTTP + existing memory/Auth fixture doubles. No provider calls.
"""
import copy
from uuid import uuid4
import pytest
from tests.test_s07_source_approval import source
from tests.test_n4_ispravka_roka import lanac,solo,A
from shared.rok_source_approval import hearing_current,filter_hearings,SourceUnconfirmed


def hearing(lanac,monkeypatch):
    client,db,deadline,doc=source(lanac,monkeypatch)
    row={'id':str(uuid4()),'user_id':'uid-A','predmet_id':deadline['predmet_id'],
         'datum':deadline['datum_iso'],'vreme':'09:30:00','sud':'SINTETICKI SUD',
         'sudnica':'1','status':'zakazano','updated_at':'2026-12-01T12:00:00Z'}
    db.tabele.setdefault('rocista',[]).append(row)
    return client,db,row


@pytest.mark.parametrize('change',['status','date','time','court','revision','owner','missing','case_access','tombstone','unavailable'])
def test_old_hearing_snapshot_is_not_outbound_authority(lanac,monkeypatch,change):
    client,db,row=hearing(lanac,monkeypatch);snapshot=copy.deepcopy(row)
    assert hearing_current(db,'uid-A',snapshot)
    if change=='status':row['status']='otkazano'
    elif change=='date':row['datum']='2030-01-01'
    elif change=='time':row['vreme']='10:30:00'
    elif change=='court':row['sud']='DRUGI SINTETICKI SUD'
    elif change=='revision':row['updated_at']='2026-12-02T12:00:00Z'
    elif change=='owner':row['user_id']='uid-B'
    elif change=='missing':db.tabele['rocista']=[]
    elif change=='unavailable':db.greske['rocista']=RuntimeError('SYNTHETIC_UNAVAILABLE')
    else:
        case=next(x for x in db.tabele['predmeti'] if x['id']==row['predmet_id'])
        case['user_id' if change=='case_access' else 'brisanje_zapoceto']='uid-B' if change=='case_access' else '2026-12-02T12:00:00Z'
    assert not hearing_current(db,'uid-A',snapshot)
    if change in ('date','time','court','revision','unavailable'):
        with pytest.raises(SourceUnconfirmed):filter_hearings(db,'uid-A',[snapshot])
    else:assert filter_hearings(db,'uid-A',[snapshot])==[]


def test_actual_ics_refuses_cancelled_hearing_but_preserves_internal_record(lanac,monkeypatch):
    client,db,row=hearing(lanac,monkeypatch)
    def export():return client.post('/api/kalendar/ics',params={'od':row['datum'],'do':row['datum']},headers=A)
    positive=export();assert positive.status_code==200 and 'BEGIN:VEVENT' in positive.text
    row['status']='otkazano'
    negative=export();assert negative.status_code==404 and 'BEGIN:VEVENT' not in negative.text
    assert db.tabele['rocista']==[row]


def test_legacy_off_retains_existing_contract(lanac,monkeypatch):
    client,db,row=hearing(lanac,monkeypatch);row['status']='otkazano'
    monkeypatch.delenv('VINDEX_BENI_SOURCE_APPROVAL_ENABLED')
    assert hearing_current(db,'uid-A',row)


def test_briefing_uncertain_hearing_is_not_false_empty(lanac,monkeypatch):
    import asyncio
    import routers.morning_briefing as briefing
    client,db,row=hearing(lanac,monkeypatch)
    def uncertain(*args):raise SourceUnconfirmed('SYNTHETIC_UNCERTAIN')
    monkeypatch.setattr(briefing,'filter_hearings',uncertain)
    def no_model(*args,**kwargs):raise RuntimeError('SYNTHETIC_MODEL_OFF')
    monkeypatch.setattr(briefing,'_pozovi_briefing_sync_api',no_model)
    result=asyncio.run(briefing._generiši_briefing('uid-A',db))
    assert result['rocista_dostupna'] is False
