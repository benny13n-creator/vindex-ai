> Aktuelno: [service gate paket / revizija 6](NIGHT01_OUTPUT10_SERVICE_GATE.md), GO_ZA_CI za jedno posebno odobrenje, NO_GO_RELEASE. Novi LAB baseline patch i dokaz su odvojeni od očuvanih prethodnih rezultata; dva stvarna ciklusa i dalje NOT_RUN. Sledeći tekst je istorija prethodne etape.

# #10 — završna integraciona kvalifikacija, 23.12.2026.

**NO_GO za izdanje i aktivaciju.** Lokalno izvršiva dopuna je završena. Postojeći poslovni kod nije ponovo saniran niti mu je promenjeno računovodstveno pravilo. Pripremljen je novi scan-to-output servisni tok, ali dva stvarna Ubuntu ciklusa nisu izvršena. Ovo je dokazni prilog [jedinom release paketu, revizija 5](NIGHT01_OUTPUT10_RELEASE_PACKAGE.md).

## Izvor i jednakost

- Ulazni čist dokumentacioni HEAD: `abc40cf578607a9bb75de237163a8148d4426451`, tree `fc0fc38b159d625dc23c45b3466b302b834bdb3c`. Osam razlika prema ranije testiranom programu su dokumenti.
- Ranije testirani program: `10ca003d78a6da6d4b5a74e594e8f76a0c85d538`, tree `26f6f0ee2a75ac086e5c290982194f8e10737593`.
- Završni novi program: `ec1eae9cc92cc1602b8ecb168a0407fa0afb6168`, tree `1096c9b05b8d38c485a515504f94d2511c5bb5fd`. Kasniji dokumentacioni HEAD beleži privatni FINAL.json; dokument nije izvršni dokaz sam sebi.
- Read-only GitHub provera: main ostaje `139d5e22003c68c4dc7c7c23b29dc5b20ec605d0`, tree `11aa3142891ff95bb90ba85a3b22ccc2cf0717d3`. [PR #135](https://github.com/benny13n-creator/vindex-ai/pull/135) ostaje Draft, head `b7ff772253c79ec0154f2c73c82111605404b1fc`, stari integrisani checkout `c7e2627df99b8146ae74e3984becea57c2e52d70`. Novi kandidat nema GitHub merge checkout.
- Nisu menjani aplikacioni router-i/shared, frontend/SW, raw migracije, dependency pinovi, Dockerfile, security.yml/izuzeci ni postojeći r13 launcher. SOURCE-EQUALITY.json proverava Git blobove. Menjaju se samo navedeni #10 LAB/testni ulazi i naslov postojećeg servisnog workflow koraka.
- Ranijih **16.007 PASS / 371 SKIP / 2 XFAIL**, **912 pogođenih**, 40 PG/API/V2 kontrola, 14 finansijskih faza, 33 postuslova i 11 browser regresija ostaju sa svojim stvarnim izvorom 10ca. Nisu predstavljeni kao novi puni prolaz. Promenjeni servisni ugovori imaju zasebnih 87 izvršenih provera na oba interpretera. Exact ZIP oracle i njegovi aplikacioni ulazi nisu promenjeni.

Privatni dokazni koren je `output10-evidence/integration-qualification-20261223`, pored repozitorijuma. FINAL.json sadrži SHA-256 artefakata i SOURCE-EQUALITY.json mapu jednakosti. Prethodni finance-integration-20261223/FINAL-LOCAL-INDEX.json i svi RED zapisi su očuvani.

## QA i stvarni izvori

| Kapija | Status | Izvršeni dokaz / ograničenje |
|---|---|---|
| Finansijska sanacija | PASS_LOCAL, prethodni nepromenjeni ulazi | Raniji 40 native kontrola i 14 faza; ne ponavljaju se. Stvarni PG/RLS, Auth/native SQL dvojnici. |
| Zaokruživanje | PASS merenja; **BLOCKED za poslovni prihvat razlike** | Novi ec1eae9c, 8 slučajeva, 24 trajna invoice ID-ja, proforma pre/posle konverzije, PDF i postojeći izveštaji. Detalji ispod. |
| V2 iznosi | PASS_LOCAL ograničen | ec1eae9c, 24 ista PG ID-ja i iznosa u listi faktura posle refresh-a; 0 POST/neočekivanih browser zahteva. Auth/HTTP/DB dvojnici. Ostali fixture paneli nisu time kvalifikovani. |
| ZIP celog spisa | PASS_LOCAL, očuvan oracle | Isti exporter/pravila/oracle: 73 JSON kategorije, 95 identiteta, četiri originala. Novi povezani servisni ZIP nije izvršen. |
| Novi ugovori launchera/restore-a | PASS_LOCAL | 87/87 na Python 3.11.15 i 87/87 na 3.13.12, exit 0, bez SKIP/XFAIL. Izvor 2871870e/tree98f9a19d; izvršni ulazi jednaki završnom programu. Logovi PY311-287-FINAL.log i PY313-287-FINAL.log. Postojeće asyncio upozorenje je očuvano. |
| Sintetički backup/restore | PASS_NATIVE ograničen | 33/33 pre i posle, isti invoice ID/broj/replay, očuvani podaci/funkcije/ACL/RLS; owner 1 / foreign 0. Nova baza u istom sopstvenom PG17.9 klasteru, ne host disaster recovery. |
| Puni stvarni servisni ciklus 1 | NOT_RUN | Windows preflight odbija OUTPUT10_STANDARD_UBUNTU_PY311_NONROOT_REQUIRED; lokalni kvalifikovani Ubuntu/GoTrue/PostgREST/Storage/OCR tok nije potvrđen. |
| Puni stvarni servisni ciklus 2 | NOT_RUN | Mora početi tek posle dokazanog cleanup-a prvog, sa drugim PG system_identifier-om. Ne izmišljati dva prolaza iz pure-contract testa. |
| Gmail testni issuer | PASS_LOCAL, prethodni isti ulazi | 17 postojećih PKCE/state/actor/session/expiry/revoke/UNKNOWN testova na 10ca. Nova etapa nije pokretala consent. |
| Pravi Gmail | NOT_RUN / BLOCKED za prihvat | Nema odobrenog izolovanog naloga, tačnog testnog OAuth klijenta/redirect-a i stvarnog granta/readback-a. |
| Runtime Parity | NOT_RUN | Novi production Docker/Python 3.13 i production full suite nisu izvršeni. Python 3.13 helper ima prepostojeći Pillow 12.3.0; nije kandidatov runtime niti bezbednosna sanacija. |
| Security | BLOCKED | Pillow fixed release/audit kapija nije zatvorena; pin 13.0.0 i skener nisu menjani. Validator postojećeg python-jose izuzetka prolazi do 2027-01-09, bez produženja. |
| Migraciona kompatibilnost | BLOCKED bez 179 | CODE_OFF ne obezbeđuje ordinary/recurring pisanje na staroj šemi; nedostajuća 179 daje bezbedni 503. Nema starog neatomarnog fallback-a. |
| Stručni prihvat | NOT_RUN | Nema Bojanove ili računovodstvene potvrde. Lokalni model je imenovani dvojnik. |
| CI / izdanje | NOT_RUN / NO_GO | Nema push-a, CI-ja, merge-a, deploy-a ili aktivacije. |
| Cleanup / trošak | PASS_LOCAL / 0 | Sopstveni novi native PG klasteri ugašeni/uklonjeni, browser server ugašen, privatni dump obrisan; istorijski logovi/WIP ostaju. Nema novih cloud resursa ili plaćenih poziva. |

## Zaokruživanje bez nove računovodstvene politike

Nezavisan fixture `tests/fixtures/output10/rounding_expected.json` nastaje pre izvršenja. Komanda poredi stari Python float algoritam sa sačuvanim NUMERIC iznosima ordinary/proforma, proverava konverziju na istom ID-ju i zadržava postojeći recurring kalkulator. Nije izvršen stari neatomarni writer; njegov izvorni algoritam je proverljiva referenca, ne tvrdnja o produkcionom stanju.

| Odobrena osnova / stopa | Stari ordinary porez/ukupno | Ordinary i proforma sada; konverzija ista | Recurring, očuvan ugovor |
|---|---|---|---|
| 2.000,75 / 20% | 400,15 / 2.400,90 | 400,15 / 2.400,90 | 400,15 / 2.400,90 |
| 0,15 / 10% | 0,01 / 0,16 | **0,02 / 0,17** | 0,01 / 0,16 |
| 0,45 / 10% | 0,04 / 0,49 | **0,05 / 0,50** | 0,04 / 0,49 |
| Stavke 0,05 + 0,10 / 10% | 0,02 / 0,17 | 0,02 / 0,17 | **0,01 / 0,16** |
| 0,15 / 0% | 0,00 / 0,15 | 0,00 / 0,15 | 0,00 / 0,15 |
| 100 + 12,34 / 10% | 11,23 / 123,57 | 11,23 / 123,57 | 11,23 / 123,57 |
| 0,01 / 50% | 0,01 / 0,02 | 0,01 / 0,02 | 0,01 / 0,02 |
| 99.999,99 + 0,01 / 20% | 20.000,00 / 120.000,00 | 20.000,00 / 120.000,00 | 20.000,00 / 120.000,00 |

Prihvat politike za half_015, half_045 i sum_half ostaje **BLOCKED**. Ne tvrdi se da isti poslovni osnov već ima usaglašenu matematiku preko svih writer-a. Nisu menjane tarife/PDV ni način zaokruživanja radi testa. Poseban popust/trošak nije polje ovog invoice ugovora; ništa nije izmišljeno. Odobrena pozitivna stavka od 12,34 je samo postojeća stavka obračuna, ne poreska odluka o refundaciji troška.

Novi dokaz `r/053b75cdc6a14f139e7ac6403e61960c/manifest.json`:

- Stvarni PG17.9 RPC i nezavisno čitanje baze: tačni iznosi, ID i broj; stvarni PDF nezavisno pročitan PyMuPDF-om za svaku varijantu.
- Postojeće ASGI HTTP rute `/billing/report/csv` i `/billing/report/po-klijentu` koriste native SQL adapter i stvarni authenticated PG/RLS sa sintetičkim claims, bez GoTrue-a.
- CSV ima 24 radne stavke vezane za 16 običnih/konvertovanih faktura, iste brojeve/status/neto. Osam entryless recurring faktura nema izmišljene CSV stavke; uključene su u zbirnom bruto izveštaju svih 24 fakture (367.576,41 RSD). Ta razlika je ugovor izveštaja, ne propuštena faktura.
- Tuđi reader vraća prazan CSV i zbirni izveštaj; snapshot pre/posle čitanja je isti.
- Prva nova report proba na 24d5b8ea sačuvana je kao FAIL/42501: observer nije prešao sa NOINHERIT login-a na deklarisanu reader ulogu. Ispravljen je samo LAB observer (SET LOCAL ROLE authenticated i sintetički claims), bez grant-a ili izmene poslovnog koda. Novi dokaz prolazi.
- `rounding-list-report-final/manifest.json` koristi tačno te 24 ID vrednosti i prikazuje iste bruto iznose u nepromenjenom V2. Snimci ordinary-half.png i recurring-half.png stvarno pokazuju 0,17 i 0,16 RSD; pregledani su. Nije potvrda celog finansijskog ekrana ili stvarnog Auth-a.

## Scan → predmet → nacrt: implementirana priprema, izvršenje otvoreno

Početni `SCAN-ORACLE-RED.log` hvata lažno prihvatanje starog preseed-only scenarija. Test je tražio odbijanje, stari verdict ga je prihvatio. Isti ugovor sada zahteva novu stvarnu ingress evidenciju.

`service_fixture.py` više ne upisuje A intake_jobs, A dokumente ili A staging_memory. B nacrt, vault/portal originali, klijent, fee stavke i memorandum jesu izričito imenovani početni sintetički uslovi, ne predstavljaju izlaz skena.

Pripremljeni browser sada:

1. preko običnog V2 prijema šalje poznati dvostrani sken i drugi PDF; eng je eksplicitno izabran jezik;
2. čeka pravi IntakeWorker i pravi extractor/OCR, ispravlja i potvrđuje poznata polja, finalizuje na A;
3. čita original redovnom rutom i proverava izvorni SHA-256; SQL observer proverava job→document→matter vezu i odluku o poljima;
4. ponavlja isti receipt_id (isti pokušaj dostave), proverava isti posao; nova stvarna dostava istih bajtova nije tiho spojena;
5. odbija nevažeći .exe bez novog posla i tuđi pristup novom poslu/originalu;
6. kroz normalni agents/run i canonical staging writer stvara A nacrt rev1, zatim istu sačuvanu rev2/napomenu, bez unapred upisanog A rezultata;
7. nastavlja postojeći Word → Google HTTP dvojnik create/read istog priloga → preview/odobrenje → commit pre izgubljenog odgovora/kill API/replay → PDF/CSV/ZIP originali → ordinary/recurring OFF i negativna prava.

Dvojnici su lokalna klasifikacija/izdvajanje slobodnih entiteta, vektorski indeks i model odgovora, plus Google HTTP provider. OCR/worker, GoTrue, PostgREST, PG/RLS, Storage i Chromium moraju biti stvarni u budućem ciklusu. Model proverava prisutnost poznatog izvora i daje deterministički tekst; nije nezavisna provera modela/prava/iznosa. Iznos spora 18.000,50, sintetički model tekst i fee osnovica 2.000,75 imaju različite svrhe; nisu jedan račun.

Verdict proverava zamrznute ulazne bajtove, trajne identitete, jednu odluku o poljima, tačan nacrt/reviziju i dokumentne reference, stvarni OCR witness i radnika. Ne prihvata samo zapis PASS. Drugi ciklus zahteva dokaz cleanup-a prvog pre pripreme, drugi project i različit PG system_identifier. Ovo su proverene zaštite launchera; stvarni novi ciklusi su **NOT_RUN**.

## Sintetički restore: RED, minimalni recovery i granica

`s/86b71aa138b2494b9c187a88604ff29b/manifest.json` čuva stvarni RED: pg_dump/pg_restore uspevaju, podaci/funkcije/ACL/RLS su očuvani, ali postcondition gmail_claim_index_anchor pada (32/33). PostgreSQL pri restore-u ekvivalentni varchar[]→text[] cast drugačije deparsira; originalni index comment ostaje stari. Sačuvane su obe definicije i isti search_path. To nije OID dijagnoza niti dozvola da se očekivanje prepiše iz nepoznatog stanja.

`restore_anchor.py` prihvata isključivo novostvorenu restore_<UUID> bazu u procesu potvrđenom sopstvenom klasteru, tačan raw SQL177/hash, originalni indeks/predikat i stari pouzdani komentar. Pod lock-om u toj offline bazi ponovo kreira tačan kanonski CREATE UNIQUE INDEX iz 177 i zadržava originalni komentar. Ne menja migraciju 177 ili poslovni kod; ne re-hashuje nepoznat indeks.

`s/8e7a79023ae34981a5e840b95dbff158/manifest.json`: 33/33 pre/posle, ista faktura/iznosi/broj/replay i ACL/RLS, owner 1 / foreign 0; zasebno stvarno izmenjen predikat sa istim komentarom odbijen pre recovery DDL-a. Privatan dump je hashovan i obrisan, novi klaster uklonjen. Izvor2871870e, restore ulazi jednaki završnom programu.

Ovo je **predlog ograničenog LAB oporavka**, ne odobrenje za menjanje produkcionog kataloga, vraćanje servera/Storage-a ili gubitak naknadnog zakonitog rada. Finansijski immutable snapshot/outbox je očuvan; pending hash-chain audit nije proglašen objavljenim.

## Gmail: jedan budući kontrolisan prihvat

Postojeći opt-in `scripts/output10_lab/gmail_oauth.py` je inertna LAB biblioteka, nije automatski registrovan u api.py. Za stvarnu probu prethodno moraju biti potvrđeni:

- jedan izričito odobren sintetički nalog i njegov tačan serverski actor/email; postojeći OAuth klijent i tačan loopback redirect `http://127.0.0.1:<port>/__output10/oauth/callback`, operator i nulti trošak;
- eksplicitna lična saglasnost, bez reuse-a postojećih readonly/CONNECT_ONLY tokena;
- scope `openid email https://www.googleapis.com/auth/gmail.compose`, provereni identitet, purpose-bound grant, state 600 s i PKCE S256, sealed verifier/session/actor/client binding;
- istekao ili opozvan grant prekida rad; reconnect zahteva novu saglasnost. UNKNOWN create bez poznatog ID-ja ostaje za razjašnjenje, bez slepog drugog create-a. Poznat ID dozvoljava samo read-back;
- jedan izabrani sačuvani DOCX i isti SHA-256 u MIME pre predaje i raw draft read-back-u po ID-ju; status neslato i brojač send 0. Tajne/state/code/refresh nisu dokazni artefakti.

[Google compose scope](https://developers.google.com/workspace/gmail/api/auth/scopes) dozvoljava i slanje; Vindexov #10 adapter ima fixed create/read ugovor i ne izlaže send endpoint. Ovo nije tvrdnja da ostatak Vindexa nema postojeći SMTP tok. LAB send rute su zabranjene; grant se ne prosleđuje SMTP-u ili modelu. [Draft create](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.drafts/create) i [read](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.drafts/get) moraju biti nezavisno opaženi tek u posebno odobrenoj probi. Nalog nije povezan niti je consent pokrenut; **LIVE_GMAIL_NOT_RUN**.

## Bezbedan nastavak Pillow i rollout-a

Današnja [zvanična dokumentacija 13.1.0](https://pillow.readthedocs.io/en/latest/releasenotes/13.1.0.html) i dalje kaže unreleased; [vendor advisory](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9) navodi fix 13.1.0. Raniji stvarni PyPI/tag/JSON odgovor 23.12.08:34 UTC ostaje u upstream-final/GATE_A.json; neuspešno novo web otvaranje JSON-a nije novi HTTP404 dokaz. Nije instaliran navodni fix i nije ponavljan unapred neprolazan CI.

Kad zvanični stable fixed paket stvarno postoji:

1. sa UTC vremenom očitati vendor/central GHSA/OSV, PyPI JSON/release, tag i patch inclusion; najmanja podržana nerevokovana stabilna verzija, Requires-Python, Linux cp311/cp313 i konkretni wheel tagovi/hash/provenance;
2. tek tada poseban checkpoint minimalnog pina; čisti disposable 3.11/3.13 i no-cache neprodukcioni Docker kroz postojeći installer; distribution/PIL.__version__/PIL.__file__, native _imaging/_imagingmath, jedan provider, inventar i resolver diff;
3. izolovan upstream divide/modulo regression na stvarnom native modulu, oba očekivana rezultata/normalan izlaz, kontrola starog runtime-a samo u disposable procesu;
4. stvarni OCR/PNG/JPEG/TIFF-masquerade/PDF/embedded raster/rotacija/kanali/confidence/provenance/limiti i sledeći valjan upload, memorandum/logo/DOCX, invoice PDF/CSV/Decimal, MIME/ZIP originalni hash-evi; Python 3.11/3.13 i production Runtime Parity;
5. nepromenjeni validator i `pip_audit --local --strict` na stvarnim instalacijama sa isključivo postojećim odobrenim ID-jevima. Mapirati svaki alias; bez novog ignore-a ili produženja. Security SUCCESS ne znači 0 full nalaza/timeouts;
6. relevantni GATE1 i dva sveža servisna ciklusa na novom runtime-u. Stari lokalni rezultat ili drugi Pillow u browser interpreteru nije zamena.

SQL 174–179 ostaje unapplied predlog. Potrebni su potvrđen target/runtime→DB binding/šema, operator, istorijski finansijski pregled, backup i primenjiv restore. Redosled: drain svih starih writer-a → poznati prefix/preflight/raw manifest → odobrena nedostajuća šema → kompatibilni program →33 postuslova i synthetic smoke/replay → tek zasebna aktivacija. Ne ponavljati primenjenu istoriju. Nepoznati ACL/predikat/owner/history znači STOP pre DDL-a. [179 safe-stop](output10-release/179_RECOVERY.md) ostaje obavezan: bez DELETE-a/backfill-a/drop-guard-a/recikliranja brojeva; povratak starog programa samo sa zaustavljenim izdavanjem. Novi LAB restore dokaz ne daje produkcioni SQL GO.

## Ponovljivo lokalno i pripremljeni CI

Iz korena checkout-a, postojeći Python 3.11 sa psycopg/PG17/PyMuPDF/ReportLab i kratak novi dokazni izlaz van source-a:

```text
python -m pytest -q -p no:cacheprovider tests/test_output10_scan_chain.py tests/test_output10_restore_anchor.py tests/test_output10_service_contract.py tests/test_output10_service_launcher.py
python -m scripts.output10_lab.rounding --output <short-owned-output>/r
python -m scripts.output10_lab.restore --output <short-owned-output>/s
python -m scripts.output10_lab.rounding_browser --manifest <rounding-run>/manifest.json --output <new-browser-output>
git diff --check
```

Browser koristi postojeći Playwright/Chromium interpreter; ne instalira ga. Na ovom Windows računaru nova native PG proba koristi process-local TEMP/TMP u odobrenom kratkom direktorijumu (kao primer iz release paketa rev4). Svaki native poziv pravi sopstvenu UUID podputanju i klaster. Ne usvaja raniju bazu. Nema reseta istorijskih dokaza. Kratka imena r/s izbegavaju već opažene native Windows dužine putanje; stari initdb exit1 bez dijagnostike nije retroaktivno isti uzrok.

Postojeći `.github/workflows/night01-output10.yml` priprema jedan `output10-real-services` posao na standardnom ubuntu-24.04 runneru, isti 45 min limit i contents:read, bez artifact/cache upload-a i bez širenja dozvola. Naslov koraka je osvežen; source guard i granica grane nisu zaobiđeni. Komanda:

```text
python -m scripts.output10_lab.services preflight --head <approved-head> --base <confirmed-base>
python -m scripts.output10_lab.services run --head <approved-head> --base <confirmed-base>
python -m scripts.output10_lab.services cleanup --head <approved-head> --base <confirmed-base>
python -m scripts.output10_lab.services verdict --head <approved-head> --base <confirmed-base>
```

Workflow radi cleanup/verdict i posle pada. Mora proveriti stvarni PR merge ref/SHA/tree/roditelje i poreklo, ne nullable merge_commit_sha hint. Dva nova ciklusa moraju zaista izvršiti sve named assertions; receipt za svaki PG, OCR i ingress i bezbedna dozvoljena evidencija idu u log. Privatni session/grant/config/MIME-control fajlovi se ne objavljuju. Nema upload-a dokaza na novi plaćeni servis.

Za integraciju treba stvarnih **12 poslova na istom checkout-u**: Test Suite3.11/3.13; Production Runtime build/import/boot/OCR, full suite i byte-compile; secret-scan, sast-core/full, semgrep-core/full, dependency-scan; output10-real-services. Grananje nije promenjeno da bi se prihvatio SKIPPED. PR synchronize može pokrenuti svih 12, ne samo ciljani posao. Native40/finance14/schema33 i eksplicitni non-test_* boundary oracle nisu automatski dokazani običnom kolekcijom; pre buduće kvalifikacije izričito vezati njihove potrebne komande i artefakte za isti checkout. Ova etapa nije tvrdnja o njihovom novom CI izvršavanju.

Repo je read-only potvrđen kao public. [GitHub navodi da su standardni hosted runneri za public repo besplatni](https://docs.github.com/en/billing/concepts/product-billing/github-actions); larger runneri i storage imaju zasebne uslove. Pripremljeni posao ne koristi veći runner ili artifact/cache upload. Aktuelni billing/quota i trošak svih drugih poslova nisu ponovo proveravani; pre odobrenog remote koraka ponovo potvrditi sve uslove. Sadašnji stvarni dodatni trošak je 0; remote posao nije pokrenut.

Python network guard ima dva negativna canary-ja i broji svoj process-local Python socket scope. Libpq native saobraćaj nije u tom brojaču; ne izvodi se opšti egress dokaz iz nule. Svi PG targeti su novi i runtime-attested loopback klasteri, ASGI report je in-process, a browser je zaključan na sopstveni localhost uz brojače pokušaja.

## Delta i odluka

- `service_ingress.py`, `service_ingress_contract.py`, `scan_service_expected.json` i `test_output10_scan_chain.py`: novi povezani dokaz svežeg prijema, negativne kontrole i odbijanje starog preseed PASS-a.
- `service_fixture.py`, `service_app.py`, `service_browser.py`, `services.py`, `service_contract.py`, njegov test i `check.py`: vezivanje postojeće putanje i oba ciklusa za stvarni ulaz; originalni branch/identity/role guard-i ostaju.
- `rounding.py`, `rounding_reports.py`, `rounding_browser.py`, `rounding_expected.json`: merenje postojećeg ugovora kroz PG/PDF/report/V2 listu, bez business writer izmene.
- `restore.py`, `restore_anchor.py`, `restore_index_expected.json`, `test_output10_restore_anchor.py`: dokazivo ograničen sintetički backup/restore i odbijanje nepoznatog indeksa.
- Workflow: samo naslov postojećeg koraka. Ostalo su dokumentacija i privatni redigovani dokazi.

Sledeći konkretan tehnički korak kada bude odobren: izvršiti pripremljeni novi scan-to-output posao na postojećem besplatnom Ubuntu LAB-u, na jednom potvrđenom integrisanom checkout-u. To zatvara servisni dokaz, ne rešava samo od sebe Pillow, računovodstvenu odluku ili produkcioni rollout. Ne pokretati novu punu CI seriju samo da se ponovi poznati dependency FAIL.

**NOT_PUSHED / REMOTE_CI_NOT_RUN / NOT_MERGED / NOT_DEPLOYED / NO_ACTIVATION / NO_NEW_COST.** Nema produkcionih poziva/SQL-a/konfiguracije, stvarnih spisa, novih servisa, Google povezivanja/slanja ili plaćenog modela. S12/S13 prethodne granice ostaju; nije otvoren novi sprint. Puni #10, stručni prihvat i produkciona spremnost nisu proglašeni.
