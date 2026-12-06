"""Actual ICS HTTP with inherited synthetic Auth/DB and canonical audit."""
import copy
import pytest
from tests.test_s07_hearing_boundary import hearing
from tests.test_s07_source_approval import source,confirm
from tests.test_n4_ispravka_roka import lanac,solo,A

def export(c,day):return c.post('/api/kalendar/ics',params={'od':day,'do':day},headers=A)

@pytest.mark.parametrize('failed',['rocista','predmet_hronologija','predmeti','predmet_dokumenti'])
@pytest.mark.parametrize('mixed',[False,True])
def test_failed_source_is_503_even_with_healthy_other_event(lanac,monkeypatch,failed,mixed):
    c,db,row,doc=source(lanac,monkeypatch);assert confirm(c,row).status_code==200
    if mixed:db.tabele.setdefault('rocista',[]).append({'id':'healthy','user_id':'uid-A','predmet_id':row['predmet_id'],'datum':row['datum_iso'],'vreme':'09:30','status':'zakazano','sud':'ZDRAV SUD','updated_at':'2026-12-01T00:00:00Z'})
    db.greske[failed]=RuntimeError('SYNTHETIC_SOURCE_DOWN')
    r=export(c,row['datum_iso']);assert r.status_code==503 and 'BEGIN:VEVENT' not in r.text

def test_healthy_empty_and_cancelled_and_truncation(lanac,monkeypatch):
    c,db,row=hearing(lanac,monkeypatch);day=row['datum']
    r=export(c,day);assert r.status_code==200 and 'DTSTART;VALUE=DATE:'+day.replace('-','') in r.text and 'SINTETICKI SUD' in r.text
    row['status']='otkazano';assert export(c,day).status_code==404
    db.tabele['rocista']=[];assert export(c,day).status_code==404
    row['status']='zakazano';db.tabele['rocista']=[{**row,'id':str(i)} for i in range(201)]
    r=export(c,day);assert r.status_code==503 and 'VEVENT' not in r.text
    db.tabele['rocista']=[row];assert export(c,day).status_code==200

def test_same_fields_new_hearing_revision_rejects_stale_projection(lanac,monkeypatch):
    import routers.kalendar as calendar
    c,db,row=hearing(lanac,monkeypatch);original=calendar._aggr_events
    async def changed(*args):
        result=await original(*args);row['updated_at']='2026-12-02T00:00:00Z';return result
    monkeypatch.setattr(calendar,'_aggr_events',changed)
    r=export(c,row['datum']);assert r.status_code==503 and 'VEVENT' not in r.text
    monkeypatch.setattr(calendar,'_aggr_events',original);assert export(c,row['datum']).status_code==200

def test_deadline_reconfirmed_during_file_composition_never_exports_old_text(lanac,monkeypatch):
    import ics_export
    c,db,row,doc=source(lanac,monkeypatch);assert confirm(c,row).status_code==200
    old_day=row['datum_iso'];original=ics_export.generiši_ics_multi
    def changed(events):
        from datetime import date,timedelta
        wire=original(events);row['dogadjaj']='NOVA POTVRDJENA OBAVEZA';row['datum_iso']=(date.fromisoformat(old_day)+timedelta(days=1)).isoformat()
        assert confirm(c,row).status_code==200
        return wire
    monkeypatch.setattr(ics_export,'generiši_ics_multi',changed)
    r=export(c,old_day);assert r.status_code==503 and 'VEVENT' not in r.text
    assert len(db.tabele['audit_immutable'])==2

def test_off_preserves_legacy_failed_empty_contract(lanac,monkeypatch):
    c,db,row,doc=source(lanac,monkeypatch);monkeypatch.delenv('VINDEX_BENI_SOURCE_APPROVAL_ENABLED')
    db.tabele['predmet_hronologija']=[];db.greske['rocista']=RuntimeError('SYNTHETIC_DOWN')
    assert export(c,row['datum_iso']).status_code==404
