# -*- coding: utf-8 -*-
"""
Vindex AI — routers/sms.py

SMS/WhatsApp notifikacije via Twilio.
Korisnik upisuje broj telefona → dobija SMS podsetnike 24h i 48h pre kritičnih rokova.

Env vars (Railway):
  TWILIO_ACCOUNT_SID   — Twilio Account SID
  TWILIO_AUTH_TOKEN    — Twilio Auth Token
  TWILIO_FROM_NUMBER   — broj/WhatsApp sender (npr. +381XXXXXXXX ili whatsapp:+14155238886)

Endpoints:
  GET  /sms/status                    — da li je Twilio konfigurisan
  POST /sms/telefon                   — korisnik čuva/menja broj telefona
  GET  /sms/telefon                   — korisnik čita svoj broj
  DELETE /sms/telefon                 — korisnik briše broj i onemogućava SMS
  POST /sms/test                      — pošalje test SMS na broj korisnika
  POST /sms/send-reminders            — interní cron trigger (founder only)
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from shared.rok_source_approval import filter_hearings,delivery_scope,require_delivery_current
from shared.deps import _get_supa, get_current_user
from shared.rate import limiter
# FAZA 6.2 (INV-2): SMS je izvrsiva posledica isto kao email -- nepotvrdjen
# AI opazen rok ne sme da ga pokrene. Isti kanonski gejt, fail-closed.
from shared.rokovi import filtriraj_izvrsive as _filtriraj_izvrsive
from shared.rok_potvrda import potvrdjeni_ids as _potvrdjeni_ids

logger = logging.getLogger("vindex.sms")
router = APIRouter(tags=["sms"])

_FOUNDER_EMAILS = set(
    e.strip().lower()
    for e in os.getenv("FOUNDER_EMAILS", "").split(",")
    if e.strip()
)


def _twilio_client():
    """Vraća Twilio client ili None ako Twilio nije konfigurisan."""
    sid   = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
    token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    if not sid or not token:
        return None
    try:
        from twilio.rest import Client
        return Client(sid, token)
    except ImportError:
        logger.warning("[SMS] twilio paket nije instaliran — SMS nije dostupan")
        return None


def _from_number() -> str:
    return os.getenv("TWILIO_FROM_NUMBER", "").strip()


def _normalize_phone(broj: str) -> str:
    """Normalizuje broj u E.164 format (srpski 06X → +3816X)."""
    cleaned = re.sub(r"[\s\-\(\)\.]+", "", broj.strip())
    if cleaned.startswith("06"):
        cleaned = "+381" + cleaned[1:]
    elif cleaned.startswith("381") and not cleaned.startswith("+"):
        cleaned = "+" + cleaned
    if not re.match(r"^\+\d{7,15}$", cleaned):
        raise ValueError(f"Neispravan format broja telefona: {broj!r}")
    return cleaned


def _send_sms(to: str, body: str) -> bool:
    """Šalje SMS. Vraća True ako uspešno."""
    client = _twilio_client()
    if not client:
        logger.warning("[SMS] Twilio nije konfigurisan — SMS nije poslat na %s", to)
        return False
    from_num = _from_number()
    if not from_num:
        logger.warning("[SMS] TWILIO_FROM_NUMBER nije postavljen")
        return False
    try:
        msg = client.messages.create(body=body, from_=from_num, to=to)
        logger.info("[SMS] Poslat: %s → %s (sid=%s)", from_num, to, msg.sid)
        return True
    except Exception as exc:
        logger.error("[SMS] Greška pri slanju na %s: %s", to, exc)
        return False


# ─── Modeli ───────────────────────────────────────────────────────────────────

class TelefonReq(BaseModel):
    broj: str = Field(..., min_length=9, max_length=20)
    whatsapp: bool = Field(default=False, description="Pošalji WhatsApp umesto SMS")


# ─── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/sms/status")
async def sms_status():
    """Vraća da li je Twilio konfigurisan (bez auth)."""
    konfigurisan = bool(
        os.getenv("TWILIO_ACCOUNT_SID") and
        os.getenv("TWILIO_AUTH_TOKEN") and
        os.getenv("TWILIO_FROM_NUMBER")
    )
    return {"konfigurisan": konfigurisan}


@router.post("/sms/telefon")
@limiter.limit("10/minute")
async def sacuvaj_telefon(
    req: TelefonReq,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Korisnik čuva/menja broj telefona za SMS notifikacije."""
    try:
        normalized = _normalize_phone(req.broj)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    supa  = _get_supa()
    uid   = user["user_id"]
    email = user.get("email", "")

    await asyncio.to_thread(
        lambda: supa.table("korisnik_sms_profil").upsert({
            "user_id":  uid,
            "email":    email,
            "telefon":  normalized,
            "whatsapp": req.whatsapp,
            "aktivan":  True,
        }, on_conflict="user_id").execute()
    )
    logger.info("[SMS] Broj sačuvan za korisnika %s → %s", uid[:8], normalized)
    return {"ok": True, "telefon": normalized, "whatsapp": req.whatsapp}


