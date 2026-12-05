"""Content-free mandate persistence through the instance-scoped existing RPC client.

This is not user authorization or a worker. The authenticated entry must prove
current actor/source rights before issuing, and the worker must recheck them.
"""
from __future__ import annotations
from datetime import datetime,timezone
from uuid import UUID
from urllib.parse import urlsplit

OPERATIONS=frozenset({'source_metadata','source_bytes','decrypt','ocr','model','embedding','vector_write','vector_read','result_write','result_read'})


def policy_metadata(value):
    if set(value)!={'operations','destinations','expires_at'}:raise ValueError('MANDATE_INVALID_POLICY')
    operations=value['operations'];destinations=value['destinations']
    if not isinstance(operations,list) or not operations or len(operations)!=len(set(operations)) or not set(operations)<=OPERATIONS:raise ValueError('MANDATE_INVALID_OPERATIONS')
    if not isinstance(destinations,dict) or set(destinations)!=set(operations):raise ValueError('MANDATE_INVALID_DESTINATIONS')
    for target in destinations.values():
        if not isinstance(target,str):raise ValueError('MANDATE_INVALID_DESTINATION')
        u=urlsplit(target)
        if u.scheme!='http' or u.hostname!='127.0.0.1' or not u.port or u.username or u.password or u.query or u.fragment:raise ValueError('MANDATE_NONLOCAL_DESTINATION')
    expiry=datetime.fromisoformat(value['expires_at'].replace('Z','+00:00'))
    if expiry.tzinfo is None or expiry<=datetime.now(timezone.utc):raise ValueError('MANDATE_EXPIRED')
    return {**value,'operations':sorted(operations)}


class OfficeMandates:
    def __init__(self,client):self.client=client
    def _call(self,action,args):return self.client.rpc('beni_office_mandate',{'action':action,'a':args}).execute().data
    def issue(self,*,id,actor_id,matter_id,source_id,purpose,classification,policy):
        for value in (id,actor_id,matter_id,source_id):UUID(value)
        if purpose!='document_preparation' or classification!='SYNTHETIC':raise ValueError('MANDATE_POLICY_UNSUPPORTED')
        return self._call('issue',{'id':id,'actor_id':actor_id,'matter_id':matter_id,'source_id':source_id,
                                  'purpose':purpose,'classification':classification,**policy_metadata(policy)})
    def status(self,id):UUID(id);return self._call('status',{'id':id})
    def revise(self,id,expected_revision,policy):return self._call('revise',{'id':str(UUID(id)),'expected_revision':expected_revision,**policy_metadata(policy)})
    def revoke(self,id,expected_revision):return self._call('revoke',{'id':str(UUID(id)),'expected_revision':expected_revision})
