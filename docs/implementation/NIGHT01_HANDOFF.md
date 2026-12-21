# Night 01 — jedan lokalni kandidat i granice dokaza

Odluka: **spreman za lokalni pregled; nije kompletan servisni prihvat niti
odobrenje za PR/merge/deploy/produkciju.** Prvi nedovršeni ID je B4.

Osnovica GitHub main, potvrđena na početku i na završnom read-only čitanju:
`adb211ec7e8dab89381b4ff1c0b8efbd6ef83ea3`, tree
`3245163cd168531bdb52a40f27aef3d548fc3113`. Nije se pomerila.
Branch `codex/night-01-scan-intake-local`, zasebni night-01-scan-intake/repository.
Poslednji programski commit `77ce4f63a96d73e86e4c2c9cca1d3ad46a587b39`, tree
`49ff75b49b0031fe7cb7a6fe9484ab38b580e0a5`. Naredni završni checkpoint dodaje
samo ovu predaju/atribute pakovanja. Njegov HEAD/tree i kompletan binary patch
su u privatnom `../evidence/FINAL_PACKAGE.json` i `night01-final.patch`.
Dokazovani dirty sadržaj odgovara sačuvanim checkpoint-ima: commitovanje nije
menjalo testirani kod. Katalog potvrda po fajlovima/SQL hash-evi su u istom paketu.

## ID → izvršenje → ishod

PASS_LOCAL_SCOPED u tabeli nije celoviti stvarni servisni/pilot/proizvodni PASS.
Brojevi različitih regresionih skupova se preklapaju i ne sabiraju se kao jedinstveni testovi.

