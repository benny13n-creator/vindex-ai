"""N07 baseline reproducers for the N06 publication and approval decision windows.

These tests drive the real FastAPI routes and use the existing synthetic OSB002
adapter. The adapter is not evidence of PostgreSQL atomicity. The separately
required disposable-Postgres concurrency test is NOT RUN because the sandbox
could not initialize an isolated PostgreSQL cluster.
"""
import hashlib
from tests.n07_future_contract import future_n07_approval_enabled

from tests.test_osb002_solo_tok import A, REDOVI, _novi_predmet, _pdf, _prijem_dokumenta, solo
from tests.test_n06_client_reply import (
    CLIENT_MESSAGE, INITIAL_DRAFT, LAWYER_TASK, SOURCE_MARKER, _resp, _run_stage_tasks,
)

INITIAL_REVIEWED_CORRECTION = "Pocetna korekcija N07"
LATE_REVIEWED_CORRECTION = "Naknadna korekcija N07"


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _bump_source_revision(db, predmet_id):
    matter = next(row for row in db.tabele["predmeti"] if row.get("id") == predmet_id)
    matter["n06_source_revision"] = matter.get("n06_source_revision", 0) + 1


def _case_with_reviewed_source(k, db):
    _, predmet_id = _novi_predmet(k, db)
    job_id, _ = _prijem_dokumenta(
        k, db, predmet_id, sadrzaj=_pdf(REDOVI + [SOURCE_MARKER]), ime="n07-source.pdf"
    )
    document = next(row for row in db.tabele["predmet_dokumenti"] if row.get("predmet_id") == predmet_id)
    intake_doc = next(row for row in db.tabele["intake_documents"] if row.get("intake_job_id") == job_id)
    entity = next(row for row in db.tabele["extracted_entities"]
                  if row.get("document_id") == intake_doc["id"] and row.get("entity_type") == "plaintiff")
    corrected = k.post(
        f"/api/smart-intake/entities/{entity['id']}/correct",
        json={"corrected_value": INITIAL_REVIEWED_CORRECTION, "reason": "N07 synthetic baseline correction"},
        headers=A,
    )
    assert corrected.status_code == 200, corrected.text
    return predmet_id, document, entity


def _install_provider(monkeypatch, db):
    import routers.multi_agent as multi_agent
    import services.quality_gate as quality_gate

    provider_calls = []

    def provider(_client, _system, user_msg):
        provider_calls.append(user_msg)
        return _resp(INITIAL_DRAFT)

    async def quality(_text, _tip):
        return {"confidence_score": 0.2, "detail": {"test": "synthetic"}}

    monkeypatch.setattr(multi_agent, "_pozovi_agent_api", provider)
    monkeypatch.setattr(quality_gate, "evaluate_draft_quality", quality)
    drain = _run_stage_tasks(monkeypatch, multi_agent, db)
    return multi_agent, provider_calls, drain


def _draft_request(k, predmet_id):
    return k.post("/api/agents/run", json={
        "agent": "drafting",
        "task": LAWYER_TASK,
        "predmet_id": predmet_id,
        "namena": "odgovor_klijentu",
        "poruka_klijenta": CLIENT_MESSAGE,
    }, headers=A)


def test_n07_publication_rejects_source_change_after_freshness_check(solo, monkeypatch):
    """RED on N06: correction changes after post-model freshness check, before stage write."""
    k, db = solo
    predmet_id, _document, entity = _case_with_reviewed_source(k, db)
    multi_agent, provider_calls, drain = _install_provider(monkeypatch, db)

    effects = []

    async def consume(_uid, _email, _feature, **_kwargs):
        effects.append("consume")
        # consume follows the N06 re-read; this is the deterministic interleaving before stage.
        from shared import intake_documents
        await intake_documents.correct_entity(
            entity["id"], LATE_REVIEWED_CORRECTION, "uid-A", reason="N07 interleaved correction"
        )
        _bump_source_revision(db, predmet_id)
        return 10

    async def refund(_uid, _email, _feature, **_kwargs):
        effects.append("refund")

    monkeypatch.setattr(multi_agent.UsageService, "consume", staticmethod(consume))
    monkeypatch.setattr(multi_agent.UsageService, "refund", staticmethod(refund))
    stages_before = len(db.tabele.get("staging_memory", []))

    response = _draft_request(k, predmet_id)
    drain()

    assert provider_calls and SOURCE_MARKER in provider_calls[0]
    assert entity["corrected_value"] == LATE_REVIEWED_CORRECTION
    assert response.status_code == 409, response.text
    assert effects == ["consume", "refund"], effects
    assert len(db.tabele.get("staging_memory", [])) == stages_before
    assert sum(x["tabela"] == "rpc:n06_publish_client_reply_if_current" for x in db.dnevnik) == 1
    assert not any(x.get("action") == "drafting_generisan" for x in db.tabele.get("audit_immutable", []))


