# -*- coding: utf-8 -*-
"""
Vindex AI — routers/client_portal.py

Klijentski portal — read-only pogled na predmet + upload dokumenata.

SQL migracija (pokrenuti JEDNOM u Supabase SQL editor):
  migrations/010_client_portal.sql  — tabela client_portal_tokens
  migrations/013_client_portal_uploads.sql — tabela client_portal_uploads

Endpoints:
  POST   /api/client-portal/token/{predmet_id}      — advokat generiše link za klijenta
  GET    /api/client-portal/tokens/{predmet_id}      — lista aktivnih tokena
  DELETE /api/client-portal/token/{token_id}         — opoziv tokena
  GET    /api/client-portal/view                     — klijent gleda predmet (bez auth)
  POST   /api/client-portal/dokument                 — klijent upload fajla (bez auth)
  GET    /api/client-portal/uploads/{predmet_id}     — advokat vidi uploadovane fajlove
  PATCH  /api/client-portal/uploads/{upload_id}/pregledano — advokat označi kao pregledano
  DELETE /api/client-portal/uploads/{upload_id}      — advokat briše upload

Bezbednost:
  - Token = HMAC-SHA256(SECRET_KEY, "{predmet_id}:{user_id}:{exp_unix}") enkodiran u hex
  - Čuva se samo SHA-256 hash tokena u DB (kao password hash → čak i DB leak ne otkriva token)
  - Backend verifikuje: HMAC validan + predmet_id u tokenu mora biti isti → nema IDOR
  - Klijent ne vidi: user_id, billing, šifrovana polja (JMBG/pasoš), napomene ročišta (interne)
  - Advokat može opozvati token u bilo kom trenutku (is_active = false)
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import os
import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field

from shared.deps import _get_supa, get_current_user
from shared.rate import limiter
from shared.attention_priority import VAZNOST_TO_CANONICAL, CRITICAL, HIGH
# FAZA 6.5: klijentski portal je DISCLOSURE povrsina prema TRECEM LICU.
# Prikazuje ISKLJUCIVO potvrdjene rokove. Politika je kanonska i deljena sa
# ostalim potrosacima -- portal nema svoje pravilo.
from shared.rokovi import filtriraj_za as _filtriraj_za, POTROSAC_KLIJENT
from shared.rok_potvrda import odluke as _odluke

# Operation Single Brain (2026-08-07): the raw literals this query filters predmet_
# hronologija.vaznost on used to be hardcoded as ["kritican", "vazno"] -- neither spelling
# any real writer of that column actually produces (routers/intake.py, services/case_pipeline.py,
# routers/onboarding.py etc. all write "kritičan" WITH the ć diacritic, and "bitan"/"važan", never
# "kritican" or "vazno"). This filter matched zero real rows in practice, so this client-facing
# "upcoming critical deadlines" section was silently empty for every case. Now derived from
# shared/attention_priority.py's own VAZNOST_TO_CANONICAL -- the same canonical translation table
# api.py already uses to read this exact column -- instead of a 4th independently-typed vocabulary.
_KLIJENT_VAZNI_VAZNOST = [w for w, canon in VAZNOST_TO_CANONICAL.items() if canon in (CRITICAL, HIGH)]

try:
    from routers.email_notif import _smtp_send as _smtp_send_email
    _EMAIL_ENABLED = True
except Exception:
    _EMAIL_ENABLED = False
    def _smtp_send_email(*args, **kwargs):  # type: ignore
        raise RuntimeError("Email nije konfigurisan")

logger = logging.getLogger("vindex.client_portal")
router = APIRouter(tags=["client-portal"])

_DEFAULT_VALJANOST_DANA = 30
_MAX_VALJANOST_DANA     = 90


# ─── Token helpers ────────────────────────────────────────────────────────────

def _secret_key() -> bytes:
    key = os.getenv("SECRET_KEY", "").strip()
    if not key:
        raise RuntimeError("SECRET_KEY env var nije postavljen")
    return key.encode()


def _generiši_token(predmet_id: str, user_id: str, exp_unix: int) -> str:
    """Generiše HMAC-SHA256 token. Nikad ne čuva u DB — čuva se samo hash."""
    msg = f"{predmet_id}:{user_id}:{exp_unix}".encode()
    sig = hmac.new(_secret_key(), msg, hashlib.sha256).hexdigest()
    payload = f"{predmet_id}:{user_id}:{exp_unix}"
    import base64
    encoded = base64.urlsafe_b64encode(payload.encode()).decode()
    return f"{encoded}.{sig}"


def _parsiraj_token(token: str) -> tuple[str, str, int, str]:
    """Parsira token → (predmet_id, user_id, exp_unix, sig). Baca ValueError ako malformirano."""
    import base64
    try:
        parts = token.split(".")
        if len(parts) != 2:
            raise ValueError("token format neispravan")
        encoded, sig = parts
        payload = base64.urlsafe_b64decode(encoded.encode() + b"==").decode()
        predmet_id, user_id, exp_str = payload.split(":")
        exp_unix = int(exp_str)
        return predmet_id, user_id, exp_unix, sig
    except Exception:
        raise ValueError("token nije validan")


def _verifikuj_token(token: str) -> tuple[str, str]:
    """
    Verifikuje HMAC potpis + rok trajanja.
    Vraća (predmet_id, advokat_user_id) ako validan.
    Baca HTTPException 401 ako nije.
    """
    try:
        predmet_id, user_id, exp_unix, sig = _parsiraj_token(token)
    except ValueError:
        raise HTTPException(status_code=401, detail="Nevažeći token.")

    if time.time() > exp_unix:
        raise HTTPException(status_code=401, detail="Token je istekao.")

    msg = f"{predmet_id}:{user_id}:{exp_unix}".encode()
    ocekivani = hmac.new(_secret_key(), msg, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, ocekivani):
        raise HTTPException(status_code=401, detail="Nevažeći token.")

    return predmet_id, user_id


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ─── Email helpers ────────────────────────────────────────────────────────────

def _email_html_portal_link(portal_url: str, predmet_naziv: str, expires_at: str) -> str:
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background:#0d1b2a;font-family:system-ui,-apple-system,sans-serif;">
<div style="max-width:560px;margin:32px auto;background:#0f2035;border:1px solid #1e3a5f;border-radius:12px;overflow:hidden;">
  <div style="background:#3b82f6;padding:20px 28px;">
    <div style="font-size:20px;font-weight:700;color:#fff;">Pristup vašem pravnom predmetu</div>
    <div style="font-size:13px;color:rgba(255,255,255,0.85);margin-top:4px;">Vindex AI — Klijentski Portal</div>
  </div>
  <div style="padding:24px 28px;">
    <p style="color:#cbd5e1;font-size:14px;">Vaš advokat vam je odobrio pristup predmetu: <strong style="color:#fff;">{predmet_naziv}</strong></p>
    <a href="{portal_url}" style="display:inline-block;margin:16px 0;padding:12px 24px;background:#3b82f6;color:#fff;border-radius:8px;text-decoration:none;font-weight:600;">Otvori klijentski portal →</a>
    <p style="color:#64748b;font-size:12px;">Link važi do: {expires_at[:10] if expires_at else '—'}<br>Ne delite ovaj link sa trećim licima.</p>
  </div>
</div></body></html>"""