| ID | Ishod | Vrsta, komanda i artefakt |
| --- | --- | --- |
| A1 | PASS_LOCAL | Pregled plana/registra i git diff; jedan aktivni zapis u postojećim dokumentima, istorija i S14–S16 očuvani. Checkpoint 9978e0f9. |
| A2 | PASS_LOCAL | Isti diff: deset obaveznih zahteva, sva četiri izlaza #10 obavezna. Nisu označeni implementiranim samo zato što su upisani. |
| A3 | PASS_LOCAL | Isti kanonski zapis: Vindex izvor prava/podataka, Beni jedini izvršilac, Dot opcioni Premium; tri tarife/cene otvorene; obavezna zamena modela i P/Pinecone hard gate; 20.01.2027 cilj, ne pilot GO. |
| A4 | PASS_LOCAL | UTF-8 JSON/ID/split/SHA provera: 9 različitih slučajeva, 7 development + 2 acceptance (odvojeni holdout), zamrznuti SHA b8084e0a… nije promenjen. Fixture text nije OCR/model dokaz. |
| B1 | PASS_LOCAL_SCOPED | API/V2 + stvarni lokalni PG17/RLS: pregledana polja, konflikt/CAS, poreklo i replay; `test_night01_confirmed_fields.py`, `test_night01_fields_postgres.py`, `night01-fields.mjs`. Detalji NIGHT01_FIELD_CONTRACT.md. |
| B2 | PASS_LOCAL_SCOPED | `test_night01_source.py`, S08 boundary/provenance i `night01-source.mjs`: stvarno renderovani pikseli strane 2, byte/hash/access provere, NOT_LOCATED i visoka pouzdanost nisu verifikacija. PNG snimci pregledani; NIGHT01_SOURCE_VIEW.md. |
| B3 | PASS_LOCAL_SCOPED | Početni 3 FAIL/2 PASS, potom 310 PASS/2 postojeća XFAIL; current worker/API/browser regresije ostaju zelene. `test_night01_summons.py`, `night01-summons.mjs`, NIGHT01_SUMMONS_REVIEW.md. Datum dostave/pravni rok nisu izmišljeni. |
| B4 | BLOCKED | Nema potvrđenog lokalnog GoTrue/PostgREST targeta; Docker CLI nije dostupan, postojeći r13 launcher zahteva standardni Ubuntu/Docker. Native PG sa Auth GUC i HTTP dvojnici nisu ta zamena. Ceo scan→trajni predmet→browser servisni lanac nije potvrđen. |
| C1 | PASS_LOCAL_SCOPED | RED 2 FAIL → API/regresija 47 PASS, native PG kasnije 23 PASS ukupno, `night01-taxonomy.mjs`: odvojene ose, važeće uloge, čist novi B. NIGHT01_MATTER_TAXONOMY.md. |
| C2 | PASS_LOCAL_SCOPED | API 404 RED → trajan version-CAS draft; `test_night01_draft.py`, PG fresh-connection/RLS/CAS/replay, `night01-draft.mjs` i integrated: refresh/drugi predmet/nov browser context, 503 bez lažnog uspeha, nema finalnog predmeta. NIGHT01_UNFINISHED_INTAKE.md. |
| C3 | PASS_LOCAL_SCOPED | `test_night01_search.py`, search/tombstone/schema regresije, PG17 i `night01-search.mjs`: pisma/kvačice/broj, različiti sudovi ostaju različiti ID-evi, nema tuđeg pogotka. C5 je dodao uski legacy read samo za odsutnu RPC uz upozorenje. NIGHT01_SEARCH.md/NIGHT01_INTEGRATION.md. |
| C4 | PASS_LOCAL_SCOPED | Prvi RED bio je nepotpun Storage fixture; potvrđeni RED na neizmenjenom adb211ec potom hvata baš novi receipt istih bajtova. `test_night01_original_duplicate.py`, PG boolean i `night01-duplicate.mjs`: 0 novih read/model/Storage/queue efekata na upozorenju, nova verzija/nova potvrđena dostava zasebne. Nije univerzalna atomskost različitih receipt-a. NIGHT01_DUPLICATE_ORIGINAL.md. |
| C5 | PASS_LOCAL_SCOPED / SERVICE_BLOCKED | `C5-regression-final.txt`: 290 PASS, 2 istorijska XFAIL, exit 0, 0 neočekivanih mrežnih pokušaja. Osam namenskih V2 scenarija + 49/49 API, 41/41 nov predmet, 38/38 ročišta/pretraga, 53/53 prijem. Dva sintetička korisnika, bez promene drugog predmeta. Stvarni servisni zbir ostaje B4 BLOCKED. |
| D1 | PASS_LOCAL_SCOPED / REAL_MODEL_NOT_RUN | D1-regression.txt 40 PASS, exit 0/mreža 0; AST inventar 81 fajl/177 model argument mesta (nije fizički poziv)/139 gpt4o hints. Dve intake namene imaju odvojenu config uz iste aktivne defaults; sintetički paket kvaliteta/troška pripremljen. NIGHT01_MODEL_PREPARATION.md. |
| D2 | NOT_RUN | Zavisi od punog A–C; B4 nije zatvoren. #9 i sva četiri #10 izlaza ostaju obavezni, bez nove implementacije finansija/Gmail-a. |
| D3 | PASS_LOCAL_HANDOFF | Zapis, commit-i, patch, hash manifest, sačuvani RED i proverena lokalna ručna komanda. Nema rada radi popunjavanja trajanja. |

## Najjače obaranje i sačuvane granice

- Stvarni PG proverava SQL writer i append-only odluku; fresh connection/replay
  vraća isti rezultat bez prepisivanja kasnije ručne izmene. Auth GUC i psycopg
  transport su izričite LAB zamene, nisu GoTrue/PostgREST.
- Browser prva PDF iframe proba nije prikazala učitani sadržaj i nije prihvaćena;
  kasniji PNG/pixel/hash dokaz je izvršen. Pogrešan broj sa 99% ostaje predlog.
- Stari manual form test: jedan JS fetch, tri fizička pokušaja na praznom TCP
  resetu. Novi nedovršen HTTP odgovor proverava tačno 1 fetch/1 POST, unknown i
  očuvan unos; stari RED sačuvan. Nije produkcioni transport/exactly-once dokaz.
