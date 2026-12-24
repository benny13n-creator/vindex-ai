# #10 / PR #135 — tri CI blokade, lokalni oporavak, 23.12.2026.

**Istorijski a78/13dea checkpoint.** Aktuelni NIGHT WAR ROOM02 paket je
[RELEASE_MATRIX_A](RELEASE_MATRIX_A.md):983/983, bootstrap ispravka i nova nezavisna
pypdf bezbednosna blokada. Tekst/logovi ispod ostaju dokaz svojih execution identiteta.

**GO_ZA_ODOBRENJE_JEDNOG_NOVOG_CI; NO_GO_RELEASE.** Novi kandidat nije pushovan.
PR #135 ostaje Draft na odobrenom 10494951. Nema merge-a, deploy-a,
produkcijskog SQL-a, aktivacije, pravog Gmail povezivanja/slanja ili novog troška.

Testirani programski checkpoint: **13dea7e02b9f0cf44f500c7bd1b30c9dcc1baaf0**,
tree **913af6cd23fc5f17f0f7bab8ca9c98e7086ff23c**. Naknadna evidencija je docs-only;
završni review SHA/tree i jednakost programskih fajlova čuvaju se u
CORRECTION-INDEX.json i jedinom PRODUCTION-APPROVAL-PACKAGE.json, revizija 7.
Main ostaje **139d5e22003c68c4dc7c7c23b29dc5b20ec605d0**.

## Sačuvan odobreni CI

Odobreni push 1049495146b5131b12cf7f273ff640508f225f83 izvršen je jednom na
codex/night01-output10-local-20261221. Testirani GitHub merge:
**6d11063201ec92e5da4556af228d335458ca01ee**, tree
**8a67bda2d2386290923c8e46d84f803e27a1341d**, roditelji main 139d5e22 i head
10494951. Svih 11 redovnih poslova ima proverene source bookend-e; servisni posao
ima isti stvarni source.json. Svi su attempt 1. Rezultati se ne prenose na novi SHA.

