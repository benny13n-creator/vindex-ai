> Ovaj paket je istorijska revizija 6, iskorišćena za odobreni 10494951. Aktuelni [CI oporavak](NIGHT01_OUTPUT10_CI_RECOVERY.md) ima 9/12 SUCCESS na tom izvoru i zaseban lokalni korektivni kandidat. Njegovi novi servisni ciklusi i CI nisu izvršeni.

# #10 — final service gate / paket za jedno odobrenje CI-ja

**GO_ZA_CI za novu servisnu kvalifikaciju; NO_GO za izdanje i aktivaciju.** To nije CI_PASS, stvarni servisni PASS ili prihvat računovodstvene politike. Push i udaljeni CI u ovoj etapi nisu odobreni niti izvršeni.

Ulaz:0e72f5946b133ecf51f9b202f08d988bb288695a / tree a8f4d9cefe95e66791f2c67fb70fda7ae29d777f. Main je ponovo read-only potvrđen kao 139d5e22003c68c4dc7c7c23b29dc5b20ec605d0 / tree 11aa3142891ff95bb90ba85a3b22ccc2cf0717d3. PR #135 ostaje Draft na starom head-u b7ff7722 i merge-u c7e2627d. Novi lokalni programski checkpoint b93d2f8310c4370765856818e024167c38ce2e2c / tree 56e30bdb38b7f548803c8db84b09edf3c5016c86 ima novi izvršeni ciljani dokaz. Završni commit dodaje samo eksplicitno imenovanje novog testa u lokalnom gate launcheru i dokumentaciju; tačan push HEAD/tree su u privatnom CI_HANDOFF.json i završnoj predaji, uz blob jednakost izvršnih ulaza.

## Šta je sada popravljeno i zašto

Na stvarnom source-u browser guard je čitao before['drafts'] pre ingress-a, a posle restarta očekivao isti skup. Pošto novi ingress sada zaista pravi A rev2, to bi pogrešno prijavilo mutaciju. Još gore, synthetic trace dokazuje da nestanak celog novog A nacrta tada može proći.

DRAFT-BASELINE-RED.log čuva 3 FAIL/4 PASS: očekivani nepromenjeni novi A je odbijen, nestali A prihvaćen, post-ingress baseline odsutan. To je deterministična proba stvarnog AST guard izraza sa sintetičkim SQL-observer oblicima, **nije izvršen browser/servisni tok**. INPUT-AND-RED.json čuva tadašnji HEAD/tree, prazan tracked patch i hash novog untracked testa.

Minimalna korekcija:
- service_browser.py uzima draft_baseline neposredno posle canonical ingress/rev2, pre WORD_CONTEXT; poredi sa tim stanjem posle finansijskog restarta/replay-a;
- services.py SQL observer daje stabilan ORDER BY id za nacrte, bez oslanjanja na implicitni redosled SQL agregacije;
- novi test odbija promenu A teksta/ID-ja/revizije, nestanak A i promenu B; proverava položaj stvarnog await snapshot-a;
- check.py eksplicitno uključuje isti novi named test. Nema aplikacionog, računovodstvenog, SQL/migracionog, dependency ili frontend/SW patch-a u ovoj etapi.

Na čistom b93d2f83 ista nova proba i relevantni launcher/identity/ingress testovi: **87 PASS na Python 3.11.15, exit 0, 9.93 s; 87 PASS na 3.13.12, exit 0, 10.28 s**, bez SKIP/XFAIL. Prvi pokušaj 66 PASS / 21 ERROR sačuvan je kao PY311-TEMP-ERROR.log: svih 21 setup traceback-a pokazuje PermissionError na istom podrazumevanom pytest TEMP-u. Novi sopstveni basetemp rešava baš tu prepreku; testovi/očekivanja nisu menjani radi nje. Staro asyncio upozorenje ostaje.

Komanda za relevantne čvorove:
```text
python -m pytest -q -p no:cacheprovider --basetemp=<new-owned-temp> tests/test_output10_service_draft_baseline.py tests/test_output10_scan_chain.py tests/test_output10_service_launcher.py tests/test_output10_service_contract.py
```

Raniji finansijski, full-suite, ZIP, rounding/report i restore dokazi nisu ponavljani. Njihovi manifesti/hash-evi i tačni execution SHA ostaju očuvani. Promenjena browser/observer putanja ima novi scoped dokaz; nije preimenovan stari puni PASS u novi.

## Raspoloživo okruženje i trošak

