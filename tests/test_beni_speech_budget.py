"""Monthly budget RPC/client/source contracts only; no DB/provider execution.

Native PostgreSQL concurrency, effective grants and persistence are qualified
separately by the existing isolated lab. These tests never claim that parity.
"""
import asyncio
import copy
import re
from pathlib import Path
import socket
import threading
from types import SimpleNamespace

import pytest

from shared import beni_speech_budget as budget


@pytest.fixture(autouse=True)
def deny_external_network(monkeypatch):
    original_connect = socket.socket.connect
    def deny(*args, **kwargs): raise AssertionError("No real network in budget unit contracts")
    def local(sock, address):
        if sock.family == getattr(socket, "AF_UNIX", -1) or isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1"):
            return original_connect(sock, address)
        return deny()
    monkeypatch.setattr(socket, "getaddrinfo", deny)
    monkeypatch.setattr(socket.socket, "connect", local)


def payload(characters=25, used=25, *, allowed=True, period="2026-12"):
    return {"allowed": allowed, "period": period, "used_characters": used,
            "reserved_characters": characters if allowed else 0,
            "limit": 300000, "remaining": 300000-used}


class Client:
    def __init__(self, data=None, failure=None, execute=None):
        self.data, self.failure, self.callback = data, failure, execute
        self.calls, self.executions = [], 0
    def rpc(self, name, params):
        self.calls.append((name, copy.deepcopy(params)))
        return self
    def execute(self):
        self.executions += 1
        if self.failure: raise self.failure
        if self.callback: return self.callback()
        return SimpleNamespace(data=copy.deepcopy(self.data))


def reserve(client, characters):
    return asyncio.run(budget.reserve_characters(client, characters))


@pytest.mark.parametrize("characters", [1, 25, 394, 400])
def test_exact_weight_is_reserved_once_and_verified(characters):
    client=Client(payload(characters, used=299500+characters))
    result=reserve(client, characters)
    assert result == budget.Reservation("2026-12",299500+characters,characters,300000,500-characters)
    assert client.calls == [("beni_reserve_speech_characters", {"p_characters": characters})]
    assert client.executions == 1


def test_exact_cap_is_allowed_then_exhaustion_is_explicit_without_retry():
    accepted=Client(payload(400, used=300000))
    assert reserve(accepted,400).remaining == 0
    denied=Client(payload(1, used=300000, allowed=False))
    with pytest.raises(budget.BudgetExhausted) as failure:
        reserve(denied,1)
    assert failure.value.reservation == budget.Reservation("2026-12",300000,0,300000,0)
    assert denied.executions == 1 and len(denied.calls) == 1


def test_partial_remaining_does_not_partially_reserve_a_segment():
    client=Client(payload(400,used=299999,allowed=False))
    with pytest.raises(budget.BudgetExhausted) as failure: reserve(client,400)
    assert failure.value.reservation.reserved_characters == 0
    assert failure.value.reservation.remaining == 1


@pytest.mark.parametrize("characters", [None,False,True,0,-1,401,300000,"25",25.0,[],{}])
def test_invalid_weight_never_reaches_rpc(characters):
    client=Client(payload())
    with pytest.raises(budget.BudgetUnavailable): reserve(client,characters)
    assert client.calls == [] and client.executions == 0


@pytest.mark.parametrize("data", [None,[],[payload()],"{}",False,25,{},
    {k:v for k,v in payload().items() if k!="remaining"},
    {**payload(),"extra":"PRIVATE_DATA"},
    {**payload(),"allowed":1}, {**payload(),"allowed":"true"},
    {**payload(),"period":"2026-13"},{**payload(),"period":"0000-12"},
    {**payload(),"period":"2026-2"},{**payload(),"period":202612},
    {**payload(),"used_characters":True},{**payload(),"used_characters":-1},
    {**payload(),"used_characters":300001}, {**payload(),"used_characters":0},
    {**payload(),"reserved_characters":24}, {**payload(),"reserved_characters":"25"},
    {**payload(),"limit":300001},{**payload(),"limit":300000.0},
    {**payload(),"remaining":False},{**payload(),"remaining":300000},
    {**payload(),"allowed":False},
    {**payload(25,used=1,allowed=False)},
])
def test_unknown_or_malformed_acknowledgment_is_not_permission(data):
    client=Client(data)
    with pytest.raises(budget.BudgetUnavailable): reserve(client,25)
    assert client.executions == 1 and len(client.calls) == 1


