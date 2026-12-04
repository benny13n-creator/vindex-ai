"""Offline crypto/OAuth contracts only; no real consent, token, mailbox or DB."""
import asyncio
import copy
import hashlib
import json
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from shared.mailbox_security import (
    GMAIL_SCOPE, MICROSOFT_SCOPE, MailboxOAuthService, MailboxSecurityError,
    OAuthConfig, ServerActor, TokenCipher, TokenContext,
)

UID = "00000000-0000-4000-8000-000000000001"
OTHER_UID = "00000000-0000-4000-8000-000000000002"
ACTOR = ServerActor(UID, "synthetic-session-A")
MAIL = "founder-mailbox@example.invalid"
ACCESS = "synthetic-only-access"
REFRESH = "synthetic-only-refresh"
GMAIL_GRANT = "openid email " + GMAIL_SCOPE


def run(coro):
    return asyncio.run(coro)


def cipher():
    return TokenCipher({"k1": b"1" * 32}, "k1")


class RepositoryDouble:
    """Atomicity simulation for service protocol tests, never a DB proof."""

    def __init__(self):
        self.states, self.connections, self.links = {}, {}, []
        self.mutate_ack = None
        self.on_lookup = None

    async def begin_oauth(self, state_hash, user_id, session_hash, provider, verifier_envelope,
                          expected_account, redirect_uri, selection, expires_at):
        row = dict(state_hash=state_hash, user_id=user_id, session_hash=session_hash,
                   provider=provider, verifier_envelope=verifier_envelope, expected_account=expected_account,
                   redirect_uri=redirect_uri, selection=copy.deepcopy(selection), expires_at=expires_at,
                   created_at=datetime.now(timezone.utc).isoformat())
        self.states[state_hash] = row
        return copy.deepcopy(row)

    async def consume_oauth(self, state_hash, user_id, session_hash, provider):
        row = self.states.get(state_hash)
        if not row or (row["user_id"], row["session_hash"], row["provider"]) != (user_id, session_hash, provider):
            raise MailboxSecurityError("MAILBOX_STATE_INVALID")
        del self.states[state_hash]
        return copy.deepcopy(row)

    async def get_by_account(self, uid, provider, account_id):
        if self.on_lookup:
            self.on_lookup()
        return copy.deepcopy(self.connections.get((uid, provider, account_id)))

    async def link_connection(self, record, expected_version=None):
        self.links.append((copy.deepcopy(record), expected_version))
        result = {**record, "state": "ACTIVE", "version": (expected_version or 0) + 1}
        if self.mutate_ack:
            self.mutate_ack(result)
        self.connections[(record["user_id"], record["provider"], record["account_id"])] = result
        return copy.deepcopy(result)


def setup(provider="gmail", *, enabled=True, response_mutation=None, authorizer=None, profile_mutation=None,
          identity_mutation=None):
    repo, secret, calls = RepositoryDouble(), cipher(), []
    active = {"allowed": True}

    def transport(request):
        calls.append(request)
        if request.url.path.endswith("/token"):
            result = {"access_token": ACCESS, "refresh_token": REFRESH, "token_type": "Bearer",
                      "expires_in": 3600, "scope": GMAIL_GRANT if provider == "gmail" else "Mail.Read openid email offline_access"}
            if response_mutation:
                response_mutation(result)
            return httpx.Response(200, json=result)
        if request.url == "https://openidconnect.googleapis.com/v1/userinfo":
            result = {"sub": "synthetic-principal-A", "email": MAIL, "email_verified": True}
            if identity_mutation:
                identity_mutation(result)
            return httpx.Response(200, json=result)
        if request.url.path.endswith("/labels"):
            return httpx.Response(200, json={"labels":[{"id":selection["id"],"name":"Synthetic Mail Test","type":"user"}]})
        result = ({"emailAddress": MAIL, "historyId": "12345"} if provider == "gmail"
                  else {"sub": "synthetic-principal-A", "email": "tester@example.invalid"})
        if profile_mutation:
            profile_mutation(result)
        return httpx.Response(200, json=result)

    config = OAuthConfig(provider, "synthetic-client-id", "synthetic-client-secret",
                         "https://vindex.example.invalid/api/mailboxes/" + provider + "/callback", enabled)
    service = MailboxOAuthService(repo, secret, {provider: config},
                                  authorizer or (lambda actor: active["allowed"]), transport=httpx.MockTransport(transport))
    selection = {"kind": "label" if provider == "gmail" else "folder", "id": "synthetic-incoming", "allow_processing": False}
    return service, repo, secret, calls, active, selection


