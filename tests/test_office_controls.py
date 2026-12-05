"""Control payloads cannot grant their own processor/classification rights."""
from uuid import uuid4
import pytest
from pydantic import ValidationError
from routers.office_mandates import Issue,Revoke,identity,install_routes,safe_failure
from types import SimpleNamespace
from fastapi import FastAPI


@pytest.mark.parametrize('key',['text','classification','actor_id','office_id','destinations','endpoint','operations','expires_at','mime_type'])
def test_client_cannot_supply_server_policy(key):
    base={k:str(uuid4()) for k in ('source_id','matter_id','request_id')}
    with pytest.raises(ValidationError):Issue(**base,**{key:'untrusted'})


def test_reference_bound_to_office_and_user():
    a,b,source,request=map(str,(uuid4(),uuid4(),uuid4(),uuid4()))
    one=identity(SimpleNamespace(instance_id=a),{'user_id':a},source,request)
    assert one==identity(SimpleNamespace(instance_id=a),{'user_id':a},source,request)
    assert one!=identity(SimpleNamespace(instance_id=b),{'user_id':a},source,request)
    assert one!=identity(SimpleNamespace(instance_id=a),{'user_id':b},source,request)


@pytest.mark.parametrize('code',['PT409','40001'])
def test_conflict_keeps_409_without_exposing_database_message(code):
    error=RuntimeError('PRIVATE_DB_DETAIL');error.code=code
    response=safe_failure(error)
    assert response.status_code==409 and response.detail=='OFFICE_REVISION_CONFLICT'


def test_default_off_has_no_new_control_routes(monkeypatch):
    monkeypatch.delenv('VINDEX_BENI_OFFICE_ENABLED',raising=False)
    app=FastAPI();install_routes(app)
    assert not any('/beni/office/' in getattr(r,'path','') for r in app.routes)


def test_repository_failure_never_logs_error_payload(caplog,monkeypatch):
    # Full api:app imports can reconfigure existing loggers. Isolate this
    # privacy assertion from unrelated test/import order without changing
    # application logging or weakening the positive safe-log assertion.
    from routers.office_mandates import logger
    monkeypatch.setattr(logger,'disabled',False)
    monkeypatch.setattr(logger,'propagate',True)
    caplog.set_level('WARNING',logger=logger.name)
    marker='SYNTHETIC_PRIVATE_ERROR_BODY'
    error=RuntimeError(marker);error.code='sensitive '+marker
    response=safe_failure(error)
    assert response.status_code==503 and response.detail=='OFFICE_CONTROL_UNAVAILABLE'
    assert marker not in caplog.text
    assert 'type=RuntimeError code=UNAVAILABLE' in caplog.text


def test_registered_mime_is_trusted_small_server_descriptor():
    from routers.office_mandates import RegisteredSyntheticSource
    data={k:str(uuid4()) for k in ('source_id','event_id','actor_id','matter_id')}
    data.update(content_sha256='0'*64,storage_path='private/opaque',classification='SYNTHETIC')
    assert RegisteredSyntheticSource(**data).mime_type=='text/plain'
    assert RegisteredSyntheticSource(**data,mime_type='image/png').mime_type=='image/png'
    with pytest.raises(ValidationError):RegisteredSyntheticSource(**data,mime_type='text/html')


def test_active_mandate_conflict_is_explicit_and_keeps_private_error_out(caplog,monkeypatch):
    from routers.office_mandates import logger
    monkeypatch.setattr(logger,'disabled',False);monkeypatch.setattr(logger,'propagate',True)
    caplog.set_level('WARNING',logger=logger.name)
    marker='PRIVATE_SYNTHETIC_DB_DETAIL'
    error=RuntimeError(marker);error.code='23505';error.message='duplicate key violates unique constraint "beni_processing_one_active" '+marker
    response=safe_failure(error,issuing=True)
    assert response.status_code==409 and response.detail=='OFFICE_ACTIVE_MANDATE_REQUIRES_REVOKE'
    assert marker not in str(response.detail) and marker not in caplog.text
    assert 'code=23505' in caplog.text


@pytest.mark.parametrize('code,message,issuing',[
    ('23505','other_unique_constraint',True),
    ('23505','"beni_processing_one_active"',False),
    (None,'"beni_processing_one_active"',True),
    ('23505',None,True),
])
def test_unknown_or_non_issue_unique_failure_is_not_reclassified(code,message,issuing):
    error=RuntimeError('PRIVATE');error.code=code;error.message=message
    response=safe_failure(error,issuing=issuing)
    assert response.status_code==503 and response.detail=='OFFICE_CONTROL_UNAVAILABLE'
