"""N09: constrained, personal style profile for explicit client-reply tasks.

This module contains no legal rules and no free-form profile instructions.
The persisted profile is a user-scoped summary of selected, approved N06
client replies; source text is never persisted in the profile row.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


PROFILE_PURPOSE = "odgovor_klijentu"
PROFILE_SCOPE = "USER"
PROFILE_SCHEMA = 1

_ALLOWED = {
    "ton": {"neutralan", "formalan", "topao_profesionalan"},
    "duzina_recenice": {"kratka", "srednja", "duga"},
}
_BOOLEAN_FIELDS = {"preferira_bullet_liste", "preferira_numerisane_tacke"}
_STYLE_FIELDS = set(_ALLOWED) | _BOOLEAN_FIELDS


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def validate_style(value: Any) -> dict[str, Any]:
    """Return a normalized allowlisted style map or raise ValueError.

    Free text, legal claims, party facts, signature text and extra keys are
    rejected instead of being relabeled as style.
    """
    if not isinstance(value, dict) or set(value) != _STYLE_FIELDS:
        raise ValueError("Profil mora sadržati samo podržana stilska polja.")
    result = dict(value)
    for field, choices in _ALLOWED.items():
        if not isinstance(result.get(field), str) or result[field] not in choices:
            raise ValueError(f"Nepodržana vrednost stilskog polja: {field}.")
    for field in _BOOLEAN_FIELDS:
        if type(result.get(field)) is not bool:
            raise ValueError(f"Stilsko polje {field} mora biti logička vrednost.")
    if result["preferira_bullet_liste"] and result["preferira_numerisane_tacke"]:
        raise ValueError("Profil ne može istovremeno da daje prednost bullet i numerisanim listama.")
    return {field: result[field] for field in sorted(_STYLE_FIELDS)}


def profile_digest(version: int, style: dict[str, Any], examples: list[dict[str, Any]]) -> str:
    checked_style = validate_style(style)
    payload = {
        "schema": PROFILE_SCHEMA,
        "purpose": PROFILE_PURPOSE,
        "scope": PROFILE_SCOPE,
        "version": version,
        "style": checked_style,
        "examples": examples,
    }
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def profile_record(version: int, style: dict[str, Any], examples: list[dict[str, Any]], state: str) -> dict[str, Any]:
    if state not in {"PROPOSED", "CONFIRMED", "REVOKED"}:
        raise ValueError("Nepoznat status profila.")
    checked_style = validate_style(style)
    return {
        "n09_schema": PROFILE_SCHEMA,
        "n09_purpose": PROFILE_PURPOSE,
        "n09_scope": PROFILE_SCOPE,
        "n09_state": state,
        "n09_version": version,
        "n09_style": checked_style,
        "n09_examples": examples,
        "n09_sha256": profile_digest(version, checked_style, examples),
    }


def validate_profile_record(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Profil nije dostupan.")
    if (value.get("n09_schema") != PROFILE_SCHEMA
            or value.get("n09_purpose") != PROFILE_PURPOSE
            or value.get("n09_scope") != PROFILE_SCOPE
            or value.get("n09_state") not in {"PROPOSED", "CONFIRMED", "REVOKED"}):
        raise ValueError("Profil nema podržan N09 ugovor.")
    version = value.get("n09_version")
    examples = value.get("n09_examples")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError("Profil nema proverljivu verziju.")
    if not isinstance(examples, list) or not 3 <= len(examples) <= 5:
        raise ValueError("Profil nema dozvoljen broj odobrenih primera.")
    seen: set[str] = set()
    for item in examples:
        if (not isinstance(item, dict)
                or set(item) != {"staging_id", "rev", "sha256"}
                or not isinstance(item.get("staging_id"), str)
                or not isinstance(item.get("rev"), int)
                or isinstance(item.get("rev"), bool) or item["rev"] < 1
                or not isinstance(item.get("sha256"), str)
                or len(item["sha256"]) != 64
                or any(c not in "0123456789abcdef" for c in item["sha256"])):
            raise ValueError("Profil nema proverljive reference odobrenih primera.")
        try:
            import uuid
            normalized_id = str(uuid.UUID(item["staging_id"]))
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValueError("Profil sadrži nevažeću referencu odobrenog primera.") from exc
        if normalized_id in seen:
            raise ValueError("Profil sadrži ponovljenu referencu odobrenog primera.")
        seen.add(normalized_id)
    style = validate_style(value.get("n09_style"))
    digest = profile_digest(version, style, examples)
    if value.get("n09_sha256") != digest:
        raise ValueError("Sačuvani profil se ne poklapa sa svojim identitetom.")
    return {**value, "n09_style": style}


def style_prompt_block(style: dict[str, Any]) -> str:
    checked = validate_style(style)
    return (
        "\n\nN09 POTVRĐENI LIČNI STILSKI PROFIL — samo za namenu odgovora klijentu.\n"
        "Primeni samo navedene stilske izbore. Oni nikada ne menjaju činjenice, poreklo izvora, pravni osnov, "
        "neizvesnost, potrebnu dopunu, ovlašćenja ili dozvoljenu radnju; N08 zaštite imaju prednost. "
        "Ne koristi niti ponavljaj stare primere.\n"
        f"Podržana pravila: {canonical_json(checked)}"
    )
