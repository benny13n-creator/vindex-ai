# -*- coding: utf-8 -*-
"""
Vindex AI — routers/billing.py

POST   /billing/entries                  — unesi naplativu radnju
PATCH  /billing/entries/{entry_id}       — izmeni (samo dok nije fakturisana)
DELETE /billing/entries/{entry_id}       — obrisi (samo dok nije fakturisana)
GET    /billing/entries?predmet_id=X     — sve radnje za predmet
POST   /billing/timer/start              — pokreni tajmer
POST   /billing/timer/stop               — zaustavi, opcionalno kreiraj entry
GET    /billing/timer/aktivan            — aktivni tajmer
GET    /billing/tarifa                   — lista AKS tarife sa RSD iznosima
GET    /billing/tarifa/{sifra}           — jedna stavka
POST   /billing/faktura                  — kreiraj fakturu iz odabranih radnji
GET    /billing/faktura                  — lista svih faktura (Finansije)
GET    /billing/faktura/{id}/pdf         — PDF fakture
PATCH  /billing/faktura/{id}/status      — promeni status fakture
GET    /billing/pregled                  — mesecni pregled naplativosti
POST   /billing/faktura/{id}/posalji-email — PDF fakture emailom klijentu
"""
from __future__ import annotations

import asyncio
import email as _email_lib
import io
import logging
import math
import uuid
import os
import smtplib
from datetime import date, datetime, timedelta, timezone
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse, JSONResponse
from pydantic import BaseModel, Field

from shared.deps import _get_supa, get_current_user
from shared.rate import limiter

_EMAIL_SMTP_HOST = os.getenv("EMAIL_SMTP_HOST", "")
_EMAIL_SMTP_PORT = int(os.getenv("EMAIL_SMTP_PORT", "587"))
_EMAIL_SMTP_USER = os.getenv("EMAIL_SMTP_USER", "")
_EMAIL_SMTP_PASS = os.getenv("EMAIL_SMTP_PASS", "")
_EMAIL_FROM      = os.getenv("EMAIL_FROM", "")

logger = logging.getLogger("vindex.billing")
router = APIRouter(prefix="/billing", tags=["billing"])

# Sl. glasnik RS 56/2025 — od 5. jula 2025.
# Vrednost boda se može pregaziti env varom BOD_RSD (npr. BOD_RSD=55)
BOD_RSD: float = float(os.getenv("BOD_RSD", "50"))

# AKS Advokatska tarifa — Sl. gl. RS 56/2025.
# Bodovi su okvirni prema zvaničnoj tarifi; prilagodite po potrebi.
AKS_TARIFA: dict[str, dict] = {
    # ── PARNIČNI POSTUPAK ──────────────────────────────────────────────────────
    "T01": {"naziv": "Tužba za novčano potraživanje (prostija)",         "bodovi": 12,  "kategorija": "Parnični postupak"},
    "T02": {"naziv": "Tužba za novčano potraživanje (složenija)",        "bodovi": 24,  "kategorija": "Parnični postupak"},
    "T03": {"naziv": "Tužba na davanje / činjenje / trpljenje",          "bodovi": 18,  "kategorija": "Parnični postupak"},
    "T04": {"naziv": "Odgovor na tužbu",                                 "bodovi": 12,  "kategorija": "Parnični postupak"},
    "T05": {"naziv": "Žalba na prvostepenu presudu",                     "bodovi": 12,  "kategorija": "Parnični postupak"},
    "T06": {"naziv": "Odgovor na žalbu",                                 "bodovi": 10,  "kategorija": "Parnični postupak"},
    "T07": {"naziv": "Revizija / odgovor na reviziju",                   "bodovi": 20,  "kategorija": "Parnični postupak"},
    "T08": {"naziv": "Prigovor (procesni ili materijalni)",              "bodovi": 10,  "kategorija": "Parnični postupak"},
    "T09": {"naziv": "Predlog za ponavljanje postupka",                  "bodovi": 14,  "kategorija": "Parnični postupak"},
    "T10": {"naziv": "Zastupanje na ročištu (prostija parnica)",         "bodovi": 16,  "kategorija": "Parnični postupak"},
    "T11": {"naziv": "Zastupanje na ročištu (složenija parnica)",        "bodovi": 24,  "kategorija": "Parnični postupak"},
    "T12": {"naziv": "Podnesak u sudskom postupku",                      "bodovi": 8,   "kategorija": "Parnični postupak"},
    "T13": {"naziv": "Podnesak / uputstvo stranci",                      "bodovi": 6,   "kategorija": "Parnični postupak"},
    # ── IZVRŠNI POSTUPAK ──────────────────────────────────────────────────────
    "T14": {"naziv": "Predlog za izvršenje (prostiji)",                  "bodovi": 10,  "kategorija": "Izvršni postupak"},
    "T15": {"naziv": "Predlog za izvršenje (složeniji)",                 "bodovi": 16,  "kategorija": "Izvršni postupak"},
    "T16": {"naziv": "Prigovor na rešenje o izvršenju",                  "bodovi": 10,  "kategorija": "Izvršni postupak"},
    "T17": {"naziv": "Predlog za obezbeđenje potraživanja / mera",       "bodovi": 14,  "kategorija": "Izvršni postupak"},
    "T18": {"naziv": "Zastupanje u izvršnom postupku (po ročištu)",      "bodovi": 12,  "kategorija": "Izvršni postupak"},
    "T19": {"naziv": "Obezbeđenje dokaza",                               "bodovi": 10,  "kategorija": "Izvršni postupak"},
    # ── KRIVIČNI POSTUPAK ─────────────────────────────────────────────────────
    "T20": {"naziv": "Odbrana na istražnom ročištu",                     "bodovi": 20,  "kategorija": "Krivični postupak"},
    "T21": {"naziv": "Odbrana na glavnom pretresu (po ročištu)",         "bodovi": 24,  "kategorija": "Krivični postupak"},
    "T22": {"naziv": "Žalba na presudu / rešenje (krivično)",            "bodovi": 16,  "kategorija": "Krivični postupak"},
    "T23": {"naziv": "Vanredni pravni lek u krivičnom postupku",         "bodovi": 20,  "kategorija": "Krivični postupak"},
    "T24": {"naziv": "Pritvorska ročišta (prigovor / žalba na pritvor)", "bodovi": 16,  "kategorija": "Krivični postupak"},
    "T25": {"naziv": "Krivična prijava",                                 "bodovi": 12,  "kategorija": "Krivični postupak"},
    # ── UPRAVNI POSTUPAK ──────────────────────────────────────────────────────
    "T26": {"naziv": "Žalba u upravnom postupku",                        "bodovi": 12,  "kategorija": "Upravni postupak"},
    "T27": {"naziv": "Tužba u upravnom sporu",                           "bodovi": 16,  "kategorija": "Upravni postupak"},
    "T28": {"naziv": "Žalba u upravnom sporu",                           "bodovi": 12,  "kategorija": "Upravni postupak"},
    "T29": {"naziv": "Zastupanje na pretresu u upravnom sporu",          "bodovi": 14,  "kategorija": "Upravni postupak"},
    # ── UGOVORI I ISPRAVE ─────────────────────────────────────────────────────
    "T30": {"naziv": "Ugovor — vrednost do 100.000 RSD",                 "bodovi": 10,  "kategorija": "Ugovori i isprave"},
    "T31": {"naziv": "Ugovor — vrednost 100.001–1.000.000 RSD",          "bodovi": 16,  "kategorija": "Ugovori i isprave"},
    "T32": {"naziv": "Ugovor — vrednost 1.000.001–10.000.000 RSD",       "bodovi": 30,  "kategorija": "Ugovori i isprave"},
    "T33": {"naziv": "Ugovor — vrednost preko 10.000.000 RSD",           "bodovi": 50,  "kategorija": "Ugovori i isprave"},
    "T34": {"naziv": "Punomoćje / overena izjava",                       "bodovi": 4,   "kategorija": "Ugovori i isprave"},
    "T35": {"naziv": "Osnivački akt DOO / preduzetnika",                 "bodovi": 20,  "kategorija": "Ugovori i isprave"},
    # ── RADNO PRAVO ───────────────────────────────────────────────────────────
    "T36": {"naziv": "Tužba u radnom sporu",                             "bodovi": 16,  "kategorija": "Radno pravo"},
    "T37": {"naziv": "Zastupanje u radnom sporu (po ročištu)",           "bodovi": 18,  "kategorija": "Radno pravo"},
    "T38": {"naziv": "Žalba u radnom sporu",                             "bodovi": 12,  "kategorija": "Radno pravo"},
    # ── PORODIČNO PRAVO ───────────────────────────────────────────────────────
    "T39": {"naziv": "Tužba za razvod braka",                            "bodovi": 18,  "kategorija": "Porodično pravo"},
    "T40": {"naziv": "Sporazumni razvod (zahtev)",                       "bodovi": 12,  "kategorija": "Porodično pravo"},
    "T41": {"naziv": "Zastupanje u bračnom sporu (po ročištu)",          "bodovi": 20,  "kategorija": "Porodično pravo"},
    "T42": {"naziv": "Tužba za izdržavanje",                             "bodovi": 14,  "kategorija": "Porodično pravo"},
    "T43": {"naziv": "Tužba za starateljstvo / poveravanje dece",        "bodovi": 18,  "kategorija": "Porodično pravo"},
    # ── NASLEDNO PRAVO ────────────────────────────────────────────────────────
    "T44": {"naziv": "Ostavinsko ročište (po ročištu)",                  "bodovi": 14,  "kategorija": "Nasledno pravo"},
    "T45": {"naziv": "Tužba za deobu zaostavštine",                      "bodovi": 18,  "kategorija": "Nasledno pravo"},
    "T46": {"naziv": "Testament (sastavljanje / osporavanje)",            "bodovi": 16,  "kategorija": "Nasledno pravo"},
    "T47": {"naziv": "Nasledno-pravna izjava",                           "bodovi": 8,   "kategorija": "Nasledno pravo"},
    # ── PRIVREDNOPRAVNI POSTUPAK ──────────────────────────────────────────────
    "T48": {"naziv": "Tužba u privrednom sporu",                         "bodovi": 24,  "kategorija": "Privrednopravni postupak"},
    "T49": {"naziv": "Zastupanje u privrednom sporu (po ročištu)",       "bodovi": 24,  "kategorija": "Privrednopravni postupak"},
    "T50": {"naziv": "Stečajni postupak — prijavljivanje potraživanja",  "bodovi": 16,  "kategorija": "Privrednopravni postupak"},
    "T51": {"naziv": "Stečajni postupak — zastupanje na ročištu",        "bodovi": 20,  "kategorija": "Privrednopravni postupak"},
    "T52": {"naziv": "Žalba u privrednom sporu",                         "bodovi": 16,  "kategorija": "Privrednopravni postupak"},
    # ── ARBITRAŽA ─────────────────────────────────────────────────────────────
    "T53": {"naziv": "Tužba / zahtev u arbitraži",                       "bodovi": 24,  "kategorija": "Arbitraža"},
    "T54": {"naziv": "Zastupanje u arbitraži (po ročištu)",              "bodovi": 24,  "kategorija": "Arbitraža"},
    "T55": {"naziv": "Žalba / pobijanje arbitražne odluke",              "bodovi": 20,  "kategorija": "Arbitraža"},
    # ── PREKRŠAJNI POSTUPAK ───────────────────────────────────────────────────
    "T56": {"naziv": "Odbrana u prekršajnom postupku (po ročištu)",      "bodovi": 14,  "kategorija": "Prekršajni postupak"},
    "T57": {"naziv": "Žalba na prekršajnu odluku",                       "bodovi": 10,  "kategorija": "Prekršajni postupak"},
    # ── USTAVNI I MEĐUNARODNI POSTUPCI ────────────────────────────────────────
    "T58": {"naziv": "Ustavna žalba",                                    "bodovi": 30,  "kategorija": "Ustavni i međunarodni"},
    "T59": {"naziv": "Predstavka Evropskom sudu za ljudska prava",       "bodovi": 40,  "kategorija": "Ustavni i međunarodni"},
    "T60": {"naziv": "Zastupanje pred ESLJP (po fazi postupka)",         "bodovi": 50,  "kategorija": "Ustavni i međunarodni"},
    # ── KONSULTACIJE I MIŠLJENJA ──────────────────────────────────────────────
    "T61": {"naziv": "Usmena konsultacija (do 1 sat)",                   "bodovi": 6,   "kategorija": "Konsultacije"},
    "T62": {"naziv": "Pisana konsultacija / pravni savet",               "bodovi": 10,  "kategorija": "Konsultacije"},
    "T63": {"naziv": "Pravno mišljenje (pisano, složenije)",             "bodovi": 20,  "kategorija": "Konsultacije"},
    "T64": {"naziv": "Pravna analiza / due diligence (po satu)",         "bodovi": None, "fiksno_rsd": 7500, "kategorija": "Konsultacije"},
    # ── ALTERNATIVNO REŠAVANJE SPOROVA ────────────────────────────────────────
    "T65": {"naziv": "Zahtev za mirno rešenje spora / medijacija",       "bodovi": 10,  "kategorija": "Alternativno rešavanje"},
    "T66": {"naziv": "Zastupanje u medijaciji (po ročištu)",             "bodovi": 14,  "kategorija": "Alternativno rešavanje"},
    "T67": {"naziv": "Pregovaranje (po satu)",                           "bodovi": None, "fiksno_rsd": 7500, "kategorija": "Alternativno rešavanje"},
    # ── OSTALO ────────────────────────────────────────────────────────────────
    "T68": {"naziv": "Prisustvo uviđaju / veštačenju",                   "bodovi": 10,  "kategorija": "Ostalo"},
    "T69": {"naziv": "Notarski posao (prisustvo advokata)",              "bodovi": 6,   "kategorija": "Ostalo"},
    "T70": {"naziv": "Zastupanje u upravnom postupku (opšte)",           "bodovi": 14,  "kategorija": "Ostalo"},
    "T71": {"naziv": "Satnica — 1 sat (minimalna tarifa)",               "bodovi": None, "fiksno_rsd": 7500, "kategorija": "Ostalo"},
}


