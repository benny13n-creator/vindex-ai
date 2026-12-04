"""One-click admission, revocation and one-shot CAS with a simulated Gmail reader."""
import asyncio
import copy
import json
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest

from shared import mailbox_single_test as single
from shared.mailbox_repository import MailboxConflict, MailboxUnavailable
from shared.mailbox_security import GMAIL_SCOPE, MailboxSecurityError, TokenCipher, TokenContext
from tests.test_mailbox_repository import CID, UID, row


MAIL = "founder-mailbox@example.invalid"
LABEL = "Label_Synthetic"


def stamp(seconds):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


class LeaseStore:
    """Small CAS double. SQL154 itself is exercised by the existing native lab."""
    def __init__(self, record):
        self.row = record
        self.lose_ack = False

    async def get_connection(self, uid, cid):
        if self.row["user_id"] == uid and self.row["id"] == cid:
            return copy.deepcopy(self.row)

    async def claim(self, uid, cid, version, owner):
        if (uid != self.row["user_id"] or cid != self.row["id"] or self.row["state"] != "ACTIVE"
                or version != self.row["version"] or self.row["lease_owner"] is not None):
            raise MailboxConflict()
        self.row.update(lease_owner=owner, lease_until=stamp(60), version=version + 1)
        return copy.deepcopy(self.row)

    def check(self, uid, cid, version, owner):
        if (uid != self.row["user_id"] or cid != self.row["id"] or version != self.row["version"]
                or owner != self.row["lease_owner"] or self.row["state"] != "ACTIVE"):
            raise MailboxConflict()

    async def commit_page(self, uid, cid, version, owner, old_cursor, new_cursor, receipts):
        self.check(uid, cid, version, owner)
        assert old_cursor == self.row["cursor"] and receipts == []
        assert new_cursor == {**old_cursor, single.READ_MARKER: True}
        self.row.update(cursor=copy.deepcopy(new_cursor), version=version + 1)
        if self.lose_ack:
            raise MailboxUnavailable()
        return copy.deepcopy(self.row)

    async def release(self, uid, cid, version, owner):
        self.check(uid, cid, version, owner)
        self.row.update(version=version + 1, lease_owner=None, lease_until=None)


@pytest.fixture
def pilot(monkeypatch):
    monkeypatch.setenv("VINDEX_MAILBOX_CONNECT_ONLY_USER_ID", UID)
    monkeypatch.setenv("VINDEX_MAILBOX_SINGLE_TEST_CONNECTION_ID", CID)
    monkeypatch.setenv("VINDEX_MAILBOX_POLL_ENABLED", "0")
    cipher = TokenCipher({"synth": b"1" * 32}, "synth")
    credentials = json.dumps({"access_token": "synthetic-access", "refresh_token": "synthetic-refresh"})
    record = row(granted_scopes=["openid", "email", GMAIL_SCOPE], token_expires_at=stamp(3600),
                 credential_envelope=cipher.encrypt(credentials, TokenContext(UID, CID, "gmail", "credentials")))
    repo = LeaseStore(record)
    ctx = SimpleNamespace(actor=SimpleNamespace(user_id=UID), recheck=AsyncMock(return_value=True))
    service = SimpleNamespace(refresh=AsyncMock())
    core = SimpleNamespace(repository=repo, configs={"gmail": SimpleNamespace(enabled=True)},
                           cipher=cipher, service=Mock(return_value=service))
    message = {"subject": single.single_test_subject(CID), "text": "Synthetic sample body."}
    reader = SimpleNamespace(find=AsyncMock(return_value="synthetic-candidate"), read=AsyncMock(return_value=message))
    make_reader = Mock(return_value=reader)
    monkeypatch.setattr(single, "GmailTestMessageReader", make_reader)
    return SimpleNamespace(repo=repo, core=core, ctx=ctx, reader=reader, make_reader=make_reader,
                           service=service, message=message, args=(core, ctx, CID, MAIL))


def test_subject_and_status_are_stable_without_gmail_or_credential_refresh(pilot):
    status = asyncio.run(single.single_test_status(*pilot.args))
    assert re.fullmatch(r"Vindex-Test [a-f0-9]{12}", status["subject"])
    assert status == {"state": "ready", "subject": single.single_test_subject(UUID(CID))}
    pilot.repo.row["cursor"][single.READ_MARKER] = "unrecognized"
    assert asyncio.run(single.single_test_status(*pilot.args)) == {**status, "state": "used"}
    pilot.make_reader.assert_not_called()
    pilot.service.refresh.assert_not_awaited()


def test_success_reserves_before_body_and_never_stores_subject_or_text(pilot):
    cursor = copy.deepcopy(pilot.repo.row["cursor"])
    async def read(candidate):
        assert candidate == "synthetic-candidate"
        assert pilot.repo.row["cursor"] == {**cursor, single.READ_MARKER: True}
        return pilot.message
    pilot.reader.read.side_effect = read
    assert asyncio.run(single.read_single_test(*pilot.args, transport="offline-test-transport")) == pilot.message
    pilot.make_reader.assert_called_once_with("synthetic-access", transport="offline-test-transport")
    pilot.reader.find.assert_awaited_once_with(MAIL, LABEL, pilot.message["subject"])
    assert pilot.repo.row["lease_owner"] is None and "last_successful_check" not in pilot.repo.row["cursor"]
    assert all(value not in json.dumps(pilot.repo.row) for value in pilot.message.values())
    with pytest.raises(MailboxSecurityError, match="^MAILBOX_TEST_USED$"):
        asyncio.run(single.read_single_test(*pilot.args))
    pilot.reader.read.assert_awaited_once()


