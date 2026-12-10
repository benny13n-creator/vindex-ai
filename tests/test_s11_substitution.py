"""Bounded, pre-recorded synthetic absence; actual existing delegation route."""
from tests.test_s11_expected_supplement import setup,tick,followups,PA
from tests.ns006_fake import zaglavlje


def record_absence(db):
    # LAB initial state, not evidence of a user-facing absence writer.
    # Canonical matter tombstone is brisanje_zapoceto (114), not deleted_at.
    db.nepostojece_kolone['predmeti']={'deleted_at'}
    db.tabele['kancelarije']=[{'id':'synthetic-office-A','admin_uid':'uid-A','settings':{
        'beni_absences':[{'recorded_by':'uid-A','user_id':'uid-A','substitute_user_id':'uid-B',
                          'from_date':'2030-03-16','through_date':'2030-03-20'}]}}]
    db.tabele['kancelarija_clanovi']=[{'kancelarija_id':'synthetic-office-A','user_id':'uid-B','status':'ACTIVE'}]


def delegate(k):
    result=k.post('/api/enterprise/predmet/delegiraj',headers=zaglavlje('A'),json={
        'predmet_id':PA,'advokat_user_id':'uid-B','napomena':'SYNTHETIC: izricito ovlascena zamena'})
    assert result.status_code==200,result.text


def test_absence_requires_current_grant_and_preserves_same_action(setup,monkeypatch):
    k,db,_=setup
    tick(monkeypatch,'2030-03-16');action=followups(db)[0]['id']
    record_absence(db)
    # Absence alone never gives case access.
    assert k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('B')).status_code==404
    delegate(k)
    view=k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('B'))
    assert view.status_code==200,view.text
    assert [a['id'] for a in view.json()['akcije']]==[action]
    assert view.json()['akcije'][0]['responsibility']['notification_delivery']=='NOT_REQUESTED'
    listed=k.get('/api/case-actions/worklist',headers=zaglavlje('B'))
    assert listed.status_code==200 and listed.json()['ukupno_otvorenih_akcija']==1
    assert len(db.tabele['case_actions'])==1
    assert not db.tabele.get('proactive_alerts',[])
    db.tabele['predmet_delegiranja'][0]['status']='otkazano'
    assert k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('B')).status_code==404
    assert k.get('/api/case-actions/worklist',headers=zaglavlje('B')).json()['ukupno_otvorenih_akcija']==0
    assert [a['id'] for a in followups(db)]==[action]


def test_grant_without_current_absence_is_not_substitution(setup,monkeypatch):
    k,db,_=setup
    tick(monkeypatch,'2030-03-16');record_absence(db);delegate(k)
    db.tabele['kancelarije'][0]['settings']['beni_absences'][0]['from_date']='2030-03-17'
    assert k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('B')).status_code==404


def test_inactive_foreign_or_wrong_origin_grant_gives_no_substitution(setup,monkeypatch):
    k,db,_=setup
    tick(monkeypatch,'2030-03-16');record_absence(db);delegate(k)
    member=db.tabele['kancelarija_clanovi'][0]
    for key,value in [('status','INACTIVE'),('kancelarija_id','other-office')]:
        old=member[key];member[key]=value
        assert k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('B')).status_code==404
        member[key]=old
    db.tabele['predmet_delegiranja'][0]['od_user_id']='former-owner'
    assert k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('B')).status_code==404


def test_expired_disabled_changed_owner_and_tombstone(setup,monkeypatch):
    k,db,_=setup
    tick(monkeypatch,'2030-03-16');record_absence(db);delegate(k)
    absence=db.tabele['kancelarije'][0]['settings']['beni_absences'][0]
    absence['through_date']='2030-03-15'
    assert k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('B')).status_code==503
    absence['from_date']='2030-03-14'  # valid but expired interval
    assert k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('B')).status_code==404
    absence.update(from_date='2030-03-16',through_date='2030-03-20')
    db.tabele['predmeti'][0]['user_id']='new-owner'
    assert k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('B')).status_code==404
    db.tabele['predmeti'][0]['user_id']='uid-A'
    db.tabele['predmeti'][0]['brisanje_zapoceto']=True
    assert k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('B')).status_code==404
    db.tabele['predmeti'][0]['brisanje_zapoceto']=False
    monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_ENABLED','0')
    assert k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('B')).status_code==404


def test_substitution_does_not_copy_actions_or_expose_other_decisions(setup,monkeypatch):
    import copy
    k,db,_=setup
    tick(monkeypatch,'2030-03-16');record_absence(db);delegate(k)
    action=followups(db)[0]
    unrelated={**copy.deepcopy(action),'id':'other-internal-decision','dokaz':{'kind':'other'},'dedupe_key':'other'}
    db.tabele['case_actions'].append(unrelated)
    before=copy.deepcopy(db.tabele['case_actions'])
    result=k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('B'))
    assert result.status_code==200 and [a['id'] for a in result.json()['akcije']]==[action['id']]
    assert db.tabele['case_actions']==before
    own=k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('A'))
    assert len(own.json()['akcije'])==2
    absence=db.tabele['kancelarije'][0]['settings']['beni_absences'][0]
    absence['recorded_by']='not-owner'
    assert k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('B')).status_code==404


def test_observed_revocation_before_response_hides_content_and_counts(setup,monkeypatch):
    k,db,_=setup
    tick(monkeypatch,'2030-03-16');record_absence(db);delegate(k)
    import routers.case_actions as route
    read=route._fetch_open_actions
    async def revoke_after_read(*args):
        result=await read(*args)
        db.tabele['predmet_delegiranja'][0]['status']='otkazano'
        return result
    monkeypatch.setattr(route,'_fetch_open_actions',revoke_after_read)
    view=k.get('/api/case-actions/predmeti/'+PA,headers=zaglavlje('B'))
    assert view.status_code==404
    db.tabele['predmet_delegiranja'][0]['status']='aktivno'
    listed=k.get('/api/case-actions/worklist',headers=zaglavlje('B'))
    assert listed.status_code==200 and listed.json()['ukupno_otvorenih_akcija']==0
    assert listed.json()['predmeti']==[]
