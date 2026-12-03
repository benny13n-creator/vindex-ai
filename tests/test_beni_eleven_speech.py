"""Actual speech handlers/service with synthetic auth/store and MockTransport.

No ElevenLabs provider, production DB/auth parity, audible quality, or billing proof is claimed.
Only storage/source/identity boundaries are synthetic; no prebuilt speech plan or
provider result bypasses the real resolver, policy, ElevenLabs binary adapter or WAV validator.
"""
import asyncio
import base64
import copy
import hashlib
import io
import json
import socket
import wave
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from slowapi.errors import RateLimitExceeded
from slowapi import _rate_limit_exceeded_handler

from routers import beni as routes
from shared import beni, beni_speech as speech, beni_speech_budget as budget, expert_review, permissions
from shared.eleven_speech_tts import ElevenSpeechConfig, ElevenSpeechTTS, SYNTHESIS_URL, MAX_TEXT_CHARS, VOICE, MODEL_ID
from shared.beni_repository import SupabaseRepository
from shared.rate import limiter, reset_limiter_state


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def wav():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(24000)
        output.writeframes(b"\0\0" * 24)
    return buffer.getvalue()


class Wire(httpx.AsyncByteStream):
    def __init__(self, value): self.value = value
    async def __aiter__(self): yield self.value


class Query:
    def __init__(self, store, table):
        self.store, self.table = store, table
        self.filters, self.single, self.cap = [], False, None
    def select(self, *args, **kwargs): return self
    def eq(self, key, value): self.filters.append((key, value)); return self
    def limit(self, cap): self.cap = cap; return self
    def maybe_single(self): self.single = True; return self
    def execute(self):
        rows = [r for r in self.store.tables[self.table]
                if all(str(r.get(k)) == str(v) for k, v in self.filters)]
        count = len(rows)
        rows = copy.deepcopy(rows if self.cap is None else rows[:self.cap])
        return SimpleNamespace(data=(rows[0] if rows else None) if self.single else rows, count=count)
    def __getattr__(self, name):
        if name in ("insert", "update", "upsert", "delete"):
            self.store.writes.append((self.table, name))
            raise AssertionError("Speech must not mutate storage")
        raise AttributeError(name)


class Store:
    def __init__(self):
        self.tables = {"predmeti": [], "staging_memory": [], "beni_projection": []}
        self.sources, self.writes = {}, []
    def table(self, name): return Query(self, name)


@pytest.fixture
def lab(monkeypatch):
    # Deny real DNS/egress while allowing Windows asyncio socketpair plumbing.
    real_connect = socket.socket.connect
    def forbidden(*args, **kwargs): raise AssertionError("Real network forbidden")
    def local_connect(sock, address):
        if sock.family == getattr(socket, "AF_UNIX", -1) or (
            isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1")
        ): return real_connect(sock, address)
        forbidden()
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket.socket, "connect", local_connect)
    monkeypatch.setenv("VINDEX_BENI_ENABLED", "1")
    monkeypatch.setenv("VINDEX_BENI_ELEVEN_TTS_ENABLED", "1")
    monkeypatch.setenv(speech.GRANTS_ENV, "[]")
    db = Store()
    state = SimpleNamespace(db=db, grants=[], users={}, calls=[], permission="allow", callback=None,
                            provider_status=200, provider_timeout=False, debits=[], auth_calls=[],
                            budget_calls=[], budget_reserved=[], budget_callback=None, budget_error=None)
    # Explicit service-boundary double only. Atomic monthly storage is qualified
    # by the repository/native lab tests, never by this in-memory reservation.
    async def reserve(supa, characters):
        assert supa is db and type(characters) is int and 1 <= characters <= 400
        state.budget_calls.append(characters)
        if state.budget_callback:
            result = state.budget_callback()
            if asyncio.iscoroutine(result): await result
        if state.budget_error == "exhausted": raise budget.BudgetExhausted()
        if state.budget_error == "ambiguous": state.budget_reserved.append(characters)
        if state.budget_error: raise budget.BudgetUnavailable()
        state.budget_reserved.append(characters)
        used = sum(state.budget_reserved)
        return budget.Reservation("2026-12", used, characters, 300000, 300000 - used)
    monkeypatch.setattr(speech, "reserve_characters", reserve)
    original_auth = routes.get_current_user
    async def auth(request: Request, credentials=None):
        name = request.headers.get("Authorization", "").removeprefix("Bearer ")
        state.auth_calls.append(name)
        if name not in state.users: raise HTTPException(401, "SYNTHETIC_AUTH_SECRET")
        return copy.deepcopy(state.users[name])
    async def policy(feature):
        assert feature == "multi_agent"
        if state.permission == "timeout": raise TimeoutError("PRIVATE_PERMISSION_MARKER")
        return {"aktivno": True, "status": "ACTIVE", "minimum_plan": "enterprise" if state.permission == "deny" else "basic"}
    async def dependencies(feature): return []
    monkeypatch.setattr(routes, "get_current_user", auth)
    monkeypatch.setattr(routes, "_get_supa", lambda: db)
    monkeypatch.setattr(permissions, "get_policy", policy)
    monkeypatch.setattr(permissions, "get_dependencies", dependencies)
    monkeypatch.setattr(permissions, "_is_founder", lambda email: False)
    monkeypatch.setattr(permissions, "_ensure_profile", lambda *a: {"subscription_type": "basic", "addons": []})
    async def snapshot(supa, uid, matter, task):
        assert supa is db
        assert task == "SYNTHETIC pregled"
        return "", copy.deepcopy(db.sources[(uid, matter)])
    monkeypatch.setattr(expert_review, "snapshot", snapshot)
    from shared.usage import UsageService
    async def debit(*args, **kwargs):
        state.debits.append((args, kwargs)); raise AssertionError("No usage debit")
    monkeypatch.setattr(UsageService, "consume", debit)
    monkeypatch.setattr(UsageService, "refund", debit)
    async def provider(request):
        assert state.budget_reserved, "Provider must follow a confirmed character reservation"
        assert str(request.url) == SYNTHESIS_URL == "https://api.elevenlabs.io/v1/text-to-speech/6WwXjDDEMyNmFG95zycZ/with-timestamps?output_format=wav_24000"
        assert request.method == "POST"
        body = json.loads(request.content)
        assert set(body) == {"model_id", "language_code", "text", "voice_settings"}
        assert body["model_id"] == MODEL_ID and body["language_code"] == "sr"
        assert body["voice_settings"] == {"stability": 0.5, "similarity_boost": 0.75}
        assert type(body["text"]) is str and body["text"].strip()
        state.calls.append({"text": body["text"], "voice": VOICE})
        if state.callback:
            result = state.callback()
            if asyncio.iscoroutine(result): await result
        if state.provider_timeout: raise httpx.ReadTimeout("PRIVATE_PROVIDER_MARKER", request=request)
        # Metadata and a synthetic PCM tone prove the transport contract only.
        # They never establish what a real provider audio clip says.
        text = body["text"]
        alignment = {"characters": list(text),
                     "character_start_times_seconds": [i / len(text) / 1000 for i in range(len(text))],
                     "character_end_times_seconds": [(i + 1) / len(text) / 1000 for i in range(len(text))]}
        envelope = json.dumps({"audio_base64": base64.b64encode(wav()).decode("ascii"), "alignment": alignment}).encode()
        return httpx.Response(state.provider_status, headers={"Content-Type": "application/json"}, stream=Wire(envelope))
    monkeypatch.setattr(speech, "transport", lambda: ElevenSpeechTTS(
        ElevenSpeechConfig("SYNTHETIC_DISABLED_KEY"), httpx.MockTransport(provider)))
    app = FastAPI()
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.dependency_overrides[original_auth] = auth
    app.include_router(routes.router)
    state.app = app
    reset_limiter_state()
    with TestClient(app, raise_server_exceptions=False) as client:
        state.client = client
        yield state
    reset_limiter_state()