@pytest.mark.parametrize("fault", ["MAILBOX_TEST_NOT_FOUND", "MAILBOX_TEST_AMBIGUOUS", "MAILBOX_TEST_UNSUPPORTED"])
def test_discovery_refusal_can_be_corrected_without_spending_budget(pilot, fault):
    pilot.reader.find.side_effect = MailboxSecurityError(fault)
    with pytest.raises(MailboxSecurityError, match=fault):
        asyncio.run(single.read_single_test(*pilot.args))
    pilot.reader.read.assert_not_awaited()
    assert pilot.repo.row["lease_owner"] is None and single.READ_MARKER not in pilot.repo.row["cursor"]
    pilot.reader.find.side_effect = None
    assert asyncio.run(single.read_single_test(*pilot.args)) == pilot.message


def test_overlapping_clicks_can_issue_only_one_body_request(pilot):
    async def both():
        searching, finish_search = asyncio.Event(), asyncio.Event()
        async def find(*args):
            searching.set()
            await finish_search.wait()
            return "one-message"
        pilot.reader.find.side_effect = find
        first = asyncio.create_task(single.read_single_test(*pilot.args))
        await asyncio.wait_for(searching.wait(), 2)
        try:
            with pytest.raises(MailboxConflict):
                await single.read_single_test(*pilot.args)
        finally:
            finish_search.set()
        assert await first == pilot.message
    asyncio.run(both())
    pilot.reader.read.assert_awaited_once()


@pytest.mark.parametrize("failure", ["unknown-db-ack", "provider-timeout", "message-disappeared", "revoked-during-body"])
def test_ambiguous_or_late_error_fails_closed_without_repeating_the_body(pilot, failure):
    if failure == "unknown-db-ack":
        pilot.repo.lose_ack = True
    elif failure == "provider-timeout":
        pilot.reader.read.side_effect = TimeoutError()
    elif failure == "message-disappeared":
        pilot.reader.read.side_effect = MailboxSecurityError("MAILBOX_TEST_NOT_FOUND")
    else:
        async def revoked(candidate):
            pilot.repo.row.update(state="REVOKED", lease_owner=None, version=pilot.repo.row["version"] + 1)
            return pilot.message
        pilot.reader.read.side_effect = revoked
    with pytest.raises(MailboxSecurityError, match="^MAILBOX_TEST_OUTCOME_UNKNOWN$"):
        asyncio.run(single.read_single_test(*pilot.args))
    assert pilot.repo.row["cursor"][single.READ_MARKER] is True
    if failure == "revoked-during-body":
        # Normal reconsent keeps this cursor and connection id.
        pilot.repo.row["state"] = "ACTIVE"
    with pytest.raises(MailboxSecurityError, match="^MAILBOX_TEST_USED$"):
        asyncio.run(single.read_single_test(*pilot.args))
    assert pilot.reader.read.await_count == int(failure != "unknown-db-ack")


@pytest.mark.parametrize("invalid", ["different-user", "different-mailbox", "noncanonical-account", "poll-on",
                                     "processing-on", "broad-scope", "auth-lost", "revoked", "reauth",
                                     "unset-pilot", "other-pilot"])
def test_ineligible_connection_never_reaches_gmail(pilot, invalid, monkeypatch):
    row_ = pilot.repo.row
    if invalid == "different-user":
        monkeypatch.setenv("VINDEX_MAILBOX_CONNECT_ONLY_USER_ID", CID)
    elif invalid == "unset-pilot":
        monkeypatch.delenv("VINDEX_MAILBOX_SINGLE_TEST_CONNECTION_ID")
    elif invalid == "other-pilot":
        monkeypatch.setenv("VINDEX_MAILBOX_SINGLE_TEST_CONNECTION_ID", UID)
    elif invalid == "different-mailbox":
        row_["mailbox"] = "another@example.invalid"
    elif invalid == "noncanonical-account":
        row_["mailbox"] = row_["account_id"] = MAIL.upper()
    elif invalid == "poll-on":
        monkeypatch.setenv("VINDEX_MAILBOX_POLL_ENABLED", "1")
    elif invalid == "processing-on":
        row_["selection"]["allow_processing"] = True
    elif invalid == "broad-scope":
        row_["granted_scopes"].append("profile")
    elif invalid == "auth-lost":
        pilot.ctx.recheck.return_value = False
    else:
        row_["state"] = "REVOKED" if invalid == "revoked" else "REAUTH_REQUIRED"
    with pytest.raises(MailboxSecurityError):
        asyncio.run(single.read_single_test(*pilot.args))
    pilot.make_reader.assert_not_called()
    pilot.service.refresh.assert_not_awaited()
    assert single.READ_MARKER not in row_["cursor"]


def test_expired_access_is_refreshed_once_only_on_the_explicit_click(pilot):
    pilot.repo.row["token_expires_at"] = stamp(-10)
    assert asyncio.run(single.single_test_status(*pilot.args))["state"] == "ready"
    pilot.service.refresh.assert_not_awaited()
    async def refresh(actor, cid):
        assert actor == pilot.ctx.actor and cid == CID
        pilot.repo.row["token_expires_at"] = stamp(3600)
    pilot.service.refresh.side_effect = refresh
    assert asyncio.run(single.read_single_test(*pilot.args)) == pilot.message
    pilot.service.refresh.assert_awaited_once()


def test_revoke_before_reservation_prevents_body_read(pilot):
    async def revoked(*args):
        pilot.repo.row["state"] = "REVOKED"
        return "synthetic-candidate"
    pilot.reader.find.side_effect = revoked
    with pytest.raises(MailboxSecurityError):
        asyncio.run(single.read_single_test(*pilot.args))
    pilot.reader.read.assert_not_awaited()
    assert single.READ_MARKER not in pilot.repo.row["cursor"]