- Stari test nove dostave dopunjen je eksplicitnim checkbox-om, uz očuvana dva
  različita receipt/job ID-a. Nije prihvaćen hash kao jedini poslovni identitet.
- Dva početna šira search pada ispravljena su kompatibilnošću stare šeme, bez
  fail-open-a na DB/auth grešku. Jedan audit network-denial potvrđen je i na
  baseline-u; lokalni test sada ima eksplicitan audit adapter uz isti HTTP401.
- Samostalne foreground/unit probe van wrapper-a nisu egress dokaz. Završni
  wrapper fail-fast guard beleži stvarne brojače; canary blokade su očekivana
  negativna kontrola. Nema dozvoljenog spoljnog procesorskog poziva.

## Pakovanje, čišćenje i ponavljanje

Svi sopstveni PG pokušaji (14, uključujući neuspešni sandbox initdb) imaju
server_stopped=true i removed=true. Logovi/manifests su sačuvani. Stari demo
portovi i tuđi worktree-ovi nisu resetovani. Kopija baseline reproduktora je
sačuvana byte-for-byte u evidence/C4-baseline-reproducer.py.txt.

PDF xref razmaci su originalni binarni bajtovi: završni git diff --check ih je
prvo prijavio kao text whitespace. Dve PDF/PNG grupe sada imaju ispravnu binary
.gitattributes oznaku, bez izmene ijednog PDF bajta. SQL167–172 imaju LF oznake;
svih šest raw byte/hash vrednosti je provereno prema Git blob-u. SQL sadržaj
u odnosu na programski checkpoint nije promenjen. PG launcher primenjuje
read_text, tako da LF pakovanje ne menja izvršeni tekst. Nema ponavljanja stare
SQL istorije, startup migracije ili udaljene primene.

`py_compile`: 30 promenjenih Python fajlova; `node --check`: 25 JS/MJS; PASS.
`git diff --check adb211ec`: PASS posle ispravne oznake binarnih fixture-a.
Nema workflow/requirements/Render/promene secrets ili produkcionih podešavanja.

Ručna sintetička proba:

```powershell
# U ovom night-01-scan-intake/repository direktorijumu, postojeći Node/Playwright:
node frontend-v2-ng/tests/night01-manual.mjs
```

Otvoriti LOCAL_SYNTHETIC_READY adresu iz izlaza. Ona daje sintetički A/B ulaz
i testni PDF. Preduslovi, koraci i Ctrl+C stop su u NIGHT01_INTEGRATION.md.
`--check` je stvarno izvršio browser ulaz i uredno zatvorio resurse. To je
HTTP/Auth/DB dvojnik, nema produkcionu prijavu i nije dokaz B4.

## Tačan nastavak

Na postojećem **odobrenom** Ubuntu r13 LAB-u, bez novog resursa/troška, izvršiti
B4 za ovaj tačan kandidat sa SQL167–172: stvarni GoTrue/PostgREST/Storage/PG/RLS,
V2 i radnik, poor scan + summons bez dostave, save/correct/reopen. Dok takav target
nije potvrđen i nalog za tu probu važi, taj dokaz ostaje BLOCKED; ne bira se
nepoznata baza i ne koristi se produkcija. Potom obnoviti samo pogođene dokaze.

Stvarni OCR/model kvalitet, stručni prihvat, zamena GPT4o/mini i P kvalifikacija
ostaju otvoreni; dva acceptance fixture-a nisu iskorišćena za tuning. Udaljeni
CI i produkcija su NOT_RUN. Cena stvarne produkcije/modela NIJE MERENA; dodatni
odobreni/izvršeni trošak ovog lokalnog naloga je 0. Nema push-a, PR-a, merge-a,
deploy-a, aktivacije, Gmail-a, slanja ili finansijske radnje.
