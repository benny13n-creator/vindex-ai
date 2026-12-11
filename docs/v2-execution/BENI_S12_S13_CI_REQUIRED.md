# S12/S13 — CI ugovor za review granu

Grana: `codex/beni-s12-s13-review-local-20261211`, PR prema `main`.
Proverena osnovica: `62ec4f33a2ba37a9c1700c2701603fb04b79b1ec`.
Polazni lokalni kandidat: `9e433fe23bceef8acd06b28f4823c9fe18bd3baa`.
Ovaj CI dodatak dobija **novi HEAD/tree**; polazni tree nije očekivanje za izmenu.
Dokaz na GitHub-u još je `NOT_RUN`. PR/merge SHA ne postoji pre otvaranja PR-a.

Ovo je verzionisana dopuna postojeće review mape `CI_REQUIRED.md`. Ne predstavlja
CI_PASS, odobrenje izdavanja, promenu zaštite grane ili nove budžete.

## Stvarni checkout, pre i posle svakog posla

`scripts/s12_s13_ci.py identity` proverava odredišni/izvorni repo, tačnu granu,
base `main`, event `pull_request`, broj PR-a i ref `refs/pull/<N>/merge`. Stvarni
Git HEAD mora biti jednak `GITHUB_SHA` i event `merge_commit_sha`; raw Git header
mora imati roditelje `[base_sha, head_sha]`. Tree se čita iz Git objekta, ne iz
prosleđene očekivane vrednosti. Izmenjeni tracked sadržaj se odbija. Raw header
čuva proveru roditelja i kod podrazumevanog shallow checkout-a.

Svih 14 poslova beleže `S1213_CHECKOUT` JSON pre i posle izvršenja, sa stvarnim
execution SHA/tree, head/base SHA, poreklom i ref-om. Pre/post zapisi istog posla
moraju biti jednaki. Matrix etiketa razlikuje Python 3.11 i 3.13. Ostale grane
zadržavaju postojeći obim preko `--optional`; novi LAB nema takav izuzetak.

Za budući prihvat uporediti **svih 14 stvarno izvršenih job logova/receipts**:
isti integrisani SHA/tree i isti head/base. Lokalni test metapodataka nije dokaz
GitHub izvršenja. Promena head-a/base-a zahteva novu kvalifikaciju integracije.
Završna S12/S13 kapija proverava svoja dva zavisna posla; ne zamenjuje nezavisne
Test Suite/Runtime/Security workflow-e ili platformsku zaštitu grane.

## Tačan spisak 14 izvršenja

| Workflow / job ID | Prikazani naziv | Potreban rezultat |
| --- | --- | --- |
| tests.yml / pytest, Python 3.11 | pytest (Python 3.11) | SUCCESS, izvršeni novi čvorovi u punom skupu |
| tests.yml / pytest, Python 3.13 | pytest (Python 3.13) | SUCCESS, odvojeno matrix izvršenje |
| production-runtime.yml / compile-on-production-python | Byte-compile on production Python (3.11) | SUCCESS |
| production-runtime.yml / import-and-test-on-production-python | Import app + full suite on production Python (3.11) | SUCCESS, stvarni import/suite i primenljivi OCR koraci |
| production-runtime.yml / production-docker-build | Build production image and boot-check it | SUCCESS, stvarni build/import i primenljivi OCR koraci |
| security.yml / secret-scan | secret-scan | SUCCESS, Gitleaks bez novih izuzetaka |
| security.yml / sast-core | sast-core | SUCCESS, neoslabljen blokirajući Bandit |
| security.yml / dependency-scan | dependency-scan | SUCCESS, postojeći runtime installer/verifier i važeći izuzeci |
| security.yml / semgrep-core | semgrep-core | SUCCESS, neoslabljen blokirajući Semgrep; navesti neanalizirane/timeout granice |
| security.yml / sast-full | sast-full | izvršen, artefakt pregledan; informativni SUCCESS nije zero-findings |
| security.yml / semgrep-full | semgrep-full | izvršen, artefakt pregledan; `|| true` ne dokazuje odsustvo nalaza |
| beni-s12-s13.yml / s1213-targeted | S12 S13 named offline proofs | SUCCESS, svih 176 zamrznutih čvorova bez FAIL/ERROR/SKIP/XFAIL |
| beni-s12-s13.yml / s1213-postgres | S13 two clean owned PostgreSQL runs | SUCCESS, dva čista prolaza, prvi cleanup pre drugog, drugi repeat PASS |
| beni-s12-s13.yml / s1213-required | S12 S13 required completion gate | SUCCESS, oba ciljna posla success; failure/cancelled/skipped/missing se odbijaju |

