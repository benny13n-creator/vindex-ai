"""One guarded call through the existing SDK, not a new model/agent engine."""
import asyncio
from shared.office_execution import current_source
from shared.ai_provenance import ProcessingDenied,ProcessingPolicy,processing_context,bind_processing_scope,require_processor


async def call(client,kwargs):
    source=current_source()
    if source is None:raise ProcessingDenied('OFFICE_CONTEXT_MISSING')
    target=str(client.base_url).rstrip('/')
    def checked():
        try:return source.check('model',target)
        except Exception:raise ProcessingDenied('OFFICE_MODEL_DESTINATION_UNCONFIRMED') from None
    await asyncio.to_thread(checked)
    def current():
        try:source.check('model',target);return True
        except Exception:return False
    scope='intake:'+source.source_id
    actor=(await asyncio.to_thread(checked))['actor_id']
    policy=ProcessingPolicy(actor,source.instance.office_id,scope,frozenset({('model',target)}),current,
                            revision=str(source.revision))
    with processing_context(policy):
        bind_processing_scope(actor,source.instance.office_id,scope)
        require_processor('model',target)
        from shared.ai_client import _patch_prompt_guard
        _patch_prompt_guard()
        # A scoped call must never use the SDK's hidden transport retries.
        # An uncertain outcome stops this job; durable crash reconciliation
        # is qualified separately at10, not inferred from this adapter.
        import httpx
        transport=httpx.AsyncClient(follow_redirects=False,timeout=15)
        bounded=client.with_options(max_retries=0,timeout=15,http_client=transport)
        try:result=await bounded.chat.completions.create(**{**kwargs,'timeout':15})
        except Exception:raise ProcessingDenied('OFFICE_PROCESSOR_OUTCOME_UNCONFIRMED') from None
        finally:await bounded.close()
        await asyncio.to_thread(checked)
        return result
