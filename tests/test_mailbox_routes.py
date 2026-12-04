"""Local FastAPI/auth SDK/provider/RPC doubles only; NOT real Auth or mailbox proof."""
import ast
import base64
import copy
import json
import re
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

import routers.mailboxes as routes
import shared.mailbox_runtime as config
from shared.mailbox_security import GMAIL_SCOPE, MailboxOAuthService, OAuthConfig, TokenCipher
from shared.mailbox_runtime import load_runtime
from tests.test_mailbox_security import UID, OTHER_UID, MAIL, ACCESS, REFRESH, CredentialRepositoryDouble


@pytest.fixture
def app_client(monkeypatch):
    monkeypatch.setenv("VINDEX_MAILBOX_ENABLED", "1")
    monkeypatch.setenv("VINDEX_MAILBOX_CONNECT_ONLY_USER_ID", UID)
    state = {"sdk_uid": UID, "sdk_error": False, "permission": True, "sdk_calls": 0}
    repo, calls = CredentialRepositoryDouble(), []

    def fresh_get_user(bearer):
        state["sdk_calls"] += 1
        if state["sdk_error"]:
            raise RuntimeError("private SDK response must not escape")
        return SimpleNamespace(user=SimpleNamespace(id=state["sdk_uid"],
            email=state.get("sdk_email", "founder@example.invalid"),
            email_confirmed_at=state.get("sdk_email_confirmed_at")))

    supa = SimpleNamespace(auth=SimpleNamespace(get_user=fresh_get_user))
    monkeypatch.setattr(routes, "_get_supa", lambda: supa)

    async def current():
        # Simulates the pre-existing dependency result; the NEW route must still
        # require fresh SDK confirmation and never rely on this result alone.
        return {"user_id": UID, "email": "founder@example.invalid"}

    def require(feature):
        assert feature == "multi_agent"
        async def check(*, user):
            if not state["permission"]:
                from fastapi import HTTPException
                raise HTTPException(403)
            return user
        return check

    monkeypatch.setattr(routes.PermissionService, "require", require)
    cfg = OAuthConfig("gmail", "synthetic-client", "synthetic-client-secret",
                      "https://vindex.example.invalid/api/mailboxes/gmail/callback", True)
    cipher = TokenCipher({"k1": b"1" * 32}, "k1")

    def provider(request):
        calls.append(request)
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": ACCESS, "refresh_token": REFRESH,
                                             "scope": "openid email " + GMAIL_SCOPE, "token_type": "Bearer", "expires_in": 3600})
        if request.url == "https://openidconnect.googleapis.com/v1/userinfo":
            assert request.headers["Authorization"] == "Bearer " + ACCESS
            return httpx.Response(200, json={"sub":"fixture-google-sub", "email":MAIL, "email_verified":True})
        if request.url.path.endswith("/labels"):
            return httpx.Response(200,json={"labels":[{"id":SELECTION["id"],"name":"Vindex-Test","type":"user"}]})
        assert str(request.url) == "https://gmail.googleapis.com/gmail/v1/users/me/profile"
        return httpx.Response(200, json={"emailAddress": MAIL, "historyId": "12345"})

    core = SimpleNamespace(repository=repo, cipher=cipher, configs={"gmail":cfg}, service=lambda authorize: MailboxOAuthService(
        repo, cipher, {"gmail": cfg}, authorize, transport=httpx.MockTransport(provider)))
    monkeypatch.setattr(routes, "load_runtime", lambda _: core)
    app = FastAPI()
    app.state.limiter = routes.limiter
    app.dependency_overrides[routes.get_current_user] = current
    app.dependency_overrides[routes.runtime] = lambda: core
    routes.limiter.reset()  # Existing public test-isolation API; limits stay active.
    routes.install_routes(app)
    with TestClient(app) as client:
        yield client, state, repo, calls
    routes.limiter.reset()


HEADERS = {"Authorization": "Bearer synthetic-user-token-A"}
SELECTION = {"kind": "label", "id": "SyntheticLabel_1", "allow_processing": False}


def connect(client, headers=HEADERS):
    result = client.post("/api/mailboxes/gmail/connect", json={"mailbox": MAIL, "selection": SELECTION}, headers=headers)
    assert result.status_code == 200, result.text
    return parse_qs(urlsplit(result.json()["authorization_url"]).query)["state"][0]


def linked(client):
    state = connect(client)
    receipt = google_receipt(client, state)
    result = client.post("/api/mailboxes/gmail/complete", json={"receipt": receipt}, headers=HEADERS)
    assert result.status_code == 200, result.text
    return result.json()["connection_id"]


def google_receipt(client, state):
    response = client.post("/api/mailboxes/gmail/callback", data={"state": state, "code": "synthetic-code"},
                           headers={"Origin": "https://accounts.google.com"})
    assert response.status_code == 200 and state not in response.text and "synthetic-code" not in response.text
    return re.search(r'name="vindex-mailbox-receipt" content="([A-Za-z0-9:_-]+)"', response.text)[1]


