"""Fail-closed client for the new server-only monthly speech reservation RPC.

This does not apply schema, debit Vindex credits, retry, refund or persist text.
The DB derives Europe/Berlin calendar month and atomically reserves source code
points, including whitespace. Timeout/cancellation may still commit a reserve;
that uncertain reservation is deliberately retained and must not be retried.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import re

MONTHLY_LIMIT = 300000
MAX_RESERVATION = 400
RPC_TIMEOUT_SECONDS = 5.0
RPC_NAME = "beni_reserve_speech_characters"
_FIELDS = frozenset(("allowed", "period", "used_characters", "reserved_characters", "limit", "remaining"))


@dataclass(frozen=True)
class Reservation:
    period: str
    used_characters: int
    reserved_characters: int
    limit: int
    remaining: int


class BudgetExhausted(Exception):
    def __init__(self, reservation: Reservation | None = None):
        self.reservation = reservation
        super().__init__("Beni speech monthly character budget is exhausted.")


class BudgetUnavailable(Exception):
    def __init__(self):
        super().__init__("Beni speech character budget is not confirmed.")


def _reservation(data, characters: int) -> Reservation:
    if type(data) is not dict or set(data) != _FIELDS or type(data["allowed"]) is not bool:
        raise BudgetUnavailable()
    period = data["period"]
    if not isinstance(period, str) or not re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])", period) or period[:4] == "0000":
        raise BudgetUnavailable()
    if any(type(data[key]) is not int for key in ("used_characters", "reserved_characters", "limit", "remaining")):
        raise BudgetUnavailable()
    used, reserved, limit, remaining = (data[key] for key in ("used_characters", "reserved_characters", "limit", "remaining"))
    if limit != MONTHLY_LIMIT or not 0 <= used <= limit or remaining != limit - used:
        raise BudgetUnavailable()
    if data["allowed"]:
        if reserved != characters or used < characters:
            raise BudgetUnavailable()
    elif reserved != 0 or not 0 <= remaining < characters:
        raise BudgetUnavailable()
    value = Reservation(period, used, reserved, limit, remaining)
    if not data["allowed"]:
        raise BudgetExhausted(value)
    return value


async def reserve_characters(supa, characters: int) -> Reservation:
    if type(characters) is not int or not 1 <= characters <= MAX_RESERVATION:
        raise BudgetUnavailable()

    def execute():
        return supa.rpc(RPC_NAME, {"p_characters": characters}).execute()

    try:
        async with asyncio.timeout(RPC_TIMEOUT_SECONDS):
            response = await asyncio.to_thread(execute)
        data = response.data
    except Exception:
        # Never disclose SDK diagnostics or guess whether an uncertain write
        # committed. No retry/refund/RAM fallback, and therefore no provider call.
        raise BudgetUnavailable() from None
    return _reservation(data, characters)