def test_n07_approval_rejects_source_change_after_freshness_check(solo, monkeypatch, future_n07_approval_enabled):
    """RED on N06: source re-read and conditional approval UPDATE are separate calls."""
    k, db = solo
    predmet_id, document, entity = _case_with_reviewed_source(k, db)
    _multi_agent, provider_calls, drain = _install_provider(monkeypatch, db)
    response = _draft_request(k, predmet_id)
    drain()
    assert response.status_code == 200, response.text
    assert provider_calls and SOURCE_MARKER in provider_calls[0]
    stage_id = response.json()["staging_id"]
    row = next(x for x in db.tabele["staging_memory"] if x["id"] == stage_id)
    assert row["status"] == "pending"
    approved_text = row["tekst"]
    expected_sha = _sha(approved_text)
    expected_rev = row["quality_detail"]["n06_rev"]

    import routers.drafting as drafting
    original_freshness = drafting._n06_izvori_svezi
    injected = []

    async def freshness_then_interleave(supa, staging_row, n06):
        result = await original_freshness(supa, staging_row, n06)
        if result and not injected:
            from shared import intake_documents
            await intake_documents.correct_entity(
                entity["id"], LATE_REVIEWED_CORRECTION, "uid-A", reason="N07 interleaved approval correction"
            )
            _bump_source_revision(db, predmet_id)
            injected.append(True)
        return result

    monkeypatch.setattr(drafting, "_n06_izvori_svezi", freshness_then_interleave)
    approval = k.post(
        f"/api/staging/{stage_id}/approve",
        json={"sha256": expected_sha, "rev": expected_rev},
        headers=A,
    )

    assert injected == [True], "the real freshness decision must pass before the source writer interleaves"
    assert approval.status_code == 409, approval.text
    assert row["tekst"] == approved_text
    assert row["status"] == "pending"
    assert row["quality_detail"]["n06_client_reply"]["odobrenje"] is None
    assert sum(x["tabela"] == "rpc:n06_approve_client_reply_if_current" for x in db.dnevnik) == 1
    assert not any(x.get("action") == "klijentski_nacrt_odobren" for x in db.tabele.get("audit_immutable", []))
    assert entity["corrected_value"] == LATE_REVIEWED_CORRECTION
    assert document["tekst_sadrzaj"].find(SOURCE_MARKER) >= 0


def test_n07_publication_rpc_failure_refunds_and_never_stages(solo, monkeypatch):
    k, db = solo
    predmet_id, _document, _entity = _case_with_reviewed_source(k, db)
    multi_agent, _provider_calls, drain = _install_provider(monkeypatch, db)
    effects = []

    async def consume(*_args, **_kwargs):
        effects.append("consume")
        return 10

    async def refund(*_args, **_kwargs):
        effects.append("refund")

    monkeypatch.setattr(multi_agent.UsageService, "consume", staticmethod(consume))
    monkeypatch.setattr(multi_agent.UsageService, "refund", staticmethod(refund))
    db.greske["rpc:n06_publish_client_reply_if_current"] = RuntimeError("synthetic PostgREST unavailable")

    response = _draft_request(k, predmet_id)
    drain()

    assert response.status_code == 503, response.text
    assert effects == ["consume", "refund"]
    assert not db.tabele.get("staging_memory", [])
    assert not any(x.get("action") == "drafting_generisan" for x in db.tabele.get("audit_immutable", []))


def test_n07_approval_rpc_failure_keeps_saved_revision_pending(solo, monkeypatch, future_n07_approval_enabled):
    k, db = solo
    predmet_id, _document, _entity = _case_with_reviewed_source(k, db)
    _multi_agent, _provider_calls, drain = _install_provider(monkeypatch, db)
    response = _draft_request(k, predmet_id)
    drain()
    assert response.status_code == 200, response.text
    stage_id = response.json()["staging_id"]
    row = next(x for x in db.tabele["staging_memory"] if x["id"] == stage_id)
    expected_sha = _sha(row["tekst"])
    expected_rev = row["quality_detail"]["n06_rev"]
    db.greske["rpc:n06_approve_client_reply_if_current"] = RuntimeError("synthetic PostgREST unavailable")

    approval = k.post(f"/api/staging/{stage_id}/approve",
                      json={"sha256": expected_sha, "rev": expected_rev}, headers=A)

    assert approval.status_code == 503, approval.text
    assert row["status"] == "pending"
    assert row["quality_detail"]["n06_client_reply"]["odobrenje"] is None
    assert not any(x.get("action") == "klijentski_nacrt_odobren" for x in db.tabele.get("audit_immutable", []))


def test_n07_n06_prompt_excludes_auxiliary_hearing_context_outside_source_snapshot(solo, monkeypatch):
    k, db = solo
    predmet_id, _document, _entity = _case_with_reviewed_source(k, db)
    marker = "N07-UNSNAPSHOTTED-HEARING-MARKER"
    db.tabele.setdefault("rocista", []).append({
        "id": "n07-hearing-row", "predmet_id": predmet_id, "user_id": "uid-A",
        "sud": marker, "datum": "2027-02-03", "status": "aktivan",
    })
    _multi_agent, provider_calls, drain = _install_provider(monkeypatch, db)

    response = _draft_request(k, predmet_id)
    drain()

    assert response.status_code == 200, response.text
    assert provider_calls and SOURCE_MARKER in provider_calls[0]
    assert marker not in provider_calls[0]
    opened = k.get(f"/api/staging/{response.json()['staging_id']}", headers=A)
    assert opened.status_code == 200, opened.text
    assert opened.json()["client_reply"]["stanje_izvora"] == "AKTUELNI_SNAPSHOT"


def test_n07_missing_source_revision_fails_closed_before_provider_or_charge(solo, monkeypatch):
    k, db = solo
    predmet_id, _document, _entity = _case_with_reviewed_source(k, db)
    matter = next(row for row in db.tabele["predmeti"] if row.get("id") == predmet_id)
    matter.pop("n06_source_revision", None)
    _multi_agent, provider_calls, drain = _install_provider(monkeypatch, db)
    stages_before = len(db.tabele.get("staging_memory", []))
    charges_before = len(getattr(db, "naplate", []))

    response = _draft_request(k, predmet_id)
    drain()

    assert response.status_code == 503, response.text
    assert provider_calls == []
    assert len(db.tabele.get("staging_memory", [])) == stages_before
    assert len(getattr(db, "naplate", [])) == charges_before
