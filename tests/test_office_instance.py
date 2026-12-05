"""Startup cannot promote an unbound/broad identity into the protected path."""
from types import SimpleNamespace
from uuid import uuid4
import pytest
from shared.office_instance import configured_instance,OfficeDenied


def test_default_off_never_constructs_client():
    assert configured_instance({},'worker',lambda *a:pytest.fail('constructed')) is None


@pytest.fixture
def settings():
    return {'VINDEX_BENI_OFFICE_ENABLED':'1','SUPABASE_URL':'http://127.0.0.1:54321',
            'SUPABASE_ANON_KEY':'synthetic-anon','VINDEX_BENI_OFFICE_TOKEN':'synthetic-scope',
            'VINDEX_BENI_OFFICE_INSTANCE_ID':str(uuid4()),'VINDEX_BENI_OFFICE_ID':str(uuid4())}


@pytest.mark.parametrize('name',['SUPABASE_SERVICE_KEY','SUPABASE_JWT_SECRET'])
def test_broad_credential_rejected_before_connection(settings,name):
    settings[name]='synthetic-forbidden'
    with pytest.raises(OfficeDenied,match='BROAD_CREDENTIAL'):
        configured_instance(settings,'worker',lambda *a:pytest.fail('constructed'))


@pytest.mark.parametrize('name',['SUPABASE_ANON_KEY','VINDEX_BENI_OFFICE_TOKEN','VINDEX_BENI_OFFICE_INSTANCE_ID','VINDEX_BENI_OFFICE_ID'])
def test_missing_scope_never_becomes_solo(settings,name):
    del settings[name]
    with pytest.raises(OfficeDenied,match='INCOMPLETE'):
        configured_instance(settings,'worker',lambda *a:pytest.fail('constructed'))


@pytest.mark.parametrize('different',['instance_id','office_id','kind'])
def test_service_identity_must_match_startup_binding(settings,different):
    value={'instance_id':settings['VINDEX_BENI_OFFICE_INSTANCE_ID'],'office_id':settings['VINDEX_BENI_OFFICE_ID'],'kind':'worker'}
    value[different]='control' if different=='kind' else str(uuid4())
    class Client:
        def rpc(self,name,args):
            assert name=='beni_office_resource' and args=={'action':'identity','a':{}}
            return SimpleNamespace(execute=lambda:SimpleNamespace(data=value))
    with pytest.raises(OfficeDenied,match='BINDING_MISMATCH'):configured_instance(settings,'worker',lambda *a:Client())


def test_service_failure_is_not_identity(settings):
    def unavailable(*args):raise ConnectionError('synthetic outage')
    with pytest.raises(ConnectionError):configured_instance(settings,'worker',unavailable)


def test_scoped_transport_timeouts_fit_shutdown_budget(settings,monkeypatch):
    import supabase
    seen={}
    class Client:
        def rpc(self,name,args):
            value={'instance_id':settings['VINDEX_BENI_OFFICE_INSTANCE_ID'],'office_id':settings['VINDEX_BENI_OFFICE_ID'],'kind':'worker'}
            return SimpleNamespace(execute=lambda:SimpleNamespace(data=value))
    def create(url,anon,options):seen['options']=options;return Client()
    monkeypatch.setattr(supabase,'create_client',create)
    assert configured_instance(settings,'worker').kind=='worker'
    assert seen['options'].postgrest_client_timeout==15
    assert seen['options'].storage_client_timeout==15
    assert seen['options'].auto_refresh_token is False and seen['options'].persist_session is False
