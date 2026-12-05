"""Content access for one existing protected intake source, never free text/URL."""
from dataclasses import dataclass
import os
from uuid import UUID
from shared.office_instance import OfficeInstance,OfficeDenied


@dataclass(frozen=True)
class OfficeSource:
    instance:OfficeInstance
    source_id:str
    mandate_id:str
    revision:int
    purpose:str='document_preparation'
    lease_revision:int|None=None
    mailbox:bool=False

    def __post_init__(self):
        UUID(self.source_id);UUID(self.mandate_id)
        if type(self.revision) is not int or self.revision<1:raise OfficeDenied('OFFICE_REVISION_UNCONFIRMED')
        if self.purpose!='document_preparation':raise OfficeDenied('OFFICE_PURPOSE_DENIED')
        if self.lease_revision is not None and (type(self.lease_revision) is not int or self.lease_revision<1):raise OfficeDenied('OFFICE_LEASE_UNCONFIRMED')

    def check(self,operation,destination):
        if os.environ.get('VINDEX_BENI_OFFICE_ENABLED')!='1':raise OfficeDenied('OFFICE_DISABLED')
        if self.mailbox:
            from shared.office_mailbox import enabled
            if not enabled():raise OfficeDenied('OFFICE_MAILBOX_DISABLED')
        if self.instance.kind!='worker':raise OfficeDenied('OFFICE_WORKER_REQUIRED')
        try:
            row=self.instance.client.rpc('beni_office_operation',{'a':{
                'source_id':self.source_id,'mandate_id':self.mandate_id,'revision':self.revision,
                'operation':operation,'destination':destination,**({'lease_revision':self.lease_revision} if self.lease_revision is not None else {})}}).execute().data
        except Exception:raise OfficeDenied('OFFICE_CONTENT_UNCONFIRMED') from None
        if not isinstance(row,dict) or row.get('id')!=self.source_id or row.get('instance_id')!=self.instance.instance_id or row.get('mandate_id')!=self.mandate_id or row.get('revision')!=self.revision:
            raise OfficeDenied('OFFICE_CONTENT_UNCONFIRMED')
        return row

    def metadata(self):
        return self.check('source_metadata',self.instance.resource_origin)

    def download(self):
        row=self.check('source_bytes',self.instance.resource_origin)
        return self.instance.client.storage.from_('intake-dokumenti').download(row['storage_path'])