@router.get("/sms/telefon")
@limiter.limit("30/minute")
async def citaj_telefon(request: Request, user: dict = Depends(get_current_user)):
    """Čita SMS profil korisnika."""
    supa = _get_supa()
    try:
        r = await asyncio.to_thread(
            lambda: supa.table("korisnik_sms_profil")
                .select("telefon,whatsapp,aktivan")
                .eq("user_id", user["user_id"])
                .maybe_single()
                .execute()
        )
        return r.data or {"telefon": None, "whatsapp": False, "aktivan": False}
    except Exception:
        return {"telefon": None, "whatsapp": False, "aktivan": False}


@router.delete("/sms/telefon")
@limiter.limit("10/minute")
async def obrisi_telefon(request: Request, user: dict = Depends(get_current_user)):
    """Deaktivira SMS notifikacije (ne briše broj — samo aktivan=False)."""
    supa = _get_supa()
    await asyncio.to_thread(
        lambda: supa.table("korisnik_sms_profil")
            .update({"aktivan": False})
            .eq("user_id", user["user_id"])
            .execute()
    )
    return {"ok": True, "aktivan": False}


@router.post("/sms/test")
@limiter.limit("3/minute")
async def posalji_test_sms(request: Request, user: dict = Depends(get_current_user)):
    """Pošalje test SMS na broj korisnika."""
    supa = _get_supa()
    uid  = user["user_id"]

    try:
        r = await asyncio.to_thread(
            lambda: supa.table("korisnik_sms_profil")
                .select("telefon,whatsapp,aktivan")
                .eq("user_id", uid)
                .eq("aktivan", True)
                .maybe_single()
                .execute()
        )
        profil = r.data
    except Exception:
        profil = None

    if not profil or not profil.get("telefon"):
        raise HTTPException(status_code=422, detail="Niste uneli broj telefona. Dodajte ga u Podešavanjima.")

    telefon  = profil["telefon"]
    whatsapp = profil.get("whatsapp", False)
    to_num   = (f"whatsapp:{telefon}" if whatsapp else telefon)

    poruka = (
        "Vindex AI — test poruka ✓\n"
        "SMS notifikacije su uspešno aktivirane.\n"
        "Dobićete podsetnike 48h i 24h pre kritičnih rokova."
    )

    ok = await asyncio.to_thread(_send_sms, to_num, poruka)
    if not ok:
        raise HTTPException(status_code=503, detail="SMS nije mogao biti poslat. Proverite konfiguraciju Twilio-a.")

    return {"ok": True, "poslat_na": telefon}


