"""Mailbox linking, a one-time preview, and owner-controlled new Inbox arrivals.

Installation is explicitly disabled by default. The new authority boundary uses
fresh Supabase Auth SDK verification without the global local-JWT fallback.
OAuth is bound to the verified current Bearer fingerprint, not an invented SID.
"""
from __future__ import annotations

import asyncio
import hashlib
from html import escape
import json
import os
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, model_validator
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException

from shared.deps import _get_supa, get_current_user, security
from shared.mailbox_form_post import (
    MAX_BODY, InvalidForm, parse_google_form, read_receipt, receipt_context, seal_receipt,
)
from shared.mailbox_inbox_store import InboxStore
from shared.mailbox_inbox_worker import InboxWorker, configured_target
from shared.mailbox_repository import MailboxConflict, MailboxUnavailable
from shared.mailbox_runtime import enabled, load_runtime
from shared.mailbox_security import MailboxSecurityError, ServerActor, TokenContext
from shared.mailbox_single_test import (
    matches_owned_gmail, read_single_test, single_test_available, single_test_status, single_test_subject,
)
from shared.permissions import PermissionService
from shared.rate import limiter

_HEADERS = {"Cache-Control": "no-store", "Pragma": "no-cache", "Vary": "Authorization",
            "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY"}
_AUTH_TIMEOUT = 5.0
Provider = Literal["gmail", "microsoft"]


class SafeRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()
        async def guarded(request):
            try:
                result = await original(request)
            except RequestValidationError:
                result = JSONResponse({"detail": {"code": "MAILBOX_INVALID_REQUEST"}}, status_code=422)
            except MailboxSecurityError as exc:
                status = 404 if exc.code == "MAILBOX_NOT_CONFIGURED" else 403
                if exc.code in {"MAILBOX_PROVIDER_UNAVAILABLE", "MAILBOX_STORE_UNAVAILABLE", "MAILBOX_TOKEN_UNAVAILABLE",
                                "MAILBOX_TEST_OUTCOME_UNKNOWN"}:
                    status = 503
                elif exc.code == "MAILBOX_PROVIDER_RATE_LIMITED":
                    status = 429
                result = JSONResponse({"detail": {"code": exc.code}}, status_code=status)
            except MailboxConflict:
                result = JSONResponse({"detail": {"code": "MAILBOX_STATE_OR_VERSION_CHANGED"}}, status_code=409)
            except MailboxUnavailable:
                result = JSONResponse({"detail": {"code": "MAILBOX_STORE_UNAVAILABLE"}}, status_code=503)
            except RateLimitExceeded:
                result = JSONResponse({"detail": {"code": "MAILBOX_RATE_LIMITED"}}, status_code=429)
            except StarletteHTTPException as exc:
                code = "MAILBOX_AUTH_REQUIRED" if exc.status_code == 401 else "MAILBOX_ACCESS_UNCONFIRMED"
                result = JSONResponse({"detail": {"code": code}}, status_code=exc.status_code)
            except Exception:
                result = JSONResponse({"detail": {"code": "MAILBOX_UNAVAILABLE"}}, status_code=503)
            if (isinstance(result, JSONResponse) and request.method == "POST"
                    and request.scope["path"] == "/api/mailboxes/gmail/callback"):
                result = _callback_page(message="Google odgovor trenutno nije moguće potvrditi.", status=result.status_code)
            result.headers.update(_HEADERS)
            return result
        return guarded


router = APIRouter(prefix="/api/mailboxes", tags=["mailboxes"], route_class=SafeRoute)


