"""Authenticated HTTP boundary, separate from the Gmail reader and lease tests."""
import pytest

import routers.mailboxes as routes
from shared.mailbox_security import MailboxSecurityError
from tests.test_mailbox_routes import HEADERS, app_client, linked
from tests.test_mailbox_security import MAIL, OTHER_UID

CID = "00000000-0000-4000-8000-000000000033"
PATH = f"/api/mailboxes/connections/{CID}/test-message"


@pytest.fixture
def single_route(app_client, monkeypatch):
    client, auth, repo, oauth = app_client
    auth.update(sdk_email=MAIL.swapcase(), sdk_email_confirmed_at="2026-01-01T00:00:00Z")
    calls = []
    subject = routes.single_test_subject(CID)
    async def read(core, context, cid, verified):
        assert cid == CID and context.pin_email and verified == MAIL
        calls.append("read")
        if auth.get("change_email"):
            auth["sdk_email"] = "changed@example.invalid"
            assert not await context.recheck(context.actor)
            raise MailboxSecurityError("MAILBOX_TEST_UNAVAILABLE")
        if auth.get("reason"):
            raise MailboxSecurityError(auth["reason"])
        return {"subject": subject, "text": "Synthetic test body"}
    async def status(core, context, cid, verified):
        assert context.pin_email and verified == MAIL
        calls.append("status")
        return {"state": "ready", "subject": subject}
    monkeypatch.setattr(routes, "read_single_test", read)
    monkeypatch.setattr(routes, "single_test_status", status)
    return client, auth, calls, subject


def test_status_and_read_are_distinct_and_private(single_route):
    client, _, calls, subject = single_route
    result = client.get(PATH, headers=HEADERS)
    assert result.json() == {"state": "ready", "subject": subject} and calls == ["status"]
    read = client.post(PATH, json={}, headers={**HEADERS, "Origin": "https://vindex.example.invalid",
                                             "Sec-Fetch-Site": "same-origin"})
    assert read.status_code == 200
    assert read.json() == {"state": "read", "subject": subject, "text": "Synthetic test body"}
    assert calls == ["status", "read"]
    assert all("no-store" in r.headers["cache-control"] for r in (result, read))


@pytest.mark.parametrize("reason,expected", [
    ("MAILBOX_TEST_NOT_FOUND", "waiting"), ("MAILBOX_TEST_AMBIGUOUS", "ambiguous"),
    ("MAILBOX_TEST_UNSUPPORTED", "unsupported"), ("MAILBOX_TEST_MISMATCH", "unsupported"),
    ("MAILBOX_TEST_USED", "used")])
def test_noncontent_outcomes(single_route, reason, expected):
    client, auth, _, subject = single_route
    auth["reason"] = reason
    assert client.post(PATH, headers=HEADERS, json={}).json() == {"state": expected, "subject": subject}


def test_lost_result_is_not_reported_as_retryable_or_returned(single_route):
    client, auth, _, _ = single_route
    auth["reason"] = "MAILBOX_TEST_OUTCOME_UNKNOWN"
    response = client.post(PATH, headers=HEADERS, json={})
    assert response.status_code == 503
    assert set(response.json()) == {"detail"}


@pytest.mark.parametrize("options", [
    {"json":{"message_id":"arbitrary"}}, {"json":[]}, {"content":"{}"},
    {"content":b"x"*16385,"headers":{"Content-Type":"application/json"}},
    {"json":{},"params":{"message":"arbitrary"}}, {"json":{},"headers":{"Sec-Fetch-Site":"cross-site"}},
    {"json":{},"headers":{"Origin":"https://other.example.invalid"}}])
def test_browser_cannot_select_messages_or_read_cross_site(single_route, options):
    client, _, calls, _ = single_route
    options = dict(options)
    headers = {**HEADERS, **options.pop("headers", {})}
    response = client.post(PATH, **options, headers=headers)
    assert response.status_code in (400, 403) and not calls


@pytest.mark.parametrize("change", [{"sdk_uid": OTHER_UID}, {"sdk_error": True}, {"permission": False},
                                   {"sdk_email_confirmed_at": None}])
def test_denial_precedes_message_operations(single_route, change):
    client, auth, calls, _ = single_route
    auth.update(change)
    assert client.post(PATH, json={}, headers=HEADERS).status_code == 403 and not calls


def test_account_change_cannot_survive_recheck(single_route):
    client, auth, _, _ = single_route
    auth["change_email"] = True
    assert client.post(PATH, json={}, headers=HEADERS).status_code == 403


def test_status_listing_only_advertises_explicit_opt_in_to_new_clients(app_client, monkeypatch):
    client, auth, _, _ = app_client
    auth.update(sdk_email=MAIL, sdk_email_confirmed_at="2026-01-01T00:00:00Z")
    cid = linked(client)
    path = "/api/mailboxes/connections"
    def listing(**params):
        r = client.get(path, params=params, headers=HEADERS)
        assert r.status_code == 200
        return r.json()
    assert "single_test_connection_id" not in listing(single_test="1")
    monkeypatch.setenv("VINDEX_MAILBOX_SINGLE_TEST_CONNECTION_ID", cid)
    assert "single_test_connection_id" not in listing()
    assert listing(single_test="1")["single_test_connection_id"] == cid
    auth["sdk_email"] = "other@example.invalid"
    assert "single_test_connection_id" not in listing(single_test="1")
