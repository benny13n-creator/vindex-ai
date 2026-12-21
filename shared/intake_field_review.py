"""Short, atomic field-decision RPC; no OCR, model or external side effects."""
import asyncio
from uuid import UUID

from fastapi import HTTPException


async def field_review(supa, actor, job, *, expected=None, confirmed=None, replace=None):
    try:
        actor, job = str(UUID(actor)), str(UUID(job))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(422, "Neispravan identitet prijema.") from None
    try:
        result = await asyncio.to_thread(lambda: supa.rpc("apply_intake_fields", {
            "p_actor": actor, "p_job": job, "p_expected": expected,
            "p_confirmed": confirmed, "p_replace": replace or [],
        }).execute())
    except Exception as exc:
        # No PostgREST body, document text or identifiers in errors.
        code = str(getattr(exc, "code", ""))
        if code == "P0002":
            raise HTTPException(404, "Prijem ili predmet nije dostupan.") from None
        if code == "PT422":
            raise HTTPException(422, "Proverite uloge za ovaj postupak. Ova polja tužioca/tuženog nisu upisana.") from None
        if code in {"22023", "22P02", "22003"}:
            raise HTTPException(422, "Pregledajte izabrana polja; iznos mora imati nedvosmislen RSD zapis.") from None
        if code == "40001":
            raise HTTPException(409, "Polja ili izvor su promenjeni. Osvežite pregled pre potvrde.") from None
        raise HTTPException(503, "Upis polja nije potvrđen. Ponovo učitajte pregled pre ponavljanja.") from None
    if not result or not isinstance(result.data, dict) or result.data.get("ok") is not True:
        raise HTTPException(503, "Stanje potvrde nije dostupno.")
    return result.data
