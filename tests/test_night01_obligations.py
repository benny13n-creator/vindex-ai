"""#9 real authenticated ASGI routes; source/audit transport doubles, no providers."""
import copy
import importlib
from datetime import datetime, timezone
import pytest
from tests.ns005_harness import pripremi, ocisti, zaglavlje

PA='00000000-0000-4000-8000-00000000e901'
PB='00000000-0000-4000-8000-00000000e902'
H='00000000-0000-4000-8000-00000000e903'
R='00000000-0000-4000-8000-00000000e904'
NOW=datetime(2030,3,10,8,0,tzinfo=timezone.utc)


@pytest.fixture
def flow(monkeypatch):
    monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
    client,db=pripremi(monkeypatch,{'predmeti':[
        {'id':PA,'user_id':'uid-A','naziv':'SYNTHETIC OBLIGATIONS A','status':'aktivan','brisanje_zapoceto':None},
        {'id':PB,'user_id':'uid-B','naziv':'FOREIGN B','status':'aktivan'}],
        'rocista':[{'id':H,'user_id':'uid-A','predmet_id':PA,'datum':'2030-03-15','vreme':'10:00','status':'zakazano','sud':'SYNTHETIC COURT','updated_at':'v1'}],
        'predmet_hronologija':[{'id':R,'user_id':'uid-A','predmet_id':PA,'vrsta':'rok','stanje':'potvrdjen','datum_iso':'2030-03-14','dogadjaj':'SYNTHETIC filing','izvor':'HUMAN_DIRECT'}],
        'audit_immutable':[{'id':'00000000-0000-4000-8000-00000000e905','user_id':'uid-A','action':'rok_potvrdjen','resource_type':'rok','resource_id':R,'seq':1,'metadata':{}}]})
    try:module=importlib.import_module('shared.obligations')
    except ModuleNotFoundError:module=None
    if module:monkeypatch.setattr(module,'now',lambda:NOW)
    import shared.audit_immutable as audit
    from uuid import uuid4
    async def write(action,**kw):
        assert action in audit.AUDITABLE_ACTIONS
        row={'id':str(uuid4()),'seq':max([0]+[x['seq'] for x in db.tabele['audit_immutable']])+1,'action':action,**kw}
        db.tabele['audit_immutable'].append(row)
        return row['id']
    monkeypatch.setattr(audit,'log_action',write)
    yield client,db,monkeypatch,module
    client.close();ocisti()


def view(client):
    r=client.get('/api/obaveze',headers=zaglavlje('A'))
    assert r.status_code==200,r.text
    return r.json()


def choose(client,item,local='2030-03-12T09:30',previous=None):
    return client.post('/api/obaveze/'+item['kind']+'/'+item['id']+'/podsetnik',headers=zaglavlje('A'),json={
        'local_time':local,'source_revision':item['source_revision'],'previous_decision_id':previous})


def test_unified_sources_and_persisted_choice(flow):
    c,b,mp,m=flow
    v=view(c)
    assert v['enabled'] and v['timezone']=='Europe/Belgrade'
    assert {(i['kind'],i['id']) for i in v['items']}=={('rok',R),('rociste',H)}
    item=next(i for i in v['items'] if i['id']==H)
    before=copy.deepcopy((b.tabele['rocista'],b.tabele['predmet_hronologija']))
    r=choose(c,item);assert r.status_code==200,r.text
    decision=r.json()['reminder']['decision_id']
    reread=next(i for i in view(c)['items'] if i['id']==H)
    assert reread['reminder']['decision_id']==decision
    assert reread['reminder']['at']=='2030-03-12T08:30:00+00:00'
    assert reread['reminder']['state']=='SCHEDULED'
    assert choose(c,item).status_code==200
    assert len([x for x in b.tabele['audit_immutable'] if x['action']=='obaveza_podsetnik_izabran'])==1
    assert before==(b.tabele['rocista'],b.tabele['predmet_hronologija'])
    mp.setattr(m,'now',lambda:datetime(2030,3,12,8,31,tzinfo=timezone.utc))
    assert next(i for i in view(c)['items'] if i['id']==H)['reminder']['state']=='DUE'


def test_off_no_database_and_no_write(flow):
    c,b,mp,m=flow;mp.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','0')
    b.greske['predmeti']=AssertionError('OFF_MUST_NOT_READ')
    assert view(c)=={'enabled':False}
    assert c.post('/api/obaveze/rociste/'+H+'/podsetnik',headers=zaglavlje('A'),json={'local_time':'2030-03-12T09:30','source_revision':'a'*64}).status_code==404
    assert not b.dnevnik


def test_current_rights_source_revision_and_postponement(flow):
    c,b,mp,m=flow;item=next(i for i in view(c)['items'] if i['id']==H)
    assert choose(c,item).status_code==200
    b.tabele['rocista'][0]['vreme']='11:00'
    assert choose(c,item).status_code==409
    changed=next(i for i in view(c)['items'] if i['id']==H)
    assert changed['reminder']['state']=='SOURCE_CHANGED'
    b.tabele['rocista'][0]['status']='odlozeno'
    assert H not in [i['id'] for i in view(c)['items']]
    assert choose(c,changed).status_code==409
    assert len([x for x in b.tabele['audit_immutable'] if x['action']=='obaveza_podsetnik_izabran'])==1
    b.tabele['predmeti'][0]['user_id']='uid-B'
    assert view(c)['items']==[]
    assert choose(c,item).status_code==404


