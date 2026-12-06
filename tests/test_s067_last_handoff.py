"""Actual reminder caller; local transport double, no external messages."""
from datetime import date,datetime,timedelta,timezone
import pytest
from tests.test_s07_source_approval import source,confirm
from tests.test_n4_ispravka_roka import lanac,solo,A

def setup(lanac,monkeypatch,mixed=True):
    import routers.email_notif as en
    c,db,row,doc=source(lanac,monkeypatch)
    day=date.today();row['datum_iso']=row['datum']=(day+timedelta(days=1)).isoformat();row['vaznost']='važan'
    assert confirm(c,row).status_code==200
    hearing={'id':'healthy-hearing','predmet_id':row['predmet_id'],'user_id':'uid-A','datum':row['datum_iso'],'vreme':'09:30','sud':'ZDRAV SUD','status':'zakazano','updated_at':'2026-12-01T00:00:00Z'}
    db.tabele['rocista']=[hearing] if mixed else []
    for table in ('email_podsetnik_dogadjaj','email_notif_log'):db.tabele[table]=[]
    monkeypatch.setattr(en,'_SMTP_HOST','LOCAL_DOUBLE')
    clock=[datetime.combine(day,datetime.min.time(),tzinfo=timezone.utc)+timedelta(hours=8)]
    monkeypatch.setattr(en,'_sada',lambda:clock[0])
    def run():
        counts=en._novi_brojaci();en._obradi_korisnika(db,{'user_id':'uid-A','dan_1':True},'synthetic@example.invalid',day,en._danas_beograd(clock[0]) and clock[0],counts);return counts
    return c,db,row,doc,hearing,run,clock

@pytest.mark.parametrize('mode',['text','unavailable','cancel'])
def test_change_after_html_never_hands_old_content_and_mixed_receipts_are_exact(lanac,monkeypatch,mode):
    import routers.email_notif as en
    c,db,row,doc,hearing,run,_=setup(lanac,monkeypatch)
    original=en._email_html;calls=[];renders=[]
    def render(*args,**kwargs):
        text=original(*args,**kwargs);renders.append(text)
        if len(renders)==1:
            if mode=='text':doc['tekst_sadrzaj']+=' changed'
            elif mode=='unavailable':db.greske['predmet_dokumenti']=RuntimeError('SYNTHETIC_DOWN')
            else:hearing['status']='otkazano'
        return text
    monkeypatch.setattr(en,'_email_html',render);monkeypatch.setattr(en,'_smtp_send',lambda *args:calls.append(args))
    result=run();assert len(calls)==1
    body=calls[0][2]
    if mode=='cancel':assert 'ZDRAV SUD' not in body and row['dogadjaj'] in body
    else:assert row['dogadjaj'] not in body and 'ZDRAV SUD' in body
    states={x['dogadjaj_id']:x['stanje'] for x in db.tabele['email_podsetnik_dogadjaj']}
    bad=hearing['id'] if mode=='cancel' else row['id'];good=row['id'] if mode=='cancel' else hearing['id']
    assert states=={bad:'neuspeh',good:'poslato'}
    run();assert len(calls)==1

@pytest.mark.parametrize('unknown',[False,True])
def test_safe_nonexecution_retries_but_unknown_never_resends(lanac,monkeypatch,unknown):
    import routers.email_notif as en
    c,db,row,doc,hearing,run,clock=setup(lanac,monkeypatch,mixed=False);calls=[]
    def send(*args):
        calls.append(args)
        if len(calls)==1:raise TimeoutError('SYNTHETIC_UNKNOWN') if unknown else en._NijePredato('SYNTHETIC_NOT_SENT')
    monkeypatch.setattr(en,'_smtp_send',send)
    run();clock[0]+=timedelta(hours=3);run()
    assert len(calls)==(1 if unknown else 2)
    assert db.tabele['email_podsetnik_dogadjaj'][0]['stanje']==('nepoznato' if unknown else 'poslato')

@pytest.mark.parametrize('change',[False,True])
def test_actual_notification_refresh_rechecks_before_database_handoff(lanac,monkeypatch,change):
    import routers.notifications as route
    c,db,row,doc,_,_,_=setup(lanac,monkeypatch,mixed=False)
    original=route.require_delivery_current;checks=[]
    def gate(*args,**kwargs):
        checks.append(True)
        if change:doc['tekst_sadrzaj']+=' changed before DB handoff'
        return original(*args,**kwargs)
    monkeypatch.setattr(route,'require_delivery_current',gate)
    response=c.post('/notifications/refresh',headers=A)
    assert response.status_code==(503 if change else 200)
    rows=[x for x in db.tabele.get('notifications',[]) if x.get('tip') in ('rok','hitan_rok')]
    assert checks and len(rows)==(0 if change else 1)
