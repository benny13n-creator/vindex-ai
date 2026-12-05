"""Derived notification ledger; never schedules a business job or sends push.

Disabled independently of Office processing. A scoped control identity is
required; there is no global client fallback. SQL is a LAB proposal until
separately packaged/reviewed. No automatic production activation here.
"""
import os
from uuid import UUID
from shared.office_instance import OfficeDenied


def enabled():
    return (os.environ.get('VINDEX_BENI_OFFICE_ENABLED')=='1'
            and os.environ.get('VINDEX_BENI_OFFICE_NOTICES_ENABLED')=='1')


class OfficeNotices:
    def __init__(self, instance):
        self.instance=instance

    def _call(self, action, args):
        if not enabled(): raise OfficeDenied('OFFICE_NOTICES_DISABLED')
        if self.instance.kind!='control': raise OfficeDenied('OFFICE_NOTICE_CONTROL_REQUIRED')
        return self.instance.client.rpc('beni_office_notice',{'action':action,'a':args}).execute().data

    def reconcile(self, source_id):
        return self._call('reconcile',{'source_id':str(UUID(source_id))})

    def scan(self, after=None):
        """One bounded page. Caller persists or wraps the metadata-only cursor.

        Restart from null is safe because SQL owns the stable uniqueness key.
        This callable is not a deployed periodic execution trigger.
        """
        return self._call('scan',{'after':str(UUID(after)) if after else None})

    def resolve(self, notice_id, actor_id):
        return self._call('resolve',{'id':str(UUID(notice_id)),'actor_id':str(UUID(actor_id))})

    def locate(self, notice_id, actor_id):
        return self._call('locate',{'id':str(UUID(notice_id)),'actor_id':str(UUID(actor_id))})
