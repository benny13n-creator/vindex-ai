"""Read the text of one explicitly identified, self-sent Gmail test message."""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
from email import policy
from email.errors import HeaderParseError
import json
import re

import httpx

from shared.mailbox_security import MailboxSecurityError, _mailbox, _opaque


_ROOT = "https://gmail.googleapis.com/gmail/v1/users/me/"
_SUBJECT = re.compile(r"Vindex-Test [a-f0-9]{12}")
_REFERENCE = re.compile(r"[A-Za-z0-9_=-]{1,512}")
_MAX_TEXT = 8192
_MAX_ALTERNATIVE = 32768
_IDENTITY_HEADERS = ("Subject", "From", "To", "Cc", "Bcc", "Content-Type", "Content-Disposition")
_HEADER_NAMES = frozenset(h.lower() for h in _IDENTITY_HEADERS)
_IDENTITIES = "id,labelIds,payload(headers(name,value))"
# The first full-format request deliberately projects out all body data and snippets.
_STRUCTURE = ("id,labelIds,payload(mimeType,filename,body(size,attachmentId),"
              "parts(partId,mimeType,filename,headers(name,value),body(size,attachmentId),parts(mimeType)))")
_PLAIN = "id,labelIds,payload(mimeType,filename,body(size,attachmentId,data),parts(mimeType))"
_ALTERNATIVE = ("id,labelIds,payload(mimeType,filename,body(size,attachmentId),"
                "parts(partId,mimeType,filename,body(size,attachmentId,data),parts(mimeType)))")


@dataclass(frozen=True, repr=False)
class _Candidate:
    message_id: str
    label_id: str
    subject: str
    # Exact MIME part id, type and declared size in the provider's original order.
    layout: tuple


def _ref(value):
    if not isinstance(value, str) or not _REFERENCE.fullmatch(value):
        raise MailboxSecurityError("MAILBOX_INVALID_CONFIGURATION")
    return value


def _message_resource(message, message_id, label_id):
    labels = message.get("labelIds")
    if (message.get("id") != message_id or not isinstance(labels, list)
            or not all(isinstance(item, str) for item in labels)
            or not {"SENT", label_id} <= set(labels) or {"SPAM", "TRASH", "DRAFT"} & set(labels)):
        raise MailboxSecurityError("MAILBOX_TEST_MISMATCH")
    payload = message.get("payload")
    if not isinstance(payload, dict):
        raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
    return payload


def _headers(part):
    values = part.get("headers", [])
    if not isinstance(values, list) or len(values) > 100:
        raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
    out = {}
    for header in values:
        if not isinstance(header, dict) or not isinstance(header.get("name"), str):
            raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
        name = header["name"].lower()
        if name not in _HEADER_NAMES:
            continue
        value = header.get("value")
        if not isinstance(value, str) or len(value) > 4096 or name in out:
            raise MailboxSecurityError("MAILBOX_TEST_MISMATCH")
        unfolded = re.sub(r"\r\n(?=[ \t])", "", value)
        if re.search(r"[\x00-\x08\x0a-\x1f\x7f]", unfolded):
            raise MailboxSecurityError("MAILBOX_TEST_MISMATCH")
        try:
            parsed = policy.default.header_factory(name, unfolded)
            if parsed.defects:
                raise ValueError
        except (HeaderParseError, ValueError, TypeError, IndexError, AttributeError, RecursionError):
            raise MailboxSecurityError("MAILBOX_TEST_MISMATCH") from None
        out[name] = parsed
    return out


def _check_headers(headers, mailbox, subject):
    if str(headers.get("subject", "")) != subject or "cc" in headers or "bcc" in headers:
        raise MailboxSecurityError("MAILBOX_TEST_MISMATCH")
    for name in ("from", "to"):
        header = headers.get(name)
        if (header is None or len(header.addresses) != 1 or any(g.display_name is not None for g in header.groups)
                or header.addresses[0].addr_spec.casefold() != mailbox):
            raise MailboxSecurityError("MAILBOX_TEST_MISMATCH")


