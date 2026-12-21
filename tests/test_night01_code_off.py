"""CODE_OFF must work without any Night01 additive schema; Auth is a unit double."""
from unittest.mock import MagicMock,patch
import pytest
from fastapi import FastAPI,HTTPException
from httpx import AsyncClient,ASGITransport

def test_off_catalog_and_legacy_taxonomy(monkeypatch):
    monkeypatch.delenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED',raising=False)
    from shared.case_taxonomy import options,validate
    assert options().get('enabled') is False and options()['procedures']==[]
    assert validate({'oblast':'legacy'})=={'oblast':'legacy'}
    with pytest.raises(HTTPException) as e:validate({'postupak':'parnica'})
    assert e.value.status_code==404

@pytest.mark.asyncio
@pytest.mark.parametrize('method,path,body',[('GET','/draft',None),('GET','/jobs/00000000-0000-4000-8000-000000000111/fields',None),('POST','/draft',{'expected':0,'content':{'fields':{},'jobs':[]}}),('POST','/jobs/00000000-0000-4000-8000-000000000111/fields',{'expected':{},'confirmed':[{'value':'SYNTHETIC'}]})])
async def test_off_new_read_does_not_touch_missing_schema(monkeypatch,method,path,body):
    monkeypatch.delenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED',raising=False)
    from routers.smart_intake import router,get_current_user
    app=FastAPI();app.include_router(router)
    app.dependency_overrides[get_current_user]=lambda:{'user_id':'00000000-0000-4000-8000-000000000001'}
    db=MagicMock()
    with patch('routers.smart_intake._get_supa',return_value=db) as factory:
        async with AsyncClient(transport=ASGITransport(app=app),base_url='http://127.0.0.1') as c:
            r=await c.request(method,'/api/smart-intake'+path,json=body)
    assert r.status_code==404
    factory.assert_not_called();db.rpc.assert_not_called();db.table.assert_not_called()