async def _db(fn):
    return await asyncio.to_thread(fn)


# ─── N5-A-002: NEUSPELO ČITANJE NIJE NULA DINARA ──────────────────────────────
#
# Sva četiri finansijska pregleda ispod koriste `asyncio.gather(...,
# return_exceptions=True)` i svaki je pao izvor pretvarao u `[]`. Zbir prazne
# liste je `0.0`, pa je odgovor pri padu bio BAJT-IDENTIČAN stvarnoj nuli —
# a `static/vindex.js:2582` boji „Ukupno duguje 0" u ZELENO
# (`d.ukupno_rsd > 0 ? crveno : #4ade80`). Advokat je tako video potvrdu da
# klijent ne duguje ništa, izvedenu iz upita koji nije izvršen.
#
# Razlika koju `billing_reports.py` (B2) već pravi i koja se ovde preslikava:
# izvor koji NOSI BROJ mora oboriti odgovor; izvor koji nosi samo NAZIV se
# imenuje, a izveštaj ostaje upotrebljiv. Vrednosti i semantika su namerno
# identične kanonskim — isti pojam, isto ime, ista istina.


def _mora(r, ime: str) -> list:
    """Podupit koji nosi broj. Neuspeh je 503 — nikad tiha nula."""
    if isinstance(r, Exception):
        logger.error("[BILLING] izvor '%s' nije procitan: %s", ime, r)
        # Namerni korisnicki ugovor (B2 gate) -- v. billing_reports.py.
        from shared.http_errors import NamerniHTTPException as _Namerni
        raise _Namerni(
            status_code=503,
            detail=(f"Finansijski pregled nije izračunat — izvor „{ime}” trenutno "
                    f"nije dostupan. Prikazani iznos bi bio netačan, pa se ne "
                    f"prikazuje."),
        )
    return getattr(r, "data", None) or []


def _dopuna(r, ime: str, nepotpuno: list) -> list:
    """Podupit koji nosi samo oznaku. Neuspeh se imenuje, ne prećutkuje."""
    if isinstance(r, Exception):
        logger.warning("[BILLING] dopunski izvor '%s' nije procitan: %s", ime, r)
        nepotpuno.append(ime)
        return []
    return getattr(r, "data", None) or []


async def _resolve_tarifa_for_predmet(supa, uid: str, predmet_id: str) -> float:
    """Resolves satnica: per-klijent → globalna → 7500 (AKS default)."""
    from routers.tarife import resolve_tarifa
    kl_r = await _db(lambda: supa.table("predmet_klijenti")
                     .select("klijent_id")
                     .eq("predmet_id", predmet_id)
                     .limit(1)
                     .execute())
    klijent_id = kl_r.data[0]["klijent_id"] if kl_r.data else None
    return await resolve_tarifa(supa, uid, klijent_id)


# ── Pydantic modeli ────────────────────────────────────────────────────────────

class EntryReq(BaseModel):
    predmet_id:   str            = Field(..., min_length=1)
    opis:         str            = Field(..., min_length=1, max_length=400)
    tip:          str            = Field(default="tarifa")
    tarifa_sifra: Optional[str] = Field(default=None)
    bodovi:       Optional[float] = None
    sati:         Optional[float] = None
    iznos_rsd:    Optional[float] = Field(default=None, ge=0)
    datum:        Optional[str]  = Field(default=None)


class EntryPatchReq(BaseModel):
    opis:      Optional[str]   = Field(default=None, max_length=400)
    bodovi:    Optional[float] = None
    sati:      Optional[float] = None
    iznos_rsd: Optional[float] = Field(default=None, ge=0)
    datum:     Optional[str]  = Field(default=None)


