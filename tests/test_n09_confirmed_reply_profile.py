"""N09 personal style profile over the existing N06 client-reply route.

The route and synthetic stateful persistence are real application code; only
the provider boundary and database/auth transport are replaced by the existing
OSB002 test harness. This is not a real PostgREST/RLS or legal-quality test.
"""

import hashlib
import json
import re
import types

import pytest

from tests.test_n06_client_reply import _resp, _run_stage_tasks
from tests.test_osb002_solo_tok import A, B, _pdf, _prijem_dokumenta, solo
from tests.n07_future_contract import future_n07_approval_contract


STYLE = {
    "ton": "topao_profesionalan",
    "duzina_recenice": "kratka",
    "preferira_bullet_liste": False,
    "preferira_numerisane_tacke": False,
}
EXAMPLES = [
    "Poštovani, u vezi sa sintetičkim slučajem N09-FACT-01, možemo potvrditi prijem Vaše poruke.",
    "Poštovani, za sintetički slučaj N09-FACT-02 pripremili smo traženo objašnjenje.",
    "Poštovani, u sintetičkom slučaju N09-FACT-03 potrebno je da razjasnimo navedeni podatak.",
]
TASK = "Pripremi kratak odgovor na poruku klijenta i zatraži samo potrebnu dopunu."
MESSAGE = "Molim odgovor o sledećem koraku. Sintetička oznaka novog zadatka: N09-NEW-TASK-77."
NEW_DRAFT = "Poštovani, razmotrićemo navedeni sledeći korak. Molimo pošaljite tačan datum događaja."


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _style_response(style):
    return types.SimpleNamespace(choices=[types.SimpleNamespace(
        finish_reason="stop", message=types.SimpleNamespace(content=json.dumps(style, ensure_ascii=False))
    )])


def _new_matter(k, label, headers=A):
    client = k.post("/klijenti", json={"ime": "N09", "prezime": label}, headers=headers)
    assert client.status_code == 200, client.text
    client_id = client.json()["klijent"]["id"]
    matter = k.post("/api/predmeti", json={"naziv": f"N09 synthetic {label}", "tip": "Radni spor",
                                           "opis": f"N09 isolated {label}"}, headers=headers)
    assert matter.status_code == 200, matter.text
    matter_id = matter.json()["predmet"]["id"]
    linked = k.post(f"/api/predmeti/{matter_id}/confirm-links",
                    json={"klijent_ids": [client_id], "uloga": "tuzilac"}, headers=headers)
    assert linked.status_code == 200, linked.text
    return matter_id


@future_n07_approval_contract()
def _approved_samples(k, db, monkeypatch):
    """Seed historical approved examples under explicit future-contract access.

    The denied runtime capability is restored before returning to tests or
    browser startup. This helper does not release live N07 approval.
    """
    import routers.multi_agent as multi_agent
    import services.quality_gate as quality_gate

    outputs = []

    def provider(_client, system, user_message):
        index = next((i for i in range(1, 4) if f"N09-CLIENT-{i:02d}" in user_message), None)
        if index:
            draft = EXAMPLES[index - 1]
            outputs.append((system, user_message, draft))
            return _resp(draft)
        outputs.append((system, user_message, NEW_DRAFT))
        return _resp(NEW_DRAFT)

    async def quality(_text, _tip):
        return {"confidence_score": 0.2, "detail": {"synthetic": True}}

    monkeypatch.setattr(multi_agent, "_pozovi_agent_api", provider)
    monkeypatch.setattr(quality_gate, "evaluate_draft_quality", quality)
    drain = _run_stage_tasks(monkeypatch, multi_agent, db)
    rows = []
    sample_matter_ids = []
    for i in range(1, 4):
        matter_id = _new_matter(k, f"Sample-{i:02d}")
        sample_matter_ids.append(matter_id)
        _prijem_dokumenta(k, db, matter_id,
                          sadrzaj=_pdf([f"N09 synthetic source marker {i:02d}"]), ime="isti-naziv.pdf")
        response = k.post("/api/agents/run", json={
            "agent": "drafting", "task": TASK, "predmet_id": matter_id,
            "namena": "odgovor_klijentu",
            "poruka_klijenta": f"Sintetička poruka N09-CLIENT-{i:02d}: traži neutralan odgovor.",
        }, headers=A)
        assert response.status_code == 200, response.text
        drain()
        stage_id = response.json()["staging_id"]
        stage = k.get(f"/api/staging/{stage_id}", headers=A)
        assert stage.status_code == 200, stage.text
        assert stage.json()["status"] == "pending"
        approve = k.post(f"/api/staging/{stage_id}/approve", json={
            "sha256": stage.json()["sha256"], "rev": stage.json()["rev"],
        }, headers=A)
        assert approve.status_code == 200, approve.text
        final = k.get(f"/api/staging/{stage_id}", headers=A)
        assert final.status_code == 200 and final.json()["status"] == "approved"
        rows.append(final.json())
    return rows, sample_matter_ids, outputs, drain


