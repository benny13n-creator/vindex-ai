"""An unavailable source must stop before a client is invoked or fallback runs."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from shared.office_execution import execution
from shared.office_instance import OfficeDenied
from shared.ai_provenance import ProcessingDenied
from shared.office_model import call


@pytest.mark.asyncio
async def test_unconfirmed_model_permission_stops_before_sdk():
    source=SimpleNamespace(check=Mock(side_effect=OfficeDenied('OFFICE_CONTENT_UNCONFIRMED')))
    client=SimpleNamespace(base_url='http://127.0.0.1:20001/v1/',with_options=Mock())
    with execution(source),pytest.raises(ProcessingDenied,match='OFFICE_MODEL_DESTINATION_UNCONFIRMED'):
        await call(client,{'messages':[]})
    client.with_options.assert_not_called()


@pytest.mark.asyncio
async def test_classify_does_not_convert_denied_source_to_fallback(monkeypatch):
    import openai
    from shared.intake_classify import classify_llm
    client=SimpleNamespace(base_url='https://unapproved.example.invalid/v1/',with_options=Mock())
    monkeypatch.setattr(openai,'AsyncOpenAI',lambda **kwargs:client)
    source=SimpleNamespace(check=Mock(side_effect=OfficeDenied('OFFICE_CONTENT_UNCONFIRMED')))
    with execution(source),pytest.raises(ProcessingDenied):await classify_llm('SINTETICKI TEST')
    client.with_options.assert_not_called()


def test_unapproved_forensics_receiver_is_not_invoked(monkeypatch):
    from shared.ai_provenance import ProcessingPolicy,processing_context,scoped_request_context,bind_processing_scope
    from shared.ai_client import _capture_chat_provenance
    from unittest.mock import AsyncMock
    spy=AsyncMock()
    monkeypatch.setattr('security.ai_forensics.log_provenance_from_wrapper',spy)
    monkeypatch.setenv('SUPABASE_URL','http://127.0.0.1:20002')
    with scoped_request_context(user_id='synthetic-user'),processing_context(ProcessingPolicy(
            'synthetic-user','synthetic-office','intake:synthetic',frozenset({('model','http://127.0.0.1:20001')}),lambda:True)):
        bind_processing_scope('synthetic-user','synthetic-office','intake:synthetic')
        _capture_chat_provenance(None,{'messages':[{'role':'user','content':'PRIVATE_TEST_MARKER'}]},None,1,error=RuntimeError('PRIVATE_ERROR_MARKER'))
    spy.assert_not_called()
