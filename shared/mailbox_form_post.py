"""Private Gmail form_post handoff. Only the initiating Vindex bearer can redeem the OAuth state."""
from __future__ import annotations

import json
import re
import time
from urllib.parse import parse_qsl
from uuid import UUID

from shared.mailbox_security import MailboxSecurityError, TokenContext


MAX_BODY = 16384
_RECEIPT_SECONDS = 120
_STATE = re.compile(r"[A-Za-z0-9_-]{43}")
_CODE = re.compile(r"[!-~]{1,4096}")
_FIELD = re.compile(r"[A-Za-z0-9._-]{1,64}")
_CONTROL = re.compile(r"[\x00-\x1f\x7f\ufffd]")
_RESERVED = re.compile(
    r"token|secret|password|verifier|assertion|credential|^error|"
    r"^(?:response|authorization|authorization_code|expires_in|expires_at|at_hash|c_hash)$",
    re.I,
)
_KNOWN = {"code", "state", "scope", "iss", "authuser", "prompt", "hd", "error", "error_description", "error_uri"}


class InvalidForm(ValueError):
    """A generic error that carries no provider-supplied information."""


def parse_google_form(payload):
    """Return (state, code) or None for a provider denial. Never retain extension values."""
    try:
        encoded = payload.decode("ascii")
        if not encoded or len(encoded) > MAX_BODY or re.search(r"%(?![a-fA-F0-9]{2})", encoded):
            raise InvalidForm()
        pairs = parse_qsl(encoded, keep_blank_values=True, strict_parsing=True,
                          encoding="utf-8", errors="strict", max_num_fields=32)
    except (ValueError, UnicodeError):
        raise InvalidForm() from None
    result, seen = {}, set()
    for key, value in pairs:
        folded = key.lower()
        if (not _FIELD.fullmatch(key) or folded in seen or len(value) > 4096
                or _CONTROL.search(value)):
            raise InvalidForm()
        seen.add(folded)
        if key in _KNOWN:
            result[key] = value
        elif folded in _KNOWN or _RESERVED.search(key):
            raise InvalidForm()
        # Google may add benign auxiliary metadata. Only code and state are sealed.
    if "iss" in result and result["iss"] not in {"https://accounts.google.com", "accounts.google.com"}:
        raise InvalidForm()
    if "error" in result:
        if not result["error"] or "code" in result or not seen <= _KNOWN:
            raise InvalidForm()
        return None
    if ("error_description" in result or "error_uri" in result
            or not _STATE.fullmatch(result.get("state", "")) or not _CODE.fullmatch(result.get("code", ""))):
        raise InvalidForm()
    return result["state"], result["code"]


def receipt_context(pilot, configs):
    config = configs.get("gmail")
    try:
        if str(UUID(pilot)) != pilot or config is None or config.provider != "gmail":
            raise ValueError()
        config.validate()
    except (ValueError, TypeError, AttributeError):
        raise MailboxSecurityError("MAILBOX_NOT_CONFIGURED") from None
    return TokenContext(pilot, config.redirect_uri, "gmail", "gmail_form_post_receipt")


def seal_receipt(cipher, binding, state, code):
    # The two provider fields have been validated as printable ASCII without newlines.
    payload = f"{int(time.time())}\n{state}\n{code}"
    return cipher.encrypt(payload, binding)


def read_receipt(payload, cipher, binding):
    # Accept exactly one JSON key, including rejecting duplicate receipt keys.
    try:
        fields = json.loads(payload.decode("utf-8"), object_pairs_hook=tuple)
        if not isinstance(fields, tuple) or len(fields) != 1 or fields[0][0] != "receipt":
            raise ValueError()
        envelope = fields[0][1]
        if not isinstance(envelope, str) or not 1 <= len(envelope) <= MAX_BODY:
            raise ValueError()
        issued, state, code = cipher.decrypt(envelope, binding).split("\n", 2)
        if (not 0 <= int(time.time()) - int(issued) < _RECEIPT_SECONDS
                or not _STATE.fullmatch(state) or not _CODE.fullmatch(code)):
            raise ValueError()
        return state, code
    except (ValueError, TypeError, RecursionError, MailboxSecurityError):
        raise MailboxSecurityError("MAILBOX_STATE_INVALID") from None
