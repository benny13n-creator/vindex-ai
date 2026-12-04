import asyncio
import base64
import copy
import logging

import httpx
import pytest

from shared.mailbox_security import MailboxSecurityError
from shared.mailbox_test_message import GmailTestMessageReader


MAIL = "founder@example.invalid"
LABEL = "Label_100"
SUBJECT = "Vindex-Test 012345abcdef"
MID = "181f00d"
TOKEN = "synthetic-secret"
TEXT = "Jedna testna poruka. Čćž.\n<script>inline text only</script>\n"


def encoded(value):
    return base64.urlsafe_b64encode(value.encode()).decode()


def hdr(name, value):
    return {"name": name, "value": value}


def resource(payload):
    return {"id": MID, "labelIds": ["SENT", LABEL, "INBOX"], "payload": payload}


def fixtures(alternative=False):
    root_type = "multipart/alternative" if alternative else "text/plain"
    headers = [hdr("From", 'Benny <'+MAIL+'>'), hdr("To", MAIL), hdr("Subject", SUBJECT),
               hdr("Content-Type", root_type + ('; boundary="alt"' if alternative else '; charset=UTF-8'))]
    plain = {"mimeType": "text/plain", "filename": "", "body": {"size": len(TEXT.encode())}}
    if alternative:
        plain["partId"] = "0"
        html = {"partId": "1", "mimeType": "text/html", "filename": "", "body": {"size": 16}}
        structure = {"mimeType": root_type, "body": {"size": 0}, "parts": [html, plain]}
        body = copy.deepcopy(structure)
        body["parts"][1]["body"]["data"] = encoded(TEXT)
        body["parts"][0]["body"]["data"] = encoded("<b>different</b>")
    else:
        structure = plain
        body = copy.deepcopy(structure)
        body["body"]["data"] = encoded(TEXT)
    return [{"id": LABEL, "name": "Vindex-Test", "type": "user"}, {"messages": [{"id": MID}]},
            resource({"headers": headers}), resource(structure), resource(body)]


def reader_for(steps):
    calls = []
    def serve(request):
        calls.append(request)
        step = steps[len(calls)-1]
        if callable(step):
            return step(request)
        return httpx.Response(200, json=step)
    return GmailTestMessageReader(TOKEN, transport=httpx.MockTransport(serve)), calls


@pytest.mark.parametrize("alternative", [False, True])
def test_preflight_and_deliberate_read(alternative, caplog):
    reader, calls = reader_for(fixtures(alternative))
    with caplog.at_level(logging.INFO):
        candidate = asyncio.run(reader.find(MAIL.upper(), LABEL, SUBJECT))
        assert len(calls) == 4
        assert candidate.message_id == MID and MID not in repr(candidate)
        assert all("data" not in r.url.params["fields"].lower() for r in calls)
        output = asyncio.run(reader.read(candidate))
    assert output == {"subject": SUBJECT, "text": TEXT}
    assert len(calls) == 5
    assert {r.method for r in calls} == {"GET"}
    assert {r.url.host for r in calls} == {"gmail.googleapis.com"}
    assert [r.url.path.rsplit("/",1)[1] for r in calls] == [LABEL, "messages", MID, MID, MID]
    assert all(r.headers["Authorization"] == "Bearer " + TOKEN for r in calls)
    query = calls[1].url.params
    assert set(query.get_list("labelIds")) == {"SENT", LABEL}
    assert query["maxResults"] == "2" and query["q"] == f'from:me to:me subject:"{SUBJECT}"'
    assert calls[2].url.params["format"] == "metadata"
    assert {"Subject", "From", "To", "Cc", "Bcc"} <= set(calls[2].url.params.get_list("metadataHeaders"))
    assert "data" in calls[4].url.params["fields"] and "raw" not in str(calls[4].url)
    assert "<b>different" not in output["text"]
    for value in (TOKEN, MAIL, MID, LABEL, SUBJECT, str(calls[1].url), TEXT):
        assert value not in caplog.text


@pytest.mark.parametrize(("modify", "code", "requests"), [
    (lambda f: f[0].update(name="renamed"), "MISMATCH", 1),
    (lambda f: f[0].update(type="system"), "MISMATCH", 1),
    (lambda f: f[0].update(id="different"), "MISMATCH", 1),
    (lambda f: f.__setitem__(1, {}), "NOT_FOUND", 2),
    (lambda f: f[1]["messages"].append({"id":"2"}), "AMBIGUOUS", 2),
    (lambda f: f[1].update(nextPageToken="second-page"), "AMBIGUOUS", 2),
    (lambda f: f[2].update(id="another"), "MISMATCH", 3),
    (lambda f: f[2]["labelIds"].remove(LABEL), "MISMATCH", 3),
    (lambda f: f[2]["labelIds"].remove("SENT"), "MISMATCH", 3),
    (lambda f: f[2]["labelIds"].append("TRASH"), "MISMATCH", 3),
    (lambda f: f[2]["payload"]["headers"][0].update(value="other@example.invalid"), "MISMATCH", 3),
    (lambda f: f[2]["payload"]["headers"][1].update(value=MAIL+",other@example.invalid"), "MISMATCH", 3),
    (lambda f: f[2]["payload"]["headers"][2].update(value="Re: "+SUBJECT), "MISMATCH", 3),
    (lambda f: f[2]["payload"]["headers"].append(hdr("cc", "other@example.invalid")), "MISMATCH", 3),
    (lambda f: f[2]["payload"]["headers"].append(hdr("TO", MAIL)), "MISMATCH", 3),
    (lambda f: f[3]["labelIds"].remove(LABEL), "MISMATCH", 4),
    (lambda f: f[3]["payload"].update(filename="intake.txt"), "UNSUPPORTED", 4),
    (lambda f: f[3]["payload"]["body"].update(attachmentId="unrequested"), "UNSUPPORTED", 4),
    (lambda f: f[3]["payload"]["body"].update(size=8193), "UNSUPPORTED", 4),
    (lambda f: f[3]["payload"].update(mimeType="multipart/mixed"), "UNSUPPORTED", 4),
    (lambda f: f[2]["payload"]["headers"].append(hdr("Content-Disposition","attachment")), "UNSUPPORTED", 4),
    (lambda f: f[2]["payload"]["headers"][-1].update(value='text/plain; name="a.txt"'), "UNSUPPORTED", 4),
])
def test_reject_without_fetching_any_body(modify, code, requests):
    steps = fixtures()
    modify(steps)
    reader, calls = reader_for(steps)
    with pytest.raises(MailboxSecurityError) as error:
        asyncio.run(reader.find(MAIL, LABEL, SUBJECT))
    assert error.value.code == "MAILBOX_TEST_" + code
    assert len(calls) == requests
    assert all("data" not in r.url.params["fields"].lower() for r in calls)


