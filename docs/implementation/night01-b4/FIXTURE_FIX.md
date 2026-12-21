# B4 fixture — lokalna korekcija posle prvog Actions kruga

Osnovica: `99e0d7b656943cb42d03f131c9b0db1890c79d28`, tree
`6e54675e0a78fc9f55d556d6d4fdab90e5eed39b`.
Novi lokalni SHA/tree su u završnom sestrinskom
`evidence/B4_FIXTURE_REVIEW_PACKAGE.json`. Nema push-a/novog CI-ja.

## Utvrđen kvar i granica istorijskog dokaza

[CI 50747582640](https://github.com/benny13n-creator/vindex-ai/actions/runs/50747582640)
je FAIL: `B4_REAL_FIXTURE_FAILED`, pre browsera. Njegov source.json potvrđuje
SHA/tree i tačan manifest 50 izvršenih baseline/dodatnih SQL koraka; u njemu
nema `002_klijenti_crm.sql`. Jedina kanonska definicija `public.user_roles`
je u tom fajlu, dok fixture radi POST `/rest/v1/user_roles` za svakog aktera.

Na novom sopstvenom PG 17.9 klasteru izvršen je **isti** SQL tekst: svih 50
`executed_sha256` vrednosti jednako je zamrznutom CI popisu u
`tests/night01_b4/ci-50747582640-schema.json`. Tabela ne postoji. Sintetički
Auth insert i profil uspevaju, a upis prve uloge pada sa stvarnim PostgreSQL
`42P01` (undefined_table). Originalni fixture daje `B4_FIXTURE_HTTP_ERROR`.
Sačuvani RED je 1 FAIL; početni zaseban Windows Git ownership ERROR nije
proglašen ovim programskim uzrokom.

**Ograničenje:** native proba koristi HTTPX/Auth transportni dvojnik nad pravim
PostgreSQL-om. HTTP404/PGRST205 je u toj probi eksplicitno mapiranje dvojnika.
Originalni CI nije izvezao child stderr/HTTP status, pa taj konkretni istorijski
HTTP odgovor nije neposredno opažen. Dokazan je nedostajući obavezni preduslov
koji taj fixture na posmatranoj šemi ne može da zadovolji; ne tvrdi se da je
novi stvarni GoTrue/PostgREST/browser krug prošao.

## Minimalna korekcija

- Samo B4 bootstrap uključuje **postojeći ceo kanonski**
  `migrations/002_klijenti_crm.sql`, odmah posle `supabase_setup.sql`, pre 014.
  To je isti pregledani preduslov koji već koristi S13 LAB; nema ručno
  kopirane role tabele, admin bypass-a ili novog migracionog fajla.
- Raw Git izvor002: 11.154 bajtova,
  SHA-256 `09b232322efc9fb1b21972fd084693265161ab72c9ab1780f5b4eeeab3d94cf1`.
  Postojeći SQL 002 i 073–173, aplikacioni kod, prava produkcije i generic r13
  launcher nisu izmenjeni. Nova LAB selekcija ima 51 korak.
- Fixture piše sadržajno prazan izveštaj o fazi: ok/stage/status/code/completed.
  Greške imaju fiksne oznake aktera/faze i allowlist kodova; nikada telo,
  email, lozinku, token, HTTP zaglavlja ili `str(exception)`.
- Runner validira strogu šemu, redosled, veličinu i rezultat pre izvoza
  `b4-fixture-result.json`. Nepoznat/izmenjen zapis ili neuspešan proces ne može
  postati uspeh. Ako proces padne bez dijagnostike, faza ostaje BOOTSTRAP /
  PROCESS_EXIT; konkretan endpoint se ne izmišlja.
- Nema automatskog ponavljanja seed-a: sačuvani privatni config ili prethodna
  dijagnostika odbijaju ponovno kreiranje naloga. Nedostignuti browser/prihvat
  i dalje su FAIL/NOT_RUN, ne SKIPPED PASS.
- Admission završnog paketa zahteva jednog roditelja26644bd8, lokalnu fixture
  korekciju direktno na prethodno odobreni99,
  uz stvarni Git SHA/tree/ref, clean checkout i samo B4 CI/test/docs deltu.
  Ta izmena čuva proveru roditelja za novu lokalnu reviziju; ne uklanja zaštite.

## Izvršene ciljane provere

| Provera | Rezultat | Granica |
| --- | --- | --- |
| Originalni fixture + ista zamrznuta CI šema | RED 1 FAIL; ROLE / SQLSTATE 42P01 | Stvarni PG, HTTP/Auth dvojnik |
| Popravljeni seed sa kanonskim002 | PASS; 2 korisnika/profila/uloge i 2 predmeta, 8 potvrđenih koraka | Stvarni PG, HTTP/Auth dvojnik |
| Stari zamrznuti manifest kao negativna kontrola | PASS; nedostajuća tabela, ROLE_OWNER, bez privatnog config-a | Ne predstavlja HTTP istorijskog CI-ja |
| Replay seed-a | PASS; odbijen, bez novih zahteva/duplikata | Obe pozitivna/negativna native postavka |
| Poslovni efekti | 0 intake jobs/documents/field decisions; sačuvane obe napomene | Ne preseed-uje rezultat za browser |
| Faze/status/sanitizacija/nevalidni odgovori/false success | 25 novih lokalnih testova PASS | Kontrolisani HTTP dvojnici |
| Postojeći B4 package kontrakt | 49 PASS; zajedno sa prethodnim redom 74 PASS | Izbor jednog workflow-a, source guard, raw SQL, cleanup itd. |
| Native konačni skup | 2 PASS, exit 0, bez SKIP/XFAIL | Fresh owned PostgreSQL17.9; cleanup i privatni config provereni |
| Stvarni novi GoTrue/PostgREST/browser CI | NOT_RUN | Ovim nalogom zabranjen |

Python 3.11.15; lokalni egress guardi beleže 0 neočekivanih pokušaja. Native PG
koristi sopstveni port/lozinku/svež proces i potvrdu vlasništva; ne usvaja bazu.
Svi sopstveni klasteri su zaustavljeni/uklonjeni. Privatni sintetički config-i
su obrisani pojedinačno samo iz manifestovanih test direktorijuma. Javni RED,
manifesti i dijagnostika su očuvani. Stare demo instance nisu dirane.

## Ponovljive komande

Iz ovog repository direktorijuma, uz postojeći sesijski offline wrapper:

```powershell
$py='C:/Users/Benny/miniconda3/envs/vindex_py311/python.exe'
& $py ../run_offline_checks.py --analytics-double -q tests/night01_b4/test_fixture.py tests/night01_b4/test_package.py --tb=short
$env:NIGHT01_RUNTIME=(Resolve-Path ../runtime).Path
$env:NIGHT01_PG_BIN='C:/Program Files/PostgreSQL/17/bin'
& $py ../run_offline_checks.py --analytics-double -q tests/night01_b4/fixture_postgres.py --tb=short
```

Windows initdb radi u prethodno proverenom korisničkom kontekstu. Kada vlasnik
Git checkout-a pripada sandbox nalogu, samo taj proces ima tačno ograničeno Git
poverenje za provereni repo; globalni Git config/protekcije nisu menjani.

## Preneti dokazi / odluka

Programski81e67fdd, 64 aplikacione regresije, 28 prethodnih native OCR/SQL provera
i četiri browser scenarija ostaju neizmenjeni. Ne ponavljaju se jer ova delta
ne menja te fajlove/putanje. Schema, fixture i njegova dijagnostika dobijaju
novi ciljani native dokaz iznad. To ne pretvara njihove Auth/transport dvojnike
u stvaran servisni lanac niti daje stručni/modelski prihvat.

LOCAL_FIXTURE_FIX_PASS. Celovit B4 ostaje otvoren: poslednji udaljeni krug FAIL;
novi kandidat CI NOT_RUN; D2 NOT_RUN. Sledeća radnja je pregled i zasebno odobrenje
push-a tačnog novog SHA/tree-a i jednog B4 kruga. Ovde nema push-a, CI-ja,
produkcije, deploy-a, aktivacije, novih zavisnosti/resursa ili dodatnog troška.

## Subsequent actual CI: host diagnostic import

50845792768 on dd7a45a3: FAIL ModuleNotFoundError, cleanup PASS. Public child
fixture result was not exported. Stdlib-only local call reproduced missing httpx
through fixture_diagnostic -> fixture. The content-free constants now live in
fixture_contract.py, imported by both sides; no host dependency added.
75 local tests PASS on Python3.11.15 -X utf8, including a -S subprocess that
requires correct diagnostic without httpx. Existing application and schema unchanged.
Local logs and original CI exports: sibling evidence/B4-CI-50845792768-*.
