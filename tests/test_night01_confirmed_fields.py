"""Synthetic field confirmation, deliberately separate from OCR quality."""
from unittest.mock import MagicMock, patch
from types import SimpleNamespace

import pytest


@pytest.mark.asyncio
async def test_explicit_review_mode_never_creates_matter_from_unreviewed_number():
    from routers.smart_intake import FinalizeReq, _create_new_predmet_from_value_map
    supa = MagicMock()
    supa.table.return_value.insert.return_value.execute.return_value.data = [{"id": "case-a"}]
    with patch("routers.smart_intake._get_supa", return_value=supa):
        await _create_new_predmet_from_value_map(
            "actor-a", FinalizeReq(reviewed_fields_only=True),
            {"case_number": "P 999/26", "plaintiff": "WRONG", "defendant": "WRONG"},
            "dokument", {"id": "job-a", "original_filename": "synthetic.pdf"}, "P 999/26")
    row = supa.table.return_value.insert.call_args.args[0]
    assert row["broj_predmeta"] is None
    assert row["naziv"] == "synthetic"
    assert "WRONG" not in row["opis"]


@pytest.mark.asyncio
async def test_api_actor_comes_from_session_and_payload_cannot_replace_it():
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from routers.smart_intake import router, get_current_user
    a="00000000-0000-4000-8000-000000000001"; j="00000000-0000-4000-8000-000000000002"
    app=FastAPI(); app.include_router(router)
    app.dependency_overrides[get_current_user]=lambda:{"user_id":a}
    supa=MagicMock(); supa.rpc.return_value.execute.return_value=SimpleNamespace(data={'ok':True,'decision_id':'decision'})
    with patch('routers.smart_intake._get_supa',return_value=supa):
        async with AsyncClient(transport=ASGITransport(app=app),base_url='http://127.0.0.1') as c:
            r=await c.post('/api/smart-intake/jobs/'+j+'/fields',json={
                'actor':'IMPOSTOR','expected':{},'confirmed':[{'id':'entity','raw':'P 123/26'}]})
    assert r.status_code==200
    assert supa.rpc.call_args.args[1]['p_actor']==a


@pytest.mark.asyncio
@pytest.mark.parametrize('code,status',[('P0002',404),('22023',422),('PT422',422),('40001',409),('UNKNOWN',503)])
async def test_safe_errors(code,status):
    from fastapi import HTTPException
    from shared.intake_field_review import field_review
    class Failure(Exception):pass
    exc=Failure('SENSITIVE SQL BODY');exc.code=code
    supa=MagicMock();supa.rpc.return_value.execute.side_effect=exc
    with pytest.raises(HTTPException) as failure:
        await field_review(supa,'00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000002')
    assert failure.value.status_code==status and 'SENSITIVE' not in failure.value.detail


import pytest as _night_pytest
@_night_pytest.fixture(autouse=True)
def _night01_feature_on(monkeypatch):
    monkeypatch.setenv('VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED','1')