Četiri blokirajuća Security skena ostaju blokirajuća; dva postojeća informativna
skenera ostaju informativna, uz pregled njihovih stvarnih nalaza. Nema novih
izuzetaka, promena kontrola ili tvrdnje da SUCCESS znači nula bezbednosnih nalaza.
Pre merge-a ponovo proveriti stvarna required/review pravila platforme.

## Imenovani sintetički čvorovi

`scripts/s12_s13_ci_nodes.json` čuva tačnih 176 testcase identiteta i 22 imenovana
selektora: 82 ranije S12/work-boundary provere, 25 S13 bootstrap/regresija i 69
CI ugovor/regresija. Inventar ranijih čvorova potiče iz sačuvanih uspešnih JUnit
dokaza; novi CI čvorovi su odvojeno lokalno izvršeni. Ne zamrzava se samo zbir.
Neuspešan exit code, nedostajući/dupliran/neočekivan čvor, error, skipped ili xfail
obara ciljani posao. `xfail_strict=true` odbija i neočekivani XPASS.

Pokretač koristi postojeći `tests.beni_night.offline` i proverava njegove stvarne
brojače: dve odbijene canary probe, nula neočekivanih pokušaja/nedozvoljenih veza,
pytest exit 0. JUnit se čita postojećim defusedxml-om uz zabranu DTD/entities/
external. Parser se učitava samo u ciljnom koraku posle instalacije postojećih
zavisnosti; identity preflight je stdlib-only.

## Dva S13 prolaza

Postojeći Ubuntu 24.04 Actions runner, ne-root, postojeći PostgreSQL 17 alati na
`/usr/lib/postgresql/17/bin`, postojeće zavisnosti i javni tokenizer cache. Ako
alati nedostaju, posao pada pre novog DB klastera: nema fallback-a na postojeću
bazu, podizanja cloud resursa ili instalacije drugog DB servisa.

Jedina poslovna izvršna putanja ostaje:

```sh
python scripts/test_db.py s13 --output <RUNNER_TEMP>/beni-s1213/postgres/runs
```

Isti argv se poziva dvaput sekvencijalno. Svaki poziv pravi nov owned klaster i
sintetičke identitete. Posle prvog poziva obavezni su exit 0, koraci 1/5/6 PASS,
zaustavljeni sopstveni API/PG i uklonjen runtime; inače drugi nije dozvoljen.
Drugi mora imati drugi system identifier i potvrđen hash prvog čistog manifesta,
isti checkout/šemu/fixture i `repeat_from_zero=PASS`. Stvarni native PG/RLS ostaje
odvojen od laboratorijskih Auth/SQL transport zamena. Nema GoTrue/PostgREST,
browser ili produkcionog prihvata.

Artifakti su allowlist: source receipts, ciljni JUnit/mrežni rezultat i provereni
javni manifest/step5/step6/restart/CSV. Nikada se ne upload-uju runtime direktorijum,
privatna app konfiguracija, tajne ili sirovi servisni logovi. Novi artifakti imaju
retention 1 dan. Dozvole novih poslova su isključivo `contents: read`, checkout
ne čuva kredencijale. Postojeće CI dozvole nisu proširene. Nema novog servisa,
produkcijske konfiguracije ili migracije. Važi postojeći limit potrošnje od $0;
u ovoj etapi nema push-a ili udaljenog izvršavanja.

## Važenje ranijih dokaza

S12 ostaje ograničen PASS_LOCAL sa stručnim prihvatom otvorenim; Auth/DB/Storage/
model dvojnici. S13 ostaje lokalna finansijska vertikala na stvarnom PostgreSQL/RLS
sa zamenama za Auth i SQL transport. Nisu dokazani source-bound automatska naplata,
promena izvora pri odluci, izgubljena DB potvrda, GoTrue/PostgREST, browser ili
produkcija. CI delta ne menja te poslovne putanje, kanonsku šemu ili obračun.
Zbog toga se lokalno ne ponavljaju 82 + 25 testova ili dve servisne probe.
Novi integrisani kandidat ipak mora imati sopstveni stvarni udaljeni CI dokaz.
