"""Authenticated V2 entry points for the private ongoing Inbox reader."""
from uuid import uuid4

import pytest

import routers.mailboxes as routes
from tests.test_mailbox_routes import HEADERS, app_client, linked
from tests.test_mailbox_security import MAIL, UID

GEN = "08232e19-1213-4111-b381-6fbc607517f1"
UTC = "2026-12-04T12:00:00+00:00"


@pytest.fixture
def inbox(app_client, monkeypatch):
    client, auth, _, _ = app_client
    auth.update(sdk_email=MAIL, sdk_email_confirmed_at=UTC)
    cid = linked(client)
    monkeypatch.setattr(routes, "configured_target", lambda: (UID, cid))
    state = {"sub": None, "calls": [], "items": []}

    class Store:
        def __init__(self, supa):
            pass

        async def status(self, uid, connection):
            assert (uid, connection) == (UID, cid)
            return state["sub"]

        async def stop(self, uid, connection):
            assert (uid, connection) == (UID, cid)
            state["calls"].append("pause")
            state["sub"] = None

        async def list_messages(self, uid, connection, before=None):
            assert (uid, connection) == (UID, cid)
            state["calls"].append("list")
            if before:
                assert before == {"received_at": UTC, "message_id": f"{19:064x}"}
                return state["items"][20:]
            return state["items"][:21]

    class Worker:
        def __init__(self, supa, runtime):
            pass

        async def activate(self, uid, connection, email, recheck):
            assert (uid, connection, email) == (UID, cid, MAIL)
            assert await recheck()
            state["calls"].append("enable")
            state["sub"] = {"generation": GEN, "issue": None, "last_checked_at": None, "skipped_count": 0}
            return state["sub"]

        def open_preview(self, uid, connection, generation, key, envelope):
            assert (uid, connection, generation, envelope) == (UID, cid, GEN, "encrypted")
            return {"subject": "Synthetic", "text": "synthetic-test-body", "availability": "full"}

    monkeypatch.setattr(routes, "InboxStore", Store)
    monkeypatch.setattr(routes, "InboxWorker", Worker)
    return client, f"/api/mailboxes/connections/{cid}/inbox-auto", cid, state, auth


def test_private_status_discovery_and_explicit_control(inbox):
    c, path, cid, s, _ = inbox
    base = "/api/mailboxes/connections"
    assert "inbox_auto_connection_id" not in c.get(base, headers=HEADERS).json()
    assert "inbox_auto_connection_id" not in c.get(base + "?single_test=1", headers=HEADERS).json()
    assert c.get(base + "?inbox_auto=1", headers=HEADERS).json()["inbox_auto_connection_id"] == cid
    assert c.get(path, headers=HEADERS).json() == {
        "state": "off", "last_checked_at": None, "issue": None, "skipped_count": 0}
    assert not s["calls"]
    assert c.post(path, headers=HEADERS, json={"action": "enable"}).json()["state"] == "active"
    s["sub"]["issue"] = "history_expired"
    assert c.get(path, headers=HEADERS).json()["issue"] == "history_gap"
    assert c.post(path, headers=HEADERS, json={"action": "pause"}).json()["state"] == "off"
    assert s["calls"] == ["enable", "pause"]
    assert c.get(path + "/messages", headers=HEADERS).status_code == 409


@pytest.mark.parametrize("bad", [
    {"headers": {"Origin": "https://other.example.invalid"}},
    {"headers": {"Sec-Fetch-Site": "cross-site"}}, {"params": {"action": "enable"}},
    {"json": {"action": "enable", "mailbox": MAIL}}, {"json": {"action": "other"}},
    {"content": '{"action":"pause","action":"enable"}', "headers": {"Content-Type": "application/json"}},
])
def test_invalid_controls_do_not_begin_monitoring(inbox, bad):
    c, path, _, s, _ = inbox
    opts = dict(bad)
    headers = {**HEADERS, **opts.pop("headers", {})}
    if "content" not in opts:
        opts.setdefault("json", {"action": "enable"})
    assert c.post(path, headers=headers, **opts).status_code in (400, 403)
    assert not s["calls"]


def test_owner_only_and_zero_email_reads_for_unavailable_route(inbox):
    c, path, cid, s, auth = inbox
    assert c.get(path.replace(cid, str(uuid4())), headers=HEADERS).status_code == 403
    assert c.get(path).status_code == 401
    auth["sdk_email"] = "other@example.invalid"
    assert c.get(path, headers=HEADERS).status_code == 403
    assert c.post(path, headers=HEADERS, json={"action":"enable"}).status_code == 403
    assert not s["calls"]


def test_previews_require_explicit_request_and_owner_generation_bound_page(inbox):
    c, path, _, s, _ = inbox
    assert c.post(path, headers=HEADERS, json={"action":"enable"}).is_success
    s["items"] = [{"message_id": f"{n:064x}", "received_at": UTC, "generation": GEN, "envelope": "encrypted"}
                  for n in range(21)]
    detail = path + "/messages"
    assert c.get(detail + "?cursor=invalid", headers=HEADERS).status_code == 400
    assert c.get(detail + "?bad=x", headers=HEADERS).status_code == 400
    assert s["calls"] == ["enable"]
    first = c.get(detail, headers=HEADERS)
    assert first.is_success and "no-store" in first.headers["Cache-Control"]
    page = first.json()
    assert len(page["messages"]) == 20 and page["messages"][0] == {
        "subject":"Synthetic", "text":"synthetic-test-body", "availability":"text", "received_at":UTC}
    assert GEN not in page["next_cursor"] and s["items"][19]["message_id"] not in page["next_cursor"]
    second = c.get(detail, params={"cursor":page["next_cursor"]}, headers=HEADERS).json()
    assert len(second["messages"]) == 1 and second["next_cursor"] is None
    s["sub"]["generation"] = str(uuid4())
    assert c.get(detail, params={"cursor":page["next_cursor"]}, headers=HEADERS).status_code == 400
