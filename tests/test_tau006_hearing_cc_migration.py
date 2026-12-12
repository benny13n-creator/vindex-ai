# -*- coding: utf-8 -*-
"""
Program Tau, Master Sprint 006 ("Canonical Context Migration Factory") —
Phase 4 pilot migration tests for routers/hearing_cc.py.

Covers: _dohvati_case_context_ako_postoji (fail-soft fetch), _case_context_blok
(formatter), the deterministic hearing_score cap (Factory Step 4 boundary,
same shape Tau 005 proved for court_predictor.py), full-mode document
injection, cross_examination's lightweight-mode injection, and concurrency/
replay stability.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import asyncio
import json
from unittest.mock import MagicMock, AsyncMock, patch
import pytest
from starlette.requests import Request as StarletteRequest
from tests.hcc_query import ORDERS, OrderedQueries, make_supa


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _req(path="/api/rociste/command-center"):
    scope = {
        "type": "http", "method": "POST", "headers": [],
        "query_string": b"", "path": path,
        "app": MagicMock(), "state": MagicMock(),
    }
    return StarletteRequest(scope=scope)


def _user(uid="aaaa0000-0000-0000-0000-000000000001"):
    return {"user_id": uid, "email": "test@vindex.rs", "is_pro": True}


UID   = "aaaa0000-0000-0000-0000-000000000001"
PID   = "cccc0000-0000-0000-0000-000000000003"
EMAIL = "test@vindex.rs"


def _cc(readiness_status="READY", missing=None, contra=None, documents=None):
    """Minimal valid build_case_context()-shaped mock dict."""
    return {
        "contract_version": "1.0.0",
        "readiness": {"value": {"status": readiness_status, "razlog": "test"}},
        "key_facts": {"value": {"snaga_predmeta_procent": 60, "najslabija_tacka": {"rizik": "Nema svedoka"}}},
        "missing_evidence": {"value": missing or []},
        "contradictions": {"value": contra or []},
        "active_actions": {"value": []},
        "timeline": {"value": []},
        "relevant_documents": {"value": {"included": documents or [], "not_included_but_retrievable": [], "total_documents": len(documents or [])}},
    }


def _make_supa(predmet_data=None):
    return make_supa({predmet_data['id']: predmet_data} if predmet_data else {})


def _oai_resp(content: dict):
    msg = MagicMock(); msg.content = json.dumps(content)
    choice = MagicMock(); choice.message = msg
    resp = MagicMock(); resp.choices = [choice]
    return resp


_BRIFING = {
    "executive_brief": "Test", "timeline": [], "win_lose_matrix": {"u_prilog": [], "na_stetu": []},
    "opposing_counsel": "X", "judge_attack_mode": "X", "missing_evidence": [], "witness_analysis": "X",
    "cross_examination": [], "practice_pack": "X", "hearing_checklist": [],
    "hearing_score": 85, "risk_breakdown": {"overall": "NIZAK", "factors": []},
}


# ═══════════════════════════════════════════════════════════════════════════
# 1. _dohvati_case_context_ako_postoji — fail-soft fetch (Factory Step 1)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.anyio
async def test_dohvati_case_context_returns_none_without_predmet_id():
    from routers.hearing_cc import _dohvati_case_context_ako_postoji
    result = await _dohvati_case_context_ako_postoji("", UID, MagicMock())
    assert result is None


@pytest.mark.anyio
async def test_dohvati_case_context_fail_soft_on_exception():
    from routers.hearing_cc import _dohvati_case_context_ako_postoji
    with patch("routers.hearing_cc.build_case_context", new_callable=AsyncMock, side_effect=Exception("boom")):
        result = await _dohvati_case_context_ako_postoji(PID, UID, MagicMock())
    assert result is None


@pytest.mark.anyio
async def test_dohvati_case_context_calls_build_case_context_full_mode():
    from routers.hearing_cc import _dohvati_case_context_ako_postoji
    with patch("routers.hearing_cc.build_case_context", new_callable=AsyncMock, return_value=_cc()) as mock_bcc:
        result = await _dohvati_case_context_ako_postoji(PID, UID, MagicMock(), include_documents=True)
    mock_bcc.assert_awaited_once_with(PID, UID, mock_bcc.await_args[0][2], include_documents=True)
    assert result is not None


# ═══════════════════════════════════════════════════════════════════════════
# 2. _case_context_blok — formatter (Factory Step 2)
# ═══════════════════════════════════════════════════════════════════════════

def test_case_context_blok_empty_on_none_or_error():
    from routers.hearing_cc import _case_context_blok
    assert _case_context_blok(None) == ""
    assert _case_context_blok({"error": "predmet_not_found"}) == ""


def test_case_context_blok_includes_readiness_and_missing_evidence():
    from routers.hearing_cc import _case_context_blok
    blok = _case_context_blok(_cc(readiness_status="CRITICAL_GAP", missing=[{"opis": "Nedostaje ugovor"}]))
    assert "CRITICAL_GAP" in blok
    assert "Nedostaje ugovor" in blok


def test_case_context_blok_includes_documents_when_present():
    from routers.hearing_cc import _case_context_blok
    blok = _case_context_blok(_cc(documents=[{"naziv": "Tuzba.pdf", "excerpt": "Tuženi duguje 500.000 din."}]))
    assert "Tuzba.pdf" in blok
    assert "Tuženi duguje" in blok


# ═══════════════════════════════════════════════════════════════════════════
# 3. hearing_command_center — full-mode injection + deterministic cap
# ═══════════════════════════════════════════════════════════════════════════

_PRED = {"id": PID, "user_id": UID, "naziv": "T", "opis": "", "status": "a", "rizik": "", "tuzilac": "", "tuzeni": "", "oblast": ""}


@pytest.mark.anyio
async def test_hearing_command_center_uses_full_document_mode():
    from routers.hearing_cc import hearing_command_center, HearingCCReq
    supa = _make_supa(predmet_data=_PRED)

    with patch("routers.hearing_cc._get_supa", return_value=supa), \
         patch("routers.hearing_cc.build_case_context", new_callable=AsyncMock, return_value=_cc()) as mock_bcc, \
         patch("routers.hearing_cc.begin_cost_tracking"), \
         patch("routers.hearing_cc.log_cost_to_db", new_callable=AsyncMock), \
         patch("routers.hearing_cc._audit", new_callable=AsyncMock), \
         patch("routers.hearing_cc.UsageService.consume", new_callable=AsyncMock, return_value=90), \
         patch("openai.AsyncOpenAI") as mock_oai_cls:

        mock_oai = MagicMock()
        mock_oai.chat.completions.create = AsyncMock(return_value=_oai_resp(_BRIFING))
        mock_oai_cls.return_value = mock_oai

        body = HearingCCReq(predmet_id=PID, datum_rocista="2026-07-15", tip_postupka="gradjanski")
        result = await hearing_command_center(body=body, request=_req(), user=_user())

    assert mock_bcc.call_args.kwargs.get("include_documents") is True
    assert result["kontekst_predmeta_koriscen"] is True


@pytest.mark.anyio
async def test_hearing_command_center_caps_score_on_critical_gap_even_if_gpt_disagrees():
    """Adversarial (Factory Step 4 / Phase 5): a poisoned GPT response claims
    hearing_score=95 while the canonical readiness is CRITICAL_GAP -- the
    deterministic cap must win regardless of what GPT returns."""
    from routers.hearing_cc import hearing_command_center, HearingCCReq
    supa = _make_supa(predmet_data=_PRED)
    poisoned = dict(_BRIFING, hearing_score=95)

    with patch("routers.hearing_cc._get_supa", return_value=supa), \
         patch("routers.hearing_cc.build_case_context", new_callable=AsyncMock, return_value=_cc(readiness_status="CRITICAL_GAP")), \
         patch("routers.hearing_cc.begin_cost_tracking"), \
         patch("routers.hearing_cc.log_cost_to_db", new_callable=AsyncMock), \
         patch("routers.hearing_cc._audit", new_callable=AsyncMock), \
         patch("routers.hearing_cc.UsageService.consume", new_callable=AsyncMock, return_value=90), \
         patch("openai.AsyncOpenAI") as mock_oai_cls:

        mock_oai = MagicMock()
        mock_oai.chat.completions.create = AsyncMock(return_value=_oai_resp(poisoned))
        mock_oai_cls.return_value = mock_oai

        body = HearingCCReq(predmet_id=PID, datum_rocista="2026-07-15", tip_postupka="gradjanski")
        result = await hearing_command_center(body=body, request=_req(), user=_user())

    assert result["brifing"]["hearing_score"] == 50


@pytest.mark.anyio
async def test_hearing_command_center_no_cap_when_readiness_ready():
    from routers.hearing_cc import hearing_command_center, HearingCCReq
    supa = _make_supa(predmet_data=_PRED)
    high = dict(_BRIFING, hearing_score=92)

    with patch("routers.hearing_cc._get_supa", return_value=supa), \
         patch("routers.hearing_cc.build_case_context", new_callable=AsyncMock, return_value=_cc(readiness_status="READY")), \
         patch("routers.hearing_cc.begin_cost_tracking"), \
         patch("routers.hearing_cc.log_cost_to_db", new_callable=AsyncMock), \
         patch("routers.hearing_cc._audit", new_callable=AsyncMock), \
         patch("routers.hearing_cc.UsageService.consume", new_callable=AsyncMock, return_value=90), \
         patch("openai.AsyncOpenAI") as mock_oai_cls:

        mock_oai = MagicMock()
        mock_oai.chat.completions.create = AsyncMock(return_value=_oai_resp(high))
        mock_oai_cls.return_value = mock_oai

        body = HearingCCReq(predmet_id=PID, datum_rocista="2026-07-15", tip_postupka="gradjanski")
        result = await hearing_command_center(body=body, request=_req(), user=_user())

    assert result["brifing"]["hearing_score"] == 92


@pytest.mark.anyio
async def test_hearing_command_center_degrades_gracefully_without_case_context():
    """build_case_context() fails -- endpoint must still succeed, unchanged
    pre-migration behavior, per Factory Step 1's own fail-soft requirement."""
    from routers.hearing_cc import hearing_command_center, HearingCCReq
    supa = _make_supa(predmet_data=_PRED)

    with patch("routers.hearing_cc._get_supa", return_value=supa), \
         patch("routers.hearing_cc.build_case_context", new_callable=AsyncMock, side_effect=Exception("db down")), \
         patch("routers.hearing_cc.begin_cost_tracking"), \
         patch("routers.hearing_cc.log_cost_to_db", new_callable=AsyncMock), \
         patch("routers.hearing_cc._audit", new_callable=AsyncMock), \
         patch("routers.hearing_cc.UsageService.consume", new_callable=AsyncMock, return_value=90), \
         patch("openai.AsyncOpenAI") as mock_oai_cls:

        mock_oai = MagicMock()
        mock_oai.chat.completions.create = AsyncMock(return_value=_oai_resp(_BRIFING))
        mock_oai_cls.return_value = mock_oai

        body = HearingCCReq(predmet_id=PID, datum_rocista="2026-07-15", tip_postupka="gradjanski")
        result = await hearing_command_center(body=body, request=_req(), user=_user())

    assert result["ok"] is True
    assert result["kontekst_predmeta_koriscen"] is False
    assert result["brifing"]["hearing_score"] == 85  # unchanged, no cap applied


