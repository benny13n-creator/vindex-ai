"""NS006 — sloj nad NS005 lažnim Supabase-om (tests/ns005_harness.py), bez izmene NS005 harness-a.

Dodaje tačno ono što Case Evolution lanac traži od baze, prepisano iz migracija:

  • `events.id` PRIMARY KEY (073) — `emit_durable(..., event_id=)` koristi
    `insert(..., ignore_duplicates=True)` = `ON CONFLICT (id) DO NOTHING`;
  • `case_evolution_consequences UNIQUE (event_id, consequence_name)` (096) —
    `_try_claim_consequence` koristi `upsert(..., on_conflict=..., ignore_duplicates=True)`;
  • `case_actions` delimičan UNIQUE `(predmet_id, dedupe_key) WHERE status='open'` (099);
  • RPC `claim_pending_events` (091): `UPDATE events SET claimed_at=now() WHERE dispatched_at IS NULL
    AND (claimed_at IS NULL OR claimed_at < now()-stale) ORDER BY created_at LIMIT n RETURNING *`;
  • PostgREST `.not_.in_(...)` / `.not_.is_(...)` / `.not_.eq(...)` (negacija sledećeg filtera).

Konflikt bez `ignore_duplicates` pri INSERT-u podiže 23505 kao Postgres.
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone

import tests.ns005_harness as h5

# (tabela) -> lista (kolone, uslov) ; uslov(red) True = red učestvuje u jedinstvenosti
JEDINSTVENO = {
    "events": [(("id",), None)],
    "case_evolution_consequences": [(("event_id", "consequence_name"), None)],
    "case_actions": [(("predmet_id", "dedupe_key"), lambda r: r.get("status", "open") == "open")],
    "v2_mutation_idempotency": [(("user_id", "idempotency_key"), None)],
}

PODRAZUMEVANO = {
    "case_evolution_consequences": {"status": "pending"},
    "case_actions": {"status": "open", "closed_at": None, "izvor_dokumenti": []},
    "events": {"dispatched_at": None, "claimed_at": None, "dispatch_attempts": 0, "last_error": None},
    "predmet_dokazi": {"deleted_at": None, "snaga": "srednja"},
}


class _Negacija:
    def __init__(self, upit):
        self._u = upit

    def __call__(self, *a, **k):          # stari oblik `.not_()` iz NS005 harness-a — bez efekta
        return self._u

    def in_(self, k, v):
        return self._u._f("not_in", k, list(v))

    def is_(self, k, v):
        return self._u._f("not_is", k, None if str(v).lower() == "null" else v)

    def eq(self, k, v):
        return self._u._f("not_eq", k, v)


class Upit6(h5._Upit):
    @property
    def not_(self):                         # noqa: D401 — PostgREST svojstvo, ne metoda
        return _Negacija(self)

    def insert(self, red, *a, **k):
        # FRG001: potpis supabase-py 2.28.3 — `insert()` nema `ignore_duplicates`/`on_conflict` (to ima samo
        # `upsert()`). Fake ih je ranije prihvatao i sakrio da se nijedan događaj sa `event_id` nije upisivao.
        nepoznato = set(k) - {"count", "returning", "upsert", "default_to_null"}
        if nepoznato:
            raise TypeError(f"SyncRequestBuilder.insert() got an unexpected keyword argument {sorted(nepoznato)[0]!r}")
        self.opcije = dict(k)
        return super().insert(red, *a, **k)

    def upsert(self, red, *a, **k):
        self.opcije = dict(k)
        return super().upsert(red, *a, **k)

    @staticmethod
    def _poklapa(r, op, k, v):
        if op == "not_in":
            return not h5._Upit._poklapa(r, "in", k, v)
        if op == "not_is":
            return not h5._Upit._poklapa(r, "is", k, v)
        if op == "not_eq":
            return not h5._Upit._poklapa(r, "eq", k, v)
        return h5._Upit._poklapa(r, op, k, v)

    def _sudar(self, r):
        for kolone, uslov in JEDINSTVENO.get(self.t, []):
            if uslov and not uslov(r):
                continue
            for x in self.b.tabele.get(self.t, []):
                if x is r or (uslov and not uslov(x)):
                    continue
                if all(x.get(c) == r.get(c) for c in kolone) and all(r.get(c) is not None for c in kolone):
                    return x
        return None

    def _proveri_kolone(self):
        """Kolona koje u ovoj „bazi" nema (migracija nije pokrenuta): kao PostgREST —
        čitanje daje 42703, upis PGRST204."""
        nema = self.b.nepostojece_kolone.get(self.t) or set()
        if not nema:
            return
        vrsta, telo = self.radnja
        greska = None
        if vrsta == "select":
            trazene = {c.strip() for c in str(self.kol or "").split(",")}
            for c in sorted(nema & trazene):
                greska = '{"code": "42703", "message": "column %s.%s does not exist"}' % (self.t, c)
                break
        elif vrsta in ("insert", "upsert", "update"):
            for r in (telo if isinstance(telo, list) else [telo]):
                for c in sorted(nema & set(r or {})):
                    greska = ('{"code": "PGRST204", "message": "Could not find the \'%s\' column of \'%s\' '
                              'in the schema cache"}' % (c, self.t))
                    break
                if greska:
                    break
        if greska:
            # neuspeo pokušaj se BELEŽI (kao i uspešan) — testovi broje pokušaje
            self.b.dnevnik.append({"tabela": self.t, "radnja": vrsta, "filteri": [], "neuspeh": True})
            raise Exception(greska)

    def _proveri_uuid(self):
        """Kao Postgres: `predmeti.id` je UUID — poređenje sa neispravnim tekstom daje 22P02."""
        if self.t != "predmeti":
            return
        for op, k, v in self.filt:
            if op == "eq" and k == "id":
                try:
                    h5.uuid.UUID(str(v))
                except ValueError:
                    raise Exception('{"code": "22P02", "message": "invalid input syntax for type uuid: \\"%s\\""}' % v)

    def execute(self):
        self._proveri_kolone()
        self._proveri_uuid()
        vrsta, telo = self.radnja
        if vrsta not in ("insert", "upsert") or self.t not in JEDINSTVENO:
            if vrsta == "update" and self.t in JEDINSTVENO and self.t not in self.b.greske:
                return self._update_sa_proverom()
            return super().execute()
        self.b.dnevnik.append({"tabela": self.t, "radnja": vrsta, "filteri": []})
        if self.t in self.b.greske:
            raise self.b.greske[self.t]
        opc = getattr(self, "opcije", {})
        ignorisi = bool(opc.get("ignore_duplicates"))
        ubaceni = []
        for r in (telo if isinstance(telo, list) else [telo]):
            r = copy.deepcopy(r)
            r.setdefault("id", str(h5.uuid.uuid4()))
            r.setdefault("created_at", h5._sada())
            r.setdefault("updated_at", r["created_at"])
            r.setdefault("_rb", next(h5._brojac))
            for kol, vr in {**PODRAZUMEVANO.get(self.t, {}), **self.b.podrazumevano.get(self.t, {})}.items():
                r.setdefault(kol, copy.deepcopy(vr))
            postojeci = self._sudar(r)
            if postojeci is not None:
                if ignorisi:
                    continue                    # ON CONFLICT DO NOTHING — red se ne vraća
                if vrsta == "insert":
                    raise Exception('{"code": "23505", "message": "duplicate key value violates unique constraint"}')
                postojeci.update({k: v for k, v in r.items() if k not in ("id", "_rb", "created_at")})
                ubaceni.append(copy.deepcopy(postojeci))
                continue
            self.b.tabele.setdefault(self.t, []).append(r)
            ubaceni.append(copy.deepcopy(r))
        return h5._Rez(data=ubaceni, count=len(ubaceni))

    def _update_sa_proverom(self):
        """UPDATE koji bi prekršio jedinstvenost (npr. ponovno otvaranje akcije) pada kao u Postgres-u."""
        self.b.dnevnik.append({"tabela": self.t, "radnja": "update", "filteri": [(o, k) for o, k, _ in self.filt]})
        pogodjeni = self._filtrirani()
        for r in pogodjeni:
            probni = {**r, **copy.deepcopy(self.radnja[1])}
            for kolone, uslov in JEDINSTVENO.get(self.t, []):
                if uslov and not uslov(probni):
                    continue
                for x in self.b.tabele.get(self.t, []):
                    if x is r or (uslov and not uslov(x)):
                        continue
                    if all(x.get(c) == probni.get(c) for c in kolone):
                        raise Exception('{"code": "23505", "message": "duplicate key value violates unique constraint"}')
        for r in pogodjeni:
            r.update(copy.deepcopy(self.radnja[1]))
            if "updated_at" not in self.radnja[1]:
                r["updated_at"] = h5._sada() + "#" + str(next(h5._brojac))
        return h5._Rez(data=[copy.deepcopy(r) for r in pogodjeni], count=len(pogodjeni))


def _claim_pending_events(baza, p):
    granica = (datetime.now(timezone.utc) - timedelta(seconds=int(p.get("p_stale_claim_seconds") or 30))).isoformat()
    kandidati = [r for r in baza.tabele.get("events", [])
                 if r.get("dispatched_at") is None and (r.get("claimed_at") is None or str(r["claimed_at"]) < granica)]
    kandidati.sort(key=lambda r: (str(r.get("created_at")), r.get("_rb", 0)))
    out = []
    for r in kandidati[: int(p.get("p_batch_size") or 25)]:
        r["claimed_at"] = datetime.now(timezone.utc).isoformat()
        out.append(copy.deepcopy(r))
    return out


def _n06_publish_client_reply_if_current(baza, p):
    actor = str(p.get("p_actor_id") or "")
    matter_id = str(p.get("p_predmet_id") or "")
    expected = p.get("p_expected_source_revision")
    matter = next((r for r in baza.tabele.get("predmeti", []) if str(r.get("id")) == matter_id), None)
    if not matter or str(matter.get("user_id")) != actor:
        return [{"outcome": "not_authorized", "staging_id": None}]
    payload = p.get("p_staging_row") if isinstance(p.get("p_staging_row"), dict) else {}
    manifest = (((payload.get("quality_detail") or {}).get("n06_client_reply") or {}).get("izvori") or {})
    if (matter.get("n06_source_revision") != expected
            or manifest.get("source_revision") != expected
            or str(payload.get("user_id")) != actor or str(payload.get("predmet_id")) != matter_id
            or payload.get("tip") != "odgovor_klijentu"):
        return [{"outcome": "source_changed", "staging_id": None}]
    inserted = baza.table("staging_memory").insert(payload).execute().data
    return [{"outcome": "published", "staging_id": inserted[0]["id"]}]


def _n06_approve_client_reply_if_current(baza, p):
    actor = str(p.get("p_actor_id") or "")
    stage_id = str(p.get("p_staging_id") or "")
    stage = next((r for r in baza.tabele.get("staging_memory", []) if str(r.get("id")) == stage_id), None)
    if not stage or str(stage.get("user_id")) != actor or stage.get("tip") != "odgovor_klijentu":
        return [{"outcome": "not_found", "approval": None, "idempotent": False}]
    qd = stage.get("quality_detail") or {}
    n06 = qd.get("n06_client_reply") or {}
    existing = n06.get("odobrenje") if isinstance(n06.get("odobrenje"), dict) else None
    expected_sha = str(p.get("p_expected_sha256") or "")
    expected_rev = p.get("p_expected_draft_revision")
    if stage.get("status") == "approved":
        if existing and existing.get("sha256") == expected_sha and existing.get("rev") == expected_rev and existing.get("by") == actor:
            return [{"outcome": "approved", "approval": copy.deepcopy(existing), "idempotent": True}]
        return [{"outcome": "version_changed", "approval": None, "idempotent": False}]
    matter_id = str(stage.get("predmet_id") or "")
    matter = next((r for r in baza.tabele.get("predmeti", []) if str(r.get("id")) == matter_id), None)
    source_revision = p.get("p_expected_source_revision")
    manifest_revision = ((n06.get("izvori") or {}).get("source_revision"))
    if not matter or str(matter.get("user_id")) != actor:
        return [{"outcome": "not_authorized", "approval": None, "idempotent": False}]
    if matter.get("n06_source_revision") != source_revision or manifest_revision != source_revision:
        return [{"outcome": "source_changed", "approval": None, "idempotent": False}]
    if (stage.get("status") != "pending" or stage.get("tekst") != p.get("p_expected_text")
            or qd.get("n06_rev") != expected_rev or qd.get("n06_text_sha256") != expected_sha
            or n06.get("rev") != expected_rev or n06.get("tekst_sha256") != expected_sha):
        return [{"outcome": "version_changed", "approval": None, "idempotent": False}]
    approval = {"sha256": expected_sha, "rev": expected_rev, "by": actor,
                "at": p.get("p_approved_at"), "izvori_sha256": n06.get("izvori_sha256")}
    n06["odobrenje"] = approval
    stage["status"] = "approved"
    stage["is_lawyer_approved"] = True
    stage["approved_by"] = actor
    stage["approved_at"] = p.get("p_approved_at")
    return [{"outcome": "approved", "approval": copy.deepcopy(approval), "idempotent": False}]


RPC_N07 = {
    "n06_publish_client_reply_if_current": _n06_publish_client_reply_if_current,
    "n06_approve_client_reply_if_current": _n06_approve_client_reply_if_current,
}


# S02 / B7 (odluka osnivača A): nova sporna tačka je kandidat (`DISCOVERED`) dok je advokat ne potvrdi. Testovi koji
# proveravaju tok POTVRĐENE protivrečnosti (akcije, kontinuitet, povlačenje izvora) uključuju ovo — isto stanje upisuje
# `routers/sporna_tacka.py` posle izričite potvrde; sama potvrda je dokazana u tests/test_s02_kontradikcije_potvrda.py.
ADVOKAT_POTVRDJUJE = False


def _v2_paket(baza, p):
    """Emulacija `v2_persist_observation_package` (migracije 124/125; pojedinačna stavka = 120/121
    `v2_persist_contradiction`). Pravila prepisana iz SQL-a: provera verzije opažanja (55000 za ustajalo),
    verzija+1, nova tema ili nastavak, OTVORENA kontradikcija po (tema, relacija) se ponovo koristi, aktivni
    članovi se ne dupliraju, kompletno opažanje zatvara neopažene u NOT_OBSERVED, nova tema sa otiskom postojeće
    (ne-MERGED) teme JE ta tema (120: ON CONFLICT po `initial_claim_fingerprint` — S02, dokazano u
    tests/test_s02_odluka_postgres.py). NIJE emulirano: grana RESOLVED→REVIEW_REQUIRED (122) i `xmin` revalidacija —
    stvarni SQL je dokazan nad živom bazom (A016.8)."""
    pid = p["p_predmet_id"]
    pred = next((r for r in baza.tabele.get("predmeti", []) if r["id"] == pid), None)
    if pred is None:
        raise Exception('{"code": "23503", "message": "predmet ne postoji"}')
    tekuca = int(pred.get("observation_version") or 0)
    if p.get("p_expected_version") is not None and int(p["p_expected_version"]) != tekuca:
        raise Exception('{"code": "55000", "message": "ustajalo opazanje"}')
    nova = tekuca + 1
    pred["observation_version"] = nova
    sada = h5._sada()
    mapa, opazene, out = {}, [], []
    for st in p.get("p_paket") or []:
        idx, ref = int(st.get("indeks") or 0), st.get("issue_ref")
        if ref and str(ref).startswith("__nova__"):
            ref = mapa[ref]
        nova_tema = not ref
        if nova_tema and st.get("fingerprint"):
            ista = next((i for i in baza.tabele.get("predmet_issues", []) if i["predmet_id"] == pid
                         and i.get("initial_claim_fingerprint") == st["fingerprint"] and i.get("status") != "MERGED"), None)
            if ista is not None:
                ref, nova_tema = ista["id"], False
        if nova_tema:
            ref = str(h5.uuid.uuid4())
            baza.tabele.setdefault("predmet_issues", []).append({"id": ref, "predmet_id": pid, "user_id": p["p_user_id"],
                "label": st.get("label"), "status": "CONFIRMED" if ADVOKAT_POTVRDJUJE else "DISCOVERED",
                "initial_claim_fingerprint": st.get("fingerprint"),
                "created_at": sada, "updated_at": sada})
        kontr = next((k for k in baza.tabele.setdefault("predmet_contradictions", [])
                      if k["issue_id"] == ref and k["relation_type"] == st["relation_type"] and k["state"] == "OPEN"), None)
        if kontr is None:
            kontr = {"id": str(h5.uuid.uuid4()), "issue_id": ref, "relation_type": st["relation_type"], "state": "OPEN",
                     "tezina": st.get("tezina"), "state_reason": None, "created_at": sada, "updated_at": sada}
            baza.tabele["predmet_contradictions"].append(kontr)
        clanovi = baza.tabele.setdefault("predmet_contradiction_claims", [])
        for did in st.get("dokaz_ids") or []:
            if not any(c["contradiction_id"] == kontr["id"] and c["dokaz_id"] == did and c.get("removed_at") is None for c in clanovi):
                clanovi.append({"id": str(h5.uuid.uuid4()), "contradiction_id": kontr["id"], "dokaz_id": did,
                                "removed_at": None, "observed_at": sada})
        mapa[f"__nova__{idx}"] = ref
        opazene.append(kontr["id"])
        out.append({"out_version": nova, "out_indeks": idx, "out_issue_id": ref,
                    "out_contradiction_id": kontr["id"], "out_created_issue": nova_tema})
    if p.get("p_observation_complete") is True:
        teme = {i["id"] for i in baza.tabele.get("predmet_issues", []) if i["predmet_id"] == pid}
        for k in baza.tabele.get("predmet_contradictions", []):
            if k["issue_id"] in teme and k["state"] == "OPEN" and k["id"] not in opazene:
                k.update({"state": "NOT_OBSERVED", "state_reason": f"nije opazena u kompletnom opazanju v{nova}", "updated_at": sada})
    return out


class Baza6(h5.Baza):
    def __init__(self, tabele=None):
        super().__init__(tabele)
        self.rpc_impl["claim_pending_events"] = _claim_pending_events
        self.rpc_impl["v2_persist_observation_package"] = _v2_paket
        self.rpc_impl.update(RPC_N07)
        self.nepostojece_kolone: dict[str, set] = {}   # {tabela: {kolona}} — migracija nije pokrenuta

    def table(self, ime):
        return Upit6(self, ime)

    def from_(self, ime):
        return Upit6(self, ime)


def pripremi(monkeypatch, tabele=None):
    """Kao `ns005_harness.pripremi`, ali nad `Baza6`. Uvozi Case Evolution module PRE zamene
    `_get_supa`, da i oni dobiju lažnu bazu (harness menja samo već uvezene module)."""
    import api  # noqa: F401 — isti redosled uvoza kao produkcija (event_bus pre case_evolution)
    import services.event_bus  # noqa: F401
    import services.case_evolution  # noqa: F401
    import services.v2_projection  # noqa: F401
    import routers.evidence  # noqa: F401
    import routers.case_dna  # noqa: F401
    monkeypatch.setattr(h5, "Baza", Baza6)
    return h5.pripremi(monkeypatch, tabele)


def dispecuj(puta: int = 1) -> list[dict]:
    """Pokreće STVARNI `dispatch_pending_events` (isti koji DispatchLoop zove na 3 s)."""
    import asyncio
    from services.event_bus import dispatch_pending_events
    return [asyncio.run(dispatch_pending_events()) for _ in range(puta)]


ocisti = h5.ocisti
zaglavlje = h5.zaglavlje
