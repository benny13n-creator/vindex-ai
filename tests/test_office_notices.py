"""Python/HTTP boundary tests. Auth double here is not real Auth acceptance."""
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from shared.office_instance import OfficeDenied
from shared.office_notices import OfficeNotices
from routers import office_notices as route


def valid_enrollment():
    import base64
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
    public=ec.derive_private_key(1,ec.SECP256R1()).public_key().public_bytes(Encoding.X962,PublicFormat.UncompressedPoint)
    return {'matter_id':str(uuid4()),'request_id':str(uuid4()),'consent':True,'subscription':{
        'endpoint':'https://web.push.apple.com/SYNTHETIC','p256dh':base64.urlsafe_b64encode(public).decode().rstrip('='),
        'auth':base64.urlsafe_b64encode(b'0123456789abcdef').decode().rstrip('=')}}


@pytest.mark.parametrize('field,value',[('actor_id','forged'),('office_id','forged'),('expires_at','2099-01-01'),('consent',False)])
def test_enrollment_cannot_choose_authority_or_expiry(field,value):
    from pydantic import ValidationError
    body=valid_enrollment();body[field]=value
    with pytest.raises(ValidationError):route.DeviceEnrollment(**body)


@pytest.mark.parametrize('field,value',[('endpoint','http://127.0.0.1/private'),('p256dh','invalid'),('auth','invalid')])
def test_enrollment_rejects_unqualified_device_material(field,value):
    from pydantic import ValidationError
    body=valid_enrollment();body['subscription'][field]=value
    with pytest.raises(ValidationError):route.DeviceEnrollment(**body)


def test_enrollment_binds_current_actor_not_request(monkeypatch):
    for name in ('VINDEX_BENI_OFFICE_ENABLED','VINDEX_BENI_OFFICE_NOTICES_ENABLED','VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED'):monkeypatch.setenv(name,'1')
    actor=str(uuid4());body=valid_enrollment();calls=[];instance=SimpleNamespace()
    monkeypatch.setattr(route,'controller',lambda:instance)
    async def allowed(request,user,inst,matter):
        calls.append('auth_and_permission');assert str(matter)==body['matter_id'] and user['user_id']==actor
    monkeypatch.setattr(route,'actor_context',allowed)
    class Ledger:
        def __init__(self,inst):assert inst is instance
        async def call(self,action,args):
            calls.append(action);assert args['actor_id']==actor and args['request_id']==body['request_id']
            assert 'consent' not in args
            return {'id':str(uuid4()),'revision':1,'active':True,'expires_at':args['expires_at']}
    monkeypatch.setattr('shared.office_notice_delivery.OfficeNoticeDeliveries',Ledger)
    app=FastAPI();route.install(app);app.dependency_overrides[route.get_current_user]=lambda:{'user_id':actor}
    response=TestClient(app,client=('192.0.2.45',50000)).post('/api/beni/office/notices/devices',json=body)
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    assert calls==['auth_and_permission','subscribe']


def test_disabled_before_transport(monkeypatch):
    monkeypatch.delenv('VINDEX_BENI_OFFICE_NOTICES_ENABLED',raising=False)
    client=SimpleNamespace(rpc=lambda *a,**kw:pytest.fail('disabled transport called'))
    with pytest.raises(OfficeDenied,match='DISABLED'):
        OfficeNotices(SimpleNamespace(kind='control',client=client)).scan()
    app=FastAPI();route.install(app)
    assert not any('notices' in r.path for r in app.routes)


def test_worker_cannot_use_control_transport(monkeypatch):
    monkeypatch.setenv('VINDEX_BENI_OFFICE_ENABLED','1')
    monkeypatch.setenv('VINDEX_BENI_OFFICE_NOTICES_ENABLED','1')
    with pytest.raises(OfficeDenied,match='CONTROL_REQUIRED'):
        OfficeNotices(SimpleNamespace(kind='worker')).scan()


@pytest.mark.parametrize('invalid',['https://example.invalid','not-a-uuid','../secret'])
def test_reference_is_not_url(invalid):
    with pytest.raises(ValueError): OfficeNotices(None).resolve(invalid,str(uuid4()))


@pytest.mark.parametrize('scenario',['ok','expired','missing','revoked_between_reads','permission_denied'])
def test_resolver_boundaries(monkeypatch,scenario):
    monkeypatch.setenv('VINDEX_BENI_OFFICE_ENABLED','1')
    monkeypatch.setenv('VINDEX_BENI_OFFICE_NOTICES_ENABLED','1')
    actor,matter,notice=map(str,(uuid4(),uuid4(),uuid4()))
    calls=[]
    def verify(token):
        calls.append('auth');assert token=='TEST_ONLY_NOT_A_JWT'
        return SimpleNamespace(user=None if scenario=='expired' else SimpleNamespace(id=actor))
    instance=SimpleNamespace(client=SimpleNamespace(auth=SimpleNamespace(get_user=verify)))
    monkeypatch.setattr(route,'controller',lambda:instance)
    monkeypatch.setattr(route,'watch_status',lambda inst:{'intake':{'state':'unknown'},'mailbox':{'state':'unknown'}})
    async def delivery_status(*args):return {'deliveries':[]}
    monkeypatch.setattr(route,'delivery_status',delivery_status)
    class Ledger:
        def __init__(self,inst): assert inst is instance
        def locate(self,n,a):
            calls.append('locate');assert (n,a)==(notice,actor)
            return None if scenario=='missing' else {'matter_id':matter}
        def resolve(self,n,a):
            calls.append('resolve')
            return None if scenario=='revoked_between_reads' else {'id':notice,'result':{'source_id':str(uuid4())}}
    monkeypatch.setattr(route,'OfficeNotices',Ledger)
    async def permission(*args):
        calls.append('permission')
        if scenario=='permission_denied': raise route.HTTPException(404,'OFFICE_SOURCE_UNAVAILABLE')
    monkeypatch.setattr(route,'actor_context',permission)
    app=FastAPI();route.install(app)
    app.dependency_overrides[route.get_current_user]=lambda:{'user_id':actor}
    response=TestClient(app).get('/api/beni/office/notices/'+notice,headers={'Authorization':'Bearer TEST_ONLY_NOT_A_JWT'})
    assert response.status_code==({'ok':200,'expired':401}.get(scenario,404))
    assert response.headers['cache-control']=='no-store'
    assert response.headers['referrer-policy']=='no-referrer'
    if scenario=='expired': assert calls==['auth']
    elif scenario=='missing': assert calls==['auth','locate']
    elif scenario=='permission_denied': assert calls==['auth','locate','permission']
    else: assert calls==['auth','locate','permission','resolve']
