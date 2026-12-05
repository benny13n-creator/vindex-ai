from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from shared.office_results import write,OfficeResultUnconfirmed
from shared.office_instance import OfficeDenied


@pytest.mark.asyncio
@pytest.mark.parametrize('rows,allowed,confirmed', [([{'document_type':'other','ocr_confidence':.8,'entity_confidence':{},'processing_time_ms':42}],True,True),([],True,False),([{'document_type':'other','ocr_confidence':.8,'entity_confidence':{},'processing_time_ms':41}],True,False),([],False,False)])
async def test_uncertain_outcome_uses_one_current_exact_readback(monkeypatch,rows,allowed,confirmed):
    query=Mock();query.select.return_value=query;query.eq.return_value=query;query.execute.return_value=SimpleNamespace(data=rows)
    rpc=Mock();rpc.execute.side_effect=ConnectionError('PRIVATE')
    client=Mock();client.rpc.return_value=rpc;client.table.return_value=query
    source=SimpleNamespace(source_id='source',mandate_id='mandate',revision=1,lease_revision=2,instance=SimpleNamespace(resource_origin='local',client=client),check=Mock())
    if not allowed:source.check.side_effect=OfficeDenied('PRIVATE')
    monkeypatch.setattr('shared.office_results.current_source',lambda:source)
    payload={'document_type':'other','ocr_confidence':.8,'entity_confidence':{},'processing_time_ms':42}
    if confirmed:assert await write('outcome',payload,'source') is None
    else:
        with pytest.raises(OfficeResultUnconfirmed):await write('outcome',payload,'source')
    assert client.rpc.call_count==1
    assert client.table.call_count==(1 if allowed else 0)
    source.check.assert_called_once_with('result_read','local')


@pytest.mark.asyncio
async def test_definite_database_rejection_never_becomes_retryable(monkeypatch):
    class Rejected(Exception):code='42501'
    client=Mock();client.rpc.return_value.execute.side_effect=Rejected('PRIVATE')
    source=SimpleNamespace(source_id='s',mandate_id='m',revision=1,lease_revision=1,instance=SimpleNamespace(resource_origin='local',client=client))
    monkeypatch.setattr('shared.office_results.current_source',lambda:source)
    with pytest.raises(OfficeDenied) as exc:await write('outcome',{},'s')
    assert not isinstance(exc.value,OfficeResultUnconfirmed)
    client.table.assert_not_called()