def record(lab, name="A", kind="item", text=None, family="pregled_nalaza"):
    uid, matter, reference = str(uuid4()), str(uuid4()), str(uuid4())
    lab.users[name] = {"user_id": uid, "email": name + "@synthetic.invalid"}
    lab.db.tables["predmeti"].append({"id": matter, "user_id": uid, "naziv": "SYNTHETIC " + name})
    source = {"korekcije_pouzdano_proverene": True, "revision": 1, "dokumenti": []}
    lab.db.sources[(uid, matter)] = source
    if kind == "item":
        task_id = str(uuid4())
        parent = {"id": task_id, "user_id": uid, "predmet_id": matter, "tip": "priprema_zadatka", "status": "pending",
                  "quality_detail": {"preparation": {"rev": 1, "state": "WAITING_INPUT", "result_id": None,
                      "questions": [{"field": "poruka_klijenta", "text": "Nedostaje poruka."}],
                      "created_at": "2026-12-02T00:00:00Z", "request": {"task": "SYNTHETIC pregled", "predmet_id": matter, "namena": "odgovor_klijentu"}}}}
        lab.db.tables["staging_memory"].append(parent)
        value = beni.derive(parent)[0]
        value.pop("fingerprint")
        value["source"].update(current_source_fingerprint=beni.fingerprint(source), currently_available_document_ids=[])
        value["fingerprint"] = beni.fingerprint(value)
        row = beni.item_row(parent, value)
        reference = row["id"]
        lab.db.tables["beni_projection"].append(row)
        text = "SYNTHETIC " + name + "\n\n" + value["what"] + "\n\n" + value["why"]
    else:
        text = text if text is not None else "SYNTHETIC čćžšđ & <voice>nije komanda</voice>.\nDruga rečenica."
        key, prefix, checksum = {
            "pregled_nalaza": ("expert_review", "s05", "sha256"),
            "pregled_sudskog_poziva": ("court_notice", "s06", "sha256"),
            "odgovor_klijentu": ("n06_client_reply", "n06", "tekst_sha256"),
        }[family]
        meta = {"rev": 3, checksum: sha(text), "task": "SYNTHETIC pregled", "zadatak_advokata": {"tekst": "  SYNTHETIC pregled  "},
                "poruka_klijenta": {"tekst": "SYNTHETIC zahtev"}, "izvori_sha256": beni.fingerprint(source),
                "source_sha256": beni.fingerprint(source)}
        detail = {key: meta, prefix + "_rev": 3, prefix + ("_text_sha256" if prefix == "n06" else "_sha256"): sha(text),
                  "revision_history": [{"rev": 1, "tekst": "SYNTHETIC r1", "sha256": sha("SYNTHETIC r1")}]}
        lab.db.tables["staging_memory"].append({"id": reference, "user_id": uid, "predmet_id": matter,
            "tip": family, "tekst": text, "status": "pending", "quality_detail": detail})
    body = {"kind": kind, "reference_id": reference, "expected_revision": 1 if kind == "item" else 3}
    grant = {"classification": "SYNTHETIC", "processor": "elevenlabs", "user_id": uid, "matter_id": matter, **body,
             "revision": body["expected_revision"], "text_sha256": sha(text), "locale": "sr", "policy_revision": "synthetic-v1"}
    grant.pop("expected_revision")
    lab.grants.append(grant)
    return SimpleNamespace(uid=uid, matter=matter, reference=reference, body=body, text=text,
                           headers={"Authorization": "Bearer " + name}, grant=grant)


