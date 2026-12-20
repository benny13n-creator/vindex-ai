from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest

@pytest.mark.asyncio
@pytest.mark.parametrize('purpose,module,function,env,payload',[
 ('intake_classification','shared.intake_classify','classify_llm','VINDEX_MODEL_INTAKE_CLASSIFICATION','{"document_type":"other","confidence":0.4}'),
 ('intake_entities','shared.intake_extract','extract_free_text_entities','VINDEX_MODEL_INTAKE_ENTITIES','{}'),
])
async def test_purpose_is_server_configured_default_unchanged_and_no_real_transport(monkeypatch,purpose,module,function,env,payload):
    import importlib,openai
    mod=importlib.import_module(module)
    adapter=AsyncMock(return_value=SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=payload))]))
    monkeypatch.setattr(openai,'AsyncOpenAI',lambda **kw:SimpleNamespace())
    monkeypatch.setattr(mod,'_pozovi_classify_api' if 'classify' in module else '_pozovi_extract_api',adapter)
    monkeypatch.delenv(env,raising=False)
    await getattr(mod,function)('SYNTHETIC TEXT ONLY');assert adapter.call_args.kwargs['model']=='gpt-4o-mini'
    monkeypatch.setenv(env,'synthetic-model-no-provider')
    await getattr(mod,function)('SYNTHETIC TEXT ONLY');assert adapter.call_args.kwargs['model']=='synthetic-model-no-provider'
    assert adapter.await_count==2


@pytest.mark.asyncio
@pytest.mark.parametrize('value',['','  ','https://arbitrary.example/model?x=1','bad model','x'*121])
async def test_invalid_purpose_config_stops_before_sdk(monkeypatch,value):
    import openai
    from shared.intake_classify import classify_llm
    from shared.ai_provenance import ProcessingDenied
    def forbidden(**kw):raise AssertionError('SDK_MUST_NOT_BE_CREATED')
    monkeypatch.setattr(openai,'AsyncOpenAI',forbidden)
    monkeypatch.setenv('VINDEX_MODEL_INTAKE_CLASSIFICATION',value)
    with pytest.raises(ProcessingDenied,match='MODEL_PURPOSE_CONFIGURATION_INVALID'):
        await classify_llm('SYNTHETIC ONLY')