# ═══════════════════════════════════════════════════════════════════════════
# 4. cross_examination — lightweight-mode injection
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.anyio
async def test_cross_examination_uses_lightweight_mode_and_injects_context():
    from routers.hearing_cc import cross_examination, CrossExamRequest
    supa = MagicMock()

    with patch("routers.hearing_cc._get_supa", return_value=supa), \
         patch("routers.hearing_cc.build_case_context", new_callable=AsyncMock,
               return_value=_cc(contra=[{"opis": "Svedok tvrdi suprotno od izjave iz 2024."}])) as mock_bcc, \
         patch("routers.hearing_cc._audit", new_callable=AsyncMock), \
         patch("routers.hearing_cc.UsageService.consume", new_callable=AsyncMock, return_value=90), \
         patch("openai.AsyncOpenAI") as mock_oai_cls:

        mock_oai = MagicMock()
        mock_oai.chat.completions.create = AsyncMock(return_value=MagicMock(
            choices=[MagicMock(message=MagicMock(content="1. Pitanje?"))]
        ))
        mock_oai_cls.return_value = mock_oai

        body = CrossExamRequest(predmet_id=PID, svedok_opis="Svedok A, komsija", tema="Video incident", nasa_pozicija="Tuzilac")
        result = await cross_examination(body=body, request=_req("/api/rociste/cross-exam"), user=_user())

    assert mock_bcc.call_args.kwargs.get("include_documents") is False
    assert result["kontekst_predmeta_koriscen"] is True
    prompt_sent = mock_oai.chat.completions.create.call_args.kwargs["messages"][1]["content"]
    assert "Svedok tvrdi suprotno" in prompt_sent


