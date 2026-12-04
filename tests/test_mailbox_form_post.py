"""Only synthetic forms, auth doubles, an in-memory repository and mock provider transport."""
import asyncio
import json
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from starlette.requests import Request

import routers.mailboxes as routes
import shared.mailbox_form_post as handoff
from shared.mailbox_security import MailboxSecurityError, TokenCipher, TokenContext
from tests.test_mailbox_routes import HEADERS, app_client, connect, google_receipt


STATE = "S" * 43
CODE = "synthetic/private-code"
FORM = "/api/mailboxes/gmail/callback"
COMPLETE = "/api/mailboxes/gmail/complete"
VALID_FORM = urlencode({"state": STATE, "code": CODE})
FORM_HEADERS = {"content-type": "application/x-www-form-urlencoded"}


@pytest.mark.parametrize("extra", [
    "&Code=x", "&STATE=x", "&code=x", "&scope=a&scope=b", "&id_token=never", "&token_type=Bearer",
    "&error=denied", "&error_description=x", "&iss=https%3A%2F%2Funrelated.invalid",
    "&meta=%00", "&meta=%FF", "&meta=%", "&meta", "&" + "&".join(f"m{i}=x" for i in range(31)),
])
def test_ambiguous_or_token_bearing_response_rejected(extra):
    with pytest.raises(handoff.InvalidForm):
        handoff.parse_google_form((VALID_FORM + extra).encode())


def test_bounded_google_extensions_discarded_and_provider_denial_redacted():
    assert handoff.parse_google_form((VALID_FORM + "&authuser=0&scope=openid+email&new_meta=harmless").encode()) == (STATE, CODE)
    assert handoff.parse_google_form(b"state=s&error=access_denied&error_description=private") is None


@pytest.mark.parametrize("headers", [{}, {"origin": "null"}, {"origin": "https://accounts.google.com"}])
def test_public_handoff_has_no_db_auth_exchange_or_raw_response(app_client, headers):
    client, sdk, repo, calls = app_client
    response = client.post(FORM, data={"state": STATE, "code": CODE, "scope": "private-scope-hint"}, headers=headers)
    assert response.status_code == 200 and 'name="vindex-mailbox-receipt"' in response.text
    assert not any(value in response.text for value in (STATE, CODE, "private-scope-hint"))
    assert response.headers["cache-control"] == "no-store" and response.headers["referrer-policy"] == "no-referrer"
    assert "location" not in response.headers and "set-cookie" not in response.headers
    assert not calls and not repo.states and not repo.links and not sdk["sdk_calls"]


@pytest.mark.parametrize("path,headers,body,status", [
    (FORM + "?mixed=private", FORM_HEADERS, VALID_FORM, 400),
    (FORM, {}, VALID_FORM, 400),
    (FORM, {"content-type":"application/json", **HEADERS}, json.dumps({"state":STATE, "code":CODE}), 400),
    (FORM, {**FORM_HEADERS, "content-encoding": "gzip"}, VALID_FORM, 400),
    (FORM, {**FORM_HEADERS, "origin":"https://unrelated.invalid"}, VALID_FORM, 403),
    (FORM, FORM_HEADERS, VALID_FORM + "&a=" + "Z" * handoff.MAX_BODY, 400),
    (FORM, FORM_HEADERS, "error=access_denied&error_description=private&state=" + STATE, 200),
])
def test_public_failures_and_denial_are_static_and_redacted(app_client, path, headers, body, status):
    client, sdk, repo, calls = app_client
    response = client.post(path, content=body, headers=headers)
    assert response.status_code == status and response.headers["content-type"].startswith("text/html")
    assert 'name="vindex-mailbox-receipt"' not in response.text and "<script" not in response.text
    assert not any(value in response.text for value in (STATE, CODE, "private", "access_denied"))
    assert not calls and not repo.states and not sdk["sdk_calls"]


