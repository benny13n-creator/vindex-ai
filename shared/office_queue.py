"""Scoped operations on existing intake_jobs. One execution owner, no memory queue."""
import os
from shared.office_instance import OfficeDenied


class OfficeQueue:
    def __init__(self,instance,lease_seconds=None):
        self.instance=instance
        self.lease_seconds=int(lease_seconds if lease_seconds is not None else os.environ.get('VINDEX_BENI_OFFICE_LEASE_SECONDS','300'))
        if not 1<=self.lease_seconds<=300:raise OfficeDenied('OFFICE_LEASE_INVALID')

    def _call(self,action,args):
        if os.environ.get('VINDEX_BENI_OFFICE_ENABLED')!='1':raise OfficeDenied('OFFICE_DISABLED')
        return self.instance.client.rpc('beni_office_queue',{'action':action,'a':args}).execute().data

    def receive(self,metadata):
        if os.environ.get('VINDEX_BENI_OFFICE_ENABLED')!='1':raise OfficeDenied('OFFICE_DISABLED')
        return self.instance.client.rpc('beni_office_receive',{'a':metadata}).execute().data

    def admit(self,source_id,mandate_id,revision,actor_id):
        return self._call('admit',{'source_id':source_id,'mandate_id':mandate_id,'revision':revision,'actor_id':actor_id})

    def claim(self):
        args={'lease_seconds':self.lease_seconds}
        from shared.office_mailbox import enabled
        if enabled():args['mailbox_enabled']=True
        return self._call('claim',args)
    def reap(self):
        from shared.office_mailbox import enabled
        return self._call('reap',{'mailbox_enabled':True} if enabled() else {})
    def finish(self,lease,needs_review):
        return self._call('finish',{'source_id':lease['source_id'],'lease_revision':lease['lease_revision'],
                                   'state':'awaiting_review' if needs_review else 'completed'})
    def fail(self,lease,code,retry=False):
        return self._call('fail',{'source_id':lease['source_id'],'lease_revision':lease['lease_revision'],'code':code,'retry':retry})
