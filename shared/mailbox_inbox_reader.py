"""Read-only Google history and bounded, attachment-free text projections for new Inbox mail."""
from __future__ import annotations

import base64
import binascii
import json
from datetime import datetime, timedelta, timezone
from email import policy
from email.errors import MessageError
from email.message import Message
from html.parser import HTMLParser
import re

from shared.mailbox_security import MailboxSecurityError
from shared.mailbox_test_message import GmailTestMessageReader

_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_HISTORY = re.compile(r"[0-9]{1,30}")
_MAX_BODY = 96 * 1024
_DEPTH = 5
_EXCLUDED = {"TRASH", "SPAM", "DRAFT"}
_HEADERS = ("Subject", "Content-Type", "Content-Disposition")
_INVALID = "MAILBOX_INVALID_RESPONSE"


def _require(condition):
    if not condition:
        raise MailboxSecurityError(_INVALID)


def _history(value):
    _require(isinstance(value, str) and _HISTORY.fullmatch(value))
    return value


def _ref(value):
    _require(isinstance(value, str) and _ID.fullmatch(value))
    return value


def _date(value):
    _require(isinstance(value, str) and re.fullmatch(r"[0-9]{1,15}", value))
    try:
        return datetime.fromtimestamp(int(value) / 1000, timezone.utc)
    except (ValueError, OSError, OverflowError):
        raise MailboxSecurityError(_INVALID) from None


def _eligible(data, mid, cutoff):
    _require(data.get("id") == mid and isinstance(data.get("labelIds", []), list))
    labels = data.get("labelIds", [])
    _require(all(isinstance(label, str) for label in labels))
    received = _date(data.get("internalDate"))
    in_window = cutoff <= received <= datetime.now(timezone.utc) + timedelta(minutes=4)
    return received if in_window and "INBOX" in labels and not _EXCLUDED.intersection(labels) else None


def _clip(text, limit):
    # Clip on a UTF-8 boundary. Drop C0 controls and bidi overrides from untrusted display text.
    clean = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]", "", text.replace("\r\n", "\n").replace("\r", "\n")).strip()
    raw = clean.encode("utf-8", "replace")
    return raw[:limit].decode("utf-8", errors="ignore"), len(raw) > limit


