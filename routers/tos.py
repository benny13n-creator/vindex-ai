# -*- coding: utf-8 -*-
"""
ToS (Uslovi korišćenja) + saglasnost za AI obradu podataka.
"""
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from shared.deps import _get_supa, get_current_user

logger = logging.getLogger("vindex.tos")
router = APIRouter(prefix="/api/tos", tags=["tos"])

CURRENT_VERSION = "2026-07-05"  # matches the existing displayed legal documents


class Acceptance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(min_length=1, max_length=80)


def _record(supa, uid):
    rows = supa.table("tos_acceptances").select("id,user_id,version,ai_consent,accepted_at").eq(
        "user_id", uid
    ).eq("version", CURRENT_VERSION).execute().data or []
    return len(rows) == 1 and rows[0].get("user_id") == uid and rows[0].get(
        "version") == CURRENT_VERSION and rows[0].get("ai_consent") is True


def _unavailable():
    # Exception text can include repository payloads. Do not log it.
    logger.warning("[TOS] Acceptance repository confirmation unavailable")
    return HTTPException(status_code=503, detail="Prihvatanje nije potvrđeno. Pokušajte ponovo.",
                         headers={"Cache-Control": "no-store"})


@router.get("/status")
async def tos_status(response: Response, user=Depends(get_current_user)):
    """Vraća da li je korisnik prihvatio aktuelnu verziju uslova."""
    response.headers["Cache-Control"] = "no-store"
    try:
        accepted = _record(_get_supa(), user["user_id"])
    except Exception:
        raise _unavailable()
    return {"accepted": accepted, "current_version": CURRENT_VERSION}


@router.post("/accept")
async def tos_accept(body: Acceptance, response: Response, user=Depends(get_current_user)):
    """Beleži prihvatanje uslova i saglasnosti za AI obradu."""
    response.headers["Cache-Control"] = "no-store"
    if body.version != CURRENT_VERSION:
        raise HTTPException(status_code=409, detail="Verzija uslova je promenjena. Osvežite stranicu.",
                            headers={"Cache-Control": "no-store"})
    uid  = user["user_id"]
    try:
        supa = _get_supa()
        if not _record(supa, uid):
            try:
                supa.table("tos_acceptances").insert({
                    "user_id": uid, "version": CURRENT_VERSION,
                    "accepted_at": datetime.now(timezone.utc).isoformat(), "ai_consent": True,
                }).execute()
            except Exception:
                # UNIQUE(user_id,version) already exists in migration 056.
                # Concurrent retry or lost commit response: read, never blindly
                # insert again or overwrite a previous legal decision.
                if not _record(supa, uid):
                    raise _unavailable()
        if not _record(supa, uid):
            raise _unavailable()
    except HTTPException:
        raise
    except Exception:
        raise _unavailable()
    return {"ok": True, "accepted": True, "current_version": CURRENT_VERSION}
