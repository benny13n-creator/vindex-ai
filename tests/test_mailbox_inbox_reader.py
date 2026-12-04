"""Gmail HTTP contract without credentials, real mailbox access or attachment download."""
import base64
from datetime import datetime, timezone

import httpx
import pytest

from shared.mailbox_inbox_reader import InboxReader
from shared.mailbox_security import MailboxSecurityError

MID = "aaa1"
NOW = datetime.fromtimestamp(int(datetime.now(timezone.utc).timestamp()) - 60, timezone.utc)
DATE = str(int(NOW.timestamp() * 1000))
HEAD = [{"name": "Subject", "value": "=?utf-8?Q?Novi_ra=C4=8Dun?="}]


class Fixture:
    def __init__(self, root, content, labels=None, date=DATE):
        self.root, self.content = root, content
        self.meta = {"id": MID, "labelIds": ["INBOX"] if labels is None else labels, "internalDate": date}
        self.calls = []
        self.checks = 0

    async def guard(self):
        self.checks += 1

    def serve(self, request):
        assert request.method == "GET" and request.url.host == "gmail.googleapis.com"
        assert str(request.url.path) == "/gmail/v1/users/me/messages/" + MID
        assert request.headers.get("authorization") == "Bearer synthetic"
        params = request.url.params
        fields = params["fields"]
        self.calls.append(fields)
        if fields == "id,labelIds,internalDate":
            return httpx.Response(200, json=self.meta)
        if params["format"] == "metadata":
            assert set(params.get_list("metadataHeaders")) == {"Subject", "Content-Type", "Content-Disposition"}
            body = {"payload": {"headers": HEAD}, "snippet": "Vidljivi sažetak"}
        elif "attachmentId" in fields:
            assert "body(size,attachmentId,data)" not in fields
            body = {"payload": self.root, "snippet": "Vidljivi sažetak"}
        else:
            assert "body(size,data)" in fields and self.content is not None, "attachment data requested"
            body = {"payload": self.content}
        return httpx.Response(200, json={**self.meta, **body})

    async def run(self):
        reader = InboxReader("synthetic", self.guard, transport=httpx.MockTransport(self.serve))
        value = await reader.preview(MID, NOW)
        assert self.checks == len(self.calls)
        return value


def leaf(kind, data, **other):
    raw = data.encode()
    structure = {"mimeType": kind, "body": {"size": len(raw)}, **other}
    projected = {"mimeType": kind, "body": {"size": len(raw), "data": base64.urlsafe_b64encode(raw).decode()}}
    return structure, projected


@pytest.mark.asyncio
@pytest.mark.parametrize("labels,date", [(["SENT"], DATE), (["INBOX", "SPAM"], DATE), (["INBOX", "DRAFT"], DATE),
                                         (["INBOX"], str(int(DATE) - 1)), ([], DATE), (["INBOX", "TRASH"], DATE)])
async def test_ineligible_never_requests_headers_text_or_snippet(labels, date):
    fixture = Fixture({}, None, labels, date)
    assert await fixture.run() is None
    assert fixture.calls == ["id,labelIds,internalDate"]


@pytest.mark.asyncio
async def test_new_plain_text_including_self_sent_into_inbox_and_encoded_subject():
    structure, data = leaf("text/plain", "Čitanje mejla")
    fixture = Fixture(structure, data, ["INBOX", "SENT"])
    _, content = await fixture.run()
    assert content == {"subject": "Novi račun", "text": "Čitanje mejla", "availability": "full"}
    assert len(fixture.calls) == 4


@pytest.mark.asyncio
async def test_html_only_plain_display_omits_scripts_assets_and_links():
    structure, body = leaf("text/html", '<div>Rok <a href="https://example.invalid">sutra</a></div><script>trap()</script><img src="x">')
    _, content = await Fixture(structure, body).run()
    assert content["text"] == "Rok sutra"
    assert content["availability"] == "full"


@pytest.mark.asyncio
async def test_no_inline_data_projection_at_attachment_depth_even_small_text_attachment():
    text, _ = leaf("text/plain", "Body")
    attachment, _ = leaf("text/plain", "private attachment", filename="case.txt",
                         headers=[{"name": "Content-Disposition", "value": 'attachment; filename="case.txt"'}])
    root = {"mimeType": "multipart/mixed", "body": {"size": 0}, "parts": [text, attachment]}
    fixture = Fixture(root, None)
    _, content = await fixture.run()
    assert content["availability"] == "excerpt" and content["text"] == "Vidljivi sažetak"
    assert all("body(size,data)" not in fields for fields in fixture.calls)


@pytest.mark.asyncio
async def test_nested_alternative_with_external_pdf_sibling_reads_only_safe_depth():
    plain, data = leaf("text/plain", "Dostava")
    rich, rich_data = leaf("text/html", "<b>Dostava</b>")
    pdf = {"mimeType": "application/pdf", "filename": "a.pdf", "body": {"size": 100, "attachmentId": "a"}}
    alt = {"mimeType": "multipart/alternative", "body": {"size": 0}, "parts": [plain, rich]}
    tree = {"mimeType": "multipart/mixed", "body": {"size": 0}, "parts": [alt, pdf]}
    fixture = Fixture(tree, {"parts": [{"parts": [data, rich_data]}, {}]})
    _, content = await fixture.run()
    assert content["text"] == "Dostava"
    assert fixture.calls[-1].endswith("payload(parts(parts(mimeType,body(size,data))))")


@pytest.mark.asyncio
async def test_oversized_text_is_explicit_excerpt():
    structure, data = leaf("text/plain", "я" * 9000)
    _, content = await Fixture(structure, data).run()
    assert len(content["text"].encode()) == 12000 and content["availability"] == "excerpt"


