"""Mailbox account-link routes; no mail processing, model, approval or sending.

Installation is explicitly disabled by default. The new authority boundary uses
fresh Supabase Auth SDK verification without the global local-JWT fallback.
OAuth is bound to the verified current Bearer fingerprint, not an invented SID.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, model_validator
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException

from shared.deps import _get_supa, get_current_user, security
from shared.mailbox_repository import MailboxConflict, MailboxUnavailable
from shared.mailbox_runtime import enabled, load_runtime
from shared.mailbox_security import MailboxSecurityError, ServerActor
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
                if exc.code in {"MAILBOX_PROVIDER_UNAVAILABLE", "MAILBOX_STORE_UNAVAILABLE", "MAILBOX_TOKEN_UNAVAILABLE"}:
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
                return checked.get("user_id") == uid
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


@router.post("/{provider}/callback")
@limiter.limit("5/minute")
async def callback(provider: Provider, body: Callback, request: Request,
                   context=Depends(authenticated), core=Depends(runtime)):
    return await core.service(context.recheck).callback(context.actor, provider, body.state, body.code)


@router.get("/connections/{connection_id}")
async def status(connection_id: UUID, context=Depends(authenticated), core=Depends(runtime)):
    row = await core.repository.get_connection(context.actor.user_id, str(connection_id))
    if not row:
        raise HTTPException(404)
    if not await context.recheck(context.actor):
        raise HTTPException(403)
    return _status(row)


@router.get("/connections")
async def connections(context=Depends(authenticated), core=Depends(runtime)):
    rows = await core.repository.list_connections(context.actor.user_id)
    if not await context.recheck(context.actor):
        raise HTTPException(403)
    return {"enabled": True, "providers": [{"provider": name, "configured": name in core.configs,
             "readonly": True, "content_processing_allowed": False} for name in ("gmail", "microsoft")],
            "connections": [_status(row) for row in rows]}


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


_CALLBACK_SCRIPT = r"""/* Same-origin account-link completion; no token persistence or provider call. */
(function(){
  'use strict';
  var out=document.getElementById('mailbox-result'), u=new URL(location.href);
  var m=/^\/api\/mailboxes\/(gmail|microsoft)\/callback$/.exec(u.pathname);
  history.replaceState(null,'',u.pathname);
  var gmail=m&&m[1]==='gmail';
  var raw=gmail?u.hash.slice(1):u.search.slice(1);
  var correctChannel=gmail?!u.search:!u.hash;
  if(gmail&&!correctChannel){
    out.textContent='Google odgovor je stigao izvan očekivanog dela povratne adrese. Vratite se u Vindex.';
    return;
  }
  if(gmail&&!raw){
    out.textContent='Na ovoj stranici više nema Google odgovora. Vratite se u Vindex i osvežite veze.';
    return;
  }
  var params=new URLSearchParams(correctChannel&&raw.length<=16384?raw:'');
  var code=params.get('code'),state=params.get('state');
  var names=Array.from(params.keys()),aux=['scope','iss','error','error_description','error_uri'];
  if(gmail)aux=aux.concat(['authuser','prompt','hd']);
  if(m&&m[1]==='microsoft')aux=aux.concat(['session_state']);
  var known=['code','state'].concat(aux),seen=new Set();
  var validCode=code&&code.length<=4096&&(!gmail||/^[\x21-\x7e]+$/.test(code));
  var validState=state&&/^[A-Za-z0-9_-]{43}$/.test(state);
  var hasError=params.has('error');
  var canIgnoreExtension=gmail&&validCode&&validState&&!hasError;
  var reservedGoogleField=/token|secret|password|verifier|assertion|credential|^error|^(?:response|authorization|authorization_code|expires_in|expires_at|at_hash|c_hash)$/i;
  // Only code and state enter the authenticated POST. Ignore bounded extensions on
  // Gmail code responses; token-bearing or ambiguous returns are a different flow.
  var shape=m&&correctChannel&&(!gmail||(names.length<=32&&!/%(?![0-9a-f]{2})/i.test(raw)))&&names.every(function(k){
    var value=params.get(k),key=gmail?k.toLowerCase():k;
    if(seen.has(key)||value.length>4096)return false;
    seen.add(key);
    if(gmail&&/[\u0000-\u001f\u007f\ufffd]/.test(value))return false;
    if(known.indexOf(k)>=0)return true;
    return canIgnoreExtension&&/^[A-Za-z0-9._-]{1,64}$/.test(k)&&
      known.indexOf(key)===-1&&!reservedGoogleField.test(k);
  });
  if(gmail&&(hasError?params.has('code'):params.has('error_description')||params.has('error_uri')))shape=false;
  var cancelled=shape&&!code&&params.get('error');
  var valid=shape&&!hasError&&validCode&&validState;
  if(cancelled){out.textContent='Povezivanje je otkazano ili nije odobreno. Vratite se u Vindex.';return;}
  if(!valid){
    out.textContent=gmail?'Podaci u Google odgovoru nisu potpuni ili imaju neočekivan oblik. Vratite se u Vindex.':
      'Povezivanje nije potvrđeno. Vratite se u Vindex i započnite ponovo.';
    return;
  }
  if(!window.VxSesija||!window.VxApi){out.textContent='Sesija nije dostupna. Vratite se u Vindex.';return;}
  VxSesija.proveri();
  var token=VxSesija.token();
  if(!token){out.textContent='Prijava je potrebna. Vratite se u Vindex i započnite povezivanje ponovo.';return;}
  out.textContent='Proveravamo potvrđeni nalog…';
  VxApi.send('/api/mailboxes/'+m[1]+'/callback',{metod:'POST',token:token,telo:{state:state,code:code}})
    .then(function(r){
      code=null;state=null;token=null;
      out.textContent=r.ok?'Nalog je povezan za podešavanje. Čitanje pošte još nije pokrenuto.':
        'Povezivanje nije potvrđeno. Sesija ili dozvola je promenjena; započnite ponovo u Vindexu.';
    },function(){code=null;state=null;token=null;out.textContent='Povezivanje nije potvrđeno; započnite ponovo u Vindexu.';});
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
    html = """<!doctype html><html lang="sr-Latn"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Vindex — povezivanje pošte</title>
<main><h1>Povezivanje pošte</h1><p id="mailbox-result" role="status">Provera sesije…</p>
<a href="/app#/podesavanja/integracije">Vrati se u Vindex</a></main>
<script src="/v2/app/src/session.js"></script><script src="/v2/app/src/api.js"></script>
<script src="/api/mailboxes/callback.js"></script></html>"""
    return HTMLResponse(html, headers=_HEADERS)


def install_routes(app):
    if enabled():
        app.include_router(router)
