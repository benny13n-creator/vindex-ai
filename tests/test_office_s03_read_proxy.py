from types import SimpleNamespace
from uuid import uuid4
import json
import httpx
import pytest
from fastapi import FastAPI,HTTPException
from starlette.requests import Request
from shared import office_read_proxy as proxy


@pytest.mark.parametrize('value',['','http://external.example','https://user:pass@example.com','https://example.com/path','https://example.com?token=bad','//127.0.0.1','https://example.com:bad','https://@example.com','https://example.com?','https://example.com#','https://example.com\n'])
def test_origin_rejects_nonexact_or_insecure_configuration(monkeypatch,value):
    monkeypatch.setenv('VINDEX_BENI_OFFICE_READ_ORIGIN',value)
    with pytest.raises(RuntimeError):proxy.configured_origin()


def test_bridge_is_default_off_and_has_no_write_routes(monkeypatch):
    from routers.office_mandates import install_routes
    monkeypatch.setenv('VINDEX_BENI_OFFICE_ENABLED','0');monkeypatch.delenv('VINDEX_BENI_OFFICE_READ_ORIGIN',raising=False)
    app=FastAPI();install_routes(app)
    assert not any('/api/beni/office' in r.path for r in app.routes)
    assert all(not (r.methods & {'POST','PUT','PATCH','DELETE'}) for r in proxy.router.routes)


@pytest.mark.asyncio
@pytest.mark.parametrize('status,expected',[(200,200),(404,404),(302,503)])
async def test_one_read_target_no_redirect_or_credential_upgrade(monkeypatch,status,expected):
    calls=[]
    class Client:
        def __init__(self,**kw):assert kw=={'follow_redirects':False,'timeout':15,'trust_env':False}
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def get(self,url,**kw):
            calls.append((url,kw));return httpx.Response(status,json={'results':[]})
    monkeypatch.setattr(proxy.httpx,'AsyncClient',Client)
    monkeypatch.setenv('VINDEX_BENI_OFFICE_READ_ORIGIN','http://127.0.0.1:54321')
    request=Request({'type':'http','headers':[(b'authorization',b'Bearer synthetic-unit-token')]})
    matter=uuid4()
    if expected==503:
        with pytest.raises(HTTPException) as exc:await proxy.forward(request,'/api/beni/office/sources',matter)
        assert exc.value.status_code==503
    else:
        response=await proxy.forward(request,'/api/beni/office/sources',matter)
        assert response.status_code==expected and response.headers['cache-control']=='no-store'
    assert len(calls)==1 and calls[0][0]=='http://127.0.0.1:54321/api/beni/office/sources'
    assert calls[0][1]['headers']=={'Authorization':'Bearer synthetic-unit-token','Accept':'application/json'}
    assert calls[0][1]['params']=={'matter_id':str(matter)}