@dataclass(repr=False)
class Authenticated:
    actor: ServerActor
    request: Request = field(repr=False)
    bearer: str = field(repr=False)
    supa: object = field(repr=False)

    verified_email: str | None = field(default=None, init=False, repr=False)
    pin_email: bool = field(default=False, init=False, repr=False)

    async def recheck(self, expected):
        if expected != self.actor or not enabled():
            return False
        try:
            async with asyncio.timeout(_AUTH_TIMEOUT):
                response = await asyncio.to_thread(self.supa.auth.get_user, self.bearer)
                account = getattr(response, "user", None)
                uid = getattr(account, "id", None)
                if uid != self.actor.user_id:
                    return False
                # The pilot admits exactly one verified Vindex account. An unset,
                # empty, malformed or multi-value setting matches no canonical UUID.
                if uid != os.getenv("VINDEX_MAILBOX_CONNECT_ONLY_USER_ID"):
                    return False
                # Identity is the SDK result, never a user-controlled email claim.
                user = {"user_id": uid, "email": getattr(account, "email", "") or ""}
                checked = await PermissionService.require("multi_agent")(user=user)
                if checked.get("user_id") != uid:
                    return False
                email = user["email"].casefold() if getattr(account, "email_confirmed_at", None) else None
                if self.pin_email and (not email or self.verified_email != email):
                    return False
                self.verified_email = email
                return True
        except Exception:
            return False


async def authenticated(request: Request, user=Depends(get_current_user), credentials=Depends(security)):
    if not enabled():
        raise HTTPException(404)
    if credentials is None or not isinstance(credentials.credentials, str) or not credentials.credentials:
        raise HTTPException(401)
    uid = user.get("user_id")
    try:
        if str(UUID(uid)) != uid:
            raise ValueError()
    except Exception:
        raise HTTPException(401) from None
    fingerprint = hashlib.sha256(credentials.credentials.encode("utf-8")).hexdigest()
    context = Authenticated(ServerActor(uid, "bearer-sha256:" + fingerprint), request, credentials.credentials, _get_supa())
    if not await context.recheck(context.actor):
        raise HTTPException(403)
    return context


def runtime(context=Depends(authenticated)):
    return load_runtime(context.supa)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["label", "folder"]
    id: str | None = Field(default=None, min_length=1, max_length=512)
    name: str | None = Field(default=None, min_length=1, max_length=256)
    allow_processing: Literal[False] = False

    @model_validator(mode="after")
    def exactly_one(self):
        if (self.id is None) == (self.name is None) or (self.kind=="folder" and self.name is not None):
            raise ValueError("Select one explicit label name or canonical folder identifier.")
        return self


class Connect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mailbox: str = Field(min_length=3, max_length=254)
    selection: Selection


class Callback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: str = Field(min_length=43, max_length=43)
    code: str = Field(min_length=1, max_length=4096)


def _status(row):
    # Whitelist, not "remove known secrets"; future repository fields stay private.
    from shared.mailbox_ingress import admissions
    try:configured=any(g['user_id']==row['user_id'] and g['connection_id']==row['id'] for g in admissions())
    except MailboxSecurityError:configured=False
    last=(row.get('cursor') or {}).get('last_successful_check')
    if not isinstance(last,str):last=None
    return {"connection_id": row["id"], "provider": row["provider"], "mailbox": row["mailbox"],
            "state": row["state"], "version": row["version"],
            "selection": {"kind": row["selection"]["kind"], "id": row["selection"]["id"]},
            "content_processing_allowed": False,
            "source_freshness": "UNKNOWN", "sync_started": last is not None,
            "sync_configured":configured,"last_successful_check":last}


@router.post("/{provider}/connect")
@limiter.limit("5/minute")
async def connect(provider: Provider, body: Connect, request: Request,
                  context=Depends(authenticated), core=Depends(runtime)):
    service = core.service(context.recheck)
    return await service.begin(context.actor, provider, body.mailbox, body.selection.model_dump(exclude_none=True))


@router.post("/microsoft/callback")
@limiter.limit("5/minute")
async def microsoft_callback(body: Callback, request: Request, context=Depends(authenticated), core=Depends(runtime)):
    return await core.service(context.recheck).callback(context.actor, "microsoft", body.state, body.code)


async def _bounded_mailbox_body(request, media_type):
    if request.scope.get("mailbox_callback_had_query") or request.scope.get("query_string"):
        raise InvalidForm()
    media = request.headers.getlist("content-type")
    if len(media) != 1:
        raise InvalidForm()
    parts = [part.strip().lower() for part in media[0].split(";")]
    if parts[0] != media_type or parts[1:] not in ([], ["charset=utf-8"], ['charset="utf-8"']):
        raise InvalidForm()
    if request.headers.getlist("content-encoding") not in ([], ["identity"]):
        raise InvalidForm()
    lengths = request.headers.getlist("content-length")
    if lengths and (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdecimal()
                    or len(lengths[0]) > 8 or int(lengths[0]) > MAX_BODY):
        raise InvalidForm()
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BODY:
            raise InvalidForm()
        data.extend(chunk)
    return bytes(data)


