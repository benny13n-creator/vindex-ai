"""Actual canonical page helper; a shrinking snapshot cannot become complete."""
from types import SimpleNamespace
import pytest
from fastapi import HTTPException

class PageError(Exception):
    def __init__(self,code):self.code=code

class Client:
    def __init__(self,mode):self.mode=mode;self.calls=[]
    def table(self,name):
        client=self
        class Query:
            def __init__(self):self.filters=[];self.window=None;self.cap=None
            def select(self,*a,**kw):assert kw=={'count':'exact'};return self
            def eq(self,key,value):self.filters.append((key,value));return self
            def order(self,*a,**kw):return self
            def range(self,a,b):self.window=(a,b);return self
            def limit(self,cap):self.cap=cap;return self
            def execute(self):
                client.calls.append({'table':name,'filters':list(self.filters),'range':self.window,'limit':self.cap})
                if self.cap is not None:
                    assert self.cap==1 and self.window is None
                    return SimpleNamespace(data=[],count=0 if client.mode=='empty' else 1)
                offset,end=self.window
                if client.mode=='other':raise PageError('PGRST301')
                if client.mode=='empty' or client.mode=='shrunk' and offset:
                    raise PageError('PGRST103')
                data=[{'id':str(i),'user_id':'OWNER','predmet_id':'MATTER'} for i in range(offset,min(end+1,51))]
                return SimpleNamespace(data=data,count=51)
        return Query()

def read(kind,client):
    if kind=='core':
        from shared.matter_archive import rows
        return rows(client,'predmet_dokumenti','OWNER','MATTER','id,user_id,predmet_id')
    from shared.matter_archive_readers import bounded,COLUMNS
    table='notifications'
    inventory={table:{'columns':COLUMNS[table].split(',')}}
    return bounded(client,table,inventory,[('predmet_id','MATTER'),('user_id','OWNER')])

@pytest.mark.parametrize('kind',['core','module'])
@pytest.mark.parametrize('mode',['ordinary','shrunk','empty','other'])
def test_canonical_range_recovery_keeps_exact_counts_and_scope(kind,mode):
    client=Client(mode)
    if mode=='shrunk':
        with pytest.raises(HTTPException) as e:read(kind,client)
        assert e.value.status_code==503
        assert len(client.calls)==3 and client.calls[-1]['limit']==1
    elif mode=='other':
        with pytest.raises(PageError) as e:read(kind,client)
        assert e.value.code=='PGRST301' and len(client.calls)==1
    elif mode=='empty':
        assert read(kind,client)==[] and len(client.calls)==2
    else:
        result=read(kind,client)
        assert [r['id'] for r in result]==[str(i) for i in range(51)]
        assert len(client.calls)==2 and all(c['limit'] is None for c in client.calls)
    assert all(dict(c['filters'])=={'user_id':'OWNER','predmet_id':'MATTER'} for c in client.calls)
