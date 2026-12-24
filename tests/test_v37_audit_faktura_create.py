# -*- coding: utf-8 -*-
"""V37 canonical audit contract after atomic billing migration179.

Historical node names are retained. Financial transaction failure has zero
effects without compensating DELETE; unknown outcome is explicitly 503.
The durable snapshot is reconciled through the existing audit writer. This
named in-memory RPC double is not PostgreSQL/Auth/RLS evidence.
"""
import asyncio
import os
import sys
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from starlette.requests import Request as _SReq

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

A = "user-A"


class _Store:
    """Modeluje SELECT/INSERT/UPDATE/DELETE nad billing_entries i fakture."""

    def __init__(self, entries, update_hits=None, update_raises=False,
                 rollback_raises=False):
        self.entries = list(entries)
        self.fakture = []
        self.deleted_fakture = []
        self.update_hits = update_hits          # None -> sve stavke
        self.update_raises = update_raises
        self.rollback_raises = rollback_raises

    def rpc(self,name,p):
        assert name=='billing_invoice_atomic'
        from tests.ns005_harness import Baza
        from tests.billing_atomic_fake import atomic
        from types import SimpleNamespace
        def execute():
            if p['p_readonly']:return SimpleNamespace(data=None)
            if self.update_raises:raise ConnectionError('SYNTHETIC transaction lost')
            if self.update_hits is not None and self.update_hits<len(self.entries):
                raise RuntimeError('BILLING_ATOMIC_LINK_CONFLICT')
            db=Baza({'predmeti':[{'id':'p-1','user_id':A}], 'billing_entries':self.entries,'fakture':[]})
            result=atomic(db,p)
            result['faktura']['id']='fak-1'
            self.fakture=[result['faktura']]
            return SimpleNamespace(data=result)
        return SimpleNamespace(execute=execute)

    def table(self, name):
        return _Q(self, name)


class _Q:
    def __init__(self, store, table):
        self.s, self.t, self.op, self.f = store, table, "select", {}

    def select(self, *a, **k):
        self.op = "select"
        return self

    def insert(self, row):
        self.op, self.row = "insert", row
        return self

    def update(self, patch):
        self.op = "update"
        return self

    def delete(self):
        self.op = "delete"
        return self

    def eq(self, c, v):
        self.f[c] = v
        return self

    def in_(self, c, vals):
        self.f[c] = vals
        return self

    def limit(self,*args):
        return self

    def maybe_single(self):
        return self

    def execute(self):
        res = MagicMock(data=[])
        if self.t == "billing_entries":
            if self.op == "select":
                res.data = list(self.s.entries)
            elif self.op == "update":
                if self.s.update_raises:
                    raise RuntimeError("update failed")
                n = self.s.update_hits if self.s.update_hits is not None else len(self.s.entries)
                res.data = self.s.entries[:n]
        elif self.t == "fakture":
            if self.op == "insert":
                row = {"id": "fak-1", **self.row}
                self.s.fakture.append(row)
                res.data = [row]
            elif self.op == "delete":
                if self.s.rollback_raises:
                    raise RuntimeError("rollback failed")
                self.s.deleted_fakture.append(self.f.get("id"))
                self.s.fakture = [f for f in self.s.fakture if f["id"] != self.f.get("id")]
                res.data = [{"id": self.f.get("id")}]
        return res


class _Audit:
    def __init__(self):
        self.calls = []

    async def __call__(self, action, **kw):
        self.calls.append({"action": action, **kw})
        return "audit-id"


def _http():
    return _SReq(scope={"type": "http", "method": "POST", "headers": [], "query_string": b"",
                        "path": "/billing/faktura", "client": ("127.0.0.1", 1),
                        "app": MagicMock(), "state": MagicMock()})


def _entries(n=2):
    return [{"id": f"e-{i}", "user_id": A, "predmet_id": "p-1",
             "obracunato": False, "iznos_rsd": 1000.0} for i in range(n)]


