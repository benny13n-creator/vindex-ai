"""R3 application boundary: preparation is usable while new N07 approval is held.

The existing synthetic transport drives actual API handlers. Native SDK/RPC
qualification is a separate acceptance path; these are not DB parity claims.
"""
import copy
import io
import xml.etree.ElementTree as ET
import zipfile

import pytest

import routers.drafting as drafting
from tests.test_osb002_solo_tok import A, B, solo
from tests.test_n07_decision_integrity import (
    _case_with_reviewed_source, _draft_request, _install_provider,
)
from tests.n07_future_contract import future_n07_approval_contract


@pytest.fixture
def pending_client(solo, monkeypatch):
    client, db = solo
    matter, _, _ = _case_with_reviewed_source(client, db)
    _, _, drain = _install_provider(monkeypatch, db)
    created = _draft_request(client, matter)
    drain()
    assert created.status_code == 200, created.text
    sid = created.json()["staging_id"]
    row = next(r for r in db.tabele["staging_memory"] if r["id"] == sid)
    assert row["status"] == "pending"
    opened = client.get(f"/api/staging/{sid}", headers=A)
    assert opened.status_code == 200, opened.text
    return client, db, sid, row, opened.json()


def _approve_calls(db):
    return sum(r["tabela"] == "rpc:n06_approve_client_reply_if_current" for r in db.dnevnik)


def test_runtime_capability_is_denied_and_test_only_context_restores_it():
    assert drafting._n07_client_reply_approval_available() is False
    with future_n07_approval_contract():
        assert drafting._client_reply_approval_capability() == {
            "approval_available": True, "approval_reason": None,
        }
    assert drafting._client_reply_approval_capability() == {
        "approval_available": False, "approval_reason": "BLOCKED_BY_N07",
    }


@pytest.mark.parametrize("unknown", [None, 1, "true", [], {}])
def test_capability_never_accepts_unknown_or_merely_truthy_value(monkeypatch, unknown):
    monkeypatch.setattr(drafting, "_n07_client_reply_approval_available", lambda: unknown)
    assert drafting._client_reply_approval_capability() == {
        "approval_available": False, "approval_reason": "BLOCKED_BY_N07",
    }


@pytest.mark.parametrize("caller_override", [{}, {"approval_available": True},
                                            {"approval_available": "true", "n07_approved": True}])
def test_pending_client_approval_denied_before_source_rpc_or_audit(pending_client, monkeypatch, caller_override):
    client, db, sid, row, opened = pending_client
    assert opened["client_reply"]["approval_available"] is False
    assert opened["client_reply"]["approval_reason"] == "BLOCKED_BY_N07"
    before = copy.deepcopy(row)
    audit = []

    async def forbidden(*_args, **_kwargs):
        raise AssertionError("The unreleased approval path must not reach source/RPC effects")

    monkeypatch.setattr(drafting, "_n06_izvori_svezi", forbidden)
    monkeypatch.setattr(drafting, "_n06_atomic_rpc", forbidden)
    monkeypatch.setattr(drafting, "_audit_usvajanja", lambda *_a, **_kw: audit.append(True))
    response = client.post(f"/api/staging/{sid}/approve",
                           json={"sha256": opened["sha256"], "rev": opened["rev"], **caller_override}, headers=A)
    assert response.status_code == 409, response.text
    assert response.json()["detail"]["reason"] == "BLOCKED_BY_N07"
    assert row == before and not audit and _approve_calls(db) == 0
    assert row["quality_detail"]["n06_client_reply"]["odobrenje"] is None


def test_pending_client_edit_history_and_docx_stay_available(pending_client):
    client, db, sid, row, opened = pending_client
    revised = opened["tekst"] + "\nAdvokatska izmena: proveriti dokaz; ništa nije poslato."
    saved = client.patch(f"/api/staging/{sid}/tekst",
                         json={"tekst": revised, "sha256": opened["sha256"], "rev": opened["rev"]}, headers=A)
    assert saved.status_code == 200, saved.text
    current = client.get(f"/api/staging/{sid}", headers=A).json()
    assert current["tekst"] == revised and current["rev"] == opened["rev"] + 1
    assert current["client_reply"]["approval_available"] is False
    assert any(r["tekst"] == opened["tekst"] for r in current["revisions"])
    docx = client.post(f"/api/staging/{sid}/docx", headers=A)
    assert docx.status_code == 200, docx.text
    with zipfile.ZipFile(io.BytesIO(docx.content)) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    text = "".join(n.text or "" for n in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"))
    assert "Advokatska izmena: proveriti dokaz; ništa nije poslato." in text
    assert row["status"] == "pending" and _approve_calls(db) == 0


def test_historical_approved_exact_revision_remains_readable_and_idempotent(pending_client):
    client, db, sid, row, opened = pending_client
    # A historical fixture is a saved decision, not a new production approval.
    decision = {"by": "uid-A", "sha256": opened["sha256"], "rev": opened["rev"],
                "at": "2026-11-30T10:00:00+00:00"}
    row.update(status="approved", is_lawyer_approved=True, approved_by="uid-A", approved_at=decision["at"])
    row["quality_detail"]["n06_client_reply"]["odobrenje"] = decision
    before = copy.deepcopy(row)
    history = client.get(f"/api/staging/{sid}", headers=A)
    assert history.status_code == 200 and history.json()["client_reply"]["odobrenje"] == decision
    assert history.json()["client_reply"]["approval_available"] is False
    repeated = client.post(f"/api/staging/{sid}/approve",
                           json={"sha256": opened["sha256"], "rev": opened["rev"]}, headers=A)
    assert repeated.status_code == 200 and repeated.json()["idempotent"] is True
    assert client.post(f"/api/staging/{sid}/approve",
                       json={"sha256": opened["sha256"], "rev": opened["rev"] + 1}, headers=A).status_code == 409
    assert client.get(f"/api/staging/{sid}", headers=B).status_code == 404
    assert client.post(f"/api/staging/{sid}/docx", headers=A).status_code == 200
    assert row == before and _approve_calls(db) == 0


def test_unrelated_generic_approval_keeps_existing_contract(pending_client):
    client, db, sid, row, _ = pending_client
    row.update(tip="ugovor", quality_detail={}, confidence_score=0.2)
    response = client.post(f"/api/staging/{sid}/approve", json={}, headers=A)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "approved" and row["status"] == "approved"
    assert response.json()["indexed"] is False and _approve_calls(db) == 0


@pytest.mark.parametrize("family", ["pregled_nalaza", "pregled_sudskog_poziva"])
def test_expert_and_court_approval_remain_blocked(pending_client, family):
    client, db, sid, row, _ = pending_client
    row["tip"] = family
    response = client.post(f"/api/staging/{sid}/approve", json={}, headers=A)
    assert response.status_code == 409 and "BLOCKED_BY_N07" in response.json()["detail"]
    assert row["status"] == "pending" and _approve_calls(db) == 0
