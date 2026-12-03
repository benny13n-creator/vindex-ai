"""Mocked REST contracts; these tests never connect Gmail or Microsoft mail."""
import asyncio
import base64
from datetime import datetime, timezone
from urllib.parse import parse_qs

import httpx
import pytest

import shared.mailbox_readers as readers
from shared.mailbox_readers import GmailReader, GraphReader, MailboxReadError, GMAIL_READ_SCOPE

TOKEN = "synthetic-only-token"
CUTOFF = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def run(coro):
    return asyncio.run(coro)


def reader(kind="gmail", *, enabled=True, scope=None, handler=None):
    calls = []
    def transport(request):
        calls.append(request)
        return handler(request)
    cls = GmailReader if kind == "gmail" else GraphReader
    grants = scope if scope is not None else ({GMAIL_READ_SCOPE} if kind == "gmail" else {"Mail.Read"})
    value = cls(TOKEN, grants, enabled=enabled, transport=httpx.MockTransport(transport))
    return value, calls


@pytest.mark.parametrize("kind,enabled,scope", [
    ("gmail", False, {GMAIL_READ_SCOPE}), ("gmail", True, {"https://www.googleapis.com/auth/gmail.modify"}),
    ("microsoft", False, {"Mail.Read"}), ("microsoft", True, {"Mail.Send"}),
])
def test_reader_is_default_deny_and_needs_exact_read_grant(kind, enabled, scope):
    value, calls = reader(kind, enabled=enabled, scope=scope, handler=lambda r: pytest.fail("must not send"))
    with pytest.raises(MailboxReadError):
        run(value.profile() if kind == "gmail" else value.delta_page("folder1", since=CUTOFF))
    assert not calls and TOKEN not in repr(value)


def test_gmail_profile_and_history_preserve_cursor_and_delivery_id_without_mail_mutation():
    def route(request):
        if request.url.path.endswith("/profile"):
            return httpx.Response(200, json={"emailAddress": "founder-mailbox@example.invalid", "historyId": "100"})
        query = parse_qs(request.url.query.decode())
        assert query == {"startHistoryId": ["100"], "labelId": ["Label_42"], "maxResults": ["100"], "pageToken": ["opaque-page"]}
        return httpx.Response(200, json={"historyId": "111", "nextPageToken": "next-page",
                                         "history": [{"id": "110", "messagesAdded": [{"message": {"id": "msg1", "threadId": "thread1"}}]}]})
    value, calls = reader(handler=route)
    assert run(value.profile()) == {"emailAddress": "founder-mailbox@example.invalid", "historyId": "100"}
    result = run(value.history_page("100", "Label_42", "opaque-page"))
    assert result["historyId"] == "111" and result["history"][0]["messagesAdded"][0]["message"]["id"] == "msg1"
    assert result["nextPageToken"] == "next-page" and len(calls) == 2
    assert all(r.method == "GET" and r.url.host == "gmail.googleapis.com" for r in calls)
    assert all(r.headers["Authorization"] == "Bearer " + TOKEN and r.headers["Accept-Encoding"] == "identity" for r in calls)


def test_empty_history_is_only_a_successful_checkpoint_read_not_mailbox_completeness_claim():
    value, calls = reader(handler=lambda r: httpx.Response(200, json={"historyId": "123"}))
    assert run(value.history_page("120", "Label_42")) == {"history": [], "historyId": "123", "nextPageToken": None}
    assert len(calls) == 1


def test_gmail_raw_message_returns_exact_bounded_original_bytes():
    original = b"MIME-Version: 1.0\r\nContent-Type: text/plain\r\n\r\nSynthetic only."
    encoded = base64.urlsafe_b64encode(original).rstrip(b"=").decode()
    value, calls = reader(handler=lambda r: httpx.Response(200, json={"id": "msg1", "raw": encoded}))
    assert run(value.raw_message("msg1")) == original
    assert str(calls[0].url) == "https://gmail.googleapis.com/gmail/v1/users/me/messages/msg1?format=raw"