@router.post("/gmail/callback", include_in_schema=False)
@limiter.limit("5/minute")
async def google_form_callback(request: Request):
    if not enabled():
        raise HTTPException(404)
    # A browser may suppress Origin/Referer or serialize the origin as null.
    # Neither proves identity. This handler cannot consume state or call Google.
    origins = request.headers.getlist("origin")
    if origins not in ([], ["null"], ["https://accounts.google.com"]):
        return _callback_page(message="Poreklo Google odgovora nije potvrđeno.", status=403)
    try:
        body = await _bounded_mailbox_body(request, "application/x-www-form-urlencoded")
        answer = parse_google_form(body)
    except InvalidForm:
        return _callback_page(message="Format povratnog Google odgovora nije potvrđen.", status=400)
    if answer is None:
        return _callback_page(message="Povezivanje je otkazano ili nije odobreno.")
    # Configuration only: this public endpoint deliberately has no DB client.
    core = load_runtime(None)
    binding = receipt_context(os.getenv("VINDEX_MAILBOX_CONNECT_ONLY_USER_ID"), core.configs)
    receipt = seal_receipt(core.cipher, binding, *answer)
    return _callback_page(receipt=receipt)


@router.post("/gmail/complete")
@limiter.limit("5/minute")
async def complete_google(request: Request, context=Depends(authenticated), core=Depends(runtime)):
    binding = receipt_context(context.actor.user_id, core.configs)
    receiver = urlsplit(binding.connection_id)
    origin = "https://" + receiver.netloc.lower().removesuffix(":443")
    # Under no-referrer even a same-origin browser POST may serialize Origin as null.
    # A fresh bearer and a still-live state bound to that exact session are mandatory.
    if (request.headers.getlist("sec-fetch-site") not in ([], ["same-origin"])
            or request.headers.getlist("origin") not in ([], ["null"], [origin])):
        raise HTTPException(403)
    try:
        body = await _bounded_mailbox_body(request, "application/json")
    except InvalidForm:
        raise HTTPException(400) from None
    state, code = read_receipt(body, core.cipher, binding)
    return await core.service(context.recheck).callback(context.actor, "gmail", state, code)


@router.get("/connections/{connection_id}")
async def status(connection_id: UUID, context=Depends(authenticated), core=Depends(runtime)):
    row = await core.repository.get_connection(context.actor.user_id, str(connection_id))
    if not row:
        raise HTTPException(404)
    if not await context.recheck(context.actor):
        raise HTTPException(403)
    return _status(row)


@router.get("/connections")
async def connections(single_test: Literal["1"] | None = None, inbox_auto: Literal["1"] | None = None,
                      context=Depends(authenticated), core=Depends(runtime)):
    rows = await core.repository.list_connections(context.actor.user_id)
    if not await context.recheck(context.actor):
        raise HTTPException(403)
    result = {"enabled": True, "providers": [{"provider": name, "configured": name in core.configs,
             "readonly": True, "content_processing_allowed": False} for name in ("gmail", "microsoft")],
            "connections": [_status(row) for row in rows]}
    if single_test:
        for row in rows:
            if single_test_available(core, context, row):
                result["single_test_connection_id"] = row["id"]
                break
    if inbox_auto:
        for row in rows:
            if _has_inbox_access(context, row, row["id"]):
                result["inbox_auto_connection_id"] = row["id"]
                break
    return result


async def _single_test_actor(request: Request, context=Depends(authenticated)):
    if not context.verified_email:
        raise HTTPException(403)
    if request.scope.get("mailbox_callback_had_query") or request.scope.get("query_string"):
        raise HTTPException(400)
    context.pin_email = True
    return context


@router.get("/connections/{connection_id}/test-message")
async def test_message_status(connection_id: UUID, context=Depends(_single_test_actor), core=Depends(runtime)):
    return await single_test_status(core, context, str(connection_id), context.verified_email)