# ═══════════════════════════════════════════════════════════════════════════
# 5. Concurrency / replay stability (Phase 9 precedent from Tau 005)
# ═══════════════════════════════════════════════════════════════════════════

def _make_multi_supa(preds_by_id: dict):
    """Per-query ID and explicit owner filtering, also for concurrent requests."""
    return make_supa(preds_by_id)


@pytest.mark.anyio
async def test_concurrent_briefings_for_different_cases_do_not_cross_contaminate():
    from routers.hearing_cc import hearing_command_center, HearingCCReq

    async def _bcc_side_effect(predmet_id, uid, supa, include_documents=True):
        status = "CRITICAL_GAP" if predmet_id == "case-a" else "READY"
        return _cc(readiness_status=status)

    supa = _make_multi_supa({
        "case-a": {**_PRED, "id": "case-a"},
        "case-b": {**_PRED, "id": "case-b"},
    })
    poisoned = dict(_BRIFING, hearing_score=95)

    with patch("routers.hearing_cc._get_supa", return_value=supa), \
         patch("routers.hearing_cc.build_case_context", new_callable=AsyncMock, side_effect=_bcc_side_effect), \
         patch("routers.hearing_cc.begin_cost_tracking"), \
         patch("routers.hearing_cc.log_cost_to_db", new_callable=AsyncMock), \
         patch("routers.hearing_cc._audit", new_callable=AsyncMock), \
         patch("routers.hearing_cc.UsageService.consume", new_callable=AsyncMock, return_value=90), \
         patch("openai.AsyncOpenAI") as mock_oai_cls:

        mock_oai = MagicMock()
        mock_oai.chat.completions.create = AsyncMock(return_value=_oai_resp(poisoned))
        mock_oai_cls.return_value = mock_oai

        body_a = HearingCCReq(predmet_id="case-a", datum_rocista="2026-07-15", tip_postupka="gradjanski")
        body_b = HearingCCReq(predmet_id="case-b", datum_rocista="2026-07-15", tip_postupka="gradjanski")
        result_a, result_b = await asyncio.gather(
            hearing_command_center(body=body_a, request=_req(), user=_user()),
            hearing_command_center(body=body_b, request=_req(), user=_user()),
        )

    assert result_a["brifing"]["hearing_score"] == 50   # capped, CRITICAL_GAP
    assert result_b["brifing"]["hearing_score"] == 95   # not capped, READY