async def _send_portal_email_bg(to: str, portal_url: str, predmet_naziv: str, expires_at: str) -> None:
    try:
        html = _email_html_portal_link(portal_url, predmet_naziv, expires_at)
        await asyncio.to_thread(_smtp_send_email, to, "Pristup vašem pravnom predmetu — Vindex AI", html)
        logger.info("[CLIENT_PORTAL] Email klijentu poslat: %s", to)
    except Exception as exc:
        logger.warning("[CLIENT_PORTAL] Email klijentu nije poslat: %s", exc)


async def _notify_advokat_upload_bg(advokat_uid: str, predmet_id: str, fajl_naziv: str, supa) -> None:
    try:
        prof_r = await asyncio.to_thread(
            lambda: supa.table("profiles").select("email").eq("id", advokat_uid).maybe_single().execute()
        )
        advokat_email = (prof_r.data or {}).get("email") if prof_r else None
        if not advokat_email:
            return
        html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background:#0d1b2a;font-family:system-ui,-apple-system,sans-serif;">
<div style="max-width:560px;margin:32px auto;background:#0f2035;border:1px solid #1e3a5f;border-radius:12px;overflow:hidden;">
  <div style="background:#f59e0b;padding:20px 28px;"><div style="font-size:18px;font-weight:700;color:#fff;">Klijent je uploadovao dokument</div></div>
  <div style="padding:24px 28px;">
    <p style="color:#cbd5e1;font-size:14px;">Klijent je dostavio novi dokument za predmet <strong style="color:#fff;">{predmet_id}</strong>:</p>
    <p style="color:#f59e0b;font-size:16px;font-weight:600;">{fajl_naziv}</p>
    <p style="color:#64748b;font-size:12px;">Prijavite se u Vindex AI da pregledate dokument.</p>
  </div></div></body></html>"""
        await asyncio.to_thread(_smtp_send_email, advokat_email, "Novi dokument od klijenta — Vindex AI", html)
        logger.info("[PORTAL_UPLOAD] Notifikacija advokatu poslata: %.8s", advokat_uid)
    except Exception as exc:
        logger.warning("[PORTAL_UPLOAD] Notifikacija advokatu nije poslata: %s", exc)


async def _notify_advokat_pregled_bg(advokat_uid: str, predmet_id: str, klijent_email: Optional[str], supa) -> None:
    try:
        prof_r = await asyncio.to_thread(
            lambda: supa.table("profiles").select("email").eq("id", advokat_uid).maybe_single().execute()
        )
        advokat_email = (prof_r.data or {}).get("email") if prof_r else None
        if not advokat_email:
            return
        klijent_str = klijent_email or "Klijent"
        html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background:#0d1b2a;font-family:system-ui,-apple-system,sans-serif;">
<div style="max-width:560px;margin:32px auto;background:#0f2035;border:1px solid #1e3a5f;border-radius:12px;overflow:hidden;">
  <div style="background:#10b981;padding:20px 28px;"><div style="font-size:18px;font-weight:700;color:#fff;">Klijent je pregledao predmet</div></div>
  <div style="padding:24px 28px;">
    <p style="color:#cbd5e1;font-size:14px;">{klijent_str} je potvrdio/la pregled predmeta <strong style="color:#fff;">{predmet_id}</strong> u klijentskom portalu.</p>
    <p style="color:#64748b;font-size:12px;">Prijavite se u Vindex AI za detalje.</p>
  </div></div></body></html>"""
        await asyncio.to_thread(_smtp_send_email, advokat_email, "Klijent pregledao predmet — Vindex AI", html)
    except Exception as exc:
        logger.warning("[PORTAL_PREGLED] Notifikacija advokatu nije poslata: %s", exc)