DOCKER.json: ograničen 8 s docker version preko eksplicitnog lokalnog Windows pipe-a i novog praznog config direktorijuma završava timeout-om. Daemon/radno Linux okruženje nije potvrđeno. Nijedan kontejner, baza, volume ili mreža nije pokrenut. Raniji podrazumevani pokušaj prijavio je odbijen pristup config/pipe-u; nije dokaz da Docker nije instaliran. Credential fajlovi nisu čitani. Postojeći preflight dodatno zahteva pravi standardni GitHub-hosted Ubuntu 24.04 / Python 3.11/nonroot i stvarni PR merge izvor; ti uslovi se ne falsifikuju radi lokalnog PASS-a.

Zato novi stvarni ciklusi 1/2 ostaju **NOT_RUN**. Postojeći workflow Night01 output10 je active. Nije dodat novi workflow, servis, runner ili zavisnost.

Read-only Render get_service za potvrđeni workspace tea-d7fvkmn7f7vs73dk4ld0 i servis srv-d7fvttpj2pic7383bc7g:
- vindex-ai, postojeći GitHub repo, branch main;
- autoDeploy=no, autoDeployTrigger=off;
- previews.generation=off i pullRequestPreviewsEnabled=no;
- ništa nije menjano; review-branch push ne naručuje Render deploy/preview.

