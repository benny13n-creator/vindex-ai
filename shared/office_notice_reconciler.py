"""Bounded derived-ledger recovery in the scoped control process.

No business worker, model, broad DB client or in-memory event bus.
The independent intake watchdog is a separate S05 gate, not this loop.
"""
import asyncio
import logging
import os
from shared.office_instance import OfficeDenied, runtime_instance
from shared.office_notices import OfficeNotices, enabled

logger=logging.getLogger('vindex.office_notices')


class NoticeReconciler:
    def __init__(self,instance):
        if instance.kind!='control': raise OfficeDenied('OFFICE_NOTICE_CONTROL_REQUIRED')
        self.ledger=OfficeNotices(instance)
        self.cursor=None

    def tick(self):
        page=self.ledger.scan(self.cursor)
        if not isinstance(page,dict) or set(page)!={'notices','next'} or not isinstance(page['notices'],list):
            raise OfficeDenied('OFFICE_NOTICE_SCAN_UNCONFIRMED')
        self.cursor=page['next']
        return len(page['notices'])


def install_lifecycle(app):
    task=None
    stop=asyncio.Event()

    @app.on_event('startup')
    async def start():
        nonlocal task
        if not enabled() or task is not None: return
        instance=runtime_instance()
        reconciler=NoticeReconciler(instance)
        sender=None
        if os.environ.get('VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED')=='1':
            from shared.office_notice_delivery import NoticeDelivery,OfficeNoticeDeliveries
            from shared.office_notice_push import configured_transport
            sender=NoticeDelivery(OfficeNoticeDeliveries(instance),configured_transport())
        # Proposed polling parameter, not a production SLA. Defaults to the
        # existing 30-second refresh cadence; one page is bounded to 50 sources.
        interval=int(os.environ.get('VINDEX_BENI_OFFICE_NOTICE_SCAN_SECONDS','30'))
        if not 5<=interval<=300: raise OfficeDenied('OFFICE_NOTICE_INTERVAL_INVALID')
        stop.clear()
        async def run():
            delivery_halted=False
            while not stop.is_set() and enabled():
                try:
                    count=await asyncio.to_thread(reconciler.tick)
                    logger.info('OFFICE_NOTICE_SCAN_OK count=%d',count)
                    if sender is not None and not delivery_halted and enabled() and os.environ.get('VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED')=='1' and not stop.is_set():
                        outcome=await sender.tick()
                        logger.info('OFFICE_NOTICE_DELIVERY state=%s',outcome['state'])
                except Exception as exc:
                    logger.warning('OFFICE_NOTICE_SCAN_FAILED type=%s',type(exc).__name__)
                    if isinstance(exc,OfficeDenied) and str(exc)=='OFFICE_NOTICE_COMMIT_UNCONFIRMED':
                        delivery_halted=True
                        logger.warning('OFFICE_NOTICE_DELIVERY_HALTED')
                try: await asyncio.wait_for(stop.wait(),timeout=interval)
                except asyncio.TimeoutError: pass
        task=asyncio.create_task(run())

    @app.on_event('shutdown')
    async def shutdown():
        nonlocal task
        if task is None:return
        stop.set()
        try:await asyncio.wait_for(task,timeout=20)
        except asyncio.TimeoutError:logger.warning('OFFICE_NOTICE_SCAN_DRAIN_UNCONFIRMED')
        task=None
