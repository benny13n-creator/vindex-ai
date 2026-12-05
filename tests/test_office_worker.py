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