async def start(service, selection, provider="gmail"):
    result = await service.begin(ACTOR, provider, MAIL if provider == "gmail" else "tester@example.invalid", selection)
    state = parse_qs(urlsplit(result["authorization_url"]).query)["state"][0]
    return result, state


def test_cipher_roundtrip_is_context_bound_randomized_and_does_not_expose_secret():
    c = cipher()
    context = TokenContext(UID, "connection-A", "gmail", "credentials")
    one, two = c.encrypt("synthetic-sensitive-token", context), c.encrypt("synthetic-sensitive-token", context)
    assert one != two and one.startswith("mbx1:k1:")
    assert c.decrypt(one, context) == "synthetic-sensitive-token"
    assert "synthetic-sensitive-token" not in one + repr(c)


@pytest.mark.parametrize("field,value", [
    ("user_id", OTHER_UID), ("connection_id", "connection-B"),
    ("provider", "microsoft"), ("kind", "pkce_verifier"),
])
def test_cipher_rejects_swapped_binding(field, value):
    original = dict(user_id=UID, connection_id="connection-A", provider="gmail", kind="credentials")
    c = cipher()
    encrypted = c.encrypt("synthetic-token", TokenContext(**original))
    with pytest.raises(MailboxSecurityError, match="MAILBOX_TOKEN_UNAVAILABLE"):
        c.decrypt(encrypted, TokenContext(**{**original, field: value}))


@pytest.mark.parametrize("envelope", ["plaintext-token", "enc_v1:k1:abc", "mbx1:unknown:abc",
                                      "mbx1:k1:abc=", "mbx1:k1:!", "", None])
def test_cipher_has_no_plaintext_sentinel_or_legacy_fallback(envelope):
    with pytest.raises(MailboxSecurityError, match="MAILBOX_TOKEN_UNAVAILABLE"):
        cipher().decrypt(envelope, TokenContext(UID, "connection-A", "gmail", "credentials"))


def test_cipher_tamper_and_wrong_key_are_fail_closed_but_explicit_old_key_is_supported():
    ctx = TokenContext(UID, "connection-A", "gmail", "credentials")
    value = cipher().encrypt("synthetic-token", ctx)
    with pytest.raises(MailboxSecurityError):
        TokenCipher({"k1": b"2" * 32}, "k1").decrypt(value, ctx)
    changed = value[:-1] + ("A" if value[-1] != "A" else "B")
    with pytest.raises(MailboxSecurityError):
        cipher().decrypt(changed, ctx)
    rotated = TokenCipher({"k1": b"1" * 32, "k2": b"2" * 32}, "k2")
    assert rotated.decrypt(value, ctx) == "synthetic-token"
    assert rotated.encrypt("new-token", ctx).startswith("mbx1:k2:")


def test_google_callback_receipt_is_sealed_to_pilot_redirect_provider_and_purpose():
    cipher_instance = cipher()
    redirect = "https://vindex.example.invalid/api/mailboxes/gmail/callback"
    kind = "gmail_form_post_receipt"
    context = TokenContext(UID, redirect, "gmail", kind)
    receipt = cipher_instance.encrypt("synthetic-receipt-body", context)
    assert cipher_instance.decrypt(receipt, context) == "synthetic-receipt-body"
    for wrong in (TokenContext(OTHER_UID, redirect, "gmail", kind),
                  TokenContext(UID, redirect + "/", "gmail", kind),
                  TokenContext(UID, redirect, "microsoft", kind),
                  TokenContext(UID, redirect, "gmail", "credentials"),
                  TokenContext(UID, redirect, "gmail", "pkce_verifier")):
        with pytest.raises(MailboxSecurityError, match="MAILBOX_TOKEN_UNAVAILABLE"):
            cipher_instance.decrypt(receipt, wrong)
    with pytest.raises(MailboxSecurityError, match="MAILBOX_TOKEN_UNAVAILABLE"):
        cipher_instance.encrypt("synthetic", TokenContext(UID, redirect, "microsoft", kind))