def _check_content_headers(headers, kind):
    cd = headers.get("content-disposition")
    ct = headers.get("content-type")
    if (cd is not None and (cd.content_disposition != "inline" or cd.params)
            or ct is not None and (ct.content_type != kind or "name" in ct.params
                                   or ct.params.get("charset", "utf-8").lower() not in {"utf-8", "us-ascii"})):
        raise MailboxSecurityError("MAILBOX_TEST_UNSUPPORTED")


def _describe(part):
    if not isinstance(part, dict):
        raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
    body = part.get("body", {})
    if (not isinstance(body, dict) or "attachmentId" in body or part.get("filename", "") != ""
            or not isinstance(part.get("mimeType"), str) or type(body.get("size")) is not int):
        raise MailboxSecurityError("MAILBOX_TEST_UNSUPPORTED")
    return part["mimeType"].lower(), body["size"]


def _layout(root, root_headers=None):
    kind, size = _describe(root)
    if root_headers is not None:
        _check_content_headers(root_headers, kind)
    if kind == "text/plain" and 0 < size <= _MAX_TEXT and not root.get("parts"):
        return (("", kind, size),)
    parts = root.get("parts")
    if kind != "multipart/alternative" or size != 0 or not isinstance(parts, list) or len(parts) != 2:
        raise MailboxSecurityError("MAILBOX_TEST_UNSUPPORTED")
    layout = []
    for part in parts:
        mime, count = _describe(part)
        part_id = part.get("partId")
        if (not isinstance(part_id, str) or not re.fullmatch(r"[0-9.]{1,32}", part_id)
                or part.get("parts") or mime not in {"text/plain", "text/html"}
                or not 0 < count <= (_MAX_TEXT if mime == "text/plain" else _MAX_ALTERNATIVE)):
            raise MailboxSecurityError("MAILBOX_TEST_UNSUPPORTED")
        if root_headers is not None:
            _check_content_headers(_headers(part), mime)
        layout.append((part_id, mime, count))
    if (len({p[0] for p in layout}) != 2 or len({p[1] for p in layout}) != 2
            or sum(p[2] for p in layout) > _MAX_ALTERNATIVE):
        raise MailboxSecurityError("MAILBOX_TEST_UNSUPPORTED")
    return tuple(layout)


