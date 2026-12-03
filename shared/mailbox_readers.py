"""Fixed read-only mailbox REST transports, disabled until explicitly configured.

No OAuth route, token refresh, environment access, provider selection, automatic
retry/full-sync, write/send API or content-to-model dispatch exists in this module.
Granted scopes must come from verified server-owned connection metadata.
"""
from __future__ import annotations

import base64
import json
import re
from datetime import datetime, timezone
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

import httpx

GMAIL_READ_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
GRAPH_READ_SCOPE = "Mail.Read"
MAX_MIME_BYTES = 10 * 1024 * 1024
MAX_JSON_BYTES = 2 * 1024 * 1024


class MailboxReadError(Exception):
    def __init__(self, code, retry_after=None):
        allowed = {"not_configured", "scope_unconfirmed", "invalid_reference", "auth_revoked",
                   "rate_limited", "checkpoint_expired", "provider_unavailable", "invalid_response"}
        self.code = code if code in allowed else "provider_unavailable"
        self.retry_after = retry_after if type(retry_after) is int and 0 <= retry_after <= 3600 else None
        super().__init__(self.code)


def _id(value, maximum=512):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_=-]{1," + str(maximum) + r"}", value):
        raise MailboxReadError("invalid_reference")
    return value


def _opaque(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 4096 or any(ord(c) < 33 or ord(c) > 126 for c in value):
        raise MailboxReadError("invalid_reference")
    return value


def _json(raw):
    try:
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except Exception:
        raise MailboxReadError("invalid_response") from None


def _metadata_messages(value, *, graph=False):
    if not isinstance(value, list) or len(value) > 500:
        raise MailboxReadError("invalid_response")
    for message in value:
        if not isinstance(message, dict):
            raise MailboxReadError("invalid_response")
        _id(message.get("id"))
        if graph and set(message) - {"id", "parentFolderId", "receivedDateTime", "hasAttachments", "@removed", "@odata.type", "@odata.etag"}:
            raise MailboxReadError("invalid_response")
    return value


class _ReadOnly:
    _scope = None

    def __init__(self, access_token, granted_scopes, *, enabled=False, transport=None):
        if not isinstance(access_token, str) or not 1 <= len(access_token) <= 16384 or any(ord(c) < 33 or ord(c) > 126 for c in access_token):
            raise MailboxReadError("not_configured")
        if not isinstance(granted_scopes, (set, frozenset, tuple, list)) or any(not isinstance(s, str) for s in granted_scopes):
            raise MailboxReadError("scope_unconfirmed")
        self.__token = access_token
        self.__scopes = frozenset(s.removeprefix("https://graph.microsoft.com/") for s in granted_scopes)
        self.__enabled = enabled is True
        self.__transport = transport

    def __repr__(self):
        return "<" + type(self).__name__ + " credentials=private>"

    async def _get(self, url, *, maximum, content_type, checkpoint=False, accepted_types=None):
        if not self.__enabled:
            raise MailboxReadError("not_configured")
        if self._scope not in self.__scopes:
            raise MailboxReadError("scope_unconfirmed")
        headers = {"Authorization": "Bearer " + self.__token, "Accept": content_type, "Accept-Encoding": "identity"}
        if self._scope == GRAPH_READ_SCOPE:
            headers["Prefer"] = 'IdType="ImmutableId", odata.maxpagesize=100'
        try:
            async with httpx.AsyncClient(transport=self.__transport, timeout=httpx.Timeout(20.0, connect=5.0),
                                         follow_redirects=False, trust_env=False) as client:
                async with client.stream("GET", url, headers=headers) as response:
                    if response.status_code in (401, 403):
                        raise MailboxReadError("auth_revoked")
                    if checkpoint and response.status_code in (404, 410):
                        raise MailboxReadError("checkpoint_expired")
                    if response.status_code == 429:
                        retry = response.headers.get("retry-after", "")
                        raise MailboxReadError("rate_limited", int(retry) if retry.isdigit() else None)
                    if response.status_code != 200:
                        raise MailboxReadError("provider_unavailable")
                    if response.headers.get("content-encoding", "identity").lower() not in ("", "identity"):
                        raise MailboxReadError("invalid_response")
                    actual_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                    if actual_type not in (accepted_types or {content_type}):
                        raise MailboxReadError("invalid_response")
                    declared = response.headers.get("content-length")
                    if declared is not None and (not declared.isdigit() or int(declared) > maximum):
                        raise MailboxReadError("invalid_response")
                    raw = bytearray()
                    async for part in response.aiter_bytes():
                        raw.extend(part)
                        if len(raw) > maximum:
                            raise MailboxReadError("invalid_response")
                    if not raw:
                        raise MailboxReadError("invalid_response")
                    return bytes(raw)
        except MailboxReadError:
            raise
        except Exception:
            raise MailboxReadError("provider_unavailable") from None


class GmailReader(_ReadOnly):
    _scope = GMAIL_READ_SCOPE
    _base = "https://gmail.googleapis.com/gmail/v1/users/me"

    async def profile(self):
        result = _json(await self._get(self._base + "/profile", maximum=MAX_JSON_BYTES, content_type="application/json"))
        email, history = result.get("emailAddress"), result.get("historyId")
        if (not isinstance(email, str) or not 3 <= len(email) <= 254 or email.count("@") != 1
                or any(c.isspace() or ord(c) > 126 for c in email)
                or not isinstance(history, str) or not re.fullmatch(r"[0-9]{1,30}", history)):
            raise MailboxReadError("invalid_response")
        return {"emailAddress": email, "historyId": history}

    async def history_page(self, start_history_id, label_id, page_token=None):
        if not isinstance(start_history_id, str) or not re.fullmatch(r"[0-9]{1,30}", start_history_id):
            raise MailboxReadError("invalid_reference")
        params = {"startHistoryId": start_history_id, "labelId": _id(label_id), "maxResults": 100}
        if page_token is not None:
            params["pageToken"] = _opaque(page_token)
        result = _json(await self._get(self._base + "/history?" + urlencode(params), maximum=MAX_JSON_BYTES,
                                      content_type="application/json", checkpoint=True))
        history = result.get("history", [])
        if not isinstance(history, list) or len(history) > 100:
            raise MailboxReadError("invalid_response")
        for event in history:
            if not isinstance(event, dict) or not isinstance(event.get("id"), str) or not event["id"].isdigit():
                raise MailboxReadError("invalid_response")
            for key in ("messages", "messagesAdded", "messagesDeleted", "labelsAdded", "labelsRemoved"):
                if key not in event:
                    continue
                entries = event[key]
                if not isinstance(entries, list) or len(entries) > 500:
                    raise MailboxReadError("invalid_response")
                if key == "messages":
                    _metadata_messages(entries)
                else:
                    for entry in entries:
                        if not isinstance(entry, dict):
                            raise MailboxReadError("invalid_response")
                        _metadata_messages([entry.get("message")])
        cursor = result.get("historyId")
        if not isinstance(cursor, str) or not re.fullmatch(r"[0-9]{1,30}", cursor):
            raise MailboxReadError("invalid_response")
        page = result.get("nextPageToken")
        if page is not None:
            _opaque(page)
        return {"history": history, "historyId": cursor, "nextPageToken": page}

    async def raw_message(self, message_id):
        result = _json(await self._get(self._base + "/messages/" + _id(message_id) + "?format=raw",
                                      maximum=((MAX_MIME_BYTES + 2) // 3) * 4 + 65536,
                                      content_type="application/json"))
        if result.get("id") != message_id:
            raise MailboxReadError("invalid_response")
        encoded = result.get("raw")
        try:
            if not isinstance(encoded, str) or not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", encoded):
                raise ValueError()
            raw = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
            if not raw or len(raw) > MAX_MIME_BYTES or base64.urlsafe_b64encode(raw).rstrip(b"=").decode() != encoded.rstrip("="):
                raise ValueError()
        except Exception:
            raise MailboxReadError("invalid_response") from None
        return raw


class GraphReader(_ReadOnly):
    _scope = GRAPH_READ_SCOPE
    _base = "https://graph.microsoft.com/v1.0/me/mailFolders/"

    def _delta(self, folder_id, continuation, since):
        folder = quote(_id(folder_id), safe="")
        path = "/v1.0/me/mailFolders/" + folder + "/messages/delta"
        if continuation is None:
            if not isinstance(since, datetime) or since.tzinfo is None or since.utcoffset() is None:
                raise MailboxReadError("invalid_reference")
            boundary = since.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
            return "https://graph.microsoft.com" + path + "?" + urlencode({
                "$select": "id,parentFolderId,receivedDateTime,hasAttachments",
                "$filter": "receivedDateTime ge " + boundary, "$top": 100,
            })
        _opaque(continuation)
        try:
            target = urlsplit(continuation)
            params = parse_qsl(target.query, keep_blank_values=True, strict_parsing=True)
            names = [k for k, _ in params]
            allowed = {"$skiptoken", "$deltatoken", "$select", "$filter", "$top", "changeType"}
            paths = {path, "/v1.0/me/mailFolders('" + folder + "')/messages/delta"}
            if (target.scheme != "https" or target.netloc != "graph.microsoft.com" or target.path not in paths
                    or target.username or target.password or target.fragment or not params
                    or len(names) != len(set(names)) or not set(names) <= allowed
                    or not any(k in names for k in ("$skiptoken", "$deltatoken"))
                    or any(not v or len(v) > 4096 for _, v in params)):
                raise ValueError()
        except Exception:
            raise MailboxReadError("invalid_reference") from None
        return continuation

    async def delta_page(self, folder_id, continuation=None, *, since=None):
        url = self._delta(folder_id, continuation, since)
        result = _json(await self._get(url, maximum=MAX_JSON_BYTES, content_type="application/json", checkpoint=True))
        messages = _metadata_messages(result.get("value"), graph=True)
        next_link, delta_link = result.get("@odata.nextLink"), result.get("@odata.deltaLink")
        if (next_link is None) == (delta_link is None):
            raise MailboxReadError("invalid_response")
        try:
            if next_link is not None:
                self._delta(folder_id, next_link, None)
            if delta_link is not None:
                self._delta(folder_id, delta_link, None)
        except MailboxReadError:
            raise MailboxReadError("invalid_response") from None
        for message in messages:
            if "@removed" not in message and message.get("parentFolderId") != folder_id:
                raise MailboxReadError("invalid_response")
        return {"value": messages, "@odata.nextLink": next_link, "@odata.deltaLink": delta_link}

    async def raw_message(self, folder_id, message_id):
        path = self._base + quote(_id(folder_id), safe="") + "/messages/" + quote(_id(message_id), safe="") + "/$value"
        # Graph's documented MIME response is text/plain; it is still parsed as
        # bounded MIME by the existing intake bridge, never rendered as HTML.
        return await self._get(path, maximum=MAX_MIME_BYTES, content_type="message/rfc822",
                               accepted_types={"message/rfc822", "text/plain"})