@pytest.mark.parametrize("mutate", [
    lambda part: part.update(filename="file.pdf"),
    lambda part: part["body"].update(attachmentId="hidden"),
    lambda part: part.update(mimeType="image/png"),
    lambda part: part.update(parts=[{"mimeType":"text/plain"}]),
    lambda part: part.update(headers=[hdr("Content-Disposition",'attachment; filename="example"')]),
    lambda part: part.update(headers=[hdr("Content-Type",'text/html; name="test.html"')]),
    lambda part: part["body"].update(size=32768),
])
def test_alternative_must_contain_only_two_small_inline_text_parts(mutate):
    steps = fixtures(True)
    mutate(steps[3]["payload"]["parts"][0])
    reader, calls = reader_for(steps)
    with pytest.raises(MailboxSecurityError, match="MAILBOX_TEST_UNSUPPORTED"):
        asyncio.run(reader.find(MAIL, LABEL, SUBJECT))
    assert len(calls) == 4


def test_encoded_rfc_subject_and_display_name():
    steps = fixtures()
    steps[2]["payload"]["headers"][2]["value"] = "=?UTF-8?B?" + base64.b64encode(SUBJECT.encode()).decode() + "?="
    steps[2]["payload"]["headers"][0]["value"] = '=?utf-8?q?Beni_=C4=8C?= <' + MAIL.upper() + '>'
    reader, _ = reader_for(steps)
    assert asyncio.run(reader.find(MAIL, LABEL, SUBJECT)).message_id == MID


@pytest.mark.parametrize("change", [
    lambda m: m["labelIds"].remove(LABEL),
    lambda m: m.update(id="other"),
    lambda m: m["payload"]["body"].update(attachmentId="changed"),
    lambda m: m["payload"]["body"].update(size=16),
    lambda m: m["payload"]["body"].update(data=encoded("short")),
    lambda m: m["payload"]["body"].update(data="!"),
    lambda m: m["payload"]["body"].update(data=encoded(" "*len(TEXT.encode()))),
    lambda m: m["payload"]["body"].update(data=base64.urlsafe_b64encode(b'\x00'*len(TEXT.encode())).decode()),
    lambda m: m["payload"]["body"].update(data=base64.urlsafe_b64encode(b'\xff'*len(TEXT.encode())).decode()),
])
def test_content_response_drift_or_bad_text_is_not_presented(change):
    steps = fixtures()
    change(steps[4])
    reader, calls = reader_for(steps)
    candidate = asyncio.run(reader.find(MAIL, LABEL, SUBJECT))
    with pytest.raises(MailboxSecurityError):
        asyncio.run(reader.read(candidate))
    assert len(calls) == 5


@pytest.mark.parametrize(("response", "error"), [
    (lambda r: httpx.Response(302, headers={"location":"https://other.example.invalid"}), "MAILBOX_PROVIDER_UNAVAILABLE"),
    (lambda r: httpx.Response(401), "MAILBOX_CONSENT_REQUIRED"),
    (lambda r: httpx.Response(403), "MAILBOX_CONSENT_REQUIRED"),
    (lambda r: httpx.Response(404), "MAILBOX_TEST_MISMATCH"),
    (lambda r: httpx.Response(429), "MAILBOX_PROVIDER_RATE_LIMITED"),
    (lambda r: httpx.Response(200, headers={"Content-Type":"text/html"}, text="<html/>"), "MAILBOX_INVALID_RESPONSE"),
    (lambda r: httpx.Response(200, content=b"x"*33000, headers={"Content-Type":"application/json"}), "MAILBOX_INVALID_RESPONSE"),
])
def test_no_redirect_retry_or_unbounded_provider_result(response, error):
    reader, calls = reader_for([response])
    with pytest.raises(MailboxSecurityError, match=error):
        asyncio.run(reader.find(MAIL, LABEL, SUBJECT))
    assert len(calls) == 1


@pytest.mark.parametrize(("label", "subject"), [("../messages", SUBJECT), (LABEL, "other"), (LABEL, SUBJECT + "\n")])
def test_invalid_subject_and_references_cannot_start_lookup(label, subject):
    reader, calls = reader_for([])
    with pytest.raises(MailboxSecurityError):
        asyncio.run(reader.find(MAIL, label, subject))
    assert not calls
