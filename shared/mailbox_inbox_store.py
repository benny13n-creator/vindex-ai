"""The private RPC for ongoing INBOX consent, checkpoints and encrypted previews."""
import asyncio
from copy import deepcopy
import re

from shared.mailbox_repository import (
    MailboxConflict, MailboxUnavailable, TIMEOUT_SECONDS,
    _envelope, _hash, _timestamp, _uuid, _version,
)


RPC_NAME = "beni_inbox_repository"
_ISSUES = frozenset({"temporary", "history_expired", "reauth_required"})
_ROW_KEYS = frozenset({"generation", "enabled_at", "cursor", "last_checked_at", "issue",
                       "skipped_count", "failure_count", "next_attempt_at", "lease_until"})


def _fields(value, fields):
    if type(value) is not dict or set(value) != set(fields):
        raise MailboxUnavailable()


def _cursor(value):
    _fields(value, {"history_id", "page_token"})
    history, page = value["history_id"], value["page_token"]
    if not isinstance(history, str) or not re.fullmatch(r"[0-9]{1,30}", history):
        raise MailboxUnavailable()
    if page is not None and (not isinstance(page, str) or not 0 < len(page) <= 2048
                             or any(ord(c) < 32 or ord(c) == 127 for c in page)):
        raise MailboxUnavailable()
    return dict(value)


def _row(value, *, optional=False, generation=None):
    if value is None and optional:
        return None
    _fields(value, _ROW_KEYS)
    _uuid(value["generation"])
    if generation is not None and value["generation"] != generation:
        raise MailboxUnavailable()
    _cursor(value["cursor"])
    _timestamp(value["enabled_at"])
    _timestamp(value["next_attempt_at"])
    for k in ("last_checked_at", "lease_until"):
        if value[k] is not None:
            _timestamp(value[k])
    if value["issue"] is not None and value["issue"] not in _ISSUES:
        raise MailboxUnavailable()
    for k in ("skipped_count", "failure_count"):
        if type(value[k]) is not int or value[k] < 0:
            raise MailboxUnavailable()
    return value


def _ids(values, maximum):
    if not isinstance(values, (tuple, list)) or len(values) > maximum:
        raise MailboxUnavailable()
    result = [_hash(value) for value in values]
    if len(set(result)) != len(result):
        raise MailboxUnavailable()
    return result


class InboxStore:
    def __init__(self, supa):
        self._supa = supa

    async def _rpc(self, action, uid, cid, **payload):
        data = {"user_id": _uuid(uid), "connection_id": _uuid(cid), **payload}
        if "lease_owner" in data:
            _uuid(data["lease_owner"])
        if "generation" in data:
            _uuid(data["generation"])
        params = {"p_action": action, "p_data": deepcopy(data)}
        try:
            async with asyncio.timeout(TIMEOUT_SECONDS):
                response = await asyncio.to_thread(lambda: self._supa.rpc(RPC_NAME, params).execute())
            result = response.data
        except Exception:
            # A write can have succeeded when PostgREST lost the response.
            raise MailboxUnavailable() from None
        _fields(result, {"ok", "value"})
        if result["ok"] is False and result["value"] is None:
            raise MailboxConflict()
        if result["ok"] is not True:
            raise MailboxUnavailable()
        return result["value"]

    async def status(self, uid, cid):
        return _row(await self._rpc("status", uid, cid), optional=True)

    async def begin_activation(self, uid, cid, connection_version):
        result = await self._rpc("begin_activation", uid, cid, connection_version=_version(connection_version))
        return _uuid(result)

    async def check_activation(self, uid, cid, epoch):
        result = await self._rpc("check_activation", uid, cid, generation=_uuid(epoch))
        if result is not None and type(result) is not bool:
            raise MailboxUnavailable()
        return result is True

    async def cancel_activation(self, uid, cid, epoch):
        await self._rpc("cancel_activation", uid, cid, generation=_uuid(epoch))

    async def activate(self, uid, cid, connection_version, history_id, activation_epoch):
        _cursor({"history_id": history_id, "page_token": None})
        return _row(await self._rpc("activate", uid, cid, connection_version=_version(connection_version),
                                    history_id=history_id, generation=_uuid(activation_epoch)), generation=activation_epoch)

    async def stop(self, uid, cid):
        value = await self._rpc("stop", uid, cid)
        if value is not True:
            raise MailboxConflict()

    async def claim(self, uid, cid, lease_owner):
        return _row(await self._rpc("claim", uid, cid, lease_owner=lease_owner), optional=True)

    async def check(self, uid, cid, lease_owner, generation):
        value = await self._rpc("check", uid, cid, lease_owner=lease_owner, generation=generation)
        return _row(value, optional=True, generation=generation)

    async def refresh_intent(self, uid, cid, lease_owner, generation):
        return _row(await self._rpc("refresh_intent", uid, cid, lease_owner=lease_owner, generation=generation),
                    generation=generation)

    async def refresh_done(self, uid, cid, lease_owner, generation):
        return _row(await self._rpc("refresh_done", uid, cid, lease_owner=lease_owner, generation=generation),
                    generation=generation)

    async def known(self, uid, cid, lease_owner, generation, ids):
        requested = _ids(ids, 500)
        found = await self._rpc("known", uid, cid, lease_owner=lease_owner, generation=generation, ids=requested)
        values = set(_ids(found, len(requested)))
        if not values.issubset(requested):
            raise MailboxUnavailable()
        return values

    async def commit(self, uid, cid, lease_owner, generation, expected_cursor, next_cursor, items,
                     skipped=0, skipped_ids=()):
        if type(items) is not list or len(items) > 30:
            raise MailboxUnavailable()
        for item in items:
            _fields(item, {"message_id", "received_at", "envelope"})
            _timestamp(item["received_at"])
            _envelope(item["envelope"])
        message_ids = _ids([item["message_id"] for item in items], 30)
        skipped_ids = _ids(skipped_ids, 500)
        if set(message_ids).intersection(skipped_ids) or type(skipped) is not int or skipped != len(skipped_ids):
            raise MailboxUnavailable()
        value = await self._rpc("commit", uid, cid, lease_owner=lease_owner, generation=generation,
                                expected_cursor=_cursor(expected_cursor), next_cursor=_cursor(next_cursor),
                                items=items, skipped=skipped, skipped_ids=skipped_ids)
        row = _row(value, generation=generation)
        if row["cursor"] != next_cursor or row["lease_until"] is not None or row["last_checked_at"] is None:
            raise MailboxUnavailable()
        return row

    async def fail(self, uid, cid, lease_owner, generation, reason):
        if reason not in _ISSUES:
            raise MailboxUnavailable()
        return _row(await self._rpc("fail", uid, cid, lease_owner=lease_owner, generation=generation,
                                    reason=reason), generation=generation)

    async def list_messages(self, uid, cid, before=None):
        if before is not None:
            _fields(before, {"received_at", "message_id"})
            _timestamp(before["received_at"])
            _hash(before["message_id"])
        value = await self._rpc("list", uid, cid, before=before)
        if value is None:
            return []
        if type(value) is not list or len(value) > 21:
            raise MailboxUnavailable()
        for item in value:
            _fields(item, {"received_at", "message_id", "envelope", "generation"})
            _uuid(item["generation"])
            _timestamp(item["received_at"])
            _envelope(item["envelope"])
        _ids([item["message_id"] for item in value], 21)
        return value