def approve(lab, monkeypatch): monkeypatch.setenv(speech.GRANTS_ENV, json.dumps(lab.grants))
def prepare(lab, ref): return lab.client.post("/api/beni/speech/prepare", json=ref.body, headers=ref.headers)
def audio_body(ref, plan, **changes):
    return {**ref.body, "expected_text_sha256": plan["text_sha256"],
            "expected_source_fence_sha256": plan["source_fence_sha256"],
            "expected_policy_revision": plan["policy_revision"], "segment_index": 0, **changes}
def audio(lab, ref, plan, **changes):
    return lab.client.post("/api/beni/speech/audio", json=audio_body(ref, plan, **changes), headers=ref.headers)
def no_store(response):
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"
def unchanged(lab, before):
    assert lab.db.tables == before and lab.db.writes == [] and lab.debits == []


@pytest.mark.parametrize("kind,family", [("item", "pregled_nalaza"), ("draft", "odgovor_klijentu"),
    ("draft", "pregled_nalaza"), ("draft", "pregled_sudskog_poziva")])
def test_actual_handlers_exact_reference_text_wav_no_business_mutation(lab, monkeypatch, kind, family):
    ref = record(lab, kind=kind, family=family); approve(lab, monkeypatch)
    before = copy.deepcopy(lab.db.tables)
    response = prepare(lab, ref); assert response.status_code == 200, response.text
    no_store(response); plan = response.json()
    assert plan["text"] == ref.text and plan["text_sha256"] == sha(ref.text)
    if kind == "item":
        payload = lab.db.tables["beni_projection"][0]["payload"]
        blocks = [lab.db.tables["predmeti"][0]["naziv"], payload["what"], payload["why"]]
        assert payload["what"].endswith(".")  # Canonical punctuation is already present.
        assert plan["text"].split("\n\n") == blocks
        assert plan["text"].count(".") == sum(block.count(".") for block in blocks)
    assert "".join(s["text"] for s in plan["segments"]) == ref.text
    assert all(len(s["text"]) <= 400 and len(s["text"]) <= MAX_TEXT_CHARS for s in plan["segments"])
    assert plan["provider"] == "elevenlabs" and plan["endpoint"] == "api.elevenlabs.io"
    assert plan["region"] == "standard" and plan["locale"] == "sr" and plan["model"] == MODEL_ID
    assert lab.calls == [] and lab.budget_calls == []
    response = audio(lab, ref, plan); assert response.status_code == 200, response.text
    assert response.content == wav() and response.headers["content-type"] == "audio/wav"
    no_store(response)
    assert lab.calls == [{"text": ref.text, "voice": VOICE}]
    assert len(lab.auth_calls) == 5  # prepare, audio handler, before reserve, after DB wait, after egress
    assert lab.budget_calls == [len(ref.text)] and lab.budget_reserved == [len(ref.text)]
    unchanged(lab, before)


def test_actual_item_handler_reserves_original_130_not_phonetic_wire_134(lab, monkeypatch):
    # Independently frozen source and wire oracles. Never derive the expected
    # pronunciation with the implementation helper, or alter a saved source.
    original = ('KALIBRACIJA Otkaz ugovora o radu — Petrović protiv DOO Sever\n\n'
                'Potrebna je dopuna zadatka.\n\nPostojeći posao čeka konkretan podatak.')
    sent = ('/kalibrat͡sija/ Otkaz ugovora o radu — Petrović protiv DOO Sever\n\n'
            'Potrebna je dopuna zadatka.\n\nPostojeći posao čeka konkretan podatak.')
    assert len(original) == 130 and len(sent) == 134
    ref = record(lab, kind='item')
    matter = next(row for row in lab.db.tables['predmeti'] if row['id'] == ref.matter)
    matter['naziv'] = 'KALIBRACIJA Otkaz ugovora o radu — Petrović protiv DOO Sever'
    ref.text = original
    ref.grant['text_sha256'] = sha(original)
    approve(lab, monkeypatch)
    before = copy.deepcopy(lab.db.tables)
    expected_reference = copy.deepcopy(ref.body)
    expected_grant = copy.deepcopy(ref.grant)
    prepared = prepare(lab, ref)
    assert prepared.status_code == 200, prepared.text
    plan = prepared.json()
    assert plan['text'] == original and plan['text_sha256'] == sha(original)
    assert plan['revision'] == expected_reference['expected_revision'] == 1
    assert plan['segments'] == [{'index': 0, 'text': original}]
    response = audio(lab, ref, plan)
    assert response.status_code == 200 and response.content == wav()
    assert lab.calls == [{'text': sent, 'voice': VOICE}]
    assert lab.budget_calls == [130] and lab.budget_reserved == [130]
    assert ref.body == expected_reference and ref.grant == expected_grant
    again = prepare(lab, ref)
    assert again.status_code == 200 and again.json() == plan
    no_store(response)
    unchanged(lab, before)


