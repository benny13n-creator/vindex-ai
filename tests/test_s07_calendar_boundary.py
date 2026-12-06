"""Actual authenticated calendar route, source contract and canonical decisions.

Inherited synthetic Auth/DB fixture; no provider, no real calendar write.
"""
from tests.test_s07_source_approval import source,confirm
from tests.test_n4_ispravka_roka import lanac,solo,A,B


def export(client,row,headers=A):
    return client.post('/api/kalendar/ics',params={'od':row['datum_iso'],'do':row['datum_iso']},headers=headers)


def test_actual_ics_rechecks_changed_source_and_explicit_review(lanac,monkeypatch):
    client,db,row,doc=source(lanac,monkeypatch)
    assert export(client,row).status_code==404
    assert confirm(client,row).status_code==200
    positive=export(client,row)
    assert positive.status_code==200 and 'BEGIN:VEVENT' in positive.text
    before=list(db.tabele['audit_immutable'])
    doc['tekst_sadrzaj']+=' Sintetička nova revizija, bez promene naziva.'
    assert export(client,row).status_code==404
    assert db.tabele['audit_immutable']==before
    assert confirm(client,row).status_code==200
    assert export(client,row).status_code==200
    assert export(client,row,B).status_code==404


def test_actual_ics_unknown_source_cannot_export_confirmed_date(lanac,monkeypatch):
    client,db,row,doc=source(lanac,monkeypatch)
    assert confirm(client,row).status_code==200
    assert export(client,row).status_code==200
    db.greske['predmet_dokumenti']=RuntimeError('SYNTHETIC_SOURCE_UNAVAILABLE')
    response=export(client,row)
    assert response.status_code in (404,503) and 'BEGIN:VEVENT' not in response.text


def test_actual_notification_refresh_rechecks_source_before_new_deadline_rows(lanac,monkeypatch):
    from datetime import date,timedelta
    client,db,row,doc=source(lanac,monkeypatch)
    row['datum_iso']=row['datum']=(date.today()+timedelta(days=1)).isoformat()
    row['created_at']=date.today().isoformat()+'T12:00:00+00:00'
    assert confirm(client,row).status_code==200
    response=client.post('/notifications/refresh',headers=A)
    assert response.status_code==200,response.text
    positive=[x for x in db.tabele.get('notifications',[]) if x.get('tip') in ('rok','hitan_rok')]
    assert len(positive)==1 and positive[0]['predmet_id']==row['predmet_id']
    # Observe a fresh generation, separately from already lawful historical rows.
    db.tabele['notifications']=[]
    doc['tekst_sadrzaj']+=' Nova verzija dokumenta.'
    response=client.post('/notifications/refresh',headers=A)
    assert response.status_code==200
    assert [x for x in db.tabele.get('notifications',[]) if x.get('tip') in ('rok','hitan_rok')]==[]
