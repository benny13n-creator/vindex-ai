# PR130 — lokalna korekcija HCC testnog helpera

## Identitet i dokaz uzroka

Osnovica je merge `225ecae9f7f93e63573158f462176b0b707f3cdd`, tree
`30390d561b812fe311288189d07bec9ec90b61a5`. Raniji zeleni PR checkout i
neuspešan post-merge checkout imaju isti tree. Istorijski seed ne određuje
redosled niti; istorijski log ne otkriva koja je nit izvršila prvi upit.

Stari helper u oba HCC modula vraća jedini predmet prvom `execute()`, bez obzira
na tabelu. Kontrolisani RED koristi stvarni `asyncio.gather` i
`asyncio.to_thread`: pet bounded Event kapija pušta upite poznatim redosledom,
bez sleep-a ili produkcione serijalizacije. Svaki od četiri pomoćna upita kao
prvi dobija predmet, a poslednji `predmeti` dobija prazan red; originalni
READY/model-92 test zatim daje aplikacioni 404 na `routers/hearing_cc.py:380`.
Predmet-prvi prolazi. Direktna proba oba helpera dodatno pokazuje razmenu redova.
Početni reproduktor: **6 FAIL / 3 PASS**; isti reproduktor posle korekcije:
**9 PASS**, bez promenjenog očekivanja 92.

Ovo dokazuje mehanizam i dovoljnu reprodukciju incidenta. Ne tvrdi da je
rekonstruisan istorijski raspored niti. Lookup izuzetak je zasebna negativna
proba: `return_exceptions=True` i on daje postojeći 404, ali evidencija razlikuje
`LookupError` od običnog praznog odgovora. U kontrolisanom RED-u izuzetka nema.

## Najmanja funkcionalna korekcija

- `tests/hcc_query.py`: HCC-only izbor eksplicitnih sintetičkih redova prema
  tabeli i filterima, sa zasebnim query stanjem za svaki `table()`; kopije
  rezultata ne menjaju fixture. Nepoznat oblik upita se odbija.
- `tests/test_hearing_cc.py`: postojeći helper delegira tom izboru; fixture-i
  izričito navode vlasnika.
- `tests/test_tau006_hearing_cc_migration.py`: oba helpera dele isti ugovor;
  komentar da je brojač bezbedan za jedan zahtev je uklonjen. Dodate su
  kontrolisane probe rasporeda, cap/fail-soft/404 grana, vlasničkih filtera,
  lookup izuzetka, replay-a i dva konkurentna predmeta/vlasnika.
- Ovaj dokument čuva granice i buduću CI mapu. Produkcioni router, prava,
  readiness, šema, zavisnosti i workflow-i ostaju neizmenjeni.

Sve originalne test funkcije, assertions i dekoratori su sačuvani. Nema novog
SKIP/XFAIL, retry-a, `continue-on-error`, globalnog gašenja randomizacije ili
default executora. Event kapije se oslobađaju u finally; stvarni loader čeka sve
upite. Nove endpoint probe čekaju sopstvene audit/cost zadatke i proveravaju
odsustvo novih nezavršenih taskova. Neaktivne niti default executora nisu curenje.

## Lokalno izvršavanje i granice

Za oba modula koristiti stvarni podržani interpreter, sa svakim seed-om
`1354654572`, `2644438949` i `3116411066`:

```powershell
python -m pytest -p tests.beni_night.offline -v -rfEs --randomly-seed=1354654572 --junitxml=<owned-evidence>/nodes.xml tests/test_hearing_cc.py tests/test_tau006_hearing_cc_migration.py
git diff --check
```

Offline plugin se učitava pre kolekcije; dotenv se ne učitava, testni proces ne
dobija produkcione pristupe. Njegov stvarni DNS/TCP witness mora imati dve
odbijene canary probe, nula neočekivanih pokušaja i nula dozvoljenih spoljnih
konekcija. To je procesna granica, ne globalni OS firewall.

