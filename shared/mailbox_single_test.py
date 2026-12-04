"""One explicit founder test-message read. The budget is durable before any body request."""
import hashlib
import json
import os
from datetime import datetime, timezone
from uuid import UUID, uuid4

from shared.mailbox_repository import MailboxUnavailable
from shared.mailbox_security import GMAIL_SCOPE, MailboxSecurityError, TokenContext
from shared.mailbox_test_message import GmailTestMessageReader


READ_MARKER = "manual_test_read_v1"


def single_test_subject(cid):
    connection_id = str(UUID(str(cid)))
    digest = hashlib.sha256(("vindex:gmail:single-test:v1:" + connection_id).encode("ascii"))
    return "Vindex-Test " + digest.hexdigest()[:12]


def _spent(row):
    # An unrecognized value at this key must not reopen the one-message budget.
    return READ_MARKER in row["cursor"]


def _enabled_target(core, uid, cid):
    gmail = core.configs.get("gmail")
    return (uid == os.getenv("VINDEX_MAILBOX_CONNECT_ONLY_USER_ID")
            and cid == os.getenv("VINDEX_MAILBOX_SINGLE_TEST_CONNECTION_ID")
            and os.getenv("VINDEX_MAILBOX_POLL_ENABLED", "0") == "0"
            and gmail is not None and gmail.enabled)


def matches_owned_gmail(row, uid, cid, mailbox):
    # SQL154 makes (user_id, provider, account_id) unique across reconsents.
    return (row is not None and row["id"] == cid and row["user_id"] == uid and row["provider"] == "gmail"
            and isinstance(mailbox, str) and bool(mailbox) and row["account_id"] == mailbox.casefold()
            and row["mailbox"] == row["account_id"] and row["selection"].get("kind") == "label"
            and bool(row["selection"].get("id")) and row["selection"].get("allow_processing") is False
            and set(row["granted_scopes"]) == {"openid", "email", GMAIL_SCOPE})


def single_test_available(core, context, row):
    uid, cid = context.actor.user_id, row["id"]
    return (row["state"] == "ACTIVE" and _enabled_target(core, uid, cid)
            and matches_owned_gmail(row, uid, cid, context.verified_email))


async def _eligible(core, context, cid, mailbox):
    uid = context.actor.user_id
    if not _enabled_target(core, uid, cid) or not await context.recheck(context.actor):
        raise MailboxSecurityError("MAILBOX_TEST_UNAVAILABLE")
    row = await core.repository.get_connection(uid, cid)
    if not matches_owned_gmail(row, uid, cid, mailbox):
        raise MailboxSecurityError("MAILBOX_TEST_UNAVAILABLE")
    if row["state"] == "REAUTH_REQUIRED":
        raise MailboxSecurityError("MAILBOX_CONSENT_REQUIRED")
    if row["state"] != "ACTIVE":
        raise MailboxSecurityError("MAILBOX_TEST_UNAVAILABLE")
    return row


def _fresh(timestamp):
    if not isinstance(timestamp, str):
        return False
    parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    return parsed.tzinfo is not None and parsed > datetime.now(timezone.utc)


def _same_lease(row, version, owner):
    if row["version"] != version or row["lease_owner"] != owner or not _fresh(row["lease_until"]):
        raise MailboxSecurityError("MAILBOX_TEST_UNAVAILABLE")


async def single_test_status(core, context, cid, verified_mailbox):
    cid = str(UUID(str(cid)))
    row = await _eligible(core, context, cid, verified_mailbox)
    return {"state": "used" if _spent(row) else "ready", "subject": single_test_subject(cid)}


async def read_single_test(core, context, cid, verified_mailbox, *, transport=None):
    cid = str(UUID(str(cid)))
    repo, uid = core.repository, context.actor.user_id
    row = await _eligible(core, context, cid, verified_mailbox)
    if _spent(row):
        raise MailboxSecurityError("MAILBOX_TEST_USED")
    if not _fresh(row["token_expires_at"]):
        # Exactly one attempt on this click; the credential service serializes
        # rotations and validates the stored grant before publishing new tokens.
        await core.service(context.recheck).refresh(context.actor, cid)
        row = await _eligible(core, context, cid, verified_mailbox)
        if _spent(row):
            raise MailboxSecurityError("MAILBOX_TEST_USED")
        if not _fresh(row["token_expires_at"]):
            raise MailboxSecurityError("MAILBOX_REFRESH_REQUIRED")

    owner = str(uuid4())
    claimed = await repo.claim(uid, cid, row["version"], owner)
    version = claimed["version"]
    try:
        current = await _eligible(core, context, cid, verified_mailbox)
        _same_lease(current, version, owner)
        if _spent(current):
            raise MailboxSecurityError("MAILBOX_TEST_USED")
        binding = TokenContext(uid, cid, "gmail", "credentials")
        tokens = json.loads(core.cipher.decrypt(current["credential_envelope"], binding))
        reader = GmailTestMessageReader(tokens["access_token"], transport=transport)
        expected = single_test_subject(cid)
        candidate = await reader.find(current["mailbox"], current["selection"]["id"], expected)
        # No body has been requested. Only the holder of this live lease and
        # exact cursor revision may consume the one opportunity to request it.
        current = await _eligible(core, context, cid, verified_mailbox)
        _same_lease(current, version, owner)
        cursor = current["cursor"]
        try:
            marked = await repo.commit_page(uid, cid, version, owner, cursor, {**cursor, READ_MARKER: True}, [])
        except MailboxUnavailable:
            # The DB may have accepted the reservation. Never fetch a body
            # without its acknowledgement or redo a write after an unknown result.
            raise MailboxSecurityError("MAILBOX_TEST_OUTCOME_UNKNOWN") from None
        version = marked["version"]
        try:
            current = await _eligible(core, context, cid, verified_mailbox)
            _same_lease(current, version, owner)
            if current["cursor"].get(READ_MARKER) is not True:
                raise MailboxSecurityError("MAILBOX_TEST_UNAVAILABLE")
            message = await reader.read(candidate)
            current = await _eligible(core, context, cid, verified_mailbox)
            _same_lease(current, version, owner)
            if (not isinstance(message, dict) or message.get("subject") != expected
                    or not isinstance(message.get("text"), str) or not message["text"]):
                raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
            return {"subject": expected, "text": message["text"]}
        except Exception:
            # The reservation is permanent even if a provider response or its
            # delivery was lost. No response details or content are persisted.
            raise MailboxSecurityError("MAILBOX_TEST_OUTCOME_UNKNOWN") from None
    finally:
        try:
            await repo.release(uid, cid, version, owner)
        except Exception:
            # On an uncertain CAS or concurrent disconnect, the old version
            # cannot clear a newer lease. The DB lease expires on its own.
            pass