@pytest.mark.parametrize('local',['2030-03-09T09:00','2030-03-31T02:30','2030-10-27T02:30','bad'])
def test_invalid_past_and_dst_times_leave_no_decision(flow,local):
    c,b,mp,m=flow;item=next(i for i in view(c)['items'] if i['id']==H)
    assert choose(c,item,local).status_code==422
    assert len(b.tabele['audit_immutable'])==1


def test_cancel_conflict_unknown_commit_readback_and_no_false_success(flow):
    c,b,mp,m=flow;item=next(i for i in view(c)['items'] if i['id']==H)
    assert choose(c,item).status_code==200
    first=next(i for i in view(c)['items'] if i['id']==H)['reminder']['decision_id']
    assert choose(c,item,'2030-03-13T09:00').status_code==409
    r=choose(c,item,None,first);assert r.status_code==200,r.text
    assert r.json()['reminder']['state']=='CANCELLED'
    # A confirmed audit commit can lose its response; targeted readback resolves it.
    original=m.record_choice
    async def lost(*a,**kw):
        await original(*a,**kw)
        return None
    mp.setattr(m,'record_choice',lost)
    latest=r.json()['reminder']['decision_id']
    r=choose(c,item,'2030-03-13T09:00',latest)
    assert r.status_code==200,r.text
    mp.setattr(m,'record_choice',lambda *a,**kw: none())
    async def none():return None
    latest=r.json()['reminder']['decision_id']
    r=choose(c,item,'2030-03-13T10:00',latest)
    assert r.status_code==503


def test_unconfirmed_and_foreign_do_not_appear_or_schedule(flow):
    c,b,mp,m=flow
    b.tabele['audit_immutable']=[]
    assert [i['id'] for i in view(c)['items']]==[H]
    assert c.post('/api/obaveze/rok/'+R+'/podsetnik',headers=zaglavlje('A'),json={'local_time':'2030-03-12T09:30','source_revision':'a'*64}).status_code==409
    assert c.get('/api/obaveze',headers=zaglavlje('B')).json()['items']==[]
    assert c.post('/api/obaveze/rociste/'+H+'/podsetnik',headers=zaglavlje('B'),json={'local_time':'2030-03-12T09:30','source_revision':'a'*64}).status_code==404


def test_database_failure_is_not_empty_success(flow):
    c,b,mp,m=flow
    b.greske['rocista']=RuntimeError('SYNTHETIC_DB_UNAVAILABLE')
    assert c.get('/api/obaveze',headers=zaglavlje('A')).status_code==503
    assert len(b.tabele['audit_immutable'])==1


def test_change_during_write_keeps_history_but_stops_old_reminder(flow):
    c,b,mp,m=flow;item=next(i for i in view(c)['items'] if i['id']==H)
    original=m.record_choice
    async def changed(*args):
        result=await original(*args)
        b.tabele['rocista'][0]['vreme']='12:00'
        return result
    mp.setattr(m,'record_choice',changed)
    assert choose(c,item).status_code==409
    assert next(i for i in view(c)['items'] if i['id']==H)['reminder']['state']=='SOURCE_CHANGED'
    assert len(b.tabele['audit_immutable'])==2


def test_postponement_new_hearing_never_inherits_old_time(flow):
    c,b,mp,m=flow;item=next(i for i in view(c)['items'] if i['id']==H)
    assert choose(c,item).status_code==200
    old=copy.deepcopy(b.tabele['audit_immutable'])
    b.tabele['rocista'][0]['status']='odlozeno'
    replacement={**b.tabele['rocista'][0],'id':'00000000-0000-4000-8000-00000000e906','status':'zakazano','datum':'2030-03-20'}
    b.tabele['rocista'].append(replacement)
    items=view(c)['items']
    assert H not in [i['id'] for i in items]
    assert next(i for i in items if i['id']==replacement['id'])['reminder']=={'state':'UNSET','at':None,'decision_id':None}
    assert b.tabele['audit_immutable']==old


def test_incomplete_readback_fails_closed(flow):
    c,b,mp,m=flow
    from types import SimpleNamespace
    with pytest.raises(Exception) as error:
        m._rows(SimpleNamespace(data=[],count=1))
    assert error.value.status_code==503


def test_source_document_missing_blocks_choice(flow):
    c,b,mp,m=flow
    b.tabele['predmet_hronologija'][0]['dokument_id']='00000000-0000-4000-8000-00000000e907'
    item=next(i for i in view(c)['items'] if i['id']==R)
    assert item['source_current'] is False
    assert choose(c,item).status_code==409
    assert len(b.tabele['audit_immutable'])==1
