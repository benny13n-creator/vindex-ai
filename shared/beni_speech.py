"""Reference-only, default-deny speech for explicitly granted synthetic records.

This is not a new permission engine or a confidential processing mode. The
existing actor/matter checks remain authoritative. A server-only monthly source-
character reservation precedes provider egress. No business/read-state writes,
credit debits, response persistence, retries, refunds or fallback are performed.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import os
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from shared import beni
from shared.ai_provenance import processing_active
from shared.eleven_speech_tts import (
    ElevenSpeechConfig, ElevenSpeechError, ElevenSpeechTTS, VOICE, MODEL_ID,
    LANGUAGE_CODE, MAX_TEXT_CHARS,
)
from shared.beni_contract import fingerprint
from shared.beni_speech_budget import BudgetExhausted, BudgetUnavailable, reserve_characters

MAX_SELECTED_CHARS = 6000
# Short existing playback segments bound the next source/permission check.
# The fixed dialogue adapter also enforces its independent character limit.
SEGMENT_CHARS = 400
RESOLVE_TIMEOUT_SECONDS = 5.0
GRANTS_ENV = "VINDEX_BENI_ELEVEN_TTS_SYNTHETIC_GRANTS"
_HASH = r"^[0-9a-f]{64}$"
_POLICY = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$"


class SpeechReference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["item", "draft"]
    reference_id: UUID
    expected_revision: int = Field(strict=True, ge=1)


class SpeechAudioRequest(SpeechReference):
    expected_text_sha256: str = Field(pattern=_HASH)
    expected_source_fence_sha256: str = Field(pattern=_HASH)
    expected_policy_revision: str = Field(pattern=_POLICY)
    segment_index: int = Field(strict=True, ge=0)


class SyntheticGrant(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    classification: Literal["SYNTHETIC"]
    processor: Literal["elevenlabs"]
    user_id: UUID
    matter_id: UUID
    kind: Literal["item", "draft"]
    reference_id: UUID
    revision: int = Field(strict=True, ge=1)
    text_sha256: str = Field(pattern=_HASH)
    locale: Literal["sr"]
    policy_revision: str = Field(pattern=_POLICY)


class SpeechDenied(HTTPException):
    def __init__(self, status: int, code: str):
        messages = {
            "SPEECH_MONTHLY_BUDGET_EXHAUSTED": "Mesečni opseg od 300.000 znakova za govor je iskorišćen. Tekst ostaje dostupan.",
            "SPEECH_BUDGET_UNAVAILABLE": "Provera mesečnog opsega za govor nije dostupna. Tekst ostaje dostupan.",
        }
        headers = {"X-Vindex-Speech-Error": code} if code in messages else None
        super().__init__(status, {"code": code, "message": messages.get(code,
            "Govor nije potvrđen. Tekst ostaje dostupan.")}, headers=headers)


@dataclass(frozen=True)
class Resolved:
    user_id: str
    matter_id: str
    kind: str
    reference_id: str
    revision: int
    text: str
    text_sha256: str
    source_fence: str


def _deny_unapproved_mode() -> None:
    # P09 remains loopback-only. Its absence is not permission to use cloud.
    if processing_active():
        raise SpeechDenied(403, "SPEECH_PROCESSING_BOUNDARY")
    if not beni.enabled():
        raise SpeechDenied(404, "SPEECH_UNAVAILABLE")
    if os.getenv("VINDEX_BENI_ELEVEN_TTS_ENABLED", "") != "1":
        raise SpeechDenied(403, "SPEECH_NOT_APPROVED")


def _unique_json(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate key")
        value[key] = item
    return value


def _grant(value: Resolved) -> SyntheticGrant:
    _deny_unapproved_mode()
    raw = os.getenv(GRANTS_ENV, "")
    try:
        if not raw or len(raw.encode("utf-8")) > 65536:
            raise ValueError("grant size")
        rows = json.loads(raw, object_pairs_hook=_unique_json)
        if not isinstance(rows, list) or not 1 <= len(rows) <= 128:
            raise ValueError("grant list")
        grants = [SyntheticGrant.model_validate(row) for row in rows]
        identities = [fingerprint(g.model_dump(mode="json")) for g in grants]
        if len(set(identities)) != len(identities):
            raise ValueError("duplicate grant")
    except (ValueError, TypeError, ValidationError, UnicodeError, RecursionError):
        raise SpeechDenied(503, "SPEECH_POLICY_UNKNOWN") from None
    matches = [g for g in grants if (
        str(g.user_id), str(g.matter_id), g.kind, str(g.reference_id),
        g.revision, g.text_sha256,
    ) == (
        value.user_id, value.matter_id, value.kind, value.reference_id,
        value.revision, value.text_sha256,
    )]
    if len(matches) != 1:
        raise SpeechDenied(403, "SPEECH_NOT_APPROVED")
    return matches[0]


async def _matter(supa, uid: str, matter: str) -> None:
    from routers.multi_agent import _zahtevaj_predmet
    await _zahtevaj_predmet(supa, uid, matter)


def _text(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_SELECTED_CHARS:
        raise SpeechDenied(422, "SPEECH_TEXT_UNSUPPORTED")
    # The dialogue model interprets bracketed audio tags. Initial literal-text
    # scope rejects bracket delimiters rather than changing or silently omitting
    # any source text. This is not a business instruction or markup renderer.
    if "[" in value or "]" in value:
        raise SpeechDenied(422, "SPEECH_TEXT_UNSUPPORTED")
    # Reject unpaired surrogates and non-text controls before UTF-8 serialization.
    for char in value:
        point = ord(char)
        if not (point in (9, 10, 13) or 0x20 <= point <= 0xD7FF
                or 0xE000 <= point <= 0xFFFD or 0x10000 <= point <= 0x10FFFF):
            raise SpeechDenied(422, "SPEECH_TEXT_UNSUPPORTED")
    return value


async def _item(supa, uid: str, ref: SpeechReference):
    _, row = await beni.accessible(supa, uid, str(ref.reference_id))
    if row["version"] != ref.expected_revision:
        raise SpeechDenied(409, "SPEECH_REVISION_CHANGED")
    parent, values = await beni.load(supa, uid, row["task_id"])
    if parent.get("user_id") != uid or parent.get("predmet_id") != row["predmet_id"]:
        raise SpeechDenied(503, "SPEECH_SOURCE_UNKNOWN")
    current = next((v for v in values if v["kind"] == row["payload"].get("kind")), None)
    if not current or current.get("fingerprint") != row["payload"].get("fingerprint"):
        raise SpeechDenied(409, "SPEECH_SOURCE_CHANGED")
    name = await asyncio.to_thread(lambda: supa.table("predmeti").select("naziv")
        .eq("id", row["predmet_id"]).eq("user_id", uid).maybe_single().execute())
    if not name.data:
        raise SpeechDenied(404, "SPEECH_REFERENCE_UNAVAILABLE")
    fields = [name.data.get("naziv") or "Predmet", current["what"], current["why"]]
    if any(not isinstance(part, str) for part in fields):
        raise SpeechDenied(503, "SPEECH_SOURCE_UNKNOWN")
    text = _text("\n\n".join(fields))
    meta = parent["quality_detail"]["preparation"]
    fence = {
        "item_version": row["version"], "stored_fingerprint": row["payload"]["fingerprint"],
        "current_fingerprint": current["fingerprint"], "task_id": parent["id"],
        "task_revision": meta["rev"], "task_state": meta["state"],
        "task_status": parent.get("status"), "source": copy.deepcopy(current["source"]),
    }
    return row["predmet_id"], text, fence


async def _draft(supa, uid: str, ref: SpeechReference):
    result = await asyncio.to_thread(lambda: supa.table("staging_memory")
        .select("id,user_id,predmet_id,tip,tekst,status,quality_detail")
        .eq("id", str(ref.reference_id)).eq("user_id", uid).maybe_single().execute())
    row = result.data
    if not row or row.get("user_id") != uid:
        raise SpeechDenied(404, "SPEECH_REFERENCE_UNAVAILABLE")
    matter = str(row.get("predmet_id") or "")
    await _matter(supa, uid, matter)
    kinds = {
        "odgovor_klijentu": ("n06_client_reply", "n06_rev", "n06_text_sha256"),
        "pregled_nalaza": ("expert_review", "s05_rev", "s05_sha256"),
        "pregled_sudskog_poziva": ("court_notice", "s06_rev", "s06_sha256"),
    }
    if row.get("tip") not in kinds:
        raise SpeechDenied(422, "SPEECH_REFERENCE_UNSUPPORTED")
    key, revision_key, sha_key = kinds[row["tip"]]
    detail = row.get("quality_detail") or {}
    meta = detail.get(key)
    if not isinstance(meta, dict):
        raise SpeechDenied(503, "SPEECH_SOURCE_UNKNOWN")
    revision = detail.get(revision_key)
    if type(revision) is not int or revision < 1 or meta.get("rev") != revision:
        raise SpeechDenied(503, "SPEECH_SOURCE_UNKNOWN")
    if revision != ref.expected_revision:
        raise SpeechDenied(409, "SPEECH_REVISION_CHANGED")
    text = _text(row.get("tekst"))
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    expected = meta.get("tekst_sha256") if key == "n06_client_reply" else meta.get("sha256")
    if sha != detail.get(sha_key) or sha != expected:
        raise SpeechDenied(409, "SPEECH_TEXT_CHANGED")
    from shared.expert_review import snapshot
    if key == "n06_client_reply":
        instruction = meta.get("zadatak_advokata")
        task = instruction.get("tekst") if isinstance(instruction, dict) else None
        if isinstance(task, str):
            task = task.strip()  # Same source lookup as _n06_izvori_svezi; not spoken text.
    else:
        task = meta.get("task")
    if not isinstance(task, str) or not task:
        raise SpeechDenied(503, "SPEECH_SOURCE_UNKNOWN")
    _, source = await snapshot(supa, uid, matter, task)
    saved_source = meta.get("izvori_sha256") if key == "n06_client_reply" else meta.get("source_sha256")
    if not isinstance(saved_source, str) or fingerprint(source) != saved_source:
        # Initial draft scope is current saved C/E/K only. No new semantics for
        # speaking a stale draft or silently substituting an updated source.
        raise SpeechDenied(409, "SPEECH_SOURCE_CHANGED")
    fence = {"tip": row["tip"], "status": row.get("status"), "revision": revision,
             "text_sha256": sha, "saved_source_sha256": saved_source,
             "current_source": source}
    return matter, text, fence


async def resolve(supa, uid: str, ref: SpeechReference) -> Resolved:
    _deny_unapproved_mode()
    try:
        async with asyncio.timeout(RESOLVE_TIMEOUT_SECONDS):
            matter, text, source = await (_item(supa, uid, ref) if ref.kind == "item" else _draft(supa, uid, ref))
            # Recheck matter after all snapshot reads, including item-name reads.
            await _matter(supa, uid, matter)
    except HTTPException:
        raise
    except Exception:
        raise SpeechDenied(503, "SPEECH_SOURCE_UNKNOWN") from None
    identity = {"user_id": uid, "matter_id": matter, "kind": ref.kind,
                "reference_id": str(ref.reference_id), "revision": ref.expected_revision}
    return Resolved(**identity, text=text, text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
                    source_fence=fingerprint({**identity, "source": source}))


def segments(text: str) -> list[dict]:
    """Lossless short segments bounded before each authorization/source check."""
    remaining, parts = text, []
    while len(remaining) > SEGMENT_CHARS:
        boundaries = [i for i in range(1, SEGMENT_CHARS + 1)
                      if remaining[i - 1].isspace() or remaining[i].isspace()]
        if not boundaries:
            raise SpeechDenied(422, "SPEECH_TEXT_UNSUPPORTED")
        end = boundaries[-1]
        part, remaining = remaining[:end], remaining[end:]
        if not part.strip():
            raise SpeechDenied(422, "SPEECH_TEXT_UNSUPPORTED")
        parts.append({"index": len(parts), "text": part})
    if not remaining.strip():
        raise SpeechDenied(422, "SPEECH_TEXT_UNSUPPORTED")
    parts.append({"index": len(parts), "text": remaining})
    if any(len(part["text"]) > MAX_TEXT_CHARS for part in parts):
        raise SpeechDenied(422, "SPEECH_TEXT_UNSUPPORTED")
    return parts


def presentation(value: Resolved) -> dict:
    grant = _grant(value)
    parts = segments(value.text)
    return {
        "kind": value.kind, "reference_id": value.reference_id, "revision": value.revision,
        "text": value.text, "text_sha256": value.text_sha256,
        "source_fence_sha256": fingerprint({"source": value.source_fence, "grant": grant.model_dump(mode="json")}),
        "segments": parts, "locale": grant.locale,
        "provider": "elevenlabs", "voice": VOICE, "model": MODEL_ID,
        "region": "standard", "endpoint": "api.elevenlabs.io",
        "policy_revision": grant.policy_revision,
    }


async def prepare(supa, uid: str, ref: SpeechReference) -> dict:
    return presentation(await resolve(supa, uid, ref))


def verify_expected(plan: dict, request: SpeechAudioRequest) -> None:
    if (plan["text_sha256"] != request.expected_text_sha256
        or plan["source_fence_sha256"] != request.expected_source_fence_sha256
        or plan["policy_revision"] != request.expected_policy_revision):
        raise SpeechDenied(409, "SPEECH_CONTEXT_CHANGED")
    if request.segment_index >= len(plan["segments"]):
        raise SpeechDenied(422, "SPEECH_SEGMENT_UNKNOWN")


def transport() -> ElevenSpeechTTS:
    return ElevenSpeechTTS(ElevenSpeechConfig.from_env())


async def synthesize(supa, uid: str, request: SpeechAudioRequest, reauthorize) -> bytes:
    # Reverify the current actor first, then reload source/policy after that
    # await. The post-provider sequence repeats the same boundary.
    await reauthorize()
    before = await prepare(supa, uid, request)
    verify_expected(before, request)
    try:
        provider = transport()
        provider.ensure_configured()  # Inert validation, before any budget reservation.
    except ElevenSpeechError:
        raise SpeechDenied(503, "SPEECH_PROVIDER_UNAVAILABLE") from None
    segment = before["segments"][request.segment_index]["text"]
    try:
        await reserve_characters(supa, len(segment))
    except BudgetExhausted:
        raise SpeechDenied(429, "SPEECH_MONTHLY_BUDGET_EXHAUSTED") from None
    except BudgetUnavailable:
        raise SpeechDenied(503, "SPEECH_BUDGET_UNAVAILABLE") from None
    # The DB wait can outlive a session, permission, source or processing grant.
    # Keep a committed/ambiguous reservation; never refund or repeat it here.
    await reauthorize()
    reserved = await prepare(supa, uid, request)
    verify_expected(reserved, request)
    if reserved != before:
        raise SpeechDenied(409, "SPEECH_CONTEXT_CHANGED")
    try:
        data = await provider.synthesize(segment, before["locale"])
    except ElevenSpeechError as exc:
        status = 504 if exc.code == "timeout" else 503
        raise SpeechDenied(status, "SPEECH_PROVIDER_UNAVAILABLE") from None
    await reauthorize()
    after = await prepare(supa, uid, request)
    verify_expected(after, request)
    if after != before:
        raise SpeechDenied(409, "SPEECH_CONTEXT_CHANGED")
    return data