class TimerStartReq(BaseModel):
    predmet_id: str            = Field(..., min_length=1)
    opis:       Optional[str] = Field(default=None, max_length=200)


class TimerStopReq(BaseModel):
    kreiraj_entry: bool        = Field(default=True)
    opis:          Optional[str] = Field(default=None, max_length=400)
    tip:           str         = Field(default="satnica")


from shared.matter_invoice import Approval as MatterInvoiceApproval

class FakturaReq(BaseModel):
    predmet_id:     str            = Field(..., min_length=1)
    entry_ids:      List[str]      = Field(..., min_length=1)
    klijent_naziv:  str            = Field(..., min_length=1, max_length=300)
    klijent_adresa: Optional[str] = Field(default=None)
    klijent_pib:    Optional[str] = Field(default=None)
    pdv_stopa:      float          = Field(default=0.0, ge=0, le=100)
    napomena:       Optional[str] = Field(default=None, max_length=1000)
    is_proforma:    bool           = Field(default=False)
    datum_dospeca:  Optional[str] = Field(default=None)
    output10: Optional[MatterInvoiceApproval] = None


class FakturaStatusReq(BaseModel):
    status: str = Field(..., pattern="^(nacrt|izdata|placena|stornirana)$")
    # N5: očekivano trenutno stanje (V2 ga šalje) — zastareo prikaz dobija 409 umesto da prepiše novije stanje.
    iz_statusa: Optional[str] = Field(default=None, pattern="^(nacrt|izdata|placena|stornirana)$")


# N5: dozvoljeni prelazi statusa fakture. Povratak u „nacrt“ nije dozvoljen: trigger nepromenljivosti
# (migracija 003) štiti finansijska polja samo dok status NIJE nacrt, pa bi vraćanje otključalo izmenu
# izdate fakture. Stornirana je završna. „plaćena → izdata“ ispravlja greškom zabeleženu uplatu.
_FAKTURA_PRELAZI = {
    "nacrt": {"izdata", "stornirana"},
    "izdata": {"placena", "stornirana"},
    "placena": {"izdata"},
    "stornirana": set(),
}


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("/entries")
@limiter.limit("60/minute")
async def billing_entry_create(
    body: EntryReq,
    request: Request,
    user: dict = Depends(get_current_user),
):
    uid  = user["user_id"]
    supa = _get_supa()

    pred_check = await _db(lambda: supa.table("predmeti").select("id").eq("id", body.predmet_id).eq("user_id", uid).maybe_single().execute())
    if not pred_check.data:
        raise HTTPException(status_code=404, detail="Predmet nije pronađen.")

    iznos        = body.iznos_rsd
    tarifa_naziv = None
    bodovi       = body.bodovi

    if body.tarifa_sifra:
        kod = body.tarifa_sifra.upper()
        t   = AKS_TARIFA.get(kod)
        if not t:
            raise HTTPException(status_code=400, detail="Nepoznata tarifa sifra.")
        tarifa_naziv = t["naziv"]
        if iznos is None:
            custom_r = await _db(lambda: supa.table("tarifne_stavke_custom")
                                 .select("iznos,naziv")
                                 .eq("user_id", uid)
                                 .eq("kod", kod)
                                 .maybe_single()
                                 .execute())
            if custom_r.data:
                iznos        = float(custom_r.data["iznos"])
                tarifa_naziv = custom_r.data.get("naziv") or t["naziv"]
            else:
                iznos = t.get("fiksno_rsd") or ((body.bodovi or t.get("bodovi", 0)) * BOD_RSD)
        if bodovi is None:
            bodovi = t.get("bodovi")

    if iznos is None and body.sati:
        satnica = await _resolve_tarifa_for_predmet(supa, uid, body.predmet_id)
        iznos = math.ceil(body.sati * satnica)

    if iznos is None:
        raise HTTPException(status_code=422, detail="iznos_rsd je obavezan kad tarifa_sifra nije navedena.")

    row = {
        "user_id":      uid,
        "predmet_id":   body.predmet_id,
        "opis":         body.opis,
        "tip":          body.tip,
        "tarifa_sifra": body.tarifa_sifra.upper() if body.tarifa_sifra else None,
        "tarifa_naziv": tarifa_naziv,
        "bodovi":       bodovi,
        "sati":         body.sati,
        "iznos_rsd":    iznos,
        "datum":        body.datum or date.today().isoformat(),
        "obracunato":   False,
    }

    r = await _db(lambda: supa.table("billing_entries").insert(row).execute())
    if not r.data:
        raise HTTPException(status_code=500, detail="Unos radnje nije uspeo.")
    return {"success": True, "entry": r.data[0]}


@router.patch("/entries/{entry_id}")
@limiter.limit("60/minute")
async def billing_entry_update(
    entry_id: str,
    body: EntryPatchReq,
    request: Request,
    user: dict = Depends(get_current_user),
):
    uid  = user["user_id"]
    supa = _get_supa()

    ex = await _db(lambda: supa.table("billing_entries").select("obracunato").eq("id", entry_id).eq("user_id", uid).maybe_single().execute())
    if not ex.data:
        raise HTTPException(status_code=404, detail="Radnja nije pronađena.")
    if ex.data.get("obracunato"):
        raise HTTPException(status_code=409, detail="Radnja je već fakturisana — izmena nije moguća.")

    patch: dict = {k: v for k, v in {
        "opis":      body.opis,
        "bodovi":    body.bodovi,
        "sati":      body.sati,
        "iznos_rsd": body.iznos_rsd,
        "datum":     body.datum,
    }.items() if v is not None}

    if not patch:
        raise HTTPException(status_code=422, detail="Nema podataka za izmenu.")

    # Operation Living System (Wave 5, Billing Red Team, REPRODUCED HIGH): the obracunato
    # check above and this write were 2 separate queries -- a concurrent faktura_create()
    # could mark this entry obracunato=True in between, and this update would still
    # succeed (filtered only on id+user_id), silently editing an amount already frozen
    # into an invoice total sent to a client. faktura_create() itself already guards its
    # own conflicting update with .eq("obracunato", False) (see below in this file) --
    # applying the same guard here, now checked on the actual write, not just the
    # earlier read.
    r = await _db(lambda: supa.table("billing_entries").update(patch)
        .eq("id", entry_id).eq("user_id", uid).eq("obracunato", False).execute())
    if not r.data:
        raise HTTPException(status_code=409, detail="Radnja je u međuvremenu fakturisana — izmena nije moguća.")
    return {"success": True, "entry": r.data[0]}


@router.delete("/entries/{entry_id}")
@limiter.limit("60/minute")
async def billing_entry_delete(
    entry_id: str,
    request: Request,
    user: dict = Depends(get_current_user),
):
    uid  = user["user_id"]
    supa = _get_supa()

    ex = await _db(lambda: supa.table("billing_entries").select("obracunato").eq("id", entry_id).eq("user_id", uid).maybe_single().execute())
    if not ex.data:
        raise HTTPException(status_code=404, detail="Radnja nije pronađena.")
    if ex.data.get("obracunato"):
        raise HTTPException(status_code=409, detail="Radnja je fakturisana — brisanje nije moguće.")

    # Same TOCTOU close as billing_entry_update above -- re-assert obracunato=False on the
    # actual delete, not just the earlier read.
    r = await _db(lambda: supa.table("billing_entries").delete()
        .eq("id", entry_id).eq("user_id", uid).eq("obracunato", False).execute())
    if not r.data:
        raise HTTPException(status_code=409, detail="Radnja je u međuvremenu fakturisana — brisanje nije moguće.")

    # V36: audit posle DELETE guarda, NE posle SELECT-a iznad. Taj SELECT je
    # samo provera vlasništva i preduslova (obracunato), ne poslovni događaj --
    # između njega i DELETE-a stavka može biti fakturisana, pa DELETE nosi
    # `.eq("obracunato", False)` i tada vraća 0 redova.
    from shared.audit_immutable import log_action
    await log_action("billing_entry_delete", user_id=uid,
                     resource_type="billing_entry", resource_id=entry_id)

    return {"success": True}


@router.get("/entries")
@limiter.limit("60/minute")
async def billing_entries_list(
    request: Request,
    predmet_id: str,
    user: dict = Depends(get_current_user),
):
    uid  = user["user_id"]
    supa = _get_supa()

    r = await _db(lambda: supa.table("billing_entries").select("*").eq("user_id", uid).eq("predmet_id", predmet_id).order("datum", desc=True).execute())
    entries = r.data or []

    ukupno       = sum(float(e.get("iznos_rsd") or 0) for e in entries)
    obracunato   = sum(float(e.get("iznos_rsd") or 0) for e in entries if e.get("obracunato"))
    neobracunato = ukupno - obracunato
    ukupno_h     = sum(float(e.get("sati") or 0) for e in entries)

    return {
        "entries":          entries,
        "ukupno_rsd":       ukupno,
        "obracunato_rsd":   obracunato,
        "neobracunato_rsd": neobracunato,
        "ukupno_h":         round(ukupno_h, 2),
    }