@pytest.mark.parametrize("payload", [
    {"id": "other", "raw": "YWJj"}, {"id": "msg1", "raw": "!invalid"},
    {"id": "msg1", "raw": ""}, {"id": "msg1", "raw": "YW Jj"}, {"id": "msg1"},
])
def test_gmail_malformed_or_mismatched_message_never_returns_content(payload):
    value, calls = reader(handler=lambda r: httpx.Response(200, json=payload))
    with pytest.raises(MailboxReadError, match="invalid_response"):
        run(value.raw_message("msg1"))
    assert len(calls) == 1


@pytest.mark.parametrize("status,code", [(401, "auth_revoked"), (403, "auth_revoked"), (404, "checkpoint_expired"),
                                        (410, "checkpoint_expired"), (429, "rate_limited"), (500, "provider_unavailable"),
                                        (302, "provider_unavailable")])
def test_provider_failure_has_no_retry_redirect_fullsync_or_raw_error_leak(status, code):
    value, calls = reader(handler=lambda r: httpx.Response(status, headers={"Retry-After": "9", "Location": "https://other.invalid"},
                                                          json={"error": "private-provider-diagnostic"}))
    with pytest.raises(MailboxReadError) as caught:
        run(value.history_page("100", "Label_42"))
    assert caught.value.code == code and len(calls) == 1
    assert "private-provider" not in str(caught.value)
    if status == 429:
        assert caught.value.retry_after == 9


@pytest.mark.parametrize("call", [
    lambda v: v.history_page("not-a-number", "Label_42"),
    lambda v: v.history_page("100", "../../other"),
    lambda v: v.raw_message("msg1?format=full"),
    lambda v: v.raw_message("https://other.invalid/msg"),
])
def test_untrusted_references_cannot_select_host_user_path_or_format(call):
    value, calls = reader(handler=lambda r: pytest.fail("reference invalid"))
    with pytest.raises(MailboxReadError, match="invalid_reference"):
        run(call(value))
    assert not calls


def test_graph_initial_delta_is_metadata_only_with_explicit_cutoff_and_immutable_ids():
    def route(request):
        q = parse_qs(request.url.query.decode())
        assert q["$select"] == ["id,parentFolderId,receivedDateTime,hasAttachments"]
        assert q["$filter"] == ["receivedDateTime ge 2026-12-03T12:00:00Z"]
        return httpx.Response(200, json={"value": [{"id": "message1", "parentFolderId": "folder1", "receivedDateTime": "2026-12-03T12:01:00Z", "hasAttachments": True}],
                                         "@odata.deltaLink": "https://graph.microsoft.com/v1.0/me/mailFolders/folder1/messages/delta?$deltatoken=opaque"})
    value, calls = reader("microsoft", handler=route)
    result = run(value.delta_page("folder1", since=CUTOFF))
    assert result["value"][0]["id"] == "message1" and result["@odata.nextLink"] is None
    assert calls[0].url.host == "graph.microsoft.com" and 'IdType="ImmutableId"' in calls[0].headers["Prefer"]
    assert "body" not in str(calls[0].url) and calls[0].method == "GET"


@pytest.mark.parametrize("since", [None, datetime(2026, 12, 3), "2026-12-03"])
def test_graph_initial_unbounded_history_scan_is_not_available(since):
    value, calls = reader("microsoft", handler=lambda r: pytest.fail("must not send"))
    with pytest.raises(MailboxReadError, match="invalid_reference"):
        run(value.delta_page("folder1", since=since))
    assert not calls


def test_graph_preserves_provider_opaque_continuation_including_documented_parentheses_path():
    link = "https://graph.microsoft.com/v1.0/me/mailFolders('folder1')/messages/delta?$skiptoken=Opaque%2BToken"
    delta = "https://graph.microsoft.com/v1.0/me/mailFolders/folder1/messages/delta?$deltatoken=next"
    value, calls = reader("microsoft", handler=lambda r: httpx.Response(200, json={"value": [], "@odata.deltaLink": delta}))
    assert run(value.delta_page("folder1", continuation=link))["@odata.deltaLink"] == delta
    assert str(calls[0].url) == link


