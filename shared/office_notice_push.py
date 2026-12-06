"""One optional Apple Web Push transport for the declared iPhone PWA canary.

Existing pywebpush/VAPID dependencies only. No alternate host, redirect,
session proxy, subscription discovery, public test route or fallback.
"""
import asyncio
import base64
import json
import os
from urllib.parse import urlsplit
import requests
from shared.office_instance import OfficeDenied
from shared.office_notices import enabled
from shared.office_notice_delivery import Outcome,TransportResult


def apple_endpoint(value):
    if not isinstance(value,str) or not value or any(c.isspace() for c in value):return False
    try:u=urlsplit(value)
    except ValueError:return False
    return (u.scheme=='https' and u.netloc=='web.push.apple.com' and u.hostname=='web.push.apple.com'
            and bool(u.path.strip('/')) and not u.username and not u.password
            and not u.query and not u.fragment and '?' not in value and '#' not in value)


class NoRedirectSession(requests.Session):
    def __init__(self):super().__init__();self.trust_env=False
    def post(self,url,*args,**kwargs):
        if not apple_endpoint(url):raise OfficeDenied('OFFICE_PUSH_TARGET_DENIED')
        kwargs['allow_redirects']=False
        return super().post(url,*args,**kwargs)


class AppleNoticePush:
    def __init__(self,private_pem,contact,*,send=None):
        if not private_pem or not isinstance(contact,str) or not contact.startswith('mailto:') or any(c.isspace() for c in contact):
            raise OfficeDenied('OFFICE_PUSH_CONFIGURATION_UNCONFIRMED')
        self._private_pem=private_pem;self._contact=contact
        if send is None:
            from pywebpush import webpush
            send=webpush
        self._send=send

    async def send(self,target,payload):
        if not enabled() or os.environ.get('VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED')!='1':
            return TransportResult(Outcome.NOT_SENT)
        if not isinstance(target,dict) or not apple_endpoint(target.get('endpoint')):
            return TransportResult(Outcome.NOT_SENT)
        # Reconstruct the only allowed payload, never forward arbitrary fields.
        from shared.office_notice_delivery import neutral_payload
        try:
            safe=neutral_payload(payload['id'])
            if payload!=safe:return TransportResult(Outcome.NOT_SENT)
        except (KeyError,TypeError,ValueError):return TransportResult(Outcome.NOT_SENT)
        def execute():
            with NoRedirectSession() as session:
                return self._send(subscription_info=target,data=json.dumps(safe),vapid_private_key=self._private_pem,
                    vapid_claims={'sub':self._contact},timeout=10,ttl=300,verbose=False,requests_session=session)
        try:
            response=await asyncio.to_thread(execute)
            status=response.status_code
        except Exception as exc:
            # Inspect only a status, never response body, endpoint or exception.
            status=getattr(getattr(exc,'response',None),'status_code',None)
        outcome=Outcome.ACCEPTED if status in (200,201,202) else Outcome.GONE if status in (404,410) else Outcome.RATE_LIMITED if status==429 else Outcome.UNKNOWN
        return TransportResult(outcome)


def configured_transport():
    if not enabled() or os.environ.get('VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED')!='1':
        raise OfficeDenied('OFFICE_PUSH_DISABLED')
    from routers.push import _vapid_pem_from_der_b64
    try:
        pem=_vapid_pem_from_der_b64(os.environ.get('VAPID_PRIVATE_KEY',''))
        from cryptography.hazmat.primitives.serialization import load_pem_private_key,Encoding,PublicFormat
        from cryptography.hazmat.primitives.asymmetric import ec
        key=load_pem_private_key(pem.encode(),None)
        if not isinstance(key,ec.EllipticCurvePrivateKey) or not isinstance(key.curve,ec.SECP256R1):raise ValueError('VAPID_CURVE')
        public=os.environ['VAPID_PUBLIC_KEY']
        raw=base64.urlsafe_b64decode(public+'='*((-len(public))%4))
        if raw!=key.public_key().public_bytes(Encoding.X962,PublicFormat.UncompressedPoint):raise ValueError('VAPID_PAIR')
        return AppleNoticePush(pem,'mailto:'+os.environ['VAPID_CLAIMS_EMAIL'])
    except Exception:raise OfficeDenied('OFFICE_PUSH_CONFIGURATION_UNCONFIRMED') from None