@router.post("/timer/start")
@limiter.limit("30/minute")
async def timer_start(
    body: TimerStartReq,
    request: Request,
    user: dict = Depends(get_current_user),
):
    uid  = user["user_id"]
    supa = _get_supa()

    pred_check = await _db(lambda: supa.table("predmeti").select("id").eq("id", body.predmet_id).eq("user_id", uid).maybe_single().execute())
    if not pred_check.data:
        raise HTTPException(status_code=404, detail="Predmet nije pronađen.")

    existing = await _db(lambda: supa.table("timer_sessions").select("id,predmet_id,start_at").eq("user_id", uid).eq("aktivan", True).limit(1).execute())
    if existing.data:
        stale = existing.data[0]
        try:
            start_dt = datetime.fromisoformat(stale["start_at"].replace("Z", "+00:00"))
            age_h = (datetime.now(timezone.utc) - start_dt).total_seconds() / 3600
        except Exception:
            age_h = 0
        if age_h > 12:
            # Auto-expire stale timer (server crash, disconnect, etc.)
            await _db(lambda: supa.table("timer_sessions").update({
                "aktivan":    False,
                "stop_at":    datetime.now(timezone.utc).isoformat(),
                "trajanje_s": int(age_h * 3600),
            }).eq("id", stale["id"]).execute())
            logger.warning("[BILLING] auto-expired stale timer id=%s uid=%.8s age_h=%.1f", stale["id"], uid, age_h)
        else:
            raise HTTPException(status_code=409, detail="Tajmer je već aktivan. Zaustavite ga pre pokretanja novog.")

    # Race fix (nightly repair, 2026-07-24): SELECT-pa-INSERT gore nije
    # atomično -- dva brza poziva mogu oba proći proveru pre commit-a.
    # Migracija 084 dodaje UNIQUE(user_id) WHERE aktivan=true; drugi upis
    # ovde dobija 23505 unique-violation umesto da tiho kreira duplikat, i
    # to se prevodi u ISTI 409 koji SELECT-provera gore već vraća.
    try:
        r = await _db(lambda: supa.table("timer_sessions").insert({
            "user_id":    uid,
            "predmet_id": body.predmet_id,
            "opis":       body.opis,
            "aktivan":    True,
        }).execute())
    except Exception as e:
        if "23505" in str(e) or "duplicate key" in str(e).lower():
            raise HTTPException(status_code=409, detail="Tajmer je već aktivan. Zaustavite ga pre pokretanja novog.")
        raise
    if not r.data:
        raise HTTPException(status_code=500, detail="Pokretanje tajmera nije uspelo.")
    return {"success": True, "timer": r.data[0]}


@router.post("/timer/stop")
@limiter.limit("30/minute")
async def timer_stop(
    body: TimerStopReq,
    request: Request,
    user: dict = Depends(get_current_user),
):
    uid  = user["user_id"]
    supa = _get_supa()

    existing = await _db(lambda: supa.table("timer_sessions").select("*").eq("user_id", uid).eq("aktivan", True).limit(1).execute())
    if not existing.data:
        raise HTTPException(status_code=404, detail="Nema aktivnog tajmera.")

    t        = existing.data[0]
    start_dt = datetime.fromisoformat(t["start_at"].replace("Z", "+00:00"))
    stop_dt  = datetime.now(timezone.utc)
    trajanje = int((stop_dt - start_dt).total_seconds())

    # N5: zaustavljanje je USLOVNO (`aktivan = true`) — samo zahtev koji je zaista ugasio tajmer pravi stavku.
    # Ranije su dva istovremena zaustavljanja (dva taba, ponovljen zahtev) oba pročitala aktivan tajmer i
    # upisala DVE stavke naplate za isti rad (izmereno).
    ugasen = await _db(lambda: supa.table("timer_sessions").update({
        "aktivan":    False,
        "stop_at":    stop_dt.isoformat(),
        "trajanje_s": trajanje,
    }).eq("id", t["id"]).eq("user_id", uid).eq("aktivan", True).execute())
    if not ugasen.data:
        raise HTTPException(status_code=409, detail="Tajmer je već zaustavljen (drugi prozor ili ponovljen zahtev). Nova stavka nije upisana.")

    entry = None
    if body.kreiraj_entry:
        sati    = round(trajanje / 3600, 2)
        satnica = await _resolve_tarifa_for_predmet(supa, uid, t["predmet_id"])
        iznos   = math.ceil(sati * satnica)
        opis    = (body.opis or t.get("opis") or "Rad po predmetu (tajmer)").strip()[:400]
        entry_id = str(uuid.uuid4())     # revizija S1-E: ishod upisa se proverava po TAČNO ovom id-u, ne po sličnoj stavci
        try:
            er = await _db(lambda: supa.table("billing_entries").insert({
                "id":         entry_id,
                "user_id":    uid,
                "predmet_id": t["predmet_id"],
                "opis":       opis,
                "tip":        body.tip,
                "sati":       sati,
                "iznos_rsd":  iznos,
                "datum":      date.today().isoformat(),
                "obracunato": False,
            }).execute())
            entry = er.data[0] if er.data else None
        except Exception as exc:
            logger.error("[BILLING] timer stop: stavka nije upisana uid=%.8s: %s", uid, type(exc).__name__)
            entry = None
            # S1-C4 (revizija Sektora 1): izuzetak posle upisa (istek veze) ne znači da stavke nema — vraćen tajmer bi
            # sledećim zaustavljanjem upisao DRUGU stavku za isti rad. Tajmer se vraća samo kad je potvrđeno da je nema.
            try:
                post = await _db(lambda: supa.table("billing_entries").select("*")
                                 .eq("id", entry_id).eq("user_id", uid).limit(1).execute())
            except Exception as exc2:
                logger.error("[BILLING] timer stop: provera upisa nije uspela uid=%.8s: %s", uid, type(exc2).__name__)
                raise HTTPException(status_code=503, detail="Ishod upisa stavke nije poznat. Tajmer je zaustavljen — proverite "
                                                            "stavke naplate pre ponovnog unosa.")
            entry = (post.data or [None])[0]
        if entry is None:
            # N5 (pregled): tajmer je ugašen, a stavka nije upisana — rad bi se izgubio. Tajmer se vraća u
            # aktivno stanje (isti početak), pa ponovni pokušaj zaustavljanja upisuje stavku.
            try:
                await _db(lambda: supa.table("timer_sessions").update({"aktivan": True, "stop_at": None, "trajanje_s": None})
                          .eq("id", t["id"]).eq("user_id", uid).execute())
            except Exception as exc:
                logger.error("[BILLING] timer stop: vraćanje tajmera nije uspelo uid=%.8s: %s", uid, type(exc).__name__)
                raise HTTPException(status_code=503, detail="Stavka nije upisana, a tajmer nije mogao da se vrati. Upišite rad ručno.")
            raise HTTPException(status_code=503, detail="Stavka nije upisana. Tajmer i dalje radi — pokušajte ponovo da ga zaustavite.")

    logger.info("[BILLING] timer stop uid=%.8s trajanje=%ds", uid, trajanje)
    return {"success": True, "trajanje_s": trajanje, "trajanje_h": round(trajanje / 3600, 2), "entry": entry}


@router.get("/timer/aktivan")
@limiter.limit("120/minute")
async def timer_aktivan(
    request: Request,
    user: dict = Depends(get_current_user),
):
    uid  = user["user_id"]
    supa = _get_supa()

    r = await _db(lambda: supa.table("timer_sessions").select("*").eq("user_id", uid).eq("aktivan", True).limit(1).execute())
    if not r.data:
        return {"aktivan": False, "timer": None}
    return {"aktivan": True, "timer": r.data[0]}


