"""Canonical hearing HTTP writer, exact document revision and human decision."""
import copy
from datetime import date,timedelta
from uuid import uuid4
from tests.test_s07_source_approval import source
from tests.test_n4_ispravka_roka import lanac,solo,A

def setup(lanac,monkeypatch):
    c,db,row,doc=source(lanac,monkeypatch);day=date.today()+timedelta(days=10)
    doc['tekst_sadrzaj']='Osnovni sud u Beogradu. Ročište će se održati dana '+day.strftime('%d.%m.%Y.')+' u 10:00 časova u sudnici 1.'
    other={**doc,'id':str(uuid4()),'naziv_fajla':'Poziv B.pdf','tekst_sadrzaj':doc['tekst_sadrzaj']+' Drugi postupak.'}
    db.tabele['predmet_dokumenti'].append(other)
    return c,db,row,doc,other

def proposals(c,row):
    r=c.get('/api/rocista/predlozi',params={'predmet_id':row['predmet_id']},headers=A);assert r.status_code==200,r.text
    return r.json()['predlozi']

def body(row,p):
    return {'predmet_id':row['predmet_id'],'sud':p['sud'],'datum':p['datum'],'vreme':p['vreme'],'sudnica':p['sudnica'],
            'predlog_kljuc':p['kljuc'],'predlog_ref':p.get('predlog_ref')}

def test_two_same_time_document_events_keep_two_canonical_ids_and_source_decisions(lanac,monkeypatch):
    c,db,row,a,b=setup(lanac,monkeypatch);items=proposals(c,row);assert len(items)==2
    ids=[]
    for p in items:
        request=body(row,p);r=c.post('/api/rocista',json=request,headers=A);assert r.status_code==200,r.text
        ids.append(r.json()['rociste']['id'])
        again=c.post('/api/rocista',json=request,headers=A);assert again.status_code==200 and again.json()['rociste']['id']==ids[-1]
    assert len(set(ids))==2 and len(db.tabele['rocista'])==2
    decisions=[x for x in db.tabele['audit_immutable'] if x['action']=='rociste_predlog_odluka']
    assert len(decisions)==2
    assert {x['metadata']['hearing_source_binding_v1']['source']['id'] for x in decisions}=={a['id'],b['id']}
    from shared.rok_source_approval import hearing_current
    snapshot=copy.deepcopy(db.tabele['rocista'][0]);assert hearing_current(db,'uid-A',snapshot)
    a['tekst_sadrzaj']+=' Nova revizija A.'
    selected=next(x for x in decisions if x['resource_id']==snapshot['id'])
    if selected['metadata']['hearing_source_binding_v1']['source']['id']==b['id']:b['tekst_sadrzaj']+=' Nova revizija B.'
    assert not hearing_current(db,'uid-A',snapshot)
    assert len(decisions)==2

def test_source_changes_after_proposal_before_human_confirmation_stops_insert(lanac,monkeypatch):
    c,db,row,a,b=setup(lanac,monkeypatch);p=proposals(c,row)[0];request=body(row,p)
    for doc in (a,b):doc['tekst_sadrzaj']+=' Changed after view.'
    r=c.post('/api/rocista',json=request,headers=A)
    assert r.status_code==409 and db.tabele['rocista']==[]

def test_regular_manual_hearing_keeps_existing_writer(lanac,monkeypatch):
    c,db,row,a,b=setup(lanac,monkeypatch)
    request={'predmet_id':row['predmet_id'],'sud':'Ručni sud','datum':(date.today()+timedelta(days=3)).isoformat(),'vreme':'12:00'}
    r=c.post('/api/rocista',json=request,headers=A);assert r.status_code==200 and len(db.tabele['rocista'])==1

def test_missing_human_decision_stops_before_hearing_write(lanac,monkeypatch):
    c,db,row,a,b=setup(lanac,monkeypatch);p=proposals(c,row)[0]
    db.lanac_puca='rociste_predlog_odluka'
    assert c.post('/api/rocista',json=body(row,p),headers=A).status_code==503
    assert db.tabele['rocista']==[]