def _make_profile(k, monkeypatch, sample_ids):
    import routers.style_checker as style_checker

    provider_calls = []

    async def provider(_client, **kwargs):
        provider_calls.append(kwargs)
        return _style_response(STYLE)

    monkeypatch.setattr(style_checker, "_pozovi_style_api", provider)
    response = k.post("/api/style/profil/odgovor-klijentu/predlog",
                      json={"primeri_ids": sample_ids}, headers=A)
    assert response.status_code == 200, response.text
    assert len(provider_calls) == 1
    return response.json(), provider_calls[0]


def _run_new_reply(k, matter_id, *, profile_id=None):
    payload = {"agent": "drafting", "task": TASK, "predmet_id": matter_id,
               "namena": "odgovor_klijentu", "poruka_klijenta": MESSAGE}
    if profile_id:
        payload["profil_stila_odgovora_id"] = profile_id
    return k.post("/api/agents/run", json=payload, headers=A)


def test_n09_profile_requires_explicit_review_confirmation_and_applies_only_to_new_reply(solo, monkeypatch):
    k, db = solo
    samples, sample_matters, _sample_calls, drain = _approved_samples(k, db, monkeypatch)
    sample_ids = [row["id"] for row in samples]
    sample_markers = [f"N09-FACT-{i:02d}" for i in range(1, 4)]
    style_rows = db.tabele.setdefault("style_profili", [])

    # Invalid provider shape is rejected before persistence or activation.
    import routers.style_checker as style_checker
    async def invalid_style_provider(*_args, **_kwargs):
        return _style_response({**STYLE, "cinjenica": "N09-FACT-01"})

    monkeypatch.setattr(style_checker, "_pozovi_style_api", invalid_style_provider)
    invalid = k.post("/api/style/profil/odgovor-klijentu/predlog", json={"primeri_ids": sample_ids}, headers=A)
    assert invalid.status_code == 502, invalid.text
    assert style_rows == []

    proposal, proposal_request = _make_profile(k, monkeypatch, sample_ids)
    assert proposal["status"] == "PROPOSED" and proposal["opseg"] == "USER"
    assert proposal["stil"] == STYLE and proposal["verzija"] == 1
    assert proposal["potvrdio"] is None
    assert len(proposal["primeri"]) == 3
    assert all(set(ref) == {"staging_id", "rev", "sha256"} for ref in proposal["primeri"])
    assert all(marker in proposal_request["messages"][1]["content"] for marker in sample_markers)
    assert "VINDEX_NEPOVERLJIVO_DOKUMENT_" in proposal_request["messages"][1]["content"]
    assert all(marker not in json.dumps(proposal) for marker in sample_markers)
    row = next(x for x in style_rows if x["id"] == proposal["profil_id"])
    assert row["aktivan"] is False, "N09 proposal must not enter the legacy active-profile reader"
    assert all(marker not in json.dumps(row["karakteristike"]) for marker in sample_markers)

    # The model suggestion is inert until the owner explicitly reviews and confirms its exact version.
    target_matter = _new_matter(k, "Target-A")
    _prijem_dokumenta(k, db, target_matter,
                      sadrzaj=_pdf(["N09 synthetic current-source marker N09-NEW-SOURCE-77"]),
                      ime="current-source.pdf")
    provider_calls = []
    import routers.multi_agent as multi_agent
    import services.quality_gate as quality_gate

    def capture_provider(_client, system, user_message):
        provider_calls.append((system, user_message))
        return _resp(NEW_DRAFT)

    async def quality(_text, _tip):
        return {"confidence_score": 0.2, "detail": {"synthetic": True}}

    monkeypatch.setattr(multi_agent, "_pozovi_agent_api", capture_provider)
    monkeypatch.setattr(quality_gate, "evaluate_draft_quality", quality)
    malformed_profile = k.post("/api/agents/run", json={
        "agent": "drafting", "task": TASK, "predmet_id": target_matter,
        "namena": "odgovor_klijentu", "poruka_klijenta": MESSAGE,
        "profil_stila_odgovora_id": "",
    }, headers=A)
    assert malformed_profile.status_code == 422 and not provider_calls
    candidate_use = _run_new_reply(k, target_matter, profile_id=proposal["profil_id"])
    assert candidate_use.status_code == 409 and not provider_calls

    revised_style = {**STYLE, "ton": "neutralan"}
    revised = k.patch(f"/api/style/profil/odgovor-klijentu/{proposal['profil_id']}",
                      json={"verzija": 1, "kandidat_sha256": proposal["kandidat_sha256"], "stil": revised_style}, headers=A)
    assert revised.status_code == 200, revised.text
    assert revised.json()["verzija"] == 2 and revised.json()["status"] == "PROPOSED"
    assert revised.json()["kandidat_sha256"] != proposal["kandidat_sha256"]
    stale_confirm = k.post(f"/api/style/profil/odgovor-klijentu/{proposal['profil_id']}/potvrdi",
                           json={"verzija": 1, "kandidat_sha256": proposal["kandidat_sha256"]}, headers=A)
    assert stale_confirm.status_code == 409
    confirmed = k.post(f"/api/style/profil/odgovor-klijentu/{proposal['profil_id']}/potvrdi",
                       json={"verzija": 2, "kandidat_sha256": revised.json()["kandidat_sha256"]}, headers=A)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "CONFIRMED" and confirmed.json()["potvrdio"] == "uid-A"
    assert confirmed.json()["verzija"] == 2 and confirmed.json()["stil"] == revised_style
    stored_profile = next(x for x in style_rows if x["id"] == proposal["profil_id"])
    assert stored_profile["aktivan"] is False, "confirmation must not activate the legacy profile path"
    reloaded = k.get(f"/api/style/profil/odgovor-klijentu/{proposal['profil_id']}", headers=A)
    assert reloaded.status_code == 200 and reloaded.json()["kandidat_sha256"] == confirmed.json()["kandidat_sha256"]

    # Another tenant's direct profile ID is not authority even when it owns its own matter.
    b_matter_id = _new_matter(k, "Tenant-B", B)
    assert k.get(f"/api/style/profil/odgovor-klijentu/{proposal['profil_id']}", headers=B).status_code == 404
    style_provider_before = []
    import routers.style_checker as style_checker

    def forbidden_style_provider(*_args, **_kwargs):
        style_provider_before.append(True)
        return _style_response(STYLE)

    monkeypatch.setattr(style_checker, "_pozovi_style_api", forbidden_style_provider)
    unauthorized_sample_selection = k.post("/api/style/profil/odgovor-klijentu/predlog",
                                           json={"primeri_ids": sample_ids}, headers=B)
    assert unauthorized_sample_selection.status_code == 404
    assert not style_provider_before, "foreign examples must be rejected before provider access"
    before_provider = len(provider_calls)
    foreign_apply = k.post("/api/agents/run", json={
        "agent": "drafting", "task": TASK, "predmet_id": b_matter_id,
        "namena": "odgovor_klijentu", "poruka_klijenta": MESSAGE,
        "profil_stila_odgovora_id": proposal["profil_id"],
    }, headers=B)
    assert foreign_apply.status_code == 404 and len(provider_calls) == before_provider

    # Compare the same new task with and without the confirmed profile.
    base = _run_new_reply(k, target_matter)
    assert base.status_code == 200, base.text
    drain()
    personalized = _run_new_reply(k, target_matter, profile_id=proposal["profil_id"])
    assert personalized.status_code == 200, personalized.text
    drain()
    base_system, base_user = provider_calls[-2]
    styled_system, styled_user = provider_calls[-1]
    normalize_nonce = lambda value: re.sub(r"_[0-9a-f]{12}(?=>)", "_RUN_NONCE", value)
    assert normalize_nonce(base_user) == normalize_nonce(styled_user), (
        "profile may change only style instructions, not facts or source context"
    )
    assert "N09-NEW-SOURCE-77" in base_user and "N09-NEW-SOURCE-77" in styled_user
    assert "N09-FACT-01" not in styled_system + styled_user
    assert "N09-FACT-02" not in styled_system + styled_user
    assert "N09-FACT-03" not in styled_system + styled_user
    assert "N09 POTVRĐENI LIČNI STILSKI PROFIL" not in base_system
    assert "N09 POTVRĐENI LIČNI STILSKI PROFIL" in styled_system
    assert json.dumps(revised_style, sort_keys=True, ensure_ascii=False, separators=(",", ":")) in styled_system
    staged = k.get(f"/api/staging/{personalized.json()['staging_id']}", headers=A)
    assert staged.status_code == 200
    provenance = staged.json()["client_reply"]["radni_paket"]["n09_potvrdjeni_profil"]
    assert provenance["profil_id"] == proposal["profil_id"]
    assert provenance["opseg"] == "USER" and provenance["verzija"] == 2
    assert provenance["sha256"] == confirmed.json()["kandidat_sha256"]
    assert provenance["primenjena_stilska_pravila"] == revised_style
    assert provenance["provereno_pre_modela_at"] and provenance["ponovo_provereno_pre_cuvanja_at"]

    # A real revoke request during the provider call blocks delivery of the delayed result.
    second, _ = _make_profile(k, monkeypatch, sample_ids)
    second_confirm = k.post(f"/api/style/profil/odgovor-klijentu/{second['profil_id']}/potvrdi",
                            json={"verzija": 1, "kandidat_sha256": second["kandidat_sha256"]}, headers=A)
    assert second_confirm.status_code == 200, second_confirm.text
    second_matter = _new_matter(k, "Target-Delayed")
    stages_before = len(db.tabele.get("staging_memory", []))
    charges_before = len(db.naplate)
    delayed_calls = []

    def revoke_while_generating(_client, system, user_message):
        delayed_calls.append((system, user_message))
        revoked = k.post(f"/api/style/profil/odgovor-klijentu/{second['profil_id']}/opozovi", headers=A)
        assert revoked.status_code == 200 and revoked.json()["status"] == "REVOKED", revoked.text
        return _resp(NEW_DRAFT)

    monkeypatch.setattr(multi_agent, "_pozovi_agent_api", revoke_while_generating)
    delayed = _run_new_reply(k, second_matter, profile_id=second["profil_id"])
    assert delayed.status_code == 409 and delayed_calls
    assert len(db.tabele.get("staging_memory", [])) == stages_before
    assert len(db.naplate) == charges_before
    revoked_state = k.get(f"/api/style/profil/odgovor-klijentu/{second['profil_id']}", headers=A)
    assert revoked_state.status_code == 200 and revoked_state.json()["status"] == "REVOKED"
    calls_before = len(delayed_calls)
    after_revoke = _run_new_reply(k, second_matter, profile_id=second["profil_id"])
    assert after_revoke.status_code == 409 and len(delayed_calls) == calls_before

    # If an approved example's source changes, its personal derived profile is revoked/fails closed.
    third, _ = _make_profile(k, monkeypatch, sample_ids)
    third_confirm = k.post(f"/api/style/profil/odgovor-klijentu/{third['profil_id']}/potvrdi",
                           json={"verzija": 1, "kandidat_sha256": third["kandidat_sha256"]}, headers=A)
    assert third_confirm.status_code == 200, third_confirm.text
    source_doc = next(row for row in db.tabele["predmet_dokumenti"] if row.get("predmet_id") == sample_matters[0])
    old_source = source_doc["tekst_sadrzaj"]
    source_doc["tekst_sadrzaj"] += " N09-EXAMPLE-SOURCE-CHANGED"
    delayed_count_before = len(delayed_calls)
    stale_source = _run_new_reply(k, _new_matter(k, "Target-Stale"), profile_id=third["profil_id"])
    assert stale_source.status_code == 409 and len(delayed_calls) == delayed_count_before
    third_state = k.get(f"/api/style/profil/odgovor-klijentu/{third['profil_id']}", headers=A)
    assert third_state.status_code == 200 and third_state.json()["status"] == "REVOKED"
    source_doc["tekst_sadrzaj"] = old_source


