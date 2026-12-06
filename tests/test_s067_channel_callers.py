"""Every actual sender caller reaches last gate; local transports/producers.

Direct function calls have explicit synthetic identity, not real Auth proof.
Morning generation/model and SMTP/Twilio/Viber are doubles. Canonical source
and decision checks are actual. No network or customer contacts.
"""
import asyncio,copy
from datetime import date,timedelta
from fastapi import HTTPException
import pytest
from tests.test_s07_source_approval import source,confirm
from tests.test_n4_ispravka_roka import lanac,solo,A
from tests.test_b10_reminder_claim import _request

CASES=[('sms','posalji_podsetnike'),('sms','posalji_briefing_whatsapp'),
       ('viber','viber_send_briefing'),('viber','viber_cron_briefing'),
       ('whatsapp_notif','posalji_rok'),('whatsapp_notif','dnevni_brifing_wa'),
       ('morning_briefing','send_briefing_email'),('morning_briefing','briefing_cron'),('morning_briefing','nightly_intelligence_run')]

SCENARIOS=[(*case,'deadline') for case in CASES]+[(*case,'hearing') for case in CASES if case[1] not in ('posalji_podsetnike','posalji_rok')]

@pytest.mark.parametrize('module,name,kind',SCENARIOS)
@pytest.mark.parametrize('change',[False,'revision','cancel','unavailable'])
def test_each_actual_caller_has_positive_and_last_boundary_negative(lanac,monkeypatch,module,name,kind,change):
    import importlib
    from shared.rokovi import filtriraj_izvrsive
    c,db,row,doc=source(lanac,monkeypatch);row['datum_iso']=row['datum']=(date.today()+timedelta(days=1)).isoformat();row['vaznost']='kritičan'
    assert confirm(c,row).status_code==200
    hearing={'id':'LOCAL_HEARING','user_id':'uid-A','predmet_id':row['predmet_id'],'datum':date.today().isoformat(),
             'vreme':'09:30:00','sud':'SYNTHETIC COURT','sudnica':'12','napomena':'SYNTHETIC NOTE',
             'status':'zakazano','updated_at':'2026-12-01T00:00:00Z'}
    if kind=='hearing':
        db.tabele['predmet_hronologija']=[];db.tabele['rocista']=[hearing]

    mod=importlib.import_module('routers.'+module);calls=[];gates=[]
    monkeypatch.setattr(mod,'_get_supa',lambda:db)
    if hasattr(mod,'_FOUNDER_EMAILS'):monkeypatch.setattr(mod,'_FOUNDER_EMAILS',{'synthetic@example.invalid'})
    for table,value in {
        'korisnik_sms_profil':{'user_id':'uid-A','telefon':'+10000000000','aktivan':True,'whatsapp':name=='posalji_briefing_whatsapp'},
        'korisnik_viber_profil':{'user_id':'uid-A','viber_user_id':'LOCAL_ONLY','aktivan':True},
        'whatsapp_pretplate':{'user_id':'uid-A','telefon':'+10000000000','aktivan':True,'tip_notifikacija':'sve'},
        'profiles':{'id':'uid-A','email':'synthetic@example.invalid'}}.items():db.tabele[table]=[value]
    original=mod.require_delivery_current
    def gate(*args,**kwargs):
        gates.append(True)
        if change:
            if kind=='hearing':
                if change=='unavailable':db.greske['rocista']=RuntimeError('SYNTHETIC_DOWN')
                elif change=='cancel':hearing['status']='otkazano'
                else:hearing['updated_at']='2026-12-02T00:00:00Z'
            elif change=='unavailable':db.greske['predmet_dokumenti']=RuntimeError('SYNTHETIC_DOWN')
            elif change=='cancel':db.tabele['predmet_hronologija']=[]
            else:doc['tekst_sadrzaj']+=' changed after composition'
        return original(*args,**kwargs)
    monkeypatch.setattr(mod,'require_delivery_current',gate)
    def send(*args):calls.append(args);return True
    async def async_send(*args):return send(*args)
    if module=='sms':monkeypatch.setattr(mod,'_send_sms',send)
    if module=='viber':
        monkeypatch.setattr(mod,'_viber_send',async_send);monkeypatch.setattr(mod,'_viber_configured',lambda:True)
    if module=='whatsapp_notif':
        monkeypatch.setattr(mod,'_posalji_whatsapp',send);monkeypatch.setattr(mod,'_twilio_konfigurisan',lambda:True);monkeypatch.setattr(mod,'_proveri_rate_limit',lambda *args:True)
    if module=='morning_briefing':
        monkeypatch.setattr(mod,'_SMTP_HOST','LOCAL_ONLY');monkeypatch.setattr(mod,'_smtp_send',send)
        async def generate(uid,supa):
            if kind=='hearing':
                from shared.rok_source_approval import filter_hearings
                projection={k:hearing[k] for k in ('id','predmet_id','datum','vreme','sud','status','updated_at')}
                assert len(filter_hearings(supa,uid,[projection]))==1
            else:assert len(filtriraj_izvrsive([copy.deepcopy(row)],{row['id']:'CONFIRMED'}))==1
            return {'datum':date.today().isoformat(),'ai_briefing':'SYNTHETIC BODY','statistike':{}}
        async def alerts(uid,supa):
            await generate(uid,supa)
            return [{'tip':'rok_kritican','naslov':'SYNTHETIC','opis':'SYNTHETIC','urgentnost':'hitna','predmet_id':row['predmet_id']}]
        async def ai(*args):return 'SYNTHETIC MODEL DOUBLE'
        async def consumed(*args):return None
        async def created(*args,**kwargs):return True
        monkeypatch.setattr(mod,'_generiši_briefing',generate);monkeypatch.setattr(mod,'_generiši_alerts_za_korisnika',alerts);monkeypatch.setattr(mod,'_ai_prioritizacija_alertova',ai)
        monkeypatch.setattr(mod.UsageService,'consume',consumed)
        monkeypatch.setattr('shared.proactive_alerts.create_proactive_alert',created)
        monkeypatch.setenv('BRIEFING_CRON_SECRET','LOCAL_ONLY');monkeypatch.setenv('NIGHTLY_CRON_SECRET','LOCAL_ONLY')
    req=_request();req.scope['headers']=[(b'x-cron-secret',b'LOCAL_ONLY')]
    kwargs={'request':req,'user':{'user_id':'uid-A','email':'synthetic@example.invalid'}}
    if name in ('briefing_cron','nightly_intelligence_run'):kwargs.pop('user')
    if name=='posalji_rok':kwargs['req']=mod.PošaljiRokReq(rok_id=row['id'])
    try:asyncio.run(getattr(mod,name)(**kwargs))
    except HTTPException as exc:assert change and exc.status_code==503
    assert gates,'actual caller never reached last gate'
    assert len(calls)==(0 if change else 1),(module,name,len(calls))
