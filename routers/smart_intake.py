# -*- coding: utf-8 -*-
"""
Vindex AI — routers/smart_intake.py

Smart Intake Engine — POST /api/smart-intake/documents (upload), GET
.../jobs/{id} (proizvodni Definition of Done: tip + Confidence Graph +
tačna polja za proveru u JEDNOM pozivu), POST .../entities/{id}/correct
(10-sekundna ispravka), GET .../admin/health.

NAPOMENA O NAZIVU PUTANJE: ADR-0001 je originalno specificirao
`/api/intake/documents`. Pri implementaciji je otkriveno da `/api/intake/*`
već u potpunosti pripada POSTOJEĆEM routers/intake.py — CRM Intake Wizard
(ekstrakcija/kreiraj/conflict-check/templates/bulk-import/history, 7 ruta,
već u produkciji). Isti naziv "intake", potpuno različita funkcija (otvaranje
predmeta/klijenta, ne organizacija dokumenata). Da bi se izbegao sudar sa
živim sistemom, ova ruta koristi `/api/smart-intake/*` — formalno zabeleženo
kao amandman na ADR-0001 (vidi belešku na dnu tog fajla), ne tiha izmena.

Ovo je NOVA putanja, NE preprava postojećeg /api/dokument/upload (taj
endpoint je efemerni session-based Q&A upload — sinhron po dizajnu, jer
korisnik odmah postavlja pitanja o dokumentu u istom toku; prebacivanje NA
queue bi mu pokvarilo tačno tu funkciju). Smart Intake je nezavisna nova
putanja od prvog dana — bez feature-flag grananja između dva paralelna
sistema (founder eksplicitno zabranio: "ako uvodiš novu putanju, uvedi je
potpuno").

Upload kontrakt (nepromenjen od Faze 0): perzistuje fajl (enkriptovano,
isti obrazac kao klijenti/router.py Trezor) i vraća 202 + job_id ODMAH —
prava obrada (Faza 1A: OCR → klasifikacija → ekstrakcija, shared/
intake_worker.py) dešava se u pozadini. Ako upload i dalje čeka obradu pre
odgovora, cela poenta queue arhitekture je izgubljena.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import uuid as _uuid
import os
import re
import tempfile
import time
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated, List

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Request, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import Optional

from shared.deps import FOUNDER_EMAILS, _get_supa, get_current_user
from shared.http_errors import NamerniHTTPException
from shared.rate import limiter
from shared import intake_documents, intake_queue, intake_segments, case_assimilation
from shared import rokovi as _IZVOR  # migracija 127 — kanonske vrednosti `izvor`
from shared.intake_classify import DOCUMENT_TYPES
from shared.evidence_graph import OZNAKA_VRSTE_ADVOKATA

logger = logging.getLogger("vindex.smart_intake")
router = APIRouter(prefix="/api/smart-intake", tags=["smart_intake"])

_MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB, isti limit kao /api/dokument/upload
_STORAGE_BUCKET = "intake-dokumenti"

# FRG001 (BETA-DEF-004) — stabilan poslovni identitet događaja finalizacije. Ponovljena finalizacija posle pada
# upisa događaja ponovo emituje ISTI `events.id` (`emit_durable(event_id=...)` = ON CONFLICT (id) DO NOTHING),
# pa oporavak nikad ne pravi drugi događaj ako je prvi ipak upisan.
_NS_FINALIZE_DOGADJAJ = uuid.UUID("6f5e1b3a-0000-4000-8000-0000000f0001")


def _id_dogadjaja_dokaza(dokument_id: str) -> str:
    return str(uuid.uuid5(_NS_FINALIZE_DOGADJAJ, f"new_evidence_registered:{dokument_id}"))


def _id_prihvatanja_posla(job_id: str, novi_posle_prethodnih: Optional[list] = None) -> str:
    """Stabilan identitet DOCUMENT_ACCEPTED po poslu (FRG001: ponovna emisija istog prihvatanja je no-op).

    BA05 (nezavisni pregled #1): nastavak koji prikači NOVE dokumente pored onih iz prethodnog pokušaja dobija svoj
    identitet (posao + skup novih dokumenata). Pod istim identitetom bi ga `ON CONFLICT DO NOTHING` progutao posle
    već obrađenog prvog događaja, a novi dokumenti nikad ne bi prošli rokove iz izvora (ni Genome osvežavanje)."""
    if novi_posle_prethodnih:
        return str(uuid.uuid5(_NS_FINALIZE_DOGADJAJ, f"document_accepted:{job_id}:{','.join(sorted(novi_posle_prethodnih))}"))
    return str(uuid.uuid5(_NS_FINALIZE_DOGADJAJ, f"document_accepted:{job_id}"))


# OCR001 (kasni upis predmeta): jedan Smart Intake posao otvara najviše JEDAN predmet. Identitet tog predmeta je
# izveden iz posla, pa drugi INSERT istog posla (proces koji je preuzeo zastarelo zauzeće, ili ponovni pokušaj posle
# izgubljenog odgovora) pada na postojećem PRIMARY KEY predmeti(id) — atomski, bez migracije — umesto da otvori drugi.
def _id_predmeta_posla(job_id: str) -> str:
    return str(uuid.uuid5(_NS_FINALIZE_DOGADJAJ, f"predmet_posla:{job_id}"))


def _id_predmet_kreiran(predmet_id: str) -> str:
    return str(uuid.uuid5(_NS_FINALIZE_DOGADJAJ, f"predmet_kreiran:{predmet_id}"))


def _nedostaje_kolona(poruka: str, kolone: tuple) -> bool:
    """Samo izričit odgovor baze da navedena kolona ne postoji (PostgREST PGRST204 / Postgres 42703). Istek veze,
    5xx ili nepoznata greška NISU dokaz da kolona ne postoji — upis je možda već izvršen."""
    if "PGRST204" not in poruka and "42703" not in poruka:
        return False
    return any(f"'{k}'" in poruka or f'"{k}"' in poruka for k in kolone)

# Program Omega, Master Sprint 001 (2026-08-06) -- OCR_AND_INTAKE_CAPACITY_REPORT.md's
# own headline finding: gunicorn.conf.py's worker timeout is 120s (`timeout = 120`),
# but upload_intake_documents() processed every file in the batch SEQUENTIALLY and
# SYNCHRONOUSLY (read -> encrypt -> Storage upload -> DB enqueue) inside one request,
# with the response only returned after the ENTIRE batch finished. For the mission's
# own named Priority 1 scenario (500 documents in one folder), this was near-certain
# to exceed the worker timeout -- the connection gets killed mid-batch, already-
# enqueued jobs are safe (durable, idempotency_key-protected) but the LAWYER never
# sees which files got through, with no structured way to resume. `_UPLOAD_TIME_BUDGET_S`
# leaves a deliberate safety margin under the real 120s limit so this function can
# always return its own clean, honest partial-progress response BEFORE gunicorn ever
# kills the connection -- turning an opaque connection-reset into an explicit
# "processed N of M so far, resend the rest" contract the frontend can act on.
_UPLOAD_TIME_BUDGET_S = 90.0

# Mission 001 / Night Shift M-001 (2026-08-02): this endpoint previously did
# NO suffix/extension validation at all -- any file was silently accepted,
# enqueued, and only failed deep in the background worker (shared/
# intake_worker.py) with an opaque error, several seconds/minutes after the
# lawyer already closed the upload dialog. Validating here means an
# unsupported file gets a clear, immediate rejection instead. Kept in sync
# with uploaded_doc/extractor.py's IMAGE_SUFFIXES + its .pdf/.docx/.txt
# dispatch -- .doc is deliberately NOT included (SEC-028: accepted-but-
# unhandled by the extractor, a separately tracked, pre-existing bug this
# mission does not touch).
_ALLOWED_UPLOAD_SUFFIXES = {".pdf", ".docx", ".txt", ".jpg", ".jpeg", ".png"}
# N1: sadržaj mora odgovarati ekstenziji i za PDF/DOCX (slike: format_slike_po_sadrzaju). Proverava se samo potpis —
# ništa se ne dekodira; oštećen, ali ispravno označen fajl i dalje ide workeru, koji neuspeh prikazuje.
_POTPIS_SADRZAJA = {
    ".pdf": lambda raw: b"%PDF-" in raw[:1024],
    ".docx": lambda raw: raw[:4] == b"PK\x03\x04",
}
_PORUKA_SADRZAJ = {
    ".pdf": "Fajl nije PDF dokument — njegov sadržaj je u drugom formatu, bez obzira na ekstenziju. "
            "Sačuvajte ili izvezite dokument kao PDF, pa pokušajte ponovo.",
    ".docx": "Fajl nije Word (DOCX) dokument — njegov sadržaj je u drugom formatu, bez obzira na ekstenziju, ili je dokument "
             "zaštićen lozinkom. Sačuvajte dokument kao DOCX bez lozinke ili kao PDF, pa pokušajte ponovo.",
}


async def _require_founder(user: dict = Depends(get_current_user)) -> dict:
    if (user.get("email") or "").lower() not in FOUNDER_EMAILS:
        raise HTTPException(status_code=403, detail="Samo za administratore.")
    return user


def _encrypt(raw: bytes) -> bytes:
    """Isti obrazac kao klijenti/router.py Trezor — enkriptovano pre upload-a
    na Supabase Storage, nikad plaintext u bucket-u."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from security.crypto import _get_field_key

    key = _get_field_key()
    nonce = os.urandom(12)
    aesgcm = AESGCM(key)
    encrypted = aesgcm.encrypt(nonce, raw, None)
    return base64.urlsafe_b64encode(nonce + encrypted)


def _require_night01():
    from shared.intake_provenance import enabled
    if not enabled():raise HTTPException(404,"Ovaj režim prijema nije dostupan.")


@router.get("/capabilities")
async def intake_capabilities(user=Depends(get_current_user)):
    from shared.intake_provenance import enabled
    from shared.ocr_language import LANGUAGES
    return {"ocr_language_confirmation":enabled(),"ocr_languages":sorted(LANGUAGES) if enabled() else []}


@router.get("/draft")
async def read_intake_draft(user=Depends(get_current_user)):
    _require_night01()
    from shared.intake_draft import draft
    return await draft(_get_supa(), user["user_id"])


@router.post("/draft")
async def save_intake_draft(body: dict=Body(...), user=Depends(get_current_user)):
    _require_night01()
    from shared.intake_draft import draft
    if body.get("content") is None:
        raise HTTPException(422,"Nedostaje unos prijema.")
    return await draft(_get_supa(),user["user_id"],body.get("expected"),body.get("content"))


@router.post("/documents", status_code=202)
@limiter.limit("20/minute")
async def upload_intake_documents(
    request: Request,
    files: List[UploadFile] = File(...),
    user: dict = Depends(get_current_user),
    receipt_ids: Annotated[Optional[List[str]], Form()] = None,
    check_original_duplicates: Annotated[bool, Form()] = False,
    confirm_duplicate_originals: Annotated[bool, Form()] = False,
    ocr_language: Annotated[Optional[str], Form()] = None,
):
    """Batch upload — 202 + job_id po fajlu ODMAH, obrada (OCR/klasifikacija/
    ekstrakcija) u pozadini preko IntakeWorker-a (shared/intake_worker.py).
    Nikad sinhrono čeka tu obradu — to je cela poenta Postgres-backed
    queue-a (ADR-0002)."""
    from shared.intake_provenance import enabled as source_policy_enabled
    from shared.ocr_language import LANGUAGES
    policy_on=source_policy_enabled()
    if ocr_language is not None:
        if ocr_language not in LANGUAGES:raise HTTPException(422,"OCR jezik izvora nije potvrđen.")
        if not policy_on:raise HTTPException(409,"Potvrda OCR jezika trenutno nije dostupna. Ništa nije primljeno.")
    from shared.email_ingress_context import intake_source
    source = intake_source(user["user_id"], receipt_ids)
    if not files:
        raise HTTPException(status_code=422, detail="Nijedan fajl nije poslat.")

    # N02: receipt_ids are opaque per-intake identities, not authorization.
    # They are accepted only as a one-to-one multipart list and are always
    # namespaced by the authenticated owner below. Old callers that omit the
    # field remain explicitly in the temporary legacy content-only mode.
    receipt_mode = receipt_ids is not None
    normalized_receipt_ids: list[Optional[str]] = [None] * len(files)
    if receipt_mode:
        if len(receipt_ids) != len(files):
            raise HTTPException(status_code=422, detail="Za svaki fajl mora postojati jedan receipt_id.")
        try:
            parsed_receipts = [uuid.UUID(value) for value in receipt_ids]
            if any(receipt.version != 4 for receipt in parsed_receipts):
                raise ValueError("receipt_id must be a random UUID v4")
            normalized_receipt_ids = [str(receipt) for receipt in parsed_receipts]
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(status_code=422, detail="Neispravan receipt_id.")
        if len(set(normalized_receipt_ids)) != len(normalized_receipt_ids):
            raise HTTPException(status_code=422, detail="receipt_id mora biti jedinstven u okviru prijema.")

    from uploaded_doc.extractor import IMAGE_SUFFIXES, PORUKA_NIJE_JPEG_PNG, format_slike_po_sadrzaju

    supa = _get_supa()
    results = []
    _upload_started_at = time.monotonic()
    _preostali: list[str] = []

    for _idx, f in enumerate(files):
        receipt_id = normalized_receipt_ids[_idx]
        suffix = Path(f.filename or "").suffix.lower()
        expected_language = ocr_language if suffix in ('.pdf','.jpg','.jpeg','.png') else None
        canonical_mime = {'.pdf':'application/pdf','.jpg':'image/jpeg','.jpeg':'image/jpeg','.png':'image/png',
                          '.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document','.txt':'text/plain'}.get(suffix)
        read_columns="id,content_sha256,storage_path"+(",ocr_language,mime_type" if policy_on else "")
        def same_policy(row):
            return not policy_on or (row.get('ocr_language')==expected_language and row.get('mime_type')==canonical_mime)

        def outcome(**values):
            value = {"filename": f.filename, **values}
            if receipt_id is not None:
                value["receipt_id"] = receipt_id
            return value

        # Program Omega, Master Sprint 001 -- large-batch time budget (see
        # _UPLOAD_TIME_BUDGET_S's own docstring above). Checked BEFORE
        # starting a new file, never mid-file -- a file already in progress
        # always finishes and is durably enqueued, never abandoned half-done.
        if time.monotonic() - _upload_started_at > _UPLOAD_TIME_BUDGET_S:
            _preostali = [ff.filename or "" for ff in files[_idx:]]
            logger.warning(
                "[SMART_INTAKE] batch upload: vremenski budžet dostignut posle %d/%d fajlova -- vraćam delimičan odgovor, %d fajlova ostaje za nastavak.",
                _idx, len(files), len(_preostali),
            )
            break
        suffix = Path(f.filename or "").suffix.lower()
        if suffix not in _ALLOWED_UPLOAD_SUFFIXES:
            results.append(outcome(ok=False, ishod="odbijeno",
                greska="Nepodržan format fajla. Podržano: PDF, DOCX, TXT, JPG, PNG."))
            continue

        raw = await f.read()
        if len(raw) > _MAX_UPLOAD_BYTES:
            results.append(outcome(ok=False, ishod="odbijeno", greska="Fajl je prevelik (max 25MB)."))
            continue
        if len(raw) < 1:
            results.append(outcome(ok=False, ishod="odbijeno", greska="Fajl je prazan."))
            continue
        # NS3-B: fotografija po SADRŽAJU (JPEG/PNG), ne po ekstenziji -- odbijena odmah, bez čuvanja i bez posla.
        if suffix in IMAGE_SUFFIXES and format_slike_po_sadrzaju(raw[:8]) is None:
            results.append(outcome(ok=False, ishod="odbijeno", greska=PORUKA_NIJE_JPEG_PNG))
            continue
        # N1 (2026-10-26): isto pravilo za PDF i DOCX. Ranije je npr. tekst pod imenom „ugovor.docx“ bio primljen,
        # šifrovan i sačuvan, pa ga je worker ponavljao kao prolaznu grešku do konačnog „failed“ (minutima).
        # PDF zaglavlje sme biti u prvih 1024 bajta (isto kao čitači PDF-a); DOCX je ZIP paket.
        if suffix in _POTPIS_SADRZAJA and not _POTPIS_SADRZAJA[suffix](raw):
            results.append(outcome(ok=False, ishod="odbijeno", greska=_PORUKA_SADRZAJ[suffix]))
            continue

        content_sha256 = hashlib.sha256(raw).hexdigest()
        from shared.email_ingress_context import intake_receipt_key
        idempotency_key = (intake_receipt_key(user['user_id'], receipt_id) if receipt_id is not None
                           else f"{user['user_id']}:{content_sha256}")

        # Program Intake Sprint 002 (2026-08-05) -- pre-check PRE storage
        # upload-a, ne posle. Fork C ovog sprinta je dokazao da je stari kod
        # sirotio novi enkriptovan blob na SVAKI obican sekvencijalni
        # duplikatni resubmit (ne samo kad enqueue RPC pukne) -- storage upis
        # bi uspeo pod svezim uuid4 kljucem, a onda bi enqueue_intake_job
        # samo vratio VEC POSTOJECI job_id bez ikad zabelezenog novog bloba
        # nigde (sirи od originalno-scope-ovanog INTAKE-002). Ovo je goli
        # SELECT (bez pisanja), pa ne treba RPC-nivo atomicnost -- to je
        # samo prečica da se izbegne uzaludan upload, ne stvarna zastita od
        # duplikacije (idempotency_key UNIQUE indeks + enqueue_intake_job RPC
        # ostaju stvarna zastita za pravu konkurentnu trku, obradjeno u
        # except bloku ispod).
        try:
            _existing_job = await asyncio.to_thread(
                lambda: supa.table("intake_jobs").select(read_columns).eq("idempotency_key", idempotency_key).maybe_single().execute()
            )
        except Exception:
            _existing_job = None
        _existing_job_data = _existing_job.data if _existing_job else None
        if _existing_job_data:
            if receipt_id is not None and _existing_job_data.get("content_sha256") != content_sha256:
                results.append(outcome(ok=False, ishod="odbijeno",
                    greska="Ovaj prijem je već vezan za drugačiji sadržaj. Započnite novi prijem za izmenjeni fajl."))
                continue
            if not same_policy(_existing_job_data):
                results.append(outcome(ok=False,ishod="odbijeno",greska="Ovaj prijem je već vezan za drugačiju OCR politiku. Postojeći posao nije promenjen."))
                continue
            results.append(outcome(ok=True, ishod="prihvaceno", job_id=_existing_job_data["id"], already_submitted=True))
            continue

        # V2 explicitly requests this admission check. Replay above is still
        # receipt identity; a new delivery never silently becomes the old job.
        # Legacy/API/email ingress contracts remain unchanged by this UI choice.
        if check_original_duplicates and not confirm_duplicate_originals and source != "email":
            try:
                seen = await asyncio.to_thread(lambda: supa.rpc("intake_original_seen", {
                    "p_actor":user["user_id"],"p_hash":content_sha256}).execute())
                if not seen or not isinstance(seen.data,bool):
                    raise ValueError("ORIGINAL_CHECK_UNCONFIRMED")
            except Exception:
                results.append(outcome(ok=False,ishod="nepoznato",greska="Provera prethodnog originala nije dostupna. Nova obrada nije zakazana; proverite prijem pre ponavljanja."))
                continue
            if seen.data:
                results.append(outcome(ok=False,ishod="odbijeno",duplicate_original=True,
                    greska="Isti original je već primljen u vašem dostupnom toku. Nema nove OCR/model obrade. Ako je ovo nova dostava, izričito potvrdite novi prijem."))
                continue

        if receipt_id is not None:
            # A private deterministic object path is also the durable first-
            # byte binding for a receipt if Storage accepted an object but the
            # queue write never happened. The server-owned object metadata is
            # checked before retry; the authenticated owner remains in the
            # path and queue key. The receipt ID itself is not authorization.
            storage_key = f"{user['user_id']}/receipt/{receipt_id}"
        else:
            storage_key = f"{user['user_id']}/{uuid.uuid4().hex}"
        try:
            encrypted = await asyncio.to_thread(_encrypt, raw)
            bucket = supa.storage.from_(_STORAGE_BUCKET)
        except Exception as exc:
            logger.error("[SMART_INTAKE] encryption/storage setup greška za %s: %s", f.filename, exc)
            results.append(outcome(ok=False, ishod="odbijeno", greska="Fajl nije sačuvan; prijem nije započet."))
            continue
        receipt_object_exists = False
        if receipt_id is not None:
            try:
                object_info = await asyncio.to_thread(lambda: bucket.info(storage_key))
            except Exception as exc:
                if str(getattr(exc, "status", "")) == "404":
                    object_info = None
                else:
                    logger.warning("[SMART_INTAKE] status stabilnog receipt objekta nije poznat (key=%s): %s", storage_key, exc)
                    results.append(outcome(ok=False, ishod="nepoznato", greska="Ishod prethodnog čuvanja nije poznat. Ponovite isti prijem sa istim receipt_id."))
                    continue
            if object_info is not None:
                object_metadata = object_info.get("metadata") or {}
                stored_receipt_hash = object_metadata.get("vindex_receipt_sha256")
                if not stored_receipt_hash:
                    results.append(outcome(ok=False, ishod="nepoznato", greska="Postojeći objekat prijema nema proverljiv otisak sadržaja."))
                    continue
                if stored_receipt_hash != content_sha256:
                    results.append(outcome(ok=False, ishod="odbijeno", greska="Ovaj receipt_id je već vezan za drugačiji sadržaj."))
                    continue
                if policy_on and object_metadata.get('vindex_receipt_ocr_language') != (expected_language or 'unconfirmed'):
                    results.append(outcome(ok=False,ishod="odbijeno",greska="Potvrđeni OCR jezik ne odgovara prvom prijemu. Postojeći original nije promenjen."))
                    continue
                receipt_object_exists = True

        if not receipt_object_exists:
            try:
                await asyncio.to_thread(
                    lambda: bucket.upload(
                        path=storage_key,
                        file=encrypted,
                        file_options={
                            "content-type": "application/octet-stream",
                            "upsert": "false",
                            **({"metadata": {"vindex_receipt_sha256": content_sha256, **({"vindex_receipt_ocr_language":expected_language or "unconfirmed"} if policy_on else {})}} if receipt_id is not None else {}),
                        },
                    )
                )
            except Exception as exc:
                logger.error("[SMART_INTAKE] storage upload greška za %s: %s", f.filename, exc)
                if receipt_id is None:
                    results.append(outcome(ok=False, ishod="nepoznato", greska="Ishod čuvanja nije potvrđen."))
                    continue
                # The object may have been accepted before the error. Query its
                # server-owned metadata; never overwrite or delete an uncertain
                # receipt object. Same-hash retries can continue; other bytes
                # are rejected; an unreadable status remains unknown.
                try:
                    after_error = await asyncio.to_thread(lambda: bucket.info(storage_key))
                    after_hash = ((after_error or {}).get("metadata") or {}).get("vindex_receipt_sha256")
                except Exception:
                    after_hash = None
                if after_hash == content_sha256 and (not policy_on or ((after_error or {}).get('metadata') or {}).get('vindex_receipt_ocr_language') == (expected_language or 'unconfirmed')):
                    receipt_object_exists = True
                elif after_hash is not None:
                    results.append(outcome(ok=False, ishod="odbijeno", greska="Ovaj receipt_id je već vezan za drugačiji sadržaj."))
                    continue
                else:
                    results.append(outcome(ok=False, ishod="nepoznato", greska="Ishod čuvanja nije potvrđen. Ponovite isti prijem sa istim receipt_id."))
                    continue

        try:
            job_id = await intake_queue.enqueue_job(
                source=source,
                content_sha256=content_sha256,
                storage_path=storage_key,
                uploaded_by=user["user_id"],
                kancelarija_id=None,  # Faza 1: office-scoped review queue (dizajn review §26.9) — nije reseno ovde
                idempotency_key=idempotency_key,
                **({"source_metadata":{"ocr_language":expected_language,"original_filename":f.filename,"mime_type":canonical_mime}} if policy_on else {}),
            )
        except Exception as exc:
            logger.error("[SMART_INTAKE] enqueue greška za %s: %s", f.filename, exc)
            # Program Intake Sprint 002: kompenzujuce brisanje -- storage
            # upis iznad je vec uspeo, ali enqueue je pao (npr. prava
            # konkurentna trka na idempotency_key UNIQUE indeks -- gubitnik
            # ove trke prolazi kroz ovu granu, Fork C Faza 5 #2). Bez ovoga
            # blob ostaje trajno sirotce (INTAKE-002). Best-effort: ako i
            # brisanje padne, samo se loguje -- klijent i dalje dobija istu
            # honest "ok: False" poruku kao pre.
            if receipt_id is None:
                try:
                    await asyncio.to_thread(lambda: bucket.remove([storage_key]))
                except Exception as _ce:
                    logger.warning("[SMART_INTAKE] orphan cleanup neuspesan za %s (key=%s): %s", f.filename, storage_key, _ce)
                results.append(outcome(ok=False, ishod="nepoznato", greska="Ishod prijema nije potvrđen."))
                continue
            # The RPC may have committed and only its response may have been
            # lost. Reconcile by the stable owner-bound receipt key before
            # describing the request as failed. Never delete an object shown
            # by the persisted job as its current storage_path.
            try:
                confirmed = await asyncio.to_thread(
                    lambda: supa.table("intake_jobs").select(read_columns)
                        .eq("idempotency_key", idempotency_key).maybe_single().execute()
                )
                confirmed_job = confirmed.data if confirmed else None
            except Exception:
                confirmed_job = None
            if confirmed_job and confirmed_job.get("content_sha256") == content_sha256 and same_policy(confirmed_job):
                if confirmed_job.get("storage_path") != storage_key:
                    try:
                        await asyncio.to_thread(lambda: bucket.remove([storage_key]))
                    except Exception as cleanup_exc:
                        logger.warning("[SMART_INTAKE] cleanup neuspelog konkurentnog upload-a nije potvrđen (key=%s): %s", storage_key, cleanup_exc)
                results.append(outcome(ok=True, ishod="prihvaceno", job_id=confirmed_job["id"], already_submitted=True))
            elif confirmed_job:
                try:
                    if confirmed_job.get("storage_path") != storage_key:
                        await asyncio.to_thread(lambda: bucket.remove([storage_key]))
                except Exception:
                    pass
                results.append(outcome(ok=False, ishod="odbijeno", greska="Ovaj prijem je već vezan za drugačiji sadržaj."))
            else:
                # The queue outcome cannot be proven. Keep the object because
                # a committed row may still reference it; the same receipt ID
                # is the only safe client retry key.
                results.append(outcome(ok=False, ishod="nepoznato", greska="Ishod prijema nije potvrđen. Ponovite isti prijem sa istim receipt_id."))
            continue

        if receipt_id is not None:
            # Do not mutate a pre-existing job's display metadata when an RPC
            # race/retry returned somebody else's already-accepted job.
            try:
                confirmed = await asyncio.to_thread(
                    lambda: supa.table("intake_jobs").select(read_columns)
                        .eq("idempotency_key", idempotency_key).maybe_single().execute()
                )
                confirmed_job = confirmed.data if confirmed else None
            except Exception:
                confirmed_job = None
            if not confirmed_job:
                results.append(outcome(ok=False, ishod="nepoznato",
                    greska="Posao je možda primljen, ali njegovo stanje nije potvrđeno. Ponovite isti prijem sa istim receipt_id."))
                continue
            if confirmed_job.get("content_sha256") != content_sha256 or not same_policy(confirmed_job):
                if confirmed_job.get("storage_path") != storage_key:
                    try:
                        await asyncio.to_thread(lambda: bucket.remove([storage_key]))
                    except Exception:
                        pass
                results.append(outcome(ok=False, ishod="odbijeno", greska="Ovaj prijem je već vezan za drugačiji sadržaj."))
                continue
            if confirmed_job.get("storage_path") != storage_key:
                try:
                    await asyncio.to_thread(lambda: bucket.remove([storage_key]))
                except Exception as cleanup_exc:
                    logger.warning("[SMART_INTAKE] cleanup konkurentnog duplikatnog objekta nije potvrđen (key=%s): %s", storage_key, cleanup_exc)
                results.append(outcome(ok=True, ishod="prihvaceno", job_id=confirmed_job["id"], already_submitted=True))
                continue
            job_id = confirmed_job["id"]

        # Provenance ON: metadata is already atomic; never overwrite it here.
        # Legacy OFF: best-effort follow-up upis (original_filename/mime_type) — NIJE deo
        # atomske enqueue_intake_job RPC transakcije (ADR-0001), namerno: to
        # bi značilo menjanje potpisa RPC-a koji je već pokrenut u produkciji
        # (migracija 073). Ova dva polja su pomoćna metapodatka za Fazu 1A
        # (extract() treba ekstenziju fajla), ne kritičan put za queue
        # pouzdanost — ako ovaj upis padne, posao i dalje postoji i biće
        # obrađen (extractor pada na .pdf kao razuman podrazumevani izbor).
        try:
            if not policy_on:await asyncio.to_thread(
                lambda: supa.table("intake_jobs")
                    .update({"original_filename": f.filename, "mime_type": f.content_type})
                    .eq("id", job_id)
                    .execute()
            )
        except Exception as exc:
            logger.warning("[SMART_INTAKE] filename/mime upis neuspešan (non-fatal) za job=%s: %s", job_id[:8], exc)

        if receipt_id is None:
            results.append(outcome(ok=True, ishod="prihvaceno", job_id=job_id))
            continue
        results.append(outcome(ok=True, ishod="prihvaceno", job_id=confirmed_job["id"]))

    logger.info("[SMART_INTAKE] batch upload: %d fajlova, %d uspešno prijavljeno", len(files), sum(1 for r in results if r["ok"]))
    # Program Omega, Master Sprint 001 -- `nastavlja`/`preostali_fajlovi` are
    # ONLY ever populated when the time-budget break above actually fired
    # (large-batch scenario). Every already-processed file's own
    # idempotency_key means the frontend can safely resubmit `preostali_fajlovi`
    # in a follow-up call to THIS SAME endpoint without risking a duplicate
    # job for anything already accepted in this response's own `rezultati`.
    return {
        "idempotency_mode": "receipt_v1" if receipt_mode else "legacy_content",
        "rezultati": results,
        "ukupno": len(files),
        "nastavlja": bool(_preostali),
        "preostali_fajlovi": _preostali,
    }


async def _require_current_intake_case(supa, uid, job, *, refresh=False):
    """Current case access also governs an uploader's already-linked source.

    Unattached receipts remain readable by their verified uploader. This is
    the existing case-download ownership/tombstone boundary, not a new role.
    """
    try:
        if refresh:
            result = await asyncio.to_thread(lambda: supa.table('intake_jobs')
                .select('id,predmet_id').eq('id',job['id']).eq('uploaded_by',uid).maybe_single().execute())
            if not result or not result.data:
                raise HTTPException(404, 'Posao nije pronađen.')
            job = result.data
        if not job.get('predmet_id'):
            return
        result = await asyncio.to_thread(lambda: supa.table('predmeti')
            .select('id,brisanje_zapoceto').eq('id',job['predmet_id']).eq('user_id',uid).maybe_single().execute())
        if not result or not result.data or result.data.get('brisanje_zapoceto'):
            raise HTTPException(404, 'Predmet nije pronađen.')
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, 'Aktuelni pristup predmetu trenutno nije potvrđen.') from None


