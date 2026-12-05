"""Immutable instance binding. No office may be selected by a request or job."""
from dataclasses import dataclass,field
from uuid import UUID


class OfficeDenied(RuntimeError):pass


@dataclass(frozen=True)
class OfficeInstance:
    instance_id:str
    office_id:str
    kind:str
    client:object=field(repr=False,compare=False)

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
