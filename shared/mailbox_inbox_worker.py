"""Founder-opted, server-side, new-Gmail-Inbox-only monitoring. No processing or outgoing mail."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from shared.mailbox_inbox_reader import InboxReader
from shared.mailbox_inbox_store import InboxStore
from shared.mailbox_ingress import worker_actor
from shared.mailbox_runtime import enabled, load_runtime
from shared.mailbox_security import GMAIL_SCOPE, MailboxSecurityError, ServerActor, TokenContext

_SCOPE = {"openid", "email", GMAIL_SCOPE}
_BATCH = 8
_LOG = logging.getLogger(__name__)


def configured_target():
    if (not enabled() or os.getenv("VINDEX_MAILBOX_GMAIL_ENABLED") != "1"
            or os.getenv("VINDEX_MAILBOX_POLL_ENABLED", "0") != "0"):
        return None
    pair = (os.getenv("VINDEX_MAILBOX_CONNECT_ONLY_USER_ID"), os.getenv("VINDEX_MAILBOX_INBOX_CONNECTION_ID"))
    try:
        return pair if all(str(UUID(item)) == item for item in pair) else None
    except (TypeError, ValueError, AttributeError):
        return None


def _time(value):
    value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise MailboxSecurityError("MAILBOX_ACCESS_UNCONFIRMED")
    return value


def _valid_token(row):
    return _time(row["token_expires_at"]) > datetime.now(timezone.utc) + timedelta(seconds=90)


def _context(uid, cid, generation, message_id):
    if not isinstance(message_id, str) or not re.fullmatch(r"[0-9a-f]{64}", message_id):
        raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
    binding = f"{UUID(cid)}:{UUID(generation)}:{message_id}"
    return TokenContext(str(UUID(uid)), binding, "gmail", "gmail_inbox_preview")


def _message_key(mid):
    return hashlib.sha256(mid.encode("ascii")).hexdigest()


def _reason(exc):
    if not isinstance(exc, MailboxSecurityError):
        return "temporary"
    if exc.code == "MAILBOX_INBOX_HISTORY_EXPIRED":
        return "history_expired"
    if exc.code in {"MAILBOX_CONSENT_REQUIRED", "MAILBOX_SCOPE_CHANGE_REQUIRES_REVIEW", "MAILBOX_TOKEN_UNAVAILABLE",
                    "MAILBOX_ACCOUNT_MISMATCH", "MAILBOX_SCOPE_UNCONFIRMED", "MAILBOX_REFRESH_REQUIRED"}:
        return "reauth_required"
    return "temporary"


class InboxWorker:
    def __init__(self, supa, runtime=None, *, store=None, transport=None):
        self.supa = supa
        self.core = runtime if runtime is not None else load_runtime(supa)
        self.store = store if store is not None else InboxStore(supa)
        self.transport = transport

    async def _connection(self, uid, cid, email=None):
        if configured_target() != (uid, cid) or "gmail" not in self.core.configs:
            raise MailboxSecurityError("MAILBOX_ACCESS_UNCONFIRMED")
        user = await worker_actor(self.supa, uid, require_confirmed_email=True)
        verified = user["email"].casefold()
        if not verified or email is not None and verified != email:
            raise MailboxSecurityError("MAILBOX_ACCOUNT_MISMATCH")
        row = await self.core.repository.get_connection(uid, cid)
        if (not row or row["id"] != cid or row["user_id"] != uid or row["provider"] != "gmail"
                or row["account_id"] != verified or row["mailbox"] != verified or row["state"] != "ACTIVE"
                or set(row["granted_scopes"]) != _SCOPE or row["selection"].get("allow_processing") is not False):
            raise MailboxSecurityError("MAILBOX_ACCESS_UNCONFIRMED")
        return row

    async def _reader(self, uid, cid, guard, *, lease=None, before_refresh=None):
        row = await guard()
        if not _valid_token(row):
            async def authorize(actor):
                return actor.user_id == uid and bool(await guard())

            if lease:
                await self.store.refresh_intent(uid, cid, *lease)
            # One OAuth exchange under the existing credential CAS/lease. The monitoring
            # store keeps an outstanding intent across a lost reply, crash or restart.
            if before_refresh:
                before_refresh()
            await self.core.service(authorize).refresh(ServerActor(uid, "gmail-inbox-monitor"), cid)
            row = await guard()
            if not _valid_token(row):
                raise MailboxSecurityError("MAILBOX_REFRESH_REQUIRED")
            if lease:
                await self.store.refresh_done(uid, cid, *lease)
        tokens = json.loads(self.core.cipher.decrypt(row["credential_envelope"], TokenContext(uid, cid, "gmail", "credentials")))
        return InboxReader(tokens["access_token"], guard, self.transport)

    async def activate(self, uid, cid, verified_email, *, recheck=None):
        if not isinstance(verified_email, str) or not verified_email:
            raise MailboxSecurityError("MAILBOX_ACCESS_UNCONFIRMED")

        async def principal():
            if recheck is not None and await recheck() is not True:
                raise MailboxSecurityError("MAILBOX_ACCESS_UNCONFIRMED")
            return await self._connection(uid, cid, verified_email.casefold())

        first = await principal()
        current = await self.store.status(uid, cid)
        if current is not None:
            return current  # Idempotent: a repeat click cannot skip arrivals or clear a gap.
        epoch = await self.store.begin_activation(uid, cid, first["version"])

        async def guard():
            row = await principal()
            if not await self.store.check_activation(uid, cid, epoch):
                raise MailboxSecurityError("MAILBOX_ACCESS_UNCONFIRMED")
            return row

        uncertain_refresh = False

        def mark_refresh():
            nonlocal uncertain_refresh
            uncertain_refresh = True

        try:
            reader = await self._reader(uid, cid, guard, before_refresh=mark_refresh)
            uncertain_refresh = False
            row = await guard()
            history = await reader.baseline(verified_email.casefold())
            latest = await guard()
            if latest["version"] != row["version"]:
                raise MailboxSecurityError("MAILBOX_ACCESS_UNCONFIRMED")
            return await self.store.activate(uid, cid, row["version"], history, epoch)
        except Exception:
            if not uncertain_refresh:
                try:
                    await self.store.cancel_activation(uid, cid, epoch)
                except Exception:
                    pass  # Only the same pending epoch may be cleared; the DB also expires it.
            raise

    def open_preview(self, uid, cid, generation, message_id, envelope):
        if configured_target() != (uid, cid):
            raise MailboxSecurityError("MAILBOX_ACCESS_UNCONFIRMED")
        decoded = json.loads(self.core.cipher.decrypt(envelope, _context(uid, cid, generation, message_id)))
        if (not isinstance(decoded, dict) or set(decoded) != {"subject", "text", "availability"}
                or decoded["availability"] not in {"full", "excerpt", "subject_only"}
                or not isinstance(decoded["subject"], str) or not isinstance(decoded["text"], str)):
            raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
        return decoded

    async def tick(self, uid, cid):
        """One bounded durable batch. Return True to drain another batch promptly."""
        if configured_target() != (uid, cid):
            return False
        owner = str(uuid4())
        claimed = await self.store.claim(uid, cid, owner)
        if not claimed:
            return False
        generation = claimed["generation"]

        async def guard():
            row = await self._connection(uid, cid)
            if not await self.store.check(uid, cid, owner, generation):
                raise MailboxSecurityError("MAILBOX_ACCESS_UNCONFIRMED")
            return row

        try:
            reader = await self._reader(uid, cid, guard, lease=(owner, generation))
            cursor = claimed["cursor"]
            ids, following = await reader.history(cursor)
            new_ids = []
            for start in range(0, len(ids), 500):
                chunk = ids[start:start + 500]
                keyed = [(mid, _message_key(mid)) for mid in chunk]
                known = await self.store.known(uid, cid, owner, generation, [key for _, key in keyed])
                new_ids.extend((mid, key) for mid, key in keyed if key not in known)
                if len(new_ids) > _BATCH:
                    break
            items, skipped = [], []
            cutoff = max(_time(claimed["enabled_at"]), datetime.now(timezone.utc) - timedelta(days=7))
            for mid, key in new_ids[:_BATCH]:
                result = await reader.preview(mid, cutoff)
                if result is None:
                    skipped.append(key)
                else:
                    received, preview = result
                    binding = _context(uid, cid, generation, key)
                    payload = json.dumps(preview, ensure_ascii=False, separators=(",", ":"))
                    if len(payload.encode("utf-8")) > 20000:
                        # JSON escaping can grow a valid boundary-size string past TokenCipher's budget.
                        preview = {**preview, "text": preview["text"].encode("utf-8")[:8000].decode("utf-8", "ignore"),
                                   "availability": "excerpt"}
                        payload = json.dumps(preview, ensure_ascii=False, separators=(",", ":"))
                    items.append({"message_id": key, "received_at": received, "envelope": self.core.cipher.encrypt(payload, binding)})
            partial = len(new_ids) > _BATCH
            await guard()
            await self.store.commit(uid, cid, owner, generation, cursor, cursor if partial else following, items,
                                    skipped=len(skipped), skipped_ids=skipped)
            return partial or following["page_token"] is not None
        except Exception as exc:
            # No provider payload, message identity, subject or tokens in diagnostic records.
            await self.store.fail(uid, cid, owner, generation, _reason(exc))
            return False


def install_lifecycle(app):
    task = None
    stop = asyncio.Event()

    @app.on_event("startup")
    async def start():
        nonlocal task
        if not configured_target() or task is not None:
            return
        stop.clear()

        async def run():
            from shared.deps import _get_supa
            while not stop.is_set():
                delay = 60
                try:
                    target = configured_target()
                    if target and await InboxWorker(_get_supa()).tick(*target):
                        delay = 1
                except Exception:
                    _LOG.warning("Inbox monitor cycle incomplete; checkpoint not confirmed.")
                try:
                    await asyncio.wait_for(stop.wait(), timeout=delay)
                except asyncio.TimeoutError:
                    pass

        task = asyncio.create_task(run())

    @app.on_event("shutdown")
    async def shutdown():
        nonlocal task
        if task is None:
            return
        stop.set()
        try:
            await asyncio.wait_for(task, timeout=15)
        except asyncio.TimeoutError:
            pass  # Cancelled; the durable lease expires without a checkpoint.
        task = None