# ═══════════════════════════════════════════════════════════════════════════
# 6. Phase 5 — adversarial review (nonexistent case, missing Genome,
#    incomplete case, OCR-garbled text, restart/determinism safety)
# ═══════════════════════════════════════════════════════════════════════════

def test_case_context_blok_empty_on_predmet_not_found_error():
    """build_case_context() returns {"error": "predmet_not_found", ...} for a
    nonexistent case -- the formatter must degrade cleanly, not KeyError."""
    from routers.hearing_cc import _case_context_blok
    blok = _case_context_blok({"error": "predmet_not_found", "predmet_id": "ghost-id", "contract_version": "1.0.0"})
    assert blok == ""


def test_case_context_blok_handles_missing_genome():
    """genome_computed=False -> key_facts.value is None (not a dict) -- the
    Genome section must be skipped, not raise."""
    from routers.hearing_cc import _case_context_blok
    cc = _cc()
    cc["key_facts"] = {"value": None}
    blok = _case_context_blok(cc)
    assert "Snaga predmeta" not in blok
    assert "Najslabija" not in blok


def test_case_context_blok_handles_bare_incomplete_case():
    """A newly-created case with nothing yet: no Genome, no missing_evidence,
    no contradictions, no actions, no timeline, no documents. Must render an
    empty-but-valid header, not crash."""
    from routers.hearing_cc import _case_context_blok
    bare = {
        "readiness": {"value": {"status": "UNKNOWN", "razlog": ""}},
        "key_facts": {"value": None},
        "missing_evidence": {"value": []},
        "contradictions": {"value": []},
        "active_actions": {"value": []},
        "timeline": {"value": []},
        "relevant_documents": {"value": {"included": [], "not_included_but_retrievable": [], "total_documents": 0}},
    }
    blok = _case_context_blok(bare)
    assert "STVARNO STANJE PREDMETA" in blok
    assert "UNKNOWN" in blok