@router.get("/jobs/{job_id}")
@limiter.limit("60/minute")
async def intake_job_status(job_id: str, request: Request, user: dict = Depends(get_current_user)):
    """Proizvodni Definition of Done (Faza 1A) — advokat u JEDNOM pozivu
    vidi: status posla, tip dokumenta, SVAKI izvučen podatak sa sopstvenom
    pouzdanošću (Confidence Graph), i — ako postoji nesigurnost — TAČNO
    koja polja treba da pogleda, ne ceo dokument. RLS (migracija 073) već
    ograničava na sopstvene poslove za ne-service_role upite; eksplicitna
    provera ovde daje jasnu 404 poruku umesto praznog reda."""
    res = await asyncio.to_thread(
        lambda: _get_supa().table("intake_jobs")
            .select("id, status, source, attempts, last_error, created_at, completed_at, original_filename, predmet_id, "
                    "assimilation_complete, finalizing_at, content_sha256")
            .eq("id", job_id)
            .eq("uploaded_by", user["user_id"])
            .maybe_single()
            .execute()
    )
    if not res or not res.data:
        raise HTTPException(status_code=404, detail="Posao nije pronađen.")
    job = dict(res.data)
    job_source_hash = job.pop("content_sha256", None)
    await _require_current_intake_case(_get_supa(), user['user_id'], job)
    # OCR001: `predmet_id` sam po sebi nije dokaz prikačivanja (upisuje se pre dokumenata i ostaje posle
    # delimičnog ishoda). Prikaz čita ovo izvedeno stanje, a interne kolone zauzeća se ne vraćaju.
    job["prikacivanje"] = _stanje_prikacivanja(job)
    job.pop("finalizing_at", None)

    # Program Intake Sprint 006 (2026-08-05) -- get_job_result()'s own
    # `.maybe_single()` call raises the moment a job has 2+ intake_documents
    # rows, which Sprint 005 (Canonical Document Segmentation) can
    # legitimately produce. get_job_documents() is the list-safe sibling
    # (shared/intake_documents.py) -- this endpoint would otherwise crash
    # with an unhandled 500 for any segmented job, a live gap found during
    # this sprint's own Phase 1 audit.
    from shared.intake_provenance import enabled as source_evidence_enabled
    if source_evidence_enabled():
        # The opt-in S08 view distinguishes an unavailable/incomplete result
        # from a successfully read empty set. Default-OFF keeps the old query contract.
        try:
            all_documents = await intake_documents.get_job_documents(job_id)
            if job.get("status") in ("completed", "awaiting_review"):
                outcome = await asyncio.to_thread(
                    lambda: _get_supa().table("intake_processing_outcomes")
                        .select("intake_job_id").eq("intake_job_id", job_id).limit(1).execute()
                )
                if not all_documents or not outcome or not outcome.data:
                    raise HTTPException(503, "Završetak obrade nije potvrđen; sačuvani prijem ostaje dostupan.")
        except HTTPException:
            raise
        except Exception as exc:
            logger.warning("[SMART_INTAKE] rezultat trenutno nije pročitan job=%s type=%s", job_id[:8], type(exc).__name__)
            raise HTTPException(503, "Rezultat trenutno nije moguće pročitati; pokušajte ponovo.") from None
    else:
        all_documents = await intake_documents.get_job_documents(job_id)
    document = all_documents[0]["document"] if all_documents else None
    entities = all_documents[0]["entities"] if all_documents else []
    review = all_documents[0]["review"] if all_documents else None

    from shared.intake_provenance import entity_location
    def _entiteti_view(ents: list[dict], provenance=None) -> list[dict]:
        return [{
            "entity_id": e["id"],
            "entity_type": e["entity_type"],
            "value": e.get("corrected_value") or e["value"],
            "confidence": e["confidence"],
            "needs_review": (not e["reviewed"]) and e["confidence"] < intake_documents.AUTO_ACCEPT_THRESHOLD,
            "corrected": e["reviewed"],
            "review_state": ("CORRECTED" if e.get("corrected_value") and e.get("corrected_value") != e.get("value")
                             else "CONFIRMED") if e["reviewed"] else "PROPOSED",
            "izvorna_lokacija": entity_location(provenance,e),
        } for e in ents]

    def _provenance(doc):
        doc = doc or {}
        review = doc.get("source_review")
        prov = doc.get("source_provenance") or (review.get("provenance") if isinstance(review,dict) else None)
        return prov if (isinstance(prov,dict) and prov.get("version")==1
            and prov.get("source_id")==job_id and prov.get("original_sha256")==job_source_hash) else None

    entiteti_view = _entiteti_view(entities, _provenance(document))

    # NS008 Task 16 — ispravke advokata iz ISTE kancelarije kao deterministički PREDLOG (ADR-0006), samo za
    # institucionalne entitete (sudija, sud). Vrednost se ne menja; pad pregleda ne obara prikaz posla.
    predlozi_stanje, _isp = "OK", {}
    try:
        from services.law_brain_ispravke import ispravke_kancelarije, predlog_za
        _isp = await asyncio.to_thread(ispravke_kancelarije, _get_supa(), user["user_id"])
    except Exception as _pe:
        predlozi_stanje = "DEGRADED"
        logger.warning("[SMART_INTAKE] predlozi ispravki nisu pročitani: %s", type(_pe).__name__)

    def _sa_predlozima(view: list[dict], ents: list[dict]) -> list[dict]:
        if _isp:
            po_id = {e["id"]: e for e in ents}
            for v in view:
                p = predlog_za(po_id.get(v["entity_id"], {}), _isp)
                if p:
                    v["predlog_ispravke"] = p
        return view
    entiteti_view = _sa_predlozima(entiteti_view, entities)

    # Program Intake Sprint 003 (2026-08-05) -- Sprint 003 Fork A confirmed
    # a live, permanent, two-different-Serbian-labels contradiction: this
    # endpoint keeps serving intake_documents.document_type (Pipeline B's
    # ENGLISH-vocab staging value) indefinitely, even after finalize has
    # already written the real, Serbian-vocab predmet_dokumenti.tip_dokaza
    # for the case file -- and the frontend's own hardcoded translation map
    # renders THIS stale value during Smart Intake review. There is no
    # reliable join back to the specific predmet_dokumenti row from here
    # (no intake_job_id FK exists on that table -- tracked, unchanged,
    # INTAKE-003) to fetch and show the current canonical value directly,
    # so rather than guess via a fragile filename/order heuristic, this
    # response now honestly flags staleness and points the caller at the
    # real source of truth (the case file) instead of presenting a
    # possibly-superseded value as if it were still current.
    already_finalized = bool(job.get("predmet_id"))

    # QA-02: da li je TRENUTNU vrstu odredio advokat. Pad čitanja ne obara prikaz posla: vrednost je tada
    # None (nepoznato), ne False.
    try:
        _vrste_adv = await intake_documents.vrste_advokata(job_id, [d["document"] for d in all_documents])
    except Exception as _ve:
        _vrste_adv = None
        logger.warning("[SMART_INTAKE] vrste advokata nisu pročitane job=%s: %s", job_id[:8], type(_ve).__name__)

    def _odredio_advokat(doc_id):
        return None if _vrste_adv is None else doc_id in _vrste_adv

    def _source_review(doc):
        ctx = (doc or {}).get("source_review")
        return {k:v for k,v in ctx.items() if k != "provenance"} if (isinstance(job_source_hash, str) and re.fullmatch(r"[a-f0-9]{64}", job_source_hash)
            and isinstance(ctx, dict) and ctx.get("version") == 1
            and ctx.get("source_id") == job_id and ctx.get("original_sha256") == job_source_hash) else None

    await _require_current_intake_case(_get_supa(), user['user_id'], job, refresh=True)
    return {
        "job": job,
        "dozvoljene_vrste": list(DOCUMENT_TYPES),
        "dokument": {
            "document_id": document["id"] if document else None,
            "tip_odredio_advokat": _odredio_advokat(document["id"]) if document else None,
            "tip": document["document_type"] if document else None,
            "tip_pouzdanost": document["classification_confidence"] if document else None,
            "ocr_koriscen": document["ocr_used"] if document else None,
            "poreklo": _provenance(document),
            "pregled_izvora": _source_review(document),
            "tip_moze_biti_zastareo": already_finalized,
            "napomena": (
                "Posao je vec finalizovan -- ovo je poslednja poznata klasifikacija PRE finalizacije, "
                "koja moze biti zamenjena ili ispravljena u samom predmetu. Za trenutnu klasifikaciju "
                "pogledajte dokument u predmetu (predmet_id ispod)."
            ) if already_finalized else None,
        } if document else None,
        "entiteti": entiteti_view,
        "predlozi_ispravki_stanje": predlozi_stanje,
        "potrebna_provera": {
            "razlog": review["reason"],
            "polja": review["low_confidence_fields"],
        } if review else None,
        # OCR001: SVI nerazrešeni razlozi pregleda prvog dokumenta (npr. nesigurna vrsta I nepročitana strana).
        "potrebne_provere": [
            {"razlog": r["reason"], "polja": r["low_confidence_fields"]}
            for r in ((all_documents[0].get("reviews") or ([review] if review else [])) if all_documents else [])
        ],
        # Program Intake Sprint 006 (2026-08-05) -- full multi-document view,
        # additive alongside the fields above (which stay scoped to the
        # first/anchor document for backward compatibility with existing
        # callers). A job segmented by Sprint 005 into 2+ documents has every
        # one of them here; a single-document job has exactly one entry,
        # identical in content to "dokument"/"entiteti" above.
        "dokumenti": [{
            "document_id": d["document"]["id"],
            "tip": d["document"]["document_type"],
            "tip_odredio_advokat": _odredio_advokat(d["document"]["id"]),
            "tip_pouzdanost": d["document"]["classification_confidence"],
            "ocr_koriscen": d["document"]["ocr_used"],
            "poreklo": _provenance(d["document"]),
            "pregled_izvora": _source_review(d["document"]),
            "entiteti": _sa_predlozima(_entiteti_view(d["entities"],_provenance(d["document"])), d["entities"]),
            "potrebna_provera": {
                "razlog": d["review"]["reason"],
                "polja": d["review"]["low_confidence_fields"],
            } if d["review"] else None,
        } for d in all_documents],
    }


async def _case_document_original_bytes(mid: str, did: str, uid: str, supa, *, max_bytes: int | None = None):
    """Canonical stored-original read for case upload and linked Smart Intake.

    No filename inference, OCR reconstruction or new file store. Bounded export
    only accepts the known manual-upload owner/case path; old normal downloads
    keep their existing storage contract when max_bytes is absent.
    """
    async def read():
        r=await asyncio.to_thread(lambda:supa.table('predmeti').select('id,brisanje_zapoceto').eq('id',mid).eq('user_id',uid).maybe_single().execute())
        if not r or not r.data or r.data.get('brisanje_zapoceto'):raise HTTPException(404,'Predmet nije dostupan.')
        r=await asyncio.to_thread(lambda:supa.table('predmet_dokumenti').select('id,predmet_id,user_id,naziv_fajla,storage_path,source_intake_job_id').eq('id',did).eq('predmet_id',mid).eq('user_id',uid).maybe_single().execute())
        if not r or not r.data:raise HTTPException(404,'Dokument nije dostupan.')
        return r.data
    row=await read();path=row.get('storage_path');jid=row.get('source_intake_job_id')
    if jid:
        job,raw,checksum=await _intake_original_bytes(str(jid),uid,supa,max_bytes=max_bytes)
        if str(job.get('predmet_id'))!=mid:raise HTTPException(409,'Izvor ne pripada predmetu.')
    else:
        if not isinstance(path,str) or not path or path.startswith('session/'):
            raise HTTPException(409,'Original nije sačuvan; nema potpunog izvoza.')
        if max_bytes is not None and not path.startswith(uid+'/'+mid+'/'):
            raise HTTPException(409,'Putanja starog originala nije kvalifikovana za ovaj predmet.')
        try:
            from shared.intake_worker import worker
            raw=await worker._download_and_decrypt(path) if max_bytes is None else await worker._download_and_decrypt(path,max_bytes=max_bytes)
        except Exception:raise HTTPException(503,'Original trenutno nije dostupan.') from None
        checksum=hashlib.sha256(raw).hexdigest()
    if await read()!=row:raise HTTPException(409,'Dokument ili pravo su promenjeni tokom čitanja.')
    return row,raw,checksum


async def _intake_original_bytes(job_id: str, uid: str, supa, *, max_bytes: int | None = None):
    """Same owner/current-case/hash boundary for original and derived view."""
    result = await asyncio.to_thread(
        lambda: supa.table("intake_jobs")
            .select("id,uploaded_by,predmet_id,storage_path,original_filename,content_sha256")
            .eq("id", job_id)
            .eq("uploaded_by", uid)
            .maybe_single()
            .execute()
    )
    if not result or not result.data:
        raise HTTPException(status_code=404, detail="Posao nije pronađen.")

    job = result.data
    await _require_current_intake_case(supa, uid, job)
    storage_path = job.get("storage_path")
    expected_hash = job.get("content_sha256")
    if not isinstance(storage_path, str) or not storage_path or not isinstance(expected_hash, str) \
            or not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
        raise HTTPException(status_code=404, detail="Original ovog prijema nije dostupan.")

    try:
        from shared.intake_worker import worker as _intake_worker

        original = await _intake_worker._download_and_decrypt(storage_path) if max_bytes is None else await _intake_worker._download_and_decrypt(storage_path,max_bytes=max_bytes)
        actual_hash = hashlib.sha256(original).hexdigest()
        if actual_hash != expected_hash:
            raise ValueError("original hash mismatch")
    except Exception as exc:
        logger.warning("[SMART_INTAKE] original nije dostupan za job=%s (%s)", job_id[:8], type(exc).__name__)
        raise HTTPException(status_code=503, detail="Original trenutno nije moguće preuzeti.")

    await _require_current_intake_case(supa, uid, job, refresh=True)
    return job, original, actual_hash


@router.get("/jobs/{job_id}/original")
@limiter.limit("20/minute")
async def intake_job_original(job_id: str, request: Request, user: dict = Depends(get_current_user)):
    """Exact original bytes. Downloading does not confirm any field."""
    from urllib.parse import quote as _quote
    job, original, actual_hash = await _intake_original_bytes(job_id, user["user_id"], _get_supa())
    name = str(job.get("original_filename") or ("original-" + job_id[:8])).replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if ord(ch) >= 32 and ord(ch) != 127)[:180].strip() or ("original-" + job_id[:8])
    ascii_name = name.encode("ascii", "replace").decode("ascii").replace('"', "").replace("\\", "")
    return StreamingResponse(
        iter([original]),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": 'attachment; filename="%s"; filename*=UTF-8\'\'%s' % (ascii_name, _quote(name)),
            "Content-Length": str(len(original)),
            "X-Vindex-Original-SHA256": actual_hash,
            "Cache-Control": "private, no-store",
            "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff",
            "Vary": "Authorization",
        },
    )


@router.get("/jobs/{job_id}/original/pages/{page}")
@limiter.limit("20/minute")
async def intake_original_page(job_id: str, page: int, request: Request,
                               user: dict = Depends(get_current_user)):
    """Bounded local rendering of the same original. No OCR or stored rewrite."""
    from fastapi.responses import Response
    from shared.intake_provenance import render_original_page
    if not 1 <= page <= 2000:
        raise HTTPException(422, "Strana nije dostupna.")
    supa = _get_supa()
    job, raw, original_hash = await _intake_original_bytes(job_id, user["user_id"], supa)
    try:
        png = await asyncio.to_thread(render_original_page, raw, page)
    except (ValueError, RuntimeError, IndexError):
        raise HTTPException(422, "Ova strana se ne može prikazati. Preuzmite original za pregled.") from None
    await _require_current_intake_case(supa, user["user_id"], job, refresh=True)
    return Response(png, media_type="image/png", headers={
        "Cache-Control":"private, no-store", "Pragma":"no-cache", "Vary":"Authorization",
        "X-Content-Type-Options":"nosniff", "X-Vindex-Original-SHA256":original_hash,
        "X-Vindex-Original-Page":str(page), "X-Vindex-Preview-SHA256":hashlib.sha256(png).hexdigest(),
    })