@router.post("/connections/{connection_id}/test-message")
@limiter.limit("5/minute")
async def test_message_read(connection_id: UUID, request: Request,
                            context=Depends(_single_test_actor), core=Depends(runtime)):
    config = core.configs.get("gmail")
    if config is None:
        raise HTTPException(404)
    config.validate()
    receiver = urlsplit(config.redirect_uri)
    if (request.headers.getlist("sec-fetch-site") not in ([], ["same-origin"])
            or request.headers.getlist("origin") not in ([], [f"{receiver.scheme}://{receiver.netloc}"])):
        raise HTTPException(403)
    try:
        body = await _bounded_mailbox_body(request, "application/json")
        if json.loads(body) != {}:
            raise InvalidForm()
    except (ValueError, UnicodeError, RecursionError):
        raise HTTPException(400) from None

    cid = str(connection_id)
    try:
        preview = await read_single_test(core, context, cid, context.verified_email)
    except MailboxSecurityError as exc:
        states = {"MAILBOX_TEST_NOT_FOUND": "waiting", "MAILBOX_TEST_AMBIGUOUS": "ambiguous",
                  "MAILBOX_TEST_MISMATCH": "unsupported", "MAILBOX_TEST_UNSUPPORTED": "unsupported",
                  "MAILBOX_TEST_USED": "used"}
        if exc.code not in states:
            raise
        return {"state": states[exc.code], "subject": single_test_subject(cid)}
    return {"state": "read", "subject": preview["subject"], "text": preview["text"]}


def _has_inbox_access(context, row, cid):
    uid = context.actor.user_id
    return (configured_target() == (uid, cid) and row is not None and row["state"] == "ACTIVE"
            and matches_owned_gmail(row, uid, cid, context.verified_email))


async def _inbox_actor(connection_id: UUID, request: Request, context=Depends(authenticated), core=Depends(runtime)):
    cid = str(connection_id)
    if not context.verified_email or configured_target() != (context.actor.user_id, cid):
        raise HTTPException(403)
    context.pin_email = True
    row = await core.repository.get_connection(context.actor.user_id, cid)
    if not _has_inbox_access(context, row, cid) or not await context.recheck(context.actor):
        raise HTTPException(403)
    return context


def _inbox_status_view(sub):
    if sub is None:
        return {"state": "off", "last_checked_at": None, "issue": None, "skipped_count": 0}
    issues = {"temporary": "retrying", "history_expired": "history_gap", "reauth_required": "reauth_required",
              "permission": "permission", "configuration": "configuration"}
    reason = sub["issue"]
    issue = issues.get(reason, "configuration") if reason else None
    return {"state": "needs_attention" if issue and issue != "retrying" else "active",
            "last_checked_at": sub["last_checked_at"], "issue": issue, "skipped_count": sub["skipped_count"]}


@router.get("/connections/{connection_id}/inbox-auto")
async def inbox_status(connection_id: UUID, request: Request, context=Depends(_inbox_actor)):
    if request.query_params:
        raise HTTPException(400)
    row = await InboxStore(context.supa).status(context.actor.user_id, str(connection_id))
    if not await context.recheck(context.actor):
        raise HTTPException(403)
    return _inbox_status_view(row)


@router.post("/connections/{connection_id}/inbox-auto")
@limiter.limit("8/minute")
async def inbox_control(connection_id: UUID, request: Request, context=Depends(_inbox_actor), core=Depends(runtime)):
    origin = urlsplit(core.configs["gmail"].redirect_uri)
    if (request.headers.getlist("sec-fetch-site") not in ([], ["same-origin"])
            or request.headers.getlist("origin") not in ([], [f"{origin.scheme}://{origin.netloc}"])):
        raise HTTPException(403)
    try:
        body = json.loads(await _bounded_mailbox_body(request, "application/json"), object_pairs_hook=_unique_control)
    except (ValueError, UnicodeError, RecursionError):
        raise HTTPException(400) from None
    if body not in ({"action": "enable"}, {"action": "pause"}):
        raise HTTPException(400)
    cid, uid = str(connection_id), context.actor.user_id
    store = InboxStore(context.supa)
    if body["action"] == "pause":
        await store.stop(uid, cid)
        sub = None
    else:
        sub = await InboxWorker(context.supa, runtime=core).activate(
            uid, cid, context.verified_email, recheck=lambda: context.recheck(context.actor))
    if not await context.recheck(context.actor):
        raise HTTPException(403)
    return _inbox_status_view(sub)


