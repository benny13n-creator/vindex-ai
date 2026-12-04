"""Owned native LAB: real Auth/PG/REST/Storage/worker and fixed synthetic mail.

Only OAuth/MIME HTTP and the existing declared loopback model/vector boundaries
are doubles. No business job, extracted document or Beni card is seeded here.
"""
import asyncio
import base64
import hashlib
import io
import json
import os
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email import policy
from functools import partial
from uuid import UUID
from urllib.parse import parse_qs
import zipfile
import httpx

assert os.environ.get("R13_CI_LAB") == "1"
assert os.environ.get("R13_MAILBOX_QUALIFICATION") == "1"
assert os.environ["SUPABASE_URL"] == "http://api-gw:8000"
# Existing P guards still require the exact four admitted loopback/local targets.
# No server is provisioned; install() explicitly doubles model/vector transport.
assert os.environ.get("VINDEX_MAILBOX_POLL_ENABLED", "") != "1"
_PROCESSOR = "http://127.0.0.1:18765"
os.environ["OPENAI_BASE_URL"] = _PROCESSOR
os.environ["PINECONE_HOST"] = _PROCESSOR
from scripts.r13_ci_lab.app_entry import install, record
install()
import api
from routers import mailboxes
from shared.mailbox_security import GMAIL_SCOPE
from shared.mailbox_single_test import single_test_subject
from fastapi import Depends, HTTPException, Request