@router.post("/jobs/{job_id}/review/resolve")
@limiter.limit("30/minute")
async def resolve_job_review(job_id: str, request: Request, user: dict = Depends(get_current_user)):
    """Program Intake Sprint 004 (2026-08-05) -- kanonski i JEDINI nacin da
    advokat potvrdi da je pregledao nisko-pouzdanu klasifikaciju/
    ekstrakciju i da obrada sme automatski da nastavi (Faza 4: Automatic
    Pipeline Resume). Pre ovog sprinta, shared/intake_documents.py::
    resolve_review_queue_for_job je postojala ali je NIKAD nije pozivao
    nijedan kod put (Fork A, potvrdjeno repo-wide grep-om) -- posao je
    mogao zavrsiti u intake_review_queue-u i ostati tamo trajno, bez ijedne
    kapije za izlazak. Ova ruta JE ta kapija.

    Nastavak je AUTOMATSKI i IDEMPOTENTAN bez ijedne nove linije koda u
    finalize_intake_job: resolve_review() vraca intake_jobs.status sa
    'awaiting_review' na 'completed', sto finalize-ov VEC POSTOJECI status
    gate ('Posao jos nije obradjen') prirodno propusta -- lekar ponovo
    pozove POST /jobs/{job_id}/finalize (isti poziv kao i za bilo koji
    drugi zavrsen posao) i on nastavi TACNO odakle je stao: ne ponavlja
    OCR/klasifikaciju/ekstrakciju (vec upisani u intake_documents/
    extracted_entities), ne pravi nov dokument, ne pravi nov predmet, ne
    pravi nove vektore (finalize sam po sebi je vec idempotentan preko
    claim_intake_finalize RPC-a iz Sprint 002)."""
    uid = user["user_id"]
    supa = _get_supa()

    job_res = await asyncio.to_thread(
        lambda: supa.table("intake_jobs")
            .select("id, status, predmet_id")
            .eq("id", job_id)
            .eq("uploaded_by", uid)
            .maybe_single()
            .execute()
    )
    if not job_res or not job_res.data:
        raise HTTPException(status_code=404, detail="Posao nije pronađen.")
    job = job_res.data

    # Program Delta, Sprint 002 (2026-08-05): ranije se OVDE odmah vracalo
    # bez ijednog upisa kad je posao vec finalizovan ("nema vise nijedan
    # status da otkljuca") -- sto je znacilo da se intake_review_queue red
    # za POST-finalize ispravku NIKAD nije markirao razresenim, trajno
    # ostajao "neresen" (Human Review domen, resivo bez poslovne odluke --
    # popravljeno odmah po ovog sprinta sopstvenom pravilu). resolve_review
    # je vec idempotentna (`.is_("resolved_at","null")`) i njen status-upis
    # vec cuva sopstveni `.eq("status","awaiting_review")` guard, pa poziv
    # nad vec-finalizovanim poslom bezbedno ostavlja job_status_advanced=False
    # a i dalje ispravno markira review_resolved_now=True tacno jednom.
    already_finalized = bool(job.get("predmet_id"))
    result = await intake_documents.resolve_review(job_id, user.get("email", uid))

    # ── REVIEW_ACCEPTED — Program Delta, Sprint 002 (2026-08-05) ────────────
    # Canonical Event Migration I. Ovo JE bio direktan, u-procesu
    # `asyncio.create_task(log_action("dokument_review_resolved", ...))`
    # poziv -- ovaj endpoint je sam odlucivao "sta dalje" (samo audit, ranije
    # nikad Genome/Timeline). Sada: jedna durable outbox emisija (isti
    # obrazac kao DOCUMENT_ACCEPTED, ispod), Case Evolution Engine
    # (services/case_evolution.py, registrovan za REVIEW_ACCEPTED) odlucuje
    # posledice -- za PRE-finalize potvrdu (uobicajen slucaj, predmet_id
    # jos ne postoji) genome_refresh/timeline_entry se bezbedno preskacu
    # (nema predmeta jos), samo review_confirmation_audit stvarno radi; za
    # POST-finalize ispravku (already_finalized=True) sve tri posledice
    # rade -- tacno founder-ov sopstveni primer "Review Accepted -> Genome
    # -> Timeline -> Audit".
    # Program Phoenix, Mission 005 (LIVINGSYS-DEBT-010): this used to emit REVIEW_ACCEPTED
    # unconditionally, even when result["review_resolved_now"] was False (a genuine retry/
    # double-click -- resolve_review()'s own .is_("resolved_at","null") guard means the
    # underlying resolution was a safe no-op, but a NEW durable event still fired, triggering
    # a full new consequence chain: 2x genome_refresh (double GPT cost + spurious verzija
    # bump), a duplicate timeline_entry, and a duplicate review_confirmation_audit row).
    # Gating on review_resolved_now closes this at the point of emission -- no event, no
    # consequence chain, for a call that changed nothing.
    if result["review_resolved_now"]:
        try:
            from services.event_bus import EventType, emit_durable
            await emit_durable(
                EventType.REVIEW_ACCEPTED,
                uid,
                job.get("predmet_id"),
                {
                    "intake_job_id": job_id,
                    "prior_status": job.get("status"),
                    "job_status_advanced": result["job_status_advanced"],
                    "review_resolved_now": result["review_resolved_now"],
                    "trigger": "smart_intake_review_resolve",
                },
            )
        except Exception as _ee:
            # Fail-soft, matching DOCUMENT_ACCEPTED's own established pattern --
            # a lost REVIEW_ACCEPTED event means the audit trail/possible Genome
            # refresh for this confirmation don't fire, a real but non-fatal
            # degradation, never a reason to fail the response itself (the
            # actual review resolution above has already durably happened).
            logger.warning("[SMART_INTAKE] REVIEW_ACCEPTED durable event upis greška (non-fatal) job=%s: %s", job_id, _ee)

    return {"ok": True, "already_finalized": already_finalized, **result}


@router.post("/jobs/{job_id}/review/reject")
@limiter.limit("30/minute")
async def reject_job_review(job_id: str, request: Request, user: dict = Depends(get_current_user)):
    """Program Delta, Sprint 002 (2026-08-05) -- REVIEW_REJECTED-ova jedina
    ulazna kapija. Ranije nije postojala nijedna "odbij" akcija (Program
    Intake Sprint 004's INTAKE-012, blokirano na founder odluci) -- vidi
    shared/intake_documents.py::reject_review za punu kanonsku definiciju
    (sta se ponistava/ostaje/replanira/ulazi u audit).

    Namerno odbija odbijanje posle finalizacije (za razliku od accept-a,
    koji posle Sprint 002 i dalje radi post-finalize) -- rollback vec
    kreiranog predmeta/dokumenta je van opsega ovog sprinta (zahtevalo bi
    poslovnu odluku o tome sta raditi sa vec upisanim podacima), tako da se
    ovde eksplicitno odbija umesto da se cutke ne uradi nista."""
    uid = user["user_id"]
    supa = _get_supa()

    job_res = await asyncio.to_thread(
        lambda: supa.table("intake_jobs")
            .select("id, status, predmet_id")
            .eq("id", job_id)
            .eq("uploaded_by", uid)
            .maybe_single()
            .execute()
    )
    if not job_res or not job_res.data:
        raise HTTPException(status_code=404, detail="Posao nije pronađen.")
    job = job_res.data

    if job.get("predmet_id"):
        raise HTTPException(
            status_code=409,
            detail="Posao je već finalizovan — odbijanje provere više nije moguće (predmet je već kreiran).",
        )

    result = await intake_documents.reject_review(job_id, user.get("email", uid))

    # ── REVIEW_REJECTED — Program Delta, Sprint 002 (2026-08-05) ────────────
    # Program Phoenix, Mission 005 (LIVINGSYS-DEBT-010): same fix as resolve_job_review's own
    # -- gate on review_resolved_now so a genuine retry (already rejected) doesn't emit a 2nd
    # durable event / consequence chain.
    if result["review_resolved_now"]:
        try:
            from services.event_bus import EventType, emit_durable
            await emit_durable(
                EventType.REVIEW_REJECTED,
                uid,
                None,
                {
                    "intake_job_id": job_id,
                    "review_resolved_now": result["review_resolved_now"],
                    "job_status_rejected": result["job_status_rejected"],
                    "trigger": "smart_intake_review_reject",
                },
            )
        except Exception as _ee:
            logger.warning("[SMART_INTAKE] REVIEW_REJECTED durable event upis greška (non-fatal) job=%s: %s", job_id, _ee)

    return {"ok": True, **result}


@router.post("/entities/{entity_id}/correct")
@limiter.limit("60/minute")
async def correct_entity(
    entity_id: str,
    request: Request,
    corrected_value: str = Body(..., embed=True),
    reason: str = Body(default=None, embed=True),
    error_source: str = Body(default=None, embed=True),
    user: dict = Depends(get_current_user),
):
    """Proizvodni Definition of Done: "ispravka za deset sekundi." Original
    vrednost se NIKAD ne briše (corrected_value je dodatak, ne prepisivanje)
    — i piše se u intake_processing_outcomes sa user_corrected=true, jer je
    ovo tačno podatak koji founder eksplicitno traži za buduće podešavanje
    pragova/heuristika. `reason` je OPCIONO (Validation Sprint, drugi krug
    feedbacka) — "Datum presude nije rok za žalbu" je mnogo korisniji
    materijal od gole činjenice da je polje ispravljeno, ali obavezno polje
    bi pretvorilo 10-sekundnu ispravku u formular — namerno ostaje
    opciono. `error_source` je takođe OPCIONO (LEC feedback, treći krug,
    2026-07-15) — kategorička klasifikacija KOG SLOJA je kriv (ocr/parser/
    regex/heuristics/llm/ground_truth/human_annotation/unknown), isti
    vokabular kao evaluation/lec/ i evaluation/hall_of_shame/ anotacije,
    tako da se posle šest meseci realne upotrebe može agregirati "gde
    stvarno gubimo vreme" umesto da svaki correction_reason ostane
    slobodan tekst koji se ne može grupisati.

    Lambda Certification 002 (2026-08-06) -- ranije NIJEDNA ownership
    provera nije postojala ovde (API Penetration sweep, potvrdjeno): bilo
    koji autentifikovan korisnik je mogao ispraviti TUDJ extracted_entities
    red navodjenjem njegovog entity_id. Lanac vlasnistva ide
    extracted_entities.document_id -> intake_documents.intake_job_id ->
    intake_jobs.uploaded_by, isti obrazac kao review/resolve i
    review/reject iznad (.eq("uploaded_by", uid))."""
    supa = _get_supa()
    ent_res = await asyncio.to_thread(
        lambda: supa.table("extracted_entities")
            .select("id, document_id")
            .eq("id", entity_id)
            .maybe_single()
            .execute()
    )
    if not ent_res or not ent_res.data:
        raise HTTPException(status_code=404, detail="Stavka nije pronađena.")
    doc_id = ent_res.data.get("document_id")

    doc_res = await asyncio.to_thread(
        lambda: supa.table("intake_documents")
            .select("id, intake_job_id")
            .eq("id", doc_id)
            .maybe_single()
            .execute()
    )
    job_id = (doc_res.data if doc_res else None) or {}
    job_id = job_id.get("intake_job_id")

    job_res = await asyncio.to_thread(
        lambda: supa.table("intake_jobs")
            .select("id,predmet_id")
            .eq("id", job_id)
            .eq("uploaded_by", user["user_id"])
            .maybe_single()
            .execute()
    )
    if not job_res or not job_res.data:
        raise HTTPException(status_code=404, detail="Stavka nije pronađena.")

    try:
        result = await intake_documents.correct_entity(
            entity_id, corrected_value, user.get("email", user["user_id"]),
            reason=reason, error_source=error_source,
        )
    except ValueError:
        raise HTTPException(status_code=404, detail="Stavka nije pronađena.")

    # Program Intake Sprint 004 (2026-08-05) -- ranije NIJEDAN audit poziv
    # ovde (Fork A §5, potvrdjeno) -- ovo JESTE covekova odluka (menja
    # trajno stanje ekstrakcije), pa mora imati audit trag po Fazi 5.
    # correlation_id se automatski nasledjuje iz request-scoped konteksta
    # (log_action's default, isti middleware kao svuda drugde) -- nista
    # dodatno nije potrebno da bi provenance nastavak radio.
    try:
        from shared.audit_immutable import log_action
        asyncio.create_task(log_action(
            "entity_corrected",
            user_id=user["user_id"],
            resource_type="entity",
            resource_id=entity_id,
            ip=request.client.host if request.client else None,
            metadata={"entity_type": result["entity_type"], "reason": reason},
        ))
    except Exception as ae:
        logger.warning("[SMART_INTAKE] entity_corrected audit log greška: %s", ae)

    if job_res.data.get('predmet_id'):
        from shared.beni import refresh_matter
        projection=await refresh_matter(supa,user['user_id'],job_res.data['predmet_id'])
        if projection['status']!='DISABLED':result['beni_sync']=projection['status']
    return result


class VrstaReq(BaseModel):
    vrsta: str = Field(..., max_length=40)
    # Vrsta koju je advokat VIDEO. Upis prolazi samo ako je i dalje ta (CAS): novija ispravka iz drugog
    # prozora ne sme biti tiho pregažena.
    prethodna: str = Field(..., max_length=40)


@router.post("/documents/{document_id}/vrsta")
@limiter.limit("30/minute")
async def ispravi_vrstu_dokumenta(document_id: str, request: Request, body: VrstaReq,
                                  user: dict = Depends(get_current_user)):
    """QA-02 — advokat menja vrstu JEDNOG dokumenta pre prikačivanja predmetu.

    Vlasništvo kao `entities/{id}/correct`: intake_documents.intake_job_id → intake_jobs.uploaded_by. Za vreme
    upisa ispravka drži postojeće zauzeće finalizacije (`claim_intake_finalize`), pa prikačivanje ne može da
    pročita staru vrstu dok se nova upisuje. Posle prikačivanja vrsta se menja u predmetu
    (POST /api/evidence/predmeti/{predmet_id}/dokumenti/{id}/vrsta), ne ovde.

    Uspeh se prijavljuje tek kad su upisani vrsta, zapis ljudske odluke i audit. Ako bilo koji od poslednja
    dva padne, vrsta se vraća na prethodnu (CAS) i odgovor je 503."""
    if body.vrsta not in DOCUMENT_TYPES:
        raise HTTPException(status_code=422, detail="Nepoznata vrsta dokumenta.")
    uid = user["user_id"]
    supa = _get_supa()

    doc_res = await asyncio.to_thread(
        lambda: supa.table("intake_documents").select("id, intake_job_id, document_type, classification_confidence")
            .eq("id", document_id).maybe_single().execute()
    )
    doc = doc_res.data if doc_res else None
    job = None
    if doc:
        job_res = await asyncio.to_thread(
            lambda: supa.table("intake_jobs").select("id, status, predmet_id, assimilation_complete")
                .eq("id", doc["intake_job_id"]).eq("uploaded_by", uid).maybe_single().execute()
        )
        job = job_res.data if job_res else None
    if not doc or not job:
        raise HTTPException(status_code=404, detail="Dokument nije pronađen.")
    job_id = job["id"]
    if job.get("predmet_id") or job.get("assimilation_complete"):
        raise HTTPException(status_code=409, detail="Dokument je već prikačen predmetu — vrstu ispravite u predmetu.")
    if job.get("status") not in ("completed", "awaiting_review"):
        raise HTTPException(status_code=409, detail="Dokument još nije obrađen ili je odbijen — vrsta se ne može menjati.")

    # Deterministička veza ispravke sa dokumentom (nikad naziv fajla): segment dokumenta, ili nesegmentiran posao.
    segment = await intake_segments.get_segment_for_document(document_id)
    if not segment and await intake_segments.get_segments_for_job(job_id):
        raise HTTPException(status_code=409, detail="Dokument se ne može pouzdano povezati sa delom otpremljenog fajla — ispravka nije upisana.")

    claimed = await intake_queue.claim_finalize(job_id)
    if not claimed:
        raise HTTPException(status_code=409, detail="Prikačivanje ovog dokumenta je u toku. Sačekajte i osvežite prikaz.")
    try:
        if claimed.get("predmet_id"):
            raise HTTPException(status_code=409, detail="Dokument je već prikačen predmetu — vrstu ispravite u predmetu.")
        stara = doc["document_type"]
        if stara == body.vrsta:
            # Ponovljen klik ili ista vrednost: ništa se ne upisuje.
            return {"ok": True, "document_id": document_id, "vrsta": stara, "promenjeno": False}
        if stara != body.prethodna:
            raise HTTPException(status_code=409, detail="Vrsta je u međuvremenu promenjena. Osvežite prikaz i ponovite izbor.")
        if not await intake_documents.ispravi_vrstu(document_id, body.vrsta, body.prethodna):
            raise HTTPException(status_code=409, detail="Vrsta je u međuvremenu promenjena. Osvežite prikaz i ponovite izbor.")

        zapisano = False
        try:
            await intake_documents.write_processing_outcome(
                intake_job_id=job_id, document_type=body.vrsta, ocr_confidence=None,
                entity_confidence={"document_type": doc.get("classification_confidence")}, processing_time_ms=0,
                user_corrected=True, fields_corrected=[intake_documents.POLJE_VRSTE],
                correction_reason=f"document_type: {stara} -> {body.vrsta}", error_source=None,
                raise_on_error=True, segment_id=segment["id"] if segment else None,
            )
            from shared.audit_immutable import log_action
            zapisano = bool(await log_action(
                "dokument_vrsta_ispravljena", user_id=uid, resource_type="intake_documents", resource_id=document_id,
                ip=request.client.host if request.client else None,
                metadata={"staro": stara, "novo": body.vrsta, "intake_job_id": job_id, "faza": "pre_prikacivanja"},
            ))
        except Exception as exc:
            logger.warning("[SMART_INTAKE] zapis ispravke vrste neuspešan dok=%s: %s", document_id[:8], type(exc).__name__)
        if not zapisano:
            vraceno = await _vrati_vrstu(document_id, body.vrsta, stara)
            if vraceno:
                raise NamerniHTTPException(status_code=503, detail="Ispravka vrste nije sačuvana: zapis o promeni nije upisan. Vrsta je ostala prethodna.")
            raise NamerniHTTPException(status_code=503, detail="Ishod ispravke nije poznat: vrsta je možda promenjena bez zapisa o promeni. Osvežite prikaz i proverite vrstu.")
        logger.info("[SMART_INTAKE] vrsta dokumenta ispravljena dok=%s %s -> %s", document_id[:8], stara, body.vrsta)
        return {"ok": True, "document_id": document_id, "vrsta": body.vrsta, "prethodna": stara, "promenjeno": True}
    finally:
        await _oslobodi_zauzece(job_id, claimed["finalizing_at"])


async def _vrati_vrstu(document_id: str, nova: str, stara: str) -> bool:
    try:
        return await intake_documents.ispravi_vrstu(document_id, stara, nova)
    except Exception as exc:
        logger.error("[SMART_INTAKE] vraćanje vrste neuspešno dok=%s: %s", document_id[:8], type(exc).__name__)
        return False


@router.get("/admin/health")
@limiter.limit("30/minute")
async def intake_health(request: Request, user: dict = Depends(_require_founder)):
    """Operativna vidljivost (Faza 0 Definition of Done) — queue depth,
    najstariji pending, failed/retrying, outbox backlog, worker heartbeat-ovi.
    Sve IZVEDENO u letu (SQL view-ovi), nikad zaseban stored red."""
    queue_metrics, outbox_metrics, heartbeats = await asyncio.gather(
        intake_queue.get_queue_metrics(),
        intake_queue.get_outbox_metrics(),
        intake_queue.get_worker_heartbeats(),
    )
    return {
        "queue": queue_metrics,
        "outbox": outbox_metrics,
        "workeri": heartbeats,
    }


@router.get("/admin/accuracy")
@limiter.limit("30/minute")
async def intake_accuracy(request: Request, user: dict = Depends(_require_founder)):
    """Validation Sprint (founder, 2026-07-15) — Office Accuracy Dashboard.
    Ovo su OPERATIVNI KPI-jevi iz stvarne upotrebe (OCR uspešnost, review
    polja po dokumentu, stopa ispravki, LLM fallback %, vreme obrade) —
    NIJE isto što i tačnost naspram ground truth-a, za to postoji
    scripts/intake_accuracy_benchmark.py protiv evaluation/lec/. Iskreno
    prazno stanje ispod praga uzorka, nikad izmišljen broj koji izgleda
    precizan a nije (isti princip kao Revenue Intelligence)."""
    from shared.intake_accuracy import get_office_accuracy_kpis
    return await get_office_accuracy_kpis()


# ─── Finalize: Smart Intake job → stvaran predmet ──────────────────────────────
# Founder direktiva (2026-07-16): "Iz dokumenta" mora da zavrsi kreiranjem
# STVARNOG predmeta, ne samo prikazom klasifikacije. Faza 1A migracija
# (074) je namerno ostavila dokument nepovezan sa predmet_id — ovaj
# endpoint je tacka gde se ta veza konacno pravi, tek kad advokat potvrdi.

_DOC_TYPE_LABELS = {
    "lawsuit": "tužba", "response": "odgovor na tužbu", "appeal": "žalba",
    "judgment": "presuda", "contract": "ugovor", "invoice": "faktura",
    "power_of_attorney": "punomoćje", "evidence": "dokaz", "email": "email",
    "court_decision": "sudska odluka", "enforcement": "izvršenje",
    "legal_opinion": "pravno mišljenje", "other": "dokument",
}

_DEADLINE_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DEADLINE_DATE_SR_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")


def _deadline_to_iso(value: str) -> Optional[str]:
    """shared/intake_extract.py::extract_deadline reuse-uje uploaded_doc/
    deadline_parser.py, koji vraća 'konkretan_datum' u DD.MM.YYYY formatu
    (srpska konvencija za prikaz) — NE ISO. Otkriveno 2026-07-16 pravim
    end-to-end testom: prvobitna verzija ovog fajla je prihvatala samo
    YYYY-MM-DD i cutke odbacivala svaki stvaran rok."""
    if not value:
        return None
    iso = None
    if _DEADLINE_DATE_RE.match(value):
        iso = value
    else:
        m = _DEADLINE_DATE_SR_RE.match(value)
        if m:
            dd, mm, yyyy = m.groups()
            iso = f"{yyyy}-{mm}-{dd}"
    if iso is None:
        return None
    # N03: oblik nije dovoljan -- "31.02.2025" prolazi regex, a nije datum.
    try:
        date.fromisoformat(iso)
    except ValueError:
        return None
    return iso


def _citati_nesporni(fraze: list, broj_obaveza: int, datum_iso: str) -> bool:
    """S10: rečenica iz dokumenta sme da bude naziv roka samo kad je jasno KOJA je: model je za taj datum dao isto
    onoliko obaveza koliko tekst ima dokaznih rečenica, rečenice se međusobno razlikuju i svaka sadrži sam datum
    (`obaveze_po_datumu` daje prvih 160 znakova reda — dugačak ili prelomljen red ne sme da imenuje pogrešnu obavezu).
    Inače ostaje raniji naziv sa rednim brojem: bez 144 je on deo identiteta, pa dve obaveze ne smeju dobiti isti naziv."""
    if not fraze or len(fraze) != broj_obaveza or len({c for _, c in fraze}) != len(fraze):
        return False
    g, m, d = (int(x) for x in datum_iso.split("-"))
    datum = re.compile(rf"(?<!\d)0?{d}\s*\.\s*0?{m}\s*\.\s*{g}(?!\d)")
    return all(datum.search(c or "") for _, c in fraze)