def test_n09_style_profile_contract_is_strict_and_version_bound():
    from shared.client_reply_style_profile import profile_record, validate_profile_record, validate_style

    # Use valid, distinct UUIDs and demonstrate that unknown/fact-bearing fields are not style.
    refs = [
        {"staging_id": "4c70bd29-8932-4829-99a3-94e8bba14272", "rev": 1, "sha256": "a" * 64},
        {"staging_id": "4c70bd29-8932-4829-99a3-94e8bba14273", "rev": 1, "sha256": "b" * 64},
        {"staging_id": "4c70bd29-8932-4829-99a3-94e8bba14274", "rev": 1, "sha256": "c" * 64},
    ]
    record = profile_record(1, STYLE, refs, "PROPOSED")
    assert validate_profile_record(record)["n09_state"] == "PROPOSED"
    with pytest.raises(ValueError):
        validate_style({**STYLE, "rok": "15 dana"})
    with pytest.raises(ValueError):
        validate_style({**STYLE, "preferira_bullet_liste": True, "preferira_numerisane_tacke": True})
    with pytest.raises(ValueError):
        validate_profile_record({**record, "n09_examples": [{"staging_id": refs[0]["staging_id"], "rev": 2, "sha256": "d" * 64}] * 3})


def test_n10_profile_options_are_owner_scoped_and_return_only_safe_projection(solo, monkeypatch):
    """Options list owner-scoped metadata; full samples are read only after explicit selection."""
    k, db = solo
    samples, _matters, _calls, _drain = _approved_samples(k, db, monkeypatch)
    sample_ids = [row["id"] for row in samples]

    # A pending item owned by A is not an approved example.
    db.tabele.setdefault("staging_memory", []).append({
        "id": "9e5277a3-5916-4ef0-a6d2-d5440fabbf12", "user_id": "uid-A", "predmet_id": samples[0]["predmet_id"],
        "tip": "odgovor_klijentu", "status": "pending", "tekst": "N10-PENDING-SHOULD-NOT-APPEAR", "quality_detail": {},
    })
    import routers.style_checker as style_checker
    resolve_examples = style_checker._n09_ucitaj_odobrene_primere

    async def reject_unselected_example_read(*_args, **_kwargs):
        pytest.fail("Options projection must not read or validate full examples before explicit selection")

    monkeypatch.setattr(style_checker, "_n09_ucitaj_odobrene_primere", reject_unselected_example_read)
    listed = k.get("/api/style/profil/odgovor-klijentu/opcije", headers=A)
    assert listed.status_code == 200, listed.text
    payload = listed.json()
    assert {x["id"] for x in payload["primeri"]} == set(sample_ids)
    assert all(set(x) == {"id", "predmet_naziv", "created_at"} for x in payload["primeri"])
    assert all(x["predmet_naziv"].startswith("N09 synthetic Sample-") for x in payload["primeri"])
    assert "N09-FACT-" not in listed.text and "N10-PENDING" not in listed.text
    assert payload["profili"] == [] and payload["nedostupni_profili"] == 0

    # Only the explicit proposal request resolves source text and N06 provenance.
    monkeypatch.setattr(style_checker, "_n09_ucitaj_odobrene_primere", resolve_examples)
    proposal, _request = _make_profile(k, monkeypatch, sample_ids)
    monkeypatch.setattr(style_checker, "_n09_ucitaj_odobrene_primere", reject_unselected_example_read)
    after_proposal = k.get("/api/style/profil/odgovor-klijentu/opcije", headers=A)
    assert after_proposal.status_code == 200
    assert [(x["profil_id"], x["status"], x["opseg"]) for x in after_proposal.json()["profili"]] == [
        (proposal["profil_id"], "PROPOSED", "USER")
    ]
    monkeypatch.setattr(style_checker, "_n09_ucitaj_odobrene_primere", resolve_examples)
    confirm = k.post(f"/api/style/profil/odgovor-klijentu/{proposal['profil_id']}/potvrdi",
                     json={"verzija": proposal["verzija"], "kandidat_sha256": proposal["kandidat_sha256"]}, headers=A)
    assert confirm.status_code == 200, confirm.text
    monkeypatch.setattr(style_checker, "_n09_ucitaj_odobrene_primere", reject_unselected_example_read)
    confirmed = k.get("/api/style/profil/odgovor-klijentu/opcije", headers=A)
    assert confirmed.status_code == 200
    assert confirmed.json()["profili"][0]["status"] == "CONFIRMED"
    assert "N09-FACT-" not in confirmed.text

    # B's projection remains empty; A's IDs and labels are not revealed.
    b_options = k.get("/api/style/profil/odgovor-klijentu/opcije", headers=B)
    assert b_options.status_code == 200, b_options.text
    assert b_options.json()["primeri"] == [] and b_options.json()["profili"] == []
    assert proposal["profil_id"] not in b_options.text
    assert all(sample_id not in b_options.text for sample_id in sample_ids)