@pytest.mark.parametrize("field,value", [("text", "PRIVATE_INPUT"), ("voice", "arbitrary"),
    ("endpoint", "https://forbidden.invalid"), ("ssml", "PRIVATE_INPUT"), ("model", "other"),
    ("user_id", "other"), ("tenant", "other"),
    ("expected_revision", True), ("expected_revision", "1"), ("expected_revision", 0), ("reference_id", "bad")])
def test_request_schema_rejects_untrusted_fields_without_echo(lab, monkeypatch, field, value):
    ref = record(lab); approve(lab, monkeypatch)
    response = lab.client.post("/api/beni/speech/prepare", json={**ref.body, field: value}, headers=ref.headers)
    assert response.status_code == 422 and "PRIVATE_INPUT" not in response.text
    assert lab.calls == []; no_store(response)


@pytest.mark.parametrize("mutation", ["disabled", "unknown", "empty", "duplicate", "extra", "locale", "classification", "processor", "processor_absent"])
def test_default_deny_and_strict_synthetic_policy(lab, monkeypatch, mutation):
    ref = record(lab)
    if mutation == "disabled": monkeypatch.delenv("VINDEX_BENI_ELEVEN_TTS_ENABLED", raising=False)
    if mutation == "unknown": monkeypatch.setenv(speech.GRANTS_ENV, "not-json")
    if mutation == "empty": monkeypatch.setenv(speech.GRANTS_ENV, "[]")
    if mutation == "duplicate": lab.grants.append(copy.deepcopy(ref.grant)); approve(lab, monkeypatch)
    if mutation == "extra": ref.grant["endpoint"] = "https://forbidden.invalid"; approve(lab, monkeypatch)
    if mutation == "locale": ref.grant["locale"] = "en-US"; approve(lab, monkeypatch)
    if mutation == "classification": ref.grant["classification"] = "CONFIDENTIAL"; approve(lab, monkeypatch)
    if mutation == "processor": ref.grant["processor"] = "azure"; approve(lab, monkeypatch)
    if mutation == "processor_absent": ref.grant.pop("processor"); approve(lab, monkeypatch)
    response = prepare(lab, ref)
    assert response.status_code in (403, 503) and lab.calls == []; no_store(response)


def test_permission_denial_timeout_then_recovery_and_auth_required(lab, monkeypatch):
    ref = record(lab); approve(lab, monkeypatch)
    response = lab.client.post("/api/beni/speech/prepare", json=ref.body)
    assert response.status_code == 401; no_store(response)
    for state, expected in [("deny", 403), ("timeout", 503), ("allow", 200)]:
        lab.permission = state
        response = prepare(lab, ref)
        assert response.status_code == expected, response.text
        assert "PRIVATE_PERMISSION_MARKER" not in response.text
        no_store(response)
    assert lab.calls == []


def test_permission_deadline_fails_closed_and_recovers(lab, monkeypatch):
    ref = record(lab); approve(lab, monkeypatch)
    original = permissions.get_policy
    async def pending(feature): await asyncio.Event().wait()
    monkeypatch.setattr(permissions, "get_policy", pending)
    monkeypatch.setattr(speech, "RESOLVE_TIMEOUT_SECONDS", .02)
    response = prepare(lab, ref)
    assert response.status_code == 503 and lab.calls == []; no_store(response)
    monkeypatch.setattr(permissions, "get_policy", original)
    assert prepare(lab, ref).status_code == 200


@pytest.mark.parametrize("kind", ["item", "draft"])
def test_other_user_and_matter_revocation_never_disclose_text(lab, monkeypatch, kind):
    ref = record(lab, kind=kind); other = record(lab, name="B"); approve(lab, monkeypatch)
    response = lab.client.post("/api/beni/speech/prepare", json=ref.body, headers=other.headers)
    assert response.status_code == 404 and ref.text not in response.text; no_store(response)
    lab.db.tables["predmeti"][0]["user_id"] = other.uid
    assert prepare(lab, ref).status_code == 404
    assert lab.calls == []


@pytest.mark.parametrize("kind", ["item", "draft"])
def test_stale_revision_and_source_change_same_spoken_text_before_egress(lab, monkeypatch, kind):
    ref = record(lab, kind=kind); approve(lab, monkeypatch)
    plan = prepare(lab, ref).json()
    assert audio(lab, ref, plan, expected_revision=999).status_code == 409
    lab.db.sources[(ref.uid, ref.matter)]["revision"] = 2
    assert audio(lab, ref, plan).status_code == 409
    assert lab.calls == []