def test_begin_uses_one_use_hashed_state_pkce_and_server_owned_scope_selection():
    async def scenario():
        service, repo, c, calls, _, selection = setup()
        plan, state = await start(service, selection)
        query = parse_qs(urlsplit(plan["authorization_url"]).query)
        assert query["scope"] == [GMAIL_GRANT] and query["access_type"] == ["offline"]
        assert query["response_mode"] == ["form_post"] and query["response_type"] == ["code"]
        assert query["code_challenge_method"] == ["S256"] and query["include_granted_scopes"] == ["false"]
        assert len(state) == 43 and UID not in state and "synthetic-session" not in state
        state_hash = hashlib.sha256(state.encode()).hexdigest()
        saved = repo.states[state_hash]
        assert saved["selection"] == selection and saved["session_hash"] == ACTOR.session_hash()
        verifier = c.decrypt(saved["verifier_envelope"], TokenContext(UID, state_hash, "gmail", "pkce_verifier"))
        import base64
        assert query["code_challenge"] == [base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()]
        assert len(verifier) == 86 and verifier not in plan["authorization_url"]
        assert not calls
    run(scenario())


@pytest.mark.parametrize("enabled,authorized", [(False, True), (True, False)])
def test_default_deny_config_or_current_actor_has_no_provider_or_store_effect(enabled, authorized):
    service, repo, _, calls, active, selection = setup(enabled=enabled)
    active["allowed"] = authorized
    with pytest.raises(MailboxSecurityError):
        run(service.begin(ACTOR, "gmail", MAIL, selection))
    assert not calls and not repo.states and not repo.links


@pytest.mark.parametrize("uri", ["http://vindex.example.invalid/api/mailboxes/gmail/callback",
                                 "https://user:secret@vindex.example.invalid/api/mailboxes/gmail/callback",
                                 "https://vindex.example.invalid:bad/api/mailboxes/gmail/callback",
                                 "https://vindex.example.invalid/api/mailboxes/gmail/callback?next=evil",
                                 "https://vindex.example.invalid/arbitrary"])
def test_callback_uri_must_be_fixed_https_without_credentials_or_query(uri):
    with pytest.raises(MailboxSecurityError):
        OAuthConfig("gmail", "id", "secret", uri, True).validate()


def test_gmail_callback_links_exact_principal_encrypted_tokens_and_initial_history_once():
    async def scenario():
        service, repo, c, calls, _, selection = setup()
        _, state = await start(service, selection)
        result = await service.callback(ACTOR, "gmail", state, "synthetic-code")
        assert result["mailbox"] == MAIL and result["content_processing_allowed"] is False
        assert [(r.method, str(r.url)) for r in calls] == [
            ("POST", "https://oauth2.googleapis.com/token"),
            ("GET", "https://openidconnect.googleapis.com/v1/userinfo"),
            ("GET", "https://gmail.googleapis.com/gmail/v1/users/me/profile"),
            ("GET", "https://gmail.googleapis.com/gmail/v1/users/me/labels"),
        ]
        assert all(request.headers.get("Authorization") == "Bearer " + ACCESS for request in calls[1:])
        record, expected = repo.links[0]
        assert expected is None and record["cursor"] == {"history_id": "12345", "page_token": None}
        content = json.loads(c.decrypt(record["credential_envelope"], TokenContext(UID, record["id"], "gmail", "credentials")))
        assert content == {"access_token": ACCESS, "refresh_token": REFRESH}
        assert ACCESS not in repr(result) + repr(record) and REFRESH not in repr(result) + repr(record)
        with pytest.raises(MailboxSecurityError, match="MAILBOX_STATE_INVALID"):
            await service.callback(ACTOR, "gmail", state, "synthetic-code")
        assert len(calls) == 4 and len(repo.links) == 1
    run(scenario())


@pytest.mark.parametrize("actor,provider", [(ServerActor(UID, "wrong-synthetic-session"), "gmail"),
                                          (ServerActor(OTHER_UID, "synthetic-session-A"), "gmail"),
                                          (ACTOR, "microsoft")])