async def _rok_iz_dokumenta(
    supa, *, predmet_id: str, uid: str, job: dict, job_id: str,
    value_map: dict, meta_map: dict, tip_labela: str, vec_upisano: set, redni: int = 1,
    kljuc: Optional[str] = None, pokriven: bool = False, dokument_id: Optional[str] = None,
    naslov: Optional[str] = None,
) -> dict:
    """Rok iz JEDNOG dokumenta otpremanja -> nepotvrdjen kandidat u hronologiji.

    N03-FD1: ranije je finalize citao rok SAMO iz prvog dokumenta
    (`per_doc_meta_maps[0]`), pa je rok drugog dokumenta tiho nestajao. Sada se
    ista pravila (prag, provera duplikata, razlog neupisa) primenjuju na svaki
    dokument zasebno. Dva razlicita datuma se NE razresavaju: sistem nema dokaz
    da li su ista obaveza, pa svaki ostaje zaseban kandidat, a odgovor to kaze.

    Vraca `{datum_iso, dodat, razlog}`; `datum_iso` je konkretan datum NADJEN u
    dokumentu (i kad nije upisan), `None` kad ga nema.
    """
    # ── Rok (ako je deadline izvučen sa dovoljnom pouzdanošću) ──────────────
    #
    # BLK-1, drugi sloj odbrane. Prvi sloj (shared/intake_extract.py::
    # extract_deadline) više ne proglašava običan datum rokom. Ovaj sloj
    # postoji zato što je docstring iznad ("ako je izvučen sa dovoljnom
    # pouzdanošću") do 2026-08-24 bio NETAČAN: pouzdanost se ovde nije
    # čitala uopšte — `value_map` je nije ni nosio — pa je svaka vrednost
    # koja se dala pretvoriti u ISO datum završavala u kalendaru advokata.
    #
    # Upis se sada dešava samo kad je ispunjen bar jedan uslov:
    #   • pouzdanost ≥ AUTO_ACCEPT_THRESHOLD (isti prag koji već odlučuje
    #     šta ide u review queue — jedan prag, jedna istina), ili
    #   • advokat je vrednost ispravio ili izričito pregledao.
    # Sve ostalo ostaje vidljivo u `GET /jobs/{id}` kao kandidat sa svojom
    # pouzdanošću, ali NE postaje obaveza u kalendaru.
    rok_dodat = False
    rok_preskocen_razlog = None
    deadline_iso = _deadline_to_iso(value_map.get("deadline") or "")
    _dl_meta = meta_map.get("deadline") or {}
    _dl_conf = _dl_meta.get("confidence")
    _dl_potvrdjen = bool(_dl_meta.get("potvrdio_covek"))
    _dl_dovoljan = _dl_potvrdjen or (
        _dl_conf is not None and float(_dl_conf) >= intake_documents.AUTO_ACCEPT_THRESHOLD
    )
    if (value_map.get("deadline") or "").strip() and not deadline_iso:
        # N03: izraz roka JESTE pronadjen ("7 dana", nemoguc datum), ali nema
        # konkretnog kalendarskog datuma -- ne racuna se i ne upisuje, ali se
        # to KAZE; inace izgleda isto kao dokument bez roka.
        rok_preskocen_razlog = "bez_konkretnog_datuma"
    if deadline_iso and not _dl_dovoljan:
        rok_preskocen_razlog = "niska_pouzdanost"
        logger.info(
            "[SMART_INTAKE] rok NIJE upisan (pouzdanost=%s < %s, bez ljudske potvrde) predmet=%s job=%s",
            _dl_conf, intake_documents.AUTO_ACCEPT_THRESHOLD, predmet_id, job_id,
        )
    # BLK-1 / TEST J: isti dokument obrađen dva puta pravio je DVA identična
    # roka u istom predmetu. Dedup na otpremanju (`already_submitted`) hvata
    # samo ponovno slanje PRE finalizacije — posle nje isti sadržaj dobija
    # nov `job_id` i prolazi ovuda ponovo. Rok je obaveza advokata; ista
    # obaveza upisana dvaput je isti oblik lažne informacije kao izmišljen
    # rok, samo tiši.
    # BA05 (OBLIGATION_IDENTITY_CONTRACT): identitet je `kljuc` (sadržaj dokumenta + datum + dokazna fraza, pozivalac
    # ga računa) — ne ime fajla ni broj redova. Postoji kad je ključ već u predmetu (`vec_upisano` nosi i ključeve iz
    # baze), kad zatečen red bez ključa jednoznačno pokriva istu obavezu (`pokriven`), ili kad baza odbije upis (23505).
    _rok_dogadjaj = f"Rok iz dokumenta ({tip_labela})"
    if naslov:
        # S10: obaveza dokazana rečenicom dokumenta nosi TU rečenicu (isti naslov kao `shared.rokovi::uskladi_rokove_iz_izvora`,
        # uz oznaku OCR-a). Ranije su dva roka istog dana bila „(vrsta dokumenta)“ i „… — 2. rok sa istim datumom“: advokat
        # u Danas nije mogao da zna koju obavezu potvrđuje.
        _rok_dogadjaj = naslov
    elif redni > 1:
        # BA-01: druga obaveza ISTOG datuma iz istog dokumenta — vidljivo zaseban kandidat, ne duplikat.
        _rok_dogadjaj += f" — {redni}. rok sa istim datumom"
    nadjen_iso = deadline_iso
    _identitet = kljuc or (deadline_iso, _rok_dogadjaj)   # bez ključa (144 nije primenjena): samo isto otpremanje
    if deadline_iso and _dl_dovoljan and (pokriven or _identitet in vec_upisano):
        rok_preskocen_razlog = "vec_postoji"
        deadline_iso = None
    if deadline_iso and _dl_dovoljan:
        try:
            await asyncio.to_thread(
                lambda: supa.table("predmet_hronologija").insert({
                    "predmet_id": predmet_id,
                    "user_id":    uid,
                    # BLK-1: raniji naziv je bio "Rok — {tip_labela}", gde je
                    # `tip_labela` TIP DOKUMENTA. U kalendaru je to čitano kao
                    # vrsta roka ("Rok — ugovor"), što je tvrdnja koju sistem
                    # nema čime da potkrepi. Sada naziv kaže tačno ono što
                    # sistem zna: rok pronađen U dokumentu tog tipa. Isti
                    # izraz koji provera duplikata iznad koristi — jedan
                    # naziv, jedno mesto, inače dedup gleda drugu vrednost
                    # nego što se upisuje.
                    "dogadjaj":   _rok_dogadjaj,
                    "datum":      deadline_iso,
                    "datum_iso":  deadline_iso,
                    "vaznost":    "važan",
                    "akter":      "Smart Intake",
                    # migracija 127 — W-SMARTINTAKE: rok je AI-
                    # ekstrahovan iz dokumenta. Advokat je kliknuo
                    # "Kreiraj predmet", ali OVAJ rok nikad nije video
                    # -- klasifikacija ide po tvorcu SADRZAJA, ne po
                    # kliku.
                    "izvor":      _IZVOR.IZVOR_AI_AUTONOMOUS,
                    # BLK-1 / provenance: kolona postoji od početka i ostajala
                    # je NULL, pa advokat nije imao odgovor na pitanje "odakle
                    # ovaj rok?". Naziv izvornog fajla je jedini podatak koji je
                    # na ovom mestu već dostupan i koji taj odgovor daje.
                    "dokument_naziv": job.get("original_filename") or None,
                    # N03-FD7: bez `vrsta` red nije rok ni za jedan pregled (V2 Danas, Case Actions
                    # Rule 6, stanje odluke u spisu predmeta) -- kandidat je bio NEVIDLJIV advokatu
                    # koji jedini sme da ga potvrdi. Izjavljuje se samo VRSTA (rok iz dokumenta);
                    # `stanje` se NE upisuje -- dok covek ne odluci, rok je nepotvrdjen (audit lanac).
                    # Pre migracije 129 fragment je prazan i upis radi kao ranije.
                    **_IZVOR.oznake(vrsta=_IZVOR.VRSTA_ROK, supa=supa),
                    # BA05 (144): UNIQUE (predmet_id, obaveza_kljuc) — ista obaveza ne može dvaput ni između procesa.
                    **({"obaveza_kljuc": kljuc} if kljuc else {}),
                    # BA05: stvarni dokument predmeta (ime fajla nije identitet — dva `scan.pdf`).
                    **({"dokument_id": dokument_id} if dokument_id else {}),
                }).execute()
            )
            rok_dodat = True
            vec_upisano.add(_identitet)
        except Exception as exc:
            if kljuc and _IZVOR.je_sukob_kljuca(exc):
                vec_upisano.add(_identitet)
                return {"datum_iso": nadjen_iso, "dodat": False, "razlog": "vec_postoji"}
            # N03: pad upisa nije odsustvo roka -- razlog to razlikuje.
            rok_preskocen_razlog = "upis_nije_uspeo"
            logger.warning("[SMART_INTAKE] rok insert greška (non-fatal) predmet=%s: %s", predmet_id, exc)
    return {"datum_iso": nadjen_iso, "dodat": rok_dodat, "razlog": rok_preskocen_razlog}


async def _create_new_predmet_from_value_map(
    uid: str, body: "FinalizeReq", value_map: dict, tip_labela: str, job: dict, case_number: Optional[str],
) -> tuple[str, str]:
    """Builds the naziv/opis exactly as finalize_intake_job always has, and
    now additionally persists `broj_predmeta` (migration 094, Program Intake
    Sprint 006) when Ownership Resolution extracted one -- this is what lets
    a LATER incoming document auto-attach to this same case instead of
    unconditionally creating a duplicate (shared/case_assimilation.py::
    resolve_case_ownership). Returns (predmet_id, naziv)."""
    # V2 attaches the original first; structured facts require their own
    # atomic field decision, never a confidence-derived confirmation.
    from shared.case_taxonomy import validate as validate_taxonomy
    taxonomy = validate_taxonomy(body.model_dump(exclude_none=True))
    if body.reviewed_fields_only:
        value_map = {}
        case_number = None
    if body.naziv and body.naziv.strip():
        naziv = body.naziv.strip()[:200]
    elif value_map.get("plaintiff") and value_map.get("defendant"):
        naziv = f"{value_map['plaintiff']} protiv {value_map['defendant']}"[:200]
    elif value_map.get("case_number"):
        naziv = f"Predmet {value_map['case_number']}"[:200]
    elif job.get("original_filename"):
        naziv = Path(job["original_filename"]).stem[:200]
    else:
        naziv = f"Predmet iz dokumenta ({tip_labela})"

    opis_delovi = [f"Kreirano iz dokumenta ({tip_labela}) putem Smart Intake."]
    if value_map.get("case_number"):
        opis_delovi.append(f"Broj predmeta: {value_map['case_number']}")
    if value_map.get("court"):
        opis_delovi.append(f"Sud/organ: {value_map['court']}")
    if value_map.get("judge"):
        opis_delovi.append(f"Sudija: {value_map['judge']}")
    if value_map.get("law_cited"):
        opis_delovi.append(f"Zakon: {value_map['law_cited']}")
    if value_map.get("amount"):
        opis_delovi.append(f"Iznos: {value_map['amount']}")

    supa = _get_supa()
    novi_id = _id_predmeta_posla(job["id"])
    try:
        pred_r = await asyncio.to_thread(
            lambda: supa.table("predmeti").insert({
                "id":      novi_id,
                "user_id": uid,
                "naziv":   naziv,
                "opis":    "\n".join(opis_delovi),
                "tip":     "opsti",
                "status":  "aktivan",
                "broj_predmeta": case_number,
                **taxonomy,
            }).execute()
        )
    except Exception as exc:
        if "23505" not in str(exc) and "duplicate key" not in str(exc).lower():
            raise
        # Predmet ovog posla već postoji (drugi proces ili raniji pokušaj čiji je odgovor izgubljen) — isti predmet.
        postojeci = await asyncio.to_thread(
            lambda: supa.table("predmeti").select("*")
                .eq("id", novi_id).eq("user_id", uid).limit(1).execute()
        )
        if not postojeci.data or postojeci.data[0].get("brisanje_zapoceto"):
            raise HTTPException(status_code=409, detail="Predmet ovog dokumenta nije dostupan; osvežite stanje dokumenta.")
        if any(postojeci.data[0].get(k) != v for k,v in taxonomy.items()):
            raise HTTPException(409, "Podaci ranije otvorenog predmeta se razlikuju. Proverite ga pre izmene.")
        return postojeci.data[0]["id"], postojeci.data[0].get("naziv") or naziv
    if not pred_r.data:
        raise HTTPException(status_code=500, detail="Kreiranje predmeta nije uspelo.")
    return pred_r.data[0]["id"], naziv


class ApplyFieldsReq(BaseModel):
    expected: dict
    confirmed: list[dict] = Field(min_length=1, max_length=5)
    replace: list[str] = Field(default_factory=list, max_length=5)


@router.get("/jobs/{job_id}/fields")
async def preview_confirmed_fields(job_id: str, user: dict = Depends(get_current_user)):
    _require_night01()
    from shared.intake_field_review import field_review
    return await field_review(_get_supa(), user["user_id"], job_id)


@router.post("/jobs/{job_id}/fields")
@limiter.limit("30/minute")
async def apply_confirmed_fields(job_id: str, body: ApplyFieldsReq, request: Request,
                                 user: dict = Depends(get_current_user)):
    _require_night01()
    from shared.intake_field_review import field_review
    return await field_review(_get_supa(), user["user_id"], job_id,
                              expected=body.expected, confirmed=body.confirmed, replace=body.replace)


class FinalizeReq(BaseModel):
    reviewed_fields_only: bool = False  # old clients retain their contract
    postupak: Optional[str] = Field(default=None, max_length=40)
    oblast: Optional[str] = Field(default=None, max_length=100)
    zahtev: Optional[str] = Field(default=None, max_length=160)
    faza: Optional[str] = Field(default=None, max_length=100)
    nasa_stranka_ime: Optional[str] = Field(default=None, max_length=300)
    nasa_stranka_uloga: Optional[str] = Field(default=None, max_length=40)
    naziv: Optional[str] = Field(default=None, max_length=200)
    klijent_strana: Optional[str] = Field(default=None, max_length=20)  # "plaintiff" | "defendant" | None
    klijent_ime_override: Optional[str] = Field(default=None, max_length=200)
    # Zero-Touch Case investigation (2026-08-03, BETA-002/Scenario B): before
    # this field existed there was NO way to finalize a second document into
    # a case a prior finalize call already created -- every finalize always
    # inserted a new `predmeti` row. A lawyer uploading N documents for one
    # client (the batch-upload contract already returns one job_id per file)
    # got N separate cases, not one organized case, with no merge feature to
    # recover afterward. Passing predmet_id attaches this job's document to
    # an already-finalized case instead of creating a new one.
    predmet_id: Optional[str] = Field(default=None, max_length=64)
    # A pre-existing explicit per-event task bypasses defaults, never permissions.
    use_preparation_rules: bool = True


def _compute_finalize_wait_s(job: dict) -> Optional[float]:
    """Faza 2.1 (90-dnevni plan, 2026-07-18) — sekunde izmedju job.completed_at
    i trenutka finalize poziva. None ako completed_at nedostaje (ne
    pretpostavlja 0 — odsustvo podatka nije isto sto i trenutna finalizacija)."""
    completed_at_raw = job.get("completed_at")
    if not completed_at_raw:
        return None
    try:
        from datetime import datetime, timezone
        completed_dt = datetime.fromisoformat(completed_at_raw.replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - completed_dt).total_seconds()
    except Exception:
        return None


def _count_corrected_entities(entities: list[dict]) -> int:
    """Faza 2.1 — broj entiteta gde je advokat stvarno promenio vrednost pre
    finalize-a (corrected_value postavljen I razlicit od originalnog value),
    ne samo pregledan (reviewed)."""
    return sum(
        1 for e in entities
        if e.get("corrected_value") and e.get("corrected_value") != e.get("value")
    )


@router.post("/jobs/{job_id}/finalize")
@limiter.limit("20/minute")
async def finalize_intake_job(
    job_id: str,
    request: Request,
    body: FinalizeReq,
    user: dict = Depends(get_current_user),
    background_tasks: BackgroundTasks = None,
):
    """Thin HTTP-rate-limited wrapper — see `_finalize_intake_job_core`'s own
    docstring for the actual logic. Program Omega, Master Sprint 001
    (2026-08-06): this function used to BE the whole implementation; split
    into a decorated wrapper + an undecorated core so
    `finalize_intake_jobs_batch` (below) can call the core directly for up
    to 1000 jobs in one request without each call counting against THIS
    endpoint's own 20/minute limit (slowapi's `@limiter.limit` genuinely
    checks/increments its counter on every call to the decorated function,
    not just requests routed through Starlette — confirmed by reading
    `shared/rate.py` and slowapi's own `Limiter._check_request_limit`
    before choosing this design over looping the decorated function
    directly, which would have started failing with 429s partway through
    any batch bigger than 20). Pure extraction — zero logic changed."""
    result=await _finalize_intake_job_core(job_id, request, body, user)
    # Preserve the existing internal/direct-call finalize contract. FastAPI
    # injects the real response scheduler for HTTP; do not invent a collector
    # whose preparation callbacks an internal legacy caller never executes.
    if background_tasks is None:return result
    if result.get('ok'):
        from shared.preparation_rules import record_linkage
        await record_linkage(_get_supa(),user['user_id'],job_id,result)
        from shared.beni import refresh_matter
        projection=await refresh_matter(_get_supa(),user['user_id'],result.get('predmet_id'))
        if projection['status']!='DISABLED':result['beni_sync']=projection['status']
    # A retry can resume the authoritative earlier attachment in another matter.
    # Preserve that existing result; never dispatch the requested matter's rule
    # against a document which was actually attached elsewhere.
    if body.predmet_id and body.predmet_id == result.get('predmet_id') and body.use_preparation_rules and result.get('ok'):
        from routers.multi_agent import AgentReq,run_agent
        selected=await run_agent(AgentReq(task='',predmet_id=body.predmet_id,prijem_jobovi=[job_id]),request,user=user,background_tasks=background_tasks)
        result['preparation']=selected
    return result


# ─── S6: identitet i trajnost NEW_CLIENT_LINKED dogadjaja ────────────────────
#
# Dogadjaj NIJE "klijent je povezan sa predmetom" -- to je bio pogresan naziv.
# Payload nosi PAR imena (nase + protivnicko), a posledica zove
# `_run_conflict_check` sa imenima kao ulazom. CI-RED-002
# (2026-08-08) je dokazao da `klijent_id` sme biti None: provera sukoba treba
# IME, ne vezu. Zato dogadjaj mora prezivetii neuspeh vezivanja.
#
# Poslovni identitet je `job_id`, dokazano kodom: postoji tacno JEDAN emit sajt,
# cuvan sa `if klijent_ime:`, unutar `if not resuming:`; batch zove ovo jezgro
# po poslu. Dakle jedan posao proizvodi najvise jedan takav dogadjaj.
# `intake_jobs.id` je UUID PK, vezan za tenant preko `uploaded_by`, i isti je
# kroz retry, crash i resume.
#
# Odbaceno: (predmet_id, klijent_id) -- `klijent_id` sme biti NULL.
# Odbaceno: (predmet_id, normalizovano_ime) -- identitet bi zavisio od
# normalizatora, a on se menja; promena bi razbila idempotenciju unazad.
#
# Namespace je fiksan i NE SME se menjati: promena bi svim buducim dogadjajima
# dala nov identitet i ponistila idempotenciju u odnosu na vec upisane redove.
_NS_VINDEX_EVENTS = _uuid.UUID("6f5e1b3a-0000-4000-8000-000000000000")

# Koliko puta pokusati trajni upis pre nego sto se prizna neuspeh. Retry je
# bezbedan ISKLJUCIVO zato sto identitet postoji: bez njega bi drugi pokusaj
# napravio drugi poslovni dogadjaj, drugu COI posledicu i drugi alarm
# (izmereno: 2 dogadjaja -> 2 alarma). Isti obrazac kao PREDMET_KREIRAN
# (api.py, BLACKSWAN-HIGH-008).
_COI_EMIT_POKUSAJA = 3


def _new_client_linked_event_id(job_id: str) -> str:
    """Stabilan poslovni identitet dogadjaja, deterministicki iz `job_id`."""
    return str(_uuid.uuid5(_NS_VINDEX_EVENTS, "NewClientLinked:%s" % job_id))


# OCR001: ishod prikačivanja posla predmetu, isti rečnik u odgovoru finalize-a, u paketu i u GET /jobs/{id}.
# „POTPUNO“/„PRIKACENO“ znači: svaki dokument posla ima red u `predmet_dokumenti` ovog predmeta, koji je baza
# vratila posle upisa (ili je već postojao). Sve drugo je nepotpuno, i to se kaže.
PRIKACIVANJE_POTPUNO, PRIKACIVANJE_DELIMICNO, PRIKACIVANJE_NIJE = "POTPUNO", "DELIMICNO", "NIJE_PRIKACENO"


def _stanje_prikacivanja(job: dict) -> str:
    """Stanje prikačivanja za prikaz, isključivo iz trajnog reda posla (ne iz poslednjeg odgovora klijentu).

    PRIKACENO — završeno i potvrđeno. U_TOKU — sveže zauzeće: pokušaj radi ili je upravo prekinut; novi pokušaj
    se odbija dok zauzeće ne zastari (`intake_queue.FINALIZE_ZASTAREVA_S`). NEPOTPUNO — predmet je izabran, ali nije
    svaki dokument potvrđen u njemu; ponovni pokušaj nastavlja u ISTI predmet. NIJE_PRIKACENO — nijedan predmet."""
    if job.get("predmet_id") and job.get("assimilation_complete"):
        return "PRIKACENO"
    zauzeto = job.get("finalizing_at")
    if zauzeto:
        try:
            od = datetime.fromisoformat(str(zauzeto).replace("Z", "+00:00"))
            if od.tzinfo is None:
                od = od.replace(tzinfo=timezone.utc)
            if (datetime.now(timezone.utc) - od).total_seconds() < intake_queue.FINALIZE_ZASTAREVA_S:
                return "U_TOKU"
        except ValueError:
            return "U_TOKU"            # nečitljiv trenutak: ne tvrditi da je slobodno
    return "NEPOTPUNO" if job.get("predmet_id") else PRIKACIVANJE_NIJE


async def _oslobodi_zauzece(job_id: str, finalizing_at) -> None:
    """CAS na trenutak zauzeća: oslobađa samo SVOJE zauzeće (tuđe, novije ostaje), pa je bezbedno pozvati i kad je
    grana već oslobodila zauzeće ili kad je posao u međuvremenu preuzet."""
    try:
        await asyncio.to_thread(
            lambda: _get_supa().table("intake_jobs").update({"finalizing_at": None})
                .eq("id", job_id).eq("finalizing_at", finalizing_at).execute()
        )
    except Exception as exc:
        logger.error("[SMART_INTAKE] oslobađanje zauzeća neuspešno job=%s (ponovo obradiv posle zastarevanja): %s",
                     job_id[:8], type(exc).__name__)


# OCR001 (konkurentna finalizacija): zauzeće se preuzima kad je starije od FINALIZE_ZASTAREVA_S, a prvi proces tada
# još može da radi. Dokazano (tests/test_ocr001_konkurentna_finalizacija.py): A i B nad istim poslom upisivali su
# isti dokument dvaput (drugi upis dobija sledeći redni_broj), sa dva događaja dokaza, a B je prijavljivao uspeh.
# Završni CAS je otkrivao gubitak tek POSLE upisa. Zato se zauzeće potvrđuje PRE svakog nepovratnog upisa.
REZERVA_ZAUZECA_S = 30
_sat = time.monotonic


async def _potvrdi_zauzece(supa, job_id: str, claimed: dict, zauzece: dict) -> None:
    """Dokaz da ovaj proces i dalje drži zauzeće posla, neposredno pre nepovratnog upisa.

    `zauzece["od"]` je monotoni sat zabeležen PRE poziva koji je zauzeće dodelio; baza ga je dodelila kasnije, pa
    zauzeće važi najmanje do `od + FINALIZE_ZASTAREVA_S`. Dok je proteklo vreme manje od roka umanjenog za rezervu,
    niko drugi nije mogao da ga preuzme — bez oslanjanja na sat baze. Kad je rezerva potrošena, zauzeće se obnavlja:
    CAS oslobađanje sopstvenog tokena, pa novo zauzeće. Svako tuđe zauzeće u međuvremenu promenilo je token, pa CAS
    ne pogađa red i proces odustaje pre upisa (409). Preostali prozor: upis poslat dok je zauzeće važilo, a koji
    „visi“ duže od rezerve — taj može da zatvori samo jedinstven indeks baze (predlog migracije 138)."""
    if _sat() - zauzece["od"] < intake_queue.FINALIZE_ZASTAREVA_S - REZERVA_ZAUZECA_S:
        return
    od = _sat()
    oslobodjen = await asyncio.to_thread(
        lambda: supa.table("intake_jobs").update({"finalizing_at": None})
            .eq("id", job_id).eq("finalizing_at", zauzece["finalizing_at"]).execute()
    )
    novo = await intake_queue.claim_finalize(job_id) if oslobodjen.data else None
    if not novo:
        logger.warning("[SMART_INTAKE] finalize job=%s izgubio zauzeće pre upisa -- odustajem bez upisa.", job_id[:8])
        raise HTTPException(
            status_code=409,
            detail="Prikačivanje je preuzeo drugi pokušaj. Ovaj pokušaj nije ništa upisao; osvežite stanje dokumenta.",
        )
    claimed["finalizing_at"] = zauzece["finalizing_at"] = novo["finalizing_at"]
    zauzece["od"] = od