Repo je public. [Standardni hosted runner za public repo je besplatan](https://docs.github.com/en/billing/concepts/product-billing/github-actions). Ciljani posao ostaje ubuntu-24.04, 45 min, contents:read, bez artifact/cache upload-a. Read-only pregled svih 19 stranica / 1860 artifact metapodataka ovog repoa meri 63.137.646 aktivnih bajtova (~60,21MiB), ne ukupni nalog ili accrued billing. Ne tvrdi se da je samo prva strana dokaz kvote. Ranije vlasnički potvrđen Actions budget $0 ostaje ograničenje; nije menjana naplata. Pre bilo kog kasnije odobrenog push-a ponovo proveriti da budžet/zero-cost uslovi nisu promenjeni; pri nepoznatom ili naplativom izvršavanju STOP, bez povećanja limita. Sadašnji stvarni dodatni trošak 0.

Nema GitHub deploy poziva u pregledanim workflow-ovima. Ova read-only provera Render metapodataka nije production smoke, upit korisničkoj bazi ili nova potvrda LIVE SHA-a.

## Pregled lanca i legitimni početni podaci

| Faza | Stvarni izvor / nova radnja | Uslov koji onemogućava fixture PASS |
|---|---|---|
| Prijem i OCR | V2 stvarni upload zamrznutog dvostranog skena i PDF-a; pravi IntakeWorker/extractor/Tesseract eng | Pre početka u bazi nema A job/document/draft; ulazni SHA/bajtovi, job status i OCR/page witness moraju odgovarati. |
| Polja i predmet | Običan review/confirm/finalize i izbor potvrđenih polja | Jedna trajna field odluka, isti job→document→A i potvrđena sintetička polja; byte-identičan original preko redovne rute. |
| Nacrt | Normalni agents/run → canonical staging writer, zatim PATCH sačuvane rev2 | Nije seed-ovan A. SQL potvrđuje isti novi ID/rev2 i source document reference; named model dvojnik proverava stvarni kontekst. |
| Word | Sačuvani izabrani rev2 + kancelarijski memorandum | Stvarno preuzeti DOCX nezavisno se čita: OOXML, sadržaj/napomena/logo/page-break, bez nesnimljenog teksta. |
| Gmail draft | Stvarno prethodno preuzet Word kao isti attachment | MIME/EML i create/read Google HTTP dvojnika po ID-ju; identični attachment bajtovi/hash; refresh/restart bez drugog create-a. Stvarni Gmail nije tvrdnja. |
| Faktura | Prikaz poznatih početnih N5 fee stavki i eksplicitno V2 odobrenje | Preview mora ostaviti 0 faktura; PG observer vidi commit pre uskraćenog odgovora/kill-a; dva replay-a/restart vraćaju isti ID/broj 2400.90, jedan račun/dve stavke/audit. |
| Ceo spis | Isti A, njegovi stvarni intake originali + dozvoljeni početni vault/portal izvori i prethodni izlazi | Nezavisni ZIP manifest/bajtovi/hash-evi/ID-jevi i četiri originala; Word/EML i faktura odgovaraju nastalim rezultatima. |
| Negativne probe i OFF | Ponovljen receipt, pogrešan format, B/tuđa kancelarija/readonly/no-finance; ordinary/recurring API | Nema novog/tuđeg efekta; original/novi posao odbijeni tuđoj sesiji; OFF ne poziva novi #10 tok. Ordinary i recurring očekuju svoju primenjenu LAB179. |

Memorandum, fee stavke, kancelarija/klijenti, B kontrolni nacrt i vault/portal originali su deklarisani poslovni ulazi. Nisu predstavljeni kao izlaz skena. Faktura nastaje tek iz stvarnog odobrenja tih kanonskih stavki, ne automatski iz iznosa spora/Word teksta. Model odgovora, classifier/free-text entities/vector i Google HTTP su imenovani dvojnici; ne dokazuju stručnu/modelsku/Gmail valjanost. GoTrue/PostgREST/PG17/RLS/Storage/OCR/API/V2 moraju biti stvarni u budućem LAB-u.

Real-service fixture nije73-kategorijski neprazni ZIP oracle. Taj pun lokalni oracle ostaje zaseban očuvani dokaz; ova četiri-originalna proba ne sme ga zameniti ili umanjiti.

## Dva ciklusa, identitet, cleanup i nemogućnost preskoka

Postojeći .github/workflows/night01-output10.yml proverava istu dozvoljenu head granu i repo. services preflight proverava destination/event/head/base repo, public status, tačne grane, PR broj, head/base SHA, stvarni Git merge ref/execution SHA/tree, oba roditelja i Git objekte, čist checkout. Nullable event merge_commit_sha nije dokaz i nije uslov da bude popunjen.

Jedna postojeća komanda `python -m scripts.output10_lab.services run --head <approved-head> --base <confirmed-base>` priprema oba nova ciklusa. Cycle 2 čita potvrđen c1 cleanup i njegov hash pre prepare-a. Verdict zahteva oba stvarna acceptance/ingress receipts sa istim source identitetom, različite project i PG system_identifier, sva named steps PASS i prazan remaining container/network/volume skup. Globalni prune ili usvajanje postojeće baze nisu dozvoljeni.

Workflow koristi cleanup i verdict pod always(), bez continue-on-error/skip/retry koji bi sakrio pad. Private config/session/MIME-control/grant fajlovi se brišu u sopstvenom namespace-u; u log idu isključivo dozvoljene redigovane evidencije/slike. Prvi ciklus i njegov dokaz moraju biti provereni pre drugog. Job timeout/hard runner shutdown nije dokaz cleanup PASS-a; bez stvarnog cleanup receipt-a nema prihvata.

Lokalnih 87 testova uključuje negativne source/checkout/poreklo/drift slučajeve, preseed/foreign/missing-OCR/worker/step, isti cluster, preskočeni ingress, nedostajući acceptance, pogrešan tree, zaostali volume i pogrešan redosled. To potvrđuje fail-closed ugovor, ne stvarno izvršenje c1/c2.

## Tačna CI predaja i mapa 12 poslova

Push mora biti običan fast-forward na **codex/night01-output10-local-20261221**, postojeći **Draft PR #135 → main**. Pre push-a proveriti isti odobreni lokalni HEAD/tree, čist checkout, aktuelni main 139d5e22, remote branch poreklo i trošak/Render OFF uslove. Ako se bilo šta promeni, STOP pre push-a; nema force-push-a ili drugog neodobrenog SHA-a.

Standardni PR synchronize pokreće **svih 12 relevantnih poslova**, ne samo service job. Nije dodat workflow_dispatch bypass ili izolovan job sa izmišljenim GitHub događajem.

| Workflow / posao | Obavezni izvršni sadržaj |
|---|---|
| Test Suite / pytest Python 3.11 | Tačan novi PR merge ref, čist source receipt pre/posle; novi named baseline test zaista izvršen, ne samo collect. |
| Test Suite / pytest Python 3.13 | Isti integrisani source/tree; ne rezultat stare grane. |
| Production Runtime / compile-on-production-python | Stvarni Git checkout i produkcioni Python 3.11, source identity pre/posle. |
| Production Runtime / import-and-test-on-production-python | Isti merge checkout; stvarni production full suite. |
| Production Runtime / production-docker-build | Isti source, Docker build/import/boot/OCR i dependency runtime manifest. |
| Security / secret-scan | Neizmenjen scope i pravila. |
| Security / sast-core | Stvarna blokirajuća provera. |
| Security / sast-full | Izvršen informativni izveštaj i pregled nalaza, ne zero-findings tvrdnja. |
| Security / semgrep-core | Stvarni scan; timeout-i se posebno evidentiraju. |
| Security / semgrep-full | Izvršen izveštaj/pregled novih nalaza i timeout-a. |
| Security / dependency-scan | Neizmenjen installed-runtime audit; Pillow ostaje stvarni blokator. |
| Night01 / output10-real-services | Oba nova realna scan-to-output ciklusa, nezavisni DB/file oracle, source pre/posle i oba cleanup receipt-a. |

Preostali istorijski branch-filter workflow-i nisu automatski obavezni ili PASS. Za izdanje svih 12 mora imati stvarne važeće rezultate na istom checkout-u; SKIPPED/cancelled/neutral/drugi SHA nije prihvat. Za cilj ovog novog kruga service job može dati dokaz čak i ako nepromenjeni dependency-scan ponovo prijavi Pillow; takav ukupan CI ostaje **NO_GO_RELEASE**, bez gašenja skenera ili ignorisanja CVE-a. To mora biti jasno u jednom odobrenju, umesto obećanja da ciljani push neće pokrenuti ostale poslove.

Tačan merge SHA/tree unapred nije izmišljen: posle odobrenog push-a mora se pročitati stvarni GitHub refs/pull/135/merge i roditelji [aktuelni base, tačan odobreni head]. Sadašnji c7e2627d pripada starom b7ff7722, ne ovom kandidatu.

## Otvorene zasebne odluke

- **ROUNDING_POLICY_PENDING**: [kanonski predlog i exact poređenje](NIGHT01_OUTPUT10_ROUNDING_PROPOSAL.md). Nema promene poslovne politike ili starih faktura bez stručne potvrde.
- **PILLOW_SECURITY_BLOCKED**: objavljena podržana fixed verzija + stvarni novi installed audit/kompatibilnost/Runtime Parity; nema forka/pre-release/ignore-a. Servisni cilj nije release bypass.
- **GMAIL_REAL_ACCEPTANCE NOT_RUN**: jedan izričito odobren sintetički nalog, postojeći OAuth klijent i tačan loopback redirect, state/PKCE/identity/expiry/revoke/reconnect, compose+openid+email, stvarni create/read po ID-ju i isti DOCX hash. Compose može dozvoliti send; #10 adapter ostaje samo create/read. Ne povezivati nalog bez posebnog naloga.
- **LAWYER_ACCEPTANCE NOT_RUN**: stvarna lična proba/stručni pregled, odvojeno od model dvojnika.
- **PRODUCTION_ROLLOUT BLOCKED**: SQL 174–179 samo LAB/predlog. Potvrditi target/binding/poznati prefix/history/operator/backup/restore; drain starih writer-a → samo odobrene neprimenjene migracije po manifestu → kompatibilan program → 33 postuslova/replay → zasebna aktivacija. CODE_OFF bez 179 ostavlja ordinary/recurring 503. Safe-stop/forward-fix, bez DELETE-a/drop guard-a/reupotrebe broja/backfill-a. Raniji ograničeni restore u novoj bazi istog klastera nije produkcioni restore prihvat.

## Jedno buduće odobrenje

Vlasniku se predaje jedan tačan HEAD/tree iz CI_HANDOFF.json. Predlog teksta odobrenja:

> Odobravam push tačnog kandidata navedenog u CI_HANDOFF.json na postojeću output10 granu/PR #135 i jedan standardni besplatni PR CI krug sa 12 navedenih poslova, uključujući dva nova servisna ciklusa. Prihvatam da Pillow FAILURE ostaje blokada izdavanja. Pre push-a potvrdi isti main, HEAD/tree i nulti dodatni trošak; ako uslov nije potvrđen, stani. Bez force-push-a, merge-a, deploy-a, produkcionog SQL-a, stvarnog Gmail-a ili aktivacije.

To je pripremljen tekst, **nije već dato odobrenje**. Najkraći sledeći korak je ova jedna odluka o konkretnom kandidatu, ne ponavljanje nepromenjene finansijske sanacije.

**GO_ZA_CI / REMOTE_CI_NOT_RUN / NOT_PUSHED / NOT_MERGED / NOT_DEPLOYED / NO_ACTIVATION / NO_NEW_COST. NO_GO_RELEASE.** Dokazi: privatni final-service-gate-20261223/{INPUT-AND-RED.json,DOCKER.json,METADATA.json,ROUNDING-TRACE-311.json,ROUNDING-TRACE-313.json,PY311-GREEN.log,PY313-GREEN.log,CI_HANDOFF.json}. Jedini PRODUCTION-APPROVAL-PACKAGE.json dobija reviziju 6 uz očuvan hash i reviziju 5.