def test_callback_wrong_session_user_or_provider_never_exchanges_code(actor, provider):
    async def scenario():
        service, repo, _, calls, _, selection = setup()
        _, state = await start(service, selection)
        with pytest.raises(MailboxSecurityError):
            await service.callback(actor, provider, state, "synthetic-code")
        assert not calls and not repo.links
    run(scenario())


@pytest.mark.parametrize("mutation", [
    lambda p: p.update(emailAddress="other@example.invalid"),
    lambda p: p.update(historyId="not-a-cursor"),
])
def test_wrong_gmail_account_or_profile_never_links(mutation):
    async def scenario():
        service, repo, _, calls, _, selection = setup(profile_mutation=mutation)
        _, state = await start(service, selection)
        with pytest.raises(MailboxSecurityError):
            await service.callback(ACTOR, "gmail", state, "synthetic-code")
        assert len(calls) == 3 and not repo.links
    run(scenario())


@pytest.mark.parametrize("mutation", [
    lambda info: info.pop("sub"),
    lambda info: info.update(sub=""),
    lambda info: info.update(sub="x" * 256),
    lambda info: info.update(sub="bad\nsubject"),
    lambda info: info.pop("email_verified"),
    lambda info: info.update(email_verified=False),
    lambda info: info.update(email_verified="true"),
    lambda info: info.pop("email"),
    lambda info: info.update(email="other@example.invalid"),
])
def test_google_identity_must_be_verified_and_match_pilot_before_mailbox_metadata(mutation):
    async def scenario():
        # Even an apparent matching identity token must never override UserInfo.
        service, repo, _, calls, _, selection = setup(identity_mutation=mutation,
            response_mutation=lambda token: token.update(id_token="ignored.synthetic.jwt"))
        _, state = await start(service, selection)
        with pytest.raises(MailboxSecurityError):
            await service.callback(ACTOR, "gmail", state, "synthetic-code")
        assert len(calls) == 2 and not repo.links
        assert calls[-1].url == "https://openidconnect.googleapis.com/v1/userinfo"
    run(scenario())


@pytest.mark.parametrize("mutation", [
    lambda t: t.update(scope="https://www.googleapis.com/auth/gmail.modify"),
    lambda t: t.update(scope=GMAIL_SCOPE + " https://www.googleapis.com/auth/gmail.send"),
    lambda t: t.update(scope=GMAIL_SCOPE),
    lambda t: t.update(scope=GMAIL_SCOPE + " email"),
    lambda t: t.update(scope=GMAIL_SCOPE + " openid"),
    lambda t: t.update(scope="openid email"),
    lambda t: t.update(scope=GMAIL_GRANT + " profile"),
    lambda t: t.update(scope=GMAIL_GRANT + " https://www.googleapis.com/auth/userinfo.profile"),
    lambda t: t.update(scope=GMAIL_GRANT + " https://www.googleapis.com/auth/gmail.modify"),
    lambda t: t.update(scope=GMAIL_GRANT + " offline_access"),
    lambda t: t.pop("scope"),
    lambda t: t.pop("refresh_token"),
    lambda t: t.update(token_type="MAC"),
    lambda t: t.update(token_type=None),
    lambda t: t.update(expires_in=True),
    lambda t: t.update(expires_in=0),
])
def test_unapproved_scope_or_missing_tokens_never_reaches_mail_profile(mutation):
    async def scenario():
        service, repo, _, calls, _, selection = setup(response_mutation=mutation)
        _, state = await start(service, selection)
        with pytest.raises(MailboxSecurityError):
            await service.callback(ACTOR, "gmail", state, "synthetic-code")
        assert len(calls) == 1 and not repo.links
    run(scenario())


def test_observed_session_revocation_after_provider_and_after_store_lookup_prevents_link():
    async def scenario(point):
        service, repo, _, calls, active, selection = setup()
        _, state = await start(service, selection)
        if point == "lookup":
            repo.on_lookup = lambda: active.update(allowed=False)
        else:
            def deny_actor(actor):
                return len(calls) < 2
            service.authorize = deny_actor
        with pytest.raises(MailboxSecurityError, match="MAILBOX_ACCESS_UNCONFIRMED"):
            await service.callback(ACTOR, "gmail", state, "synthetic-code")
        assert not repo.links
    for point in ("provider", "lookup"):
        run(scenario(point))