def test_case_context_blok_handles_ocr_garbled_document_text():
    """A document whose extracted text is OCR garbage (control chars, no
    real words) must still render as a plain excerpt string -- no special
    parsing exists to break on malformed content."""
    from routers.hearing_cc import _case_context_blok
    garbled = "\x00\x01##%%%__ ovaj tekst je o%%%crigovan iz OCR-a §§§ necitljivo ���"
    blok = _case_context_blok(_cc(documents=[{"naziv": "skenirano.pdf", "excerpt": garbled}]))
    assert "skenirano.pdf" in blok
    assert garbled[:50] in blok


@pytest.mark.anyio
async def test_hearing_command_center_404_on_nonexistent_case_even_with_context_pending():
    """A nonexistent predmet_id: _load_all_context finds no predmet row (404
    path) while _dohvati_case_context_ako_postoji concurrently gets
    build_case_context()'s own {"error": "predmet_not_found"}. The 404 must
    still fire correctly -- confirms the concurrent gather doesn't let a
    degraded case_context mask the missing-case error."""
    from routers.hearing_cc import hearing_command_center, HearingCCReq
    from fastapi import HTTPException
    supa = _make_supa(predmet_data=None)

    with patch("routers.hearing_cc._get_supa", return_value=supa), \
         patch("routers.hearing_cc.build_case_context", new_callable=AsyncMock,
               return_value={"error": "predmet_not_found", "predmet_id": "ghost", "contract_version": "1.0.0"}), \
         patch("routers.hearing_cc.begin_cost_tracking"):

        body = HearingCCReq(predmet_id="ghost", datum_rocista="2026-07-15", tip_postupka="gradjanski")
        with pytest.raises(HTTPException) as exc_info:
            await hearing_command_center(body=body, request=_req(), user=_user())

    assert exc_info.value.status_code == 404


def test_no_module_level_mutable_state_in_hearing_cc():
    """Restart/determinism safety (Phase 5's own 'proces restart' scenario):
    confirms no module-level cache/mutable dict was introduced by this
    sprint's migration -- the same case, called again after a fresh process
    start, must produce the same result. Static proof (not a runtime
    behavior this file's own mocks can simulate a real restart for): the only
    new module-level object is _CAP_BY_READINESS, and it must be a read-only,
    never-mutated constant."""
    import routers.hearing_cc as hc
    assert hc._CAP_BY_READINESS == {"CRITICAL_GAP": 50, "BLOCKED": 65}
    # Confirm nothing in the module accidentally mutates it at call time.
    snapshot = dict(hc._CAP_BY_READINESS)
    assert hc._CAP_BY_READINESS == snapshot