def test_lost_insert_reply_reconciles_same_id_and_decision(lanac,monkeypatch):
    c,db,row,a,b=setup(lanac,monkeypatch);p=proposals(c,row)[0];table=db.table;writes=[]
    def observed(name):
        q=table(name)
        if name=='rocista':
            insert=q.insert
            def save(value,*args,**kwargs):
                query=insert(value,*args,**kwargs);execute=query.execute
                def lost():
                    result=execute();writes.append(True)
                    if len(writes)==1:raise ConnectionError('SYNTHETIC_COMMIT_REPLY_LOST')
                    return result
                query.execute=lost;return query
            q.insert=save
        return q
    monkeypatch.setattr(db,'table',observed)
    first=c.post('/api/rocista',json=body(row,p),headers=A);assert first.status_code==200,first.text
    again=c.post('/api/rocista',json=body(row,p),headers=A);assert again.status_code==200
    assert first.json()['rociste']['id']==again.json()['rociste']['id'] and len(writes)==1
    assert len(db.tabele['rocista'])==1 and len([x for x in db.tabele['audit_immutable'] if x['action']=='rociste_predlog_odluka'])==1

def test_rejected_exact_proposal_is_not_resurrected(lanac,monkeypatch):
    c,db,row,a,b=setup(lanac,monkeypatch);p=proposals(c,row)[0]
    assert c.post('/api/rocista/predlozi/odbaci',json={'predmet_id':row['predmet_id'],'kljuc':p['kljuc']},headers=A).status_code==200
    assert c.post('/api/rocista',json=body(row,p),headers=A).status_code==409 and not db.tabele['rocista']


def test_source_unavailable_on_confirmation_is_explicit_503_without_hearing(lanac,monkeypatch):
    c,db,row,a,b=setup(lanac,monkeypatch);p=proposals(c,row)[0];table=db.table
    def unavailable(name):
        if name=='predmet_dokumenti':raise ConnectionError('SYNTHETIC_SOURCE_UNAVAILABLE')
        return table(name)
    monkeypatch.setattr(db,'table',unavailable)
    r=c.post('/api/rocista',json=body(row,p),headers=A)
    assert r.status_code==503 and db.tabele['rocista']==[]


def test_source_changes_after_saved_decision_before_insert_preserves_intent_only(lanac,monkeypatch):
    c,db,row,a,b=setup(lanac,monkeypatch);p=proposals(c,row)[0]
    import shared.audit_immutable as audit
    save=audit.log_action
    async def changed(*args,**kwargs):
        result=await save(*args,**kwargs)
        for doc in (a,b):doc['tekst_sadrzaj']+=' Changed after intent.'
        return result
    monkeypatch.setattr(audit,'log_action',changed)
    r=c.post('/api/rocista',json=body(row,p),headers=A)
    assert r.status_code==409 and db.tabele['rocista']==[]
    assert len([x for x in db.tabele['audit_immutable'] if x['action']=='rociste_predlog_odluka'])==1


def test_source_changes_after_row_commit_is_visible_review_not_outbound_ready(lanac,monkeypatch):
    c,db,row,a,b=setup(lanac,monkeypatch);p=proposals(c,row)[0];table=db.table
    def observed(name):
        q=table(name)
        if name=='rocista':
            insert=q.insert
            def save(value,*args,**kwargs):
                query=insert(value,*args,**kwargs);execute=query.execute
                def changed():
                    result=execute()
                    for doc in (a,b):doc['tekst_sadrzaj']+=' Changed after row commit.'
                    return result
                query.execute=changed;return query
            q.insert=save
        return q
    monkeypatch.setattr(db,'table',observed)
    r=c.post('/api/rocista',json=body(row,p),headers=A)
    assert r.status_code==409 and len(db.tabele['rocista'])==1
    listing=c.get('/api/rocista',params={'predmet_id':row['predmet_id']},headers=A)
    assert listing.status_code==200 and listing.json()['rocista'][0]['source_review']=='REVIEW_REQUIRED'
    from shared.rok_source_approval import hearing_current
    assert not hearing_current(db,'uid-A',db.tabele['rocista'][0])
    assert c.post('/api/kalendar/ics',json={'dana':30},headers=A).status_code!=200