def test_reconsent_preserves_existing_checkpoint_and_receipts_instead_of_backfill():
    async def scenario():
        service, repo, _, _, _, selection = setup()
        repo.connections[(UID, "gmail", MAIL)] = {
            "id": "00000000-0000-4000-8000-000000000003", "mailbox": MAIL,
            "selection": selection, "cursor": {"history_id": "10000", "page_token": "oldpage"}, "version": 7,
        }
        _, state = await start(service, selection)
        await service.callback(ACTOR, "gmail", state, "synthetic-code")
        record, expected = repo.links[0]
        assert expected == 7 and record["cursor"] == {"history_id": "10000", "page_token": "oldpage"}
    run(scenario())


def test_scope_filter_change_requires_separate_review():
    async def scenario():
        service, repo, _, _, _, selection = setup()
        repo.connections[(UID, "gmail", MAIL)] = {
            "id": "00000000-0000-4000-8000-000000000003", "mailbox": MAIL,
            "selection": {**selection, "id": "old-label"}, "cursor": {}, "version": 7,
        }
        _, state = await start(service, selection)
        with pytest.raises(MailboxSecurityError, match="MAILBOX_SCOPE_CHANGE_REQUIRES_REVIEW"):
            await service.callback(ACTOR, "gmail", state, "synthetic-code")
        assert not repo.links
    run(scenario())


def test_microsoft_uses_delegated_read_oidc_identity_and_no_application_permissions():
    async def scenario():
        service, repo, c, calls, _, selection = setup("microsoft")
        plan, state = await start(service, selection, "microsoft")
        query = parse_qs(urlsplit(plan["authorization_url"]).query)
        assert set(query["scope"][0].split()) == {MICROSOFT_SCOPE, "openid", "email", "offline_access"}
        result = await service.callback(ACTOR, "microsoft", state, "synthetic-code")
        assert result["initial_sync_required"] is True and result["content_processing_allowed"] is False
        assert calls[1].url == "https://graph.microsoft.com/oidc/userinfo"
        record, _ = repo.links[0]
        assert record["account_id"] == "synthetic-principal-A"
        assert record["cursor"]["delta_link"] is None and record["cursor"]["since"]
        assert json.loads(c.decrypt(record["credential_envelope"], TokenContext(UID, record["id"], "microsoft", "credentials")))["refresh_token"] == REFRESH
    run(scenario())


def test_microsoft_missing_email_fails_closed_instead_of_guessing_username():
    async def scenario():
        service, repo, _, _, _, selection = setup("microsoft", profile_mutation=lambda p: p.pop("email"))
        _, state = await start(service, selection, "microsoft")
        with pytest.raises(MailboxSecurityError, match="MAILBOX_INVALID_ACCOUNT"):
            await service.callback(ACTOR, "microsoft", state, "synthetic-code")
        assert not repo.links
    run(scenario())


@pytest.mark.parametrize("status", [302, 429, 500])
def test_provider_failure_is_terminal_for_state_without_retry_or_fallback(status):
    async def scenario():
        service, repo, _, _, _, selection = setup()
        calls = []
        def failure(request):
            calls.append(request)
            return httpx.Response(status, headers={"Location": "https://wrong.invalid", "content-type": "application/json"},
                                  json={"error": "provider-diagnostic-must-not-escape"})
        service._MailboxOAuthService__transport = httpx.MockTransport(failure)
        _, state = await start(service, selection)
        with pytest.raises(MailboxSecurityError) as caught:
            await service.callback(ACTOR, "gmail", state, "synthetic-code")
        assert len(calls) == 1 and not repo.states and not repo.links
        assert "provider-diagnostic" not in str(caught.value)
    run(scenario())


def test_timeout_and_unknown_store_ack_do_not_become_active_connection():
    async def scenario():
        service, repo, _, _, _, selection = setup()
        def timeout(request):
            raise httpx.ReadTimeout("synthetic-only internal detail")
        service._MailboxOAuthService__transport = httpx.MockTransport(timeout)
        _, state = await start(service, selection)
        with pytest.raises(MailboxSecurityError, match="MAILBOX_PROVIDER_UNAVAILABLE"):
            await service.callback(ACTOR, "gmail", state, "synthetic-code")
        assert not repo.links
        service, repo, _, _, _, selection = setup()
        repo.mutate_ack = lambda r: r.update(state="PAUSED")
        _, state = await start(service, selection)
        with pytest.raises(MailboxSecurityError, match="MAILBOX_STORE_UNAVAILABLE"):
            await service.callback(ACTOR, "gmail", state, "synthetic-code")
    run(scenario())