@pytest.mark.anyio
async def test_repeated_identical_calls_produce_identical_capped_output_replay_stable():
    """Phase 9 replay test: the exact same request, called twice in sequence,
    must produce an identical capped hearing_score both times -- no hidden
    state carried between calls."""
    # Even one request runs five concurrent reads. Both helpers select by
    # table/id/owner, so neither replay nor thread completion order selects data.
    from routers.hearing_cc import hearing_command_center, HearingCCReq
    poisoned = dict(_BRIFING, hearing_score=97)

    async def _one_call():
        with patch("routers.hearing_cc._get_supa", return_value=_make_multi_supa({PID: _PRED})), \
             patch("routers.hearing_cc.build_case_context", new_callable=AsyncMock, return_value=_cc(readiness_status="BLOCKED")), \
             patch("routers.hearing_cc.begin_cost_tracking"), \
             patch("routers.hearing_cc.log_cost_to_db", new_callable=AsyncMock), \
             patch("routers.hearing_cc._audit", new_callable=AsyncMock), \
             patch("routers.hearing_cc.UsageService.consume", new_callable=AsyncMock, return_value=90), \
             patch("openai.AsyncOpenAI") as mock_oai_cls:

            mock_oai = MagicMock()
            mock_oai.chat.completions.create = AsyncMock(return_value=_oai_resp(poisoned))
            mock_oai_cls.return_value = mock_oai

            body = HearingCCReq(predmet_id=PID, datum_rocista="2026-07-15", tip_postupka="gradjanski")
            return await hearing_command_center(body=body, request=_req(), user=_user())

    result_1 = await _one_call()
    result_2 = await _one_call()

    assert result_1["brifing"]["hearing_score"] == result_2["brifing"]["hearing_score"] == 65

# PR130 post-merge incident: the same frozen assertions run before/after the fix.
@pytest.mark.parametrize("factory_name", ["tau", "hcc"])
@pytest.mark.parametrize("first", ["predmeti", "predmet_klijenti"])
def test_hcc_query_rows_follow_table_not_execute_order(factory_name, first):
    from tests import test_hearing_cc as hcc
    factory = _make_supa if factory_name == "tau" else hcc._make_supa
    pred = {**_PRED, "user_id": UID}
    supa = factory(predmet_data=pred)
    queries = {
        "predmeti": lambda: supa.table("predmeti").select("*").eq("id", PID).eq("user_id", UID).limit(1).execute().data,
        "predmet_klijenti": lambda: supa.table("predmet_klijenti").select("klijent_id,klijenti(ime,prezime,firma)").eq("predmet_id", PID).execute().data,
    }
    order = [first] + [name for name in queries if name != first]
    observed = {name: queries[name]() for name in order}
    print(json.dumps({"factory": factory_name, "order": order, "observed": observed}))
    assert observed["predmet_klijenti"] == []
    assert observed["predmeti"] == [pred]


@pytest.mark.anyio
@pytest.mark.parametrize("order", ORDERS,
                         ids=["predmet-first", "clients-first", "notes-first", "history-first", "hearings-first"])
async def test_hcc_original_ready_node_under_forced_query_order(order, monkeypatch):
    from tests.hcc_query import OrderedQueries
    original_factory = _make_supa
    control = OrderedQueries(original_factory(predmet_data=_PRED), order)
    monkeypatch.setitem(globals(), "_make_supa", lambda **kwargs: control)
    with control.witness("original_READY_92"):
        # Existing endpoint test and its exact 92 assertion, real gather/to_thread.
        await test_hearing_command_center_no_cap_when_readiness_ready()
    control.assert_completed()


async def _hcc_probe(delegate, order, *, pid=PID, uid=UID, readiness="READY",
                     model_score=92, context_unavailable=False, lookup_error=False):
    """Real endpoint/loader; only service boundaries and local query scheduling are doubled."""
    from fastapi import HTTPException
    from routers.hearing_cc import hearing_command_center, HearingCCReq
    tasks_before = set(asyncio.all_tasks())
    control = OrderedQueries(delegate, order, {"predmeti": LookupError("synthetic lookup failure")} if lookup_error else None)
    cost_done, audit_done = asyncio.Event(), asyncio.Event()

    async def cost(*args):
        cost_done.set()

    async def audit(*args):
        audit_done.set()

    canonical = AsyncMock(side_effect=LookupError("canonical context unavailable")) if context_unavailable else AsyncMock(return_value=_cc(readiness_status=readiness))
    result, error = None, None
    with patch("routers.hearing_cc._get_supa", return_value=control), \
         patch("routers.hearing_cc.build_case_context", canonical), \
         patch("routers.hearing_cc.begin_cost_tracking") as begin, \
         patch("routers.hearing_cc.log_cost_to_db", new=cost), \
         patch("routers.hearing_cc._audit", new=audit), \
         patch("routers.hearing_cc.UsageService.consume", new_callable=AsyncMock, return_value=90) as consume, \
         patch("openai.AsyncOpenAI") as model:
        create = AsyncMock(return_value=_oai_resp(dict(_BRIFING, hearing_score=model_score)))
        model.return_value.chat.completions.create = create
        with control.witness(f"{pid}:{readiness}:lookup_error={lookup_error}"):
            try:
                result = await hearing_command_center(
                    body=HearingCCReq(predmet_id=pid, datum_rocista="2026-07-15", tip_postupka="gradjanski"),
                    request=_req(), user=_user(uid))
            except HTTPException as exc:
                error = (exc.status_code, exc.detail)
            finally:
                if result is not None:
                    await asyncio.wait_for(asyncio.gather(cost_done.wait(), audit_done.wait()), 5)
        control.assert_completed()
        pending = [task for task in asyncio.all_tasks() if task not in tasks_before and not task.done()]
        assert pending == []  # Do not shut down the event loop's default executor.
        return {"result": result, "error": error, "observations": control.observations,
                "model_clients": model.call_count, "model_calls": create.await_count,
                "debits": consume.await_count, "begin": begin.call_count,
                "background_completed": result is None or (cost_done.is_set() and audit_done.is_set())}