U početnom lokalnom preflight-u Python 3.13.12 ima testne zavisnosti. Oba
pronađena Python 3.11.15 okruženja nemaju ni pytest, pa njihove tri seed probe
ostaju BLOCKED/NOT_RUN dok nema odgovarajućeg postojećeg okruženja ili kasnijeg
odobrenog CI-ja. To nije 3.11 PASS na osnovu grammar provere. Nema preuzimanja ili
instalacije paketa. Završni execution/JUnit/patch/hash i eventualna puna 3.13
proba nalaze se u zasebnom lokalnom evidence paketu, vezanom za stvarni HEAD/tree;
raniji dirty RED/GREEN snapshot-i ostaju sačuvani.

## Buduća CI mapa — nije odobrenje za pokretanje

Za PR sa `codex/hcc130-order-local-20261211` prema `main`, stvarni YAML trigger-i
biraju sledećih **11** primenljivih poslova:

| Workflow | Posao | Potreban dokaz |
| --- | --- | --- |
| tests.yml | pytest, Python 3.11 | Pun SUCCESS, novi HCC čvorovi zaista izvršeni |
| tests.yml | pytest, Python 3.13 | Pun SUCCESS, novi HCC čvorovi zaista izvršeni |
| production-runtime.yml | Byte-compile on production Python (3.11) | SUCCESS |
| production-runtime.yml | Import app + full suite on production Python (3.11) | SUCCESS, stvarni suite i OCR |
| production-runtime.yml | Build production image and boot-check it | SUCCESS, image import i OCR |
| security.yml | secret-scan | SUCCESS bez novih izuzetaka |
| security.yml | sast-core | SUCCESS, ista pravila |
| security.yml | dependency-scan | SUCCESS, ista pravila |
| security.yml | semgrep-core | SUCCESS, navesti granice analize |
| security.yml | sast-full | Izvršen i stvarni nalazi pregledani |
| security.yml | semgrep-full | Izvršen i nalazi/timeout-i pregledani |

Prvih devet su blokirajući poslovi, poslednja dva su postojeći informativni
skeneri i zahtevaju pregled. Ne računati preskočen blokirajući posao ili uspeh
drugog SHA-a. Nakon budućeg odobrenja, proveriti aktuelnu osnovicu, head i PR
merge ref/roditelje/tree preko stvarnih Git objekata i checkout logova svakog
posla. Na ovoj novoj grani S12/S13 `identity --optional` nije obavezni specijalni
source receipt; sam badge ili prosleđeni SHA nisu dovoljan dokaz checkout-a.

`beni-s12-s13.yml` ograničava sva tri svoja posla na originalnu
`codex/beni-s12-s13-review-local-20261211`. Zato ovde nisu izabrani; njihov
SKIPPED nije PASS i ne prepisuje se istorijskih 14/14. Ostali sprint/mailbox/TOS
workflow-i su vezani za druge imenovane grane i/ili putanje. V2 NG nije običan PR
trigger. Ovaj patch ništa od toga ne menja.

Ranijih 225 imenovanih S12/S13 čvorova i dva PG17 prolaza ostaju istorijski dokaz
tačnog starog tree-a. Ova korekcija ne menja njihove izvore, selektore, LAB,
kanonsku šemu ili poslovni runtime; novi kandidat ipak nema sopstveni udaljeni CI.

## Četiri zasebne odluke

A: lokalni helper ugovor se procenjuje iz novih RED/GREEN/JUnit dokaza.
B: integraciona osnova S14 ostaje **NO-GO** bez važećih punih 3.11/3.13, Runtime,
Security i drugih primenljivih provera na novom kandidatu.
C: S14 tehnički prihvat **NOT_RUN**; nije implementiran ovim patch-em.
D: stvarni podaci, aktivacija i beta GO **NO-GO/NOT_RUN**, zasebne odluke.

S12 ostaje ograničen PASS_LOCAL sa otvorenim stručnim prihvatom. S13 finansijski
LAB dokazuje stvarni PostgreSQL/RLS uz Auth/SQL transport zamene, ne GoTrue,
PostgREST ili produkcioni prihvat. HCC filter mock nije dokaz tih granica.
Kanonski S14 ostaje izolacija druge kancelarije, prava po spisu/uređaju, opoziv,
pretraga, obaveštenja, podrška, poverljiva obrada i zadržavanje/brisanje, uz
nezavisnu proveru. Ovaj nalog ne počinje njegovu implementaciju.
