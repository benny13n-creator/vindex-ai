"""Control-flow checks, separate from real PG/role/Storage qualification."""
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock
import pytest
from shared.intake_worker import IntakeWorker
from shared.office_instance import OfficeDenied


@pytest.mark.asyncio
async def test_scoped_control_never_starts_legacy_queue(monkeypatch):
    monkeypatch.setattr('shared.office_instance.runtime_instance',lambda:SimpleNamespace(kind='control'))
    old=AsyncMock(side_effect=AssertionError('Global queue called'))
    monkeypatch.setattr('shared.intake_queue.claim_next_job',old)
    assert await IntakeWorker()._tick() is False
    old.assert_not_called()


@pytest.mark.asyncio
async def test_missing_runtime_binding_never_falls_back(monkeypatch):
    def unavailable():raise OfficeDenied('OFFICE_BINDING_MISMATCH')
    monkeypatch.setattr('shared.office_instance.runtime_instance',unavailable)
    old=AsyncMock(side_effect=AssertionError('Global queue called'))
    monkeypatch.setattr('shared.intake_queue.claim_next_job',old)
    with pytest.raises(OfficeDenied):await IntakeWorker()._tick()
    old.assert_not_called()


@pytest.mark.asyncio
async def test_protected_payload_without_scope_stops_before_result_read(monkeypatch):
    old=AsyncMock(side_effect=AssertionError('Unscoped result read'))
    monkeypatch.setattr('shared.intake_segments.get_segments_for_job',old)
    with pytest.raises(OfficeDenied,match='OFFICE_EXECUTION_UNCONFIRMED'):
        await IntakeWorker()._process({'id':'untrusted','storage_path':'beni-office/missing/object'})
    old.assert_not_called()

@pytest.mark.asyncio
async def test_office_disabled_error_never_logs_content_or_uses_legacy(monkeypatch,caplog):
    import logging
    monkeypatch.setenv('VINDEX_BENI_OFFICE_ENABLED','1')
    worker=IntakeWorker(poll_interval_s=.01)
    monkeypatch.setenv('VINDEX_BENI_OFFICE_ENABLED','0')
    async def denied():
        worker._shutdown.set()
        raise OfficeDenied('PRIVATE_EXCEPTION_CONTENT')
    monkeypatch.setattr(worker,'_tick',denied)
    with caplog.at_level(logging.INFO):await worker._run()
    assert 'OFFICE_TICK_BLOCKED type=OfficeDenied' in caplog.text
    assert 'PRIVATE_EXCEPTION_CONTENT' not in caplog.text
    assert 'neočekivana' not in caplog.text


@pytest.mark.asyncio
async def test_office_success_tick_has_content_free_positive_evidence(monkeypatch,caplog):
    import logging
    monkeypatch.setenv('VINDEX_BENI_OFFICE_ENABLED','1')
    worker=IntakeWorker()
    async def idle():worker._shutdown.set();return False
    monkeypatch.setattr(worker,'_tick',idle)
    with caplog.at_level(logging.INFO,logger='vindex.office_runtime'):await worker._run()
    assert 'OFFICE_TICK_OK ticks=1 work=0 processed=0 failed=0 elapsed_ms=' in caplog.text


@pytest.mark.asyncio
async def test_stop_cancels_own_stalled_task_without_next_claim(monkeypatch):
    import asyncio
    monkeypatch.setenv('VINDEX_BENI_OFFICE_ENABLED','1')
    worker=IntakeWorker();entered=asyncio.Event();cancelled=asyncio.Event();calls=[]
    async def blocked():
        calls.append(1);entered.set()
        try:await asyncio.Event().wait()
        finally:cancelled.set()
    monkeypatch.setattr(worker,'_tick',blocked)
    worker.start();await asyncio.wait_for(entered.wait(),1)
    await worker.stop(timeout_s=.01)
    assert cancelled.is_set() and calls==[1] and worker._task is None