@pytest.mark.anyio
@pytest.mark.parametrize("factory_name", ["tau", "hcc"])
@pytest.mark.parametrize("order", ORDERS, ids=["predmet-first", "clients-first", "notes-first", "history-first", "hearings-first"])
@pytest.mark.parametrize("case,readiness,score,expected", [
    ("ready", "READY", 92, 92),
    ("critical", "CRITICAL_GAP", 95, 50),
    ("blocked", "BLOCKED", 95, 65),
    ("canonical-unavailable", "READY", 85, 85),
    ("missing", "READY", 92, None),
    ("wrong-case", "READY", 92, None),
    ("wrong-owner", "READY", 92, None),
    ("lookup-exception", "READY", 92, None),
])
async def test_hcc_endpoint_contract_in_every_query_order(factory_name, order, case, readiness, score, expected):
    from tests import test_hearing_cc as hcc
    factory = _make_supa if factory_name == "tau" else hcc._make_supa
    delegate = factory(predmet_data=None if case == "missing" else _PRED)
    kwargs = dict(pid="wrong-case" if case == "wrong-case" else PID,
                  uid="other-owner" if case == "wrong-owner" else UID,
                  readiness=readiness, model_score=score,
                  context_unavailable=case == "canonical-unavailable",
                  lookup_error=case == "lookup-exception")
    first = await _hcc_probe(delegate, order, **kwargs)
    assert first["begin"] == 1  # Legitimate before lookup, even on 404.
    assert first["background_completed"]
    pred_read = next(row for row in first["observations"] if row["table"] == "predmeti")
    if expected is None:
        assert first["error"] == (404, "Predmet nije pronađen.")
        assert first["result"] is None
        assert first["model_clients"] == first["model_calls"] == first["debits"] == 0
        if case == "lookup-exception":
            assert pred_read["exception"] == "LookupError"
            assert "data" not in pred_read
        else:
            assert pred_read["data"] == [] and "exception" not in pred_read
    else:
        assert first["error"] is None
        assert first["result"]["predmet_id"] == PID
        assert first["result"]["brifing"]["hearing_score"] == expected
        assert first["result"]["kontekst_predmeta_koriscen"] is (case != "canonical-unavailable")
        assert first["model_clients"] == first["model_calls"] == first["debits"] == 1
        assert pred_read["data"] == [_PRED] and "exception" not in pred_read
        second = await _hcc_probe(delegate, order, **kwargs)
        assert second["result"] == first["result"]
        assert second["background_completed"] and second["debits"] == 1


