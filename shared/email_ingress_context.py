"""In-process server capability; never populated from HTTP input."""
from contextvars import ContextVar
from contextlib import contextmanager
from dataclasses import dataclass

@dataclass(frozen=True)
class EmailReceiptContext:
    user_id: str
    receipts: tuple[str, ...]
    mailbox: bool = False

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

@contextmanager
def mailbox_receipts(user_id, receipts):
    """New durable mailbox path only; unavailable to HTTP request fields."""
    token = _current.set(EmailReceiptContext(user_id, tuple(receipts), True))
    try: yield
    finally: _current.reset(token)

def intake_receipt_key(user_id, receipt_id):
    context = _current.get()
    if context is not None and context.mailbox:
        if context.user_id != user_id or receipt_id not in context.receipts:
            from fastapi import HTTPException
            raise HTTPException(403, 'Mailbox receipt capability changed.')
        return f'{user_id}:mailbox:v1:{receipt_id}'
    return f'{user_id}:receipt:v1:{receipt_id}'

_authorized = ContextVar("email_ingress_authorization", default=None)
_async_authorized = ContextVar("mailbox_current_actor_authorization", default=None)
_processor_check = ContextVar("mailbox_processor_authorization", default=None)

@contextmanager
def email_authorization(check, async_check=None, processor_check=None):
    token = _authorized.set(check)
    actor_token = _async_authorized.set(async_check)
    processor_token = _processor_check.set(processor_check)
    try: yield
    finally:
        _authorized.reset(token)
        _async_authorized.reset(actor_token)
        _processor_check.reset(processor_token)

def ensure_email_allowed(operation=None):
    check = _authorized.get()
    if check is not None and not check():
        from fastapi import HTTPException
        raise HTTPException(403, "Email connection authorization changed.")
    processor = _processor_check.get()
    if operation is not None and processor is not None and processor(operation) is not True:
        from fastapi import HTTPException
        raise HTTPException(403, 'Mailbox processor authorization changed.')

async def ensure_email_allowed_async(operation=None):
    ensure_email_allowed(operation)
    check = _async_authorized.get()
    if check is not None and await check() is not True:
        from fastapi import HTTPException
        raise HTTPException(403, 'Mailbox current actor authorization changed.')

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
