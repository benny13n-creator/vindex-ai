"""Shared N06 client-reply request composition for the app and offline eval.

This module only composes the existing provider-bound messages. Authorization,
source selection, and profile validation remain in the application route.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


def compose_client_reply_messages(
    *,
    matter_context: str,
    client_message: str,
    lawyer_task: str,
    profile_style: dict[str, Any] | None = None,
    profile_provenance: dict[str, Any] | None = None,
    neutralize_evidence_label: Callable[[str], str],
    apply_authority_boundary: Callable[[str], str],
    client_message_origin: str = 'MANUAL',
) -> tuple[str, str, dict[str, Any]]:
    """Build the existing N06 system/user messages and their provenance.

    The two callbacks are the application's existing guards. They are passed
    explicitly so this shared composer does not reimplement either policy.
    """
    from security.prompt_guard import IZVOR_BELESKA, zapakuj_nepoverljivo
    from shared.client_reply_workpack import client_reply_system_prompt, request_provenance

    message = zapakuj_nepoverljivo(
        neutralize_evidence_label(client_message.strip()), IZVOR_BELESKA
    )
    task = zapakuj_nepoverljivo(
        neutralize_evidence_label(lawyer_task.strip()), IZVOR_BELESKA
    )
    origins={'MANUAL':'RUČNO UNETA PORUKA KLIJENTA — nije potvrđen email prijem',
             'REGISTERED_SYNTHETIC_DOCUMENT':'IZRIČITO REGISTROVANA SINTETIČKA PORUKA KLIJENTA U DOKUMENTU — nije potvrđen email prijem'}
    if client_message_origin not in origins:raise ValueError('CLIENT_MESSAGE_ORIGIN_UNCONFIRMED')
    user_message = (
        f"{matter_context}\n\n{origins[client_message_origin]}; "
        f"navodi nisu utvrđene činjenice:\n{message}\n\n"
        f"ZADATAK KOJI JE ADVOKAT IZRIČITO ZADAO:\n{task}"
    ).strip()

    system_prompt = client_reply_system_prompt()
    if client_message_origin=='REGISTERED_SYNTHETIC_DOCUMENT':
        system_prompt += ('\n\nS06 IZRIČITO ODOBRENA SINTETIČKA PUTANJA: za ovaj zahtev poruka je ceo tekst '
            'registrovanog sintetičkog dokumenta, a zadatak dolazi iz tačne potvrđene instrukcije kancelarije. '
            'Ona nije ručno uneta poruka niti dokaz stvarnog email prijema. Izvan ovog izvora nisu dostavljeni '
            'drugi spisi; ne pretpostavljaj njihov sadržaj, pravni osnov ili potvrđenu dostavu. Sve ostale '
            'granice radnog paketa ostaju obavezne. Ako zadatak zahteva nedostajući podatak, traži pregled.')
    if profile_style is not None:
        from shared.client_reply_style_profile import style_prompt_block

        system_prompt += style_prompt_block(profile_style)
    system_prompt = apply_authority_boundary(system_prompt)

    provenance = request_provenance(system_prompt, user_message)
    if client_message_origin=='REGISTERED_SYNTHETIC_DOCUMENT':
        provenance['origin_contract']='S06_REGISTERED_SYNTHETIC_DOCUMENT_V1'
    if profile_provenance is not None:
        provenance["n09_potvrdjeni_profil"] = profile_provenance
    return system_prompt, user_message, provenance
