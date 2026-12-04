"""Inert mailbox OAuth/account-link core; no routes, env reads, startup or legacy store.

The caller supplies current server authentication, explicitly enabled configuration
and the server-only mailbox repository. Tests use HTTPX transport doubles. This
module by itself does not connect a mailbox or permit mail content processing.
"""
from __future__ import annotations

import base64
import hashlib
import inspect
import json
import re
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlsplit

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
_GMAIL_LINK_SCOPES = ("openid", "email", GMAIL_SCOPE)
_GOOGLE_SCOPE_ALIASES = {
    "https://www.googleapis.com/auth/userinfo.email": "email",
    "https://www.googleapis.com/auth/userinfo.profile": "profile",
}
MICROSOFT_SCOPE = "https://graph.microsoft.com/Mail.Read"
_PROVIDERS = {"gmail", "microsoft"}
_MAX_TOKEN = 16384
_MAX_JSON = 65536
_STATE_SECONDS = 600
MICROSOFT_FOLDER_ALIASES = frozenset(('archive','clutter','conflicts','conversationhistory','deleteditems','drafts','inbox','junkemail','localfailures','msgfolderroot','outbox','recoverableitemsdeletions','scheduled','searchfolders','sentitems','serverfailures','syncissues'))


class MailboxSecurityError(Exception):
    """Safe fixed classification, never provider text, token or plaintext."""

    def __init__(self, code="MAILBOX_ACCESS_UNCONFIRMED"):
        self.code = code
        super().__init__(code)


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _opaque(value, maximum=_MAX_TOKEN):
    if not isinstance(value, str) or not 1 <= len(value) <= maximum:
        raise MailboxSecurityError("MAILBOX_INVALID_CONFIGURATION")
    if any(ord(ch) < 33 or ord(ch) > 126 for ch in value):
        raise MailboxSecurityError("MAILBOX_INVALID_CONFIGURATION")
    return value


def _mailbox(value):
    if not isinstance(value, str) or not 3 <= len(value) <= 254 or value.count("@") != 1:
        raise MailboxSecurityError("MAILBOX_INVALID_ACCOUNT")
    if any(ch.isspace() or ord(ch) < 33 or ord(ch) > 126 for ch in value):
        raise MailboxSecurityError("MAILBOX_INVALID_ACCOUNT")
    return value.casefold()


@dataclass(frozen=True)
class TokenContext:
    user_id: str
    connection_id: str
    provider: str
    kind: str

    def aad(self):
        gmail_context = self.provider == "gmail" and self.kind in {
            "gmail_form_post_receipt", "gmail_inbox_preview", "gmail_inbox_page",
        }
        if self.provider not in _PROVIDERS or (self.kind not in {"credentials", "pkce_verifier"} and not gmail_context):
            raise MailboxSecurityError("MAILBOX_TOKEN_UNAVAILABLE")
        if not isinstance(self.user_id, str) or not self.user_id or not isinstance(self.connection_id, str) or not self.connection_id:
            raise MailboxSecurityError("MAILBOX_TOKEN_UNAVAILABLE")
        return json.dumps(
            ["beni-mailbox-token-v1", self.user_id, self.connection_id, self.provider, self.kind],
            separators=(",", ":"), ensure_ascii=True,
        ).encode("ascii")


