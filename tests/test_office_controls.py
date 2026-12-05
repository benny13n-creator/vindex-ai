"""Control payloads cannot grant their own processor/classification rights."""
from uuid import uuid4
import pytest
from pydantic import ValidationError
from routers.office_mandates import Issue,Revoke,identity,install_routes,safe_failure
from types import SimpleNamespace
from fastapi import FastAPI


@pytest.mark.parametrize('key',['text','classification','actor_id','office_id','destinations','endpoint','operations','expires_at'])
def test_client_cannot_supply_server_policy(key):
    base={k:str(uuid4()) for k in ('source_id','matter_id','request_id')}
    with pytest.raises(ValidationError):Issue(**base,**{key:'untrusted'})


def test_reference_bound_to_office_and_user():
    a,b,source,request=map(str,(uuid4(),uuid4(),uuid4(),uuid4()))
    one=identity(SimpleNamespace(instance_id=a),{'user_id':a},source,request)
    assert one==identity(SimpleNamespace(instance_id=a),{'user_id':a},source,request)
    assert one!=identity(SimpleNamespace(instance_id=b),{'user_id':a},source,request)
    assert one!=identity(SimpleNamespace(instance_id=a),{'user_id':b},source,request)


def test_default_off_has_no_new_control_routes(monkeypatch):
    monkeypatch.delenv('VINDEX_BENI_OFFICE_ENABLED',raising=False)
    app=FastAPI();install_routes(app)
    assert not any('/beni/office/' in getattr(r,'path','') for r in app.routes)


def test_repository_failure_never_logs_error_payload(caplog):
    marker='SYNTHETIC_PRIVATE_ERROR_BODY'
    error=RuntimeError(marker);error.code='sensitive '+marker
    response=safe_failure(error)
    assert response.status_code==503 and response.detail=='OFFICE_CONTROL_UNAVAILABLE'
    assert marker not in caplog.text
    assert 'type=RuntimeError code=UNAVAILABLE' in caplog.text