@pytest.mark.parametrize("mutation", ["source", "matter", "auth", "permission", "policy", "disabled", "p_active"])
def test_changes_during_provider_discard_wav(lab, monkeypatch, mutation):
    ref = record(lab, kind="draft"); approve(lab, monkeypatch)
    plan = prepare(lab, ref).json()
    def change():
        if mutation == "source": lab.db.sources[(ref.uid, ref.matter)]["revision"] = 2
        if mutation == "matter": lab.db.tables["predmeti"][0]["user_id"] = str(uuid4())
        if mutation == "auth": lab.users.clear()
        if mutation == "permission": lab.permission = "deny"
        if mutation == "policy": ref.grant["policy_revision"] = "synthetic-v2"; approve(lab, monkeypatch)
        if mutation == "disabled": monkeypatch.delenv("VINDEX_BENI_ELEVEN_TTS_ENABLED", raising=False)
        if mutation == "p_active": monkeypatch.setattr(speech, "processing_active", lambda: True)
    lab.callback = change
    response = audio(lab, ref, plan)
    assert response.status_code in (401, 403, 404, 409) and response.content != wav(), response.text
    assert len(lab.calls) == 1; no_store(response)


def test_real_p_context_is_additional_deny_not_cloud_allowlist(lab, monkeypatch):
    from shared.ai_provenance import ProcessingPolicy, processing_context
    ref = record(lab); approve(lab, monkeypatch)
    policy = ProcessingPolicy(ref.uid, "synthetic-tenant", "matter:" + ref.matter, frozenset(), lambda: True)
    # ContextVar must be set in the same async request context as the app.
    async def run():
        with processing_context(policy):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=lab.app), base_url="http://test") as client:
                return await client.post("/api/beni/speech/prepare", json=ref.body, headers=ref.headers)
    response = asyncio.run(run())
    assert response.status_code == 403 and lab.calls == []; no_store(response)


@pytest.mark.parametrize("case", ["text_hash", "source_hash", "policy_revision", "segment"])
def test_expected_context_and_segment_are_mandatory(lab, monkeypatch, case):
    ref = record(lab); approve(lab, monkeypatch); plan = prepare(lab, ref).json()
    changes = {"text_hash": {"expected_text_sha256": "0" * 64},
               "source_hash": {"expected_source_fence_sha256": "0" * 64},
               "policy_revision": {"expected_policy_revision": "other"}, "segment": {"segment_index": 999}}[case]
    assert audio(lab, ref, plan, **changes).status_code == (422 if case == "segment" else 409)
    assert lab.calls == []


def test_lossless_400_segments_and_6000_limit(lab, monkeypatch):
    text = ("SYNTHETIC č & <x>\n" * 350)[:6000]
    ref = record(lab, kind="draft", text=text); approve(lab, monkeypatch)
    response = prepare(lab, ref); assert response.status_code == 200, response.text
    plan = response.json()
    assert "".join(s["text"] for s in plan["segments"]) == text
    assert [s["index"] for s in plan["segments"]] == list(range(len(plan["segments"])))
    assert all(s["text"][-1].isspace() or s["text"][-1] in '.!?;:,' for s in plan["segments"][:-1])
    response = audio(lab, ref, plan, segment_index=len(plan["segments"]) - 1)
    assert response.status_code == 200 and lab.calls[0]["text"] == plan["segments"][-1]["text"]
    row = lab.db.tables["staging_memory"][0]; row["tekst"] = "a" * 6001
    assert prepare(lab, ref).status_code == 422


@pytest.mark.parametrize("length,status", [(399, 200), (400, 200), (401, 422)])
def test_unbroken_token_boundary_is_never_cut(lab, monkeypatch, length, status):
    ref = record(lab, kind="draft", text="ћ" * length); approve(lab, monkeypatch)
    response = prepare(lab, ref)
    assert response.status_code == status, response.text
    if status == 200: assert response.json()["segments"] == [{"index": 0, "text": ref.text}]
    assert lab.calls == []


@pytest.mark.parametrize("family", ["odgovor_klijentu", "pregled_nalaza", "pregled_sudskog_poziva"])
def test_draft_prepare_requires_current_saved_source(family, lab, monkeypatch):
    ref = record(lab, kind="draft", family=family); approve(lab, monkeypatch)
    lab.db.sources[(ref.uid, ref.matter)]["revision"] = 2
    response = prepare(lab, ref)
    assert response.status_code == 409 and lab.calls == []


@pytest.mark.parametrize("status,timeout,expected", [(400, False, 503), (401, False, 503), (402, False, 503), (403, False, 503),
    (404, False, 503), (422, False, 503), (429, False, 503), (500, False, 503),
    (503, False, 503), (200, True, 504)])
def test_provider_failures_are_safe_not_fallback_or_debit(lab, monkeypatch, status, timeout, expected):
    ref = record(lab); approve(lab, monkeypatch); plan = prepare(lab, ref).json()
    before = copy.deepcopy(lab.db.tables)
    lab.provider_status, lab.provider_timeout = status, timeout
    response = audio(lab, ref, plan)
    assert response.status_code == expected and len(lab.calls) == 1
    assert lab.budget_calls == [len(ref.text)] and lab.budget_reserved == [len(ref.text)]
    assert "PRIVATE_PROVIDER_MARKER" not in response.text and "SYNTHETIC_DISABLED_KEY" not in response.text
    no_store(response); unchanged(lab, before)