def test_actual_router_connect_callback_status_refresh_disconnect_is_sanitized(app_client):
    client, state, repo, calls = app_client
    cid = linked(client)
    result = client.get("/api/mailboxes/connections/" + cid, headers=HEADERS)
    assert result.status_code == 200 and result.json()["mailbox"] == MAIL
    assert set(result.json()) == {"connection_id", "provider", "mailbox", "state", "version",
                                  "selection", "content_processing_allowed", "source_freshness", "sync_started", "sync_configured", "last_successful_check"}
    assert result.json()["source_freshness"] == "UNKNOWN" and result.json()["sync_started"] is False
    assert result.json()['sync_configured'] is False and result.json()['last_successful_check'] is None
    assert ACCESS not in result.text and REFRESH not in result.text and "mbx1:" not in result.text
    listing = client.get("/api/mailboxes/connections", headers=HEADERS)
    assert listing.status_code == 200 and listing.json()["connections"][0] == result.json()
    assert listing.json()["providers"] == [{"provider":"gmail","configured":True,"readonly":True,"content_processing_allowed":False},
                                           {"provider":"microsoft","configured":False,"readonly":True,"content_processing_allowed":False}]
    refreshed = client.post("/api/mailboxes/connections/" + cid + "/refresh", headers=HEADERS)
    assert refreshed.status_code == 200 and refreshed.json()["refreshed"] is True
    removed = client.post("/api/mailboxes/connections/" + cid + "/disconnect", headers=HEADERS)
    assert removed.status_code == 200 and removed.json()["credentials_removed"] is True
    assert removed.json()["provider_grant_revoked"] is False
    assert repo.current(UID, cid)["credential_envelope"] is None
    assert state["sdk_calls"] >= 10 and len(calls) == 5  # token, UserInfo, Gmail profile, labels, explicit refresh
    assert all("no-store" in r.headers["cache-control"] for r in (result, refreshed, removed))


@pytest.mark.parametrize("mutation", ["sdk_error", "wrong_uid", "permission"])
def test_global_auth_fallback_result_cannot_bypass_fresh_sdk_or_capability(app_client, mutation):
    client, state, repo, calls = app_client
    if mutation == "sdk_error":
        state["sdk_error"] = True
    elif mutation == "wrong_uid":
        state["sdk_uid"] = OTHER_UID
    else:
        state["permission"] = False
    response = client.post("/api/mailboxes/gmail/connect", json={"mailbox": MAIL, "selection": SELECTION}, headers=HEADERS)
    assert response.status_code == 403 and not repo.states and not calls
    assert "private SDK" not in response.text and response.headers["cache-control"] == "no-store"


def test_missing_bearer_never_uses_sdk_or_creates_state(app_client):
    client, state, repo, calls = app_client
    result = client.post("/api/mailboxes/gmail/connect", json={"mailbox": MAIL, "selection": SELECTION})
    assert result.status_code == 401 and state["sdk_calls"] == 0
    assert not repo.states and not calls


@pytest.mark.parametrize("admitted", [None, "", OTHER_UID, UID + "," + OTHER_UID, "all"])
def test_single_account_required_even_with_valid_sdk_and_capability(app_client, monkeypatch, admitted):
    client, _, repo, calls = app_client
    key = "VINDEX_MAILBOX_CONNECT_ONLY_USER_ID"
    if admitted is None:
        monkeypatch.delenv(key)
    else:
        monkeypatch.setenv(key, admitted)
    denied = client.post("/api/mailboxes/gmail/connect",
                         json={"mailbox": MAIL, "selection": SELECTION}, headers=HEADERS)
    assert denied.status_code == 403
    assert client.get("/api/mailboxes/connections", headers=HEADERS).status_code == 403
    assert not repo.states and not calls


def test_removing_admission_between_connect_and_callback_keeps_state_unused(app_client, monkeypatch):
    client, _, repo, calls = app_client
    state = connect(client)
    body = {"receipt": google_receipt(client, state)}
    monkeypatch.delenv("VINDEX_MAILBOX_CONNECT_ONLY_USER_ID")
    denied = client.post("/api/mailboxes/gmail/complete", json=body, headers=HEADERS)
    assert denied.status_code == 403 and not calls and not repo.links
    monkeypatch.setenv("VINDEX_MAILBOX_CONNECT_ONLY_USER_ID", UID)
    assert client.post("/api/mailboxes/gmail/complete", json=body, headers=HEADERS).status_code == 200


def test_rotated_or_other_session_bearer_cannot_complete_prior_link(app_client):
    client, _, repo, calls = app_client
    state = connect(client)
    result = client.post("/api/mailboxes/gmail/complete", json={"receipt": google_receipt(client, state)},
                         headers={"Authorization": "Bearer synthetic-user-token-B"})
    assert result.status_code == 403 and not calls and not repo.links
    assert len(repo.states) == 1  # mismatched session cannot consume legitimate pending state


@pytest.mark.parametrize("field,value", [("user_id", OTHER_UID), ("endpoint", "https://evil.invalid"),
                                        ("access_token", "synthetic-secret"), ("text", "do not read mail")])
