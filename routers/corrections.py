# -*- coding: utf-8 -*-
"""
Vindex AI — routers/corrections.py

Correction Capture Pipeline — nevidljivo hvatanje korekcija AI outputa.

Princip: Kada advokat izmeni AI-generisani tekst i sačuva ga,
frontend pošalje (original_ai_output, edited_output) ovde.
Sistem:
  1. Meri stepen izmene (edit distance)
  2. Čuva u ai_corrections tabeli
  3. Periodično agregira u firm_style_profile

Frontend integracija (JavaScript):
  // Nakon što korisnik sačuva izmenjeni AI tekst:
  await fetch('/api/corrections/capture', {
    method: 'POST',
    headers: {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'},
    body: JSON.stringify({
      original_output: aiGeneratedText,
      edited_output:   savedText,
      context_type:    'drafting',  // 'drafting'|'analiza'|'copilot'|'nacrt'
      predmet_id:      predmetId,   // opciono
      tip_dokumenta:   'tuzba',     // opciono
    })
  });

Endpoints:
  POST /api/corrections/capture          — sačuvaj korekciju
  POST /api/corrections/analyze          — agregiraj u stil profil (cron/admin)
  GET  /api/corrections/style-profile    — trenutni stil profil kancelarije
  GET  /api/corrections/stats            — statistika korekcija
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from shared.deps import _get_supa, get_current_user, _is_founder
from shared.kancelarija_utils import get_kancelarija_id as _get_kancelarija_id
from shared.llm_retry import llm_retry
from shared.rate import limiter
from shared.permissions import PermissionService
from shared.sentry import capture_exception as _sentry_capture
from shared.usage import UsageService

logger = logging.getLogger("vindex.corrections")
router = APIRouter(prefix="/api/corrections", tags=["corrections"])


@llm_retry
async def _pozovi_correction_api(oai, **kwargs):
    """CELINA 4 (2026-07-24): @llm_retry -- max 3 pokušaja sa exponential
    backoff-om za rate-limit/5xx/timeout/connection greške."""
    return await oai.chat.completions.create(**kwargs)


# ─── Pydantic modeli ──────────────────────────────────────────────────────────

class CorrectionRequest(BaseModel):
    original_output: str = Field(..., min_length=10)
    edited_output:   str = Field(..., min_length=1)
    context_type:    str = Field("ostalo")
    predmet_id:      Optional[str] = None
    tip_dokumenta:   Optional[str] = None
    prompt_summary:  Optional[str] = None
    partner_uid:     Optional[str] = None  # uid partnera koji je korigovao


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _edit_distance_approx(a: str, b: str) -> int:
    """Aproksimativna Levenshtein distanca (reč-nivo za brzinu)."""
    a_words = a.lower().split()
    b_words = b.lower().split()
    a_set = set(a_words)
    b_set = set(b_words)
    added   = len(b_set - a_set)
    removed = len(a_set - b_set)
    return added + removed


def _izmena_procenat(original: str, edited: str) -> float:
    """Procenat izmenjenih reči (0.0 = identično, 1.0 = potpuno drugačije)."""
    if not original:
        return 1.0
    o_words = set(original.lower().split())
    e_words = set(edited.lower().split())
    if not o_words:
        return 1.0
    zajednicki = len(o_words & e_words)
    return round(1.0 - zajednicki / max(len(o_words), len(e_words)), 3)


def _normalizuj_tekst(tekst: str) -> str:
    """Normalizuje tekst za semantičko poređenje — uklanja formatiranje, višestruke razmake, interpunkciju."""
    import re
    tekst = tekst.lower().strip()
    tekst = re.sub(r'[,;:!?\-–—\(\)\[\]\"\']+', ' ', tekst)  # interpunkcija → razmak
    tekst = re.sub(r'\s+', ' ', tekst)                         # višestruki razmaci → jedan
    return tekst


def _semanticka_slicnost(original: str, edited: str) -> float:
    """
    Karakter-nivo sličnost normalizovanih tekstova.
    Vraća 0.0 (potpuno različiti) do 1.0 (identični).
    Ako je > 0.97 — promena je samo formatiranje/interpunkcija/whitespace.
    """
    import difflib
    a = _normalizuj_tekst(original)
    b = _normalizuj_tekst(edited)
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


# Negacioni markeri u srpskom koji menjaju pravno značenje rečenice
_NEGACIONI_MARKERI = frozenset([
    "ne", "nije", "nisu", "nema", "nemaju", "nemamo", "nemam",
    "nikad", "nikada", "nijedan", "nijedno", "nijedna",
    "niti", "bez", "isključuje", "zabranjuje", "ne može", "ne sme",
    "neće", "nećemo", "nisam", "nismo", "nevaljanost", "ništavost",
])


def _ima_negacionu_promenu(original: str, edited: str) -> bool:
    """
    Detektuje da li je korisnik dodao ili uklonio negacioni marker.
    Primer: 'preporučujemo' → 'ne preporučujemo' ili
            'nije obavezan' → 'je obavezan'

    Ovo hvata najopasnije slučajeve gde char-diff nije dovoljan
    (kratka negacija u dugom tekstu → visoka char-sličnost, suprotno pravno značenje).
    """
    import re

    def _negacije(tekst: str) -> set:
        reci = set(re.findall(r'\b\w+\b', tekst.lower()))
        return reci & _NEGACIONI_MARKERI

    orig_neg = _negacije(original)
    edit_neg = _negacije(edited)

    # Dodate ili uklonjene negacije
    razlika = orig_neg.symmetric_difference(edit_neg)
    return len(razlika) > 0


def _detektuj_stil(original: str, edited: str) -> dict:
    """Detektuje karakteristike izmene za izgradnju stil profila."""
    signals = {}

    # Dužina: skratio ili produžio?
    o_len = len(original.split())
    e_len = len(edited.split())
    if e_len < o_len * 0.7:
        signals["preferira_krace"] = True
    elif e_len > o_len * 1.3:
        signals["preferira_duze"] = True

    # Bullet liste
    if "\n-" in edited or "\n•" in edited:
        signals["koristi_bullet_liste"] = True

    # Numerisane tačke
    import re
    if re.search(r"\n\s*\d+\.", edited):
        signals["koristi_numerisane_tacke"] = True

    # Formalni/neformalni ton (gruba heuristika za srpski)
    formalni_markeri = ["poštovani", "sa uvažavanjem", "u skladu sa", "u smislu odredbe"]
    neformalni_markeri = ["možete", "molim vas", "hvala"]
    edited_lower = edited.lower()
    if any(m in edited_lower for m in formalni_markeri):
        signals["ton"] = "veoma_formalan"
    elif any(m in edited_lower for m in neformalni_markeri):
        signals["ton"] = "umereno_formalan"

    return signals


async def _klasifikuj_korekciju_async(original: str, edited: str) -> str:
    """
    GPT-4o-mini klasifikuje tip korekcije:
      stil           — ista pravna teza, drugačiji način izražavanja
      pravna         — promenjena pravna argumentacija ili citati
      terminoloska   — zamena termina (npr. "predlažemo" → "zahtevamo")
      strukturalna   — promenjen redosled, dodani/uklonjeni odeljci
      partner_preference — lična preferenca partnera
    """
    try:
        from openai import AsyncOpenAI
        oai = AsyncOpenAI(api_key=os.environ.get("OPENAI_API_KEY", ""))
        orig_sample = original[:400]
        edit_sample = edited[:400]
        resp = await _pozovi_correction_api(
            oai,
            model="gpt-4o-mini",
            temperature=0,
            max_tokens=15,
            messages=[{
                "role": "user",
                "content": (
                    "Klasifikuj razliku između originalnog AI teksta i izmenjenog teksta advokata.\n"
                    "Vrati JEDNU reč iz: stil | pravna | terminoloska | strukturalna | partner_preference\n\n"
                    f"ORIGINALNO:\n{orig_sample}\n\nIZMENJENO:\n{edit_sample}"
                )
            }],
        )
        label = resp.choices[0].message.content.strip().lower().split()[0]
        valid = {"stil", "pravna", "terminoloska", "strukturalna", "partner_preference"}
        return label if label in valid else "stil"
    except Exception as e:
        _sentry_capture(e)
        return "stil"


# _get_kancelarija_id je konsolidovano u shared/kancelarija_utils.py
# (2026-07-26) -- v. import iznad.


# ─── Endpoints ────────────────────────────────────────────────────────────────

@router.post("/capture")
@limiter.limit("120/minute")
async def capture_correction(
    request: Request,
    payload: CorrectionRequest,
    user: dict = Depends(PermissionService.require("corrections")),
):
    """
    Nevidljivo hvatanje korekcije AI outputa.
    Poziva se iz frontenda kada korisnik sačuva izmenjeni AI tekst.
    Ne troši kredite. Nulta frikcija.
    """
    uid  = user["user_id"]
    supa = _get_supa()

    # Ako je identično — ne čuvaj
    izmena = _izmena_procenat(payload.original_output, payload.edited_output)
    if izmena < 0.02:
        return {"ok": True, "captured": False, "reason": "no_change"}

    # Negacioni override: "preporučujemo" → "ne preporučujemo" je pravna promena,
    # bez obzira na char-sličnost. Uvek čuvamo ako se promenio negacioni marker.
    negaciona_promena = _ima_negacionu_promenu(payload.original_output, payload.edited_output)

    # Semantički filter: preskačemo samo ako su >=97% slični I nema negacione promene.
    # Razlog: "Preporučujemo X." → "Preporučujemo X!" prolazi, ali
    #         "Nije obavezan." → "Je obavezan." NE prolazi (negaciona promena).
    slicnost = _semanticka_slicnost(payload.original_output, payload.edited_output)
    if slicnost >= 0.97 and not negaciona_promena:
        return {"ok": True, "captured": False, "reason": "minor_formatting", "slicnost": round(slicnost, 4)}

    # Zabeleži nivo semantičke promene za buduću analizu
    semanticki_nivo = (
        "negacija_znacenja" if negaciona_promena
        else "suštinska" if slicnost < 0.85
        else "umerena"
    )

    kancelarija_id = await _get_kancelarija_id(supa, uid)
    edit_dist = _edit_distance_approx(payload.original_output, payload.edited_output)

    predmet_id = payload.predmet_id
    if predmet_id:
        pred_ok = await asyncio.to_thread(
            lambda: supa.table("predmeti").select("id").eq("id", predmet_id).eq("user_id", uid).maybe_single().execute()
        )
        if not pred_ok.data:
            predmet_id = None

    # Semantička klasifikacija korekcije (background, ne blokira odgovor)
    tip_korekcije = await _klasifikuj_korekciju_async(
        payload.original_output, payload.edited_output
    )

    try:
        await asyncio.to_thread(
            lambda: supa.table("ai_corrections").insert({
                "user_id":        uid,
                "kancelarija_id": kancelarija_id,
                "predmet_id":     predmet_id,
                "context_type":   payload.context_type[:50],
                "original_output": payload.original_output[:8000],
                "edited_output":   payload.edited_output[:8000],
                "edit_distance":   edit_dist,
                "prompt_summary":  f"[{semanticki_nivo}] " + (payload.prompt_summary or "")[:185],
                "tip_dokumenta":   (payload.tip_dokumenta or "ostalo")[:50],
                "tip_korekcije":   tip_korekcije,
                "partner_uid":     payload.partner_uid,
                "processed":       False,
            }).execute()
        )
    except Exception as e:
        logger.debug("[CORRECTIONS] Insert greška: %s", e)
        return {"ok": False, "error": "db_error"}

    # Ako firma ima 10+ novih korekcija — pokreni async ažuriranje stil profila
    if kancelarija_id:
        asyncio.create_task(_maybe_update_style_profile(kancelarija_id, supa))

    await UsageService.consume(uid, user.get("email", ""), "corrections")

    return {
        "ok": True,
        "captured": True,
        "izmena_procenat": izmena,
        "semanticki_nivo": semanticki_nivo,
        "negaciona_promena": negaciona_promena,
    }


@router.post("/analyze")
async def analyze_corrections(
    request: Request,
    user: dict = Depends(PermissionService.require("corrections")),
):
    """
    Agregiraj neprocesirane korekcije u firm_style_profile.
    Pozivati periodično (cron) ili ručno.
    """
    uid  = user["user_id"]
    supa = _get_supa()

    kancelarija_id = await _get_kancelarija_id(supa, uid)
    if not kancelarija_id:
        raise HTTPException(status_code=400, detail="Kancelarija nije pronađena.")

    result = await _update_style_profile(kancelarija_id, supa)
    await UsageService.consume(uid, user.get("email", ""), "corrections")
    return result


@router.get("/style-profile")
@limiter.limit("30/minute")
async def get_style_profile(
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Vraća trenutni stil profil kancelarije."""
    uid  = user["user_id"]
    supa = _get_supa()

    kancelarija_id = await _get_kancelarija_id(supa, uid)
    if not kancelarija_id:
        return {"stil_data": {}, "korekcija_count": 0, "poruka": "Niste član kancelarije."}

    try:
        r = await asyncio.to_thread(
            lambda: supa.table("firm_style_profile")
                .select("*")
                .eq("kancelarija_id", kancelarija_id)
                .maybe_single()
                .execute()
        )
        if not r.data:
            return {
                "stil_data": {},
                "korekcija_count": 0,
                "poruka": "Stil profil još nije izgrađen. Nastavite da koristite Vindex i sistem će naučiti vaš stil.",
            }
        return r.data
    except Exception as e:
        return {"error": str(e)}