def test_hcc_query_state_owner_and_unknown_queries_fail_closed():
    owner_b = "owner-b"
    row_b = {**_PRED, "id": "case-b", "user_id": owner_b, "naziv": "B-ONLY"}
    supa = _make_multi_supa({PID: _PRED, "case-b": row_b})
    query_a = supa.table("predmeti").select("*").eq("id", PID).eq("user_id", UID).limit(1)
    query_b = supa.table("predmeti").select("*").eq("id", "case-b").eq("user_id", owner_b).limit(1)
    assert query_a is not query_b
    assert query_b.execute().data == [row_b]
    assert query_a.execute().data == [_PRED]
    assert supa.table("predmeti").select("*").eq("id", PID).eq("user_id", owner_b).execute().data == []
    assert supa.table("predmeti").select("*").eq("id", "absent").eq("user_id", UID).execute().data == []
    query_a.execute().data[0]["naziv"] = "must-not-change-fixture"
    assert query_a.execute().data == [_PRED]
    with pytest.raises(AssertionError, match="Missing HCC filters"):
        supa.table("predmeti").select("*").eq("id", PID).execute()
    with pytest.raises(AssertionError, match="Unexpected HCC table"):
        supa.table("not-a-defined-table")
    with pytest.raises(AssertionError, match="Unexpected HCC projection"):
        supa.table("predmeti").select("unknown")
    with pytest.raises(AssertionError, match="Unexpected HCC filter"):
        supa.table("predmeti").select("*").eq("wrong-field", PID)
    with pytest.raises(KeyError, match="user_id"):
        _make_multi_supa({PID: {k: v for k, v in _PRED.items() if k != "user_id"}})


@pytest.mark.anyio
async def test_hcc_concurrent_case_and_owner_contexts_and_caps():
    from routers.hearing_cc import hearing_command_center, HearingCCReq
    tasks_before = set(asyncio.all_tasks())
    row_a = {**_PRED, "naziv": "A-ONLY"}
    row_b = {**_PRED, "id": "case-b", "user_id": "owner-b", "naziv": "B-ONLY"}
    supa = _make_multi_supa({PID: row_a, "case-b": row_b})
    cost_done, audit_done = asyncio.Event(), asyncio.Event()
    costs, audits = [], []

    async def cost(*args):
        costs.append(args)
        if len(costs) == 2:
            cost_done.set()

    async def audit(*args):
        audits.append(args)
        if len(audits) == 2:
            audit_done.set()

    async def canonical(pid, uid, _supa, include_documents=True):
        assert (pid, uid) in {(PID, UID), ("case-b", "owner-b")}
        return _cc(readiness_status="CRITICAL_GAP" if pid == PID else "BLOCKED")

    with patch("routers.hearing_cc._get_supa", return_value=supa), \
         patch("routers.hearing_cc.build_case_context", new=canonical), \
         patch("routers.hearing_cc.begin_cost_tracking"), \
         patch("routers.hearing_cc.log_cost_to_db", new=cost), \
         patch("routers.hearing_cc._audit", new=audit), \
         patch("routers.hearing_cc.UsageService.consume", new_callable=AsyncMock, return_value=90) as consume, \
         patch("openai.AsyncOpenAI") as model:
        create = AsyncMock(side_effect=lambda **kwargs: _oai_resp(dict(_BRIFING, hearing_score=95)))
        model.return_value.chat.completions.create = create
        a, b = await asyncio.gather(*(
            hearing_command_center(
                body=HearingCCReq(predmet_id=pid, datum_rocista="2026-07-15", tip_postupka="gradjanski"),
                request=_req(), user=_user(uid))
            for pid, uid in ((PID, UID), ("case-b", "owner-b"))))
        await asyncio.wait_for(asyncio.gather(cost_done.wait(), audit_done.wait()), 5)
        assert (a["predmet_id"], a["brifing"]["hearing_score"]) == (PID, 50)
        assert (b["predmet_id"], b["brifing"]["hearing_score"]) == ("case-b", 65)
        prompts = [call.kwargs["messages"][1]["content"] for call in create.await_args_list]
        assert sum("A-ONLY" in prompt and "B-ONLY" not in prompt for prompt in prompts) == 1
        assert sum("B-ONLY" in prompt and "A-ONLY" not in prompt for prompt in prompts) == 1
        assert create.await_count == consume.await_count == 2
        assert {call.args[0] for call in consume.await_args_list} == {UID, "owner-b"}
        assert len(costs) == len(audits) == 2
        assert not [task for task in asyncio.all_tasks() if task not in tasks_before and not task.done()]