async def _finalize_intake_job_core(
    job_id: str,
    request: Request,
    body: FinalizeReq,
    user: dict,
    *,
    emit_document_accepted: bool = True,
):
    """OCR001 — granica greške oko jezgra finalizacije.

    Incident (QA predmet, 2026-10-12): posao `completed`, `predmet_id` NULL, `finalizing_at` postavljen, nula
    dokumenata u predmetu. Svaka neočekivana greška posle `claim_intake_finalize` izlazila je kao 500 bez
    oslobađanja zauzeća, pa je svaki ponovni pokušaj narednih 120 s dobijao 409, a V2 je i dalje nudio „Prikači“.
    Ovde se zauzeće oslobađa posle SVAKE greške koju proces doživi (pad procesa ne može da je doživi — tada
    zauzeće zastareva, a GET /jobs/{id} to stanje prikazuje kao U_TOKU), i greška se ne predstavlja kao uspeh."""
    zauzece: dict = {}
    try:
        return await _finalize_intake_job_jezgro(
            job_id, request, body, user, emit_document_accepted=emit_document_accepted, zauzece=zauzece,
        )
    except HTTPException:
        if zauzece:
            await _oslobodi_zauzece(job_id, zauzece["finalizing_at"])
        raise
    except asyncio.CancelledError:
        if zauzece:
            await _oslobodi_zauzece(job_id, zauzece["finalizing_at"])
        raise
    except Exception as exc:
        if not zauzece:
            raise
        await _oslobodi_zauzece(job_id, zauzece["finalizing_at"])
        logger.error("[SMART_INTAKE] finalize job=%s prekinut greškom posle zauzeća (%s) -- zauzeće oslobođeno, "
                     "prikačivanje NIJE potvrđeno.", job_id[:8], type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Prikačivanje nije završeno zbog privremene greške. Ponovite prikačivanje — deo koji je možda "
                   "već sačuvan neće biti dupliran.",
        )