@router.get("/stats")
@limiter.limit("30/minute")
async def get_correction_stats(
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Statistika korekcija za dashboarda."""
    uid  = user["user_id"]
    supa = _get_supa()

    kancelarija_id = await _get_kancelarija_id(supa, uid)

    try:
        query_filter = {"kancelarija_id": kancelarija_id} if kancelarija_id else {"user_id": uid}
        field = "kancelarija_id" if kancelarija_id else "user_id"
        val   = kancelarija_id   if kancelarija_id else uid

        r = await asyncio.to_thread(
            lambda: supa.table("ai_corrections")
                .select("context_type, edit_distance, tip_dokumenta, created_at")
                .eq(field, val)
                .order("created_at", desc=True)
                .limit(200)
                .execute()
        )
        rows = r.data or []

        po_tipu: dict[str, int] = {}
        for row in rows:
            ct = row.get("context_type", "ostalo")
            po_tipu[ct] = po_tipu.get(ct, 0) + 1

        avg_dist = sum(r.get("edit_distance", 0) or 0 for r in rows) / max(1, len(rows))

        return {
            "ukupno_korekcija": len(rows),
            "po_tipu": po_tipu,
            "prosecna_izmena_reci": round(avg_dist, 1),
            "poruka": (
                f"Na osnovu {len(rows)} korekcija, sistem uči vaš stil pisanja."
                if len(rows) >= 5 else
                "Nastavite sa radom — sistem počinje da uči vaš stil nakon 5+ korekcija."
            ),
        }
    except Exception as e:
        return {"error": str(e), "ukupno_korekcija": 0}


# ─── Interni async helpers ────────────────────────────────────────────────────

async def _maybe_update_style_profile(kancelarija_id: str, supa) -> None:
    """Ažurira stil profil samo ako ima 10+ neprocesiranih korekcija."""
    try:
        cnt = await asyncio.to_thread(
            lambda: supa.table("ai_corrections")
                .select("id", count="exact")
                .eq("kancelarija_id", kancelarija_id)
                .eq("processed", False)
                .execute()
        )
        if (cnt.count or 0) >= 10:
            await _update_style_profile(kancelarija_id, supa)
    except Exception as e:
        logger.debug("[CORRECTIONS] maybe_update greška: %s", e)


async def _update_style_profile(kancelarija_id: str, supa) -> dict:
    """
    Čita neprocesirane korekcije, agregira stilske signale,
    ažurira firm_style_profile, markira korekcije kao processed.
    """
    try:
        r = await asyncio.to_thread(
            lambda: supa.table("ai_corrections")
                .select("id, original_output, edited_output, context_type, tip_dokumenta")
                .eq("kancelarija_id", kancelarija_id)
                .eq("processed", False)
                .limit(50)
                .execute()
        )
        rows = r.data or []

        if not rows:
            return {"ok": True, "processed": 0}

        # Agregiraj signale
        signali_lista = []
        ukupna_izmena = 0.0
        tip_stat: dict[str, int] = {}

        for row in rows:
            orig = row.get("original_output", "")
            edit = row.get("edited_output", "")
            tip  = row.get("tip_dokumenta", "ostalo")

            signali = _detektuj_stil(orig, edit)
            signali_lista.append(signali)
            ukupna_izmena += _izmena_procenat(orig, edit)
            tip_stat[tip] = tip_stat.get(tip, 0) + 1

        n = len(rows)
        prosek_izmena = round(ukupna_izmena / n * 100, 1)

        # Glasanje za signale
        bullet = sum(1 for s in signali_lista if s.get("koristi_bullet_liste"))
        numeri = sum(1 for s in signali_lista if s.get("koristi_numerisane_tacke"))
        krace  = sum(1 for s in signali_lista if s.get("preferira_krace"))
        duze   = sum(1 for s in signali_lista if s.get("preferira_duze"))
        formalni = sum(1 for s in signali_lista if s.get("ton") == "veoma_formalan")

        stil_update = {
            "preferira_bullet_liste":       bullet > n * 0.4,
            "preferira_numerisane_tacke":   numeri > n * 0.4,
            "preferira_krace":              krace  > n * 0.5,
            "preferira_duze":               duze   > n * 0.5,
            "ton": "veoma_formalan" if formalni > n * 0.5 else "formalan",
            "prosecna_izmena_procenat":     prosek_izmena,
            "tip_dokumenta_stat":           tip_stat,
        }

        # GPT-4o-mini za dublje zaključke (samo ako ima 20+ korekcija)
        if n >= 20:
            try:
                sample_pairs = rows[:5]
                pairs_txt = "\n---\n".join(
                    f"ORIGINAL:\n{r['original_output'][:300]}\n\nIZMENJENO:\n{r['edited_output'][:300]}"
                    for r in sample_pairs
                )
                from openai import AsyncOpenAI
                oai = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"])
                gpt_r = await _pozovi_correction_api(
                    oai,
                    model="gpt-4o-mini",
                    temperature=0.2,
                    max_tokens=300,
                    messages=[{
                        "role": "user",
                        "content": (
                            "Analiziraj 5 parova originalni AI tekst → izmenjeni tekst od advokata u Srbiji. "
                            "Identifikuj obrazac kako advokat piše (stil, ton, duzinam fraze koje koristi). "
                            "Odgovori SAMO JSON-om: {\"stil_opis\": \"...\", \"preferirane_fraze\": [\"...\"], "
                            "\"izbegavane_fraze\": [\"...\"], \"ton\": \"...\"}. Ekavica.\n\n"
                            + pairs_txt
                        )
                    }],
                    response_format={"type": "json_object"},
                )
                gpt_data = json.loads(gpt_r.choices[0].message.content or "{}")
                stil_update.update({
                    "stil_opis":          gpt_data.get("stil_opis", ""),
                    "preferirane_fraze":  gpt_data.get("preferirane_fraze", [])[:10],
                    "izbegavane_fraze":   gpt_data.get("izbegavane_fraze", [])[:10],
                })
            except Exception as e:
                _sentry_capture(e)
                logger.debug("[CORRECTIONS] GPT stil greška: %s", e)

        # Upsert u firm_style_profile
        try:
            existing = await asyncio.to_thread(
                lambda: supa.table("firm_style_profile")
                    .select("id, korekcija_count, stil_data")
                    .eq("kancelarija_id", kancelarija_id)
                    .maybe_single()
                    .execute()
            )

            if existing.data:
                prev_count = existing.data.get("korekcija_count", 0)
                prev_stil  = existing.data.get("stil_data") or {}
                merged = {**prev_stil, **stil_update}
                # S08: a stale background aggregate must never restore an old OFFICE bank.
                # Match the protected JSON version read above; no new column/grant.
                def write_current():
                    q = supa.table("firm_style_profile").update({
                        "korekcija_count": prev_count + n,
                        "stil_data": merged,
                        "last_updated": datetime.now(timezone.utc).isoformat(),
                    }).eq("kancelarija_id", kancelarija_id)
                    revision = prev_stil.get("s08_rev")
                    q = q.is_("stil_data->>s08_rev", "null") if revision is None else q.eq("stil_data->>s08_rev", str(revision))
                    return q.execute()
                saved = await asyncio.to_thread(write_current)
                if not saved.data:
                    return {"ok": False, "error": "profile_write_conflict", "processed": 0}
            else:
                await asyncio.to_thread(
                    lambda: supa.table("firm_style_profile").insert({
                        "kancelarija_id": kancelarija_id,
                        "korekcija_count": n,
                        "stil_data": stil_update,
                    }).execute()
                )
        except Exception as e:
            # NS4-T4: profil nije upisan → korekcije se NE potvrđuju (ranije su se ipak označavale obrađenim i
            # bile zauvek izgubljene za profil). Sledeći prolaz ih vidi ponovo.
            logger.error("[CORRECTIONS] profile upsert greška: %s", e)
            return {"ok": False, "error": "profile_write_failed", "processed": 0}

        # NS4-T4: potvrđuju se TAČNO analizirani redovi (po id-u), ne „svi neobrađeni u kancelariji" — ranije su
        # se potvrđivali i redovi preko `.limit(50)` i oni upisani posle čitanja serije, bez ikakve analize.
        ids = [row["id"] for row in rows if row.get("id")]
        try:
            await asyncio.to_thread(
                lambda: supa.table("ai_corrections")
                    .update({"processed": True})
                    .eq("kancelarija_id", kancelarija_id)
                    .in_("id", ids)
                    .eq("processed", False)
                    .execute()
            )
        except Exception as e:
            # Profil je upisan, potvrda nije: sledeći prolaz ponovo broji ove redove u `korekcija_count`.
            logger.error("[CORRECTIONS] mark processed greška: %s", e)
            return {"ok": False, "error": "ack_failed", "processed": 0, "profil_upisan": True}

        logger.info("[CORRECTIONS] firma=%s processed=%d stil=%s", kancelarija_id[:8], n, stil_update.get("ton"))
        return {"ok": True, "processed": n, "stil_update": stil_update}

    except Exception as e:
        logger.error("[CORRECTIONS] update_style_profile greška: %s", e)
        return {"ok": False, "error": str(e)}