@router.post("/timer/reset")
@limiter.limit("10/minute")
async def timer_reset(
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Prisilno gasi zaglavljeni aktivni tajmer (bez kreiranja billing entry)."""
    uid  = user["user_id"]
    supa = _get_supa()

    r = await _db(lambda: supa.table("timer_sessions").select("id,start_at").eq("user_id", uid).eq("aktivan", True).limit(1).execute())
    if not r.data:
        return {"success": True, "message": "Nema aktivnog tajmera."}

    t = r.data[0]
    try:
        start_dt  = datetime.fromisoformat(t["start_at"].replace("Z", "+00:00"))
        trajanje  = int((datetime.now(timezone.utc) - start_dt).total_seconds())
    except Exception:
        trajanje  = 0

    await _db(lambda: supa.table("timer_sessions").update({
        "aktivan":    False,
        "stop_at":    datetime.now(timezone.utc).isoformat(),
        "trajanje_s": trajanje,
    }).eq("id", t["id"]).eq("user_id", uid).execute())

    logger.info("[BILLING] timer manual reset uid=%.8s timer_id=%s", uid, t["id"])
    return {"success": True, "message": "Tajmer je resetovan.", "trajanje_s": trajanje}


@router.get("/tarifa")
@limiter.limit("120/minute")
async def tarifa_list(
    request: Request,
    user: dict = Depends(get_current_user),
):
    from routers.tarife import resolve_tarifne_stavke
    supa     = _get_supa()
    resolved = await resolve_tarifne_stavke(supa, user["user_id"])
    items = [
        {
            "sifra":     kod,
            "naziv":     v["naziv"],
            "bodovi":    v["bodovi"],
            "iznos_rsd": v["iznos_rsd"],
            "is_custom": v["is_custom"],
            "aks_iznos": v["aks_iznos"],
        }
        for kod, v in resolved.items()
    ]
    return {"tarifa": items, "bod_rsd": BOD_RSD}


@router.get("/tarifa/{sifra}")
@limiter.limit("120/minute")
async def tarifa_get(
    sifra: str,
    request: Request,
    user: dict = Depends(get_current_user),
):
    t = AKS_TARIFA.get(sifra.upper())
    if not t:
        raise HTTPException(status_code=404, detail=f"Tarifa sifra '{sifra}' ne postoji.")
    iznos = t.get("fiksno_rsd") or (t["bodovi"] * BOD_RSD if t.get("bodovi") else 0)
    return {"sifra": sifra.upper(), "naziv": t["naziv"], "bodovi": t.get("bodovi"), "iznos_rsd": iznos, "bod_rsd": BOD_RSD}


async def _sledeci_broj_fakture(supa, uid: str) -> str:
    year = date.today().year
    try:
        r = await _db(lambda: supa.table("fakture")
            .select("broj_fakture")
            .eq("user_id", uid)
            .like("broj_fakture", f"{year}/%")
            .order("broj_fakture", desc=True)
            .limit(1)
            .execute())
        if r.data:
            last = r.data[0]["broj_fakture"].lstrip("PRF-")
            seq = int(last.split("/")[-1]) + 1
        else:
            seq = 1
    except Exception:
        seq = 1
    return f"{year}/{seq:04d}"


@router.post("/faktura")
@limiter.limit("20/minute")
async def faktura_create(
    body: FakturaReq,
    request: Request,
    user: dict = Depends(get_current_user),
):
    uid  = user["user_id"]
    from shared import matter_invoice
    if body.output10 is not None:
        matter_invoice.outputs.require(uid)
        supa = _get_supa()
        if set(await request.json())-set(FakturaReq.model_fields):
            raise HTTPException(422,'Nepoznata polja odobrenja nisu dozvoljena.')
        value=await matter_invoice.run(supa,uid,body,True)
        audit_confirmed=await matter_invoice.confirm_audit(supa,uid,value['faktura'])
        return {'success':True,**value,'sent':False,'paid':value['faktura']['status']=='placena','audit_confirmed':audit_confirmed}
    # Existing invoices stay on their canonical legacy path when no #10
    # approval is supplied, including actors outside the private canary.
    supa = _get_supa()
    entries_r = await _db(lambda: supa.table("billing_entries").select("*").eq("user_id", uid).in_("id", body.entry_ids).execute())
    entries   = entries_r.data or []
    if not entries:
        raise HTTPException(status_code=404, detail="Radnje nisu pronađene.")

    # Program Phoenix, Mission 011 (LIVINGSYS-DEBT-054): body.predmet_id was
    # written straight into the fakture row with zero check that the billed
    # entries actually belong to that case -- any of a user's own entries
    # (from any of their cases) could be invoiced under an arbitrary
    # predmet_id, silently corrupting per-case profitability/naplativost
    # reporting (not the invoice amount itself, which is still correct).
    mismatched_predmet = [e["id"] for e in entries if e.get("predmet_id") != body.predmet_id]
    if mismatched_predmet:
        raise HTTPException(status_code=400, detail="Neke od odabranih radnji ne pripadaju navedenom predmetu.")

    already_billed = [e["id"] for e in entries if e.get("obracunato")]
    if already_billed:
        raise HTTPException(status_code=409, detail=f"{len(already_billed)} radnja/e su već na drugoj fakturi.")

    iznos_bez_pdv = sum(float(e.get("iznos_rsd") or 0) for e in entries)
    pdv_iznos     = round(iznos_bez_pdv * body.pdv_stopa / 100, 2)
    iznos_sa_pdv  = iznos_bez_pdv + pdv_iznos

    datum_dospeca = body.datum_dospeca or (date.today() + timedelta(days=30)).isoformat()

    # LAMBDA008-CONC-003 fix: _sledeci_broj_fakture's SELECT MAX+1 is not atomic —
    # two concurrent faktura_create calls (double-click, two tabs) can both compute
    # the same next number. Migration 104 (drafted, founder-applied per this repo's
    # standing convention) adds a UNIQUE(user_id, broj_fakture) index; once applied,
    # a genuine race surfaces as a 23505 here instead of silently producing two
    # invoices with the identical legal invoice number — same retry-on-conflict idiom
    # already established in this file's timer_sessions insert above. Bounded to 3
    # attempts: a real race resolves on the very next number, this is not meant to
    # paper over a systemic problem.
    faktura_r = None
    broj_fakture = ""
    had_conflict = False
    for _attempt in range(3):
        auto_broj    = await _sledeci_broj_fakture(supa, uid)
        broj_fakture = f"PRF-{auto_broj}" if body.is_proforma else auto_broj
        try:
            faktura_r = await _db(lambda: supa.table("fakture").insert({
                "user_id":        uid,
                "predmet_id":     body.predmet_id,
                "broj_fakture":   broj_fakture,
                "klijent_naziv":  body.klijent_naziv,
                "klijent_adresa": body.klijent_adresa,
                "klijent_pib":    body.klijent_pib,
                "iznos_bez_pdv":  iznos_bez_pdv,
                "pdv_iznos":      pdv_iznos,
                "iznos_sa_pdv":   iznos_sa_pdv,
                "napomena":       body.napomena,
                "status":         "nacrt",
                "is_proforma":    body.is_proforma,
                "datum_dospeca":  datum_dospeca,
            }).execute())
            had_conflict = False
            break
        except Exception as e:
            if "23505" in str(e) or "duplicate key" in str(e).lower():
                logger.warning("[BILLING] broj_fakture konflikt (pokušaj %d/3) uid=%.8s broj=%s", _attempt + 1, uid, broj_fakture)
                faktura_r = None
                had_conflict = True
                continue
            raise
    if had_conflict:
        raise HTTPException(status_code=409, detail="Konflikt broja fakture, pokušajte ponovo.")
    if not faktura_r or not faktura_r.data:
        raise HTTPException(status_code=500, detail="Kreiranje fakture nije uspelo.")

    faktura    = faktura_r.data[0]
    faktura_id = faktura["id"]

    # BLACKSWAN-CRIT-001 fix: the billing_entries update itself used to have no try/except
    # at all -- a connection blip or worker crash landing on THIS call (after the fakture
    # row above already committed) propagated straight out of the handler with zero
    # compensating rollback, unlike the sibling logical-race branch below (which DOES roll
    # back). Independently reproduced by 2 Black Swan teams (a raised ConnectionError, and
    # a hard process-crash simulation) via 2 different trigger mechanisms, same root cause:
    # a permanent orphan draft invoice with a burned legal invoice number and zero linked
    # line items, while the underlying billed work stays eligible to be billed AGAIN later
    # -- a real double-billing/audit risk on a financial/legal document. Atomic update:
    # filter by obracunato=False to detect concurrent race.
    try:
        update_r = await _db(lambda: supa.table("billing_entries").update({
            "faktura_id":  faktura_id,
            "obracunato":  True,
        }).in_("id", body.entry_ids).eq("user_id", uid).eq("obracunato", False).execute())
    except Exception as _ue:
        try:
            await _db(lambda: supa.table("fakture").delete().eq("id", faktura_id).eq("user_id", uid).execute())
        except Exception:
            logger.error("[BILLING] faktura=%s uid=%.8s ORPHANED — billing_entries update failed (%s) AND rollback delete also failed. Requires manual cleanup.", faktura_id, uid, _ue)
        raise HTTPException(status_code=500, detail="Kreiranje fakture nije uspelo (greška pri povezivanju stavki). Pokušajte ponovo.")

    updated_count = len(update_r.data or [])
    if updated_count < len(entries):
        # Concurrent request already billed some entries — rollback faktura
        try:
            await _db(lambda: supa.table("fakture").delete().eq("id", faktura_id).eq("user_id", uid).execute())
        except Exception:
            pass
        raise HTTPException(
            status_code=409,
            detail=f"Konflikt: {len(entries) - updated_count} radnja/e su u međuvremenu naplaćene. Osvežite stranicu i pokušajte ponovo."
        )

    # V37: audit tek OVDE -- posle updated_count guarda. Ranije tačke nisu dokaz
    # poslovnog uspeha: INSERT fakture prolazi i u granama koje se kasnije
    # rollbackuju (except -> DELETE fakture -> 500, i updated_count < len(entries)
    # -> DELETE fakture -> 409). Obe te grane dižu izuzetak, pa je audit na njima
    # strukturno nedostižan. ORPHANED grana (rollback DELETE i sam padne) takođe
    # završava u raise 500 -- bez audita, jer faktura tada postoji ali stavke
    # nisu povezane i poslovni događaj nije uspeo.
    #
    # Jedan zapis po fakturi, ne po stavci: N billing_entries su tehnički redovi
    # jednog poslovnog događaja, što dokazuje sam rollback -- ako UPDATE stavki
    # padne, faktura se briše.
    from shared.audit_immutable import log_action
    await log_action("faktura_create", user_id=uid,
                     resource_type="faktura", resource_id=faktura_id)

    logger.info("[BILLING] faktura=%s uid=%.8s iznos=%.2f proforma=%s", faktura_id, uid, iznos_sa_pdv, body.is_proforma)
    return {"success": True, "faktura": faktura, "stavke": updated_count}


@router.post('/faktura/pregled')
@limiter.limit('20/minute')
async def matter_invoice_preview(body:FakturaReq,request:Request,user:dict=Depends(get_current_user)):
    from shared import matter_invoice
    matter_invoice.outputs.require(user['user_id'])
    value=await matter_invoice.run(_get_supa(),user['user_id'],body,False)
    return JSONResponse(value,headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})


@router.get('/predmet/{predmet_id}/izdavanje')
@limiter.limit('30/minute')
async def matter_invoice_context(predmet_id:str,request:Request,user:dict=Depends(get_current_user)):
    from shared import matter_output_docx as outputs
    if not outputs.enabled(user['user_id']):return {'enabled':False}
    supa=_get_supa();uid=user['user_id']
    await asyncio.to_thread(outputs.matter,supa,uid,predmet_id)
    try:
        r=await _db(lambda:supa.rpc('matter_invoice_atomic',{'p_actor':uid,'p_body':{'mode':'choices','predmet_id':predmet_id},'p_approve':False}).execute())
    except Exception:raise HTTPException(503,'Potpun pregled izdavanja trenutno nije dostupan.') from None
    outputs.require(uid);await asyncio.to_thread(outputs.matter,supa,uid,predmet_id)
    from shared.matter_invoice import choices_response
    return JSONResponse(choices_response(r.data),headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})


@router.post("/faktura/{faktura_id}/konvertuj-proformu")
@limiter.limit("20/minute")
async def konvertuj_proformu(
    faktura_id: str,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Konvertuje proforma fakturu u regularnu sa novim serijskim brojem."""
    uid  = user["user_id"]
    supa = _get_supa()

    f_r = await _db(lambda: supa.table("fakture").select("*").eq("id", faktura_id).eq("user_id", uid).maybe_single().execute())
    if not f_r.data:
        raise HTTPException(status_code=404, detail="Faktura nije pronađena.")
    if not f_r.data.get("is_proforma"):
        raise HTTPException(status_code=400, detail="Faktura nije proforma.")

    novi_broj     = await _sledeci_broj_fakture(supa, uid)
    datum_dospeca = (date.today() + timedelta(days=30)).isoformat()
    await _db(lambda: supa.table("fakture").update({
        "is_proforma":   False,
        "broj_fakture":  novi_broj,
        "status":        "nacrt",
        "datum_fakture": date.today().isoformat(),
        "datum_dospeca": datum_dospeca,
    }).eq("id", faktura_id).eq("user_id", uid).execute())

    logger.info("[BILLING] proforma konvertovana=%s -> %s uid=%.8s", faktura_id, novi_broj, uid)
    return {"success": True, "novi_broj": novi_broj, "faktura_id": faktura_id, "datum_dospeca": datum_dospeca}


@router.get("/faktura/{faktura_id}/pdf")
@limiter.limit("20/minute")
async def faktura_pdf(
    faktura_id: str,
    request: Request,
    user: dict = Depends(get_current_user),
):
    uid  = user["user_id"]
    supa = _get_supa()

    f_r = await _db(lambda: supa.table("fakture").select("*").eq("id", faktura_id).eq("user_id", uid).maybe_single().execute())
    if not f_r.data:
        raise HTTPException(status_code=404, detail="Faktura nije pronađena.")
    f = f_r.data

    if f.get('output10_snapshot') is not None:
        from shared.matter_output_docx import matter
        await asyncio.to_thread(matter,supa,uid,f['predmet_id'])
    e_r = await _db(lambda: supa.table("billing_entries").select("*").eq("faktura_id", faktura_id).eq("user_id", uid).order("datum").execute())
    entries = e_r.data or []

    pdf_bytes = await asyncio.to_thread(_generate_pdf, f, entries)
    if f.get('output10_snapshot') is not None:
        await asyncio.to_thread(matter,supa,uid,f['predmet_id'])
    filename  = f"faktura_{f['broj_fakture'].replace('/', '-')}.pdf"
    headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    if f.get('output10_snapshot') is not None:
        headers.update({'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'})
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers=headers,
    )