def _decode_text(body):
    data = body.get("data")
    try:
        if (not isinstance(data, str) or len(data) > ((_MAX_TEXT + 2) // 3) * 4
                or not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", data)):
            raise ValueError
        raw = base64.b64decode(data + "=" * (-len(data) % 4), altchars=b"-_", validate=True)
        if len(raw) != body["size"] or base64.urlsafe_b64encode(raw).decode().rstrip("=") != data.rstrip("="):
            raise ValueError
        text = raw.decode("utf-8").replace("\r\n", "\n")
        if not text.strip() or re.search(r"[\x00-\x08\x0b-\x1f\x7f]", text):
            raise ValueError
    except (ValueError, UnicodeError):
        raise MailboxSecurityError("MAILBOX_TEST_UNSUPPORTED") from None
    return text


class GmailTestMessageReader:
    def __init__(self, access_token, *, transport=None):
        self._token = _opaque(access_token)
        self._transport = transport

    async def _get(self, path, params, *, limit=32768, missing="MAILBOX_TEST_NOT_FOUND", classify_error=None):
        # AsyncClient emits an INFO record of every full URL. Here even a GET
        # query contains the private test subject, so dispatch via the transport.
        headers = {"Authorization": "Bearer " + self._token, "Accept": "application/json", "Accept-Encoding": "identity"}
        request = httpx.Request("GET", _ROOT + path, params=params, headers=headers,
                                extensions={"timeout": httpx.Timeout(8.0, connect=4.0).as_dict()})
        try:
            async with asyncio.timeout(12), (self._transport or httpx.AsyncHTTPTransport(trust_env=False, retries=0)) as transport:
                response = await transport.handle_async_request(request)
                try:
                    if classify_error is not None and response.status_code in {400, 403}:
                        reason = await classify_error(response)
                        if reason:
                            raise MailboxSecurityError(reason)
                    if response.status_code == 404:
                        raise MailboxSecurityError(missing)
                    if response.status_code in {401, 403}:
                        raise MailboxSecurityError("MAILBOX_CONSENT_REQUIRED")
                    if response.status_code == 429:
                        raise MailboxSecurityError("MAILBOX_PROVIDER_RATE_LIMITED")
                    if response.status_code != 200:
                        raise MailboxSecurityError("MAILBOX_PROVIDER_UNAVAILABLE")
                    if (response.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json"
                            or response.headers.get("content-encoding", "identity").lower() not in {"", "identity"}):
                        raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
                    length = response.headers.get("content-length")
                    if length is not None and (not re.fullmatch(r"[0-9]{1,10}", length) or int(length) > limit):
                        raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
                    buf = bytearray()
                    async for piece in response.aiter_bytes():
                        if len(buf) + len(piece) > limit:
                            raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
                        buf.extend(piece)
                    data = json.loads(buf)
                    if not isinstance(data, dict):
                        raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
                    return data
                finally:
                    await response.aclose()
        except MailboxSecurityError:
            raise
        except (ValueError, RecursionError):
            raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE") from None
        except (httpx.HTTPError, TimeoutError, OSError):
            raise MailboxSecurityError("MAILBOX_PROVIDER_UNAVAILABLE") from None

    async def find(self, mailbox, label_id, subject):
        """Inspect only the unique synthetic match and its MIME structure. No body data."""
        mailbox = _mailbox(mailbox)
        label_id = _ref(label_id)
        if not isinstance(subject, str) or not _SUBJECT.fullmatch(subject):
            raise MailboxSecurityError("MAILBOX_INVALID_CONFIGURATION")
        label = await self._get("labels/" + label_id, {"fields": "id,name,type"}, missing="MAILBOX_TEST_MISMATCH")
        if label.get("id") != label_id or label.get("type") != "user" or label.get("name") != "Vindex-Test":
            raise MailboxSecurityError("MAILBOX_TEST_MISMATCH")
        listed = await self._get("messages", {
            "labelIds": [label_id, "SENT"], "q": f'from:me to:me subject:"{subject}"',
            "maxResults": 2, "fields": "messages(id),nextPageToken",
        })
        matches = listed.get("messages", [])
        if not isinstance(matches, list):
            raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
        if len(matches) > 1 or listed.get("nextPageToken"):
            raise MailboxSecurityError("MAILBOX_TEST_AMBIGUOUS")
        if not matches:
            raise MailboxSecurityError("MAILBOX_TEST_NOT_FOUND")
        if (not isinstance(matches[0], dict) or not isinstance(matches[0].get("id"), str)
                or not _REFERENCE.fullmatch(matches[0]["id"])):
            raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
        message_id = matches[0]["id"]
        path = "messages/" + message_id
        meta = await self._get(path, {"format": "metadata", "metadataHeaders": _IDENTITY_HEADERS, "fields": _IDENTITIES})
        headers = _headers(_message_resource(meta, message_id, label_id))
        _check_headers(headers, mailbox, subject)
        structure = await self._get(path, {"format": "full", "fields": _STRUCTURE})
        layout = _layout(_message_resource(structure, message_id, label_id), headers)
        return _Candidate(message_id, label_id, subject, layout)

    async def read(self, candidate):
        """Called once, after the app has durably claimed the preflighted message."""
        alternative = len(candidate.layout) == 2
        message = await self._get("messages/" + _ref(candidate.message_id),
                                  {"format": "full", "fields": _ALTERNATIVE if alternative else _PLAIN}, limit=65536)
        root = _message_resource(message, candidate.message_id, candidate.label_id)
        if _layout(root) != candidate.layout:
            raise MailboxSecurityError("MAILBOX_TEST_MISMATCH")
        # Gmail partial fields apply to every array item. Both alternatives
        # were preflighted as inline text of the same immutable sent message.
        # HTML is never decoded, returned, rendered, forwarded or persisted.
        part = next(p for p in root["parts"] if p["mimeType"].lower() == "text/plain") if alternative else root
        return {"subject": candidate.subject, "text": _decode_text(part["body"])}