@pytest.mark.parametrize("failure", [TimeoutError("PRIVATE_DB_MARKER"), RuntimeError("PRIVATE_DB_MARKER")])
def test_rpc_failure_is_safe_and_is_not_retried_or_refunded(failure):
    client=Client(failure=failure)
    with pytest.raises(budget.BudgetUnavailable) as caught: reserve(client,25)
    assert "PRIVATE_DB_MARKER" not in str(caught.value) and caught.value.__suppress_context__
    assert client.executions == 1 and len(client.calls) == 1


def test_missing_data_attribute_is_unknown_not_success():
    client=Client(execute=lambda:SimpleNamespace())
    with pytest.raises(budget.BudgetUnavailable): reserve(client,25)
    assert client.executions == 1


def test_db_period_is_authoritative_without_local_clock_or_counter_cache():
    first=Client(payload(1,used=300000,period="2026-12"))
    second=Client(payload(1,used=1,period="2027-01"))
    assert reserve(first,1).remaining == 0
    assert reserve(second,1).remaining == 299999
    assert first.calls[0][1] == second.calls[0][1] == {"p_characters":1}


def test_timeout_may_commit_later_and_does_not_retry_or_release(monkeypatch):
    entered, release, committed = threading.Event(), threading.Event(), threading.Event()
    def slow():
        entered.set()
        assert release.wait(2)
        committed.set()
        return SimpleNamespace(data=payload())
    client=Client(execute=slow)
    monkeypatch.setattr(budget,"RPC_TIMEOUT_SECONDS",0.05)
    async def scenario():
        task=asyncio.create_task(budget.reserve_characters(client,25))
        try:
            assert await asyncio.to_thread(entered.wait,1)
            with pytest.raises(budget.BudgetUnavailable): await task
            assert client.executions == 1 and len(client.calls) == 1 and not committed.is_set()
        finally:
            release.set()
            assert await asyncio.to_thread(committed.wait,1)
    asyncio.run(scenario())
    assert client.executions == 1 and committed.is_set()


def test_cancellation_stops_caller_but_does_not_claim_reservation_was_undone():
    entered, release, committed = threading.Event(), threading.Event(), threading.Event()
    def blocked():
        entered.set()
        assert release.wait(2)
        committed.set()
        return SimpleNamespace(data=payload())
    client=Client(execute=blocked)
    async def scenario():
        task=asyncio.create_task(budget.reserve_characters(client,25))
        try:
            assert await asyncio.to_thread(entered.wait,1)
            task.cancel()
            with pytest.raises(asyncio.CancelledError): await task
            assert client.executions == 1 and not committed.is_set()
        finally:
            release.set()
            assert await asyncio.to_thread(committed.wait,1)
    asyncio.run(scenario())
    assert client.executions == 1


def test_source_contract_new_objects_are_server_only_and_month_is_db_derived():
    sql=(Path(__file__).resolve().parents[1]/"migrations/153_beni_speech_monthly_budget.sql").read_bytes()
    assert b"\r" not in sql and not sql.startswith(b"\xef\xbb\xbf") and sql.endswith(b"\n")
    text=sql.decode("utf-8")
    assert "CREATE FUNCTION public.beni_reserve_speech_characters(p_characters integer)" in text
    assert "pg_catalog.clock_timestamp() AT TIME ZONE 'Europe/Berlin'" in text
    assert "WHERE budget.used_characters <= 300000 - EXCLUDED.used_characters" in text
    assert "ON CONFLICT (period) DO UPDATE" in text
    assert "current_setting('role', true) IS DISTINCT FROM 'service_role'" in text
    assert "ENABLE ROW LEVEL SECURITY" in text
    assert "REVOKE ALL ON TABLE public.beni_speech_monthly_budget FROM PUBLIC, anon, authenticated, service_role" in text
    assert "GRANT EXECUTE ON FUNCTION public.beni_reserve_speech_characters(integer) TO service_role" in text
    assert "153_PREFLIGHT" in text and "153_POSTCONDITION" in text
    assert "CREATE OR REPLACE" not in text
    assert not re.search(r"(?im)^CREATE\s+(?:TABLE|INDEX|FUNCTION)\s+IF\s+NOT\s+EXISTS\b",text)
    assert len(re.findall(r"(?m)^BEGIN;",text)) == len(re.findall(r"(?m)^COMMIT;",text)) == 1
    assert "SET LOCAL lock_timeout = '5s'" in text and "SET LOCAL statement_timeout = '60s'" in text
    for forbidden in ("user_credits","feature_usage","ALTER DEFAULT PRIVILEGES","DROP ","p_user_id","p_period","p_limit"):
        assert forbidden not in text