# ─── Modeli ───────────────────────────────────────────────────────────────────

class GeneriišiTokenReq(BaseModel):
    klijent_email:  Optional[str] = Field(default=None, max_length=200)
    valjanost_dana: int           = Field(default=_DEFAULT_VALJANOST_DANA, ge=1, le=_MAX_VALJANOST_DANA)


# ─── Advokat endpoints ────────────────────────────────────────────────────────

@router.post("/api/client-portal/token/{predmet_id}")
@limiter.limit("10/minute")
async def generiši_portal_token(
    predmet_id: str,
    body: GeneriišiTokenReq,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Advokat ili saradnik sa ulogom 'vodenje' generiše share link za klijenta."""
    uid  = user["user_id"]
    supa = _get_supa()

    # Primarno: proveri vlasništvo predmeta
    owner_uid = uid
    pred_r = await asyncio.to_thread(
        lambda: supa.table("predmeti")
            .select("id, naziv, status")
            .eq("id", predmet_id)
            .eq("user_id", uid)
            .execute()
    )
    if not pred_r.data:
        # Sekundarno: proveri da li je saradnik sa ulogom 'vodenje'
        try:
            sar_r = await asyncio.to_thread(
                lambda: supa.table("predmet_saradnici")
                    .select("owner_user_id, uloga")
                    .eq("predmet_id", predmet_id)
                    .eq("saradnik_user_id", uid)
                    .eq("uloga", "vodenje")
                    .maybe_single()
                    .execute()
            )
            if sar_r and sar_r.data:
                owner_uid = sar_r.data["owner_user_id"]
                pred_r = await asyncio.to_thread(
                    lambda: supa.table("predmeti")
                        .select("id, naziv, status")
                        .eq("id", predmet_id)
                        .eq("user_id", owner_uid)
                        .execute()
                )
        except Exception:
            pass
    if not pred_r.data:
        raise HTTPException(status_code=404, detail="Predmet nije pronađen.")

    # Operation Living System (Wave 5, Client Portal Red Team, REPRODUCED HIGH): both the token
    # payload and the DB row below used to be built with `uid` (the caller) even when ownership
    # was resolved via the collaborator fallback above, where the real owner is `owner_uid`.
    # _verifikuj_token/client_portal_view both look the case up by the REAL owner's user_id --
    # a collaborator-generated token's HMAC was valid but the case lookup always 404'd, while
    # this endpoint still reported ok:True and (if an email was given) actually emailed the
    # client a link that would never work, with the real owner unable to see or revoke it
    # (their own token-list/delete endpoints are scoped to their own user_id). Using owner_uid
    # consistently closes both the false-success and the owner-visibility gap.
    exp_unix = int(time.time()) + body.valjanost_dana * 86400
    token    = _generiši_token(predmet_id, owner_uid, exp_unix)
    t_hash   = _token_hash(token)
    exp_iso  = datetime.fromtimestamp(exp_unix, tz=timezone.utc).isoformat()

    try:
        r = await asyncio.to_thread(
            lambda: supa.table("client_portal_tokens").insert({
                "predmet_id":    predmet_id,
                "user_id":       owner_uid,
                "token_hash":    t_hash,
                "klijent_email": body.klijent_email,
                "is_active":     True,
                "expires_at":    exp_iso,
            }).execute()
        )
        token_id = r.data[0]["id"] if r.data else None
    except Exception as exc:
        logger.error("[CLIENT_PORTAL] DB greška pri čuvanju tokena: %s", exc)
        raise HTTPException(status_code=500, detail="Greška pri generisanju tokena.")

    base_url = os.getenv("APP_BASE_URL", "https://vindex.rs")
    portal_url = f"{base_url}/portal?token={token}"

    logger.info("[CLIENT_PORTAL] Token kreiran: predmet=%s advokat=%.8s token_id=%s exp=%s",
                predmet_id, uid, token_id, exp_iso)

    # Pošalji email klijentu ako je email naveden (fire-and-forget)
    if body.klijent_email:
        asyncio.create_task(_send_portal_email_bg(
            body.klijent_email, portal_url, pred_r.data[0]["naziv"], exp_iso
        ))

    return {
        "ok":         True,
        "token":      token,
        "token_id":   token_id,
        "portal_url": portal_url,
        "expires_at": exp_iso,
        "predmet_naziv": pred_r.data[0]["naziv"],
    }


@router.get("/api/client-portal/tokens/{predmet_id}")
@limiter.limit("30/minute")
async def lista_portal_tokena(
    predmet_id: str,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Lista aktivnih tokena za predmet (advokat vidi sve koje je kreirao)."""
    uid  = user["user_id"]
    supa = _get_supa()

    pred_r = await asyncio.to_thread(
        lambda: supa.table("predmeti")
            .select("id")
            .eq("id", predmet_id)
            .eq("user_id", uid)
            .execute()
    )
    if not pred_r.data:
        raise HTTPException(status_code=404, detail="Predmet nije pronađen.")

    try:
        r = await asyncio.to_thread(
            lambda: supa.table("client_portal_tokens")
                .select("id, klijent_email, is_active, created_at, expires_at")
                .eq("predmet_id", predmet_id)
                .eq("user_id", uid)
                .order("created_at", desc=True)
                .limit(20)
                .execute()
        )
        tokeni = r.data or []
    except Exception as exc:
        logger.warning("[CLIENT_PORTAL] DB greška lista tokena: %s", exc)
        return {"tokeni": [], "napomena": "Tabela client_portal_tokens ne postoji — pokrenite SQL migraciju."}

    return {"tokeni": tokeni}


@router.delete("/api/client-portal/token/{token_id}")
@limiter.limit("20/minute")
async def opozovi_portal_token(
    token_id: str,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Opoziva token (is_active = false). Klijent više ne može pristupiti."""
    uid  = user["user_id"]
    supa = _get_supa()

    try:
        r = await asyncio.to_thread(
            lambda: supa.table("client_portal_tokens")
                .update({"is_active": False})
                .eq("id", token_id)
                .eq("user_id", uid)
                .execute()
        )
        if not r.data:
            raise HTTPException(status_code=404, detail="Token nije pronađen.")
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("[CLIENT_PORTAL] Greška opoziva tokena: %s", exc)
        raise HTTPException(status_code=500, detail="Greška pri opozivanju tokena.")

    logger.info("[CLIENT_PORTAL] Token opozvan: id=%s advokat=%.8s", token_id, uid)
    return {"ok": True, "token_id": token_id, "is_active": False}


# ─── Klijent endpoint (bez auth) ──────────────────────────────────────────────

@router.get("/api/client-portal/view")
@limiter.limit("30/minute")
async def client_portal_view(
    request: Request,
    x_portal_token: Optional[str] = Header(default=None, alias="X-Portal-Token"),
):
    """
    Klijent pregledava predmet. Ne zahteva login — koristi portal token.
    Token se šalje u X-Portal-Token headeru (ne u URL-u da se smanji log leakage).
    """
    if not x_portal_token:
        raise HTTPException(status_code=401, detail="X-Portal-Token header je obavezan.")

    predmet_id, advokat_uid = _verifikuj_token(x_portal_token)
    t_hash = _token_hash(x_portal_token)
    supa   = _get_supa()

    # Proveri da je token aktivan u DB (opoziv)
    try:
        tok_r = await asyncio.to_thread(
            lambda: supa.table("client_portal_tokens")
                .select("id, is_active, expires_at")
                .eq("token_hash", t_hash)
                .eq("predmet_id", predmet_id)
                .maybe_single()
                .execute()
        )
        tok_data = tok_r.data if tok_r else None
        if not tok_data:
            raise HTTPException(status_code=401, detail="Token nije validan.")
        if not tok_data.get("is_active", False):
            raise HTTPException(status_code=401, detail="Token je opozvan od strane advokata.")
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("[CLIENT_PORTAL] DB provera tokena nije uspela: %s", exc)
        raise HTTPException(status_code=503, detail="Portal privremeno nedostupan. Pokušajte ponovo.")

    # Dohvati predmet, hronologiju i ročišta paralelno
    predmet_r, hron_r, roc_r, rokovi_r = await asyncio.gather(
        asyncio.to_thread(
            lambda: supa.table("predmeti")
                .select("naziv, opis, tip, status, created_at")
                .eq("id", predmet_id)
                .eq("user_id", advokat_uid)
                .maybe_single()
                .execute()
        ),
        asyncio.to_thread(
            lambda: supa.table("predmet_hronologija")
                .select("id, dogadjaj, datum, datum_iso, akter, vaznost")
                .eq("predmet_id", predmet_id)
                .eq("user_id", advokat_uid)
                .order("datum_iso", desc=False)
                .limit(50)
                .execute()
        ),
        asyncio.to_thread(
            lambda: supa.table("rocista")
                .select("sud, datum, vreme, sudnica, broj_predmeta_suda, status")
                .eq("predmet_id", predmet_id)
                .eq("user_id", advokat_uid)
                .order("datum", desc=False)
                .limit(20)
                .execute()
        ),
        asyncio.to_thread(
            lambda: supa.table("predmet_hronologija")
                # BETA-P1-PORTAL-READONLY: `tip_roka` NE POSTOJI na
                # `predmet_hronologija` (mereno: akter, created_at, datum,
                # datum_iso, dogadjaj, dokument_naziv, id, predmet_id, user_id,
                # vaznost). PostgREST odbija CEO upit sa 42703, a poziv je u
                # `asyncio.gather` bez `return_exceptions` -- dakle svaki
                # klijentski pogled na portal je zavrsavao kao 500.
                # Nijedan citalac odgovora ne koristi `tip_roka`.
                .select("id, dogadjaj, datum_iso, vaznost")
                .eq("predmet_id", predmet_id)
                .eq("user_id", advokat_uid)
                .gte("datum_iso", date.today().isoformat())
                .lte("datum_iso", (date.today() + timedelta(days=30)).isoformat())
                .in_("vaznost", _KLIJENT_VAZNI_VAZNOST)
                .order("datum_iso", desc=False)
                .limit(10)
                .execute()
        ),
    )

    predmet = predmet_r.data if predmet_r else None
    if not predmet:
        raise HTTPException(status_code=404, detail="Predmet nije pronađen.")

    # Filter hronologije — skrivamo internu tehničku vaznost "interni" (ako postoji)
    # i dogadjaje koji počinju "[INTERNI]" prefiksom (konvencija za buduće interne beleške)
    hron_raw = hron_r.data if hron_r else []
    _rok_raw = rokovi_r.data if rokovi_r else []

    # FAZA 6.5 -- KANONSKA GRANICA OTKRIVANJA.
    # FAZA 6.4.3 je izmerila da je portal (token bez logina, dakle TRECE LICE)
    # prikazivao nepotvrdjen AI rok: jedini filter je bio tekstualni prefiks i
    # `vaznost`. Ni jedno ni drugo nije ovlascenje.
    #
    # Sada odlucuje ISKLJUCIVO stanje odluke nad tacnim `predmet_hronologija.id`.
    # `izvor`, `akter` i `vaznost` se NE koriste kao dozvola -- portal nema svoje
    # pravilo nego zove istu politiku kao email, SMS i izvoz.
    _odl = await asyncio.to_thread(
        _odluke, [h.get("id") for h in hron_raw] + [r.get("id") for r in _rok_raw])
    hron_dozvoljeno = _filtriraj_za(hron_raw, _odl, potrosac=POTROSAC_KLIJENT)

    # Postojeci filter OSTAJE, ali kao ono sto jeste: skrivanje internih beleski,
    # a ne bezbednosna granica. Primenjuje se POSLE kanonske politike.
    hron_filtered = [
        h for h in hron_dozvoljeno
        if not (h.get("dogadjaj") or "").startswith("[INTERNI]")
        and h.get("vaznost") != "interni"
    ]

    roc_raw = roc_r.data if roc_r else []
    # Buduca ročišta (status=zakazano) i prošla (status=odrzano) — sve sem otkazanih
    roc_vidljiva = [r for r in roc_raw if r.get("status") != "otkazano"]

    kriticni_rokovi = _filtriraj_za(_rok_raw, _odl, potrosac=POTROSAC_KLIJENT)

    return {
        "predmet": {
            "naziv":      predmet.get("naziv"),
            "opis":       predmet.get("opis"),
            "tip":        predmet.get("tip"),
            "status":     predmet.get("status"),
            "kreiran":    predmet.get("created_at"),
        },
        "hronologija":    hron_filtered,
        "rocista":        roc_vidljiva,
        "kriticni_rokovi": kriticni_rokovi,
        "token_expires_at": tok_data.get("expires_at") if tok_data else None,
    }


# ─── Klijent: upload dokumenta ────────────────────────────────────────────────

_DOZVOLJENI_TIPOVI = {
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "image/jpeg",
    "image/png",
    "image/webp",
    "text/plain",
}
_MAX_VELICINA_MB = 10
_MAX_VELICINA_B  = _MAX_VELICINA_MB * 1024 * 1024


@router.post("/api/client-portal/dokument")
@limiter.limit("5/minute")
async def client_portal_upload(
    request: Request,
    fajl:    UploadFile        = File(...),
    napomena: Optional[str]    = Form(default=None, max_length=500),
    x_portal_token: Optional[str] = Header(default=None, alias="X-Portal-Token"),
):
    """
    Klijent upload-uje dokument putem portal tokena. Ne zahteva login.
    Fajl se čuva u Supabase Storage bucket 'portal-uploads'.
    Advokat vidi upload u workspace-u (GET /api/client-portal/uploads/{predmet_id}).

    Ograničenja: maks 10 MB, dozvoljeni tipovi: PDF, DOCX, DOC, JPG, PNG, WEBP, TXT.
    """
    # BETA-P1-PORTAL-READONLY (M-1).
    #
    # Ovo je JEDINA od cetiri putanje unosa dokumenata koja fajl NE sifruje pre
    # upisa u Storage. Bucket jeste privatan (mereno), ali podatak stoji
    # nesifrovan, a putanju otvara token koji drzi neko van kancelarije.
    #
    # Portal je za betu READ-ONLY. Kapija je iskljucena PODRAZUMEVANO -- ne
    # zato sto je kod pogresan, nego zato sto se ugovor poverljivosti ne moze
    # ispuniti bez sifrovanja. Vlasnik je ukljucuje svesno, kad se sifrovanje
    # doda.
    if os.getenv("PORTAL_UPLOAD_ENABLED", "").strip().lower() not in ("1", "true", "da"):
        raise HTTPException(
            status_code=503,
            detail="Slanje dokumenata kroz klijentski portal je privremeno "
                   "isključeno. Pošaljite dokument advokatu direktno.",
        )

    if not x_portal_token:
        raise HTTPException(status_code=401, detail="X-Portal-Token header je obavezan.")

    predmet_id, advokat_uid = _verifikuj_token(x_portal_token)
    t_hash = _token_hash(x_portal_token)
    supa   = _get_supa()

    # Proveri aktivan token u DB
    try:
        tok_r = await asyncio.to_thread(
            lambda: supa.table("client_portal_tokens")
                .select("id, is_active")
                .eq("token_hash", t_hash)
                .eq("predmet_id", predmet_id)
                .maybe_single()
                .execute()
        )
        tok_data = tok_r.data if tok_r else None
        if not tok_data or not tok_data.get("is_active"):
            raise HTTPException(status_code=401, detail="Token nije validan ili je opozvan.")
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("[PORTAL_UPLOAD] DB token provera greška: %s", exc)
        raise HTTPException(status_code=500, detail="Interna greška — pokušajte ponovo.")

    # Validacija fajla
    content_type = fajl.content_type or "application/octet-stream"
    if content_type not in _DOZVOLJENI_TIPOVI:
        raise HTTPException(
            status_code=415,
            detail=f"Tip fajla nije dozvoljen. Dozvoljen: PDF, DOCX, JPG, PNG, WEBP, TXT."
        )

    sadrzaj = await fajl.read()
    if len(sadrzaj) > _MAX_VELICINA_B:
        raise HTTPException(
            status_code=413,
            detail=f"Fajl je prevelik. Maks {_MAX_VELICINA_MB} MB."
        )
    if len(sadrzaj) == 0:
        raise HTTPException(status_code=422, detail="Fajl je prazan.")

    # Magic bytes validacija — sprečava rename EXE→PDF i slično
    _MAGIC_MAP = {
        b"%PDF":      "application/pdf",
        b"PK\x03\x04": None,  # ZIP-based: DOCX, XLSX — dozvoljen
        b"\xff\xd8\xff": "image/jpeg",
        b"\x89PNG":   "image/png",
        b"RIFF":      "image/webp",
    }
    hdr = sadrzaj[:8]
    magic_ok = any(hdr.startswith(sig) for sig in _MAGIC_MAP) or content_type == "text/plain"
    if not magic_ok:
        raise HTTPException(status_code=415, detail="Sadržaj fajla ne odgovara deklarisanom tipu.")

    import re
    bezbedan_naziv = re.sub(r"[^\w\-\. ]", "_", fajl.filename or "dokument")[:100]
    import uuid as _uuid_mod
    storage_path = f"{advokat_uid}/{predmet_id}/{_uuid_mod.uuid4().hex}_{bezbedan_naziv}"

    # Upload u Supabase Storage
    bucket = supa.storage.from_("portal-uploads")
    try:
        await asyncio.to_thread(
            lambda: bucket.upload(
                path=storage_path,
                file=sadrzaj,
                file_options={"content-type": content_type},
            )
        )
    except Exception as exc:
        logger.error("[PORTAL_UPLOAD] Storage upload greška: %s", exc)
        raise HTTPException(
            status_code=500,
            detail="Greška pri čuvanju fajla. Kontaktirajte advokata direktno."
        )

    # Snimi metadata u DB
    try:
        ins_r = await asyncio.to_thread(
            lambda: supa.table("client_portal_uploads").insert({
                "predmet_id":      predmet_id,
                "advokat_user_id": advokat_uid,
                "token_hash":      t_hash,
                "fajl_naziv":      bezbedan_naziv,
                "fajl_velicina":   len(sadrzaj),
                "content_type":    content_type,
                "storage_path":    storage_path,
                "napomena":        (napomena or "")[:500],
                "pregledano":      False,
            }).execute()
        )
        upload_id = ins_r.data[0]["id"] if ins_r.data else None
    except Exception as exc:
        # Program Lambda, Master Sprint 001 (Architecture Auditor finding):
        # ovaj blok je ranije nastavljao i vraćao ok:True/"uspešno
        # dostavljen" klijentu i pored toga što nijedan zapis ne postoji --
        # advokat nikad ne bi video ovaj upload (GET /uploads/{predmet_id}
        # čita isključivo iz client_portal_uploads), a klijent bi verovao da
        # je dokument stigao. Isti "storage uspeo, DB pao" rizik koji
        # routers/smart_intake.py već ispravno rešava -- ista kompenzujuća
        # obrada ovde: best-effort brisanje sirotčeta iz storage-a, iskreno
        # ok:False nazad klijentu, ne lažni uspeh.
        logger.error("[PORTAL_UPLOAD] DB insert greška: %s — fajl u storage, kompenzujem brisanjem", exc)
        try:
            await asyncio.to_thread(lambda: bucket.remove([storage_path]))
        except Exception as _ce:
            logger.warning("[PORTAL_UPLOAD] orphan cleanup neuspesan (path=%s): %s", storage_path, _ce)
        raise HTTPException(
            status_code=500,
            detail="Greška pri čuvanju podataka o dokumentu. Pokušajte ponovo ili kontaktirajte advokata direktno."
        )

    logger.info("[PORTAL_UPLOAD] predmet=%s velicina=%d naziv=%r", predmet_id, len(sadrzaj), bezbedan_naziv)

    # Notifikuj advokata o novom uploadu (fire-and-forget)
    asyncio.create_task(_notify_advokat_upload_bg(advokat_uid, predmet_id, bezbedan_naziv, supa))

    return {
        "ok":        True,
        "upload_id": upload_id,
        "poruka":    "Dokument je uspešno dostavljen advokatu.",
        "fajl_naziv": bezbedan_naziv,
    }


# ─── Advokat: pregled i upravljanje uploadima ─────────────────────────────────

def _archive_original_rights(supa,uid,mid,ids):
    result=(supa.table('client_portal_uploads').select('id',count='exact')
      .eq('predmet_id',mid).eq('advokat_user_id',uid).in_('id',ids).limit(len(ids)+1).execute())
    if not result or not isinstance(result.data,list) or result.count!=len(ids) or {r['id'] for r in result.data}!=set(ids):
        raise HTTPException(404,'Upload ili pravo više nisu dostupni.')

async def _case_archive_original(supa,uid,mid,upload_id,*,max_bytes):
    """Private original, same case/advokat guards as the existing upload reader.

    No token/signed URL is exported or followed. The original is plaintext in
    this existing bucket, unlike the vault and Smart Intake encrypted stores.
    """
    async def current():
        from shared.matter_output_docx import matter
        await asyncio.to_thread(matter,supa,uid,mid)
        response=await asyncio.to_thread(lambda:supa.table('client_portal_uploads').select('*')
          .eq('id',upload_id).eq('predmet_id',mid).eq('advokat_user_id',uid).maybe_single().execute())
        if not response or not isinstance(response.data,dict):raise HTTPException(404,'Upload nije dostupan.')
        return response.data
    meta=await current();path=meta.get('storage_path')
    if not isinstance(path,str) or not path.startswith(uid+'/'+mid+'/'):
        raise HTTPException(409,'Poreklo portal originala nije potvrđeno.')
    try:
        from shared.intake_storage_bounded import download
        raw=await asyncio.to_thread(download,supa.storage.from_('portal-uploads'),path,max_bytes)
        if not raw or len(raw)>max_bytes or type(meta.get('fajl_velicina')) is not int or len(raw)!=meta['fajl_velicina']:
            raise ValueError('PORTAL_ORIGINAL_SIZE')
    except Exception:raise HTTPException(503,'Portal original nije dostupan u celini.') from None
    if await current()!=meta:raise HTTPException(409,'Upload ili pravo su promenjeni tokom čitanja.')
    return meta,raw,meta.get('fajl_naziv')

@router.get("/api/client-portal/uploads/{predmet_id}")
@limiter.limit("30/minute")
async def client_portal_lista_uploada(
    predmet_id: str,
    request:    Request,
    user:       dict = Depends(get_current_user),
):
    """Advokat vidi sve dokumente koje je klijent uploadovao za predmet."""
    uid  = user["user_id"]
    supa = _get_supa()

    # Verifikuj vlasništvo predmeta
    pred_r = await asyncio.to_thread(
        lambda: supa.table("predmeti")
            .select("id")
            .eq("id", predmet_id)
            .eq("user_id", uid)
            .execute()
    )
    if not pred_r.data:
        raise HTTPException(status_code=404, detail="Predmet nije pronađen.")

    try:
        upl_r = await asyncio.to_thread(
            lambda: supa.table("client_portal_uploads")
                .select("id, fajl_naziv, fajl_velicina, content_type, storage_path, napomena, pregledano, uploaded_at")
                .eq("predmet_id", predmet_id)
                .eq("advokat_user_id", uid)
                .order("uploaded_at", desc=True)
                .limit(50)
                .execute()
        )
        uploadi = upl_r.data or []
    except Exception as exc:
        logger.warning("[PORTAL_UPLOADS] DB greška: %s", exc)
        return {"uploadi": [], "napomena": "Tabela client_portal_uploads ne postoji — pokrenite migraciju 013."}

    # Generisi signed URL za svaki fajl (važi 60 min)
    rezultat = []
    for u in uploadi:
        signed_url = None
        if u.get("storage_path"):
            try:
                url_r = await asyncio.to_thread(
                    lambda _p=u["storage_path"]: supa.storage.from_("portal-uploads")
                        .create_signed_url(_p, 3600)
                )
                signed_url = url_r.get("signedURL") or url_r.get("signedUrl")
            except Exception:
                pass
        rezultat.append({
            "id":           u["id"],
            "fajl_naziv":   u.get("fajl_naziv"),
            "fajl_velicina": u.get("fajl_velicina"),
            "content_type": u.get("content_type"),
            "napomena":     u.get("napomena"),
            "pregledano":   u.get("pregledano", False),
            "uploaded_at":  u.get("uploaded_at"),
            "download_url": signed_url,
        })

    nepregledano = sum(1 for u in rezultat if not u["pregledano"])
    return {
        "uploadi":     rezultat,
        "ukupno":      len(rezultat),
        "nepregledano": nepregledano,
    }


@router.patch("/api/client-portal/uploads/{upload_id}/pregledano")
@limiter.limit("30/minute")
async def client_portal_oznaci_pregledano(
    upload_id: str,
    request:   Request,
    user:      dict = Depends(get_current_user),
):
    """Advokat označava upload kao pregledan."""
    uid  = user["user_id"]
    supa = _get_supa()

    r = await asyncio.to_thread(
        lambda: supa.table("client_portal_uploads")
            .update({"pregledano": True})
            .eq("id", upload_id)
            .eq("advokat_user_id", uid)
            .execute()
    )
    if not r.data:
        raise HTTPException(status_code=404, detail="Upload nije pronađen.")
    return {"ok": True, "upload_id": upload_id}


@router.delete("/api/client-portal/uploads/{upload_id}")
@limiter.limit("20/minute")
async def client_portal_obrisi_upload(
    upload_id: str,
    request:   Request,
    user:      dict = Depends(get_current_user),
):
    """Advokat briše klijentov upload (i iz storage-a i iz DB)."""
    uid  = user["user_id"]
    supa = _get_supa()

    # Dohvati storage_path pre brisanja
    meta_r = await asyncio.to_thread(
        lambda: supa.table("client_portal_uploads")
            .select("id, storage_path")
            .eq("id", upload_id)
            .eq("advokat_user_id", uid)
            .maybe_single()
            .execute()
    )
    if not meta_r.data:
        raise HTTPException(status_code=404, detail="Upload nije pronađen.")

    storage_path = meta_r.data.get("storage_path")

    # Briši iz storage-a (ne-fatalno ako ne uspe)
    if storage_path:
        try:
            await asyncio.to_thread(
                lambda: supa.storage.from_("portal-uploads").remove([storage_path])
            )
        except Exception as exc:
            logger.warning("[PORTAL_DELETE] Storage brisanje nije uspelo: %s", exc)

    # Briši iz DB
    r = await asyncio.to_thread(
        lambda: supa.table("client_portal_uploads")
            .delete()
            .eq("id", upload_id)
            .eq("advokat_user_id", uid)
            .execute()
    )
    # F-V36-002: rezultat DELETE-a se ranije odbacivao, pa je ruta vraćala
    # {"ok": True} i kad nijedan red nije poklopljen. SELECT iznad dokazuje da je
    # red postojao i da je pozivaočev, ne i da je obrisan.
    #
    # ARHITEKTONSKO OGRANIČENJE, namerno NEPROMENJENO u ovom sprintu: storage
    # brisanje se izvršava PRE ovog DELETE-a, pa 404 ovde može stići pošto je
    # fajl već uklonjen. Ne uvodim distribuiranu transakciju niti menjam
    # redosled -- ovaj commit samo čini ishod DB mutacije vidljivim.
    if not r.data:
        raise HTTPException(status_code=404, detail="Upload nije pronađen.")

    # V36-F: audit posle zero-row guarda iz V36-E. Dokaz poslovnog uspeha je
    # neprazan r.data -- guard iznad je jedina tačka na kojoj handler zna da je
    # red zaista obrisan.
    #
    # Namerno NE uslovljavam audit ishodom storage brisanja: ono je ne-fatalno
    # po postojećoj semantici (try/except iznad), pa bi vezivanje audita za
    # njega izmislilo distribuiranu transakciju koju ovaj kod nema. Audit
    # predstavlja postojeću definiciju uspeha rute, ne novu.
    from shared.audit_immutable import log_action
    await log_action("client_portal_upload_delete", user_id=uid,
                     resource_type="client_portal_upload", resource_id=upload_id)

    logger.info("[PORTAL_DELETE] upload_id=%s uid=%.8s", upload_id, uid)
    return {"ok": True, "upload_id": upload_id}


# ─── Klijent: potvrda pregleda ───────────────────────────────────────────────

@router.patch("/api/client-portal/potvrdi-pregled")
@limiter.limit("10/minute")
async def client_portal_potvrdi_pregled(
    request: Request,
    x_portal_token: Optional[str] = Header(default=None, alias="X-Portal-Token"),
):
    """
    Klijent potvrđuje da je pregledao predmet (evidencija pregleda).
    Advokat dobija email notifikaciju. Ne zahteva login — koristi portal token.
    """
    if not x_portal_token:
        raise HTTPException(status_code=401, detail="X-Portal-Token header je obavezan.")

    predmet_id, advokat_uid = _verifikuj_token(x_portal_token)
    t_hash = _token_hash(x_portal_token)
    supa   = _get_supa()

    # Proveri aktivan token i dohvati klijent_email
    try:
        tok_r = await asyncio.to_thread(
            lambda: supa.table("client_portal_tokens")
                .select("id, is_active, klijent_email")
                .eq("token_hash", t_hash)
                .eq("predmet_id", predmet_id)
                .maybe_single()
                .execute()
        )
        tok_data = tok_r.data if tok_r else None
        if not tok_data or not tok_data.get("is_active"):
            raise HTTPException(status_code=401, detail="Token nije validan ili je opozvan.")
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("[PORTAL_PREGLED] DB greška: %s", exc)
        raise HTTPException(status_code=503, detail="Portal privremeno nedostupan.")

    # Zabeležimo pregled (graceful — kolona možda ne postoji)
    try:
        await asyncio.to_thread(
            lambda: supa.table("client_portal_tokens")
                .update({"klijent_pregledao": True})
                .eq("token_hash", t_hash)
                .execute()
        )
    except Exception:
        pass

    # Notifikuj advokata o pregledu (fire-and-forget)
    asyncio.create_task(_notify_advokat_pregled_bg(
        advokat_uid, predmet_id, tok_data.get("klijent_email"), supa
    ))

    logger.info("[PORTAL_PREGLED] Klijent pregledao predmet=%s advokat=%.8s", predmet_id, advokat_uid)
    return {"ok": True, "poruka": "Potvrda pregleda je zabeležena. Hvala."}