def _send_email_smtp(to_addr: str, subject: str, html_body: str, pdf_bytes: bytes, pdf_filename: str) -> None:
    """Patchable SMTP wrapper — raises on failure."""
    if not _EMAIL_SMTP_HOST:
        raise RuntimeError("EMAIL_SMTP_HOST nije konfigurisan.")

    msg = MIMEMultipart("mixed")
    msg["From"]    = _EMAIL_FROM or _EMAIL_SMTP_USER
    msg["To"]      = to_addr
    msg["Subject"] = subject

    msg.attach(MIMEText(html_body, "html", "utf-8"))

    attach = MIMEApplication(pdf_bytes, _subtype="pdf")
    attach.add_header("Content-Disposition", "attachment", filename=pdf_filename)
    msg.attach(attach)

    with smtplib.SMTP(_EMAIL_SMTP_HOST, _EMAIL_SMTP_PORT, timeout=15) as smtp:
        smtp.ehlo()
        smtp.starttls()
        smtp.login(_EMAIL_SMTP_USER, _EMAIL_SMTP_PASS)
        smtp.sendmail(msg["From"], [to_addr], msg.as_string())


@router.post("/faktura/{faktura_id}/posalji-email", status_code=200)
@limiter.limit("10/minute")
async def posalji_fakturu_email(
    faktura_id: str,
    request:    Request,
    user:       dict = Depends(get_current_user),
):
    uid  = user["user_id"]
    supa = _get_supa()

    if not _EMAIL_SMTP_HOST:
        raise HTTPException(status_code=503, detail="Email nije konfigurisan. Dodajte EMAIL_SMTP_* env varijable.")

    f_r = await _db(lambda: supa.table("fakture").select("*").eq("id", faktura_id).eq("user_id", uid).maybe_single().execute())
    if not f_r.data:
        raise HTTPException(status_code=404, detail="Faktura nije pronađena.")
    f = f_r.data

    to_email = f.get("klijent_email") or ""
    if not to_email:
        if f.get("klijent_id"):
            kl_r = await _db(
                lambda: supa.table("klijenti").select("email").eq("id", f["klijent_id"]).maybe_single().execute()
            )
            to_email = (kl_r.data or {}).get("email", "")

    if not to_email:
        raise HTTPException(status_code=422, detail="Klijent nema email adresu.")

    e_r = await _db(lambda: supa.table("billing_entries").select("*").eq("faktura_id", faktura_id).eq("user_id", uid).order("datum").execute())
    entries = e_r.data or []

    pdf_bytes = await asyncio.to_thread(_generate_pdf, f, entries)
    filename  = f"faktura_{f.get('broj_fakture', faktura_id).replace('/', '-')}.pdf"

    broj     = f.get("broj_fakture", "")
    iznos    = f"{float(f.get('iznos_sa_pdv') or f.get('iznos_rsd') or 0):,.2f}"
    html_body = (
        f"<p>Poštovani,</p>"
        f"<p>U prilogu se nalazi faktura <strong>{broj}</strong> "
        f"na iznos <strong>{iznos} RSD</strong>.</p>"
        f"<p>Hvala na saradnji.</p>"
        f"<hr><small>Generisano putem Vindex AI — vindex.ai</small>"
    )
    subject = f"Faktura {broj} — {iznos} RSD"

    try:
        await asyncio.to_thread(
            _send_email_smtp, to_email, subject, html_body, pdf_bytes, filename
        )
    except Exception as exc:
        await _db(lambda: supa.table("email_log").insert({
            "user_id":    uid,
            "faktura_id": faktura_id,
            "poslato_na": to_email,
            "status":     "greska",
            "greska":     str(exc)[:500],
        }).execute())
        raise HTTPException(status_code=502, detail=f"Greška pri slanju emaila: {exc}")

    await _db(lambda: supa.table("email_log").insert({
        "user_id":    uid,
        "faktura_id": faktura_id,
        "poslato_na": to_email,
        "status":     "poslato",
    }).execute())

    logger.info("[BILLING-EMAIL] faktura=%s poslata na=%s", faktura_id, to_email)
    return {"status": "poslato", "poslato_na": to_email, "faktura_id": faktura_id}


