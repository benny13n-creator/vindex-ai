"""Content-free delivery protocol with an injected, explicitly scoped transport.

No default transport, endpoint selection, global client or paid provider.
DB ownership/lease operations are supplied by the separately qualified ledger.
An accepted/unknown transport outcome is never automatically sent again.
"""
from dataclasses import dataclass
import asyncio
import os
from enum import Enum
from uuid import UUID
from shared.office_instance import OfficeDenied
from shared.office_notices import enabled


class Outcome(str,Enum):
    ACCEPTED='accepted'
    GONE='gone'
    RATE_LIMITED='rate_limited'
    NOT_SENT='not_sent'
    UNKNOWN='unknown'


@dataclass(frozen=True)
class TransportResult:
    outcome:Outcome


def neutral_payload(notice_id):
    # Canonicalize only UUID references. No document text, URL or title.
    return {'kind':'beni-office-notice-v1','id':str(UUID(notice_id))}


class NoticeDelivery:
    def __init__(self,ledger,transport):
        if transport is None:raise OfficeDenied('OFFICE_NOTICE_TRANSPORT_UNCONFIRMED')
        self.ledger=ledger
        self.transport=transport

    async def tick(self):
        if not enabled():raise OfficeDenied('OFFICE_NOTICES_DISABLED')
        if os.environ.get('VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED')!='1':raise OfficeDenied('OFFICE_PUSH_DISABLED')
        lease=await self.ledger.claim()
        if lease is None:return {'state':'idle'}
        # begin must recheck current rights/device and durably mark IN_FLIGHT
        # under a live generation before exposing a subscription to transport.
        # A crash after it is ambiguous, even before physical network send.
        try:
            payload=neutral_payload(lease['notice_id'])
            target=await self.ledger.begin(lease)
        except Exception:
            # No transport call; leave durable claim for bounded reconciliation.
            raise OfficeDenied('OFFICE_NOTICE_BEGIN_UNCONFIRMED') from None
        if target is None:return {'state':'blocked'}
        if not enabled() or os.environ.get('VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED')!='1':
            result=TransportResult(Outcome.NOT_SENT)
        else:
            try:
                result=await self.transport.send(target,payload)
                if not isinstance(result,TransportResult) or not isinstance(result.outcome,Outcome):
                    result=TransportResult(Outcome.UNKNOWN)
            except Exception:
                result=TransportResult(Outcome.UNKNOWN)
        # This exception concerns internal commit acknowledgement, not provider
        # uncertainty. Read back this same lease; never call transport again.
        try:state=await self.ledger.complete(lease,result.outcome.value)
        except Exception:
            try:state=await self.ledger.readback(lease)
            except Exception:raise OfficeDenied('OFFICE_NOTICE_COMMIT_UNCONFIRMED') from None
        expected={'accepted':{'accepted','unknown'},'gone':{'gone','unknown'},'unknown':{'unknown'},
                  'rate_limited':{'ready','failed','unknown'},'not_sent':{'ready','failed','unknown'}}
        if not isinstance(state,str) or state not in expected[result.outcome.value]:
            try:await self.ledger.quarantine(lease)
            except Exception:pass  # Caller halts delivery until reconciliation.
            raise OfficeDenied('OFFICE_NOTICE_COMMIT_UNCONFIRMED')
        return {'state':state}


class OfficeNoticeDeliveries:
    """Scoped SQL adapter. No broad key or process-local execution lock."""
    def __init__(self,instance):self.instance=instance

    async def call(self,action,args):
        if self.instance.kind!='control':raise OfficeDenied('OFFICE_NOTICE_CONTROL_REQUIRED')
        # Disabling stops enrollment/planning/claim/begin immediately. A known
        # in-flight outcome may still be recorded/read back without new send.
        if not enabled() and action not in ('complete','readback','quarantine'):
            raise OfficeDenied('OFFICE_NOTICES_DISABLED')
        if action in ('plan','claim','begin') and os.environ.get('VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED')!='1':
            raise OfficeDenied('OFFICE_PUSH_DISABLED')
        return await asyncio.to_thread(lambda:self.instance.client.rpc('beni_office_notice_delivery',{
            'action':action,'a':args}).execute().data)

    async def claim(self):
        await self.call('plan',{})
        return await self.call('claim',{})

    @staticmethod
    def key(lease):return {'id':str(UUID(lease['id'])),'generation':int(lease['generation'])}
    async def begin(self,lease):return await self.call('begin',self.key(lease))
    async def complete(self,lease,outcome):return await self.call('complete',{**self.key(lease),'outcome':outcome})
    async def readback(self,lease):return await self.call('readback',self.key(lease))
    async def quarantine(self,lease):return await self.call('quarantine',self.key(lease))
