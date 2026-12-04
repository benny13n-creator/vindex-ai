"""Explicit local mailbox configuration, inert until the existing env flag style enables it."""
from __future__ import annotations
import base64
import json
import os
from dataclasses import dataclass, field

from shared.mailbox_repository import MailboxRepository
from shared.mailbox_security import MailboxOAuthService, MailboxSecurityError, OAuthConfig, TokenCipher


def enabled():
    return os.getenv("VINDEX_MAILBOX_ENABLED", "") == "1"


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError()
        result[key] = value
    return result


@dataclass(repr=False)
class MailboxRuntime:
    repository: MailboxRepository
    cipher: TokenCipher = field(repr=False)
    configs: dict = field(repr=False)

    def __repr__(self):
        return "<MailboxRuntime private configuration>"

    def service(self, authorize):
        return MailboxOAuthService(self.repository, self.cipher, self.configs, authorize)


def load_runtime(supa):
    # Do not even inspect credential configuration while disabled.
    if not enabled():
        raise MailboxSecurityError("MAILBOX_NOT_CONFIGURED")
    try:
        raw = os.getenv("VINDEX_MAILBOX_TOKEN_KEYS_JSON", "")
        active = os.getenv("VINDEX_MAILBOX_TOKEN_ACTIVE_KEY_ID", "")
        values = json.loads(raw, object_pairs_hook=_unique)
        if not isinstance(values, dict) or not values or len(values) > 4:
            raise ValueError()
        keys = {}
        for kid, encoded in values.items():
            if not isinstance(encoded, str) or len(encoded) > 128:
                raise ValueError()
            key = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
            if len(key) != 32 or base64.urlsafe_b64encode(key).rstrip(b"=").decode() != encoded.rstrip("="):
                raise ValueError()
            keys[kid] = key
        cipher = TokenCipher(keys, active)
        configs = {}
        for provider, prefix in (("gmail", "VINDEX_MAILBOX_GMAIL_"), ("microsoft", "VINDEX_MAILBOX_MICROSOFT_")):
            if os.getenv(prefix + "ENABLED", "") != "1":
                continue
            config = OAuthConfig(provider, os.getenv(prefix + "CLIENT_ID", ""),
                                 os.getenv(prefix + "CLIENT_SECRET", ""),
                                 os.getenv(prefix + "REDIRECT_URI", ""), True)
            config.validate()
            configs[provider] = config
        if not configs:
            raise ValueError()
        return MailboxRuntime(MailboxRepository(supa), cipher, configs)
    except Exception:
        raise MailboxSecurityError("MAILBOX_NOT_CONFIGURED") from None