@router.patch("/faktura/{faktura_id}/status")
@limiter.limit("30/minute")
async def faktura_status_update(
    faktura_id: str,
    body: FakturaStatusReq,
    request: Request,
    user: dict = Depends(get_current_user),
):
    uid  = user["user_id"]
    supa = _get_supa()

    cur = await _db(lambda: supa.table("fakture").select("*").eq("id", faktura_id).eq("user_id", uid).limit(1).execute())
    if not cur.data:
        raise HTTPException(status_code=404, detail="Faktura nije pronađena.")
    if cur.data[0].get('output10_key') is not None:
        raise HTTPException(409,'Ovaj ograničeni režim samo izdaje fakturu. Naplata, slanje i promene finansijske odluke nisu kvalifikovani ovim tokom.')
    staro = cur.data[0].get("status") or "nacrt"
    if body.iz_statusa and body.iz_statusa != staro:
        raise HTTPException(status_code=409, detail="Status fakture je u međuvremenu promenjen. Osvežite spisak; ništa nije upisano.")
    if body.status == staro:
        return {"success": True, "status": staro, "promenjeno": False}
    if body.status not in _FAKTURA_PRELAZI.get(staro, set()):
        raise HTTPException(status_code=409, detail=f"Prelaz „{staro}“ → „{body.status}“ nije dozvoljen. Ništa nije upisano.")
    # Uslovno po prethodnom stanju: dva istovremena zahteva ne mogu oba da prođu sa istim „staro“.
    r = await _db(lambda: supa.table("fakture").update({"status": body.status}).eq("id", faktura_id).eq("user_id", uid)
                  .eq("status", staro).execute())
    if not r.data:
        raise HTTPException(status_code=409, detail="Status fakture je u međuvremenu promenjen. Osvežite spisak; ništa nije upisano.")
    from shared.audit_immutable import log_action
    zapis = await log_action("faktura_status_promenjen", user_id=uid, resource_type="faktura", resource_id=faktura_id,
                             metadata={"iz": staro, "u": body.status})
    return {"success": True, "status": body.status, "promenjeno": True, "trag_zapisan": zapis is not None}


@router.get("/faktura")
@limiter.limit("30/minute")
async def faktura_lista(
    request: Request,
    user: dict = Depends(get_current_user),
    status: Optional[str] = None,
    limit: int = 100,
):
    """Lista svih faktura korisnika (Finansije — cross-case pregled)."""
    uid  = user["user_id"]
    supa = _get_supa()

    q = supa.table("fakture").select("*").eq("user_id", uid)
    if status:
        q = q.eq("status", status)
    r = await _db(lambda: q.order("created_at", desc=True).limit(min(limit, 200)).execute())
    fakture = r.data or []
    return {"fakture": fakture, "ukupno": len(fakture)}


@router.get("/pregled")
@limiter.limit("30/minute")
async def billing_pregled(
    request: Request,
    user: dict = Depends(get_current_user),
):
    uid   = user["user_id"]
    supa  = _get_supa()
    today = date.today()
    mes_start = date(today.year, today.month, 1).isoformat()

    entries_r, fakture_r = await asyncio.gather(
        _db(lambda: supa.table("billing_entries").select("iznos_rsd,obracunato").eq("user_id", uid).gte("datum", mes_start).execute()),
        _db(lambda: supa.table("fakture").select("iznos_sa_pdv,status").eq("user_id", uid).gte("datum_fakture", mes_start).execute()),
        return_exceptions=True,
    )

    entries = _mora(entries_r, "stavke naplate")
    fakture = _mora(fakture_r, "fakture")

    ukupno_unoseno = sum(float(e.get("iznos_rsd") or 0) for e in (entries or []))
    obracunato     = sum(float(e.get("iznos_rsd") or 0) for e in (entries or []) if e.get("obracunato"))
    neobracunato   = ukupno_unoseno - obracunato
    fakturisano    = sum(float(f.get("iznos_sa_pdv") or 0) for f in (fakture or []))
    naplaceno      = sum(float(f.get("iznos_sa_pdv") or 0) for f in (fakture or []) if f.get("status") == "placena")

    return {
        "mesec":           f"{today.year}-{today.month:02d}",
        "ukupno_unoseno":  ukupno_unoseno,
        "obracunato":      obracunato,
        "neobracunato":    neobracunato,
        "fakturisano":     fakturisano,
        "naplaceno":       naplaceno,
    }


# ── PRIORITET 4: Naplata proširene funkcije ───────────────────────────────────

