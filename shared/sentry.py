# -*- coding: utf-8 -*-
"""
Sentry capture helper — bezbedan no-op ako sentry-sdk nije instaliran
(lokalni dev/test okruženja) ili nije inicijalizovan (SENTRY_DSN prazan).

Koristiti umesto direktnog `import sentry_sdk` u except blokovima --
izbegava ImportError u okruženjima gde paket nije instaliran (isti
defanzivni obrazac kao api.py::_setup_sentry).
"""


def sample_without_mailboxes(context):
    """Suppress mailbox spans before they are recorded, including outbound token exchanges."""
    if (context.get("asgi_scope") or {}).get("path", "").startswith("/api/mailboxes/"):
        return 0.0
    parent = context.get("parent_sampled")
    return 0.05 if parent is None else float(parent)


def exclude_mailbox_events(event, hint):
    """Mailbox requests carry OAuth codes, state, and session credentials in their bodies."""
    url = (event.get("request") or {}).get("url") or ""
    transaction = event.get("transaction") or ""
    if ("/api/mailboxes/" in url.partition("?")[0] or "/api/mailboxes/" in transaction
            or "routers.mailboxes." in transaction):
        return None
    return event


def capture_exception(exc: BaseException) -> None:
    try:
        import sentry_sdk
        sentry_sdk.capture_exception(exc)
    except Exception:
        pass