def _run(store, audit, n=2):
    import routers.billing as m
    req = m.FakturaReq(predmet_id="p-1", entry_ids=[f"e-{i}" for i in range(n)],
                       klijent_naziv="Klijent d.o.o.")
    with patch.object(m, "_get_supa", return_value=store), \
         patch.object(m, "_sledeci_broj_fakture", new=_broj), \
         patch("shared.audit_immutable.log_action", audit):
        try:
            asyncio.run(m.faktura_create(req, _http(), {"user_id": A}))
            return 200
        except HTTPException as e:
            return e.status_code


async def _broj(supa, uid):
    return "2026-0001"


def test_1_success_emits_exactly_one_audit():
    st, au = _Store(_entries()), _Audit()
    assert _run(st, au) == 200
    assert len(au.calls) == 1
    c = au.calls[0]
    assert c["action"] == "faktura_create"
    assert c["resource_type"] == "faktura"
    assert c["resource_id"] == "fak-1"
    assert c["user_id"] == A
    assert "correlation_id" not in c


def test_2_update_failure_rollback_emits_no_audit():
    """Transaction failure -> no invoice, explicit unknown/503, no audit."""
    st, au = _Store(_entries(), update_raises=True), _Audit()
    assert _run(st, au) == 503
    assert au.calls == [], "rollback grana ne sme proizvesti audit"
    assert st.deleted_fakture == [] and st.fakture == [], "atomic failure has no header or compensation"


def test_3_orphaned_branch_emits_no_audit():
    """UPDATE padne I rollback DELETE padne -> ORPHANED -> 500, bez audita.

    Faktura ostaje u bazi bez povezanih stavki. Audit bi taj kvar overio kao
    uspešno kreiranje.
    """
    st, au = _Store(_entries(), update_raises=True, rollback_raises=True), _Audit()
    assert _run(st, au) == 503
    assert au.calls == [], "ORPHANED grana ne sme proizvesti audit"
    assert st.fakture == [] and st.deleted_fakture == [], "no orphan or destructive compensation"


def test_4_partial_update_conflict_emits_no_audit():
    """All-or-nothing link conflict -> 409, no invoice/audit/DELETE."""
    st, au = _Store(_entries(3), update_hits=2), _Audit()
    assert _run(st, au, n=3) == 409
    assert au.calls == [], "delimičan UPDATE ne sme proizvesti audit"
    assert st.deleted_fakture == [] and st.fakture == []


def test_5_audit_sink_failure_does_not_break_faktura():
    import shared.audit_immutable as ai

    # F-V39-002: injector MORA biti sinhron. log_action zove
    # `await asyncio.to_thread(_build_and_insert, ...)`, pa async zamena u
    # radnoj niti samo VRATI coroutine objekat i nikad ne digne -- log_action
    # tada ide SUCCESS granom i vraca taj coroutine kao da je upis uspeo.
    # Dokazano: async injector telo se izvrsi 0 puta. `raised` ispod tvrdi
    # da je otkaz stvarno nastupio, pa test vise ne moze proci prazan.
    raised = []

    def _boom(*a, **k):
        raised.append(1)
        raise RuntimeError("audit DB down")

    st = _Store(_entries())
    with patch.object(ai, "_build_and_insert", _boom):
        code = _run(st, ai.log_action)
    assert raised, "sink otkaz se nije ni desio -- test bi bio prazan"
    assert code == 200, f"pad audit sinka ne sme dati {code}"
    assert st.fakture, "faktura mora ostati kreirana"
    assert st.deleted_fakture == [], "ne sme biti rollbacka"


def test_6_no_entries_emits_no_audit():
    st, au = _Store([]), _Audit()
    assert _run(st, au) == 404
    assert au.calls == []


def test_7_cardinality_one_audit_per_faktura_not_per_entry():
    """Tri stavke -> jedna faktura -> JEDAN audit."""
    st, au = _Store(_entries(3)), _Audit()
    assert _run(st, au, n=3) == 200
    assert len(au.calls) == 1, f"jedan zapis po fakturi, dobijeno {len(au.calls)}"
    assert au.calls[0]["resource_id"] == "fak-1"


def test_8_action_registered():
    from shared.audit_immutable import AUDITABLE_ACTIONS
    assert "faktura_create" in AUDITABLE_ACTIONS