@pytest.mark.asyncio
async def test_attachment_container_ancestor_cannot_be_selected_even_without_filename_on_leaf():
    text, _ = leaf("text/html", "<p>private embedded message</p>")
    nested = {"mimeType": "multipart/alternative", "filename": "mail", "body": {"size": 0}, "parts": [text]}
    root = {"mimeType": "multipart/mixed", "body": {"size": 0}, "parts": [nested]}
    fixture = Fixture(root, None)
    assert (await fixture.run())[1]["availability"] == "excerpt"


@pytest.mark.asyncio
async def test_history_excludes_nonadditions_and_paginates_without_forward_jump():
    calls = []

    async def authorize():
        calls.append("auth")

    def serve(request):
        p = request.url.params
        assert (p["historyTypes"], p["labelId"], p["startHistoryId"]) == ("messageAdded", "INBOX", "10")
        if "pageToken" in p:
            assert p["pageToken"] == "page2"
            return httpx.Response(200, json={"historyId": "90"})
        return httpx.Response(200, json={"historyId": "80","nextPageToken":"page2","history":[
            {"id":"14","labelsAdded":[{"message":{"id":"old","labelIds":["INBOX"]}}]},
            {"id":"15","messagesAdded":[{"message":{"id": "g1","labelIds":["INBOX"]}},
                                        {"message":{"id": "draft","labelIds":["DRAFT"]}},
                                        {"message":{"id": "g2"}}]}]})
    reader = InboxReader("synthetic", authorize, httpx.MockTransport(serve))
    ids, cursor = await reader.history({"history_id":"10","page_token":None})
    assert ids == ["g1","g2"] and cursor == {"history_id":"10","page_token":"page2"}
    assert await reader.history(cursor) == ([], {"history_id":"90","page_token":None})
    assert calls == ["auth","auth"]


@pytest.mark.asyncio
async def test_expired_history_never_lists_mail_and_account_checked_at_baseline():
    calls = []
    async def guard():
        pass
    def serve(request):
        path = request.url.path.rsplit("/", 1)[-1]
        calls.append(path)
        return httpx.Response(200, json={"historyId":"825", "emailAddress":"other@example.invalid"}) if path=="profile" else httpx.Response(404)
    r = InboxReader("synthetic", guard, httpx.MockTransport(serve))
    with pytest.raises(MailboxSecurityError, match="ACCOUNT_MISMATCH"):
        await r.baseline("approved@example.invalid")
    with pytest.raises(MailboxSecurityError, match="INBOX_HISTORY_EXPIRED"):
        await r.history({"history_id":"10","page_token":None})
    assert calls == ["profile","history"]


@pytest.mark.asyncio
async def test_stop_while_inspecting_metadata_prevents_body_request():
    tree, body = leaf("text/plain", "secret")
    fixture = Fixture(tree, body)
    async def guard():
        if len(fixture.calls) >= 3:
            raise MailboxSecurityError("MAILBOX_ACCESS_UNCONFIRMED")
    reader = InboxReader("synthetic", guard, transport=httpx.MockTransport(fixture.serve))
    with pytest.raises(MailboxSecurityError, match="ACCESS_UNCONFIRMED"):
        await reader.preview(MID, NOW)
    assert len(fixture.calls) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("status,details,expected", [
    (403, [{"reason":"userRateLimitExceeded"}], "MAILBOX_PROVIDER_RATE_LIMITED"),
    (403, [{"reason":"rateLimitExceeded"}], "MAILBOX_PROVIDER_RATE_LIMITED"),
    (429, [], "MAILBOX_PROVIDER_RATE_LIMITED"),
    (403, [{"reason":"insufficientPermissions"}], "MAILBOX_CONSENT_REQUIRED"),
    (401, [], "MAILBOX_CONSENT_REQUIRED"),
    (400, [{"reason":"invalid","location":"pageToken"}], "MAILBOX_INBOX_HISTORY_EXPIRED"),
])
async def test_quota_auth_and_expired_page_are_separate(status, details, expected):
    async def guard():
        pass
    def serve(request):
        return httpx.Response(status, json={"error":{"errors":details, "message":"private detail"}})
    r=InboxReader("synthetic", guard, httpx.MockTransport(serve))
    with pytest.raises(MailboxSecurityError) as caught:
        await r.history({"history_id":"5","page_token":"page2"})
    assert caught.value.code==expected and "private detail" not in str(caught.value)


@pytest.mark.asyncio
async def test_giant_subject_and_unknown_part_can_fall_back_without_body_fetch():
    calls=[]
    async def guard():
        pass
    def serve(request):
        fields=request.url.params["fields"]
        calls.append(fields)
        assert request.url.params["format"] == "metadata"
        base={"id":MID,"labelIds":["INBOX"],"internalDate":DATE}
        if "headers(" in fields:
            return httpx.Response(200,json={**base,"payload":{"headers":[{"name":"Subject","value":"a"*40000}]}})
        return httpx.Response(200,json={**base,"snippet":"safe"})
    r=InboxReader("synthetic",guard,httpx.MockTransport(serve))
    _, result=await r.preview(MID,NOW)
    assert result=={"availability":"excerpt","subject":"","text":"safe"} and len(calls)==3


@pytest.mark.asyncio
async def test_future_date_skips_before_content_or_header_request():
    fixture=Fixture({},None,date=str(int(datetime.now(timezone.utc).timestamp()*1000)+86400000))
    assert await fixture.run() is None
    assert fixture.calls==["id,labelIds,internalDate"]
