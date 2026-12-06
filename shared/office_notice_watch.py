"""Cross-process activity readback. Never represents a provider sync success."""
import logging
from shared.office_notices import enabled
from shared.office_instance import OfficeDenied

logger=logging.getLogger('vindex.office_notices')


def pulse(instance):
    if not enabled():return
    try:
        observed=instance.client.rpc('beni_office_notice_watch',{'action':'pulse'}).execute().data
        other='mailbox' if instance.kind=='worker' else 'intake'
        state=observed[other]['state']
        if state not in ('recent','stale','unknown'):raise OfficeDenied('OFFICE_WATCH_RESPONSE_INVALID')
        if state!='recent':logger.warning('OFFICE_OTHER_PROCESS_UNCONFIRMED component=%s state=%s',other,state)
    except Exception as exc:
        # Missing observer must not relabel a business commit as a failed job.
        logger.warning('OFFICE_WATCH_UNAVAILABLE type=%s',type(exc).__name__)


def status(instance):
    if not enabled():raise OfficeDenied('OFFICE_NOTICES_DISABLED')
    return instance.client.rpc('beni_office_notice_watch',{'action':'status'}).execute().data
