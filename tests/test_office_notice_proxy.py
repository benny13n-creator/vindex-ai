from uuid import uuid4
import httpx
import pytest
from fastapi import FastAPI,HTTPException
from starlette.requests import Request
from shared import office_notice_proxy as proxy


def test_bridge_default_off(monkeypatch):
    monkeypatch.delenv('VINDEX_BENI_OFFICE_NOTICES_PROXY_ENABLED',raising=False)
    app=FastAPI();proxy.install(app)
    assert not any('notices' in r.path for r in app.routes)


@pytest.mark.asyncio
@pytest.mark.parametrize('method,status',[('GET',200),('POST',200),('POST',302)])
async def test_bridge_one_fixed_target_no_privilege_upgrade(monkeypatch,method,status):
    calls=[]
    class Client:
        def __init__(self,**kw):assert kw=={'follow_redirects':False,'timeout':15,'trust_env':False}
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def get(self,url,**kw):calls.append((url,kw));return httpx.Response(status,json={'active':True})
        post=get
    monkeypatch.setattr(proxy.httpx,'AsyncClient',Client)
    monkeypatch.setenv('VINDEX_BENI_OFFICE_READ_ORIGIN','http://127.0.0.1:54321')
    req=Request({'type':'http','headers':[(b'authorization',b'Bearer SYNTHETIC')]})
    path='/api/beni/office/notices/'+str(uuid4());body={'consent':True} if method=='POST' else None
    if status==302:
        with pytest.raises(HTTPException) as exc:await proxy.forward(req,path,body=body)
        assert exc.value.status_code==503
    else:
        reply=await proxy.forward(req,path,body=body);assert reply.status_code==200 and reply.headers['cache-control']=='no-store'
    assert len(calls)==1 and calls[0][0]=='http://127.0.0.1:54321'+path
    assert calls[0][1]['headers']=={'Authorization':'Bearer SYNTHETIC','Accept':'application/json'}
    assert ('json' in calls[0][1])==(method=='POST')