def test_cipher_payload_budget_keeps_real_envelope_inside_repository_limit():
    c, ctx = cipher(), TokenContext(UID, "connection-A", "gmail", "credentials")
    result = c.encrypt("x" * 20000, ctx)
    assert len(result.split(":")[2]) <= 32768 and c.decrypt(result, ctx) == "x" * 20000
    with pytest.raises(MailboxSecurityError):
        c.encrypt("x" * 20001, ctx)


def test_expired_oauth_state_cannot_reach_token_endpoint():
    async def scenario():
        service, repo, _, calls, _, selection = setup()
        _, state = await start(service, selection)
        repo.states[hashlib.sha256(state.encode()).hexdigest()]["expires_at"] = "2000-01-01T00:00:00Z"
        with pytest.raises(MailboxSecurityError, match="MAILBOX_STATE_INVALID"):
            await service.callback(ACTOR, "gmail", state, "synthetic-code")
        assert not calls and not repo.links
    run(scenario())


def test_gmail_identity_scope_aliases_are_canonical_before_actual_repository_validation():
    async def scenario():
        service, repo, _, _, _, selection = setup(response_mutation=lambda t: t.update(
            scope=GMAIL_SCOPE + " https://www.googleapis.com/auth/userinfo.email openid"))
        _, state = await start(service, selection)
        await service.callback(ACTOR, "gmail", state, "synthetic-code")
        assert repo.links[0][0]["granted_scopes"] == sorted(["email", "openid", GMAIL_SCOPE])
    run(scenario())


def test_account_link_service_uses_real_repository_rpc_shape_without_db_runtime_claim():
    from types import SimpleNamespace
    from shared.mailbox_repository import MailboxRepository, RPC_NAME

    class PostgRESTDouble:
        def __init__(self):
            self.states, self.calls = {}, []
        def rpc(self, name, payload):
            assert name == RPC_NAME
            action, data = payload["p_action"], copy.deepcopy(payload["p_data"])
            self.calls.append((action, data))
            outer = self
            class Query:
                def execute(self):
                    now = datetime.now(timezone.utc).isoformat()
                    if action == "begin_oauth":
                        outer.states[data["state_hash"]] = {**data, "created_at": now}
                        row = outer.states[data["state_hash"]]
                    elif action == "consume_oauth":
                        row = outer.states.pop(data["state_hash"])
                    elif action == "get_by_account":
                        return SimpleNamespace(data={"status": "not_found", "row": None})
                    elif action == "link_connection":
                        assert data.pop("expected_version") is None
                        row = {**data, "state": "ACTIVE", "version": 1, "lease_owner": None,
                               "lease_until": None, "created_at": now, "updated_at": now}
                    else:
                        raise AssertionError("not part of linking contract")
                    return SimpleNamespace(data={"status": "ok", "row": copy.deepcopy(row)})
            return Query()

    async def scenario():
        service, _, _, provider_calls, _, selection = setup()
        postgrest = PostgRESTDouble()
        service.repo = MailboxRepository(postgrest)
        _, state = await start(service, selection)
        result = await service.callback(ACTOR, "gmail", state, "synthetic-code")
        assert result["state"] == "ACTIVE" and result["content_processing_allowed"] is False
        assert [action for action, _ in postgrest.calls] == ["begin_oauth", "consume_oauth", "get_by_account", "link_connection"]
        assert len(provider_calls) == 4 and not postgrest.states
        assert all(ACCESS not in repr(data) and REFRESH not in repr(data) for _, data in postgrest.calls)
    run(scenario())


