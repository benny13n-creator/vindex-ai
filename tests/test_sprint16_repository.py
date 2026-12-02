import copy,uuid,pytest
from types import SimpleNamespace
from shared.beni_repository import SupabaseRepository,Conflict
from tests.sprint16_disk import SQLiteRepository,create_schema

class Transport:
    """Simulated SDK transport only; target DB semantics are NOT runtime verified."""
    def __init__(self):self.rows={}
    def table(self,name):assert name=='beni_projection';return Query(self)
class Query:
    def __init__(self,t):self.t=t;self.filters=[];self.op='select';self.single=False;self.count=None;self.maximum=None
    def select(self,*a,**options):self.count=options.get('count');return self
    def eq(self,k,v):self.filters.append((k,v));return self
    def maybe_single(self):self.single=True;return self
    def limit(self,n):self.maximum=n;return self
    def insert(self,v,**options):self.op='insert';self.v=v;self.count=options.get('count');return self
    def update(self,v,**options):self.op='update';self.v=v;self.count=options.get('count');return self
    def execute(self):
        if self.op=='insert':
            if self.v['id'] in self.t.rows:
                from postgrest.exceptions import APIError
                raise APIError({'code':'23505','message':'synthetic unique constraint','details':'','hint':''})
            self.t.rows[self.v['id']]=copy.deepcopy(self.v);rows=[self.v]
        else:
            rows=[r for r in self.t.rows.values() if all(r.get(k)==v for k,v in self.filters)]
            if self.op=='update':
                for r in rows:r.update(copy.deepcopy(self.v))
        count=len(rows) if self.count=='exact' else None
        if self.maximum is not None:rows=rows[:self.maximum]
        return SimpleNamespace(data=copy.deepcopy(rows[0] if rows and self.single else None if self.single else rows),count=count)

@pytest.fixture(params=['sqlite','target_transport'])
def repo(request,tmp_path):
    if request.param=='sqlite':
        p=tmp_path/'beni.sqlite';create_schema(p);return SQLiteRepository(p)
    return SupabaseRepository(Transport())

def row(uid='A'):
    return dict(id=str(uuid.uuid4()),user_id=uid,predmet_id=str(uuid.uuid4()),task_id=str(uuid.uuid4()),record_type='item',scope='user:'+uid,version=1,payload={'kind':'clarification','state':'WAITING_INPUT'},read_version=0)

def test_repository_crud_unique_cas_read_versions_and_user_boundary(repo):
    a=row();assert repo.insert(a) and not repo.insert(a)
    assert repo.get('A',a['id'])==a and repo.get('B',a['id']) is None
    assert repo.list('B')==[]
    assert repo.mark_read('A',a['id'],1)['read_version']==1
    assert repo.cas('A',a['id'],1,{'kind':'review','state':'READY_FOR_REVIEW'})
    assert not repo.cas('A',a['id'],1,{'kind':'review','state':'OLD'})
    after=repo.get('A',a['id']);assert after['version']==2 and after['read_version']==1
    with pytest.raises(Conflict):repo.mark_read('A',a['id'],1)
    with pytest.raises(Conflict):repo.mark_read('B',a['id'],2)
    b=row('B');assert repo.insert(b) and len(repo.list('B'))==1
    assert repo.get('A',a['id'])['payload']=={'kind':'review','state':'READY_FOR_REVIEW'}

def test_new_disk_instance_reads_existing_committed_item_without_rebuild(tmp_path):
    p=tmp_path/'restart.sqlite';create_schema(p);a=row();r=SQLiteRepository(p)
    assert r.insert(a);r.mark_read('A',a['id'],1);assert r.cas('A',a['id'],1,{'kind':'review','state':'READY_FOR_REVIEW'})
    del r
    got=SQLiteRepository(p).get('A',a['id']);assert got['version']==2 and got['read_version']==1 and got['payload']['state']=='READY_FOR_REVIEW'

def test_target_is_explicitly_disabled_and_has_no_startup_schema(monkeypatch):
    from shared.beni_repository import repository
    monkeypatch.delenv('VINDEX_BENI_ENABLED',raising=False)
    class NoDB:
        def table(self,*a):raise AssertionError('disabled path touched database')
    assert repository(NoDB()) is None

def test_target_native_sdk_empty_and_single_wire_response_contract():
    import httpx
    from postgrest._sync.request_builder import SyncSelectRequestBuilder
    class NativeQuery(Query):
        def execute(self):
            rows=[r for r in self.t.rows.values() if all(r.get(k)==v for k,v in self.filters)]
            total=len(rows)
            if self.maximum is not None:rows=rows[:self.maximum]
            request=httpx.Request('GET','http://127.0.0.1/beni_projection',headers={'Prefer':'count=exact'})
            response=httpx.Response(200,json=rows,headers={'Content-Range':f'0-{max(len(rows)-1,0)}/{total}'},request=request)
            return SyncSelectRequestBuilder(SimpleNamespace(send=lambda:response)).execute()
    class NativeTransport(Transport):
        def table(self,name):assert name=='beni_projection';return NativeQuery(self)
    transport=NativeTransport();repo=SupabaseRepository(transport)
    assert repo.get('A',str(uuid.uuid4())) is None
    value=row();transport.rows[value['id']]=value
    assert repo.get('A',value['id'])==value and repo.get('B',value['id']) is None
