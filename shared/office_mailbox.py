"""Exact synthetic Gmail admission into the existing one-office intake queue.

No service-role key, browser token, provider URL, plaintext job payload or
second business executor. Importing this module starts nothing.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import secrets
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from shared.mailbox_ingress import normalize
from shared.mailbox_readers import GmailReader, MailboxReadError
from shared.mailbox_security import MailboxSecurityError, TokenCipher, TokenContext
from shared.office_instance import OfficeDenied

FLAG = 'VINDEX_BENI_OFFICE_MAILBOX_ENABLED'
RPC = 'beni_office_mailbox'
ISSUES = frozenset({'waiting_event', 'reauth_required', 'source_unavailable', 'rate_limited',
                    'temporary', 'history_expired', 'input_invalid', 'revision_conflict', 'attempt_limit'})
LOG = logging.getLogger(__name__)


def enabled():
    return (os.environ.get(FLAG) == '1' and os.environ.get('VINDEX_BENI_OFFICE_ENABLED') == '1'
            and os.environ.get('VINDEX_MAILBOX_POLL_ENABLED') != '1')


def source_id(instance_id, connection_id, occurrence_id):
    # Stable source event, not the transport's retry/request ID or content hash.
    raw = str(UUID(instance_id)) + ':' + str(UUID(connection_id)) + ':' + occurrence_id
    return str(UUID(hashlib.md5(raw.encode(), usedforsecurity=False).hexdigest()))


class OfficeMailboxes:
    def __init__(self, instance):
        if instance.kind != 'control':
            raise OfficeDenied('OFFICE_MAILBOX_CONTROL_REQUIRED')
        self.instance = instance

    def call(self, action, args):
        if not enabled():
            raise OfficeDenied('OFFICE_MAILBOX_DISABLED')
        return self.instance.client.rpc(RPC, {'action': action, 'a': args}).execute().data

    async def acall(self, action, args):
        async with asyncio.timeout(15):
            return await asyncio.to_thread(self.call, action, args)


def configured_cipher():
    """Only this office's one active key; never borrow the global key map."""
    from shared.mailbox_runtime import _unique
    try:
        keys = json.loads(os.environ['VINDEX_BENI_OFFICE_MAILBOX_TOKEN_KEYS_JSON'], object_pairs_hook=_unique)
        active = os.environ['VINDEX_BENI_OFFICE_MAILBOX_TOKEN_ACTIVE_KEY_ID']
        if not isinstance(keys, dict) or list(keys) != [active]:
            raise ValueError()
        key = base64.urlsafe_b64decode(keys[active] + '==')
        if len(key) != 32:
            raise ValueError()
        return TokenCipher({active: key}, active)
    except Exception:
        raise OfficeDenied('OFFICE_MAILBOX_KEY_UNCONFIRMED') from None