@pytest.mark.parametrize("link", [
    "http://graph.microsoft.com/v1.0/me/mailFolders/folder1/messages/delta?$skiptoken=x",
    "https://graph.microsoft.com.evil.invalid/v1.0/me/mailFolders/folder1/messages/delta?$skiptoken=x",
    "https://graph.microsoft.com@evil.invalid/v1.0/me/mailFolders/folder1/messages/delta?$skiptoken=x",
    "https://graph.microsoft.com/v1.0/users/other/mailFolders/folder1/messages/delta?$skiptoken=x",
    "https://graph.microsoft.com/v1.0/me/mailFolders/folder2/messages/delta?$skiptoken=x",
    "https://graph.microsoft.com/v1.0/me/mailFolders/folder1/messages/delta?$skiptoken=x&$skiptoken=y",
    "https://graph.microsoft.com/v1.0/me/mailFolders/folder1/messages/delta?$skiptoken=x&$expand=body",
    "https://graph.microsoft.com/v1.0/me/mailFolders/folder1/messages/delta?$skiptoken=x#fragment",
])
def test_graph_cross_scope_or_cross_host_continuation_is_denied_before_bearer_call(link):
    value, calls = reader("microsoft", handler=lambda r: pytest.fail("must not send"))
    with pytest.raises(MailboxReadError, match="invalid_reference"):
        run(value.delta_page("folder1", continuation=link))
    assert not calls


@pytest.mark.parametrize("payload", [
    {"value": [], "@odata.nextLink": "https://evil.invalid/x"},
    {"value": [{"id": "message1", "parentFolderId": "other"}], "@odata.deltaLink": "https://graph.microsoft.com/v1.0/me/mailFolders/folder1/messages/delta?$deltatoken=x"},
    {"value": [{"id": "message1", "parentFolderId": "folder1", "body": {"content": "must not fetch"}}],
     "@odata.deltaLink": "https://graph.microsoft.com/v1.0/me/mailFolders/folder1/messages/delta?$deltatoken=x"},
    {"value": []},
])
def test_graph_wrong_scope_or_content_in_metadata_page_is_not_accepted(payload):
    value, calls = reader("microsoft", handler=lambda r: httpx.Response(200, json=payload))
    with pytest.raises(MailboxReadError, match="invalid_response"):
        run(value.delta_page("folder1", since=CUTOFF))
    assert len(calls) == 1


def test_graph_documented_text_plain_mime_is_returned_exactly_without_html_rendering():
    mime = b"MIME-Version: 1.0\r\nContent-Type: text/plain\r\n\r\nSynthetic only."
    value, calls = reader("microsoft", handler=lambda r: httpx.Response(200, content=mime, headers={"Content-Type": "text/plain"}))
    assert run(value.raw_message("folder1", "message1")) == mime
    assert str(calls[0].url) == "https://graph.microsoft.com/v1.0/me/mailFolders/folder1/messages/message1/$value"


@pytest.mark.parametrize("headers,body", [
    ({"Content-Type": "text/html"}, b"<script>bad()</script>"),
    ({"Content-Type": "application/json", "Content-Length": "not-a-number"}, b"{}"),
    ({"Content-Type": "application/json", "Content-Encoding": "gzip"}, b"{}"),
    ({"Content-Type": "application/json"}, b"[]"),
])
def test_invalid_provider_response_never_becomes_success(headers, body):
    value, calls = reader(handler=lambda r: httpx.Response(200, content=body, headers=headers))
    with pytest.raises(MailboxReadError):
        run(value.profile())
    assert len(calls) == 1


def test_bounded_response_and_timeout_have_no_fallback(monkeypatch):
    monkeypatch.setattr(readers, "MAX_JSON_BYTES", 64)
    value, calls = reader(handler=lambda r: httpx.Response(200, content=b"x" * 65, headers={"Content-Type": "application/json"}))
    with pytest.raises(MailboxReadError, match="invalid_response"):
        run(value.profile())
    assert len(calls) == 1
    def timeout(request):
        raise httpx.ConnectTimeout("private-internal-detail")
    value, calls = reader(handler=timeout)
    with pytest.raises(MailboxReadError, match="provider_unavailable") as caught:
        run(value.profile())
    assert len(calls) == 1 and "private-internal" not in str(caught.value)


def test_transport_surface_contains_no_send_delete_mark_read_or_token_refresh():
    public = {name for name in dir(GmailReader) if not name.startswith("_")}
    assert public == {"profile", "history_page", "raw_message"}
    public = {name for name in dir(GraphReader) if not name.startswith("_")}
    assert public == {"delta_page", "raw_message"}
