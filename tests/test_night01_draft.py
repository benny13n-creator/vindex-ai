from unittest.mock import MagicMock,patch
from types import SimpleNamespace
import pytest

@pytest.mark.asyncio
async def test_normal_draft_route_auth_actor_and_no_matter_writer():
    from fastapi import FastAPI
    from httpx import AsyncClient,ASGITransport
    from routers.smart_intake import router,get_current_user
    app=FastAPI();app.include_router(router)
    app.dependency_overrides[get_current_user]=lambda:{"user_id":"00000000-0000-4000-8000-000000000001"}
    s=MagicMock();s.rpc.return_value.execute.return_value=SimpleNamespace(data={"ok":True,"version":1,"saved":{"fields":{"nov-naziv":"SYNTHETIC"},"jobs":[]}})
    with patch('routers.smart_intake._get_supa',return_value=s):
        async with AsyncClient(transport=ASGITransport(app=app),base_url='http://127.0.0.1') as c:
            r=await c.post('/api/smart-intake/draft',json={"expected":0,"content":{"fields":{"nov-naziv":"SYNTHETIC"},"jobs":[]},"actor":"wrong"})
            assert r.status_code==200
            assert s.rpc.call_args.args[1]['p_actor']=='00000000-0000-4000-8000-000000000001'
            s.table.assert_not_called()
            r=await c.post('/api/smart-intake/draft',json={"expected":1,"content":{"fields":{"token":"secret"},"jobs":[]}})
            assert r.status_code==422


import pytest as _night_pytest
@_night_pytest.fixture(autouse=True)
def _night01_feature_on(monkeypatch):
    monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