| Posao | Rezultat | Dokaz |
| --- | --- | --- |
| pytest 3.11 | SUCCESS; 16.236 PASS / 189 SKIP / 2 XFAIL; 13 subtestova | [158759177271](https://github.com/benny13n-creator/vindex-ai/actions/runs/51383514807/job/158759177271) |
| pytest 3.13 | SUCCESS; 16.236 PASS / 189 SKIP / 2 XFAIL; 13 subtestova | [158759178176](https://github.com/benny13n-creator/vindex-ai/actions/runs/51383514807/job/158759178176) |
| Production import/full suite 3.11 | FAIL; 16.347 PASS / 1 FAIL / 87 SKIP / 2 XFAIL; 13 subtestova; OCR preflight 67 PASS | [158759177105](https://github.com/benny13n-creator/vindex-ai/actions/runs/51383514736/job/158759177105) |
| Production build/boot | SUCCESS; zaseban OCR skup 64 PASS | [158759177740](https://github.com/benny13n-creator/vindex-ai/actions/runs/51383514736/job/158759177740) |
| Production byte compile | SUCCESS; istorijski namerno neispravan canary pravilno odbijen | [158759177795](https://github.com/benny13n-creator/vindex-ai/actions/runs/51383514736/job/158759177795) |
| sast-core | SUCCESS u deklarisanom scope-u | [158759176303](https://github.com/benny13n-creator/vindex-ai/actions/runs/51383514901/job/158759176303) |
| sast-full | SUCCESS informativnog posla; 2.069 nalaza, nije nula nalaza | [158759176274](https://github.com/benny13n-creator/vindex-ai/actions/runs/51383514901/job/158759176274) |
| semgrep-core | SUCCESS; 65 pravila / 312 fajlova / 0 prijavljenih nalaza | [158759175741](https://github.com/benny13n-creator/vindex-ai/actions/runs/51383514901/job/158759175741) |
| semgrep-full | SUCCESS informativnog posla; 60 nalaza i dva api.py timeout-a | [158759176184](https://github.com/benny13n-creator/vindex-ai/actions/runs/51383514901/job/158759176184) |
| secret-scan | SUCCESS | [158759176143](https://github.com/benny13n-creator/vindex-ai/actions/runs/51383514901/job/158759176143) |
| dependency-scan | FAIL: Pillow CVE-2026-137940 i pypdf CVE-2026-150312 | [158759176448](https://github.com/benny13n-creator/vindex-ai/actions/runs/51383514901/job/158759176448) |
| output10-real-services | FAIL u c1; c2 NOT_RUN; 0/2 kompletna ciklusa | [158759177264](https://github.com/benny13n-creator/vindex-ai/actions/runs/51383514835/job/158759177264) |

Zbir: **9 SUCCESS / 3 FAIL**, bez preskočenog od ovih 12 poslova.
Četrnaest drugih, granom neprimenljivih workflow-ova nije računato kao PASS.
Standardni suite-ovi su konkretan Bojanov OCR test **preskočili**; production
runtime ga je stvarno izvršio i oborio. Jednaki ukupni zbir ili SUCCESS drugog posla
nisu dokaz za taj čvor.

## 1 — servisni browser postupak

Sačuvani log i snimak: prvi sken je stigao do pregleda, stvarni OCR i pet
POST /entities/.../correct odgovora bili su HTTP 200. Nema uspešnog review/resolve
ni finalize zahteva. Pad je čekanje dugmeta na service_ingress.py:113.
Post-failure DB snapshot potvrđenih entiteta nije sačuvan pre cleanup-a; iz HTTP
200 i slike ne izvodimo tvrdnju da je svaki završni readback potvrđen.

**Odbačena prvobitna hipoteza:** izbor predmeta u V2 nije upis predmet_id u
intake_jobs pri prijemu. Enqueue API nema takvo polje; novi job ostaje bez
predmeta do finalizacije. Test sa veštački unapred vezanim poslom nije reprodukcija
ovog CI incidenta. Privremena lokalna UI/cache izmena je vraćena; završni frontend
i static/sw.js su identični odobrenom kandidatu. Raniji snimci i pokušaji ostaju
sačuvani kao istorija hipoteze, ne dokaz uzroka.

Dva stvarna defekta postupka dokazana su kontrolisanim Chromium barijerama nad
neizmenjenim V2, uz izričite HTTP/Auth/DB/OCR dvojnike:

- stari includes('potvrđeno') prihvata tekst „nije potvrđeno“, uključujući vrednost
  jednaku OCR predlogu; stara provera završava dok je potvrda HTTP odgovora zadržana;
- jednokratni count() vraća 0 pre kontrolisanog odgovora stanja, pa preskače
  naknadno prikazanu ljudsku potvrdu i nikad ne dobija dugme za prikačivanje.

GREEN koristi isti nepovoljni raspored: čeka stvarni odgovor na browser klik,
tačnu sačuvanu vrednost, pozitivan zaseban marker, isti entity_id i trajni GET sa
corrected=true / CONFIRMED ili CORRECTED. Za awaiting_review čeka vidljivu
kontrolu i uspešan odgovor ljudske potvrde, pa tek onda klikne prikačivanje.
Nema direktnog API upisa, preskakanja pregleda ni povećanja timeout-a.

Četiri kanonska browser scenarija dodatno pokrivaju običan prijem/reopen,
odbijen review, već prikačen posao i mobilni viewport. Spoljni pozivi 0.
Nove ingress-progress.json projekcije čuvaju stvarni status, attachment state i
potvrđene entitete bez tokena/session dump-a. Time naredni FAIL neće izgubiti
tačno stanje pre cleanup-a.

Kontrolisana reprodukcija dokazuje mehanizme i njihovu korekciju. Ne rekonstruiše
neopaženi tačan raspored starog CI-ja. Puni novi GoTrue/PostgREST tok ostaje
**NOT_RUN**, pa servisna blokada još nije zatvorena na GitHub-u.

## 2 — Runtime Parity i Bojanov fixture

Stari test čuva t = b.tabele pre prijema. Novi atomski RPC dvojnik pravio je
copy-on-write snapshot, ali ga je objavljivao sa db.tabele = tables.
Sačuvana faktura postoji u aktuelnom db.tabele; stari t pokazuje prethodni katalog.
StopIteration u neizmenjenom testu je reprodukovan na N5 granici istog lanac
fixture-a i normalne POST /billing/faktura rute, bez lažiranja OCR-a ili dodavanja
računa u assertion.

| Jednaki lokalni uslovi, Python 3.11.15 / iste zavisnosti | HTTP | aktuelni katalog | zadržani katalog |
| --- | --- | --- | --- |
| main 139d5e22, isti sintetički test | 200 | 1 isti vraćeni ID | 1 isti ID; PASS |
| kandidat pre korekcije | 200 | 1 isti vraćeni ID | 0; RED |
| novi kandidat | 200 | 1 isti vraćeni ID | 1 isti ID; GREEN |

Minimalna korekcija je samo u tests/billing_atomic_fake.py: pod postojećim
zaključavanjem objavljuje potpuno validiran snapshot u stabilan katalog.
Sva provera i namerni kvarovi ostaju pre commit granice. Produkcioni writer,
API ugovor, SQL, prava, numeracija i iznosi nisu menjani.
Novi testovi proveravaju i explicit-key replay sa istim ID/brojem i neuspešan
upis bez objavljenog delimičnog snapshota.

Main poređenje kvalifikuje samo fixture-view mehanizam; ne odobrava stari
neatomski finansijski writer. Stvarni SQL dokazi ostaju zasebni.

Na stvarnom sopstvenom PG17 izvršeno je **40/40** finansijskih kontrola:
rollback, izgubljena potvrda posle commit-a, prekid/restart, replay, istovremeni
obični/#10 zahtevi, profakture/konverzija, prava/RLS, PDF/izveštaj, audit i
nepostojanje siročadi. Native transport i Auth su imenovani dvojnici.
V2 ordinary/restart proba prolazi; API i PG su ugašeni, sopstveni klaster uklonjen.
Ovo nije GoTrue/PostgREST prihvat.

Ceo test_jedan_predmet_od_prijema_do_azuriranja lokalno je **BLOCKED** bez
Tesseract-a. Nije menjan njegov assertion niti OCR uslov. Mora stvarno proći
u novom Production Runtime Parity poslu, bez SKIP-a.

## 3 — pypdf

Jedina produkciona delta ove korekcije je pin pypdf **6.21.4 → 7.2.0**.
Proveren je [vendor advisory](https://github.com/py-pdf/pypdf/security/advisories/GHSA-vxwm-8m4v-3m2w),
[OSV/CVE](https://osv.dev/vulnerability/CVE-2026-150312),
[zvanično izdanje](https://pypi.org/project/pypdf/7.2.0/) i
[upstream patch](https://github.com/py-pdf/pypdf/commit/9cf6e8bdde4cbbde3f62730c993c6664dae13519).
Vendor/centralna baza imaju razliku u oznaci severity/aliasa; nije menjana audit politika.

Stabilan, nerevokovan py3-none-any wheel; Requires-Python >=3.10.
SHA-256 wheel-a:
5edb9b033dd55cecead9303370e6854c1a3b979669bde1c46024cde0228405b1.
Instalirani _cmap.py odgovara zvaničnom tag-u, SHA-256:
9d0f3dfd42b2294fd1aa7295037b6d6b8bddb9ce45e205ec525a499da6f1e1ee.
Na oba profila potvrđeni su verzija, stvarni import i tačno jedan provider.
Zasebna izdavačeva attestation nije proverena.

Bez velikog DoS ulaza: stari 6.21.4 ima **3 FAIL / 3 PASS** na zamrznutom oracle-u;
stvarni 7.2.0 prolazi svih šest CMap/PDF kontrola. Proveravaju se preuranjena
tokenizacija, ograničen split, validno mapiranje i stvarni sintetički PDF bajtovi.
Nema falsifikovanja metadata ili zamenskog parsera.

Kompletne requirements + dev instalacije prošle su kroz neizmenjeni installer,
uv 0.13.14 i zvanični PyPI. Jedina pip check razlika na oba profila je raniji
pinecone→orjson metadata zahtev; meteorjson verifier potvrđuje postojeću zamenu
i odsustvo upstream orjson-a. Nema novih dependency izuzetaka.

Novi pip-audit 2.10.1 nad SVIM instaliranim paketima, sa istim dvama odobrenim
ignore ID-jevima, ne prijavljuje pypdf. Audit **i dalje ima exit 1**:

- 3.13 profil: Pillow 13.0.0 / CVE-2026-137940;
- 3.11 profil: isti Pillow i nalaz za setuptools 79.0.1 iz lokalnog venv bootstrap-a
  (PYSEC-2026-3447 / GHSA-xmj3-9gf7-h52w), bez skrivanja ili novog ignore-a.

Raniji nalaz za stari pip iz bootstrap-a takođe je sačuvan; samo owned venv pip
poravnat je sa CI bootstrap-om. Aplikacioni installer i zavisnosti osim pypdf-a
ostali su isti. Ovo nije produkcioni Docker audit niti Security PASS.

## Izvršene lokalne kapije i njihovi izvori

Po 980 testova i oba browser paketa ponovo su izvršeni na čistom 13dea7e0.
Native 40/40 je izvršen na d9084778: svi njegovi izvršni moduli, SQL, frontend
i zavisnosti su byte-identični na 13dea7e0. Razlika su samo završni prazni redovi
tri nove testne datoteke (AST jednakost sačuvana) i dokumentacija. Taj native dokaz
prenosi se samo za neizmenjenu finansijsku putanju, bez ponovnog pokretanja LAB-a.

| Kapija | Rezultat | Granica |
| --- | --- | --- |
| Prošireni output10 check, Python 3.11.15 | 980 PASS; 0 SKIP/XFAIL/FAIL; source unchanged | Auth/DB/Storage/analytics dvojnici |
| Isti check, Python 3.13.12 | 980 PASS; 0 SKIP/XFAIL/FAIL; source unchanged | Ista granica; nije production parity |
| Browser barijere | 2 EXPECTED_RED + 2 GREEN; izvor neizmenjen | Stvarni V2/Chromium, lokalni HTTP/Auth/DB/OCR dvojnici |
| Kanonski browser review | 4 PASS; izvor neizmenjen | Desktop/mobile; 0 spoljnih poziva |
| Native finansije | 40/40 PASS i cleanup na d9084778; isti izvršni moduli | Pravi PG17/RLS/API/V2; Auth i SQL transport dvojnici |
| Pravi lokalni OCR / ceo Bojanov OCR čvor | BLOCKED; raniji 10 SKIP nije prihvat | Windows nema kvalifikovan Tesseract |
| Dva kompletna nova servisna ciklusa | NOT_RUN | Potreban postojeći Ubuntu Actions LAB |
| Novi CI | NOT_RUN | Odobrenje za novi tačan SHA nije dato |

Početni pokušaji sa neusaglašenim source potvrđivanjem ostaju FAIL, iako su testovi
prošli. Prihvaćeni su tek sekvencijalni prolazi sa praznim diff-om pre/posle.
Sačuvani su i cache-lock, tokenizer/TLS i pomoćni Git/UTF-8 dijagnostički neuspesi;
nisu pretvoreni u PASS. Nisu menjani TLS provera, mrežna zabrana ili testni kriterijumi.

## Security pregled i očuvana istorija

Preuzeti ZIP-ovi reporta provereni su prema GitHub artifact SHA-256.
Semgrep je ostao na istih 60 nalaza (46 WARNING / 14 ERROR) i dva api.py timeout-a:
dangerous-subprocess-use-tainted-env-args i dangerous-system-call-tainted-env-args.
Nisu proglašeni zatvorenim. api.py je neizmenjen.

Bandit: 1.977 → 2.069; posle normalizacije brojeva linija 95 dodatih LOW i tri
uklonjena nalaza, bez novih HIGH/MEDIUM. Pregledani su assertion-i i lokalni
subprocess/probe u LAB kodu, imenovani sintetički tokeni i TOKEN_URL konstanta,
koja nije kredencijal. Nema novog scanner izuzetka ili izmene severity/scope/timeout-a.
Informativni SUCCESS ostaje odvojen od ovih nalaza.

Svi logovi, source receipts, RED i cleanup su u susednom privatnom direktorijumu
output10-evidence/service-ci-10494951-20261223. Glavni indeksi:
CORRECTION-INDEX.json, CI-VERIFIED.json, ALL-12-JOBS.json,
SECURITY-DELTA.json, PYPDF-QUALIFICATION.json i FINAL-EXECUTION.json.
Prethodni finansijski, restore, GATE1 i istorijski servisni dokazi ostaju netaknuti.

## Ponavljanje i sledeća odluka

Iz korena čistog kandidata, u izolovanom Python profilu bez produkcionog .env:

~~~text
python scripts/install_dependencies.py -r requirements.txt -r requirements-dev.txt
python -m scripts.output10_lab.check --output <owned-outside-source> --tokenizer-cache <existing-cache>
OUTPUT10_EVIDENCE=<owned-output> python tests/output10_ingress_barriers_browser.py
OUTPUT10_EVIDENCE=<other-owned-output> python tests/output10_intake_review_browser.py
python -m scripts.output10_lab.legacy_invoice --output <owned-outside-source> --browser-python <playwright-python>
~~~

Windows traži PYTHONUTF8=1 pre starta interpretera i postojeći PG17.
LAB koristi samo sopstveni svež klaster; ne usmeravati ga na postojeću bazu.

Postojeći night01-output10.yml i runner ostaju neizmenjeni: samo tačan repo i
postojeća review grana, stvarni PR merge ref/SHA/tree i oba roditelja; dva sveža
ciklusa, c1 cleanup pre c2, završni verdict odbija nedostajući ciklus.
Lokalni Docker/odobren Ubuntu servisni host nisu potvrđeni; neuspešan read-only
Docker probe je zaustavljen. Nije napravljen novi servis.

Traži se jedno zasebno odobrenje za push završnog review SHA na postojeću granu
PR #135 i jedan standardni synchronize krug istih **12 poslova**. Pre push-a
ponovo potvrditi main/head, postojeći $0 blok dodatne potrošnje i Render
auto-deploy/previews OFF. Novi pun suite mora izvršiti šest CMap i tri fixture
čvora; ceo Bojanov OCR čvor u produkcionom runtime-u i oba servisna ciklusa moraju
stvarno proći. SKIPPED/cancelled/drugi SHA nisu PASS. Pillow FAIL ostaje blokada,
bez promene skenera ili produžavanja izuzetaka.

ROUNDING_POLICY_PENDING, stvarni Gmail grant/readback, LAWYER_ACCEPTANCE_NOT_RUN
i produkcioni rollout 174–179 ostaju odvojene kapije. Bez potrebne šeme novi
ordinary/recurring writer bezbedno odbija rad sa 503; to nije dozvola za takav
produkcioni rollout. Nema GO_ZA_RELEASE ni punog #10 prihvata.