@router.get("/dugovanja")
@limiter.limit("30/minute")
async def billing_dugovanja(
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Sve nenaplaćene stavke grupisane po predmetu — evidencija dugovanja."""
    uid  = user["user_id"]
    supa = _get_supa()

    entries_r, predmeti_r = await asyncio.gather(
        _db(lambda: supa.table("billing_entries")
            .select("id,predmet_id,opis,iznos_rsd,datum,tip,tarifa_naziv")
            .eq("user_id", uid)
            .eq("obracunato", False)
            .order("datum")
            .execute()),
        _db(lambda: supa.table("predmeti")
            .select("id,naziv")
            .eq("user_id", uid)
            .execute()),
        return_exceptions=True,
    )

    nepotpuno: list[str] = []
    entries  = _mora(entries_r, "stavke naplate")
    predmeti = _dopuna(predmeti_r, "nazivi predmeta", nepotpuno)
    pred_map = {p["id"]: p.get("naziv", "—") for p in predmeti}

    by_predmet: dict[str, dict] = {}
    for e in (entries or []):
        pid = e.get("predmet_id", "")
        if pid not in by_predmet:
            by_predmet[pid] = {
                "predmet_id":    pid,
                "predmet_naziv": pred_map.get(pid, "—"),
                "stavke":        [],
                "ukupno_rsd":    0.0,
            }
        by_predmet[pid]["stavke"].append(e)
        by_predmet[pid]["ukupno_rsd"] += float(e.get("iznos_rsd") or 0)

    dugovanja = sorted(by_predmet.values(), key=lambda x: x["ukupno_rsd"], reverse=True)
    ukupno_rsd = sum(g["ukupno_rsd"] for g in dugovanja)

    return {
        "dugovanja":   dugovanja,
        "ukupno_rsd":  ukupno_rsd,
        "predmeta":    len(dugovanja),
        "stavki":      len(entries or []),
        # N5-A-002: dopunski izvor koji nije procitan se IMENUJE.
        "nepotpuno":   nepotpuno,
    }


@router.get("/naplata-status")
@limiter.limit("30/minute")
async def billing_naplata_status(
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Celokupni finansijski status — ukupno, fakturisano, naplaćeno, neizmireno."""
    uid  = user["user_id"]
    supa = _get_supa()

    entries_r, fakture_r = await asyncio.gather(
        _db(lambda: supa.table("billing_entries")
            .select("iznos_rsd,obracunato")
            .eq("user_id", uid)
            .execute()),
        _db(lambda: supa.table("fakture")
            .select("iznos_sa_pdv,iznos_bez_pdv,status,datum_fakture,broj_fakture")
            .eq("user_id", uid)
            .order("datum_fakture", desc=True)
            .execute()),
        return_exceptions=True,
    )

    entries = _mora(entries_r, "stavke naplate")
    fakture = _mora(fakture_r, "fakture")

    ukupno_stavke  = sum(float(e.get("iznos_rsd") or 0) for e in (entries or []))
    neobracunato   = sum(float(e.get("iznos_rsd") or 0) for e in (entries or []) if not e.get("obracunato"))
    fakturisano    = sum(float(f.get("iznos_sa_pdv") or 0) for f in (fakture or []))
    naplaceno      = sum(float(f.get("iznos_sa_pdv") or 0) for f in (fakture or []) if f.get("status") == "placena")
    neizmireno     = sum(float(f.get("iznos_sa_pdv") or 0) for f in (fakture or []) if f.get("status") == "izdata")
    nacrt_iznos    = sum(float(f.get("iznos_sa_pdv") or 0) for f in (fakture or []) if f.get("status") == "nacrt")

    return {
        "ukupno_stavke":  ukupno_stavke,
        "neobracunato":   neobracunato,
        "fakturisano":    fakturisano,
        "naplaceno":      naplaceno,
        "neizmireno":     neizmireno,
        "nacrt_iznos":    nacrt_iznos,
        "fakture_ukupno": len(fakture or []),
        "fakture_placene": sum(1 for f in (fakture or []) if f.get("status") == "placena"),
        "fakture_izdate":  sum(1 for f in (fakture or []) if f.get("status") == "izdata"),
    }


@router.get("/po-klijentu/{klijent_id}")
@limiter.limit("30/minute")
async def billing_po_klijentu(
    klijent_id: str,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Billing stavke i fakture za sve predmete jednog klijenta."""
    uid  = user["user_id"]
    supa = _get_supa()

    klijent_owned = await _db(lambda: supa.table("klijenti")
                     .select("id")
                     .eq("id", klijent_id)
                     .eq("user_id", uid)
                     .limit(1)
                     .execute())
    if not (klijent_owned.data or []):
        return {"klijent_id": klijent_id, "predmeti": [], "stavke": [], "fakture": [],
                "ukupno_rsd": 0.0, "naplaceno": 0.0, "neizmireno": 0.0}

    pk_r = await _db(lambda: supa.table("predmet_klijenti")
                     .select("predmet_id")
                     .eq("klijent_id", klijent_id)
                     .execute())
    pred_ids = [r["predmet_id"] for r in (pk_r.data or [])]
    if not pred_ids:
        return {"klijent_id": klijent_id, "predmeti": [], "stavke": [], "fakture": [],
                "ukupno_rsd": 0.0, "naplaceno": 0.0, "neizmireno": 0.0}

    entries_r, fakture_r, predmeti_r = await asyncio.gather(
        _db(lambda: supa.table("billing_entries")
            .select("*")
            .eq("user_id", uid)
            .in_("predmet_id", pred_ids)
            .order("datum", desc=True)
            .execute()),
        _db(lambda: supa.table("fakture")
            .select("*")
            .eq("user_id", uid)
            .in_("predmet_id", pred_ids)
            .order("datum_fakture", desc=True)
            .execute()),
        _db(lambda: supa.table("predmeti")
            .select("id,naziv,status")
            .eq("user_id", uid)
            .in_("id", pred_ids)
            .execute()),
        return_exceptions=True,
    )

    nepotpuno: list[str] = []
    entries  = _mora(entries_r, "stavke naplate")
    fakture  = _mora(fakture_r, "fakture")
    predmeti = _dopuna(predmeti_r, "nazivi predmeta", nepotpuno)

    ukupno_rsd = sum(float(e.get("iznos_rsd") or 0) for e in (entries or []))
    naplaceno  = sum(float(f.get("iznos_sa_pdv") or 0) for f in (fakture or []) if f.get("status") == "placena")

    return {
        "klijent_id":  klijent_id,
        "predmeti":    predmeti or [],
        "stavke":      entries or [],
        "fakture":     fakture or [],
        "ukupno_rsd":  ukupno_rsd,
        "naplaceno":   naplaceno,
        "neizmireno":  sum(float(f.get("iznos_sa_pdv") or 0) for f in (fakture or []) if f.get("status") == "izdata"),
        # N5-A-002: dopunski izvor koji nije procitan se IMENUJE.
        "nepotpuno":   nepotpuno,
    }


# ── PDF generator ─────────────────────────────────────────────────────────────

def _generate_pdf(faktura: dict, entries: list) -> bytes:
    if faktura.get('output10_snapshot') is not None:
        from shared.matter_invoice import pdf
        return pdf(faktura)
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

    buf    = io.BytesIO()
    doc    = SimpleDocTemplate(buf, pagesize=A4,
                               rightMargin=2*cm, leftMargin=2*cm,
                               topMargin=2.5*cm, bottomMargin=2*cm)
    styles = getSampleStyleSheet()
    story  = []

    title_s = ParagraphStyle("t", parent=styles["Heading1"], fontSize=18, spaceAfter=4)
    sub_s   = ParagraphStyle("s", parent=styles["Normal"],   fontSize=9,  textColor=colors.grey)
    bold_s  = ParagraphStyle("b", parent=styles["Normal"],   fontSize=10, fontName="Helvetica-Bold")

    story.append(Paragraph(f"FAKTURA br. {faktura.get('broj_fakture', 'NACRT')}", title_s))
    story.append(Paragraph(f"Datum: {faktura.get('datum_fakture', date.today().isoformat())}", sub_s))
    story.append(Spacer(1, 0.5*cm))

    story.append(Paragraph("Primalac:", bold_s))
    story.append(Paragraph(faktura.get("klijent_naziv", ""), styles["Normal"]))
    if faktura.get("klijent_adresa"):
        story.append(Paragraph(faktura["klijent_adresa"], styles["Normal"]))
    if faktura.get("klijent_pib"):
        story.append(Paragraph(f"PIB: {faktura['klijent_pib']}", styles["Normal"]))
    story.append(Spacer(1, 0.7*cm))

    header = [["R.br.", "Opis usluge", "Datum", "Iznos (RSD)"]]
    rows   = [[
        str(i),
        e.get("opis", ""),
        str(e.get("datum", "")),
        f"{float(e.get('iznos_rsd') or 0):,.2f}",
    ] for i, e in enumerate(entries, 1)]

    t = Table(header + rows, colWidths=[1.2*cm, 10*cm, 2.8*cm, 3*cm])
    t.setStyle(TableStyle([
        ("BACKGROUND",     (0, 0), (-1, 0), colors.HexColor("#1a1a2e")),
        ("TEXTCOLOR",      (0, 0), (-1, 0), colors.white),
        ("FONTNAME",       (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",       (0, 0), (-1,-1), 9),
        ("ALIGN",          (3, 0), (3, -1), "RIGHT"),
        ("ALIGN",          (0, 0), (0, -1), "CENTER"),
        ("ROWBACKGROUNDS", (0, 1), (-1,-1), [colors.white, colors.HexColor("#f5f5f5")]),
        ("GRID",           (0, 0), (-1,-1), 0.5, colors.HexColor("#cccccc")),
        ("BOTTOMPADDING",  (0, 0), (-1,-1), 5),
        ("TOPPADDING",     (0, 0), (-1,-1), 5),
    ]))
    story.append(t)
    story.append(Spacer(1, 0.4*cm))

    totals = [
        ["", "", "Bez PDV:", f"{float(faktura.get('iznos_bez_pdv') or 0):,.2f} RSD"],
        ["", "", "PDV:",     f"{float(faktura.get('pdv_iznos') or 0):,.2f} RSD"],
        ["", "", "UKUPNO:",  f"{float(faktura.get('iznos_sa_pdv') or 0):,.2f} RSD"],
    ]
    tt = Table(totals, colWidths=[1.2*cm, 10*cm, 2.8*cm, 3*cm])
    tt.setStyle(TableStyle([
        ("ALIGN",    (2, 0), (-1,-1), "RIGHT"),
        ("FONTNAME", (2, 2), (-1, 2), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1,-1), 9),
        ("LINEABOVE",(2, 2), (-1, 2), 1, colors.black),
    ]))
    story.append(tt)

    if faktura.get("napomena"):
        story.append(Spacer(1, 0.5*cm))
        story.append(Paragraph(f"Napomena: {faktura['napomena']}", sub_s))

    story.append(Spacer(1, 1*cm))
    story.append(Paragraph("Generisano putem Vindex AI — vindex.ai", sub_s))

    doc.build(story)
    return buf.getvalue()


# ── Orphan draft-invoice reap (BLACKSWAN-CRIT-001) ─────────────────────────────

async def reap_orphan_fakture(stale_after_seconds: int = 3600) -> dict:
    """Operation Black Swan, Mission 001: a worker crash landing between the `fakture`
    INSERT and the `billing_entries` UPDATE in faktura_create() (see that function's own
    comment) leaves a permanent orphan draft invoice -- a real legal invoice number
    burned, zero linked line items, while the underlying billable work stays eligible to
    be billed again. No in-process try/except can catch a hard process kill (unlike the
    connection-error trigger that fix above handles), so this needs an out-of-band sweep,
    the same shape `timer_sessions` already has for its own stale-row cleanup, which
    `fakture` never had. Deliberately conservative: only reaps `nacrt` (draft, never
    finalized/sent) rows past the staleness window with ZERO linked billing_entries --
    the FakturaReq model requires at least 1 entry_id, so a genuine draft always has one
    tied to it within the same request; a nacrt row with none past this window can only
    be this exact interrupted-write shape, not a legitimate in-progress draft."""
    from datetime import datetime, timedelta, timezone

    supa = _get_supa()
    cutoff = (datetime.now(timezone.utc) - timedelta(seconds=stale_after_seconds)).isoformat()

    candidates_r = await _db(lambda: supa.table("fakture")
        .select("id, user_id, broj_fakture, created_at")
        .eq("status", "nacrt")
        .lt("created_at", cutoff)
        .execute())
    candidates = candidates_r.data or []

    reaped = 0
    for f in candidates:
        fid, fuid = f["id"], f["user_id"]
        try:
            be_r = await _db(lambda fid=fid: supa.table("billing_entries").select("id").eq("faktura_id", fid).limit(1).execute())
            if be_r.data or []:
                continue
            await _db(lambda fid=fid, fuid=fuid: supa.table("fakture").delete().eq("id", fid).eq("user_id", fuid).execute())
            reaped += 1
            logger.warning(
                "[BILLING] reap: orphan draft faktura=%s broj=%s uid=%.8s deleted (created %s, zero linked entries — interrupted faktura_create)",
                fid, f.get("broj_fakture"), fuid[:8], f.get("created_at"),
            )
        except Exception as e:
            logger.error("[BILLING] reap: failed to check/delete candidate faktura=%s: %s", fid, e)

    return {"checked": len(candidates), "reaped": reaped}