def _unique_control(pairs):
    if len(pairs) != len(dict(pairs)):
        raise ValueError("duplicate control")
    return dict(pairs)


@router.get("/connections/{connection_id}/inbox-auto/messages")
@limiter.limit("30/minute")
async def inbox_messages(connection_id: UUID, request: Request, context=Depends(_inbox_actor), core=Depends(runtime)):
    uid, cid = context.actor.user_id, str(connection_id)
    store = InboxStore(context.supa)
    sub = await store.status(uid, cid)
    if sub is None:
        raise HTTPException(409)
    generation = sub["generation"]
    binding = TokenContext(uid, cid, "gmail", "gmail_inbox_page")
    before = None
    if request.query_params:
        cursor = request.query_params.get("cursor", "")
        if len(request.query_params.multi_items()) != 1 or not cursor or len(cursor) > 1024:
            raise HTTPException(400)
        try:
            page = json.loads(core.cipher.decrypt(cursor, binding))
            if not isinstance(page, dict) or set(page) != {"generation", "before"} or page["generation"] != generation:
                raise ValueError()
            before = page["before"]
        except (ValueError, MailboxSecurityError):
            raise HTTPException(400) from None
    entries = await store.list_messages(uid, cid, before=before)
    worker = InboxWorker(context.supa, runtime=core)
    messages = []
    for entry in entries[:20]:
        if entry["generation"] != generation:
            raise HTTPException(409)
        preview = worker.open_preview(uid, cid, generation, entry["message_id"], entry["envelope"])
        messages.append({"subject": preview["subject"], "text": preview["text"], "received_at": entry["received_at"],
                         "availability": {"full": "text", "excerpt": "limited", "subject_only": "unavailable"}[preview["availability"]]})
    next_cursor = None
    if len(entries) > 20:
        last = entries[19]
        anchor = {"received_at": last["received_at"], "message_id": last["message_id"]}
        next_cursor = core.cipher.encrypt(json.dumps({"generation": generation, "before": anchor}), binding)
    current = await store.status(uid, cid)
    if current is None or current["generation"] != generation or not await context.recheck(context.actor):
        raise HTTPException(403)
    return {"messages": messages, "next_cursor": next_cursor}


@router.post("/connections/{connection_id}/refresh")
@limiter.limit("5/minute")
async def refresh(connection_id: UUID, request: Request,
                  context=Depends(authenticated), core=Depends(runtime)):
    return await core.service(context.recheck).refresh(context.actor, str(connection_id))


@router.post("/connections/{connection_id}/disconnect")
@limiter.limit("5/minute")
async def disconnect(connection_id: UUID, request: Request,
                     context=Depends(authenticated), core=Depends(runtime)):
    return await core.service(context.recheck).disconnect(context.actor, str(connection_id))