class OfficeMailboxIngress:
    def __init__(self, instance, cipher, field_key, *, transport=None):
        self.store = OfficeMailboxes(instance)
        self.instance, self.cipher, self.transport = instance, cipher, transport
        if not isinstance(field_key, bytes) or len(field_key) != 32:
            raise OfficeDenied('OFFICE_MAILBOX_FIELD_KEY_UNCONFIRMED')
        self.key = field_key
        # Scoped controller only: HTTPX INFO includes Gmail cursor/message URLs;
        # HTTPCore DEBUG can include authorization headers. Keep our own fixed
        # outcome codes, never transport payload/credential diagnostics.
        for name in ('httpx', 'httpcore'):
            logging.getLogger(name).setLevel(logging.WARNING)

    async def tick(self, grant_id, revision):
        grant_id = str(UUID(grant_id))
        owner = str(uuid4())
        args = {'id': grant_id, 'revision': revision, 'lease_owner': owner}
        row = await self.store.acall('lease', args)
        if row.get('busy') or row.get('stopped') or row.get('ingested'):
            return row
        args['connection_version'] = row['connection_version']

        async def guard():
            current = await self.store.acall('check', args)
            # No credential rotation/rebinding is inferred in this import.
            if current != row:
                raise OfficeDenied('OFFICE_MAILBOX_REVISION_CHANGED')
            return current

        try:
            tokens = json.loads(self.cipher.decrypt(row['credential_envelope'], TokenContext(
                row['actor_id'], row['connection_id'], 'gmail', 'credentials')))
            class GuardedReader(GmailReader):
                async def _get(self, *positional, **kwargs):
                    await guard()
                    result = await super()._get(*positional, **kwargs)
                    await guard()
                    return result
            reader = GuardedReader(tokens['access_token'], row['granted_scopes'], enabled=True, transport=self.transport)
            cursor = row['cursor']
            page = await reader.history_page(cursor['history_id'], row['selection_id'], cursor.get('page_token'))
            observed = {entry['message']['id'] for event in page['history'] for entry in event.get('messagesAdded', [])
                        if row['selection_id'] in entry['message'].get('labelIds', [])}
            if row['occurrence_id'] not in observed:
                # A selected user label, not INBOX, defines this exact scope.
                # A paginated search is bounded and resumes from a durable token.
                next_cursor = {**cursor, 'page_token': page['nextPageToken']}
                await self.store.acall('note', {**args, 'issue': 'waiting_event', 'cursor': next_cursor})
                return {'waiting': True, 'issue': 'waiting_event'}
            raw = await reader.raw_message(row['occurrence_id'])
            if hashlib.sha256(raw).hexdigest() != row['raw_sha256']:
                raise OfficeDenied('OFFICE_MAILBOX_REVISION_CHANGED')
            files = normalize(raw)
            # Initial supported contract: one explicitly fingerprinted attachment.
            # Additional/ambiguous files require another reviewed admission.
            if len(files) != 1:
                raise MailboxSecurityError('MAILBOX_INPUT_REVIEW_REQUIRED')
            _, plain, mime = files[0]
            if mime != row['mime_type'] or hashlib.sha256(plain).hexdigest() != row['content_sha256']:
                raise OfficeDenied('OFFICE_MAILBOX_REVISION_CHANGED')
            await guard()
            nonce = secrets.token_bytes(12)
            wire = base64.urlsafe_b64encode(nonce + AESGCM(self.key).encrypt(nonce, plain, None))
            bucket = self.instance.client.storage.from_('intake-dokumenti')
            try:
                await asyncio.to_thread(bucket.upload, row['storage_path'], wire,
                                        {'content-type': 'application/octet-stream', 'upsert': 'false'})
            except Exception:
                # An upload may have committed. Read the same private object;
                # never overwrite it or infer success from a 409/error alone.
                await guard()
                previous = await asyncio.to_thread(bucket.download, row['storage_path'])
                decoded = base64.urlsafe_b64decode(previous + b'==')
                saved = AESGCM(self.key).decrypt(decoded[:12], decoded[12:], None)
                if hashlib.sha256(saved).hexdigest() != row['content_sha256']:
                    raise OfficeDenied('OFFICE_MAILBOX_REVISION_CHANGED') from None
            await guard()
            next_cursor = {'history_id': page['historyId'], 'page_token': None}
            try:
                return await self.store.acall('received', {**args, 'cursor': next_cursor})
            except Exception:
                # Internal commit uncertainty is resolved by exact durable read,
                # not a second import or user/model/provider action.
                saved = await self.store.acall('readback', {'id': grant_id, 'revision': revision})
                if saved.get('ingested'):
                    return saved
                raise
        except Exception as exc:
            issue = 'temporary'
            if isinstance(exc, MailboxReadError):
                issue = {'auth_revoked': 'reauth_required', 'checkpoint_expired': 'history_expired',
                         'rate_limited': 'rate_limited', 'invalid_response': 'input_invalid'}.get(exc.code, 'temporary')
            elif isinstance(exc, MailboxSecurityError):
                issue = 'reauth_required' if exc.code == 'MAILBOX_TOKEN_UNAVAILABLE' else 'input_invalid'
            elif isinstance(exc, OfficeDenied):
                issue = 'revision_conflict'
            try:
                await self.store.acall('note', {**args, 'issue': issue})
            except Exception:
                pass  # Preserve the lease/unknown outcome for durable readback.
            LOG.warning('OFFICE_MAILBOX_STOPPED issue=%s type=%s', issue, type(exc).__name__)
            return {'stopped': True, 'issue': issue}
