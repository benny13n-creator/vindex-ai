"""Delivery protocol doubles only; DB fencing and phone proof are separate."""
from types import SimpleNamespace
from uuid import uuid4
import pytest
from shared.office_instance import OfficeDenied
from shared.office_notice_delivery import NoticeDelivery,Outcome,TransportResult,neutral_payload


def test_wire_matches_frozen_service_worker_discriminator():
    notice_id=str(uuid4())
    assert neutral_payload(notice_id)=={'kind':'beni-office-notice-v1','id':notice_id}


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.setenv('VINDEX_BENI_OFFICE_ENABLED','1')
    monkeypatch.setenv('VINDEX_BENI_OFFICE_NOTICES_ENABLED','1')
    monkeypatch.setenv('VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED','1')
    calls=[];lease={'notice_id':str(uuid4()),'generation':1};state={}
    class Ledger:
        async def claim(self):calls.append('claim');return lease
        async def begin(self,l):calls.append('begin');assert l is lease;return {'private_device':'not-logged'}
        async def complete(self,l,outcome):
            calls.append('complete');state['value']='ready' if outcome in ('not_sent','rate_limited') else outcome
            return state['value']
        async def readback(self,l):calls.append('readback');return state.get('value')
        async def quarantine(self,l):calls.append('quarantine');state['value']='unknown';return 'unknown'
    class Transport:
        async def send(self,target,payload):
            calls.append('send');assert payload==neutral_payload(lease['notice_id'])
            return TransportResult(Outcome.ACCEPTED)
    return SimpleNamespace(ledger=Ledger(),transport=Transport(),calls=calls,lease=lease,state=state)


@pytest.mark.asyncio
async def test_accepted_is_not_device_delivery(fixture):
    f=fixture
    assert await NoticeDelivery(f.ledger,f.transport).tick()=={'state':'accepted'}
    assert f.calls==['claim','begin','send','complete']


@pytest.mark.asyncio
async def test_unknown_transport_not_sent_again(fixture):
    f=fixture
    async def broken(*args):f.calls.append('send');raise TimeoutError('PRIVATE_DETAILS')
    f.transport.send=broken
    assert await NoticeDelivery(f.ledger,f.transport).tick()=={'state':'unknown'}
    assert f.calls.count('send')==1


@pytest.mark.asyncio
async def test_lost_commit_reads_back_without_second_send(fixture):
    f=fixture
    async def complete(l,outcome):f.state['value']=outcome;f.calls.append('complete');raise TimeoutError()
    f.ledger.complete=complete
    assert await NoticeDelivery(f.ledger,f.transport).tick()=={'state':'accepted'}
    assert f.calls==['claim','begin','send','complete','readback']


@pytest.mark.asyncio
async def test_failed_auth_at_begin_has_no_send(fixture):
    f=fixture
    async def denied(l):f.calls.append('begin');raise OfficeDenied('REVOKED')
    f.ledger.begin=denied
    with pytest.raises(OfficeDenied,match='BEGIN_UNCONFIRMED'):
        await NoticeDelivery(f.ledger,f.transport).tick()
    assert f.calls==['claim','begin']


@pytest.mark.asyncio
async def test_disabled_before_claim(fixture,monkeypatch):
    f=fixture;monkeypatch.setenv('VINDEX_BENI_OFFICE_NOTICES_ENABLED','0')
    with pytest.raises(OfficeDenied,match='DISABLED'):await NoticeDelivery(f.ledger,f.transport).tick()
    assert f.calls==[]


@pytest.mark.asyncio
async def test_push_disabled_before_claim(fixture,monkeypatch):
    f=fixture;monkeypatch.setenv('VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED','0')
    with pytest.raises(OfficeDenied,match='PUSH_DISABLED'):await NoticeDelivery(f.ledger,f.transport).tick()
    assert f.calls==[]


@pytest.mark.asyncio
async def test_disable_after_begin_never_sends(fixture,monkeypatch):
    f=fixture;original=f.ledger.begin
    async def begin(l):
        value=await original(l);monkeypatch.setenv('VINDEX_BENI_OFFICE_NOTICES_ENABLED','0');return value
    f.ledger.begin=begin
    assert await NoticeDelivery(f.ledger,f.transport).tick()=={'state':'ready'}
    assert 'send' not in f.calls


@pytest.mark.asyncio
async def test_no_confirmed_readback_is_not_success(fixture):
    f=fixture
    async def lost(*args):raise TimeoutError()
    f.ledger.complete=lost
    with pytest.raises(OfficeDenied,match='COMMIT_UNCONFIRMED'):
        await NoticeDelivery(f.ledger,f.transport).tick()
    assert f.calls.count('send')==1
    assert f.state['value']=='unknown' and f.calls[-1]=='quarantine'


@pytest.mark.asyncio
async def test_readback_contradicting_known_transport_is_not_success(fixture):
    f=fixture
    async def lost(*args):raise TimeoutError()
    async def contradictory(*args):return 'ready'
    f.ledger.complete=lost;f.ledger.readback=contradictory
    with pytest.raises(OfficeDenied,match='COMMIT_UNCONFIRMED'):
        await NoticeDelivery(f.ledger,f.transport).tick()
    assert f.calls.count('send')==1
    assert f.state['value']=='unknown' and f.calls[-1]=='quarantine'


@pytest.mark.parametrize('value',['https://example.invalid','../x','not-a-uuid'])
def test_payload_never_uses_arbitrary_url(value):
    with pytest.raises(ValueError):neutral_payload(value)