class CredentialRepositoryDouble(RepositoryDouble):
    def __init__(self):
        super().__init__()
        self.operations = []
        self.fail_save = False
    async def get_connection(self, uid, cid):
        return copy.deepcopy(next((v for (u, _, _), v in self.connections.items() if u == uid and v["id"] == cid), None))
    async def list_connections(self, uid):
        return copy.deepcopy([v for (u, _, _), v in self.connections.items() if u == uid])
    def current(self, uid, cid):
        return next(v for (u, _, _), v in self.connections.items() if u == uid and v["id"] == cid)
    async def claim(self, uid, cid, version, owner):
        row = self.current(uid, cid)
        assert row["version"] == version and row["state"] == "ACTIVE"
        row.update(version=version + 1, lease_owner=owner)
        self.operations.append("claim")
        return copy.deepcopy(row)
    async def replace_credentials(self, uid, cid, version, owner, envelope, expires):
        self.operations.append("replace")
        if self.fail_save:
            from shared.mailbox_repository import MailboxUnavailable
            raise MailboxUnavailable()
        row = self.current(uid, cid)
        assert row["version"] == version and row["lease_owner"] == owner
        row.update(version=version + 1, credential_envelope=envelope, token_expires_at=expires)
        return copy.deepcopy(row)
    async def release(self, uid, cid, version, owner):
        from shared.mailbox_repository import MailboxConflict
        row = self.current(uid, cid)
        self.operations.append("release")
        if row["version"] != version or row.get("lease_owner") != owner:
            raise MailboxConflict()
        row.update(version=version + 1, lease_owner=None)
        return copy.deepcopy(row)
    async def revoke(self, uid, cid, version):
        row = self.current(uid, cid)
        assert row["version"] == version
        row.update(version=version + 1, state="REVOKED", credential_envelope=None, lease_owner=None, token_expires_at=None)
        self.operations.append("revoke")
        return copy.deepcopy(row)


async def linked_service():
    service, _, c, calls, active, selection = setup()
    repo = CredentialRepositoryDouble()
    service.repo = repo
    _, state = await start(service, selection)
    result = await service.callback(ACTOR, "gmail", state, "synthetic-code")
    calls.clear()
    return service, repo, c, calls, active, result["connection_id"]


def test_explicit_refresh_rotates_encrypted_token_under_one_lease_and_cas():
    async def scenario():
        service, repo, c, calls, _, cid = await linked_service()
        result = await service.refresh(ACTOR, cid)
        assert repo.operations == ["claim", "replace", "release"] and len(calls) == 1
        assert parse_qs(calls[0].content.decode())["grant_type"] == ["refresh_token"]
        assert result["refreshed"] is True and ACCESS not in repr(result) and REFRESH not in repr(result)
        row = await repo.get_connection(UID, cid)
        assert row["version"] == 4 and row["lease_owner"] is None
        assert json.loads(c.decrypt(row["credential_envelope"], TokenContext(UID, cid, "gmail", "credentials")))["refresh_token"] == REFRESH
    run(scenario())


def test_refresh_omitted_unchanged_refresh_token_preserves_exact_previous_secret():
    async def scenario():
        service, repo, c, calls, _, cid = await linked_service()
        def token_response(request):
            calls.append(request)
            return httpx.Response(200, json={"access_token": "new-synthetic-access", "token_type": "Bearer", "expires_in": 3600})
        service._MailboxOAuthService__transport = httpx.MockTransport(token_response)
        await service.refresh(ACTOR, cid)
        row = await repo.get_connection(UID, cid)
        assert json.loads(c.decrypt(row["credential_envelope"], TokenContext(UID, cid, "gmail", "credentials"))) == {
            "access_token": "new-synthetic-access", "refresh_token": REFRESH}
        assert len(calls) == 1
    run(scenario())


@pytest.mark.parametrize("reported", [None, GMAIL_SCOPE, GMAIL_GRANT])
def test_refresh_uses_older_connections_stored_grant_without_widening_it(reported):
    async def scenario():
        service, repo, _, calls, _, cid = await linked_service()
        old_row = repo.current(UID, cid)
        old_row["granted_scopes"] = [GMAIL_SCOPE]
        previous_envelope = old_row["credential_envelope"]

        def refresh(request):
            calls.append(request)
            body = {"access_token": "synthetic-new-access", "token_type": "Bearer", "expires_in": 3600}
            if reported is not None:
                body["scope"] = reported
            return httpx.Response(200, json=body)

        service._MailboxOAuthService__transport = httpx.MockTransport(refresh)
        if reported == GMAIL_GRANT:
            with pytest.raises(MailboxSecurityError, match="MAILBOX_SCOPE_CHANGE_REQUIRES_REVIEW"):
                await service.refresh(ACTOR, cid)
            assert old_row["credential_envelope"] == previous_envelope
            assert repo.operations == ["claim", "release"]
        else:
            assert (await service.refresh(ACTOR, cid))["refreshed"] is True
            assert repo.operations == ["claim", "replace", "release"]
        assert old_row["granted_scopes"] == [GMAIL_SCOPE]
        assert len(calls) == 1 and "scope" not in parse_qs(calls[0].content.decode())
    run(scenario())


