"""Fenced writes to existing intake result tables, only inside scoped work."""
import asyncio
from shared.office_execution import current_source
from shared.office_instance import OfficeDenied


async def write(action,payload,job_id=None):
    source=current_source()
    if source is None or (job_id is not None and job_id!=source.source_id):raise OfficeDenied('OFFICE_RESULT_CONTEXT_UNCONFIRMED')
    args={'source_id':source.source_id,'mandate_id':source.mandate_id,'revision':source.revision,
        'lease_revision':source.lease_revision,'destination':source.instance.resource_origin,'payload':payload}
    try:return await asyncio.to_thread(lambda:source.instance.client.rpc('beni_office_result',{'action':action,'a':args}).execute().data)
    except Exception:raise OfficeDenied('OFFICE_RESULT_UNCONFIRMED') from None
