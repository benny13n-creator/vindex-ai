"""Target transport failure boundaries; native PostgreSQL proof is separate."""
import asyncio, copy
from types import SimpleNamespace
import pytest
from shared.beni_repository import SupabaseRepository, Conflict
from tests.test_sprint16_repository import row


class Wire:
    def __init__(self, read, write=None):
        self.read=read;self.write=write;self.calls=[]
    def table(self, name):return Request(self,name)


class Request:
    def __init__(self, wire, table):
        self.wire=wire;self.call={'table':table,'op':'select','filters':[]};self.single=False
    def select(self,*columns,**options):self.call.update(options);return self
    def eq(self,key,value):self.call['filters'].append((key,value));return self
    def limit(self,value):self.call['limit']=value;return self
    def maybe_single(self):self.single=True;return self
    def insert(self,value,**options):self.call.update(op='insert',value=value,**options);return self
    def update(self,value,**options):self.call.update(op='update',value=value,**options);return self
    def execute(self):
        self.wire.calls.append(copy.deepcopy(self.call))
        response=self.wire.read if self.call['op']=='select' else self.wire.write
        data=copy.deepcopy(response.data)
        if self.single:data=data[0] if data else None
        return SimpleNamespace(data=data,count=response.count)


def response(data,count):return SimpleNamespace(data=data,count=count)


@pytest.mark.parametrize('count',[None,True,'1',2,501])
def test_projection_list_rejects_missing_invalid_or_truncated_exact_count(count):
    wire=Wire(response([row()],count))
    with pytest.raises(RuntimeError):SupabaseRepository(wire).list('A')


def test_projection_list_accepts_complete_empty_and_exact_500():
    for values in ([],[row() for _ in range(500)]):
        wire=Wire(response(values,len(values)));assert SupabaseRepository(wire).list('A')==values
        assert wire.calls[0]['count']=='exact' and wire.calls[0]['limit']==501


def test_projection_get_and_list_reject_wrong_identity_and_duplicate_ids():
    value=row();other={**value,'user_id':'B'}
    for values in ([other],[value,value]):
        with pytest.raises(RuntimeError):SupabaseRepository(Wire(response(values,len(values)))).list('A')
    with pytest.raises(RuntimeError):SupabaseRepository(Wire(response([other],1))).get('A',value['id'])


@pytest.mark.parametrize('field,value',[('id','wrong'),('user_id','B'),('version',8),('payload',{'kind':'review','state':'OTHER'})])
def test_insert_does_not_acknowledge_truthy_wrong_representation(field,value):
    expected=row();actual={**expected,field:value}
    with pytest.raises(RuntimeError):SupabaseRepository(Wire(response([],0),response([actual],1))).insert(expected)


@pytest.mark.parametrize('data,count',[(None,1),([],None),([],1),([row(),row()],2)])
def test_insert_rejects_missing_or_multiple_representation(data,count):
    with pytest.raises(RuntimeError):SupabaseRepository(Wire(response([],0),response(data,count))).insert(row())


def test_cas_uses_one_exact_conditional_update_and_distinguishes_zero_match():
    old=row();payload={'kind':'review','state':'READY_FOR_REVIEW'};updated={**old,'version':2,'payload':payload}
    wire=Wire(response([old],1),response([updated],1));assert SupabaseRepository(wire).cas('A',old['id'],1,payload)
    assert len(wire.calls)==1 and wire.calls[0]['op']=='update'
    assert wire.calls[0]['filters']==[('id',old['id']),('user_id','A'),('version',1)]
    assert wire.calls[0]['count']=='exact' and wire.calls[0]['returning']=='representation'
    assert SupabaseRepository(Wire(response([],0),response([],0))).cas('A',old['id'],1,payload) is False


@pytest.mark.parametrize('field,value',[('id','wrong'),('user_id','B'),('version',1),('payload',{'kind':'review','state':'OTHER'})])
def test_cas_rejects_wrong_acknowledged_identity_version_or_payload(field,value):
    old=row();payload={'kind':'review','state':'READY_FOR_REVIEW'};actual={**old,'version':2,'payload':payload,field:value}
    with pytest.raises(RuntimeError):SupabaseRepository(Wire(response([old],1),response([actual],1))).cas('A',old['id'],1,payload)