class _VisibleText(HTMLParser):
    hidden = {"style", "script", "head", "title", "noscript", "template", "svg", "iframe", "object"}
    blocks = {"p", "div", "br", "li", "tr", "blockquote", "h1", "h2", "h3", "h4", "pre"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.chunks = []
        self.suppressed = []

    def handle_starttag(self, tag, attrs):
        if tag in self.hidden:
            self.suppressed.append(tag)
        elif not self.suppressed and tag in self.blocks:
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        if self.suppressed and tag == self.suppressed[-1]:
            self.suppressed.pop()
        elif not self.suppressed and tag in self.blocks:
            self.chunks.append("\n")

    def handle_data(self, data):
        if not self.suppressed:
            self.chunks.append(data)


def _fallback(subject, snippet):
    text, _ = _clip(snippet if isinstance(snippet, str) else "", 12000)
    return {"subject": subject, "text": text, "availability": "excerpt" if text else "subject_only"}


def _mime_headers(headers):
    parsed = Message(policy=policy.default)
    if not isinstance(headers, list) or len(headers) > 160:
        return None
    for item in headers:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            return None
        name = item["name"].lower()
        if name not in {"subject", "content-type", "content-disposition"}:
            continue
        value = item.get("value")
        if not isinstance(value, str) or len(value) > 8192 or name in parsed:
            return None
        try:
            parsed[name] = re.sub(r"\r?\n(?=[ \t])", "", value)
        except (TypeError, ValueError, IndexError, RecursionError):
            return None
    return parsed


def _map_parts(root, headers):
    """Record every part at a depth. Fields projections apply to *all* siblings."""
    levels = {}
    stack = [(root, (), True, headers)]
    while stack:
        part, path, parent_safe, hdrs = stack.pop()
        if not isinstance(part, dict) or len(path) > _DEPTH or sum(map(len, levels.values())) >= 160:
            return {}
        body = part.get("body")
        if not isinstance(body, dict) or type(body.get("size")) is not int or body["size"] < 0:
            return {}
        kind = part.get("mimeType", "")
        if not isinstance(kind, str):
            return {}
        kind = kind.lower()
        safe = (parent_safe and hdrs is not None and part.get("filename", "") == ""
                and hdrs.get_content_disposition() in (None, "inline") and not hdrs.get_filename())
        charset = (hdrs.get_content_charset() or "utf-8") if hdrs is not None else ""
        leaves = part.get("parts", [])
        if not isinstance(leaves, list):
            return {}
        text_part = (safe and kind in {"text/plain", "text/html"} and "attachmentId" not in body
                     and 0 < body["size"] <= _MAX_BODY and not leaves)
        empty_container = safe and kind.startswith("multipart/") and body["size"] == 0 and "attachmentId" not in body
        levels.setdefault(len(path), []).append((path, kind, body["size"], charset, text_part, empty_container))
        descent = safe and kind in {"multipart/alternative", "multipart/mixed", "multipart/related"}
        for index in reversed(range(len(leaves))):
            child = leaves[index]
            if not isinstance(child, dict):
                return {}
            stack.append((child, (*path, index), descent, _mime_headers(child.get("headers", []))))
    return levels


def _structure_fields():
    # An extra child sentinel detects truncation rather than assuming a leaf.
    child = "parts(mimeType)"
    for _ in range(_DEPTH):
        child = "parts(mimeType,filename,headers(name,value),body(size,attachmentId)," + child + ")"
    return "mimeType,filename,body(size,attachmentId)," + child


def _projection(level):
    node = "mimeType,body(size,data)"
    for _ in range(level):
        node = "parts(" + node + ")"
    return "id,labelIds,internalDate,payload(" + node + ")"


def _decode(root, target):
    path, kind, size, charset, _, _ = target
    for pos in path:
        root = root["parts"][pos]
    if root["mimeType"].lower() != kind or root["body"]["size"] != size:
        return None
    value = root["body"].get("data")
    if not isinstance(value, str) or len(value) > 4 * ((size + 2) // 3):
        return None
    raw = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
    if len(raw) != size or not isinstance(charset, str) or charset.lower() not in {
        "utf-8", "utf8", "us-ascii", "iso-8859-1", "iso-8859-2", "windows-1250", "windows-1251", "windows-1252",
    }:
        return None
    text = raw.decode(charset)
    if kind == "text/html":
        parser = _VisibleText()
        parser.feed(text)
        parser.close()
        text = re.sub(r"\n[ \t]*\n+", "\n", "".join(parser.chunks))
    return _clip(text, 12000)


class InboxReader:
    def __init__(self, token, guard, transport=None):
        self.http = GmailTestMessageReader(token, transport=transport)
        self.guard = guard

    async def _get(self, path, params, **kwargs):
        async def classify(response):
            # Gmail uses 403 both for quota and for account permission. Read only a
            # small error payload and keep fixed classifications, never provider text.
            reasons, locations = set(), set()
            if response.headers.get("content-encoding", "identity").lower() in {"", "identity"}:
                raw = bytearray()
                async for part in response.aiter_bytes():
                    if len(raw) + len(part) > 8192:
                        break
                    raw.extend(part)
                try:
                    data = json.loads(raw)["error"]
                    entries = data.get("errors", [])
                    reasons = {e["reason"] for e in entries if isinstance(e, dict) and isinstance(e.get("reason"), str)}
                    locations = {e["location"] for e in entries if isinstance(e, dict) and isinstance(e.get("location"), str)}
                    if isinstance(data.get("status"), str):
                        reasons.add(data["status"])
                except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
                    pass
            if reasons & {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded", "dailyLimitExceeded", "RESOURCE_EXHAUSTED"}:
                return "MAILBOX_PROVIDER_RATE_LIMITED"
            if response.status_code == 403 and reasons & {"insufficientPermissions", "authError", "UNAUTHENTICATED"}:
                return "MAILBOX_CONSENT_REQUIRED"
            if response.status_code == 400 and path == "history" and params.get("pageToken") and "pageToken" in locations:
                return "MAILBOX_INBOX_HISTORY_EXPIRED"
            return "MAILBOX_PROVIDER_UNAVAILABLE"

        await self.guard()
        return await self.http._get(path, params, classify_error=classify, **kwargs)

    async def baseline(self, email):
        data = await self._get("profile", {"fields": "emailAddress,historyId"})
        if not isinstance(data.get("emailAddress"), str) or data["emailAddress"].casefold() != email:
            raise MailboxSecurityError("MAILBOX_ACCOUNT_MISMATCH")
        return _history(data.get("historyId"))

    async def history(self, cursor):
        start = _history(cursor["history_id"])
        params = {"startHistoryId": start, "historyTypes": "messageAdded", "labelId": "INBOX", "maxResults": 15,
                  "fields": "history(id,messagesAdded(message(id,labelIds))),historyId,nextPageToken"}
        if cursor.get("page_token") is not None:
            params["pageToken"] = cursor["page_token"]
        page = await self._get("history", params, limit=2097152, missing="MAILBOX_INBOX_HISTORY_EXPIRED")
        top = _history(page.get("historyId"))
        _require(int(top) >= int(start))
        token = page.get("nextPageToken")
        _require(token is None or isinstance(token, str) and 1 <= len(token) <= 2048 and token != cursor.get("page_token"))
        records = page.get("history", [])
        _require(isinstance(records, list) and len(records) <= 15)
        found = {}
        for event in records:
            _require(isinstance(event, dict))
            h = int(_history(event.get("id")))
            _require(int(start) < h <= int(top))
            added = event.get("messagesAdded", [])
            _require(isinstance(added, list))
            for entry in added:
                _require(isinstance(entry, dict) and isinstance(entry.get("message"), dict))
                message = entry["message"]
                mid = _ref(message.get("id"))
                labels = message.get("labelIds")
                # Some history responses provide only the ID. The INBOX label filter and
                # the fresh per-message label check together constrain those records.
                if labels is not None:
                    _require(isinstance(labels, list) and all(isinstance(x, str) for x in labels))
                    if "INBOX" not in labels or _EXCLUDED.intersection(labels):
                        continue
                found[mid] = None
        return list(found), {"history_id": start if token else top, "page_token": token}

    async def preview(self, mid, cutoff):
        path = "messages/" + _ref(mid)
        try:
            minimal = await self._get(path, {"format": "metadata", "fields": "id,labelIds,internalDate"})
            received = _eligible(minimal, mid, cutoff)
            if not received:
                return None
            try:
                meta = await self._get(path, {"format": "metadata", "metadataHeaders": _HEADERS,
                                              "fields": "id,labelIds,internalDate,snippet,payload(headers(name,value))"})
            except MailboxSecurityError as exc:
                if exc.code != _INVALID:
                    raise
                # A legal but exceptionally large encoded header can exceed our response budget.
                meta = await self._get(path, {"format": "metadata", "fields": "id,labelIds,internalDate,snippet"})
                if _eligible(meta, mid, cutoff) != received:
                    return None
                return received.isoformat(), _fallback("", meta.get("snippet", ""))
            if _eligible(meta, mid, cutoff) != received:
                return None
            hdrs = _mime_headers(meta.get("payload", {}).get("headers", []))
            subject = _clip(" ".join(str(hdrs.get("Subject", "")).splitlines()) if hdrs is not None else "", 800)[0]
            fallback = _fallback(subject, meta.get("snippet", ""))
            try:
                structure = await self._get(path, {"format": "full",
                                            "fields": "id,labelIds,internalDate,snippet,payload(" + _structure_fields() + ")"},
                                            limit=524288)
            except MailboxSecurityError as exc:
                if exc.code == _INVALID:
                    return received.isoformat(), fallback  # Oversized/malformed MIME structure: metadata only.
                raise
            if _eligible(structure, mid, cutoff) != received:
                return None
            fallback = _fallback(subject, structure.get("snippet") or fallback["text"])
            try:
                levels = _map_parts(structure.get("payload"), hdrs)
            except (ValueError, TypeError, IndexError, AttributeError, MessageError, RecursionError):
                return received.isoformat(), fallback
            options = []
            for entries in levels.values():
                if all(t[4] or t[5] for t in entries) and sum(t[2] for t in entries) <= _MAX_BODY:
                    options.extend(t for t in entries if t[4])
            if options:
                target = min(options, key=lambda t: (t[1] != "text/plain", t[0]))
                try:
                    data = await self._get(path, {"format": "full", "fields": _projection(len(target[0]))}, limit=196608)
                except MailboxSecurityError as exc:
                    if exc.code == _INVALID:
                        return received.isoformat(), fallback
                    raise
                if _eligible(data, mid, cutoff) != received:
                    return None
                try:
                    result = _decode(data["payload"], target)
                except (KeyError, IndexError, TypeError, ValueError, UnicodeError, binascii.Error, AssertionError):
                    result = None
                if result and result[0]:
                    text, clipped = result
                    # A mixed body may have several disjoint inline textual sections.
                    full = not clipped and len([t for t in options if t[1] == target[1]]) == 1
                    fallback = {"subject": subject, "text": text, "availability": "full" if full else "excerpt"}
            return received.isoformat(), fallback
        except MailboxSecurityError as exc:
            if exc.code in {"MAILBOX_TEST_NOT_FOUND", _INVALID}:
                # Missing or permanently malformed isolated message metadata. Do not block the stream.
                return None
            raise