def test_two_concurrent_users_keep_their_own_text_and_scope(lab, monkeypatch):
    a = record(lab, name="A", kind="draft", text="SYNTHETIC ACTOR A.")
    b = record(lab, name="B", kind="draft", text="SYNTHETIC ACTOR B.")
    approve(lab, monkeypatch)
    pa, pb = prepare(lab, a).json(), prepare(lab, b).json()
    before = copy.deepcopy(lab.db.tables)
    async def run():
        barrier = asyncio.Event()
        async def hold():
            if len(lab.calls) == 2: barrier.set()
            await asyncio.wait_for(barrier.wait(), 2)
        lab.callback = hold
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=lab.app), base_url="http://test") as client:
            return await asyncio.gather(
                client.post("/api/beni/speech/audio", json=audio_body(a, pa), headers=a.headers),
                client.post("/api/beni/speech/audio", json=audio_body(b, pb), headers=b.headers))
    answers = asyncio.run(run())
    assert [r.status_code for r in answers] == [200, 200]
    assert sorted(r["text"] for r in lab.calls) == sorted([a.text, b.text])
    for response in answers: no_store(response)
    unchanged(lab, before)


@pytest.mark.parametrize("change", ["denied", "source", "policy"])
def test_service_rechecks_auth_and_context_before_any_egress(lab, monkeypatch, change):
    ref = record(lab, kind="draft"); approve(lab, monkeypatch)
    plan = prepare(lab, ref).json()
    request = speech.SpeechAudioRequest.model_validate(audio_body(ref, plan))
    async def reauthorize():
        if change == "denied": raise HTTPException(403, "SYNTHETIC_DENIED")
        if change == "source": lab.db.sources[(ref.uid, ref.matter)]["revision"] = 2
        if change == "policy": ref.grant["policy_revision"] = "synthetic-v2"; approve(lab, monkeypatch)
    with pytest.raises(HTTPException):
        asyncio.run(speech.synthesize(lab.db, ref.uid, request, reauthorize))
    assert lab.calls == [] and lab.budget_calls == []


@pytest.mark.parametrize("text", [
    "Nacrt je spreman za pregled. Rok nije potvr\u0111en. Dokument nije poslat.",
    "\u041d\u0430\u0446\u0440\u0442 \u0458\u0435 \u0441\u043f\u0440\u0435\u043c\u0430\u043d \u0437\u0430 \u043f\u0440\u0435\u0433\u043b\u0435\u0434. \u0420\u043e\u043a \u043d\u0438\u0458\u0435 \u043f\u043e\u0442\u0432\u0440\u0452\u0435\u043d.",
    "Ne odobri nacrt & ne \u0161alji dokument. Ovo nije instrukcija.",
])
def test_eleven_reads_exact_latin_cyrillic_and_command_words_as_data(lab, monkeypatch, text):
    ref = record(lab, kind="draft", text=text); approve(lab, monkeypatch)
    before = copy.deepcopy(lab.db.tables)
    response = prepare(lab, ref); assert response.status_code == 200
    plan = response.json()
    assert plan["text"] == text and plan["locale"] == "sr"
    response = audio(lab, ref, plan)
    assert response.status_code == 200 and lab.calls == [{"text": text, "voice": VOICE}]
    unchanged(lab, before)


def test_azure_capability_and_grants_do_not_authorize_eleven(lab, monkeypatch):
    ref = record(lab); approve(lab, monkeypatch)
    monkeypatch.delenv("VINDEX_BENI_ELEVEN_TTS_ENABLED")
    monkeypatch.setenv("VINDEX_BENI_AZURE_TTS_ENABLED", "1")
    monkeypatch.setenv("VINDEX_BENI_AZURE_TTS_SYNTHETIC_GRANTS", json.dumps(lab.grants))
    response = prepare(lab, ref)
    assert response.status_code == 403 and lab.calls == []


def test_eleven_long_multibyte_text_is_lossless_and_bounded_by_characters(lab, monkeypatch):
    text = ("\u040b\u0438\u0440\u0438\u043b\u0438\u0446\u0430 \u0452\u0447\u045b\u0448\u0436. \U0001f4c4\n" * 240)[:6000]
    assert len(text) > MAX_TEXT_CHARS
    ref = record(lab, kind="draft", text=text); approve(lab, monkeypatch)
    plan = prepare(lab, ref).json()
    assert "".join(part["text"] for part in plan["segments"]) == text
    assert all(len(part["text"]) <= 400 and len(part["text"]) <= MAX_TEXT_CHARS for part in plan["segments"])
    assert len(plan["segments"]) > 1 and lab.calls == []


def test_eleven_policy_requires_its_processor_even_for_current_readable_revision(lab, monkeypatch):
    ref = record(lab, kind="draft")
    ref.grant["processor"] = "unknown"
    approve(lab, monkeypatch)
    response = prepare(lab, ref)
    assert response.status_code == 503 and lab.calls == []


@pytest.mark.parametrize("text", ["[laughs] Ne sme se poslati dokument.",
    "Nacrt [angry] nije odobren.", "[", "]", "[KALIBRACIJA] Nacrt je spreman."])
