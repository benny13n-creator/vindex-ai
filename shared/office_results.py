"""Fenced writes to existing intake result tables, only inside scoped work."""
import asyncio
from shared.office_execution import current_source
from shared.office_instance import OfficeDenied


class OfficeResultUnconfirmed(OfficeDenied):
    """A result write needs bounded durable reconciliation, not regeneration."""


async def write(action,payload,job_id=None):
    source=current_source()
    if source is None or (job_id is not None and job_id!=source.source_id):raise OfficeDenied('OFFICE_RESULT_CONTEXT_UNCONFIRMED')
    if getattr(source,'mailbox',False):
        from shared.office_mailbox import enabled
        if not enabled():raise OfficeDenied('OFFICE_MAILBOX_DISABLED')
    args={'source_id':source.source_id,'mandate_id':source.mandate_id,'revision':source.revision,
        'lease_revision':source.lease_revision,'destination':source.instance.resource_origin,'payload':payload}
    try:return await asyncio.to_thread(lambda:source.instance.client.rpc('beni_office_result',{'action':action,'a':args}).execute().data)
    except Exception as exc:
        if getattr(exc,'code',None):
            # A definite DB rejection is not an uncertain transport commit.
            raise OfficeDenied('OFFICE_RESULT_UNCONFIRMED') from None
        if action=='outcome':
            # One targeted read, under fresh current rights and the same lease.
            # Do not repeat a write or provider request on an unknown response.
            def readback():
                source.check('result_read',source.instance.resource_origin)
                rows=source.instance.client.table('intake_processing_outcomes').select(
                    'document_type,ocr_confidence,entity_confidence,processing_time_ms').eq('intake_job_id',source.source_id).execute().data
                return len(rows or [])==1 and rows[0]==payload
            try:
                if await asyncio.to_thread(readback):return None
            except Exception:pass
        raise OfficeResultUnconfirmed('OFFICE_RESULT_UNCONFIRMED') from None