_CALLBACK_SCRIPT = r"""/* The current Vindex session completes the same-origin mailbox link. */
(function () {
  'use strict';
  var out = document.getElementById('mailbox-result');
  var url = new URL(location.href);
  var provider = /^\/api\/mailboxes\/(gmail|microsoft)\/callback$/.exec(url.pathname);
  history.replaceState(null, '', url.pathname);
  if (!provider) return;

  var endpoint, body;
  if (provider[1] === 'gmail') {
    var meta = document.querySelector('meta[name="vindex-mailbox-receipt"]');
    var receipt = meta && meta.getAttribute('content');
    if (meta) meta.remove();
    if (url.search || url.hash) {
      out.textContent = 'Google odgovor je stigao izvan očekivanog obrasca. Vratite se u Vindex.';
      return;
    }
    if (!receipt) {
      out.textContent = 'Na ovoj stranici više nema Google odgovora. Vratite se u Vindex i osvežite veze.';
      return;
    }
    if (receipt.length > 16384 || !/^mbx1:[A-Za-z0-9_-]{1,32}:[A-Za-z0-9_-]+$/.test(receipt)) {
      out.textContent = 'Google potvrda ima neočekivan oblik. Započnite povezivanje ponovo u Vindexu.';
      return;
    }
    endpoint = '/api/mailboxes/gmail/complete';
    body = {receipt: receipt};
  } else {
    var params = new URLSearchParams(!url.hash && url.search.length <= 16385 ? url.search : '');
    var allowed = ['code', 'state', 'scope', 'iss', 'error', 'error_description', 'error_uri', 'session_state'];
    var seen = new Set();
    var valid = Array.from(params.keys()).every(function (name) {
      if (seen.has(name) || allowed.indexOf(name) < 0 || params.get(name).length > 4096) return false;
      seen.add(name);
      return true;
    });
    var code = params.get('code'), state = params.get('state');
    if (valid && !code && params.get('error')) {
      out.textContent = 'Povezivanje je otkazano ili nije odobreno. Vratite se u Vindex.';
      return;
    }
    if (!valid || params.has('error') || !code || !/^[A-Za-z0-9_-]{43}$/.test(state || '')) {
      out.textContent = 'Povezivanje nije potvrđeno. Vratite se u Vindex i započnite ponovo.';
      return;
    }
    endpoint = '/api/mailboxes/microsoft/callback';
    body = {state: state, code: code};
  }
  if (!window.VxSesija || !window.VxApi) {
    out.textContent = 'Sesija nije dostupna. Vratite se u Vindex.';
    return;
  }
  VxSesija.proveri();
  var token = VxSesija.token();
  if (!token) {
    out.textContent = 'Prijava je potrebna. Vratite se u Vindex i započnite povezivanje ponovo.';
    return;
  }
  out.textContent = 'Proveravamo potvrđeni nalog…';
  VxApi.send(endpoint, {metod: 'POST', token: token, telo: body}).then(function (response) {
    var data = response.podaci;
    var linked = response.ok && !response.neispravanOdgovor && data &&
      data.provider === provider[1] && data.state === 'ACTIVE' && data.content_processing_allowed === false &&
      data.initial_sync_required === (provider[1] === 'microsoft') && typeof data.connection_id === 'string' &&
      /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(data.connection_id);
    out.textContent = linked ? 'Nalog je povezan za podešavanje. Čitanje pošte još nije pokrenuto.' :
      'Povezivanje nije potvrđeno. Vratite se u Vindex i proverite status veze.';
  }, function () {
    out.textContent = 'Povezivanje nije potvrđeno. Vratite se u Vindex i proverite status veze.';
  });
})();"""


@router.get("/callback.js", include_in_schema=False)
async def callback_script():
    if not enabled():
        raise HTTPException(404)
    return Response(_CALLBACK_SCRIPT, media_type="application/javascript", headers=_HEADERS)


@router.get("/{provider}/callback", include_in_schema=False)
async def callback_bridge(provider: Provider, request: Request):
    if not enabled():
        raise HTTPException(404)
    # Prevent the application access logger from rendering authorization codes.
    # External proxy logging still needs explicit release qualification.
    request.scope["query_string"] = b""
    return _callback_page()


def _callback_page(*, receipt=None, message=None, status=200):
    # Only server-generated AEAD ciphertext can enter this document.
    meta = f'<meta name="vindex-mailbox-receipt" content="{escape(receipt, quote=True)}">' if receipt else ""
    scripts = "" if message else (
        '<script src="/v2/app/src/session.js"></script><script src="/v2/app/src/api.js"></script>'
        '<script src="/api/mailboxes/callback.js"></script>'
    )
    html = f"""<!doctype html><html lang="sr-Latn"><meta charset="utf-8">{meta}
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Vindex — povezivanje pošte</title>
<main><h1>Povezivanje pošte</h1><p id="mailbox-result" role="status">{escape(message or "Provera sesije…")}</p>
<a href="/app#/podesavanja/integracije">Vrati se u Vindex</a></main>{scripts}</html>"""
    return HTMLResponse(html, status_code=status, headers=_HEADERS)


def install_routes(app):
    if enabled():
        app.include_router(router)
