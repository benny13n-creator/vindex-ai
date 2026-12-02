"""In-process server capability; never populated from HTTP input."""
from contextvars import ContextVar
from contextlib import contextmanager
from dataclasses import dataclass

@dataclass(frozen=True)
class EmailReceiptContext:
    user_id: str
    receipts: tuple[str, ...]

_current = ContextVar("email_ingress_receipt", default=None)

@contextmanager
def email_receipts(user_id, receipts):
    token = _current.set(EmailReceiptContext(user_id, tuple(receipts)))
    try:
        yield
    finally:
        _current.reset(token)

def intake_source(user_id, receipts):
    context = _current.get()
    if context is None:
        return "dropzone"
    if context.user_id != user_id or context.receipts != tuple(receipts or []):
        from fastapi import HTTPException
        raise HTTPException(403, "Email receipt capability does not match authenticated upload.")
    return "email"

_authorized = ContextVar("email_ingress_authorization", default=None)

@contextmanager
def email_authorization(check):
    token = _authorized.set(check)
    try: yield
    finally: _authorized.reset(token)

def ensure_email_allowed():
    check = _authorized.get()
    if check is not None and not check():
        from fastapi import HTTPException
        raise HTTPException(403, "Email connection authorization changed.")

def email_guarded(method):
    from functools import wraps
    @wraps(method)
    def run(self, conn, occurrence, *args, **kwargs):
        def scope_current():
            # Initial principal validation is done by step.authorized. This synchronous
            # real route check also works inside the async extraction/model boundaries.
            row, config = self.store.connection(conn)
            binding = config["bindings"].get(occurrence)
            if row["state"] != "ACTIVE" or not binding or not binding["confirmed"]:
                return False
            response = self.bridge.call("GET", "/api/predmeti/" + binding["matter"])
            return response.status_code == 200 and response.json()["predmet"].get("user_id") == config["user_id"]
        with email_authorization(scope_current):
            return method(self, conn, occurrence, *args, **kwargs)
    return run