@router.post("/sms/send-reminders")
@limiter.limit("5/minute")
@delivery_scope
async def posalji_podsetnike(request: Request, user: dict = Depends(get_current_user)):
    """
    Interni cron trigger — šalje SMS podsetnike za rokove u narednih 48h.
    Samo za founder korisnike (poziva se Railway cron-om ili ručno).
    """
    email = user.get("email", "").lower()
    if email not in _FOUNDER_EMAILS:
        raise HTTPException(status_code=403, detail="Restricted.")

    supa    = _get_supa()
    today   = date.today()
    in_48h  = (today + timedelta(days=2)).isoformat()
    in_24h  = (today + timedelta(days=1)).isoformat()
    today_s = today.isoformat()

    poslato = 0
    greske  = 0

    try:
        # Svi aktivni SMS profili
        profili_r = await asyncio.to_thread(
            lambda: supa.table("korisnik_sms_profil")
                .select("user_id,telefon,whatsapp,quiet_start,quiet_end,allow_critical_override")
                .eq("aktivan", True)
                .execute()
        )
        profili = {p["user_id"]: p for p in (profili_r.data or [])}

        if not profili:
            return {"poslato": 0, "greske": 0, "napomena": "Nema aktivnih SMS profila"}

        # Batch upit — svi rokovi u narednih 48h za sve korisnike odjednom
        user_ids = list(profili.keys())
        try:
            svi_rokovi_r = await asyncio.to_thread(
                lambda: supa.table("predmet_hronologija")
                    .select("id,izvor,user_id,dogadjaj,datum_iso,predmet_id")
                    .in_("user_id", user_ids)
                    .eq("vaznost", "kritičan")
                    .gte("datum_iso", today_s)
                    .lte("datum_iso", in_48h)
                    .execute()
            )
            svi_rokovi = svi_rokovi_r.data or []
            # INV-2: gejt PRE grupisanja po korisniku -- nepotvrdjen AI rok ne
            # sme ni da udje u batch iz kog se salju poruke.
            svi_rokovi = _filtriraj_izvrsive(
                svi_rokovi, _potvrdjeni_ids([r.get("id") for r in svi_rokovi]))
        except Exception as e:
            logger.error("[SMS-CRON] Batch upit greška: %s", e)
            svi_rokovi = []

        # Grupiši po user_id
        rokovi_po_korisniku: dict[str, list] = {}
        for rok in svi_rokovi:
            uid_r = rok.get("user_id", "")
            if uid_r:
                rokovi_po_korisniku.setdefault(uid_r, []).append(rok)

        # Program Omega, Final Sprint 007 (2026-08-06) — Canonical Notification
        # & Trigger Engine, Scenario 2 ("Isti rok. Retry 100 puta. -> I dalje
        # jedna aktivna notifikacija"). FOUND: `vec_poslato` below was a
        # function-LOCAL Python set, reset on every call -- it only prevented
        # 2 rokovi in the SAME batch from double-sending, never 2 SEPARATE
        # invocations of this endpoint on the same day (an accidental duplicate
        # cron trigger, a manual re-run, a GitHub Actions retry) from sending
        # the identical SMS/WhatsApp reminder twice. `log_notification()`
        # already wrote a durable audit row to `notification_log` on every
        # send -- nothing ever read it back before sending again. Fixed:
        # batch-fetch TODAY's own already-sent `rok_podsetnik:<datum>` log
        # entries first (same "one batch query, not N" pattern already used
        # for `svi_rokovi` above), and skip any (user, predmet, datum) already
        # logged as sent/deferred today -- a real, persistent, cross-run
        # dedup, matching routers/email_notif.py's own already-correct
        # `email_notif_log` pattern exactly.
        vec_poslato: set[tuple] = set()
        already_sent_today: set[tuple] = set()
        try:
            today_start_iso = f"{today_s}T00:00:00+00:00"
            log_r = await asyncio.to_thread(
                lambda: supa.table("notification_log")
                    .select("user_id,ref_id,tip")
                    .in_("user_id", user_ids)
                    .like("tip", "rok_podsetnik:%")
                    .in_("delivery_status", ["sent", "deferred_quiet_hours"])
                    .gte("sent_at", today_start_iso)
                    .execute()
            )
            for row in (log_r.data or []):
                tip_val = row.get("tip") or ""
                if ":" in tip_val:
                    logged_datum = tip_val.split(":", 1)[1]
                    already_sent_today.add((row.get("user_id"), row.get("ref_id"), logged_datum))
        except Exception as e:
            logger.warning("[SMS-CRON] notification_log dedup upit greška (nastavlja bez): %s", e)

        from shared.notify_quiet import is_quiet_now, log_notification

        for uid, profil in profili.items():
            rokovi = rokovi_po_korisniku.get(uid, [])
            if not rokovi:
                continue

            telefon  = profil["telefon"]
            whatsapp = profil.get("whatsapp", False)
            to_num   = (f"whatsapp:{telefon}" if whatsapp else telefon)
            channel  = "whatsapp" if whatsapp else "sms"

            for rok in rokovi:
                datum_iso = rok.get("datum_iso", "")
                datum_d   = datum_iso[:10]  # ispravljeno poređenje — poredi samo datum deo
                predmet_id = rok.get("predmet_id", "")
                dedupe_key = (uid, predmet_id, datum_d)

                if dedupe_key in vec_poslato:
                    logger.debug("[SMS-CRON] Preskačem duplikat (isti batch): %s", dedupe_key)
                    continue
                if dedupe_key in already_sent_today:
                    logger.debug("[SMS-CRON] Preskačem duplikat (već poslato danas, notification_log): %s", dedupe_key)
                    continue
                vec_poslato.add(dedupe_key)
                log_tip = f"rok_podsetnik:{datum_d}"

                dogadjaj = rok.get("dogadjaj", "Rok")
                hitnost  = "SUTRA" if datum_d == in_24h else "Za 2 dana"
                poruka = (
                    f"Vindex AI — {hitnost}\n"
                    f"ROK: {dogadjaj}\n"
                    f"Datum: {datum_d}\n"
                    "Prijavite se na Vindex AI za detalje."
                )
                # Rok SUTRA je kritičan i sme da zaobiđe tihi period ako je dozvoljeno
                critical = (hitnost == "SUTRA")
                if is_quiet_now(profil, critical=critical):
                    await log_notification(uid, channel, log_tip, "deferred_quiet_hours", ref_id=predmet_id, message_text=poruka)
                    continue
                try:
                    require_delivery_current(uid,{str(rok.get("id"))})
                    ok = await asyncio.to_thread(_send_sms, to_num, poruka)
                    await log_notification(uid, channel, log_tip, "sent" if ok else "failed",
                                            ref_id=predmet_id, error_message=None if ok else "SMS slanje nije uspelo",
                                            message_text=poruka)
                    if ok:
                        poslato += 1
                    else:
                        greske += 1
                except Exception as e:
                    logger.error("[SMS-CRON] Greška za korisnika %s: %s", uid[:8], e)
                    greske += 1

    except Exception as exc:
        logger.error("[SMS-CRON] Fatalna greška: %s", exc)
        raise HTTPException(status_code=500, detail="Greška pri slanju podsetnika.")

    logger.info("[SMS-CRON] Završeno: poslato=%d greške=%d", poslato, greske)
    return {"poslato": poslato, "greske": greske}


