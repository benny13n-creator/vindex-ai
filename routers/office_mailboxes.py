"""One explicit synthetic mailbox admission, using existing Office Auth rules."""
import asyncio
import json
import os
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from shared.deps import get_current_user
from shared.office_instance import runtime_instance
from shared.office_mandates import policy_metadata
from shared.office_mailbox import OfficeMailboxes, OfficeMailboxIngress, configured_cipher, enabled, source_id
from routers.office_mandates import actor_context, controller, safe_failure

router = APIRouter(prefix='/api/beni/office/mailboxes', tags=['beni-office-mailbox'])


class SyntheticMailReference(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    actor_id: UUID
    matter_id: UUID
    connection_id: UUID
    selection_id: str = Field(min_length=1, max_length=512, pattern=r'^[A-Za-z0-9_=-]+$')
    occurrence_id: str = Field(min_length=1, max_length=512, pattern=r'^[A-Za-z0-9_=-]+$')
    raw_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    content_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    mime_type: Literal['text/plain', 'image/png', 'application/pdf']
    classification: Literal['SYNTHETIC']


class Revoke(BaseModel):
    model_config = ConfigDict(extra='forbid')
    matter_id: UUID
    expected_revision: int = Field(strict=True, ge=1)


def references():
    try:
        from shared.mailbox_runtime import _unique
        raw = os.environ.get('VINDEX_BENI_OFFICE_MAILBOX_SYNTHETIC_SOURCES', '{}')
        if len(raw.encode()) > 65536:
            raise ValueError()
        rows = json.loads(raw, object_pairs_hook=_unique)
        if not isinstance(rows, dict) or len(rows) > 20:
            raise ValueError()
        return {str(UUID(key)): SyntheticMailReference.model_validate_json(json.dumps(value)) for key, value in rows.items()}
    except Exception:
        raise HTTPException(503, 'OFFICE_MAILBOX_SCOPE_UNCONFIRMED') from None


async def context(request, user, matter_id):
    if not enabled():
        raise HTTPException(404, 'OFFICE_MAILBOX_UNAVAILABLE')
    instance = controller()
    await actor_context(request, user, instance, matter_id)
    return instance, OfficeMailboxes(instance)


@router.get('')
async def connections(matter_id: UUID, request: Request, response: Response, user=Depends(get_current_user)):
    response.headers['Cache-Control'] = 'no-store'
    _, store = await context(request, user, matter_id)
    try:
        rows = await store.acall('connections', {'actor_id': user['user_id'], 'matter_id': str(matter_id)})
        return {'connections': rows, 'scope': 'owner_gmail_metadata', 'processing_requires_separate_admission': True}
    except Exception as exc:
        raise safe_failure(exc) from None


@router.get('/references')
async def configured_references(matter_id: UUID, request: Request, response: Response, user=Depends(get_current_user)):
    response.headers['Cache-Control'] = 'no-store'
    await context(request, user, matter_id)
    return {'references': [{'id': key, 'connection_id': str(ref.connection_id), 'classification': ref.classification}
                           for key, ref in references().items()
                           if str(ref.actor_id) == user['user_id'] and ref.matter_id == matter_id]}


@router.post('/references/{reference_id}/authorize')
async def authorize(reference_id: UUID, request: Request, response: Response, user=Depends(get_current_user)):
    response.headers['Cache-Control'] = 'no-store'
    reference = references().get(str(reference_id))
    if reference is None or str(reference.actor_id) != user['user_id']:
        raise HTTPException(404, 'OFFICE_MAILBOX_UNAVAILABLE')
    instance, store = await context(request, user, reference.matter_id)
    try:
        policy = policy_metadata(json.loads(os.environ['VINDEX_BENI_OFFICE_POLICY_JSON']), instance.resource_origin)
        result = await store.acall('grant', reference.model_dump(mode='json') | {'policy': policy})
        wake = getattr(request.app.state, 'office_mailbox_wake', None)
        if wake is not None:
            wake.set()
        return result
    except Exception as exc:
        raise safe_failure(exc) from None


@router.get('/{grant_id}')
async def status(grant_id: UUID, matter_id: UUID, request: Request, response: Response, user=Depends(get_current_user)):
    response.headers['Cache-Control'] = 'no-store'
    _, store = await context(request, user, matter_id)
    try:
        return await store.acall('status', {'id': str(grant_id), 'actor_id': user['user_id'], 'matter_id': str(matter_id)})
    except Exception as exc:
        raise safe_failure(exc) from None


@router.post('/{grant_id}/revoke')
async def revoke(grant_id: UUID, body: Revoke, request: Request, response: Response, user=Depends(get_current_user)):
    response.headers['Cache-Control'] = 'no-store'
    _, store = await context(request, user, body.matter_id)
    try:
        return await store.acall('revoke', {'id': str(grant_id), 'revision': body.expected_revision,
                                          'actor_id': user['user_id'], 'matter_id': str(body.matter_id)})
    except Exception as exc:
        raise safe_failure(exc) from None


def install(app):
    if not enabled():
        return
    instance = runtime_instance()
    if instance is None or instance.kind != 'control':
        return
    app.include_router(router)
    # Validate only fixed local configuration. No provider/API call at import.
    configured = references()
    cipher = configured_cipher()
    stop = asyncio.Event()
    wake = asyncio.Event()
    app.state.office_mailbox_wake = wake
    task = None

    @app.on_event('startup')
    async def start():
        nonlocal task
        from security.crypto import _get_field_key
        ingress = OfficeMailboxIngress(instance, cipher, _get_field_key())
        async def loop():
            while not stop.is_set():
                wake.clear()
                for reference in configured.values():
                    if stop.is_set() or not enabled():
                        break
                    try:
                        await ingress.tick(source_id(instance.instance_id, str(reference.connection_id), reference.occurrence_id), 1)
                    except Exception as exc:
                        from shared.office_mailbox import LOG
                        LOG.info('OFFICE_MAILBOX_PENDING type=%s', type(exc).__name__)
                if not stop.is_set() and enabled():
                    from shared.office_notice_watch import pulse
                    await asyncio.to_thread(pulse,instance)
                try:
                    await asyncio.wait_for(wake.wait(), 60)
                except asyncio.TimeoutError:
                    pass
        task = asyncio.create_task(loop())

    @app.on_event('shutdown')
    async def shutdown():
        stop.set()
        wake.set()
        if task is not None:
            try:
                await asyncio.wait_for(task, 30)
            except asyncio.TimeoutError:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