async def _finalize_intake_job_jezgro(
    job_id: str,
    request: Request,
    body: FinalizeReq,
    user: dict,
    *,
    emit_document_accepted: bool = True,
    zauzece: dict,
):
    """Pretvara zavrsen Smart Intake posao u stvaran predmet — ovo je tacno
    obecanje iz UI-ja ("Otpremi tuzbu... i Vindex automatski kreira
    predmet"). Idempotentno: ako je posao vec finalizovan (intake_jobs.
    predmet_id popunjen), vraca postojeci predmet umesto da pravi duplikat.

    Program Intake Sprint 002 (2026-08-05): pre ove izmene, ta provera je
    citala kolonu koja se pisala tek NA KRAJU funkcije, bez zastite od
    konkurentnog poziva -- dva finalize poziva blizu jedan drugom su mogla
    oba proci proveru i oba izvrsiti citavu funkciju, tiho duplirajuci ceo
    predmet. Sada je zasticeno claim_intake_finalize() RPC-om (migracija
    092), istim SELECT...FOR UPDATE SKIP LOCKED obrascem kao claim_intake_job."""
    uid = user["user_id"]
    from shared.case_taxonomy import validate as validate_taxonomy
    taxonomy = validate_taxonomy(body.model_dump(exclude_none=True))
    if body.predmet_id and taxonomy:
        raise HTTPException(422, "Podatke postojećeg predmeta menjajte u predmetu, odvojeno od prikačivanja.")
    if body.klijent_strana and body.postupak and body.postupak != 'parnica':
        raise HTTPException(422, "Automatsko povezivanje te uloge nije podržano za izabrani postupak.")
    supa = _get_supa()

    from shared.intake_provenance import enabled as source_policy_enabled
    source_policy_on = source_policy_enabled()
    job_columns = "id, status, storage_path, original_filename, mime_type, predmet_id, completed_at, assimilation_complete"
    if source_policy_on:
        job_columns += ",ocr_language"
    job_res = await asyncio.to_thread(
        lambda: supa.table("intake_jobs")
            .select(job_columns)
            .eq("id", job_id)
            .eq("uploaded_by", uid)
            .maybe_single()
            .execute()
    )
    if not job_res or not job_res.data:
        raise HTTPException(status_code=404, detail="Posao nije pronađen.")
    job = job_res.data

    # Program Intake Sprint 007 (Debt 2: Partial Failure Retry, migration
    # 095) -- before this sprint, ANY set predmet_id meant "permanently
    # done," even if some documents never actually linked (a soft partial
    # failure that completed the function without a hard crash). Now the
    # fast-exit requires assimilation_complete=true (only ever set once
    # every document is confirmed linked) -- a job with predmet_id set but
    # unresolved documents falls through to the resume path below instead
    # of being stuck "finalized" forever with missing documents.
    if job.get("predmet_id") and job.get("assimilation_complete"):
        # Final Beta Gate F9 (LOW/MEDIUM): this fast-path used to return no
        # count fields at all -- correct for NOT re-doing the (idempotent)
        # side effects, but batch-finalize's own aggregation
        # (dokumenata_povezano_ukupno += result.get("dokumenata_povezano") or
        # 0) then silently treated a retry-after-partial-success as "0
        # documents linked," undercounting the lawyer-facing summary for
        # documents that really were attached in an earlier, crashed
        # attempt. source_intake_job_id (migration 095) is set on every
        # document this job ever linked, so the real count is one cheap
        # exact-count query away.
        _cnt = await asyncio.to_thread(
            lambda: supa.table("predmet_dokumenti")
                .select("id", count="exact")
                .eq("source_intake_job_id", job_id).eq("user_id", uid).execute()
        )
        return {
            "ok": True, "predmet_id": job["predmet_id"], "already_finalized": True,
            "dokumenata_povezano": _cnt.count if _cnt.count is not None else 0,
            "prikacivanje": PRIKACIVANJE_POTPUNO,
        }

    if job["status"] != "completed":
        # Program Intake Sprint 004 (2026-08-05) -- ovaj gate je vec
        # postojao, ali poruka je bila ista za "jos se obradjuje" I za
        # "obradjeno, ali ceka covekovu potvrdu" (status='awaiting_review')
        # -- dve potpuno razlicite situacije za advokata (jedna: sacekaj;
        # druga: idi razresi review). Sada jasno razlikuje, i navodi tacnu
        # rutu (POST .../review/resolve) koja "otkljucava" nastavak --
        # ovaj if-blok i dalje JE ceo mehanizam blokade, nijedna nova
        # logika, samo precizna poruka.
        if job["status"] == "awaiting_review":
            raise HTTPException(
                status_code=409,
                detail="Klasifikacija/ekstrakcija zahteva potvrdu pre finalizacije — pozovite POST /api/smart-intake/jobs/{job_id}/review/resolve, zatim ponovo finalize.",
            )
        raise HTTPException(status_code=409, detail=f"Posao još nije obrađen (status: {job['status']}).")

    # Program Intake Sprint 002 (2026-08-05) -- ovaj deo funkcije je ranije
    # bio jedini "idempotentnost" mehanizam za citavu ovu funkciju: docstring
    # iznad tvrdi da je finalize idempotentan, ali provera "if job.get(
    # 'predmet_id')" iznad (400-401) citala je kolonu koja se pise TEK NA
    # KRAJU ove funkcije (posle predmet/klijent/rok/dokument/Pinecone upisa),
    # bez try/except-a. Dva finalize poziva za ISTI job_id dovoljno blizu
    # (dupli klik, ili frontend timeout retry dok prvi poziv jos radi na
    # serveru -- ova funkcija traje nekoliko sekundi i radi Pinecone upis)
    # oba citaju predmet_id=NULL, oba prolaze gornju proveru, i OBA izvrse
    # celu funkciju nezavisno -- tiho duplirajuci ceo predmet (slucaj, klijent,
    # rok, dokument, Pinecone vektori). Nezavisno potvrdjeno od STRANE 3 fork-a
    # istog dana (Fork A §C-bonus, Fork B §3.4, Fork C Faza 5 #4) -- najozbiljniji
    # nalaz ovog sprinta. Ispravka ogledava vec dokazan obrazac iz enqueue_
    # intake_job/claim_intake_job (migracija 073): atomski "proveri-i-zauzmi"
    # RPC (migracija 092), ne goli SELECT koji moze da se utrkuje sam sa sobom.
    _zauzeto_od = _sat()
    claimed = await intake_queue.claim_finalize(job_id)
    if not claimed:
        # Nula redova znaci: assimilation_complete je vec true (Sprint 007 --
        # vec stvarno zavrseno), ILI je drugi finalize poziv trenutno u toku
        # (svez finalizing_at), ILI konkurentna transakcija trenutno drzi
        # lock nad redom. Ova tri ishoda NISU isti odgovor -- moramo ponovo
        # procitati red da ih razlikujemo, ne pretpostaviti.
        refetch = await asyncio.to_thread(
            lambda: supa.table("intake_jobs").select("predmet_id, assimilation_complete").eq("id", job_id).maybe_single().execute()
        )
        refetch_data = refetch.data if refetch else None
        if refetch_data and refetch_data.get("assimilation_complete") and refetch_data.get("predmet_id"):
            # Final Beta Gate F9: same reasoning as the fast-path above.
            _cnt = await asyncio.to_thread(
                lambda: supa.table("predmet_dokumenti")
                    .select("id", count="exact")
                    .eq("source_intake_job_id", job_id).eq("user_id", uid).execute()
            )
            return {
                "ok": True, "predmet_id": refetch_data["predmet_id"], "already_finalized": True,
                "dokumenata_povezano": _cnt.count if _cnt.count is not None else 0,
                "prikacivanje": PRIKACIVANJE_POTPUNO,
            }
        raise HTTPException(
            status_code=409,
            detail="Prikačivanje ovog dokumenta je već u toku ili je prethodni pokušaj upravo prekinut. "
                   "Dokument još nije potvrđen u predmetu; novi pokušaj je moguć najkasnije za 2 minuta.",
        )
    zauzece["finalizing_at"] = claimed["finalizing_at"]
    zauzece["od"] = _zauzeto_od

    # Program Intake Sprint 006 (2026-08-05) -- get_job_result()'s own
    # `.maybe_single()` call would RAISE the moment a job has 2+
    # intake_documents rows, which Sprint 005 (Canonical Document
    # Segmentation) can legitimately produce -- confirmed as a live,
    # unhandled crash by this sprint's own Phase 1 audit (finalize had never
    # been updated for Sprint 005's own multi-document output). Every
    # document this job produced is now assimilated, not just the first.
    documents = await intake_documents.get_job_documents(job_id)
    if not documents:
        raise HTTPException(status_code=409, detail="Klasifikacija nije dostupna za ovaj posao.")
    # QA-02: vrsta koju je advokat izabrao pre prikačivanja ulazi u predmet SA oznakom ljudske odluke, pa je
    # kasnija AI klasifikacija dokaza ne menja. Pad ovog čitanja prekida prikačivanje (503, zauzeće se
    # oslobađa) — bez njega bi ljudska vrsta ušla u predmet kao AI vrednost.
    vrste_advokata = await intake_documents.vrste_advokata(job_id, [d["document"] for d in documents], supa=supa)

    # Program Intake Sprint 003 (2026-08-05) -- result["review"] je ranije
    # bio ucitan a NIKAD procitan (Sprint 003 Fork C §1.6a) -- finalize nije
    # imao NIKAKAV nacin da zna da li je Pipeline B-ova klasifikacija bila
    # ispod AUTO_ACCEPT_THRESHOLD. Ovo je tacno "trece stanje" koje misija
    # zabranjuje: dokument tiho pogodjen umesto poslat u Review Required.
    # classification_uncertain (per document, Sprint 006) postaje ulaz u dve
    # odluke ispod: (1) da li dozvoliti Evidence Vault-ovom confidence-slepom
    # klasifikatoru da tiho prepise ovu vec-oznacenu-kao-nesigurnu vrednost
    # (ne dozvoljavamo — v. napomenu kod _evidence_classify_bg), (2) da li
    # ukljuciti eksplicitan signal u finalize odgovoru.
    per_doc_value_maps = []
    per_doc_uncertain = []
    # BLK-1: `value_map` namerno odbacuje pouzdanost — za naziv predmeta i opis
    # to je bilo dovoljno. Za ROK nije: rok se upisuje u `predmet_hronologija`,
    # odatle u kalendar i u podsetnike, i to je jedini entitet čija greška
    # proizvodi lažnu OBAVEZU advokata. Zato se pouzdanost i status pregleda
    # čuvaju paralelno, bez menjanja `value_map` ugovora koji koriste
    # `_create_new_predmet_from_value_map` i Ownership Resolution.
    per_doc_meta_maps = []
    per_doc_rokovi: list[list] = []
    for d in documents:
        vm = {
            e["entity_type"]: (e.get("corrected_value") or e.get("value"))
            for e in d["entities"]
            if (e.get("corrected_value") or e.get("value"))
            and (not body.reviewed_fields_only or e.get("reviewed") is True)
        }
        per_doc_value_maps.append(vm)
        # BA-01: dokument može navesti više dokazanih rokova (više `deadline` entiteta). `value_map` je rečnik po
        # tipu (poslednji pobeđuje), pa se rokovi čitaju kao lista, svaki sa svojom pouzdanošću i ljudskom potvrdom.
        per_doc_rokovi.append([
            ((e.get("corrected_value") or e.get("value")),
             {"confidence": e.get("confidence"), "potvrdio_covek": bool(e.get("corrected_value")) or bool(e.get("reviewed"))})
            for e in d["entities"] if e["entity_type"] == "deadline" and (e.get("corrected_value") or e.get("value"))
        ])
        per_doc_meta_maps.append({
            e["entity_type"]: {
                "confidence": e.get("confidence"),
                # Advokat je ovu vrednost ili ispravio ili izričito pregledao —
                # ljudska potvrda nadjačava prag automatskog prihvatanja.
                "potvrdio_covek": bool(e.get("corrected_value")) or bool(e.get("reviewed")),
            }
            for e in d["entities"]
        })
        low_conf = (d["review"] or {}).get("low_confidence_fields") or []
        per_doc_uncertain.append(bool(d["review"]) and "document_type" in low_conf)

    # Program Intake Sprint 006, Phase 2 (Ownership Resolution) -- a
    # genuinely multi-case bundle (2+ documents in the SAME upload carrying
    # DIFFERENT case numbers) must never be silently assimilated as one case
    # under whichever document happens to be read first. Real evidence of
    # conflict routes to an explicit, actionable error instead of a guess.
    conflicting = case_assimilation.find_conflicting_case_numbers(
        [vm.get("case_number") for vm in per_doc_value_maps]
    )
    if conflicting:
        await asyncio.to_thread(
            lambda: supa.table("intake_jobs").update({"finalizing_at": None}).eq("id", job_id).execute()
        )
        raise HTTPException(
            status_code=409,
            detail=(
                f"Otkriveno je više različitih brojeva predmeta u istom otpremanju "
                f"({', '.join(sorted(conflicting))}) — ovo otpremanje verovatno sadrži "
                f"dokumenta iz različitih predmeta. Potrebna je ručna provera pre kreiranja predmeta."
            ),
        )

    # Anchor document (Sprint 005's own insert order = segment_index/reading
    # order) drives case naming and the case/client Ownership Resolution
    # inputs below -- reconciling MULTIPLE independent case/client signals
    # across segments beyond the conflict check above is intentionally out
    # of this sprint's bounded scope (see Mission Report, Deferred).
    document = documents[0]["document"]
    entities = documents[0]["entities"]
    review = documents[0]["review"]
    value_map = per_doc_value_maps[0]
    meta_map = per_doc_meta_maps[0]
    classification_uncertain = per_doc_uncertain[0]
    low_confidence_fields = (review or {}).get("low_confidence_fields") or []

    # Faza 2.1 instrumentacija (90-dnevni plan, 2026-07-18) — MERI, ne
    # pretpostavlja, da li advokat menja izvucene podatke pre finalize-a ili
    # samo potvrdjuje kako jeste. Rule B (ne menja UX/API), proizvodi Rule A
    # dokaz za buducu odluku o auto-finalize. Ne blokira finalize ako
    # bilo koji deo ovoga padne.
    finalize_wait_s = _compute_finalize_wait_s(job)
    entities_corrected = sum(_count_corrected_entities(d["entities"]) for d in documents)

    doc_type = document.get("document_type") or "other"
    tip_labela = _DOC_TYPE_LABELS.get(doc_type, "dokument")

    # Program Intake Sprint 007 (Debt 2: Partial Failure Retry) -- recover an
    # already-resolved predmet_id if a PRIOR finalize attempt crashed after
    # creating case-file documents but BEFORE writing intake_jobs.predmet_id
    # (the durable completion marker, deliberately written LAST -- see
    # migration 092's own claim_intake_finalize rationale: claim_finalize's
    # WHERE clause only requires predmet_id IS NULL, so it correctly allows
    # a fresh claim once the prior attempt's `finalizing_at` staleness
    # window passes, WITHOUT knowing a predmet was already created). Without
    # this recovery, a retried "create new case" job would create a SECOND
    # new predmet -- exactly the duplicate this sprint eliminates. Scoped by
    # user_id (defense in depth, matches every other lookup in this
    # function); source_intake_job_id (migration 095) is set for EVERY
    # document this sprint forward, segmented or not, so recovery works
    # uniformly regardless of whether Sprint 005 segmented this job.
    recovery_res = await asyncio.to_thread(
        lambda: supa.table("predmet_dokumenti")
            .select("predmet_id")
            .eq("source_intake_job_id", job_id)
            .eq("user_id", uid)
            .limit(1)
            .execute()
    )
    recovered_predmet_id = (recovery_res.data or [{}])[0].get("predmet_id") if recovery_res.data else None
    # OCR001: predmet izabran u prethodnom pokušaju (upisan na posao pre dokumenata, v. ispod) je takođe nastavak,
    # i kad nijedan dokument još nije upisan. Bez ovoga je ponovni pokušaj „otvori predmet iz dokumenta“ posle
    # neuspelog upisa dokumenta otvarao DRUGI predmet (dokazano: tests/test_ocr001_finalizacija.py).
    # Red iz zauzeća (RETURNING *) je stanje u trenutku zauzeća; `job` je pročitan PRE zauzeća i može da ne vidi
    # predmet koji je prethodni nosilac upisao u međuvremenu.
    recovered_predmet_id = recovered_predmet_id or claimed.get("predmet_id") or job.get("predmet_id")
    resuming = bool(recovered_predmet_id)

    # ── Predmet: prikaci na postojeci (Scenario B), nastavi prekinuti pokusaj
    #    (Sprint 007), ili napravi novi ────────────────────────────────────
    if resuming:
        predmet_id = recovered_predmet_id
        # OCR001: nastavak ide samo u predmet POZIVAOCA (ranije bez provere vlasnika — predmet je dolazio iz
        # sopstvenog reda, ali stanje posla nije dokaz vlasništva nad predmetom).
        pred_res = await asyncio.to_thread(
            lambda: supa.table("predmeti").select("*" if taxonomy else "naziv").eq("id", predmet_id).eq("user_id", uid).maybe_single().execute()
        )
        if not pred_res or not pred_res.data:
            raise HTTPException(status_code=404, detail="Predmet za prikačivanje nije pronađen.")
        if any(pred_res.data.get(k) != v for k,v in taxonomy.items()):
            raise HTTPException(409, "Podaci predmeta iz prethodnog pokušaja se razlikuju. Proverite predmet.")
        naziv = (pred_res.data or {}).get("naziv", "") if pred_res else ""
        logger.warning(
            "[SMART_INTAKE] finalize job=%s RESUME -- predmet=%s već kreiran u prethodnom (verovatno prekinutom) pokušaju; preskačem kreiranje predmeta/klijenta/roka, nastavljam samo dokumenta.",
            job_id[:8], predmet_id,
        )
    else:
        attach_existing = bool(body.predmet_id)
        if attach_existing:
            existing_pred = await asyncio.to_thread(
                lambda: supa.table("predmeti")
                    .select("id,naziv")
                    .eq("id", body.predmet_id)
                    .eq("user_id", uid)
                    .maybe_single().execute()
            )
            if not existing_pred or not existing_pred.data:
                raise HTTPException(status_code=404, detail="Predmet za prikačivanje nije pronađen.")
            predmet_id = existing_pred.data["id"]
            naziv = existing_pred.data.get("naziv") or ""
            _new_case_number = None
        else:
            # Program Intake Sprint 006, Phase 2 (Ownership Resolution) -- before
            # this sprint, "no explicit predmet_id" meant ALWAYS create a brand-
            # new predmet, even if the extracted case number exactly matches a
            # case already open (Phase 1 audit finding: predmeti had no case-
            # number column and no matching logic at all). Now: an unambiguous
            # match to exactly one existing case auto-attaches; 2+ matches never
            # guesses (mission's own absolute rule) and requires an explicit
            # predmet_id on retry instead.
            ownership = await case_assimilation.resolve_case_ownership(uid, value_map.get("case_number"))
            if ownership["outcome"] == "review_required":
                await asyncio.to_thread(
                    lambda: supa.table("intake_jobs").update({"finalizing_at": None}).eq("id", job_id).execute()
                )
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Broj predmeta '{ownership.get('case_number')}' odgovara više postojećih predmeta "
                        f"— potrebno je ručno izabrati predmet (predmet_id) pri ponovnom pozivu."
                    ),
                )
            if ownership["outcome"] == "attach":
                if taxonomy:
                    raise HTTPException(409, "Postoji predmet sa tim brojem. Otvorite ga i proverite odredište; podaci nisu prepisani.")
                predmet_id = ownership["predmet_id"]
                naziv = ownership["naziv"]
                _new_case_number = None
            else:
                _new_case_number = ownership.get("case_number")
                await _potvrdi_zauzece(supa, job_id, claimed, zauzece)
                predmet_id, naziv = await _create_new_predmet_from_value_map(
                    uid, body, value_map, tip_labela, job, _new_case_number,
                )
            # Program Sigma, Master Sprint 001 (2026-08-06) — Forensic
            # Discovery finding, fixed immediately: PREDMET_KREIRAN (and
            # therefore the whole 9-step Case Pipeline — mini-strategy,
            # HCC pre-briefing, risk snapshot, Copilot's opening
            # recommendation, creation-event istorija entry) was, until
            # this fix, emitted from EXACTLY ONE place repo-wide —
            # api.py's own manual "+ Novi predmet" endpoint. A case
            # created via Smart Intake (the mission's own primary
            # scenario: 500 chaotic documents → one organized case)
            # never received any of those 5 steps. `DOCUMENT_ACCEPTED`/
            # `DOCUMENT_BATCH_COMPLETED` (already emitted elsewhere in
            # this function) separately cover Genome/Timeline/
            # case_actions — this closes the gap for what only
            # PREDMET_KREIRAN's own case_pipeline ever produced.
            # `skip_pipeline_steps: ["ekstrakcija_rokova"]` — see
            # services/case_pipeline.py::_step_ekstrakcija_rokova's own
            # docstring: that step extracts deadlines from the predmet's
            # own free-text opis, a coarser, independently-written
            # source that would risk a real near-duplicate entry in
            # predmet_hronologija (no DB-enforced dedup on that table)
            # against the document-level deadline this same finalize
            # call already captured.
            # OCR001: emituje se za predmet OVOG posla (izveden identitet), i kad ga je otvorio drugi proces ili
            # raniji pokušaj čiji je odgovor izgubljen (pa ga je pronašla Ownership Resolution po broju) — sa
            # stabilnim events.id, pa dva procesa ili ponovni pokušaj daju TAČNO jedan PREDMET_KREIRAN.
            if predmet_id == _id_predmeta_posla(job_id):
                try:
                    from services.event_bus import EventType, emit_durable
                    await emit_durable(
                        EventType.PREDMET_KREIRAN,
                        uid, predmet_id,
                        {"naziv": naziv, "tip": "opsti", "trigger": "smart_intake_finalize",
                         "skip_pipeline_steps": ["ekstrakcija_rokova"]},
                        supa=supa, event_id=_id_predmet_kreiran(predmet_id),
                    )
                except Exception as _pke:
                    logger.warning("[SMART_INTAKE] PredmetKreiran durable event upis greška (nastavlja): %s", _pke)

        # OCR001: izabran (ili upravo otvoren) predmet se trajno beleži na posao PRE dokumenata, uz isti CAS na
        # zauzeće kao završni marker. `assimilation_complete` ostaje false, pa posao ostaje ponovo obradiv i
        # GET /jobs/{id} ga prikazuje kao NEPOTPUNO, nikad kao prikačen. Ako proces padne posle ovog upisa, nastavak
        # (gore) ide u ISTI predmet umesto da otvori drugi. Preostali prozor: pad između upisa novog predmeta i
        # ovog reda (dve odvojene PostgREST naredbe, bez zajedničke transakcije).
        _namera = await asyncio.to_thread(
            lambda: supa.table("intake_jobs").update({"predmet_id": predmet_id})
                .eq("id", job_id).eq("finalizing_at", claimed["finalizing_at"]).execute()
        )
        if not _namera.data:
            # Predmet otvoren za ovaj posao ima identitet izveden iz posla, pa ga proces koji drži zauzeće koristi
            # isti (ne ostaje drugi, nepovezan predmet).
            logger.warning("[SMART_INTAKE] finalize job=%s izgubio zauzeće pre upisa dokumenata predmet=%s -- "
                           "odustajem bez upisa dokumenata.", job_id[:8], predmet_id)
            raise HTTPException(
                status_code=409,
                detail="Prikačivanje je preuzeo drugi pokušaj. Proverite dokumente predmeta pre ponovnog pokušaja.",
            )

    # ── Klijent (best-effort, ne obara finalize ako padne) ──────────────────
    # Program Intake Sprint 007: skipped entirely on resume -- client linking
    # and the conflict-check background task already ran (or were attempted)
    # on the attempt that created this predmet; re-running them on every
    # retry would risk duplicating a proactive_alerts conflict-check entry
    # (that endpoint has no idempotency guard of its own). Document
    # assimilation below is the only per-item work that genuinely needs to
    # resume/retry -- it has its own per-document idempotency (content hash).
    # Defaults below cover the resume path, where none of this block runs.
    # S6: `coi_stanje` je jedini izvor istine o tome da li je COI provera
    # uopste ZAKAZANA. Podrazumevano NOT_APPLICABLE pokriva resume put i
    # poslove bez imena stranke, gde dogadjaj legitimno ne nastaje.
    coi_stanje = "COI_NOT_APPLICABLE"
    coi_event_id = None
    klijent_ime = ""
    klijent_nesiguran = False
    klijent_povezan = False   # NS3-N05: True tek kad je red u `predmet_klijenti` stvarno upisan
    klijent_kandidati: list[str] = []
    rok_dodat = False
    rok_preskocen_razlog = None
    rokovi_iz_dokumenata: list[dict] = []
    rokovi_razliciti_datumi = False
    if not resuming:
        # Program Intake Sprint 006 (2026-08-05) -- replaces the pre-Sprint-006
        # `.ilike("ime", klijent_ime)` query, a confirmed live bug: klijent_ime is
        # a full "Ime Prezime" string, but `klijenti.ime` is FIRST-NAME-ONLY --
        # that query could essentially never match a real two-word name, and its
        # `.limit(1)` with no disambiguation meant it would have silently picked
        # an arbitrary row the one time it ever did over-match (the mission's own
        # named "two clients, same surname" edge case). resolve_client_ownership()
        # compares the correctly-concatenated full name and NEVER auto-picks
        # between 2+ matches.
        klijent_ime = (body.klijent_ime_override or "").strip()
        if not klijent_ime and body.klijent_strana in ("plaintiff", "defendant"):
            klijent_ime = (value_map.get(body.klijent_strana) or "").strip()
        klijent_nesiguran = False
        klijent_kandidati: list[str] = []
        # CI-RED-002 (2026-08-08): klijent_id used to be assigned ONLY inside the
        # try below. resolve_client_ownership() is its first statement, so any
        # failure there (DB down, network, timeout) left klijent_id unbound --
        # and the NEW_CLIENT_LINKED emit further down reads it. The result was an
        # UnboundLocalError swallowed by that emit's own `except Exception`, so
        # the event never fired and the conflict-of-interest check it owns was
        # silently skipped. Exactly the failure mode that block's comment claims
        # it avoids ("unconditional on whether the insert above succeeded").
        # Bound here so the emit is genuinely unconditional.
        klijent_id = None
        if klijent_ime:
            try:
                client_ownership = await case_assimilation.resolve_client_ownership(uid, klijent_ime)
                if client_ownership["outcome"] == "ambiguous":
                    # Never guess between 2+ same-name clients -- surfaced in the
                    # response below (klijent_nesiguran), not silently resolved.
                    klijent_nesiguran = True
                    klijent_kandidati = [c["id"] for c in client_ownership["candidates"]]
                    logger.warning(
                        "[SMART_INTAKE] klijent '%s' nejednoznacan (%d kandidata) predmet=%s -- ne povezujem automatski.",
                        klijent_ime, len(klijent_kandidati), predmet_id,
                    )
                    klijent_id = None
                elif client_ownership["outcome"] == "match":
                    klijent_id = client_ownership["klijent_id"]
                else:
                    kl_res = await asyncio.to_thread(
                        lambda: supa.table("klijenti").insert({
                            "user_id": uid,
                            "ime":     client_ownership["ime"] or klijent_ime[:100],
                            "prezime": client_ownership["prezime"] or None,
                            "firma":   client_ownership["firma"],
                            "tip":     client_ownership["tip"],
                            "status":  "aktivan",
                        }).execute()
                    )
                    klijent_id = kl_res.data[0]["id"] if kl_res.data else None
                if klijent_id:
                    # NAPOMENA (otkriveno 2026-07-16 pravim testom): predmet_klijenti
                    # NEMA kolonu user_id, iako je routers/intake.py (stari wizard,
                    # intake_kreiraj I intake_bulk_import) tu kolonu slao ovoj tabeli
                    # ovaj citav niz vremena — PGRST204 na svakom pozivu, cutke
                    # progutano. predmet_klijenti ima 0 redova u produkciji zbog
                    # ovoga. Ne diram routers/intake.py (eksplicitna instrukcija),
                    # ali OVAJ insert namerno ne salje user_id.
                    await asyncio.to_thread(
                        lambda: supa.table("predmet_klijenti").insert({
                            "predmet_id":     predmet_id,
                            "klijent_id":     klijent_id,
                            "uloga_klijenta": "stranka",
                        }).execute()
                    )
                    klijent_povezan = True
            except Exception as exc:
                logger.warning("[SMART_INTAKE] klijent link greška (non-fatal) predmet=%s: %s", predmet_id, exc)

            # Zero-Touch Case investigation (2026-08-03, BETA-002/Scenario 5):
            # POST /api/intake/conflict-check (routers/intake.py) exists and
            # works, but only in the older name-first CRM Intake Wizard flow --
            # this document-first flow never called it, so a case could be
            # created here with a conflict of interest never having been
            # checked, silently, every time. Extracted party names ARE already
            # available in value_map at exactly this point. Deliberately
            # non-blocking (surfaces a proactive_alerts entry, does not fail or
            # delay finalize) -- this endpoint is a promise of automatic case
            # creation, and a false-positive name match should never silently
            # block a lawyer from opening a real case. The lawyer sees the
            # alert immediately inside the case that was just created either
            # way; the actual "should I decline this client" judgment remains
            # the lawyer's, per the existing endpoint's own BLOKIRAJUCI wording.
            protivna_strana_val = ""
            if body.klijent_strana == "plaintiff":
                protivna_strana_val = (value_map.get("defendant") or "").strip()
            elif body.klijent_strana == "defendant":
                protivna_strana_val = (value_map.get("plaintiff") or "").strip()

            # ── NEW_CLIENT_LINKED — Program Delta, Sprint 002 (2026-08-05) ──
            # Canonical Event Migration I. MIGRATES what used to be a direct,
            # in-process `asyncio.create_task(_conflict_check_bg())` call --
            # this endpoint deciding for itself "what happens after a client
            # is linked" (a conflict-of-interest check). Same trigger
            # condition as the code it replaces (`if klijent_ime:`,
            # unconditional on whether the predmet_klijenti insert above
            # actually succeeded — preserves existing behavior exactly, no
            # new gating introduced). Case Evolution Engine (services/
            # case_evolution.py, registered for NEW_CLIENT_LINKED) now OWNS
            # deciding and executing the conflict-check consequence.
            # S6 (2026-08-20): raniji upis je bio JEDAN pokusaj u `except`-u oznacenom
            # kao non-fatal. Kad bi pao: predmet, klijent i veza su vec commit-ovani,
            # finalize vraca ok=True, reda u `events` nema, dispecer nema sta da
            # procita, COI se NIKAD ne izvrsi -- a odgovor je bajt-identican onom kad
            # je provera uredno prosla. Dokazano izvrsavanjem nad produkcijom.
            #
            # Sada: deterministicki `event_id` iz `job_id` + ograniceni retry. Retry je
            # bezbedan SAMO zbog identiteta -- `events.id` PK odbija drugi upis, pa
            # ponovljen pokusaj ne moze da napravi drugi poslovni dogadjaj.
            _coi_eid = _new_client_linked_event_id(job_id)
            for _pokusaj in range(1, _COI_EMIT_POKUSAJA + 1):
                try:
                    from services.event_bus import EventType, emit_durable
                    await emit_durable(
                        EventType.NEW_CLIENT_LINKED,
                        uid,
                        predmet_id,
                        {
                            "klijent_id": klijent_id,
                            "klijent_ime": klijent_ime,
                            "protivna_strana": protivna_strana_val,
                            "trigger": "smart_intake_finalize",
                            # `job_id` u payload-u je RECOVERY trag: iz njega se
                            # identitet dogadjaja moze ponovo izvesti bez ijedne
                            # heuristike.
                            "job_id": job_id,
                        },
                        event_id=_coi_eid,
                    )
                    coi_stanje = "COI_PENDING"
                    coi_event_id = _coi_eid
                    break
                except Exception as _ee:
                    if _pokusaj < _COI_EMIT_POKUSAJA:
                        logger.warning("[SMART_INTAKE] NEW_CLIENT_LINKED upis pokusaj %d/%d nije uspeo predmet=%s: %s",
                                       _pokusaj, _COI_EMIT_POKUSAJA, predmet_id, _ee)
                        await asyncio.sleep(0.2 * _pokusaj)
                        continue
                    # Iscrpljeni pokusaji: COI provera NIJE zakazana. To se vise ne
                    # guta -- odgovor nosi eksplicitno stanje, jer odsustvo alarma
                    # ne sme da znaci "nema sukoba".
                    coi_stanje = "COI_FAILED"
                    logger.error("[SMART_INTAKE] NEW_CLIENT_LINKED NIJE upisan posle %d pokusaja predmet=%s job=%s -- COI provera NIJE zakazana: %s",
                                 _COI_EMIT_POKUSAJA, predmet_id, job_id, _ee)

    # ── Dokumenti: decrypt → (po dokumentu) tekst-isečak → chunk → Pinecone →
    #    predmet_dokumenti ──────────────────────────────────────────────────
    # Program Intake Sprint 006 (2026-08-05) -- rewritten from a single-
    # document block into a per-document loop over `documents` (Phase 3:
    # Evidence Registration stage of the Canonical Assimilation Pipeline).
    # Each document gets its OWN try/except (Phase 5: Deterministic Failure
    # Recovery -- one document's failure must never lose or block its
    # siblings, the same per-segment isolation discipline Sprint 005 already
    # proved for classification, now extended one stage further).
    from uploaded_doc.chunker import chunk_document
    from uploaded_doc.extractor import extract
    from uploaded_doc.ingest import ingest_session
    from uploaded_doc.session import generate_session_id
    from shared.intake_worker import worker as _intake_worker
    from shared.kancelarija_utils import get_kancelarija_id as _get_kid, rag_owner_namespace as _rag_ns
    from shared.vector_origin import ORIGIN_CLIENT_DOC, now_iso as _now_iso
    from shared.audit_immutable import log_action
    from shared.ai_provenance import case_context

    suffix = Path(job.get("original_filename") or "").suffix.lower() or ".pdf"
    text, pages, is_scanned, raw_bytes = "", None, False, b""
    try:
        raw_bytes = await _intake_worker._download_and_decrypt(job["storage_path"])
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(raw_bytes)
            tmp_path = Path(tmp.name)
        try:
            # Re-read with the same durable source policy as the intake worker.
            # Host language packs must not silently change a reviewed source.
            from contextlib import nullcontext
            from shared.ocr_language import selected
            language = (selected(job.get('ocr_language'), required=job.get('mime_type') in
                ('application/pdf', 'image/png', 'image/jpeg')) if source_policy_on else nullcontext())
            with language:
                text, is_scanned, ocr_used, pages, _ocr_conf = await asyncio.to_thread(extract, tmp_path)
        finally:
            try:
                tmp_path.unlink()
            except Exception:
                pass
    except Exception as exc:
        # Fail-soft at the WHOLE-JOB level (decrypt/extract touches the one
        # shared underlying file, not per-document) -- every document below
        # will correctly see empty text and report itself unlinked, rather
        # than this raising and losing the predmet that was already created.
        logger.warning("[SMART_INTAKE] dekripcija/ekstrakcija greška (nijedan dokument neće biti povezan) predmet=%s: %s", predmet_id, exc)

    _kancelarija_id = await _get_kid(supa, uid)
    _owner_ns = _rag_ns(uid, _kancelarija_id)

    # Zero-Touch Case investigation (2026-08-03, BETA-002/Scenario B):
    # redni_broj must not collide across multiple documents landing on the
    # SAME predmet (an already-open case, or several segments from one job)
    # -- fetched ONCE before the loop and incremented locally, since this
    # loop can add N rows in a single finalize call.
    _postojeci_redni = await asyncio.to_thread(
        lambda: supa.table("predmet_dokumenti")
            .select("redni_broj").eq("predmet_id", predmet_id)
            .order("redni_broj", desc=True).limit(1).execute()
    )
    _sledeci_redni = ((_postojeci_redni.data or [{}])[0].get("redni_broj") or 0) + 1 \
        if _postojeci_redni.data else 1

    dokumenti_rezultat = []
    doc_linked_count = 0
    genome_should_trigger = False
    accepted_doc_names: list[str] = []  # Program Delta, Sprint 001 -- DOCUMENT_ACCEPTED payload
    accepted_doc_ids: list[str] = []    # BA05: stvarni identitet dokumenata za rokove iz izvora (ime fajla nije identitet)
    vec_prikacenih = 0                  # dokumenti koje je OVAJ posao upisao u prethodnom pokušaju
    # FRG001 (BETA-DEF-004): dokumenti upisani u predmet čiji obavezni događaj NIJE upisan. Dok ova lista nije
    # prazna, posao se ne obeležava kao prikačen (v. kraj funkcije) — inače bi dokument trajno ostao bez tvrdnji.
    dogadjaji_nedostaju: list[str] = []
    _tekst_po_dok: dict[int, str] = {}

    async def _vec_u_predmetu(postojeci: dict, doc_id: str, segment_row, classification_uncertain_i: bool,
                              razlog: str = "vec_obradjen_preskocen") -> None:
        """Dokument istog sadržaja već ima red u OVOM predmetu: povezan je, bez novog reda, lineage-a i audita."""
        nonlocal doc_linked_count, vec_prikacenih
        if segment_row:
            await intake_segments.mark_assimilation_resolved(segment_row["id"])
        # FRG001 (BETA-DEF-004): postojeći dokument OVOG korisnika u OVOM predmetu koji još nije klasifikovan
        # možda je ostao bez događaja (pad upisa ili prekid procesa posle upisa dokumenta). Isti stabilan
        # `event_id` kao prvi pokušaj: ako je događaj već upisan, ovo je no-op.
        if not postojeci.get("klasifikovan_at") and not classification_uncertain_i:
            try:
                from services.event_bus import EventType, emit_durable
                await emit_durable(
                    EventType.NEW_EVIDENCE_REGISTERED,
                    uid,
                    predmet_id,
                    {
                        "dokument_id": postojeci["id"],
                        "naziv": job.get("original_filename") or "dokument",
                        "trigger": "smart_intake_finalize",
                    },
                    event_id=_id_dogadjaja_dokaza(postojeci["id"]),
                )
            except Exception as _ee:
                dogadjaji_nedostaju.append(postojeci["id"])
                logger.error("[SMART_INTAKE] NEW_EVIDENCE_REGISTERED ponovni upis greška dok=%s: %s", postojeci["id"], _ee)
        doc_linked_count += 1
        # Samo dokument koji je upisao OVAJ posao znači nastavak (identitet događaja sa novim dokumentima). Isti
        # sadržaj koji je uneo drugi posao/otpremanje nije prethodni pokušaj: inače nastavak posle pada nakon upisa
        # događaja dobija drugi identitet i drugi DOCUMENT_ACCEPTED (PR #62, nezavisni pregled L1).
        if postojeci.get("source_intake_job_id") == job_id:
            vec_prikacenih += 1
        dokumenti_rezultat.append({"document_id": doc_id, "povezan": True, "razlog": razlog, "predmet_dokument_id": postojeci["id"]})
        logger.info(
            "[SMART_INTAKE] job=%s dok=%s isti sadržaj već postoji u OVOM predmetu (%s) -- bez novog reda (%s).",
            job_id[:8], doc_id[:8], postojeci["id"][:8], razlog,
        )

    for idx, doc_entry in enumerate(documents):
        doc_row = doc_entry["document"]
        doc_id = doc_row["id"]
        doc_type_i = doc_row.get("document_type") or "other"
        classification_uncertain_i = per_doc_uncertain[idx]

        # Program Intake Sprint 006, Phase 4 (Lineage Verification) -- the
        # one JOIN back to Sprint 005's own segment identity: None for a
        # single-document job (no intake_job_segments rows exist at all,
        # Sprint 005's own invariant), never an error.
        segment_row = await intake_segments.get_segment_for_document(doc_id)
        if segment_row and pages:
            seg_text = "\n\n".join(pages[segment_row["start_page"] - 1: segment_row["end_page"]])
        else:
            seg_text = text
        _tekst_po_dok[idx] = seg_text or ""     # BA05: izvor identiteta obaveza (blok rokova posle petlje)

        if not seg_text or not seg_text.strip():
            dokumenti_rezultat.append({"document_id": doc_id, "povezan": False, "razlog": "prazan_tekst"})
            if segment_row:
                await intake_segments.mark_assimilation_failed(segment_row["id"], "prazan tekst nakon ekstrakcije")
            continue

        # Program Intake Sprint 007 (Debt 1: Cross-upload duplicate
        # detection + Debt 2: Partial Failure Retry) -- ONE deterministic
        # identity check answers both questions. Never filename/size/date
        # (the mission's explicit instruction) -- content_sha256 is the
        # SHA-256 of this document's own extracted text, the same content
        # regardless of what the uploaded file was named or when it arrived.
        # BETA-DATA-ID-02: kanonski identitet sadrzaja -- heš teksta OVOG
        # dokumenta + verzija ekstrakcije. Ista vrednost se koristi i za
        # detekciju duplikata (ispod) i za verziju vektora (`source_sha256`
        # nize) -- jedan heš, jedna semantika.
        from shared.vector_identity import verzija_dokumenta as _verzija_dok
        content_hash = _verzija_dok(seg_text)
        dup_res = await asyncio.to_thread(
            lambda: supa.table("predmet_dokumenti")
                .select("id, predmet_id, klasifikovan_at, source_intake_job_id")
                .eq("user_id", uid)
                .eq("content_sha256", content_hash)
                .execute()
        )
        dup_rows = dup_res.data or []
        same_case_dup = next((r for r in dup_rows if r["predmet_id"] == predmet_id), None)
        other_case_dup = next((r for r in dup_rows if r["predmet_id"] != predmet_id), None)

        if same_case_dup:
            # Idempotent no-op: this exact content already has a
            # predmet_dokumenti row under THIS case -- a retry resuming an
            # interrupted finalize (this segment's own prior attempt
            # already succeeded), or a genuine re-upload of the identical
            # content into the same case. Either way: no new document, no
            # new lineage, no new audit, no new provenance -- reuse what
            # already exists.
            await _vec_u_predmetu(same_case_dup, doc_id, segment_row, classification_uncertain_i)
            continue
        if other_case_dup:
            # Real evidence of a cross-case duplicate -- never guess which
            # case it really belongs to (mission's own absolute rule);
            # route to review instead of silently linking or silently
            # skipping.
            if segment_row:
                await intake_segments.mark_assimilation_review_required(segment_row["id"], "duplicate_content_in_other_case")
            dokumenti_rezultat.append({"document_id": doc_id, "povezan": False, "razlog": "duplikat_u_drugom_predmetu"})
            logger.warning(
                "[SMART_INTAKE] job=%s dok=%s content_sha256 već postoji u DRUGOM predmetu (%s) -- review required, ne povezujem automatski.",
                job_id[:8], doc_id[:8], other_case_dup["predmet_id"][:8],
            )
            continue

        try:
            source_meta = {
                "source_filename": job.get("original_filename") or "dokument",
                "source_format":   suffix.lstrip("."),
                # BETA-DATA-ID-02 -- SUDAR ID-eva VEKTORA, dokazan merenjem.
                # Ovde je stajao hes RAW_BYTES, a `raw_bytes` se dohvata JEDNOM
                # pre petlje po dokumentima -- pa su svi segmenti jednog posla
                # dobijali ISTI `source_sha256`. Posto je od ID-01 verzija deo
                # ID-a vektora, dva dokumenta iz istog posla u istom predmetu
                # dobijala su IDENTICNE ID-eve i drugi je `upsert`-om PREPISAO
                # prvi. Sada je verzija identitet OVOG dokumenta.
                "source_sha256":   content_hash,
                "is_scanned":      is_scanned,
                "session_id":      "__local__",
            }
            manifest = await asyncio.to_thread(chunk_document, seg_text, source_meta)
            session_id = generate_session_id()
            pinecone_ok = True
            # Institutional Learning & RAG Audit (2026-07-26) #1: isti
            # vlasnik-znanja namespace kao api.py's predmet upload (v. tamo
            # za punu napomenu) -- zamenjuje pred_{session_id}.
            try:
                _upisano = await asyncio.to_thread(
                    ingest_session, manifest, session_id,
                    namespace_override=_owner_ns,
                    # ID-02 / D-5: ISTA vrednost koja ide u
                    # `predmet_dokumenti.content_sha256` (:1465) i koja je
                    # koriscena za proveru duplikata (:1352).
                    verzija_dokumenta_id=content_hash,
                    extra_metadata={
                        "predmet_id": predmet_id,
                        "kancelarija_id": _kancelarija_id or "",
                        "type": "case_doc",
                        # Institutional Memory V2 (2026-07-26) STUB 2/3.
                        "origin": ORIGIN_CLIENT_DOC,
                        "parent_id": "",
                        "origin_chain": [ORIGIN_CLIENT_DOC],
                        "created_at": _now_iso(),
                        "golden_template": False,
                    },
                )
                # BETA-DATA-CONFIDENTIALITY-004 / FS-001: isti dokaz kao na
                # `api.py` upload putanji -- broj upisanih vektora mora da
                # odgovara broju chunk-ova, inace dokument nije pretraziv u
                # celosti i ne sme da nosi status 'indeksirano'.
                from uploaded_doc.ingest import ingest_je_potpun as _potpun
                if not _potpun(_upisano, manifest.total_chunks):
                    logger.error(
                        "[SMART_INTAKE] nepotpun ingest predmet=%s dok=%s: upisano %s od %s",
                        predmet_id, doc_id[:8], _upisano, manifest.total_chunks,
                    )
                    pinecone_ok = False
            except Exception as pe:
                logger.warning("[SMART_INTAKE] Pinecone ingest neuspešan (non-fatal) predmet=%s dok=%s: %s", predmet_id, doc_id[:8], str(pe)[:150])
                pinecone_ok = False

            _dok_row_base = {
                "predmet_id":         predmet_id,
                "user_id":            uid,
                "naziv_fajla":        job.get("original_filename") or "dokument",
                "storage_path":       f"session/{session_id}",
                "pinecone_namespace": _owner_ns,
                "status":             "indeksirano" if pinecone_ok else "sacuvano",
                "velicina_kb":        max(1, len(seg_text.encode("utf-8")) // 1024),
                # Program Intake Sprint 006, Phase 4/6 (Lineage Verification /
                # Evidence Integrity) -- migration 094's new FK + unique
                # constraint. NULL for a single-document job (nothing to
                # link to, by Sprint 005's own design), never NULL by omission.
                "source_intake_job_segment_id": segment_row["id"] if segment_row else None,
                # Program Intake Sprint 007 (migration 095) -- content_sha256
                # is Debt 1/2's own identity check (computed above); source_
                # intake_job_id is set for EVERY document, segmented or not
                # (generalizing the segment-only FK above), enabling crash
                # recovery to find this job's already-resolved predmet_id
                # even for a single-document job.
                "content_sha256":     content_hash,
                "source_intake_job_id": job_id,
            }

            # tip_dokaza/klasifikovan_at (migracija 016), tekst_sadrzaj,
            # source_intake_job_segment_id (migracija 094), i content_sha256/
            # source_intake_job_id (migracija 095) su svi opcioni po istom
            # obrascu kao api.py predmet upload — probaj najbogatiju varijantu
            # prvo, padaj postepeno ako kolone/migracija nedostaju, nikad ne
            # izgubi ceo dokument zbog jedne kolone.
            #
            # Program Sigma, Master Sprint 002 (2026-08-06) -- found and
            # fixed: klasifikovan_at was the literal string "now()", not a
            # value Postgres's timestamptz parser recognizes (same bug class
            # as routers/evidence.py's own delete_dokaz/klasifikuj_i_sacuvaj
            # fixes, see their own comments). Because this variant-fallback
            # loop below catches ANY insert exception and tries the next,
            # narrower variant, this meant EVERY insert attempt containing
            # klasifikovan_at (_variant_full, _variant_full_no_095,
            # _variant_full_no_lineage -- 3 of the 6 variants) would fail on
            # this one invalid value and silently fall through to
            # dict(_dok_row_base), which carries neither tip_dokaza nor
            # tekst_sadrzaj at all -- not a "migration not yet applied"
            # degradation (what this fallback ladder exists for), an
            # unrelated value bug masquerading as one.
            #
            # OCR001 (gubitak identiteta): lestvica je ranije imala i varijante BEZ source_intake_job_segment_id (094)
            # i BEZ content_sha256/source_intake_job_id (095), a na njih je padala posle BILO KOJE greške — i posle
            # isteka veze. Dokazano (tests/test_ocr001_konkurentna_finalizacija.py::test_istek_*): istek → red bez
            # identiteta → ponovni pokušaj ga ne prepoznaje → isti dokument dvaput; predlog indeksa 138 to ne hvata
            # (NULL u ključu). Te varijante nemaju dokazanu potrebu: provera duplikata iznad već bira po
            # content_sha256, a zauzeće je claim_intake_finalize iz 095 — bez tih kolona ovde se nikad ne stiže.
            # Ostaje samo izostavljanje tip_dokaza/tekst_sadrzaj (016), i to SAMO kad baza izričito kaže da ta kolona
            # ne postoji. Svaki drugi neuspeh je nejasan ishod: upis se ne ponavlja, nego se proverava da li je red
            # ipak upisan (pa se poveže), a ako nije — dokument ostaje nepovezan i ponovo obradiv.
            _drop_016 = ("tip_dokaza", "tekst_sadrzaj")

            # Program Phoenix, Mission 011 (LIVINGSYS-DEBT-044): redni_broj was
            # fetched ONCE before the outer document loop and incremented only
            # in-process -- correct within a single finalize call (this loop's
            # own concern), but 2 concurrent finalize calls to the SAME
            # predmet_id (2 jobs, or a retried request landing on a different
            # gunicorn worker -- this app runs 4) could both compute the same
            # next number, producing 2 documents that cite as the same DOK-NN.
            # Migration 106 (drafted, founder-applied per this repo's standing
            # convention) adds a UNIQUE(predmet_id, redni_broj) index; a
            # genuine race now surfaces as a 23505 here instead of silently
            # colliding -- same retry-on-conflict idiom already established
            # for billing.py's broj_fakture (LAMBDA008-CONC-003). An in-process
            # lock would NOT protect against the cross-worker case, so this
            # (not an application-level lock) is the only correct fix in this
            # deployment's actual multi-worker topology.
            # OCR001: zauzeće mora da važi u trenutku upisa (ne samo na završnom markeru) — v. _potvrdi_zauzece.
            await _potvrdi_zauzece(supa, job_id, claimed, zauzece)
            dok_ins = None
            _proveri_upisan = None      # None | "istovremeno_upisan" (23505 identiteta) | "potvrdjen_posle_nejasnog_ishoda"
            for _redni_attempt in range(3):
                _base_rn = {**_dok_row_base, "redni_broj": _sledeci_redni}
                # OSB002: bez `klasifikovan_at`. To je kanonski znak ZAVRŠENE klasifikacije dokaza
                # (routers/evidence.py::klasifikuj_i_sacuvaj ga upisuje) i čuvar idempotencije u
                # services/case_evolution.py::_consequence_evidence_classify. Upisan ovde, pre događaja
                # NEW_EVIDENCE_REGISTERED ispod, činio je da posledica UVEK vrati
                # "skipped_already_classified" — dokument iz Smart Intake-a nikad nije dobio tvrdnje.
                _variant_full = {**_base_rn, "tip_dokaza": doc_type_i, "tekst_sadrzaj": seg_text[:100_000]}
                if doc_id in vrste_advokata:
                    _variant_full["ai_tags"] = {OZNAKA_VRSTE_ADVOKATA: {
                        "tip": doc_type_i, "akter": uid, "izvor": "prijem", "intake_document_id": doc_id}}
                _redni_conflict = False
                for extra in (_variant_full, dict(_base_rn)):
                    try:
                        dok_ins = await asyncio.to_thread(
                            lambda r=extra: supa.table("predmet_dokumenti").insert(r).execute()
                        )
                        break
                    except Exception as dok_exc:
                        if ("23505" in str(dok_exc) or "duplicate key" in str(dok_exc).lower()) and "redni" in str(dok_exc).lower():
                            _redni_conflict = True
                            break
                        if "23505" in str(dok_exc) or "duplicate key" in str(dok_exc).lower():
                            # OCR001: baza je odbila red jer isti identitet (segment, 094; posao + sadržaj, predlog
                            # 138) već postoji — isti dokument, ne manjak kolone.
                            _proveri_upisan = "istovremeno_upisan"
                            break
                        if extra is _variant_full and _nedostaje_kolona(str(dok_exc), _drop_016):
                            logger.debug("[SMART_INTAKE] predmet_dokumenti bez kolone 016, upis bez nje: %s", dok_exc)
                            continue
                        logger.warning("[SMART_INTAKE] job=%s dok=%s nejasan ishod upisa (%s) -- proveravam da li je "
                                       "red upisan, ne ponavljam upis.", job_id[:8], doc_id[:8], type(dok_exc).__name__)
                        _proveri_upisan = "potvrdjen_posle_nejasnog_ishoda"
                        break
                _sledeci_redni += 1
                if dok_ins and dok_ins.data:
                    break
                if not _redni_conflict:
                    break
                logger.warning("[SMART_INTAKE] redni_broj konflikt (pokušaj %d/3) predmet=%s", _redni_attempt + 1, predmet_id)
                dok_ins = None

            if _proveri_upisan:
                _isti = await asyncio.to_thread(
                    lambda: supa.table("predmet_dokumenti")
                        .select("id, predmet_id, klasifikovan_at, source_intake_job_id")
                        .eq("user_id", uid).eq("predmet_id", predmet_id).eq("content_sha256", content_hash)
                        .limit(1).execute()
                )
                if not _isti.data and segment_row:
                    _isti = await asyncio.to_thread(
                        lambda: supa.table("predmet_dokumenti")
                            .select("id, predmet_id, klasifikovan_at, source_intake_job_id")
                            .eq("user_id", uid).eq("predmet_id", predmet_id)
                            .eq("source_intake_job_segment_id", segment_row["id"])
                            .limit(1).execute()
                    )
                if _isti.data:
                    await _vec_u_predmetu(_isti.data[0], doc_id, segment_row, classification_uncertain_i,
                                          razlog=_proveri_upisan)
                    continue
                logger.error("[SMART_INTAKE] job=%s dok=%s upis nije potvrđen (%s), a red nije u ovom predmetu ovog "
                             "korisnika -- ne povezujem, dokument ostaje ponovo obradiv.", job_id[:8], doc_id[:8],
                             _proveri_upisan)

            doc_linked_i = bool(dok_ins and dok_ins.data)
            if doc_linked_i:
                dokument_id_i = dok_ins.data[0]["id"]
                doc_linked_count += 1
                genome_should_trigger = True
                accepted_doc_names.append(job.get("original_filename") or "dokument")
                accepted_doc_ids.append(dokument_id_i)

                # Program Intake Sprint 006, Phase 1 finding -- finalize had
                # ZERO audit/provenance calls for document-into-case
                # registration (unlike Pipeline A's per-case upload, which
                # always logged this). Now both pipelines leave a trace.
                with case_context(predmet_id=predmet_id, document_id=dokument_id_i, module_name="smart_intake", operation_name="finalize_document_assimilation"):
                    await log_action(
                        "document_assimilated", uid, "predmet_dokumenti", dokument_id_i,
                        metadata={"predmet_id": predmet_id, "source_intake_job_segment_id": segment_row["id"] if segment_row else None},
                    )

                if segment_row:
                    await intake_segments.mark_assimilation_resolved(segment_row["id"])

                # Operation Lawyer Zero, LZ-002 (2026-08-03) / Program Intake
                # Sprint 003 (2026-08-05) -- Evidence Vault auto-classify,
                # skipped when THIS document's own classification is
                # uncertain (see original comment history in git blame for
                # the full "third state" reasoning) -- now correctly scoped
                # per-document instead of to the whole (possibly multi-
                # document) job.
                # ── NEW_EVIDENCE_REGISTERED — Program Delta, Sprint 002 ─────
                # (2026-08-05) Canonical Event Migration I. MIGRATES what
                # used to be a direct, in-process
                # `asyncio.create_task(asyncio.to_thread(klasifikuj_i_sacuvaj,
                # ...))` call. Emitted per-document (unlike DOCUMENT_ACCEPTED,
                # which is once-per-finalize-call) -- evidence classification
                # is inherently per-document, matching the granularity of
                # the call it replaces exactly. Deliberately does NOT carry
                # `seg_text` in the event payload (see services/
                # case_evolution.py::_consequence_evidence_classify's own
                # docstring) -- the executor re-reads tekst_sadrzaj from the
                # predmet_dokumenti row just inserted above.
                if not classification_uncertain_i:
                    try:
                        from services.event_bus import EventType, emit_durable
                        await emit_durable(
                            EventType.NEW_EVIDENCE_REGISTERED,
                            uid,
                            predmet_id,
                            {
                                "dokument_id": dokument_id_i,
                                "naziv": job.get("original_filename") or "dokument",
                                "trigger": "smart_intake_finalize",
                            },
                            event_id=_id_dogadjaja_dokaza(dokument_id_i),
                        )
                    except Exception as _ee:
                        dogadjaji_nedostaju.append(dokument_id_i)
                        logger.error("[SMART_INTAKE] NEW_EVIDENCE_REGISTERED durable event upis greška dok=%s: %s", dokument_id_i, _ee)
                else:
                    logger.info(
                        "[SMART_INTAKE] dok=%s klasifikacija nesigurna -- preskacem Evidence Vault auto-prepisivanje, ostaje Review Required",
                        dokument_id_i,
                    )
                dokumenti_rezultat.append({"document_id": doc_id, "povezan": True})
            else:
                if segment_row:
                    await intake_segments.mark_assimilation_failed(segment_row["id"], "predmet_dokumenti insert neuspešan (sve varijante)")
                dokumenti_rezultat.append({"document_id": doc_id, "povezan": False, "razlog": "insert_neuspesan"})
        except HTTPException:
            raise   # izgubljeno zauzeće (_potvrdi_zauzece): prekid bez upisa, ne „greška jednog dokumenta“
        except Exception as exc:
            logger.warning("[SMART_INTAKE] dokument link/ingest greška (non-fatal, ostali dokumenti nastavljaju) predmet=%s dok=%s: %s", predmet_id, doc_id[:8], exc)
            if segment_row:
                await intake_segments.mark_assimilation_failed(segment_row["id"], str(exc)[:300])
            dokumenti_rezultat.append({"document_id": doc_id, "povezan": False, "razlog": "greska"})

    # ── Rok iz SVAKOG dokumenta otpremanja (N03-FD1, BA05) ───────────────────────
    # Pravila upisa su u `_rok_iz_dokumenta` (BLK-1 prag, identitet, razlog neupisa). Nijedan datum ne pobedjuje zato
    # sto je prvi: svaki dokument daje svoje nepotvrdjene kandidate, a razliciti datumi se KAZU.
    # BA05: blok je POSLE upisa dokumenata (ranije pre, i samo na prvom pokušaju): identitet obaveze traži tekst
    # dokumenta (heš sadržaja + dokazna fraza). Ključ je idempotentan, pa se blok izvršava i na nastavku prekinutog
    # prikačivanja — ranije je nastavak preskakao rokove, pa je rok neuspelog prvog pokušaja trajno izostajao.
    from shared.vector_identity import verzija_dokumenta as _verzija_teksta
    async with _IZVOR.zakljucavanje_kandidata(predmet_id):
        _postojeci_rokovi: list = []
        _bez_kljuca = False
        try:
            try:
                _pr = await asyncio.to_thread(lambda: supa.table("predmet_hronologija")
                                              .select("id,datum_iso,vrsta,dokument_id,dokument_naziv,obaveza_kljuc")
                                              .eq("predmet_id", predmet_id).execute())
            except Exception as exc:
                if not _IZVOR.nedostaje_kljuc_obaveze(exc):
                    raise
                # 144 nije primenjena: bez ključa ostaje pokrivanje zatečenih redova (isti sadržaj, ≤ 1 dokazana
                # obaveza datuma) — mogući duplikat, nikad potiskivanje (gori ishod od duplog roka je nijedan rok).
                logger.error("[SMART_INTAKE] migracija 144 nije primenjena — rokovi bez identiteta obaveze: %s", exc)
                _bez_kljuca = True
                _pr = await asyncio.to_thread(lambda: supa.table("predmet_hronologija")
                                              .select("id,datum_iso,vrsta,dokument_id,dokument_naziv")
                                              .eq("predmet_id", predmet_id).execute())
            _postojeci_rokovi = list((_pr.data if _pr else None) or [])
        except Exception as exc:
            # Provera NE sme da obori upis stvarnog roka; UNIQUE indeks (144) i dalje odbija isti ključ.
            logger.warning("[SMART_INTAKE] čitanje postojećih rokova nije uspelo (nastavljam): %s", exc)
        _dok_predmeta: list = []
        try:
            _dp = await asyncio.to_thread(lambda: supa.table("predmet_dokumenti").select("id,naziv_fajla,content_sha256")
                                          .eq("predmet_id", predmet_id).execute())
            _dok_predmeta = list(_dp.data or [])
        except Exception as exc:
            logger.warning("[SMART_INTAKE] čitanje dokumenata predmeta (bez pokrivanja zatečenih rokova): %s", exc)
        _vec_upisano: set = {x["obaveza_kljuc"] for x in _postojeci_rokovi if x.get("obaveza_kljuc")}
        _ime = job.get("original_filename") or None
        # n-ti rok datuma D iz istog izvora (i kad dva dokumenta prijema dele tekst) → n-ta dokazna fraza; bez fraze:
        # prvi = prazna fraza (isto što i Genome), sledeći `#n` — dve nedokazane obaveze se ne spajaju po datumu.
        _po_izvoru: dict = {}
        for _i, _d in enumerate(documents):
            _tip_d = _DOC_TYPE_LABELS.get(((_d.get("document") or {}).get("document_type") or "other"), "dokument")
            _tekst = _tekst_po_dok.get(_i) or ""
            _hes = _verzija_teksta(_tekst) if _tekst.strip() else None
            # Izvor = sadržaj (isti heš kao `predmet_dokumenti.content_sha256`); bez teksta samo ovaj dokument prijema.
            _izvor = _hes or f"prijem:{(_d.get('document') or {}).get('id')}"
            _po_datumu = _IZVOR.obaveze_po_datumu(_tekst[:100_000]) if _hes else {}
            _isto_ime = [x for x in _dok_predmeta if x.get("naziv_fajla") == _ime]
            _ime_jednoznacno = bool(_hes and _isto_ime) and all(x.get("content_sha256") == _hes for x in _isto_ime)
            _dok_id = next((x["id"] for x in _isto_ime if _hes and x.get("content_sha256") == _hes), None)
            # Dokument ovog sadržaja u predmetu (heš je identitet dokumenta u predmetu); dvosmisleno → bez veze.
            _isti_sadrzaj = [x["id"] for x in _dok_predmeta if _hes and x.get("content_sha256") == _hes]
            _dok_izvora = _isti_sadrzaj[0] if len(_isti_sadrzaj) == 1 else None
            # BA-01: svaki dokazan rok dokumenta je zaseban kandidat (dve obaveze istog dana ostaju dve).
            _lista = per_doc_rokovi[_i] or [(None, per_doc_meta_maps[_i].get("deadline") or {})]
            _broj_po_datumu: dict = {}
            for _vr0, _ in _lista:
                _i0 = _deadline_to_iso(_vr0 or "")
                _broj_po_datumu[_i0] = _broj_po_datumu.get(_i0, 0) + 1
            _redni: dict = {}
            for _vr, _meta in _lista:
                _iso = _deadline_to_iso(_vr or "")
                _redni[_iso] = _redni.get(_iso, 0) + 1
                _fraze = _po_datumu.get(_iso, []) if _iso else []
                _n = _po_izvoru[(_izvor, _iso)] = _po_izvoru.get((_izvor, _iso), 0) + 1
                _fraza = _fraze[min(_n, len(_fraze)) - 1][0] if _fraze else ("" if _n == 1 else f"#{_n}")
                _citat = (_fraze[_n - 1][1] if _iso and _n <= len(_fraze)
                          and _citati_nesporni(_fraze, _broj_po_datumu.get(_iso, 0), _iso) else None)
                _ishod = await _rok_iz_dokumenta(
                    supa, predmet_id=predmet_id, uid=uid, job=job, job_id=job_id,
                    value_map={**per_doc_value_maps[_i], "deadline": _vr}, meta_map={"deadline": _meta},
                    tip_labela=_tip_d, vec_upisano=_vec_upisano, redni=_redni[_iso],
                    kljuc=_IZVOR.kljuc_obaveze(_izvor, _iso, _fraza) if _iso and not _bez_kljuca else None,
                    pokriven=bool(_iso) and len(_fraze) <= 1 and _IZVOR.pokriva_zateceni(
                        _postojeci_rokovi, _iso, _dok_id, _ime, _ime_jednoznacno),
                    dokument_id=_dok_izvora,
                    naslov=_IZVOR.naslov_roka_iz_izvora(_citat, bool((_d.get("document") or {}).get("ocr_used"))) if _citat else None,
                )
                _ishod["dokument_id"] = (_d.get("document") or {}).get("id")
                rokovi_iz_dokumenata.append(_ishod)
    rok_dodat = any(x["dodat"] for x in rokovi_iz_dokumenata)
    # Zbirni razlog: prvi razlog koji postoji. Za jedan dokument isto kao ranije.
    rok_preskocen_razlog = next((x["razlog"] for x in rokovi_iz_dokumenata if x["razlog"]), None)
    rokovi_razliciti_datumi = len({x["datum_iso"] for x in rokovi_iz_dokumenata if x["datum_iso"]}) > 1

    doc_linked = doc_linked_count > 0  # backward-compatible single flag, response below

    # ── DOCUMENT_ACCEPTED — Program Delta, Sprint 001 (2026-08-05) ──────────
    # Canonical Case Evolution Engine. This USED TO be a direct, in-process
    # `asyncio.create_task(_genome_bg())` call -- finalize deciding for
    # itself "what happens next" (a Genome refresh), exactly the scattered-
    # decision pattern Program Delta exists to eliminate. Replaced with a
    # single durable outbox emission (same idiom as api.py::kreiraj_predmet's
    # own PREDMET_KREIRAN emission, Project Sentinel 2026-08-03) -- the
    # Canonical Consequence Engine (services/case_evolution.py::
    # handle_case_changed, registered for DOCUMENT_ACCEPTED) now OWNS
    # deciding and executing what follows (currently: Genome refresh +
    # Timeline entry, each independently idempotent/verified/audited), not
    # this endpoint. Triggered ONCE per finalize call (not once per
    # document) -- preserves the exact same Genome-recompute cost profile
    # as before (Genome does a full recompute regardless of how many
    # documents changed; N redundant triggers for N newly-linked documents
    # would be pure waste, unchanged reasoning from the code this replaces).
    # Program Delta, Sprint 002: emisija sada ide kroz services/event_bus.py
    # ::emit_durable, ista funkcija koju REVIEW_ACCEPTED/REVIEW_REJECTED/
    # NEW_CLIENT_LINKED/NEW_EVIDENCE_REGISTERED koriste ispod -- JEDNO mesto
    # zna kako se durable event upisuje, ne 5 kopija istog try/except
    # fallback-a (isto "ne ostavljati skrivene orkestratore" nacelo
    # primenjeno i na sam mehanizam emisije, ne samo na posledice).
    # Program Omega, Sprint 003 (2026-08-06) — Forensic Discovery finding,
    # fixed immediately (belongs to Program Delta/Omega's own domain, no
    # business decision needed): Program Omega Sprint 002's own claim that
    # `DOCUMENT_BATCH_COMPLETED` closed `OMEGA-001` ("a batch produces ONE
    # Genome recompute, not N") was INCOMPLETE — this per-job DOCUMENT_
    # ACCEPTED emission was never suppressed for the batch path, so a
    # 500-document single-case batch was still firing 500 per-job
    # genome_refresh triggers PLUS 1 more via DOCUMENT_BATCH_COMPLETED (501,
    # not 1). `emit_document_accepted=False` (passed ONLY by
    # `finalize_intake_jobs_batch`, below) suppresses this per-job emission
    # during batch processing — the single-job HTTP endpoint
    # (`finalize_intake_job`) keeps its own default `True`, unchanged
    # behavior, since NEW_EVIDENCE_REGISTERED/NEW_CLIENT_LINKED (still
    # correctly per-document/per-link) are NOT affected by this flag.
    # FRG001 (BETA-DEF-004): i nastavak prekinute finalizacije (`resuming`, svi dokumenti već upisani) ponovo
    # emituje DOCUMENT_ACCEPTED, sa stabilnim identitetom po poslu — no-op ako je prvi pokušaj već upisao događaj.
    if (genome_should_trigger or (resuming and doc_linked_count > 0)) and emit_document_accepted:
        try:
            from services.event_bus import EventType, emit_durable
            await emit_durable(
                EventType.DOCUMENT_ACCEPTED,
                uid,
                predmet_id,
                # BA05: `intake_job_id` pokriva i nastavak (dokumenti već upisani) — rokovi iz izvora ih nalaze po poslu.
                {"dokumenti": accepted_doc_names, "dokument_ids": accepted_doc_ids, "intake_job_id": job_id,
                 "trigger": "smart_intake_finalize"},
                event_id=_id_prihvatanja_posla(job_id, accepted_doc_ids if vec_prikacenih else None),
            )
        except Exception as _ee:
            # FRG001 (BETA-DEF-004): više nije fail-soft. Izgubljen DOCUMENT_ACCEPTED je značio da se Genome i
            # hronologija za ovu finalizaciju nikad ne osveže, a posao je ipak bio obeležen kao završen.
            dogadjaji_nedostaju.append("document_accepted")
            logger.error("[SMART_INTAKE] DOCUMENT_ACCEPTED durable event upis greška predmet=%s: %s", predmet_id, _ee)

    # Program Intake Sprint 002 -- ova linija je i dalje jedini upis koji
    # trajno "zatvara" finalizaciju (isti field kao pre), ali sada je
    # zasticena claim_intake_finalize() zauzecem iznad: ako OVAJ upis padne,
    # finalizing_at ostaje postavljen i nijedan konkurentan poziv u sledecih
    # ~120s nece moci ponovo da pokrene celu funkciju (claim ce vratiti 0
    # redova, tretirano kao "u toku"). Tek posle isteka tog prozora bi novi
    # pokusaj mogao da ponovi ceo tok -- suzeno sa "bilo kad, bilo koji
    # konkurentan retry" (pre ove izmene) na "samo ako bas ovaj upis padne I
    # sledeci pokusaj sacheka >120s", sto pokriva dominantan trigger (dupli
    # klik / brz timeout-retry) bez pretvaranja u punu transakciju koju
    # supabase-py ne izlaze (v. Fork B §3.2).
    # Program Intake Sprint 007 (Debt 2, migration 095) -- assimilation_complete
    # is the REAL "permanently done" signal claim_intake_finalize now checks
    # (predmet_id alone is not enough -- a job can have a predmet_id and
    # still have unlinked documents after a soft partial failure). Only
    # true when every one of this job's documents ended up linked; a job
    # ending 0-of-N or M-of-N stays reclaimable so a later retry can finish
    # the remaining documents without creating a second predmet.
    # Program Lambda, Certification 006 (2026-08-07) -- Chaos Engineer fork
    # found this write itself had no compare-and-swap against the
    # `finalizing_at` claim that authorized it -- the exact "claim without
    # re-verifying ownership at write time" shape Certification 005 just
    # closed in the Event Bus/Case Evolution layer, but here still open. A
    # worker that stalls (a genuinely slow Pinecone ingest, not a crash)
    # past the 120s staleness window can be legitimately reclaimed by a
    # SECOND worker while the first is still alive and about to finish --
    # both then reach THIS write, and whichever wrote last used to silently
    # win, with intake_jobs.predmet_id pointing to only one of the two now-
    # real, now-duplicated predmet/client-link/document/Pinecone object
    # graphs, the other orphaned with no intake_jobs row pointing back to
    # it. The `.eq("finalizing_at", ...)` guard below makes this an honest,
    # detected loss (raises, logged CRITICAL) instead of a silent one --
    # it does not by itself prevent the duplicate WORK already done before
    # reaching this line (that needs the whole multi-step flow to become
    # per-step idempotent/resumable, a larger change -- named as debt,
    # LAMBDA006-INTAKE-001).
    # FRG001 (BETA-DEF-004): dokument je u predmetu, ali njegov događaj nije upisan — posao NE sme da postane
    # „prikačen“ (predmet_id/assimilation_complete), jer bi ga brzi izlaz na vrhu ove funkcije zauvek preskakao.
    # Zauzeće se oslobađa (isti CAS na finalizing_at), pa ponovni pokušaj odmah ide kroz nastavak (`resuming`):
    # dokument se ne duplira (content_sha256), a događaj se ponovo upisuje sa istim identitetom.
    # 5xx: V2 to prikazuje kao „ishod nije poznat“ i ponovo nudi prikačivanje.
    if dogadjaji_nedostaju:
        try:
            await asyncio.to_thread(
                lambda: supa.table("intake_jobs").update({"finalizing_at": None})
                    .eq("id", job_id).eq("finalizing_at", claimed["finalizing_at"]).execute()
            )
        except Exception as _re:
            logger.error("[SMART_INTAKE] oslobađanje zauzeća neuspešno job=%s (ponovo obradiv za ~120s): %s", job_id[:8], _re)
        logger.error(
            "[SMART_INTAKE] finalize job=%s predmet=%s NEPOTPUN -- %d obaveznih događaja nije upisano; posao ostaje neprikačen.",
            job_id[:8], predmet_id, len(dogadjaji_nedostaju),
        )
        raise HTTPException(
            status_code=503,
            detail="Dokument je sačuvan u predmetu, ali njegova obrada (dokazi, Genome) nije zakazana zbog privremene greške. Ponovite prikačivanje — dokument neće biti dupliran.",
        )

    # OCR001: posao je prikačen tek kad SVAKI njegov dokument ima red u `predmet_dokumenti` ovog predmeta koji je
    # baza vratila posle upisa (PostgREST vraća red tek posle commit-a) ili koji je već postojao (nastavak). Nepotpun
    # ishod oslobađa zauzeće u istom CAS upisu, pa ponovni pokušaj odmah nastavlja u isti predmet.
    _potpuno = doc_linked_count == len(documents)
    prikacivanje = (PRIKACIVANJE_POTPUNO if _potpuno
                    else PRIKACIVANJE_DELIMICNO if doc_linked_count else PRIKACIVANJE_NIJE)
    _marker = {"predmet_id": predmet_id, "assimilation_complete": _potpuno}
    if not _potpuno:
        _marker["finalizing_at"] = None
    try:
        _cas_res = await asyncio.to_thread(
            lambda: supa.table("intake_jobs").update(_marker)
                .eq("id", job_id).eq("finalizing_at", claimed["finalizing_at"]).execute()
        )
        if not _cas_res.data:
            logger.critical(
                "[SMART_INTAKE] finalize marker upis izgubio trku job=%s predmet=%s -- "
                "finalizing_at se promenio od zauzeca (drugi worker je reklamovao dok je OVAJ "
                "jos radio) -- moguc duplikat predmeta, POTREBNA RUCNA PROVERA.",
                job_id[:8], predmet_id,
            )
            raise HTTPException(
                status_code=409,
                detail="Finalizacija je preuzeta od strane drugog pokušaja dok je ova radila. Proverite da li je predmet već kreiran pre ponovnog pokušaja.",
            )
    except HTTPException:
        raise
    except Exception as fe:
        logger.error(
            "[SMART_INTAKE] finalize marker upis neuspesan job=%s predmet=%s -- claim ostaje rezervisan ~120s, zatim ponovo obradiv: %s",
            job_id[:8], predmet_id, fe,
        )
        raise

    try:
        from routers.analytics import _track_event
        asyncio.create_task(_track_event(
            uid, "novi_predmet_flow", "smart_intake_completed",
            predmet_id=predmet_id,
            metadata={
                "job_id": job_id,
                "document_type": doc_type,
                # Faza 2.1 instrumentacija — vidi komentar iznad. finalize_wait_s
                # None ako completed_at nedostaje (ne pretpostavlja 0).
                "finalize_wait_s": round(finalize_wait_s, 1) if finalize_wait_s is not None else None,
                "entities_total": sum(len(d["entities"]) for d in documents),
                "entities_corrected": entities_corrected,
                "dokumenata_ukupno": len(documents),
                "dokumenata_povezano": doc_linked_count,
            },
        ))
    except Exception:
        pass

    logger.info("[SMART_INTAKE] finalize job=%s -> predmet=%s klijent=%s rok=%s dok=%d/%d",
                job_id[:8], predmet_id, bool(klijent_ime), rok_dodat, doc_linked_count, len(documents))

    # Program Intake Sprint 006, Phase 6 (Evidence Integrity) -- the false-
    # success bug this sprint's own Phase 1 audit found: the pre-Sprint-006
    # response returned ok:True unconditionally, never checking whether the
    # document actually got linked (a case created/attached but containing
    # ZERO of its source documents, indistinguishable from a real success).
    # The predmet itself WAS genuinely created/attached (a real, useful side
    # effect, not rolled back here), so this still returns ok:True -- but
    # "dokument_povezan"/"dokumenti" now HONESTLY report per-document
    # outcomes instead of a single optimistic flag, and a total failure
    # (zero of N documents linked) is logged as an ERROR, not silently
    # returned as an ordinary warning-level non-fatal path.
    if documents and doc_linked_count == 0:
        logger.error(
            "[SMART_INTAKE] finalize job=%s -> predmet=%s KREIRAN/PRIKAČEN ALI 0/%d dokumenata povezano -- prazan predmet.",
            job_id[:8], predmet_id, len(documents),
        )

    return {
        # OCR001: `ok` je bio True i kad nijedan dokument nije upisan, pa je V2 javljao „Dokument je prikačen“.
        # Sada je True samo za potvrđeno potpuno prikačivanje; `prikacivanje` kaže koje od tri stanja je nastupilo.
        "ok":          _potpuno,
        "prikacivanje": prikacivanje,
        "predmet_id":  predmet_id,
        "naziv":       naziv,
        # S6: odsustvo alarma vise ne sme da se cita kao "nema sukoba". Ovo polje
        # kaze da li je COI provera zakazana; UI prikaz je zaseban zadatak.
        "coi_status":   coi_stanje,
        "coi_event_id": coi_event_id,
        # NS3-N05: samo stvarno upisana veza. Ranije `bool(klijent_ime) and not klijent_nesiguran` — i kad su upis
        # klijenta ili `predmet_klijenti` pali (non-fatal `except` iznad), pa je V2 javljao „Klijent ... povezan“.
        "klijent_dodat": klijent_povezan,
        # Program Intake Sprint 006, Phase 2 (Ownership Resolution) -- never
        # silently guesses between 2+ same-name clients (mission's own named
        # edge case). Surfaced explicitly instead of hidden inside a
        # generic "klijent_dodat: false".
        "klijent_nesiguran": klijent_nesiguran,
        "klijent_kandidati": klijent_kandidati,
        "rok_dodat":     rok_dodat,
        # BLK-1 / "nema tihe degradacije": `rok_dodat: false` sam po sebi ne
        # razlikuje "dokument nema rok" od "rok je pronađen ali nije dovoljno
        # dokazan da bi ušao u kalendar". Drugi slučaj je informacija koju
        # advokat treba da vidi — zato nosi sopstveni razlog.
        "rok_preskocen_razlog": rok_preskocen_razlog,
        # N03-FD1: ishod roka PO DOKUMENTU i signal da dokumenti navode razlicite
        # datume. Signal NE tvrdi da je rec o istoj obavezi -- samo da advokat mora
        # da ih pregleda; svaki upisan datum je zaseban nepotvrdjen kandidat.
        "rokovi_iz_dokumenata": rokovi_iz_dokumenata,
        "rokovi_razliciti_datumi": rokovi_razliciti_datumi,
        "dokument_povezan": doc_linked,
        # Program Intake Sprint 006 -- per-document assimilation outcome,
        # replacing the single aggregate flag above for any caller that
        # needs to know WHICH of N documents (Sprint 005 segmentation)
        # actually made it into the case.
        "dokumenti": dokumenti_rezultat,
        "dokumenata_ukupno": len(documents),
        "dokumenata_povezano": doc_linked_count,
        "dokument_ids": accepted_doc_ids,   # BA05: batch događaj navodi stvarne dokumente (rokovi iz izvora)
        # Program Intake Sprint 003 (2026-08-05) -- eksplicitan signal da je
        # tip_dokaza klasifikacija ispod AUTO_ACCEPT_THRESHOLD (Sprint 003
        # Fork C's headline finding) -- "Review Required" mora biti vidljivo
        # stanje, ne tiho zakopano u endpoint-u koji niko posle finalize-a
        # ne posecuje (GET /jobs/{id}, jedini ranije citalac ovog signala).
        "klasifikacija_nesigurna": classification_uncertain,
        "nesigurna_polja": low_confidence_fields if classification_uncertain else [],
    }


# ═══════════════════════════════════════════════════════════════════════════
# Program Omega, Master Sprint 001 (2026-08-06) — "From Document Upload to
# Complete Case Intelligence". Priority 1's own named scenario: a lawyer
# uploads a folder of up to 500 documents and expects ONE outcome summary,
# not 500 manual finalize clicks. Before this endpoint, no batch-finalize
# path existed at all (confirmed by grep, see OCR_AND_INTAKE_CAPACITY_REPORT.md)
# — every uploaded file became its own intake_job, and EACH had to be
# finalized via its own separate POST .../jobs/{job_id}/finalize call, with
# no aggregate view of what happened across the batch.
#
# Deliberately thin: reuses `_finalize_intake_job_core` UNCHANGED per job
# (Ownership Resolution, per-document idempotency, Case Evolution event
# emission — all Program Intake/Delta's own already-hardened machinery,
# untouched here) and only AGGREGATES the results. No new AI capability, no
# new Genome/Timeline/Evidence logic — pure orchestration on top of what
# already exists, per the mission's own "Omega Principle" (no isolated new
# functions; migrate into the existing flow, don't build a parallel one).
# ═══════════════════════════════════════════════════════════════════════════

class BatchFinalizeReq(BaseModel):
    job_ids: List[str] = Field(..., min_length=1, max_length=1000)
    predmet_id: Optional[str] = Field(default=None, min_length=1, max_length=64)


@router.post("/jobs/finalize-batch")
@limiter.limit("5/minute")
async def finalize_intake_jobs_batch(
    body: BatchFinalizeReq,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Finalizes N intake jobs as ONE operation and returns ONE aggregate
    summary — the mission's own explicit example shape ("Obrađeno 500
    dokumenata. Pronađeno: 1 postojeći predmet, 3 nova dokumenta za
    proveru..."). Each job is finalized via `_finalize_intake_job_core`
    exactly as if the lawyer had clicked finalize on it individually —
    same idempotency, same Ownership Resolution, same Case Evolution event
    emission per job (DOCUMENT_ACCEPTED/NEW_EVIDENCE_REGISTERED/
    NEW_CLIENT_LINKED, unchanged).

    Program Omega, Sprint 002 (2026-08-06) — "Case Intelligence Aggregation
    Engine": after every job is finalized, this endpoint emits ONE durable
    `DOCUMENT_BATCH_COMPLETED` event PER UNIQUE predmet_id touched (never
    per job) — the Case Evolution Engine's own `refresh_case_intelligence`
    consequence then does ONE Genome recompute per case, not one per
    document (Program Omega Sprint 001's own named, deferred `OMEGA-001`,
    closed by this sprint). Genome-derived numbers (kontradikcije, missing
    evidence, risk) are still honestly deferred to "coming shortly" in this
    response — they run ASYNCHRONOUSLY via the already-certified Case
    Evolution Engine (Program Delta, Sprint 004), and reading them
    synchronously here would mean either stale data or calling Genome
    directly from this endpoint (exactly the hidden second orchestrator
    Program Delta spent 4 sprints certifying does not exist).

    One finalize failure does not abort the batch — every OTHER job_id is
    still attempted, matching the per-document failure-isolation principle
    `finalize_intake_job` itself already uses internally."""
    uid = user["user_id"]
    detalji: list[dict] = []
    predmeti_dokumenti_count: dict[str, int] = {}
    predmeti_nazivi: dict[str, str] = {}
    predmeti_za_proveru: dict[str, int] = {}
    predmeti_rokovi: dict[str, int] = {}
    predmeti_job_ids: dict[str, list[str]] = {}
    predmeti_dokument_ids: dict[str, list[str]] = {}
    uspesno = 0
    neuspesno = 0
    dokumenti_za_proveru = 0
    rokovi_dodati = 0
    dokumenata_povezano_ukupno = 0

    for job_id in body.job_ids:
        try:
            # emit_document_accepted=False -- see _finalize_intake_job_core's
            # own docstring note (Program Omega Sprint 003): this batch's own
            # DOCUMENT_BATCH_COMPLETED emission (below, once per unique
            # predmet_id) is the ONLY Genome-refresh trigger for batch-linked
            # documents now -- the per-job DOCUMENT_ACCEPTED would otherwise
            # redundantly trigger its OWN genome_refresh per job too.
            result = await _finalize_intake_job_core(job_id, request, FinalizeReq(predmet_id=body.predmet_id), user, emit_document_accepted=False)
        except HTTPException as he:
            neuspesno += 1
            detalji.append({"job_id": job_id, "ok": False, "greska": he.detail})
            continue
        except Exception as exc:
            neuspesno += 1
            logger.error("[SMART_INTAKE] batch-finalize job=%s neočekivana greška: %s", job_id[:8], exc)
            detalji.append({"job_id": job_id, "ok": False, "greska": "Neočekivana greška pri finalizaciji."})
            continue

        # OCR001: posao čiji dokument nije potvrđen u predmetu nije „uspešno finalizovan“.
        if result.get("ok"):
            uspesno += 1
        else:
            neuspesno += 1
        predmet_id = result.get("predmet_id")
        if predmet_id:
            predmeti_dokumenti_count[predmet_id] = predmeti_dokumenti_count.get(predmet_id, 0) + (result.get("dokumenata_povezano") or 0)
            predmeti_job_ids.setdefault(predmet_id, []).append(job_id)
            predmeti_dokument_ids.setdefault(predmet_id, []).extend(result.get("dokument_ids") or [])
            if result.get("naziv"):
                predmeti_nazivi[predmet_id] = result["naziv"]
            if result.get("klasifikacija_nesigurna"):
                predmeti_za_proveru[predmet_id] = predmeti_za_proveru.get(predmet_id, 0) + 1
            if result.get("rok_dodat"):
                predmeti_rokovi[predmet_id] = predmeti_rokovi.get(predmet_id, 0) + 1
        if result.get("klasifikacija_nesigurna"):
            dokumenti_za_proveru += 1
        if result.get("rok_dodat"):
            rokovi_dodati += 1
        dokumenata_povezano_ukupno += result.get("dokumenata_povezano") or 0
        detalji.append({
            "job_id": job_id, "ok": bool(result.get("ok")), "predmet_id": predmet_id,
            "prikacivanje": result.get("prikacivanje"),
            "already_finalized": result.get("already_finalized", False),
            "dokumenata_povezano": result.get("dokumenata_povezano"),
        })

    # ── DOCUMENT_BATCH_COMPLETED — jednom po JEDINSTVENOM predmetu ──────────
    # Program Omega, Sprint 002: "pre" Genome snapshot (kontradikcije/
    # datumi_kljucni brojevi) se hvata OVDE, PRE nego što se event uopšte
    # emituje -- i putuje u samom (durable) payload-u eventa, ne kao
    # zasebno stanje koje case_intelligence_summary mora da pogodi ili
    # ponovo pročita usred izvršavanja. Ovo znači da je "pre" snapshot
    # bezbedan i tačan čak i ako se dispatch prekine i ponovi znatno
    # kasnije -- payload se ne menja.
    refresh_zakazan_za: list[str] = []
    supa = _get_supa()
    for predmet_id, dok_count in predmeti_dokumenti_count.items():
        try:
            _pre_res = await asyncio.to_thread(
                lambda pid=predmet_id: supa.table("predmeti").select("case_dna").eq("id", pid).maybe_single().execute()
            )
            _pre_dna = ((_pre_res.data if _pre_res else None) or {}).get("case_dna") or {}
            from services.event_bus import EventType, emit_durable
            # S09: a lost HTTP confirmation or reordered replay of the same
            # logical batch must not schedule another expensive case refresh.
            # Include committed document versions so a repaired partial result
            # remains a distinct effect; job IDs alone would suppress that work.
            linked_versions = await asyncio.to_thread(
                lambda: supa.table("predmet_dokumenti").select("id,content_sha256")
                    .eq("user_id", uid).eq("predmet_id", predmet_id)
                    .in_("source_intake_job_id", sorted(set(predmeti_job_ids.get(predmet_id, []))))
                    .execute()
            )
            import json as _json_batch
            refresh_identity = _json_batch.dumps({
                "version": 1, "owner": uid, "matter": predmet_id,
                "jobs": sorted(set(predmeti_job_ids.get(predmet_id, []))),
                "documents": sorted((str(d["id"]), str(d.get("content_sha256") or ""))
                                    for d in (linked_versions.data or [])),
            }, sort_keys=True, separators=(",", ":"))
            batch_event_id = str(uuid.uuid5(_NS_FINALIZE_DOGADJAJ, "batch-refresh:" + refresh_identity))
            await emit_durable(
                EventType.DOCUMENT_BATCH_COMPLETED,
                uid,
                predmet_id,
                {
                    "reason": "DOCUMENT_BATCH_COMPLETED",
                    "dokumenata_dodato": dok_count,
                    "dokumenti_za_proveru": predmeti_za_proveru.get(predmet_id, 0),
                    "rokovi_dodati": predmeti_rokovi.get(predmet_id, 0),
                    "job_ids": predmeti_job_ids.get(predmet_id, []),
                    # BA05: dokumenti upisani u OVOJ obradi — očekivano postoje; poslovi pokrivaju i ranije upisane
                    "dokument_ids": predmeti_dokument_ids.get(predmet_id, []),
                    "pre_verzija": _pre_dna.get("verzija"),
                    "pre_kontradikcije": len(_pre_dna.get("kontradikcije") or []),
                    "pre_dogadjaji": len(_pre_dna.get("datumi_kljucni") or []),
                    # Program Omega, Sprint 003 -- DOCUMENT_BATCH_COMPLETED's
                    # own timeline_entry consequence (REUSED from
                    # DOCUMENT_ACCEPTED) needs its own description, since the
                    # per-job DOCUMENT_ACCEPTED that used to produce this
                    # entry is now suppressed during batch processing (see
                    # emit_document_accepted=False above).
                    "timeline_opis": f"{dok_count} dokumenata prihvaćeno (batch obrada)" if dok_count != 1 else "Dokument prihvaćen (batch obrada)",
                    "trigger": "smart_intake_finalize_batch",
                },
                event_id=batch_event_id,
            )
            refresh_zakazan_za.append(predmet_id)
        except Exception as _ee:
            logger.warning("[SMART_INTAKE] DOCUMENT_BATCH_COMPLETED durable event upis greška (non-fatal) predmet=%s: %s", predmet_id, _ee)

    logger.info(
        "[SMART_INTAKE] batch-finalize: %d/%d uspešno, %d predmeta pogođeno, %d dokumenata za proveru, refresh zakazan za %d predmeta",
        uspesno, len(body.job_ids), len(predmeti_dokumenti_count), dokumenti_za_proveru, len(refresh_zakazan_za),
    )

    return {
        "ok": True,
        # Program Omega, Sprint 002, Phase 3's own literal example fields
        # ("Batch: completed. Affected cases: 3. Documents added: 500.
        # Refresh required: YES.").
        "batch_status": "completed",
        "ukupno_poslato": len(body.job_ids),
        "uspesno_finalizovano": uspesno,
        "neuspesno": neuspesno,
        "dokumenata_povezano_ukupno": dokumenata_povezano_ukupno,
        # Jedan red po JEDINSTVENOM predmetu koji je ovaj batch dotakao —
        # ako se 40 od 500 dokumenata svrstalo u ISTI vec postojeci predmet,
        # to se ovde vidi kao JEDAN red sa dokumenata=40, ne 40 odvojenih
        # "uspeha" bez konteksta.
        "predmeti_pogodjeni": [
            {"predmet_id": pid, "naziv": predmeti_nazivi.get(pid, ""), "dokumenata": cnt,
             "refresh_zakazan": pid in refresh_zakazan_za}
            for pid, cnt in predmeti_dokumenti_count.items()
        ],
        "affected_cases": len(predmeti_dokumenti_count),
        "refresh_required": bool(refresh_zakazan_za),
        "dokumenti_za_proveru": dokumenti_za_proveru,
        "rokovi_dodati": rokovi_dodati,
        "napomena_genome": (
            "Case Genome analiza (kontradikcije, nedostajući dokazi, ažuriran rizik) "
            "obrađuje se asinhrono za svaki pogođeni predmet i biće vidljiva na "
            "stranici predmeta u narednih nekoliko trenutaka."
        ),
        "detalji": detalji,
    }