def test_observed_revoke_before_refresh_provider_has_zero_upstream_calls():
    async def scenario():
        service, repo, _, calls, active, cid = await linked_service()
        active["allowed"] = False
        with pytest.raises(MailboxSecurityError):
            await service.refresh(ACTOR, cid)
        assert not calls and not repo.operations
    run(scenario())


def test_refresh_unknown_cas_outcome_never_retries_provider_or_uses_plaintext_fallback():
    async def scenario():
        from shared.mailbox_repository import MailboxUnavailable
        service, repo, _, calls, _, cid = await linked_service()
        repo.fail_save = True
        with pytest.raises(MailboxUnavailable):
            await service.refresh(ACTOR, cid)
        assert len(calls) == 1 and repo.operations == ["claim", "replace", "release"]
    run(scenario())


def test_disconnect_clears_only_owned_credentials_without_provider_call_or_fake_grant_revocation():
    async def scenario():
        service, repo, _, calls, _, cid = await linked_service()
        result = await service.disconnect(ACTOR, cid)
        assert result["credentials_removed"] is True and result["provider_grant_revoked"] is False
        assert repo.current(UID, cid)["credential_envelope"] is None and not calls
        assert repo.operations == ["revoke"]
        with pytest.raises(MailboxSecurityError):
            await service.refresh(ACTOR, cid)
        assert not calls
    run(scenario())


def test_explicit_existing_user_label_name_resolves_to_canonical_id_before_link():
    async def scenario():
        service, repo, _, calls, _, _ = setup()
        selection = {"kind": "label", "name": "Synthetic Mail Test", "allow_processing": False}
        _, state = await start(service, selection)
        pending = next(iter(repo.states.values()))
        assert pending["selection"] == selection
        await service.callback(ACTOR, "gmail", state, "synthetic-code")
        assert repo.links[0][0]["selection"] == {"kind": "label", "id": "synthetic-incoming", "allow_processing": False}
        assert str(calls[-1].url) == "https://gmail.googleapis.com/gmail/v1/users/me/labels"
        assert all(request.method in {"GET", "POST"} for request in calls)
    run(scenario())

@pytest.mark.parametrize('alias',['inbox','INBOX','sentitems','drafts','deleteditems'])
def test_microsoft_alias_is_not_misrepresented_as_canonical_folder_id(alias):
    from shared.mailbox_security import _selection
    with pytest.raises(MailboxSecurityError,match='SELECTION_UNCONFIRMED'):
        _selection('microsoft',{'kind':'folder','id':alias,'allow_processing':False})


@pytest.mark.parametrize("labels", [
    [],
    [{"id":"Label1","name":"Synthetic Mail Test","type":"system"}],
    [{"id":"Label1","name":"Synthetic Mail Test","type":"user"},{"id":"Label2","name":"Synthetic Mail Test","type":"user"}],
    [{"id":"Label1","name":"Different label","type":"user"}],
])
def test_absent_system_or_ambiguous_label_never_links_or_reads_messages(labels):
    async def scenario():
        service, repo, _, calls, _, _ = setup()
        original = service._MailboxOAuthService__transport
        def changed(request):
            if request.url.path.endswith("/labels"):
                calls.append(request)
                return httpx.Response(200,json={"labels":labels})
            return original.handle_request(request)
        service._MailboxOAuthService__transport = httpx.MockTransport(changed)
        _, state = await start(service, {"kind":"label","name":"Synthetic Mail Test","allow_processing":False})
        with pytest.raises(MailboxSecurityError,match="MAILBOX_SELECTION_UNCONFIRMED"):
            await service.callback(ACTOR,"gmail",state,"synthetic-code")
        assert not repo.links and len(calls)==4
        assert not any("/messages" in str(request.url) for request in calls)
    run(scenario())