@router.post("/sms/briefing-whatsapp")
@limiter.limit("5/minute")
@delivery_scope
async def posalji_briefing_whatsapp(request: Request, user: dict = Depends(get_current_user)):
    """
    Šalje jutarnji briefing (sažetak) korisniku via WhatsApp.
    Zahteva aktivan WhatsApp profil i whatsapp=True.
    """
    supa = _get_supa()
    uid  = user["user_id"]

    try:
        profil_r = await asyncio.to_thread(
            lambda: supa.table("korisnik_sms_profil")
                .select("telefon,whatsapp,aktivan")
                .eq("user_id", uid)
                .eq("aktivan", True)
                .maybe_single()
                .execute()
        )
        profil = profil_r.data
    except Exception:
        profil = None

    if not profil or not profil.get("telefon"):
        raise HTTPException(status_code=422, detail="WhatsApp broj nije registrovan.")

    if not profil.get("whatsapp"):
        raise HTTPException(status_code=422, detail="WhatsApp kanal nije aktiviran. Idite na Podešavanja → Notifikacije.")

    today = date.today()
    today_s = today.isoformat()
    in_7d = (today + timedelta(days=7)).isoformat()

    predmeti_r, rokovi_r, rocista_r = await asyncio.gather(
        asyncio.to_thread(lambda: supa.table("predmeti").select("id").eq("user_id", uid).eq("status", "aktivan").execute()),
        asyncio.to_thread(lambda: supa.table("predmet_hronologija").select("id,izvor,dogadjaj,datum_iso").eq("user_id", uid).gte("datum_iso", today_s).lte("datum_iso", in_7d).eq("vaznost", "kritičan").order("datum_iso").limit(3).execute()),
        asyncio.to_thread(lambda: supa.table("rocista").select("id,predmet_id,status,updated_at,vreme,sud,datum,napomena").eq("user_id", uid).gte("datum", today_s).lte("datum", today_s).limit(5).execute()),
    )

    n_predmeta = len(predmeti_r.data or [])
    _sirovi = rokovi_r.data or []
    hitni_rokovi = _filtriraj_izvrsive(_sirovi, _potvrdjeni_ids([r.get("id") for r in _sirovi]))
    rocista_danas = filter_hearings(supa,uid,rocista_r.data)

    linije = [f"*Vindex AI — Jutarnji izveštaj {today_s}*"]
    linije.append(f"Aktivni predmeti: {n_predmeta}")

    if rocista_danas:
        linije.append(f"\n📅 *Današnja ročišta:*")
        for r in rocista_danas[:3]:
            linije.append(f"  • {r.get('sud', 'Ročište')} ({r.get('datum','')})")

    if hitni_rokovi:
        linije.append(f"\n⚠️ *Hitni rokovi (7 dana):*")
        for rok in hitni_rokovi[:3]:
            linije.append(f"  • {rok.get('dogadjaj', 'Rok')} — {rok.get('datum_iso', '')[:10]}")

    if not rocista_danas and not hitni_rokovi:
        linije.append("\n✅ Nema hitnih rokova ni ročišta danas.")

    linije.append("\nDetalji: vindex.rs/app")

    poruka = "\n".join(linije)
    to_num = f"whatsapp:{profil['telefon']}"
    require_delivery_current(uid)
    ok = await asyncio.to_thread(_send_sms, to_num, poruka)

    if not ok:
        raise HTTPException(status_code=503, detail="WhatsApp poruka nije mogla biti poslata.")

    return {"ok": True, "poslat_na": profil["telefon"], "linija": len(poruka)}