def test_rate_limit_observed_before_config_or_exchange(app_client):
    client, sdk, repo, calls = app_client
    result = [client.post(FORM, data={"state":STATE, "code":CODE}) for _ in range(6)]
    assert [r.status_code for r in result] == [200] * 5 + [429]
    assert result[-1].headers["content-type"].startswith("text/html") and "mbx1:" not in result[-1].text
    assert not calls and not repo.states and not sdk["sdk_calls"]


def test_stream_bound_even_without_content_length_and_early_query_flag():
    reads = []
    async def receive():
        reads.append(1)
        return {"type":"http.request", "body":b"A" * 8192, "more_body":True}
    scope = {"type":"http", "headers":[(b"content-type", b"application/x-www-form-urlencoded")]}
    with pytest.raises(handoff.InvalidForm):
        asyncio.run(routes._bounded_mailbox_body(Request(scope, receive), "application/x-www-form-urlencoded"))
    assert len(reads) == 3
    scope["mailbox_callback_had_query"] = True
    with pytest.raises(handoff.InvalidForm):
        asyncio.run(routes._bounded_mailbox_body(Request(scope, receive), "application/x-www-form-urlencoded"))
    assert len(reads) == 3


def test_receipt_uses_separate_purpose_pilot_receiver_expiry_and_canonical_state(monkeypatch):
    clock = SimpleNamespace(time=lambda:1000)
    monkeypatch.setattr(handoff, "time", clock)
    cipher = TokenCipher({"fixture": b"Z" * 32}, "fixture")
    uid, uri = "12121212-1212-4212-8212-121212121212", "https://vindex.example.invalid" + FORM
    context = TokenContext(uid, uri, "gmail", "gmail_form_post_receipt")
    sealed = handoff.seal_receipt(cipher, context, STATE, CODE)
    payload = json.dumps({"receipt":sealed}).encode()
    assert handoff.read_receipt(payload, cipher, context) == (STATE, CODE)
    for other in [
        TokenContext(uid, uri, "gmail", "pkce_verifier"),
        TokenContext(uid, uri, "gmail", "credentials"),
        TokenContext("13131313-1313-4313-8313-131313131313", uri, "gmail", "gmail_form_post_receipt"),
        TokenContext(uid, "https://another.invalid" + FORM, "gmail", "gmail_form_post_receipt")
    ]:
        with pytest.raises(MailboxSecurityError, match="MAILBOX_STATE_INVALID"):
            handoff.read_receipt(payload, cipher, other)
    clock.time = lambda:1120
    with pytest.raises(MailboxSecurityError, match="MAILBOX_STATE_INVALID"):
        handoff.read_receipt(payload, cipher, context)


@pytest.mark.parametrize("body", ['{}', '{"receipt":"x","receipt":"y"}', '{"receipt":[]}', '[["receipt","x"]]', 'null'])
def test_redeem_requires_exact_private_envelope(app_client, body):
    client, _, repo, calls = app_client
    response = client.post(COMPLETE, content=body, headers={**HEADERS, "content-type":"application/json"})
    assert response.status_code == 403 and "MAILBOX_STATE_INVALID" in response.text
    assert not repo.links and not calls


def test_no_redeem_without_bearer_or_for_cross_site_request_and_no_replay(app_client):
    client, _, repo, calls = app_client
    state = connect(client)
    payload = {"receipt": google_receipt(client, state)}
    assert client.post(COMPLETE, json=payload).status_code == 401
    assert client.post(COMPLETE, json=payload, headers={**HEADERS, "Origin":"https://unrelated.invalid"}).status_code == 403
    assert client.post(COMPLETE, json=payload, headers={**HEADERS, "Sec-Fetch-Site":"cross-site"}).status_code == 403
    assert len(repo.states) == 1 and not calls and not repo.links
    assert client.post(COMPLETE, json=payload, headers={**HEADERS, "Origin":"null", "Sec-Fetch-Site":"same-origin"}).status_code == 200
    count = len(calls)
    assert client.post(COMPLETE, json=payload, headers=HEADERS).status_code != 200
    assert len(calls) == count and len(repo.links) == 1
