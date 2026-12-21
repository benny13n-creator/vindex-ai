# -*- coding: utf-8 -*-
"""
Vindex AI — routers/search.py

GET /api/search?q=...&vrste=predmeti,klijenti,dokumenti,billing,hronologija,beleske,komentari,zadaci&limit=5

Globalna pretraga: pretražuje predmete, klijente, dokumente, billing, hronologiju,
beleške, timske komentare i zadatke korisnika. Vrši ilike pretragu po ključnim tekstualnim kolonama.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from shared.deps import _get_supa, get_current_user
from shared.rate import limiter

logger = logging.getLogger("vindex.search")
router = APIRouter(tags=["search"])

_VALID_VRSTE = {"predmeti", "klijenti", "dokumenti", "billing", "hronologija", "beleske", "komentari", "zadaci"}
_PO_PREDMETIMA = {"hronologija", "beleske", "komentari"}   # pretražuju se kroz predmete pozivaoca
_MAX_PREDMETA_PO_UPITU = 200   # TENFRONTS-M04: preko ovoga se te vrste pretražuju delimično → `nepotpuno`
_MAX_LIMIT   = 10
_MAX_Q_LEN   = 200


# ─── Patchable DB wrapper ─────────────────────────────────────────────────────

def _db(fn):
    return asyncio.to_thread(fn)


# ─── Per-type search helpers ──────────────────────────────────────────────────

class _LegacyMatterResults(list):
    normalized = False


def _search_predmeti(supa, uid: str, q: str, limit: int) -> list[dict]:
    # Actor is supplied only by get_current_user. SQL normalizes inside the
    # owner-filtered query; no broad download or interpolated OR expression.
    result_type=list
    try:
        r = supa.rpc("search_matter_text", {"p_actor":uid,"p_query":q,"p_limit":limit}).execute()
    except Exception as exc:
        # Existing installations without the additive read RPC keep their old
        # owner-filtered search. Other DB/auth failures NEVER take this path.
        if str(getattr(exc,"code","")) not in {"PGRST202","42883"}:raise
        q2="".join(c for c in q if c not in "%_,().")
        r=(supa.table("predmeti").select("id,naziv,opis,tip,status").eq("user_id",uid)
           .or_(f"naziv.ilike.%{q2}%,opis.ilike.%{q2}%").limit(limit).execute())
        result_type=_LegacyMatterResults
    return result_type([
        {
            "tip":        "predmet",
            "id":         row["id"],
            "naziv":      row.get("naziv") or "",
            "preview":    " · ".join(x for x in [row.get("broj_predmeta"),row.get("sud_naziv"),(row.get("opis") or "")[:100]] if x),
            "meta":       {"status": row.get("status"), "tip": row.get("tip")},
        }
        for row in (r.data or [])
    ])


def _search_klijenti(supa, uid: str, q: str, limit: int) -> list[dict]:
    # B-U-002 (2026-08-22): ova grana je BACALA IZUZETAK na svaki poziv, pa
    # globalna pretraga NIKADA nije nasla nijednog klijenta -- vracala je
    # `nepotpuno: ["klijenti"]`. Dve kolone, obe sondirane nad produkcijom:
    #
    #   `naziv_firme` -> 42703. Kanonska je `firma`: tako je zove i kanonski
    #     read path `GET /klijenti` (klijenti/router.py:331,335 -- isti
    #     `ime/prezime/firma` ilike obrazac) i kanonski write path (:696).
    #
    #   `pib` -> 42703. PIB se cuva ISKLJUCIVO sifrovan, u `pib_encrypted`
    #     (klijenti/router.py:292,530 upisuju `encrypt_field(req.pib)`, :456
    #     ga dekriptuje tek pri citanju). `ilike` nad sifratom ne moze da
    #     pogodi otvoren tekst, pa pretraga po PIB-u nije stvar imena kolone
    #     nego proizvodne odluke (blind index) -- v. izvestaj. Kolona je zato
    #     uklonjena, a NIJE zamenjena drugim identifikatorom (`maticni_broj`
    #     postoji, ali je drugi podatak).
    q2 = q.replace("%", "")
    r  = (supa.table("klijenti")
          .select("id, ime, prezime, firma, email")
          .eq("user_id", uid)
          # Mereno pre nego sto je popravka pushovana: bez ovog filtera bi
          # ozivljena grana NOVO prikazivala obrisane klijente -- kvar koji
          # ranije nije postojao samo zato sto grana nikad nije ni radila.
          # Kanonski read path `GET /klijenti` (klijenti/router.py:334) krije
          # ih tacno ovako; ovo ga prati, ne uvodi novu semantiku.
          .neq("status", "soft_deleted")
          .or_(f"ime.ilike.%{q2}%,prezime.ilike.%{q2}%,firma.ilike.%{q2}%,email.ilike.%{q2}%")
          .limit(limit)
          .execute())
    return [
        {
            "tip":    "klijent",
            "id":     row["id"],
            "naziv":  " ".join(filter(None, [row.get("ime"), row.get("prezime"), row.get("firma")])) or row.get("email", ""),
            "preview": row.get("email") or "",
            "meta":   {},
        }
        for row in (r.data or [])
    ]


def _search_dokumenti(supa, uid: str, q: str, limit: int) -> list[dict]:
    # Night Shift M-003 (2026-08-02): this used to query `uploaded_documents`,
    # which migrations/057_active_orphaned_tables.sql's own comment confirms
    # has zero writers anywhere in the codebase ("nigde se ne upisuje u
    # kodu -- verovatno mrtva grana pretrage") -- so this branch has never
    # returned a real result for any document, regardless of upload path.
    # Case documents actually live in predmet_dokumenti.tekst_sadrzaj (the
    # column every AI/analysis consumer already reads -- case_dna.py,
    # evidence.py, drafting.py, multi_agent.py, etc.), which is what a
    # document uploaded through Smart Intake's finalize path is linked into.
    #
    # Lawyer Zero, LZ-003 (2026-08-03): also match tip_dokaza (evidence type,
    # e.g. "ugovor"/"sudska_odluka") -- now that LZ-002 auto-populates this
    # field with Evidence Vault's real classification, a lawyer searching for
    # a document *type* (not just words in its text) should find it, the same
    # way a document containing that word in its body already would.
    q2 = q.replace("%", "")
    r  = (supa.table("predmet_dokumenti")
          .select("id, naziv_fajla, predmet_id, status, tekst_sadrzaj, tip_dokaza, created_at")
          .eq("user_id", uid)
          .or_(f"naziv_fajla.ilike.%{q2}%,tekst_sadrzaj.ilike.%{q2}%,tip_dokaza.ilike.%{q2}%")
          .limit(limit)
          .execute())
    return [
        {
            "tip":       "dokument",
            "id":        row["id"],
            "naziv":     row.get("naziv_fajla") or "",
            "preview":   (row.get("tekst_sadrzaj") or "")[:100] or (row.get("tip_dokaza") or "") or (row.get("status") or ""),
            "meta":      {"predmet_id": row.get("predmet_id")},
        }
        for row in (r.data or [])
    ]


def _search_zadaci(supa, uid: str, q: str, limit: int) -> list[dict]:
    # Lawyer Zero, LZ-003 (2026-08-03): zadaci has no user_id column at all --
    # only kreirao_uid (creator), dodeljen_uid (assignee), and kancelarija_id
    # (firm). Its RLS policy (migrations/045_firm_intelligence.sql) also
    # grants visibility to any active member of the same kancelarija, but
    # replicating that tier here would need an async kancelarija_id lookup
    # this synchronous helper doesn't have -- deliberately scoped to the
    # safe subset only (creator or assignee), a strict SUBSET of what the
    # RLS policy already allows a user to see, never a superset. Firm-wide
    # task search is a real, separate, smaller follow-on, not attempted here.
    q2 = q.replace("%", "")
    r  = (supa.table("zadaci")
          .select("id, naziv, opis, status, prioritet, predmet_id, rok_datum")
          .or_(f"kreirao_uid.eq.{uid},dodeljen_uid.eq.{uid}")
          .ilike("naziv", f"%{q2}%")
          .limit(limit)
          .execute())
    return [
        {
            "tip":     "zadatak",
            "id":      row["id"],
            "naziv":   row.get("naziv") or "",
            "preview": f"{row.get('status', '')} · {row.get('prioritet', '')}".strip(" ·"),
            "meta":    {"predmet_id": row.get("predmet_id"), "rok_datum": row.get("rok_datum")},
        }
        for row in (r.data or [])
    ]


def _search_billing(supa, uid: str, q: str, limit: int) -> list[dict]:
    q2 = q.replace("%", "")
    r  = (supa.table("billing_entries")
          .select("id, opis, iznos_rsd, predmet_id, datum")
          .eq("user_id", uid)
          .ilike("opis", f"%{q2}%")
          .limit(limit)
          .execute())
    return [
        {
            "tip":     "billing",
            "id":      row["id"],
            "naziv":   row.get("opis") or "",
            "preview": f"{float(row.get('iznos_rsd') or 0):,.0f} RSD · {row.get('datum', '')}",
            "meta":    {"predmet_id": row.get("predmet_id")},
        }
        for row in (r.data or [])
    ]


def _predmeti_u_brisanju(supa, uid: str) -> set[str]:
    """NS3-N12: predmeti pozivaoca sa tombstone-om (BETA-DEL-001) — u pretrazi se „ponašaju kao da ne postoje“,
    isto kao `api.py::_je_u_brisanju` i `shared/rag_acl.py`. Bez kolone (pre migracije 114) tombstone ne može ni
    da postoji → prazan skup. Svaka druga greška se diže: pozivalac tada ne prikazuje ništa vezano za predmete."""
    try:
        r = (supa.table("predmeti").select("id, brisanje_zapoceto")
             .eq("user_id", uid).not_.is_("brisanje_zapoceto", "null").execute())
    except Exception as e:
        _t = str(e)
        if "42703" in _t or ("brisanje_zapoceto" in _t and "does not exist" in _t):
            return set()
        raise
    return {str(row["id"]) for row in (r.data or []) if row.get("id") and row.get("brisanje_zapoceto")}


def _get_user_predmet_ids(supa, uid: str) -> list[str]:
    r = (supa.table("predmeti")
         .select("id")
         .eq("user_id", uid)
         .limit(500)
         .execute())
    return [row["id"] for row in (r.data or [])]


def _search_hronologija(supa, uid: str, q: str, limit: int, pids: Optional[list[str]] = None) -> list[dict]:
    q2   = q.replace("%", "")
    if pids is None:
        pids = _get_user_predmet_ids(supa, uid)
    if not pids:
        return []
    r = (supa.table("predmet_hronologija")
         .select("id, predmet_id, dogadjaj, datum_iso, vaznost")
         .in_("predmet_id", pids[:_MAX_PREDMETA_PO_UPITU])
         .ilike("dogadjaj", f"%{q2}%")
         .limit(limit)
         .execute())
    return [
        {
            "tip":     "hronologija",
            "id":      row["id"],
            "naziv":   row.get("dogadjaj") or "",
            "preview": row.get("datum_iso") or "",
            "meta":    {"predmet_id": row.get("predmet_id"), "vaznost": row.get("vaznost")},
        }
        for row in (r.data or [])
    ]


def _search_beleske(supa, uid: str, q: str, limit: int, pids: Optional[list[str]] = None) -> list[dict]:
    q2   = q.replace("%", "")
    if pids is None:
        pids = _get_user_predmet_ids(supa, uid)
    if not pids:
        return []
    r = (supa.table("predmet_beleske")
         .select("id, predmet_id, sadrzaj, created_at")
         .in_("predmet_id", pids[:_MAX_PREDMETA_PO_UPITU])
         .ilike("sadrzaj", f"%{q2}%")
         .limit(limit)
         .execute())
    return [
        {
            "tip":     "beleska",
            "id":      row["id"],
            "naziv":   (row.get("sadrzaj") or "")[:80],
            "preview": row.get("created_at", "")[:10],
            "meta":    {"predmet_id": row.get("predmet_id")},
        }
        for row in (r.data or [])
    ]


def _search_komentari(supa, uid: str, q: str, limit: int, pids: Optional[list[str]] = None) -> list[dict]:
    """TENFRONTS-M03 (LD-006): timski komentari. Ista granica kao `routers/komentari.py::get_komentari` —
    komentare predmeta vidi vlasnik predmeta — pa se traži samo u predmetima pozivaoca (kao beleške)."""
    q2   = q.replace("%", "")
    if pids is None:
        pids = _get_user_predmet_ids(supa, uid)
    if not pids:
        return []
    r = (supa.table("predmet_komentari")
         .select("id, predmet_id, tekst, kreirano")
         .in_("predmet_id", pids[:_MAX_PREDMETA_PO_UPITU])
         .ilike("tekst", f"%{q2}%")
         .limit(limit)
         .execute())
    return [
        {
            "tip":     "komentar",
            "id":      row["id"],
            "naziv":   (row.get("tekst") or "")[:80],
            "preview": (row.get("kreirano") or "")[:10],
            "meta":    {"predmet_id": row.get("predmet_id")},
        }
        for row in (r.data or [])
    ]


_SEARCHERS = {
    "predmeti":   _search_predmeti,
    "klijenti":   _search_klijenti,
    "dokumenti":  _search_dokumenti,
    "billing":    _search_billing,
    "hronologija": _search_hronologija,
    "beleske":    _search_beleske,
    "komentari":  _search_komentari,
    "zadaci":     _search_zadaci,
}


# ─── GET /api/search ─────────────────────────────────────────────────────────

@router.get("/api/search")
@limiter.limit("60/minute")
async def global_search(
    request: Request,
    q:       str,
    vrste:   Optional[str] = None,
    limit:   int           = 5,
    user:    dict          = Depends(get_current_user),
):
    q = q.strip()
    if len(q) < 2:
        raise HTTPException(status_code=422, detail="Upit mora imati barem 2 karaktera.")
    if len(q) > _MAX_Q_LEN:
        q = q[:_MAX_Q_LEN]

    limit = max(1, min(limit, _MAX_LIMIT))
    uid   = user["user_id"]
    supa  = _get_supa()

    if vrste:
        tražene = {v.strip() for v in vrste.split(",") if v.strip() in _VALID_VRSTE}
    else:
        tražene = _VALID_VRSTE

    # N+1 eliminacija: ako se traže i hronologija i beleske, dohvati predmet_ids jednom
    # NS3-N12: tombstone se čita PRE pretrage (PR #46 C01): filtriranje tek posle `.limit()` u bazi je moglo da
    # izbaci jedini vraćeni red i tiho sakrije živ pogodak iza predmeta u brisanju. Ako se tombstone ne može
    # proveriti, rezultati vezani za predmete se ne prikazuju (fail-closed) i to se kaže — vidi ispod.
    try:
        _u_brisanju = await _db(lambda: _predmeti_u_brisanju(supa, uid))
    except Exception as _te:
        logger.warning("[SEARCH] provera predmeta u brisanju nije uspela: %s", _te)
        _u_brisanju = None

    needs_pids = tražene & _PO_PREDMETIMA
    cached_pids: Optional[list[str]] = None
    if needs_pids:
        cached_pids = await _db(lambda: _get_user_predmet_ids(supa, uid))
        if _u_brisanju:
            # Vrste koje idu kroz listu predmeta: predmet u brisanju se ni ne pretražuje → limit važi za žive.
            cached_pids = [p for p in cached_pids if str(p) not in _u_brisanju]

    # Predmet se u rezultatu pojavljuje najviše jednom, pa `limit + broj predmeta u brisanju` tačno pokriva
    # isključene. Ostale vrste (dokumenti, zadaci, billing) nemaju takvu granicu — za njih `nepotpuno` ispod.
    trazeni_limit = {tip: limit for tip in _SEARCHERS}
    if _u_brisanju:
        trazeni_limit["predmeti"] = min(limit + len(_u_brisanju), _MAX_PREDMETA_PO_UPITU)

    def _make_task(tip: str, fn):
        if tip in _PO_PREDMETIMA:
            return _db(lambda fn=fn: fn(supa, uid, q, limit, cached_pids))
        return _db(lambda fn=fn, n=trazeni_limit[tip]: fn(supa, uid, q, n))

    tasks = {
        tip: _make_task(tip, fn)
        for tip, fn in _SEARCHERS.items()
        if tip in tražene
    }

    results = await asyncio.gather(*tasks.values(), return_exceptions=True)
    grouped: dict[str, list] = {}
    # Project Phoenix (2026-08-03): a failed per-type sub-search used to
    # silently become an empty list, structurally indistinguishable from "no
    # matching rows" -- a lawyer searching during e.g. a predmet_dokumenti
    # outage would see "0 results" with no way to know the system failed
    # rather than genuinely finding nothing. `nepotpuno` now names exactly
    # which categories degraded, so the caller can tell the difference.
    nepotpuno: list[str] = []
    normalized_matters=True
    for tip, res in zip(tasks.keys(), results):
        if isinstance(res, Exception):
            logger.warning("[SEARCH] tip=%s greška: %s", tip, res)
            grouped[tip] = []
            nepotpuno.append(tip)
        else:
            grouped[tip] = res
            if tip=="predmeti" and getattr(res,"normalized",True) is False:normalized_matters=False

    # NS3-N12: ništa iz predmeta u brisanju — ni sam predmet, ni zapis koji nosi `meta.predmet_id` tog predmeta.
    for tip in list(grouped):
        stavke = grouped[tip]
        vezane = [x for x in stavke if x.get("tip") == "predmet" or (x.get("meta") or {}).get("predmet_id")]
        if _u_brisanju is None:
            if vezane:
                grouped[tip] = [x for x in stavke if x not in vezane]
            if tip not in nepotpuno and (vezane or tip in ("predmeti", "dokumenti") or tip in _PO_PREDMETIMA):
                nepotpuno.append(tip)
        elif _u_brisanju:
            zivi = [x for x in stavke if not (
                (x.get("tip") == "predmet" and str(x.get("id")) in _u_brisanju)
                or str((x.get("meta") or {}).get("predmet_id")) in _u_brisanju)]
            grouped[tip] = zivi[:limit]
            # PR #46 C01: baza je vratila pun (traženi) limit, filter je deo izbacio i ostalo je manje od limita —
            # iza limita mogu postojati živi pogoci koje upit nije video. Nije „nema rezultata“; kaže se `nepotpuno`.
            if (len(zivi) < len(stavke) and len(zivi) < limit
                    and len(stavke) >= trazeni_limit.get(tip, limit) and tip not in nepotpuno):
                nepotpuno.append(tip)

    # TENFRONTS-M04: korisnik sa više od `_MAX_PREDMETA_PO_UPITU` predmeta — vrste koje idu kroz predmete
    # pretražene su samo delimično. To nije „nema rezultata“; kaže se kroz isti `nepotpuno` marker.
    if cached_pids is not None and len(cached_pids) > _MAX_PREDMETA_PO_UPITU:
        for tip in tasks:
            if tip in _PO_PREDMETIMA and tip not in nepotpuno:
                nepotpuno.append(tip)

    ukupno = sum(len(v) for v in grouped.values())
    response = {"q": q, "ukupno": ukupno, **grouped}
    if not normalized_matters:response["serbian_matter_search_available"]=False
    if nepotpuno:
        response["nepotpuno"] = nepotpuno
    return response
