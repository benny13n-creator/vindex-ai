"""One guarded call through the existing SDK, not a new model/agent engine."""
import asyncio
from shared.office_execution import current_source
from shared.ai_provenance import ProcessingDenied,ProcessingPolicy,processing_context,bind_processing_scope,require_processor


async def call(client,kwargs):
    source=current_source()
    if source is None:raise ProcessingDenied('OFFICE_CONTEXT_MISSING')
    from shared.office_destination import model_destination,OPENAI_DESTINATION,MODEL
    try:target=model_destination(str(client.base_url))
    except ValueError:raise ProcessingDenied('OFFICE_MODEL_DESTINATION_UNCONFIRMED') from None
    if target==OPENAI_DESTINATION:
        if kwargs.get('model')!=MODEL:raise ProcessingDenied('OFFICE_MODEL_UNCONFIRMED')
        from shared.office_destination import cloud_request
        try:cloud_request(kwargs)
        except ValueError:raise ProcessingDenied('OFFICE_MODEL_BUDGET_UNCONFIRMED') from None
    def checked():
        try:return source.check('model',target)
        except Exception:raise ProcessingDenied('OFFICE_MODEL_DESTINATION_UNCONFIRMED') from None
    await asyncio.to_thread(checked)
    def current():
        try:source.check('model',target);return True
        except Exception:return False
    scope='intake:'+source.source_id
    actor=(await asyncio.to_thread(checked))['actor_id']
    policy_type=ProcessingPolicy
    if target==OPENAI_DESTINATION:
        from shared.office_cloud_policy import OfficeCloudPolicy
        policy_type=OfficeCloudPolicy
    policy=policy_type(actor,source.instance.office_id,scope,frozenset({('model',target)}),current,
                            revision=str(source.revision))
    with processing_context(policy):
        bind_processing_scope(actor,source.instance.office_id,scope)
        require_processor('model',target)
        from shared.ai_client import _patch_prompt_guard,governance_status
        _patch_prompt_guard()
        if governance_status().get('active') is not True:raise ProcessingDenied('OFFICE_GOVERNANCE_UNAVAILABLE')
        # A scoped call must never use the SDK's hidden transport retries.
        # Persist the reservation before transport; uncertainty survives a
        # process death and cannot become a second automatic provider call.
        from shared.office_attempt import OfficeAttempt
        attempt=OfficeAttempt(source,target)
        await asyncio.to_thread(attempt.reserve)
        import httpx
        transport=httpx.AsyncClient(follow_redirects=False,timeout=15,trust_env=False)
        bounded=client.with_options(max_retries=0,timeout=15,http_client=transport)
        try:result=await bounded.chat.completions.create(**{**kwargs,'timeout':15})
        except Exception as exc:
            from openai import APIStatusError
            from security.prompt_guard import PromptInjectionBlocked
            from shared.ai_client import GovernanceUnavailable
            outcome='NOT_SENT' if isinstance(exc,(ProcessingDenied,PromptInjectionBlocked,GovernanceUnavailable)) else (
                'REJECTED' if isinstance(exc,APIStatusError) and 300<=exc.status_code<500 else 'UNKNOWN')
            await asyncio.to_thread(attempt.settle,outcome)
            raise ProcessingDenied('OFFICE_PROCESSOR_OUTCOME_UNCONFIRMED') from None
        finally:await bounded.close()
        await asyncio.to_thread(attempt.settle,'KNOWN')
        await asyncio.to_thread(checked)
        return result