def test_request_fields_cannot_set_actor_provider_url_credentials_or_content(app_client, field, value):
    client, _, repo, calls = app_client
    response = client.post("/api/mailboxes/gmail/connect",
                           json={"mailbox": MAIL, "selection": SELECTION, field: value}, headers=HEADERS)
    assert response.status_code == 422 and value not in response.text
    assert not repo.states and not calls and response.headers["cache-control"] == "no-store"


def test_no_processing_permission_can_be_created_by_connection_body(app_client):
    client, _, repo, calls = app_client
    response = client.post("/api/mailboxes/gmail/connect",
                           json={"mailbox": MAIL, "selection": {**SELECTION, "allow_processing": True}}, headers=HEADERS)
    assert response.status_code == 422 and not repo.states and not calls


def test_callback_bridge_has_no_reflected_code_or_account_and_scrubs_access_log_query(app_client):
    client, _, repo, calls = app_client
    response = client.get("/api/mailboxes/gmail/callback?code=private-synthetic-code&state=private-state")
    assert response.status_code == 200 and "private-synthetic-code" not in response.text
    assert "private-state" not in response.text and MAIL not in response.text
    assert "/v2/app/src/session.js" in response.text
    assert 'href="/app#/podesavanja/integracije"' in response.text
    assert response.headers["referrer-policy"] == "no-referrer" and response.headers["x-frame-options"] == "DENY"
    script = client.get("/api/mailboxes/callback.js")
    assert script.status_code == 200 and "VxSesija.token()" in script.text and "VxApi.send(" in script.text
    assert "history.replaceState" in script.text and "localStorage.setItem" not in script.text
    assert not repo.states and not calls


def test_status_rechecks_sdk_after_repository_await(app_client):
    client, state, repo, _ = app_client
    cid = linked(client)
    original = repo.get_connection
    async def changed(uid, connection):
        result = await original(uid, connection)
        state["sdk_error"] = True
        return result
    repo.get_connection = changed
    result = client.get("/api/mailboxes/connections/" + cid, headers=HEADERS)
    assert result.status_code == 403 and MAIL not in result.text and "mbx1:" not in result.text


def test_existing_rate_guard_rejects_sixth_connect_without_extra_state(app_client):
    client, _, repo, calls = app_client
    statuses = [client.post("/api/mailboxes/gmail/connect", json={"mailbox": MAIL, "selection": SELECTION},
                            headers=HEADERS).status_code for _ in range(6)]
    assert statuses == [200, 200, 200, 200, 200, 429]
    assert len(repo.states) == 5 and not calls


def test_installation_disabled_default_has_no_routes_or_config_reads(monkeypatch):
    names = []
    def lookup(name, default=""):
        names.append(name)
        return default
    monkeypatch.setattr(config.os, "getenv", lookup)
    app = FastAPI()
    routes.install_routes(app)
    assert not any(r.path.startswith("/api/mailboxes") for r in app.routes)
    assert names == ["VINDEX_MAILBOX_ENABLED"]


def test_runtime_disabled_does_not_inspect_private_keys(monkeypatch):
    names = []
    def lookup(name, default=""):
        names.append(name)
        return default
    monkeypatch.setattr(config.os, "getenv", lookup)
    from shared.mailbox_security import MailboxSecurityError
    with pytest.raises(MailboxSecurityError, match="MAILBOX_NOT_CONFIGURED"):
        load_runtime(object())
    assert names == ["VINDEX_MAILBOX_ENABLED"]


def test_runtime_requires_explicit_provider_and_private_strict_key_configuration(monkeypatch):
    values = {"VINDEX_MAILBOX_ENABLED": "1",
              "VINDEX_MAILBOX_TOKEN_KEYS_JSON": json.dumps({"k1": base64.urlsafe_b64encode(b"1" * 32).rstrip(b"=").decode()}),
              "VINDEX_MAILBOX_TOKEN_ACTIVE_KEY_ID": "k1",
              "VINDEX_MAILBOX_GMAIL_ENABLED": "1", "VINDEX_MAILBOX_GMAIL_CLIENT_ID": "synthetic-client",
              "VINDEX_MAILBOX_GMAIL_CLIENT_SECRET": "synthetic-only-secret",
              "VINDEX_MAILBOX_GMAIL_REDIRECT_URI": "https://vindex.example.invalid/api/mailboxes/gmail/callback"}
    monkeypatch.setattr(config.os, "getenv", lambda name, default="": values.get(name, default))
    runtime = load_runtime(object())
    assert set(runtime.configs) == {"gmail"} and "synthetic-only-secret" not in repr(runtime)
    assert runtime.configs["gmail"].enabled is True


def test_actual_app_source_registers_only_through_default_disabled_installer():
    source = Path("api.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "_install_mailbox_routes"]
    assert len(calls) == 1 and len(calls[0].args) == 1 and isinstance(calls[0].args[0], ast.Name) and calls[0].args[0].id == "app"
