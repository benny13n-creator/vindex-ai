# #10 — ažuriran paket za odobrenje puštanja u rad

Paket **OUTPUT10-ACTIVATION-REVIEW-20261222**, revizija 2, 22.12.2026.
**NO_GO za produkcione promene i aktivaciju.** Implementirani su stvarni
Gmail create/read transport i serverski opseg jednog testnog korisnika.
Obavezna puna lokalna kapija i dalje ima jedan finansijski FAIL; Pillow
sanacija i stvarni Gmail grant/servisni prihvat nisu potvrđeni. Ovo je jedan
paket za pregled, bez odobrenja produkcionog SQL-a ili budućeg nepoznatog SHA-a.
Revizija 1 ostaje u Git istoriji i privatnom chain-of-custody otisku.

## 1. Kandidat i trenutno stanje

| Stavka | Dokaz | Granica |
|---|---|---|
| Ulaz ove implementacije | `29732d1627bd8db1ab6e3a8e78bbb939f96b0b23`, tree `7a55da17cb2082305cea533073ff4b94c4cd566c` | Prethodni paket i raniji dokazi su očuvani. |
| Zamrznut lokalni program | `e0d630c9b0040808aa097f1a331516be00428aab`, tree `d046bd7d0a9f31e8bbb20d1a4ae10200c534fa89` | Čist source pre i posle proba; nije release-qualified. Naknadna evidencija je docs-only. |
| main / Render LIVE | `139d5e22003c68c4dc7c7c23b29dc5b20ec605d0` | Sveže GitHub/Render metadata čitanje 21:35–21:36 UTC; bez produkcionih poslovnih upita. Novi kod nije LIVE. |
| [PR #135](https://github.com/benny13n-creator/vindex-ai/pull/135) | Draft, head `b7ff772253c79ec0154f2c73c82111605404b1fc`; base isti main; merge `c7e2627df99b8146ae74e3984becea57c2e52d70` / tree `2a0d49ba50018d516578e81d7b07d7c4a35584fc` | Lokalni novi kod nije pushovan. Starih 11/12 nije njegov CI. |
| Ciljni servis | Postojeći vindex-ai / My Workspace, Starter, jedna Docker instanca, main, auto-deploy OFF i previews OFF | Bez novih resursa, promene plana, regiona, tajni ili start komande. |
| Baza / oporavak | Postojeći VindexAI projekat inventarisan; runtime→project binding, stvarna šema, postojeći restore/Storage zaštita i kapacitet UNKNOWN | Ime projekta i prethodni zdrav deploy nisu potvrda bezbednog DDL-a ili rollback-a. |

Privatni ID-jevi servisa/projekta/deployment-a i potvrde su samo u jednom
sestrinskom `output10-evidence/PRODUCTION-APPROVAL-PACKAGE.json`.
Nema čitanja tokena, env vrednosti, DSN-a ili poslovnih redova u produkciji.
Odsustvo GitHub branch protection/ruleset-a ne ukida obaveznih 12 poslova.

## 2. Šta je sada implementirano i dokazano

| Izlaz / kontrola | Izmena i rezultat na zamrznutom programu | Preostala granica |
|---|---|---|
| DOCX i sačuvani EML | Postojeći izbor revizije i memoranduma ostaje; novi Gmail put koristi iste sačuvane EML/DOCX bajtove | Novi real-service / stručni i vizuelni prihvat nije ovim izvršen. |
| Pravi Gmail HTTP adapter | Samo zvanični token refresh + OpenID userinfo + drafts create/raw-read; bounded HTTPX, TLS, bez redirect-a/proxy env-a/retry-a; provera naloga i tačnog scope-a | Transport je implementiran. Stvarni Google nije pozvan; LIVE_GMAIL_NOT_RUN. |
| Trajni ishod nacrta | Kanonski append-only audit: attempt → poznat provider ID → potvrđen MIME; SQL177 unique claim; UNKNOWN ne pravi novi nacrt, poznati ID dozvoljava samo read | Dve nezavisne PG sesije/jedan claim PASS. Puni novi GoTrue/PostgREST tok još NOT_RUN. |
| Jedan testni korisnik | Flag i jedan kanonski Auth UUID; nedostajući/neispravan UUID zatvara režim; dodatno postojeća prava predmeta/kancelarije/finansija | Stvarni testni UUID nije tražen niti upisan. Operater ga unosi privatno tek po odobrenju. Nije globalna aktivacija. |
| V2 preview i odluka | Tačan primalac/naslov/telo/prilog, eksplicitno pravljenje, refresh/replay, UNKNOWN i pending→read; desktop/mobile; SW v193 | 3/3 stvarna Chromium/loopback scenarija PASS uz imenovane Auth/DB/Storage/Google dvojnike. |
| Finansije #10 | 14/14 PG17.9 faza PASS: ranijih 12 + OFF safe-stop i normalan običan writer; 2400.90 RSD ostaje isti #10 ID/broj; zasebni ordinary 1200.50 RSD/nacrt | Sintetički Auth i SQL transport; normalan ordinary prolaz **ne pokriva** njegov gubitak INSERT potvrde. |
| Cela deklarisana arhiva | Whole-case oracle stvarno izvršen: 62 početne kategorije = 61 reader + legacy guard, 6 parent/entity putanja, 73 JSON kategorije, 95 identiteta, 4 originala; klasifikacija nije slablјena | To je lokalni oracle sa dvojnicima. Puna GATE1 nije PASS zbog zasebnog obaveznog finansijskog čvora. |
| Šema / metadata | 15/15 SQL177/178 kontrola i pun kanonski schema rehearsal / 20 od 20 postuslova PASS; cleanup PASS | Samo novi sopstveni lokalni PG17.9. Nije produkcijski, GoTrue/PostgREST/Storage ili backup dokaz. |

**Puna lokalna kapija: 771 PASS / 1 FAIL / 0 SKIP/XFAIL, exit 1, 25 upozorenja.**
Tačan FAIL: `tests/output10_invoice_boundary_probe.py::test_invoice_lost_insert_ack_requires_atomic_recovery`.
Pod kontrolisanim gubitkom INSERT potvrde obična ruta ostavlja 1 fakturu i
0 povezanih stavki. Isti neizmenjeni assertion i dalje obara kapiju.
Statičko poređenje potvrđuje jednak legacy core na main-u i kandidatu; to
nije samostalno dokaz produkcionog incidenta. Ranije je globalni #10 dispatch
zaustavljao zahtev pre upisa i davao lažno umirujući 0/0. Sada običan zahtev
opet ide svojim postojećim putem. Ne uklanjamo probu, ne vraćamo globalni
dispatch i ne proglašavamo taj oporavak završenim. Sanacija zahteva usku
transakcionu/oporavnu korekciju kanonskog ordinary writer-a sa zasebnim dokazom.

Prethodni puni rezultat 768 PASS / 4 FAIL i tri canary-fixture ispravke su
sačuvani. Pozitivan Y izvoz i 404 za tuđi predmet sada se proveravaju sa
izričito primljenim sintetičkim aktorom; nisu zamenjeni prihvatanjem tuđeg ZIP-a.
Detalji i komande: [implementacija](NIGHT01_OUTPUT10_GMAIL_IMPLEMENTATION.md).
Privatni zbir: `gmail-adapter-20261222/FROZEN_EVIDENCE_SUMMARY.json`.

## 3. Sve preostale blokade, vlasnik i potreban dokaz

| Blokada | Tačno šta nedostaje | Vlasnik |
|---|---|---|
| **LEGACY_INVOICE_UNKNOWN_INSERT_OUTCOME — FAIL** | Kanonski writer mora razrešiti izgubljenu potvrdu bez siročeta/drugog broja; neizmenjena obavezna proba mora proći, uz stvarni PG/process dokaz | Codex, lokalna uska korekcija i pregled, bez promena obračuna |
| **BLOCKED_UPSTREAM_FIXED_RELEASE_UNAVAILABLE** | 21:21 UTC: zvanični Pillow latest 13.0.0, 13.1.0 JSON/tag/release nisu objavljeni, notes unreleased; potreban stvarno zakrpljen zvaničan paket i nepromenjen strict audit | Upstream + Codex kvalifikacija; nema novog ignore-a ili lažnog version bump-a |
| **COMPOSE_GRANT_ISSUANCE_NOT_AVAILABLE** | Novi transport troši namenski zapečaćen grant. Postojeći CONNECT_ONLY callback izdaje drugi payload/scope i ne može ga obezbediti. Nije pronađen/izvršen odobren podržan issuer za ovaj grant | Codex: podržani issuance/provisioning tok pre aktivacije; Benjamin: lična Google prijava/2FA/compose saglasnost |
| **LIVE_GMAIL_NOT_RUN** | Jedan odobren izolovan nalog, potvrđen Google sub/email/owner i besplatna dozvoljena konfiguracija; create→nezavisan raw read→isti prilog, 0 send | Benjamin i operator, zatim Codex odobrena proba |
| **NEW_REAL_SERVICES_AND_CI_NOT_RUN** | Dva nova čista stvarna servisna ciklusa i svih 12 poslova na istom stvarnom PR merge ref/tree/roditeljima; pregled security nalaza i delte | Codex, nakon posebnog odobrenja udaljenog CI-ja i uslova bez naplate |
| **TARGET_SCHEMA_AND_178_PROFILE_UNKNOWN** | Privatni runtime→project binding; dozvoljen metadata-only preflight; poznat primenjeni prefiks, owner/RLS/ACL/config/index/trigger; stvarne ordinary kolone | Operator, predložen Benjamin Nađ; ne bira bazu po sličnom imenu |
| **BACKUP_STORAGE_DRAIN_RECOVERY_UNKNOWN** | Postojeći upotrebljiv restore point + odvojena zaštita Storage originala; zaustavljeni svi finansijski writer-i pre SQL174; rollback artefakt i kompatibilnost potvrđeni | Ovlašćeni operator; maintenance javne rute ne dokazuje drain |
| **QUOTA_ZERO_COST_UNKNOWN_FOR_ACTIVATION** | Slobodan postojeći DB/Storage/egress kapacitet/hard cap, važeći Actions $0 uslovi i dozvoljena besplatna Google putanja | Benjamin/operator direktno u odgovarajućim konzolama; bez kupovine ili promene limita |
| **CANARY_DATA_AND_LAWYER_ACCEPTANCE_NOT_RUN** | Potvrđen postojeći sintetički predmet, nacrt/revizija, memorandum, originali, fizičko lice/RSD i finansijska prava; odobren trajni sintetički broj fakture; stručni/poslovni i DOCX vizuelni prihvat | Benjamin/advokat; bez stvarnih spisa i bez izmišljanja Bojanovog prihvata |

`gmail.compose` omogućava i slanje. No-send je kontrola Vindex adaptera,
ne obećanje Google OAuth scope-a. CONNECT_ONLY/gmail.readonly ostaje neizmenjen.
Ovaj kod ne implementira compose OAuth onboarding niti proizvodni token
issuer. Sintetički fixture, OAuth Playground, ručna razmena koda ili token
drugog konektora nisu put za aktivaciju. Ne tražiti tokene u chatu.
Ako postojeće odobreno izdavanje ne postoji, prvo ga bezbedno implementirati
i kvalifikovati; ne ostaviti „samo env“ kao prividno rešenje.

## 4. Tačan predloženi produkcioni paket — još bez primene

### SQL, samo potvrđen nedostajući prefiks

Raw izvor je Git blob na zamrznutom programu, ne PowerShell tekst niti
neprovereni CRLF. [Mašinski manifest](output10-release/sql-manifest.json)
sadrži blob ID, bajtove, hash i prosrc MD5 po svakom prefiksu.

| Red | Datoteka | Bajtovi | SHA-256 |
|---|---|---:|---|
| 174 | `174_matter_invoice_atomic.sql` | 14258 | `0ea273d504b0f52c17e116b57bb7133f4cda617fd9ab9dc05ad8557e0fd277ed` |
| 175 | `175_output10_test_draft_claim.sql` | 1733 | `0269f4d1789e84c508a7c39219b07b113875bc3e0af8596408208b8a66c62ea7` |
| 176 | `176_output10_case_relation_closure.sql` | 7532 | `e7fdd5fb693e459bc0d0837ef21730925ce3dac864df1484525789312d31e74b` |
| 177 | `177_output10_gmail_draft_claim.sql` | 2266 | `a709f141bae4d3f3f93a2b6e7350072ed19b71fc342f77c9ee17ed80efd3e31b` |
| 178 | `178_output10_legacy_invoice_fields.sql` | 1004 | `84b4965a251ed3113251031e0ba31f805f040f526331f879608220f9df274287` |

174–176 su neizmenjeni. 177 dodaje unique audit claim i backend-only invoker
readiness RPC; nema token kolona ili novog writer-a. 178 verzioniše dve već
korišćene ordinary API kolone: nullable boolean `is_proforma` i date
`datum_dospeca`, bez default-a/backfill-a. Ne zaključuje istorijsku proformu
ili datum; ne sanira ordinary lost-ack FAIL. Ako produkcija već ima drugi
tip/default/NOT NULL/generated/identity, **STOP**, bez skidanja ograničenja
ili prepravljanja nepoznatog profila radi LAB-a.

Svaki fajl je zaseban BEGIN/COMMIT, lock 5 s / statement 60 s.
174 trigger-i utiču i na ordinary invoice INSERT / povezivanje stavki dok
je UI OFF. 175 je predecessor za 176 i ne preskače se. Nema startup migracija,
seed-a, novih login uloga, DROP/DOWN/RLS bypass-a ili ponavljanja SQL1–173.
Stanje produkcije nije očitano. Ako objekti već postoje, potvrditi prefiks;
ne izvršavati paket naslepo. Nova korekcija ordinary writer-a može promeniti
ovaj manifest; tada ponovo pregledati stvarne bajtove pre odobrenja.

[Metadata preflight](output10-release/metadata_preflight.sql) i
[postconditions](output10-release/postconditions.sql) su predložena ograničena
READ ONLY čitanja, sa istim 5/60 s limitima. Popisuju samo relevantne definicije,
kolone/vlasnike/RLS/efektivni ACL/grantor/grantoption, 7 funkcija, indekse i
triggere, bez poslovnih redova. Svih **20** postuslova mora biti true, uz
jednakost kompletnog odobrenog kataloškog profila. Sam zbir true nije dokaz
iste šeme. Oba upita sada prolaze u punom sopstvenom kanonskom PG LAB-u.
Nisu izvršena u produkciji.

### Minimalna konfiguracija i privatne reference

| Promena, tek po odobrenju | Vrednost i granica |
|---|---|
| `VINDEX_MATTER_OUTPUTS_ENABLED` | `1` samo uz tačan jedan testni Auth UID; safe-stop `0`; default OFF |
| `VINDEX_MATTER_OUTPUTS_TEST_USER_ID` | Jedan privatni kanonski UUID odobrenog testnog naloga; bez liste/wildcard-a/email/admin fallback-a. Ne upisuje se u javni repo. |
| `VINDEX_MATTER_GMAIL_DRAFTS_ENABLED` | `1` tek posle legitimnog granta i Gmail kapije; zaseban safe-stop `0`; default OFF |
| `VINDEX_MATTER_GMAIL_GRANT_JSON` | Namenski serverski JSON: version, owner_id, grant_id, revision, account_email, account_sub, expires_at, credential_envelope. Unos samo podržanim odobrenim issuer-om u privatnu konfiguraciju, nikad ručni fixture. |
| Postojeće key/client reference | `VINDEX_MAILBOX_TOKEN_KEYS_JSON`, `VINDEX_MAILBOX_TOKEN_ACTIVE_KEY_ID`, `VINDEX_MAILBOX_GMAIL_CLIENT_ID`, `VINDEX_MAILBOX_GMAIL_CLIENT_SECRET`; potvrditi postojeće odobrene reference bez ispisa/rotacije ili novih prava. Nedostajuća referenca zaustavlja uključivanje. |
| Omotač | Postojeći TokenCipher/AAD vezuje owner/grant/gmail/credentials; payload dodatno purpose `matter_gmail_draft_v1`, client i Google sub/email. Star CONNECT_ONLY payload se odbija. Tokeni/secret/envelope ne ulaze u browser ili audit. |
| Izmena/istek granta | Pre svake predaje ponovna provera; promenjena referenca/revizija ili istek zaustavlja tok. Neočekivana refresh rotacija traži podržan oporavak, ne tiho prepisivanje. Opoziv/config change primeniti kontrolisano, bez slepog create-a. |
| Ostalo | Sva Beni/Office/mailbox/poll/voice/avatar/autonomija podešavanja ostaju ista. R13/LAB mode i Google HTTP double nikad u produkciju. Nema novog workera, projekta, servisa ili plana. |

Ograničenje važi za jednog testnog korisnika i njegove inače dozvoljene
predmete; ne daje pravo na tuđe spise i ne odlučuje automatski da je sadržaj
sintetički. Stvarni UUID/email/sub još nisu očitani ili konfigurisani.
Scope obnove mora biti tačno compose + openid + email; Google identitet
mora biti verified i jednak grantu. Nema send/list/history/messages endpointa.
EML export je zaseban lokalni izlaz, ne stvaranje Gmail nacrta.

## 5. Redosled i prekid

1. Lokalno zatvoriti obavezni ordinary lost-ack FAIL i podržano izdavanje
   compose granta; kvalifikovati dostupnu Pillow sanaciju bez novih izuzetaka.
   Zamrznuti novi konačni source/dependency/SQL manifest. Ovaj lokalni kandidat
   nije unapred odobren release SHA.
2. Po odobrenju besplatnog udaljenog rada: svih **12** poslova na istom stvarnom
   PR merge ref-u i potvrđenim head/base roditeljima/tree-u, uključujući dva
   nova čista GoTrue/PostgREST/PG17/RLS/Storage/API/V2 ciklusa. Postojeći posao
   sada koristi novi produkcioni transport sa jasno imenovanim lokalnim Google
   HTTP dvojnikom, zahteva 1 attempt/created/result i replay posle API restarta.
   Stari LAB adapter ne može da zadovolji taj verdict. Nikad pravi Google u CI-ju.
3. Vlasnik/operator u konzolama potvrđuje runtime→project binding, operatora,
   tačan schema prefix, quota/hard cost cap, DB restore + Storage originale i
   writer drain. Nedostajuće privatne vrednosti uneti direktno u konzolu i
   vratiti samo potvrdu spremnosti, bez tokena/ključeva/DSN-a u razgovoru.
4. Tek zasebno odobren tačan paket može regularno na main i postojeći servis.
   CODE_OFF izdanje ide bez SQL-a ili Gmail flagova; aktivacija je posebna
   operativna odluka. Za aktivaciju prvo održavanje i potvrđen drain svih
   finansijskih writer-a, zatim samo utvrđen nedostajući SQL174→175→176→177→178,
   metadata readback posle svakog COMMIT-a. Izgubljen DDL odgovor najpre
   razrešiti iz nezavisne sesije; ne ponavljati paket naslepo.
5. Sačuvati samo odobrenu env deltu uz `deploy:false, replace:false`, pa jedan
   kontrolisan deploy tačnog pregledanog merge SHA-a. Auto-deploy/previews ne
   menjati. Za svaku promenu proveriti aktuelni main/hash/drift i odobrenja.
6. Render LIVE/isti SHA, /health, /api/version, /app/cache i osnovne read-only
   rute; tek zatim odobren sintetički canary iz redovne sesije. Pravi Gmail
   create/read zahteva ličnu saglasnost i jedan izolovan nalog; nema slanja.
   SQL174 pravi `izdata`, troši trajan broj i audit: taj konkretan sintetički
   efekat mora biti izričito odobren, bez brisanja testa/reupotrebe broja.
   Crash/replay se dokazuje u LAB-u, ne rušenjem produkcije.

Potrebnih 12 poslova: pytest 3.11/3.13; production build/import/boot;
production full suite + 67 OCR; byte-compile; sast-core/full;
semgrep-core/full; secret-scan; dependency-scan; output10-real-services.
Postojeći source/branch/repo guard ostaje; SKIPPED nije PASS. Security SUCCESS
nije nula nalaza: istorijski Semgrep60/Bandit1977 i dva api.py timeout-a ostaju
granice dok nisu razjašnjeni. Pojedinačna mapa 3 ignorisana audit aliasa je
otvorena; python-jose izuzetak do 09.01.2027 nije produžen.
Fokusirani lokalni Bandit1.9.4 pregled tri Gmail/routing fajla daje exit1 zbog
jednog LOW B105 za javni OAuth token URL, bez HIGH/MEDIUM severity nalaza,
grešaka ili preskoka. To je pregledana ne-tajna, bez ignore-a ili izmene
threshold-a, ne puni SAST/CI PASS. Nova CI instalacija
mora koristiti stvarni pinned runtime; dodatnih 163 PASS na postojećem lokalnom
3.13/Pillow12.3.0 nisu njegova zamena ili CVE sanacija.

### Oporavak i trošak

Podrazumevani safe-stop je oba nova flag-a na `0`, sprečeni novi zahtevi i
očuvan novi kvalifikovani kod/zapisi. Lokalna PG proba čuva isti #10 izdat
ID/broj pri OFF. UNKNOWN bez poznatog Gmail ID-ja se ne ponavlja; poznati ID
može samo na izričit read. Ne brisati fakturu, audit, izvor ili Gmail nacrt.
Prethodni zdrav Render artefakt i njegov rollback eligibility/kompatibilnost
sa SQL174–178 i novim podacima nisu potvrđeni. Render rollback ne vraća šemu,
Google saglasnost ili spoljne efekte. DB backup ne sadrži Storage bajtove.
Bez DROP/DOWN, generičkog db push-a, reset-a ili automatskog restore-a preko
novijih podataka. Ako se potvrđeni prefiks ili integritet ne mogu utvrditi,
ostati OFF i predati konkretan podatke-čuvajući oporavak operatoru.

Lokalna priprema: **0 dodatnog troška**, 0 novih cloud resursa i 0 stvarnih
Google/model/send poziva; cleanup svih sopstvenih PG/API/browser temp resursa
PASS. Nulta dodatna potrošnja buduće aktivacije je preduslov, još UNKNOWN,
ne obećanje na osnovu postojećeg plana. Bez plaćene Google verifikacije,
promene billing limita, novih tajni/prava ili infrastrukture na svoju ruku.

**NOT_MERGED / NOT_DEPLOYED / NO_ACTIVATION / REMOTE_CI_NOT_RUN.**
LIVE_GMAIL_NOT_RUN i LAWYER_ACCEPTANCE_NOT_RUN ostaju odvojeni. Bez promene
produkcije, produkcionog SQL-a, stvarnih spisa ili spoljnog slanja.