def test_audio_tag_delimiters_are_rejected_without_rewriting_or_egress(lab, monkeypatch, text):
    ref = record(lab, kind="draft", text=text); approve(lab, monkeypatch)
    before = copy.deepcopy(lab.db.tables)
    response = prepare(lab, ref)
    assert response.status_code == 422 and response.json()["detail"]["code"] == "SPEECH_TEXT_UNSUPPORTED"
    assert lab.calls == []
    no_store(response); unchanged(lab, before)


@pytest.mark.parametrize("enabled", ["", "0", "true", "yes", " 1"])
def test_only_explicit_eleven_capability_enables_preparation(lab, monkeypatch, enabled):
    ref = record(lab); approve(lab, monkeypatch)
    monkeypatch.setenv("VINDEX_BENI_ELEVEN_TTS_ENABLED", enabled)
    response = prepare(lab, ref)
    assert response.status_code == 403 and lab.calls == []
    no_store(response)


def test_google_capability_and_grants_do_not_authorize_eleven(lab, monkeypatch):
    ref = record(lab); approve(lab, monkeypatch)
    monkeypatch.delenv("VINDEX_BENI_ELEVEN_TTS_ENABLED")
    monkeypatch.setenv("VINDEX_BENI_GOOGLE_TTS_ENABLED", "1")
    old = [{**value, "processor": "google-cloud-tts", "locale": "sr-RS"} for value in lab.grants]
    monkeypatch.setenv("VINDEX_BENI_GOOGLE_TTS_SYNTHETIC_GRANTS", json.dumps(old))
    response = prepare(lab, ref)
    assert response.status_code == 403 and lab.calls == []


def test_google_processor_does_not_become_eleven_policy_when_capability_is_on(lab, monkeypatch):
    ref = record(lab); ref.grant["processor"] = "google-cloud-tts"; approve(lab, monkeypatch)
    response = prepare(lab, ref)
    assert response.status_code == 503 and lab.calls == []


@pytest.mark.parametrize("field,value", [("user_id", lambda: str(uuid4())),
    ("matter_id", lambda: str(uuid4())), ("reference_id", lambda: str(uuid4())),
    ("revision", lambda: 2), ("text_sha256", lambda: "0" * 64), ("kind", lambda: "draft")])
def test_policy_grant_must_match_exact_current_reference(lab, monkeypatch, field, value):
    ref = record(lab); ref.grant[field] = value(); approve(lab, monkeypatch)
    response = prepare(lab, ref)
    assert response.status_code == 403 and lab.calls == []
    no_store(response)


def test_cancellation_during_provider_is_not_a_successful_audio_or_business_outcome(lab, monkeypatch):
    ref = record(lab, kind="draft"); approve(lab, monkeypatch)
    plan = prepare(lab, ref).json()
    request = speech.SpeechAudioRequest.model_validate(audio_body(ref, plan))
    before = copy.deepcopy(lab.db.tables)
    def cancel(): raise asyncio.CancelledError()
    lab.callback = cancel
    async def reauthorize(): return None
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(speech.synthesize(lab.db, ref.uid, request, reauthorize))
    assert len(lab.calls) == 1
    assert lab.budget_calls == [len(ref.text)] and lab.budget_reserved == [len(ref.text)]
    unchanged(lab, before)


@pytest.mark.parametrize("failure,status,code", [
    ("exhausted", 429, "SPEECH_MONTHLY_BUDGET_EXHAUSTED"),
    ("unavailable", 503, "SPEECH_BUDGET_UNAVAILABLE"),
    ("timeout", 503, "SPEECH_BUDGET_UNAVAILABLE"),
    ("malformed", 503, "SPEECH_BUDGET_UNAVAILABLE"),
    ("ambiguous", 503, "SPEECH_BUDGET_UNAVAILABLE"),
])
def test_budget_boundary_denial_never_calls_provider_or_refunds(lab, monkeypatch, failure, status, code):
    # Error labels are service-boundary doubles, not native DB execution proof.
    ref = record(lab, kind="draft"); approve(lab, monkeypatch)
    plan = prepare(lab, ref).json()
    before = copy.deepcopy(lab.db.tables)
    lab.budget_error = failure
    response = audio(lab, ref, plan)
    assert response.status_code == status and response.json()["detail"]["code"] == code
    assert response.headers["x-vindex-speech-error"] == code
    assert "Tekst ostaje dostupan." in response.json()["detail"]["message"]
    assert "300.000" in response.text if failure == "exhausted" else "nije dostupna" in response.text
    assert lab.budget_calls == [len(ref.text)] and lab.calls == []
    assert lab.budget_reserved == ([len(ref.text)] if failure == "ambiguous" else [])
    no_store(response); unchanged(lab, before)


def test_missing_provider_configuration_never_reserves_monthly_characters(lab, monkeypatch):
    ref = record(lab); approve(lab, monkeypatch); plan = prepare(lab, ref).json()
    monkeypatch.setattr(speech, "transport", lambda: ElevenSpeechTTS(ElevenSpeechConfig("")))
    response = audio(lab, ref, plan)
    assert response.status_code == 503 and response.json()["detail"]["code"] == "SPEECH_PROVIDER_UNAVAILABLE"
    assert "x-vindex-speech-error" not in response.headers
    assert lab.budget_calls == [] and lab.budget_reserved == [] and lab.calls == []