class TokenCipher:
    """Strict AEAD envelope with explicit configured key IDs and contextual AAD."""

    def __init__(self, keys: dict[str, bytes], active_key_id: str):
        if not isinstance(keys, dict) or not keys or active_key_id not in keys:
            raise MailboxSecurityError("MAILBOX_TOKEN_UNAVAILABLE")
        if any(not isinstance(k, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", k)
               or not isinstance(v, bytes) or len(v) != 32 for k, v in keys.items()):
            raise MailboxSecurityError("MAILBOX_TOKEN_UNAVAILABLE")
        self.__keys = dict(keys)
        self.__active = active_key_id

    def __repr__(self):
        return "<TokenCipher configured>"

    def encrypt(self, plaintext: str, context: TokenContext) -> str:
        if not isinstance(plaintext, str) or not 1 <= len(plaintext.encode("utf-8")) <= 20000:
            raise MailboxSecurityError("MAILBOX_TOKEN_UNAVAILABLE")
        nonce = secrets.token_bytes(12)
        encrypted = AESGCM(self.__keys[self.__active]).encrypt(nonce, plaintext.encode("utf-8"), context.aad())
        return "mbx1:" + self.__active + ":" + _b64(nonce + encrypted)

    def decrypt(self, envelope: str, context: TokenContext) -> str:
        try:
            if not isinstance(envelope, str) or len(envelope) > 32768:
                raise ValueError()
            version, kid, encoded = envelope.split(":")
            if version != "mbx1" or kid not in self.__keys or not re.fullmatch(r"[A-Za-z0-9_-]+", encoded):
                raise ValueError()
            raw = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
            if len(raw) < 29 or _b64(raw) != encoded:
                raise ValueError()
            value = AESGCM(self.__keys[kid]).decrypt(raw[:12], raw[12:], context.aad()).decode("utf-8")
            if not value or len(value.encode("utf-8")) > 20000:
                raise ValueError()
            return value
        except Exception:
            raise MailboxSecurityError("MAILBOX_TOKEN_UNAVAILABLE") from None


@dataclass(frozen=True)
class ServerActor:
    user_id: str
    session_id: str = field(repr=False)

    def session_hash(self):
        try:
            if str(uuid.UUID(self.user_id)) != self.user_id or not 8 <= len(self.session_id) <= 512:
                raise ValueError()
        except Exception:
            raise MailboxSecurityError() from None
        return _sha(self.user_id + "\0" + self.session_id)


@dataclass(frozen=True)
class OAuthConfig:
    provider: str
    client_id: str
    client_secret: str = field(repr=False)
    redirect_uri: str
    enabled: bool = False

    def validate(self):
        if self.enabled is not True or self.provider not in _PROVIDERS:
            raise MailboxSecurityError("MAILBOX_NOT_CONFIGURED")
        _opaque(self.client_id, 512)
        _opaque(self.client_secret)
        try:
            target = urlsplit(self.redirect_uri)
            if (target.scheme != "https" or not target.hostname or target.username or target.password
                    or target.query or target.fragment or target.port not in (None, 443)
                    or target.path != "/api/mailboxes/" + self.provider + "/callback"):
                raise ValueError()
        except Exception:
            raise MailboxSecurityError("MAILBOX_INVALID_CONFIGURATION") from None

    @property
    def scopes(self):
        return _GMAIL_LINK_SCOPES if self.provider == "gmail" else (MICROSOFT_SCOPE, "openid", "email", "offline_access")


def _granted_scopes(value, provider):
    if not isinstance(value, str):
        raise MailboxSecurityError("MAILBOX_SCOPE_UNCONFIRMED")
    if provider == "gmail":
        return {_GOOGLE_SCOPE_ALIASES.get(scope, scope) for scope in value.split(" ") if scope}
    return {scope.removeprefix("https://graph.microsoft.com/") for scope in value.split()}


def _selection(provider, value):
    expected_kind = "label" if provider == "gmail" else "folder"
    by_name = provider == "gmail" and isinstance(value, dict) and set(value) == {"kind", "name", "allow_processing"}
    if by_name:
        name = value["name"]
        if (value["kind"] != "label" or value["allow_processing"] is not False
                or not isinstance(name, str) or not 1 <= len(name) <= 256 or name != name.strip()
                or any(ord(c) < 32 for c in name)):
            raise MailboxSecurityError("MAILBOX_SELECTION_UNCONFIRMED")
        return dict(value)
    if (not isinstance(value, dict) or set(value) != {"kind", "id", "allow_processing"}
            or value["kind"] != expected_kind or value["allow_processing"] is not False
            or not isinstance(value["id"], str) or not re.fullmatch(r"[A-Za-z0-9_=-]{1,512}", value["id"])):
        raise MailboxSecurityError("MAILBOX_SELECTION_UNCONFIRMED")
    if provider == 'microsoft' and value['id'].casefold() in MICROSOFT_FOLDER_ALIASES:
        raise MailboxSecurityError("MAILBOX_SELECTION_UNCONFIRMED")
    return dict(value)


def _timestamp(value):
    if not isinstance(value, str):
        raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None:
            raise ValueError()
        return result
    except Exception:
        raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE") from None


class MailboxOAuthService:
    """Server-auth-bound one-use code flow; no source matching or task dispatch."""

    def __init__(self, repository, cipher, configs, authorize, *, transport=None):
        if not callable(authorize):
            raise MailboxSecurityError()
        self.repo, self.cipher = repository, cipher
        self.configs, self.authorize = dict(configs), authorize
        self.__transport = transport

    async def _actor(self, actor):
        if not isinstance(actor, ServerActor):
            raise MailboxSecurityError()
        actor.session_hash()
        try:
            result = self.authorize(actor)
            if inspect.isawaitable(result):
                result = await result
        except Exception:
            raise MailboxSecurityError() from None
        if result is not True:
            raise MailboxSecurityError()

    def _config(self, provider):
        config = self.configs.get(provider)
        if not isinstance(config, OAuthConfig) or config.provider != provider:
            raise MailboxSecurityError("MAILBOX_NOT_CONFIGURED")
        config.validate()
        return config

    async def begin(self, actor, provider, expected_mailbox, selection):
        await self._actor(actor)
        config = self._config(provider)
        mailbox = _mailbox(expected_mailbox)
        selection = _selection(provider, selection)
        state, verifier = _b64(secrets.token_bytes(32)), _b64(secrets.token_bytes(64))
        state_hash = _sha(state)
        envelope = self.cipher.encrypt(verifier, TokenContext(actor.user_id, state_hash, provider, "pkce_verifier"))
        expires = datetime.now(timezone.utc) + timedelta(seconds=_STATE_SECONDS)
        await self.repo.begin_oauth(
            state_hash, actor.user_id, actor.session_hash(), provider, envelope,
            mailbox, config.redirect_uri, selection, expires.isoformat(),
        )
        params = {
            "client_id": config.client_id, "redirect_uri": config.redirect_uri,
            "response_type": "code", "scope": " ".join(config.scopes), "state": state,
            "code_challenge": _b64(hashlib.sha256(verifier.encode("ascii")).digest()),
            "code_challenge_method": "S256",
        }
        if provider == "gmail":
            endpoint = "https://accounts.google.com/o/oauth2/v2/auth"
            params.update(response_mode="form_post", access_type="offline", prompt="consent",
                          include_granted_scopes="false", login_hint=mailbox)
        else:
            endpoint = "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
            params.update(response_mode="query", prompt="select_account", login_hint=mailbox)
        return {"authorization_url": endpoint + "?" + urlencode(params), "expires_in": _STATE_SECONDS}

    async def _json(self, method, url, *, data=None, token=None):
        headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
        if token is not None:
            headers["Authorization"] = "Bearer " + _opaque(token)
        try:
            timeout = httpx.Timeout(15.0, connect=5.0)
            async with httpx.AsyncClient(transport=self.__transport, timeout=timeout, follow_redirects=False, trust_env=False) as client:
                async with client.stream(method, url, data=data, headers=headers) as response:
                    if response.status_code in (400, 401, 403):
                        raise MailboxSecurityError("MAILBOX_CONSENT_REQUIRED")
                    if response.status_code == 429:
                        raise MailboxSecurityError("MAILBOX_PROVIDER_RATE_LIMITED")
                    if response.status_code != 200:
                        raise MailboxSecurityError("MAILBOX_PROVIDER_UNAVAILABLE")
                    if response.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                        raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
                    if response.headers.get("content-encoding", "identity").lower() not in ("", "identity"):
                        raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > _MAX_JSON:
                            raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
                    result = json.loads(body)
                    if not isinstance(result, dict):
                        raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
                    return result
        except MailboxSecurityError:
            raise
        except Exception:
            raise MailboxSecurityError("MAILBOX_PROVIDER_UNAVAILABLE") from None

    async def callback(self, actor, provider, state, code):
        await self._actor(actor)
        config = self._config(provider)
        if not isinstance(state, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", state):
            raise MailboxSecurityError("MAILBOX_STATE_INVALID")
        code = _opaque(code, 4096)
        state_hash = _sha(state)
        pending = await self.repo.consume_oauth(state_hash, actor.user_id, actor.session_hash(), provider)
        if (not isinstance(pending, dict) or not {"expires_at", "created_at", "selection", "verifier_envelope", "expected_account"} <= set(pending)
                or pending.get("user_id") != actor.user_id
                or pending.get("session_hash") != actor.session_hash() or pending.get("provider") != provider
                or pending.get("state_hash") != state_hash or pending.get("redirect_uri") != config.redirect_uri):
            raise MailboxSecurityError("MAILBOX_STATE_INVALID")
        if _timestamp(pending["expires_at"]) <= datetime.now(timezone.utc):
            raise MailboxSecurityError("MAILBOX_STATE_INVALID")
        selection = _selection(provider, pending["selection"])
        verifier = self.cipher.decrypt(pending["verifier_envelope"], TokenContext(actor.user_id, state_hash, provider, "pkce_verifier"))
        if not re.fullmatch(r"[A-Za-z0-9_-]{86}", verifier):
            raise MailboxSecurityError("MAILBOX_STATE_INVALID")
        endpoint = ("https://oauth2.googleapis.com/token" if provider == "gmail"
                    else "https://login.microsoftonline.com/common/oauth2/v2.0/token")
        values = {
            "client_id": config.client_id, "client_secret": config.client_secret, "redirect_uri": config.redirect_uri,
            "grant_type": "authorization_code", "code": code, "code_verifier": verifier,
        }
        if provider == "microsoft":
            values["scope"] = " ".join(config.scopes)
        token = await self._json("POST", endpoint, data=values)
        access, refresh = _opaque(token.get("access_token")), _opaque(token.get("refresh_token"))
        if (not isinstance(token.get("token_type"), str) or token["token_type"].casefold() != "bearer"
                or type(token.get("expires_in")) is not int or not 1 <= token["expires_in"] <= 86400):
            raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
        scopes = _granted_scopes(token.get("scope"), provider)
        if provider == "gmail":
            if scopes != set(config.scopes):
                raise MailboxSecurityError("MAILBOX_SCOPE_UNCONFIRMED")
            # The confidential code exchange supplies this bearer token. Read
            # Google's identity directly from its HTTPS UserInfo endpoint.
            # No ID token or browser-supplied identity claims are consumed.
            identity = await self._json("GET", "https://openidconnect.googleapis.com/v1/userinfo", token=access)
            subject = identity.get("sub")
            if not isinstance(subject, str) or not re.fullmatch(r"[!-~]{1,255}", subject):
                raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
            if (identity.get("email_verified") is not True
                    or _mailbox(identity.get("email")) != _mailbox(pending["expected_account"])):
                raise MailboxSecurityError("MAILBOX_ACCOUNT_MISMATCH")
            await self._actor(actor)
            profile = await self._json("GET", "https://gmail.googleapis.com/gmail/v1/users/me/profile", token=access)
            mailbox = _mailbox(profile.get("emailAddress"))
            history = profile.get("historyId")
            if not isinstance(history, str) or not re.fullmatch(r"[0-9]{1,30}", history):
                raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
            account_id, cursor = mailbox, {"history_id": history, "page_token": None}
        else:
            if "Mail.Read" not in scopes or not {"openid", "email"} <= scopes or not scopes <= {"Mail.Read", "openid", "email", "profile", "offline_access"}:
                raise MailboxSecurityError("MAILBOX_SCOPE_UNCONFIRMED")
            profile = await self._json("GET", "https://graph.microsoft.com/oidc/userinfo", token=access)
            mailbox = _mailbox(profile.get("email"))
            account_id = _opaque(profile.get("sub"), 512)
            cursor = {"since": _timestamp(pending["created_at"]).astimezone(timezone.utc).isoformat(), "delta_link": None}
        if mailbox != _mailbox(pending["expected_account"]):
            raise MailboxSecurityError("MAILBOX_ACCOUNT_MISMATCH")
        await self._actor(actor)
        if provider == "gmail":
            # Read only metadata, after principal verification; a label filter
            # does not narrow the OAuth scope. System/absent/ambiguous labels
            # cannot turn the synthetic evaluation into an entire Inbox scan.
            label_data = await self._json("GET", "https://gmail.googleapis.com/gmail/v1/users/me/labels", token=access)
            labels = label_data.get("labels")
            if not isinstance(labels, list) or len(labels) > 10000:
                raise MailboxSecurityError("MAILBOX_SELECTION_UNCONFIRMED")
            matches = [label for label in labels if isinstance(label, dict) and label.get("type") == "user"
                       and (label.get("name") == selection["name"] if "name" in selection else label.get("id") == selection["id"])]
            if len(matches) != 1:
                raise MailboxSecurityError("MAILBOX_SELECTION_UNCONFIRMED")
            selection = _selection(provider, {"kind": "label", "id": matches[0].get("id"), "allow_processing": False})
            await self._actor(actor)
        prior = await self.repo.get_by_account(actor.user_id, provider, account_id)
        if prior:
            if prior.get("mailbox") != mailbox or prior.get("selection") != selection:
                raise MailboxSecurityError("MAILBOX_SCOPE_CHANGE_REQUIRES_REVIEW")
            connection_id, cursor = prior["id"], prior["cursor"]
            expected_version = prior["version"]
        else:
            connection_id, expected_version = str(uuid.uuid4()), None
        await self._actor(actor)
        credentials = json.dumps({"access_token": access, "refresh_token": refresh}, separators=(",", ":"))
        envelope = self.cipher.encrypt(credentials, TokenContext(actor.user_id, connection_id, provider, "credentials"))
        record = {
            "id": connection_id, "user_id": actor.user_id, "provider": provider, "account_id": account_id,
            "mailbox": mailbox, "granted_scopes": sorted(scopes), "selection": selection,
            "credential_envelope": envelope,
            "token_expires_at": (datetime.now(timezone.utc) + timedelta(seconds=token["expires_in"])).isoformat(),
            "cursor": cursor,
        }
        saved = await self.repo.link_connection(record, expected_version)
        if not isinstance(saved, dict) or saved.get("id") != connection_id or saved.get("user_id") != actor.user_id or saved.get("state") != "ACTIVE":
            raise MailboxSecurityError("MAILBOX_STORE_UNAVAILABLE")
        return {"connection_id": connection_id, "provider": provider, "mailbox": mailbox, "state": "ACTIVE",
                "content_processing_allowed": False, "initial_sync_required": provider == "microsoft"}


    async def refresh(self, actor, connection_id):
        """Explicit refresh with one DB lease and one provider attempt; no fallback."""
        await self._actor(actor)
        row = await self.repo.get_connection(actor.user_id, connection_id)
        if not isinstance(row, dict) or row.get("state") != "ACTIVE" or row.get("user_id") != actor.user_id:
            raise MailboxSecurityError("MAILBOX_CONNECTION_UNAVAILABLE")
        config = self._config(row["provider"])
        lease = str(uuid.uuid4())
        claimed = await self.repo.claim(actor.user_id, connection_id, row["version"], lease)
        known_version = claimed["version"]
        try:
            context = TokenContext(actor.user_id, connection_id, row["provider"], "credentials")
            try:
                old = json.loads(self.cipher.decrypt(claimed["credential_envelope"], context))
                if not isinstance(old, dict) or set(old) != {"access_token", "refresh_token"}:
                    raise ValueError()
                _opaque(old["access_token"])
                _opaque(old["refresh_token"])
            except Exception:
                raise MailboxSecurityError("MAILBOX_TOKEN_UNAVAILABLE") from None
            await self._actor(actor)
            endpoint = ("https://oauth2.googleapis.com/token" if row["provider"] == "gmail"
                        else "https://login.microsoftonline.com/common/oauth2/v2.0/token")
            values = {"client_id": config.client_id, "client_secret": config.client_secret,
                      "grant_type": "refresh_token", "refresh_token": old["refresh_token"]}
            if row["provider"] == "microsoft":
                values["scope"] = " ".join(config.scopes)
            token = await self._json("POST", endpoint, data=values)
            access = _opaque(token.get("access_token"))
            # Refresh endpoints may omit an unchanged refresh token. A returned
            # rotated token is committed by the same exact-version DB operation.
            refreshed = _opaque(token.get("refresh_token", old["refresh_token"]))
            if (not isinstance(token.get("token_type"), str) or token["token_type"].casefold() != "bearer"
                    or type(token.get("expires_in")) is not int or not 1 <= token["expires_in"] <= 86400):
                raise MailboxSecurityError("MAILBOX_INVALID_RESPONSE")
            if "scope" in token:
                # Refresh is bound to the stored grant, including older
                # Gmail-only connections established before OIDC linking.
                scopes = _granted_scopes(token["scope"], row["provider"])
                if scopes != set(claimed["granted_scopes"]):
                    raise MailboxSecurityError("MAILBOX_SCOPE_CHANGE_REQUIRES_REVIEW")
            await self._actor(actor)
            envelope = self.cipher.encrypt(json.dumps({"access_token": access, "refresh_token": refreshed},
                                                     separators=(",", ":")), context)
            expires = (datetime.now(timezone.utc) + timedelta(seconds=token["expires_in"])).isoformat()
            # If this DB call has an unknown outcome, keep the last known version.
            # The final release cannot overwrite a newer/uncertain credential CAS.
            saved = await self.repo.replace_credentials(actor.user_id, connection_id, known_version, lease, envelope, expires)
            known_version = saved["version"]
            return {"connection_id": connection_id, "state": "ACTIVE", "refreshed": True,
                    "token_expires_at": saved["token_expires_at"], "content_processing_allowed": False}
        finally:
            try:
                await self.repo.release(actor.user_id, connection_id, known_version, lease)
            except Exception:
                # Lease expiry is the bounded cleanup path; never retry an
                # uncertain token refresh or treat cleanup as business success.
                pass

    async def disconnect(self, actor, connection_id):
        await self._actor(actor)
        row = await self.repo.get_connection(actor.user_id, connection_id)
        if not isinstance(row, dict) or row.get("user_id") != actor.user_id:
            raise MailboxSecurityError("MAILBOX_CONNECTION_UNAVAILABLE")
        await self._actor(actor)
        saved = await self.repo.revoke(actor.user_id, connection_id, row["version"])
        if not isinstance(saved, dict) or saved.get("state") != "REVOKED" or saved.get("credential_envelope") is not None:
            raise MailboxSecurityError("MAILBOX_STORE_UNAVAILABLE")
        return {"connection_id": connection_id, "state": "REVOKED",
                "credentials_removed": True, "provider_grant_revoked": False,
                "content_processing_allowed": False}
