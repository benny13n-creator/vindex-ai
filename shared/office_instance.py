"""Immutable instance binding. No office may be selected by a request or job."""
from dataclasses import dataclass,field
from uuid import UUID
from urllib.parse import urlsplit
from contextlib import contextmanager
from contextvars import ContextVar
import os
from threading import Lock


class OfficeDenied(RuntimeError):pass

_runtime=None
_runtime_lock=Lock()
_metadata_client=ContextVar('beni_office_user_metadata_client',default=None)


def runtime_instance():
    global _runtime
    if os.environ.get('VINDEX_BENI_OFFICE_ENABLED')!='1':
        if _runtime is not None:raise OfficeDenied('OFFICE_DISABLED')
        return None
    with _runtime_lock:
        if _runtime is None:
            _runtime=configured_instance(os.environ,os.environ.get('VINDEX_BENI_OFFICE_KIND'))
    return _runtime


def scoped_client():
    instance=runtime_instance()
    return (_metadata_client.get() or instance.client) if instance else None


@contextmanager
def user_metadata_client(client):
    """Normal authenticated RLS metadata reads, never a service-role override."""
    token=_metadata_client.set(client)
    try:yield
    finally:_metadata_client.reset(token)


def configured_instance(environment,kind,client_factory=None):
    """One startup binding, off by default. Never fall back to a broad client.

    The setup operator supplies a pre-issued scoped role credential privately.
    A worker does not hold a service-role key or a JWT signing secret.
    """
    if environment.get('VINDEX_BENI_OFFICE_ENABLED')!='1':return None
    if kind not in ('control','worker'):raise OfficeDenied('OFFICE_KIND_INVALID')
    if environment.get('SUPABASE_SERVICE_KEY') or environment.get('SUPABASE_JWT_SECRET'):
        raise OfficeDenied('OFFICE_BROAD_CREDENTIAL_FORBIDDEN')
    names=['SUPABASE_URL','SUPABASE_ANON_KEY','VINDEX_BENI_OFFICE_TOKEN',
           'VINDEX_BENI_OFFICE_INSTANCE_ID','VINDEX_BENI_OFFICE_ID']
    if not all(isinstance(environment.get(k),str) and environment[k].strip() for k in names):
        raise OfficeDenied('OFFICE_CONFIGURATION_INCOMPLETE')
    target=urlsplit(environment['SUPABASE_URL'])
    if target.scheme not in ('http','https') or not target.hostname or target.username or target.password or target.query or target.fragment:
        raise OfficeDenied('OFFICE_SERVICE_URL_INVALID')
    if client_factory is None:
        from supabase import create_client,ClientOptions
        def client_factory(url,anon,token):
            return create_client(url,anon,options=ClientOptions(headers={'Authorization':'Bearer '+token},
                persist_session=False,auto_refresh_token=False,
                postgrest_client_timeout=15,storage_client_timeout=15))
    client=client_factory(environment['SUPABASE_URL'],environment['SUPABASE_ANON_KEY'],environment['VINDEX_BENI_OFFICE_TOKEN'])
    return OfficeInstance.bind(client,environment['VINDEX_BENI_OFFICE_INSTANCE_ID'],environment['VINDEX_BENI_OFFICE_ID'],kind)


@dataclass(frozen=True)
class OfficeInstance:
    instance_id:str
    office_id:str
    kind:str
    client:object=field(repr=False,compare=False)

    @property
    def resource_origin(self):
        value=str(self.client.supabase_url).rstrip('/')
        target=urlsplit(value)
        if target.scheme not in ('http','https') or not target.hostname or target.username or target.password or target.query or target.fragment:
            raise OfficeDenied('OFFICE_SERVICE_URL_INVALID')
        return value

    @classmethod
    def bind(cls,client,instance_id,office_id,kind):
        UUID(instance_id);UUID(office_id)
        value=client.rpc('beni_office_resource',{'action':'identity','a':{}}).execute().data
        if value!={'instance_id':instance_id,'office_id':office_id,'kind':kind}:raise OfficeDenied('OFFICE_BINDING_MISMATCH')
        return cls(instance_id,office_id,kind,client)

    def actor_access(self,actor_id,matter_id):
        UUID(actor_id);UUID(matter_id)
        value=self.client.rpc('beni_office_resource',{'action':'actor_access','a':{'actor_id':actor_id,'matter_id':matter_id}}).execute().data
        if value is not True:raise OfficeDenied('OFFICE_ACTOR_UNAVAILABLE')
        return True

    def authorize(self,source_id,operation,destination=None):
        UUID(source_id)
        args={'id':source_id,'operation':operation}
        if destination is not None:args['destination']=destination
        row=self.client.rpc('beni_office_resource',{'action':'authorize','a':args}).execute().data
        if not isinstance(row,dict) or row.get('instance_id')!=self.instance_id:raise OfficeDenied('OFFICE_SOURCE_UNAVAILABLE')
        return row