def test_read_ack_compares_snapshot_payload_and_preserves_one_conditional_write():
    old=row();updated={**old,'read_version':1};wire=Wire(response([old],1),response([updated],1))
    assert SupabaseRepository(wire).mark_read('A',old['id'],1)==updated
    writes=[c for c in wire.calls if c['op']=='update'];assert len(writes)==1
    assert writes[0]['filters']==[('id',old['id']),('user_id','A'),('version',1)]
    bad={**updated,'payload':{'kind':'review','state':'UNSEEN'}}
    with pytest.raises(RuntimeError):SupabaseRepository(Wire(response([old],1),response([bad],1))).mark_read('A',old['id'],1)
    with pytest.raises(Conflict):SupabaseRepository(Wire(response([old],1),response([],0))).mark_read('A',old['id'],1)


@pytest.mark.parametrize('count',[None,2,501])
def test_supported_tasks_rejects_incomplete_native_source_count(monkeypatch,count):
    from shared import beni
    from routers import multi_agent
    async def allowed(*args):pass
    monkeypatch.setattr(multi_agent,'_zahtevaj_predmet',allowed)
    value={'id':'task','user_id':'A','predmet_id':'matter','tip':'priprema_zadatka'}
    with pytest.raises(RuntimeError):asyncio.run(beni.supported_tasks(Wire(response([value],count)),'A'))


def test_supported_tasks_validates_source_identity_and_bounded_complete_read(monkeypatch):
    from shared import beni
    from routers import multi_agent
    async def allowed(*args):pass
    monkeypatch.setattr(multi_agent,'_zahtevaj_predmet',allowed)
    value={'id':'task','user_id':'A','predmet_id':'matter','tip':'priprema_zadatka'}
    wire=Wire(response([value],1));assert asyncio.run(beni.supported_tasks(wire,'A','matter'))==[value]
    assert wire.calls[0]['count']=='exact' and wire.calls[0]['limit']==501
    for wrong in ({**value,'user_id':'B'},{**value,'tip':'other'},{**value,'predmet_id':'other'}):
        with pytest.raises(beni.SourceUnavailable):asyncio.run(beni.supported_tasks(Wire(response([wrong],1)),'A','matter'))


@pytest.mark.parametrize('count',[None,3])
def test_matter_refresh_refuses_incomplete_source_scope_before_any_projection(monkeypatch,count):
    from shared import beni
    from routers import multi_agent
    monkeypatch.setenv('VINDEX_BENI_ENABLED','1')
    async def allowed(*args):pass
    monkeypatch.setattr(multi_agent,'_zahtevaj_predmet',allowed)
    calls=[]
    async def refresh(supa,uid,sid):
        calls.append((uid,sid));return {'status':'SYNCHRONIZED'}
    monkeypatch.setattr(beni,'refresh_task',refresh)
    values=[{'id':sid,'user_id':'A','predmet_id':'matter','tip':'priprema_zadatka'} for sid in ('task1','task2')]
    outcome=asyncio.run(beni.refresh_matter(Wire(response(values,count)),'A','matter'))
    assert outcome=={'status':'REFRESH_REQUIRED'}
    assert calls==[]


def test_matter_refresh_complete_permitted_source_scope_updates_exact_tasks(monkeypatch):
    from shared import beni
    from routers import multi_agent
    monkeypatch.setenv('VINDEX_BENI_ENABLED','1');permissions=[];calls=[]
    async def allowed(supa,uid,matter):permissions.append((uid,matter))
    monkeypatch.setattr(multi_agent,'_zahtevaj_predmet',allowed)
    async def refresh(supa,uid,sid):
        calls.append((uid,sid));return {'status':'SYNCHRONIZED'}
    monkeypatch.setattr(beni,'refresh_task',refresh)
    values=[{'id':sid,'user_id':'A','predmet_id':'matter','tip':'priprema_zadatka'} for sid in ('task1','task2')]
    wire=Wire(response(values,2))
    assert asyncio.run(beni.refresh_matter(wire,'A','matter'))=={'status':'SYNCHRONIZED'}
    assert calls==[('A','task1'),('A','task2')]
    assert permissions==[('A','matter')]*3
    assert wire.calls[0]['count']=='exact' and wire.calls[0]['limit']==501
