"""Real async lifecycle, transport/DB doubles; no provider or DB claim."""
import asyncio
import logging
from types import SimpleNamespace
import pytest
from fastapi import FastAPI
from shared.office_instance import OfficeDenied
from shared import office_notice_reconciler as runtime


@pytest.mark.asyncio
async def test_unsafe_commit_halts_sender_while_read_reconciliation_continues(monkeypatch,caplog):
    # Other legacy fixture modules globally disable logging during collection.
    # caplog restores the previous disable threshold at teardown.
    caplog.set_level(logging.WARNING, logger='vindex.office_notices')
    for name in ('VINDEX_BENI_OFFICE_ENABLED','VINDEX_BENI_OFFICE_NOTICES_ENABLED','VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED'):
        monkeypatch.setenv(name,'1')
    monkeypatch.setenv('VINDEX_BENI_OFFICE_NOTICE_SCAN_SECONDS','5')
    instance=SimpleNamespace(kind='control');counts={'scan':0,'delivery':0}
    loop=asyncio.get_running_loop();second_scan=asyncio.Event()
    class Reconciler:
        def __init__(self,inst):assert inst is instance
        def tick(self):
            counts['scan']+=1
            if counts['scan']>=2:loop.call_soon_threadsafe(second_scan.set)
            return 0
    class Delivery:
        def __init__(self,*args):pass
        async def tick(self):counts['delivery']+=1;raise OfficeDenied('OFFICE_NOTICE_COMMIT_UNCONFIRMED')
    monkeypatch.setattr(runtime,'runtime_instance',lambda:instance)
    monkeypatch.setattr(runtime,'NoticeReconciler',Reconciler)
    monkeypatch.setattr('shared.office_notice_delivery.NoticeDelivery',Delivery)
    monkeypatch.setattr('shared.office_notice_push.configured_transport',lambda:object())
    app=FastAPI();runtime.install_lifecycle(app)
    try:
        for start in app.router.on_startup:await start()
        await asyncio.wait_for(second_scan.wait(),8)
        assert counts['scan']>=2 and counts['delivery']==1
        assert 'OFFICE_NOTICE_DELIVERY_HALTED' in caplog.text
    finally:
        for stop in app.router.on_shutdown:await stop()