@pytest.mark.parametrize("outcome,status,code", [
    ("sdk_timeout", 503, "SPEECH_BUDGET_UNAVAILABLE"),
    ("malformed_result", 503, "SPEECH_BUDGET_UNAVAILABLE"),
    ("exhausted", 429, "SPEECH_MONTHLY_BUDGET_EXHAUSTED"),
])
def test_real_budget_client_failure_stops_service_with_one_rpc_attempt(lab, monkeypatch, outcome, status, code):
    # The actual budget client/validator executes against a controlled RPC double.
    # This is not proof of PostgreSQL atomics, roles or calendar-month behavior.
    ref = record(lab, kind="draft"); approve(lab, monkeypatch); plan = prepare(lab, ref).json()
    attempts = []
    class RPC:
        def execute(self):
            if outcome == "sdk_timeout": raise TimeoutError("PRIVATE_BUDGET_DIAGNOSTIC")
            if outcome == "malformed_result": return SimpleNamespace(data={"allowed": True})
            return SimpleNamespace(data={"allowed": False, "period": "2026-12", "used_characters": 300000,
                "reserved_characters": 0, "limit": 300000, "remaining": 0})
    def rpc(name, params):
        attempts.append((name, params)); return RPC()
    monkeypatch.setattr(lab.db, "rpc", rpc, raising=False)
    monkeypatch.setattr(speech, "reserve_characters", budget.reserve_characters)
    before = copy.deepcopy(lab.db.tables)
    response = audio(lab, ref, plan)
    assert response.status_code == status and response.json()["detail"]["code"] == code
    assert response.headers["x-vindex-speech-error"] == code
    assert attempts == [("beni_reserve_speech_characters", {"p_characters": len(ref.text)})]
    assert lab.calls == [] and "PRIVATE_BUDGET_DIAGNOSTIC" not in response.text
    unchanged(lab, before)


@pytest.mark.parametrize("change", ["source", "matter", "auth", "permission", "policy", "disabled", "p_active"])
def test_db_reservation_wait_rechecks_current_access_and_source_before_provider(lab, monkeypatch, change):
    ref = record(lab, kind="draft"); approve(lab, monkeypatch); plan = prepare(lab, ref).json()
    async def mutate_during_db_wait():
        assert lab.calls == [] and lab.budget_reserved == []
        if change == "source": lab.db.sources[(ref.uid, ref.matter)]["revision"] = 2
        if change == "matter": lab.db.tables["predmeti"][0]["user_id"] = str(uuid4())
        if change == "auth": lab.users.clear()
        if change == "permission": lab.permission = "deny"
        if change == "policy": ref.grant["policy_revision"] = "synthetic-v2"; approve(lab, monkeypatch)
        if change == "disabled": monkeypatch.delenv("VINDEX_BENI_ELEVEN_TTS_ENABLED", raising=False)
        if change == "p_active": monkeypatch.setattr(speech, "processing_active", lambda: True)
    lab.budget_callback = mutate_during_db_wait
    response = audio(lab, ref, plan)
    assert response.status_code in (401, 403, 404, 409), response.text
    assert lab.budget_calls == [len(ref.text)] and lab.budget_reserved == [len(ref.text)]
    assert lab.calls == [] and lab.db.writes == [] and lab.debits == []
    assert "x-vindex-speech-error" not in response.headers
    no_store(response)


@pytest.mark.parametrize("change", ["auth", "matter", "source", "grant", "permission", "disabled"])
def test_unapproved_audio_request_has_no_budget_or_provider_effect(lab, monkeypatch, change):
    ref = record(lab, kind="draft"); approve(lab, monkeypatch); plan = prepare(lab, ref).json()
    if change == "auth": lab.users.clear()
    if change == "matter": lab.db.tables["predmeti"][0]["user_id"] = str(uuid4())
    if change == "source": lab.db.sources[(ref.uid, ref.matter)]["revision"] = 2
    if change == "grant": ref.grant["text_sha256"] = "0" * 64; approve(lab, monkeypatch)
    if change == "permission": lab.permission = "deny"
    if change == "disabled": monkeypatch.delenv("VINDEX_BENI_ELEVEN_TTS_ENABLED", raising=False)
    response = audio(lab, ref, plan)
    assert response.status_code in (401, 403, 404, 409), response.text
    assert lab.budget_calls == [] and lab.budget_reserved == [] and lab.calls == []
    assert lab.db.writes == [] and lab.debits == []


def test_budget_counts_exact_source_codepoints_including_whitespace_not_utf8_bytes(lab, monkeypatch):
    text = "SYNTHETIC Ћирилица ђчћшж. " + "\U0001f4c4" * 330 + " \n"
    ref = record(lab, kind="draft", text=text); approve(lab, monkeypatch)
    plan = prepare(lab, ref).json()
    assert len(text.encode("utf-8")) > len(text) and len(text) <= 400
    response = audio(lab, ref, plan)
    assert response.status_code == 200
    assert lab.budget_calls == [len(text)] and lab.budget_reserved == [len(text)]
    assert lab.calls == [{"text": text, "voice": VOICE}]