def _synthetic_mail():
    from docx import Document
    document = Document()
    document.add_paragraph("Organ: SYNTHETIC BENI SOURCE.")
    document.add_paragraph("Fixed mailbox LAB fixture only; no real client or legal deadline.")
    original = io.BytesIO(); document.save(original)
    frozen = io.BytesIO()
    with zipfile.ZipFile(original) as source, zipfile.ZipFile(frozen, "w", zipfile.ZIP_DEFLATED) as target:
        for name in sorted(source.namelist()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            target.writestr(info, source.read(name))
    attachment = frozen.getvalue()
    message = EmailMessage(policy=policy.SMTP)
    message["From"] = "synthetic-sender@example.invalid"
    message["To"] = "synthetic-a@example.invalid"
    message["Subject"] = "Fixed synthetic mailbox intake qualification"
    message["Date"] = "Sat, 07 Nov 2026 12:00:00 +0000"
    message["Message-ID"] = "<mailbox-native-09@example.invalid>"
    message.set_content("SYNTHETIC: existing-owner case intake; professional review required.")
    message.add_attachment(attachment, maintype="application", subtype="vnd.openxmlformats-officedocument.wordprocessingml.document",
                           filename="synthetic-mailbox-native.docx")
    message.set_boundary("vindex-native-mailbox-09-fixed")
    return message.as_bytes(), attachment


_RAW, _ATTACHMENT = _synthetic_mail()
_OCCURRENCE = "SyntheticMailboxNative09"
_PIPELINE = None


def _mail_response(request):
    assert _PIPELINE is not None and request.method == "GET"
    assert request.headers["authorization"] == "Bearer synthetic-mail-access"
    origin = "https://gmail.googleapis.com/gmail/v1/users/me"
    if str(request.url).startswith(origin + "/history?"):
        query = dict(request.url.params)
        assert set(query) == {"startHistoryId", "labelId", "maxResults"}
        assert query["labelId"] == "SyntheticLabel" and query["maxResults"] == "100"
        assert query["startHistoryId"] in {_PIPELINE["start"], _PIPELINE["next"]}
        history = [] if query["startHistoryId"] == _PIPELINE["next"] else [{
            "id": _PIPELINE["next"], "messagesAdded": [{"message": {
                "id": _OCCURRENCE, "labelIds": ["SyntheticLabel"]}}]}]
        record("MAILBOX_MIME_HTTP_MOCK", operation="history", real_provider_calls=0)
        return httpx.Response(200, json={"history": history, "historyId": _PIPELINE["next"]})
    assert str(request.url) == origin + "/messages/" + _OCCURRENCE + "?format=raw"
    record("MAILBOX_MIME_HTTP_MOCK", operation="raw", raw_sha256=hashlib.sha256(_RAW).hexdigest(),
           real_provider_calls=0)
    return httpx.Response(200, json={"id": _OCCURRENCE,
        "raw": base64.urlsafe_b64encode(_RAW).rstrip(b"=").decode("ascii")})


@api.app.post("/__mailbox_native/single-test/{connection_id}", include_in_schema=False)
async def admit_test_message(connection_id: UUID, context=Depends(mailboxes.authenticated)):
    """Bind the isolated test server to the exact connection created by native login A."""
    cid = str(connection_id)
    runtime = mailboxes.load_runtime(context.supa)
    row = await runtime.repository.get_connection(context.actor.user_id, cid)
    if (not row or row["state"] != "ACTIVE" or row["account_id"] != "synthetic-a@example.invalid"
            or row["provider"] != "gmail" or row["selection"]["id"] != "SyntheticLabel"
            or context.verified_email != row["account_id"]):
        raise HTTPException(403, "Fixture connection unavailable")
    if os.environ.get("VINDEX_MAILBOX_SINGLE_TEST_CONNECTION_ID") not in (None, cid):
        raise HTTPException(409, "Fixture connection already bound")
    os.environ["VINDEX_MAILBOX_SINGLE_TEST_CONNECTION_ID"] = cid
    return {"admitted": True}


def _test_message_http(request):
    origin = "/gmail/v1/users/me/"
    label, mid = "SyntheticLabel", "da1a001"
    subject = single_test_subject(os.environ["VINDEX_MAILBOX_SINGLE_TEST_CONNECTION_ID"])
    text = b"Fixed self-sent test message."
    fields = request.url.params
    assert request.method == "GET" and request.url.scheme == "https" and request.url.host == "gmail.googleapis.com"
    assert request.headers["authorization"] == "Bearer synthetic-mail-access"
    if request.url.path == origin + "labels/" + label:
        assert dict(fields) == {"fields": "id,name,type"}
        op, result = "label", {"id":label, "name":"Vindex-Test", "type":"user"}
    elif request.url.path == origin + "messages":
        assert set(fields) == {"labelIds", "q", "maxResults", "fields"}
        assert set(fields.get_list("labelIds")) == {label,"SENT"} and fields["maxResults"] == "2"
        assert fields["q"] == f'from:me to:me subject:"{subject}"' and fields["fields"] == "messages(id),nextPageToken"
        op, result = "filtered-list", {"messages":[{"id":mid}]}
    else:
        assert request.url.path == origin + "messages/" + mid
        if fields["format"] == "metadata":
            assert set(fields) == {"format", "metadataHeaders", "fields"}
            assert fields["fields"] == "id,labelIds,payload(headers(name,value))"
            assert set(fields.get_list("metadataHeaders")) == {"From","To","Cc","Bcc","Subject","Content-Type","Content-Disposition"}
            values = {"From":"synthetic-a@example.invalid", "To":"synthetic-a@example.invalid",
                      "Subject":subject, "Content-Type":"text/plain; charset=UTF-8"}
            op, payload = "headers", {"headers":[{"name":k, "value":v} for k,v in values.items()]}
        else:
            assert set(fields) == {"format","fields"} and fields["format"] == "full"
            payload = {"mimeType":"text/plain", "body":{"size":len(text)}}
            if "data" in fields["fields"]:
                assert fields["fields"] == "id,labelIds,payload(mimeType,filename,body(size,attachmentId,data),parts(mimeType))"
                payload["body"]["data"] = base64.urlsafe_b64encode(text).decode("ascii")
                op = "text"
            else:
                assert "snippet" not in fields["fields"] and "raw" not in fields["fields"] and "parts(" in fields["fields"]
                op = "structure"
        result = {"id":mid, "labelIds":["SENT",label], "payload":payload}
    record("MAILBOX_SINGLE_TEST_HTTP_MOCK", operation=op, real_provider_calls=0)
    return httpx.Response(200, json=result)


# The whole production callable (auth, CAS, decryption, reader, response) still
# runs. Only Gmail's upstream transport is replaced in the isolated LAB process.
mailboxes.read_single_test = partial(mailboxes.read_single_test, transport=httpx.MockTransport(_test_message_http))

# Only fixed Google transport and source arrivals are doubled. The real app
# lifecycle, authorization, RPC and encrypted feed run behind the production API.
from shared import mailbox_inbox_worker as inbox_worker

_INBOX_SOURCE = {"arrival": None}
_INBOX_SUBJECT = "Native founder INBOX qualification"
_INBOX_TEXT = b"Synthetic INBOX preview from the detached scheduler."
_REAL_INBOX_WORKER = inbox_worker.InboxWorker


def _inbox_http(request):
    assert request.method == "GET" and request.url.host == "gmail.googleapis.com"
    assert request.headers["authorization"] == "Bearer synthetic-mail-access"
    prefix = "/gmail/v1/users/me/"
    q = request.url.params
    if request.url.path == prefix + "profile":
        assert dict(q) == {"fields":"emailAddress,historyId"}
        op, payload = "baseline", {"emailAddress":"synthetic-a@example.invalid","historyId":"900"}
    elif request.url.path == prefix + "history":
        assert q["labelId"] == "INBOX" and q["historyTypes"] == "messageAdded"
        assert _INBOX_SOURCE["arrival"] is not None
        second = q.get("pageToken") == "after-first"
        claim = {"id":"902" if second else "901","messagesAdded":[{"message":{"id":"badd00","labelIds":["INBOX"]}}]}
        if q["startHistoryId"] == "902":
            op, payload = "idle", {"historyId":"902"}
        else:
            assert q["startHistoryId"] == "900"
            op, payload = "history", {"historyId":"902","history":[claim]}
            if not second:
                claim["messagesAdded"].append({"message":{"id":"00deed","labelIds":["INBOX"]}})
                payload["nextPageToken"] = "after-first"
    else:
        mid = request.url.path.removeprefix(prefix+"messages/")
        assert mid in {"badd00","00deed"} and _INBOX_SOURCE["arrival"] is not None
        old = mid == "00deed"
        payload = {"id":mid, "labelIds":["INBOX"],
                   "internalDate":str(_INBOX_SOURCE["arrival"] - (86400000 if old else 0))}
        if q["fields"] == "id,labelIds,internalDate":
            op = "old-envelope" if old else "envelope"
        elif q["format"] == "metadata":
            assert not old
            op = "headers"
            payload["payload"] = {"headers":[{"name":"Subject","value":_INBOX_SUBJECT},
                                               {"name":"Content-Type","value":"text/plain; charset=utf-8"}]}
        else:
            assert not old and q["format"] == "full" and "raw" not in q["fields"]
            body = {"size":len(_INBOX_TEXT)}
            if "data)" in q["fields"]:
                op = "text"
                body["data"] = base64.urlsafe_b64encode(_INBOX_TEXT).decode("ascii")
            else:
                op = "structure"
            payload["payload"] = {"mimeType":"text/plain","body":body}
    record("MAILBOX_INBOX_NATIVE", operation=op, real_provider_calls=0)
    return httpx.Response(200, json=payload)


def _lab_inbox_worker(supa, runtime=None):
    core = _runtime(supa) if runtime is None else runtime
    return _REAL_INBOX_WORKER(supa, runtime=core, transport=httpx.MockTransport(_inbox_http))


mailboxes.InboxWorker = _lab_inbox_worker
inbox_worker.InboxWorker = _lab_inbox_worker


@api.app.post("/__mailbox_native/inbox/{cid}/{action}", include_in_schema=False)
async def inbox_fixture(cid: UUID, action: str, context=Depends(mailboxes.authenticated)):
    row = await mailboxes.load_runtime(context.supa).repository.get_connection(context.actor.user_id, str(cid))
    if (row is None or row["state"] != "ACTIVE" or row["account_id"] != "synthetic-a@example.invalid"
            or context.verified_email != row["account_id"] or row["selection"]["id"] != "SyntheticLabel"):
        raise HTTPException(403, "Unknown synthetic fixture")
    if action == "bind":
        os.environ["VINDEX_MAILBOX_INBOX_CONNECTION_ID"] = str(cid)
    elif action == "arrive" and os.environ.get("VINDEX_MAILBOX_INBOX_CONNECTION_ID") == str(cid):
        _INBOX_SOURCE["arrival"] = int(datetime.now(timezone.utc).timestamp() * 1000)
        # Registration already occurred at startup, before the dynamic fixture's connection existed.
        startup, = (f for f in api.app.router.on_startup if f.__module__ == inbox_worker.__name__)
        await startup()
    else:
        raise HTTPException(400, "Unknown fixture operation")
    return {"accepted":True}



@api.app.post("/__mailbox_native/admit", include_in_schema=False)
async def admit_pipeline(request: Request, context=Depends(mailboxes.authenticated)):
    """LAB-only fixed fixture admission, never a production authorization API."""
    global _PIPELINE
    body = await request.json()
    if type(body) is not dict or set(body) != {"connection_id", "matter_id"}:
        raise HTTPException(400, "Fixed LAB fixture references required")
    try:
        cid, mid = str(UUID(body["connection_id"])), str(UUID(body["matter_id"]))
    except Exception:
        raise HTTPException(400, "Fixed LAB fixture references required") from None
    from shared.mailbox_runtime import load_runtime
    from shared.mailbox_ingress import IntakeBridge, receipt_id
    runtime = load_runtime(context.supa)
    uid = context.actor.user_id
    row = await runtime.repository.get_connection(uid, cid)
    if not row or row["state"] != "ACTIVE" or row["selection"]["id"] != "SyntheticLabel":
        raise HTTPException(404, "Fixture connection unavailable")
    bridge = IntakeBridge(context.supa)
    if not await bridge.matter(await bridge.user(uid), mid):
        raise HTTPException(404, "Fixture matter unavailable")
    if _PIPELINE is not None:
        if (_PIPELINE["uid"], _PIPELINE["cid"], _PIPELINE["mid"]) != (uid, cid, mid):
            raise HTTPException(409, "One exact LAB fixture only")
        return _PIPELINE["public"]
    start = row["cursor"]["history_id"]
    grant = {"user_id": uid, "connection_id": cid, "selection_id": "SyntheticLabel",
        "occurrence_id": _OCCURRENCE, "raw_sha256": hashlib.sha256(_RAW).hexdigest(),
        "matter_id": mid, "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
        "classification": "SYNTHETIC", "use_preparation_rules": True,
        "processor_destinations": [["model", _PROCESSOR], ["embedding", _PROCESSOR],
                                   ["vector", _PROCESSOR], ["ocr", "local:tesseract"]]}
    public = {"connection_id": cid, "matter_id": mid, "occurrence_id": _OCCURRENCE,
        "receipt_id": receipt_id(cid, _OCCURRENCE, 0), "raw_sha256": grant["raw_sha256"],
        "attachment_sha256": hashlib.sha256(_ATTACHMENT).hexdigest(),
        "start_history_id": start, "next_history_id": str(int(start) + 1)}
    _PIPELINE = {"uid": uid, "cid": cid, "mid": mid, "start": start,
                 "next": public["next_history_id"], "public": public}
    os.environ["VINDEX_MAILBOX_SYNTHETIC_ADMISSIONS"] = json.dumps([grant])
    # Startup already completed with polling OFF. Only the explicit tick below
    # runs; no unmocked background reader is started by this runtime fixture.
    os.environ["VINDEX_MAILBOX_POLL_ENABLED"] = "1"
    record("MAILBOX_PIPELINE_ADMISSION", raw_sha256=grant["raw_sha256"],
           processing_policy="EXACT_EXISTING_LOOPBACK_LOCAL_GUARDS", card_seed=False)
    return public


@api.app.post("/__mailbox_native/tick", include_in_schema=False)
async def tick_pipeline(context=Depends(mailboxes.authenticated)):
    from shared.mailbox_runtime import load_runtime
    from shared.mailbox_ingress import IntakeBridge, MailboxPoller
    if _PIPELINE is None or context.actor.user_id != _PIPELINE["uid"]:
        raise HTTPException(403, "Fixed LAB fixture unavailable")
    if not await context.recheck(context.actor):
        raise HTTPException(403, "Current fixture actor required")
    result = await MailboxPoller(load_runtime(context.supa), IntakeBridge(context.supa),
        transport=httpx.MockTransport(_mail_response)).tick(context.actor.user_id, _PIPELINE["cid"])
    record("MAILBOX_PIPELINE_TICK", status=result["status"], checkpointed=result["checkpointed"])
    return result


@api.app.post("/__mailbox_native/guarded-recovery", include_in_schema=False)
async def guarded_recovery(request: Request, context=Depends(mailboxes.authenticated)):
    """Fixed LAB-only pending-job probe; never runs the queue/tick or rewrites rows."""
    body = await request.json()
    if type(body) is not dict or set(body) != {"job_id"}:
        raise HTTPException(400, "Fixed LAB job reference required")
    try:
        jid = str(UUID(body["job_id"]))
    except Exception:
        raise HTTPException(400, "Fixed LAB job reference required") from None
    if not await context.recheck(context.actor):
        raise HTTPException(403, "Current fixture actor required")
    uid = context.actor.user_id
    if _PIPELINE is None or uid != _PIPELINE["uid"]:
        raise HTTPException(404, "Fixed LAB job unavailable")
    receipt = _PIPELINE["public"]["receipt_id"]
    async with asyncio.timeout(2):
        response = await asyncio.to_thread(lambda: context.supa.table("intake_jobs").select("*")
            .eq("id", jid).eq("uploaded_by", uid).maybe_single().execute())
    job = getattr(response, "data", None)
    if (type(job) is not dict or job.get("id") != jid or job.get("uploaded_by") != uid
            or job.get("source") != "email" or job.get("idempotency_key") != uid + ":mailbox:v1:" + receipt
            or job.get("storage_path") != uid + "/receipt/" + receipt
            or job.get("content_sha256") != hashlib.sha256(_ATTACHMENT).hexdigest()):
        raise HTTPException(404, "Fixed LAB job unavailable")
    if job.get("status") != "preprocessing":
        raise HTTPException(409, "Fixed LAB job is not pending")
    if not await context.recheck(context.actor):
        raise HTTPException(403, "Current fixture actor required")
    from shared.intake_worker import IntakeWorker
    from shared.mailbox_security import MailboxSecurityError
    worker = IntakeWorker(worker_id="mailbox-native-guarded-recovery")
    entries = {"storage": 0, "ocr": 0, "classify": 0, "extract": 0}
    download, ocr = worker._download_and_decrypt, worker._extract_text
    classify, extract = worker._classify, worker._extract_entities
    async def observe_download(path):
        entries["storage"] += 1
        return await download(path)
    def observe_ocr(path):
        entries["ocr"] += 1
        return ocr(path)
    async def observe_classify(text):
        entries["classify"] += 1
        return await classify(text)
    async def observe_extract(text):
        entries["extract"] += 1
        return await extract(text)
    worker._download_and_decrypt, worker._extract_text = observe_download, observe_ocr
    worker._classify, worker._extract_entities = observe_classify, observe_extract
    names = ("VINDEX_MAILBOX_ENABLED", "VINDEX_MAILBOX_POLL_ENABLED")
    previous = {name: os.environ.get(name) for name in names}
    denied = False
    try:
        for name in names:
            os.environ[name] = "0"
        try:
            # Keep the actual decorated entrypoint. The wrappers only observe
            # downstream entry and delegate; no guard or body is substituted.
            await asyncio.wait_for(worker._process(job), timeout=2)
        except MailboxSecurityError as error:
            denied = error.code == "MAILBOX_NOT_CONFIGURED"
        except Exception:
            denied = False
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
    restored = all(os.environ.get(name) == value for name, value in previous.items())
    if not denied or not restored or any(entries.values()) or worker._task is not None:
        raise HTTPException(500, "Fixed LAB guarded recovery did not satisfy its boundary")
    record("MAILBOX_GUARDED_RECOVERY", code="MAILBOX_NOT_CONFIGURED", **entries,
           flags_restored=True, queue_tick=False)
    return {"denied": True, "code": "MAILBOX_NOT_CONFIGURED", "entries": entries,
            "flags_restored": True, "queue_tick": False}

_original = mailboxes.load_runtime
def _runtime(supa):
    value = _original(supa)
    def response(request):
        assert request.method in {"GET", "POST"}
        if request.method == "POST" and str(request.url) == "https://oauth2.googleapis.com/token":
            fields = parse_qs(request.content.decode("ascii"), strict_parsing=True)
            assert fields["client_id"] == ["synthetic-mail-client"]
            assert fields["client_secret"] == ["synthetic-mail-client-secret"]
            if fields["grant_type"] == ["authorization_code"]:
                assert fields["redirect_uri"] == [os.environ["VINDEX_MAILBOX_GMAIL_REDIRECT_URI"]]
                digest = hashlib.sha256(fields["code_verifier"][0].encode("ascii")).digest()
                challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
                assert fields["code"] == ["synthetic-authorization-code-" + challenge]
            else:
                assert fields["grant_type"] == ["refresh_token"]
                assert fields["refresh_token"] == ["synthetic-mail-refresh"]
            record("MAILBOX_OAUTH_HTTP_MOCK", operation="token", real_provider_calls=0)
            return httpx.Response(200, json={"access_token":"synthetic-mail-access", "refresh_token":"synthetic-mail-refresh",
                "token_type":"Bearer", "expires_in":3600,
                "scope":"openid https://www.googleapis.com/auth/userinfo.email " + GMAIL_SCOPE})
        assert request.headers["authorization"] == "Bearer synthetic-mail-access"
        if request.method == "GET" and str(request.url) == "https://openidconnect.googleapis.com/v1/userinfo":
            record("MAILBOX_OAUTH_HTTP_MOCK", operation="userinfo", real_provider_calls=0)
            return httpx.Response(200, json={"sub":"synthetic-google-subject", "email_verified":True,
                                            "email":"synthetic-a@example.invalid"})
        if request.method == "GET" and str(request.url) == "https://gmail.googleapis.com/gmail/v1/users/me/labels":
            record("MAILBOX_OAUTH_HTTP_MOCK",operation="labels",real_provider_calls=0)
            return httpx.Response(200,json={"labels":[{"id":"SyntheticLabel","name":"Vindex-Test","type":"user"}]})
        assert request.method == "GET" and str(request.url) == "https://gmail.googleapis.com/gmail/v1/users/me/profile"
        record("MAILBOX_OAUTH_HTTP_MOCK", operation="profile", real_provider_calls=0)
        return httpx.Response(200, json={"emailAddress":"synthetic-a@example.invalid", "historyId":"100"})
    original_service = value.service
    def service(authorize):
        result = original_service(authorize)
        result._MailboxOAuthService__transport = httpx.MockTransport(response)
        return result
    value.service = service
    return value
mailboxes.load_runtime = _runtime
assert not api.app.dependency_overrides
record("MAILBOX_APP_BOUNDARY", auth="REAL_GOTRUE_SDK_NO_LOCAL_FALLBACK", store="REAL_POSTGREST_AND_STORAGE",
       provider="FIXED_OAUTH_MIME_HTTPX_MOCK", model_vector="DECLARED_LOOPBACK_DOUBLES")
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(api.app,host="0.0.0.0",port=8000,log_level="error",access_log=False)
