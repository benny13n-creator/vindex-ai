# Night01 #9 — Obaveze i lično vreme podsetnika

Lokalni kandidat na `codex/night01-obligations-local-20261221`, iz
`fc980a7c549d27eaee4861fe34f6b330f6094373` (sačuvana D2 priprema), nad main-om
`9a79394e94a0d9bdb61b8d5c578ae05d4dbe5b7c`. Završni commit/tree i otisci
izvršenih fajlova nalaze se u privatnom `evidence/OBLIGATIONS-LOCAL-PACKAGE.json`.
Main je ponovo očitan read-only pre predaje; nije promenjen.

## Ugovor i najmanji write-set

Postojeći ekran **Danas → Obaveze** prikazuje potvrđene rokove i zakazana
ročišta jednom, po datumu: narednih 30 dana i prethodnih 90 dana. Predlozi koji
čekaju odluku ostaju u svom postojećem odeljku. Postojeća Radna lista (zadaci,
Case Actions i pregledi) zadržava svoj kanonski izvor; nije uveden drugi pisac
tih poslova. Ovo nije tvrdnja da svaki tip zadatka ima novi podsetnik.

`GET /api/obaveze` ponovo proverava vlasnika obaveze i predmeta, tombstone,
status, postojeću potvrdu roka i aktuelnost izvora. Nepotpun, odsečen ili
nedostupan obavezan readback daje 503, a ne prazan uspeh. Granica je postojeći
`MAX_SUPPORTED_ROWS=500`; veći snapshot ili istorija zahteva razrešenje, ne
prećutno odsecanje. Obavezne postojeće odluke nisu izmenjene.

`POST /api/obaveze/{rok|rociste}/{id}/podsetnik` prima korisnikov datum/vreme
u **Europe/Belgrade**, otisak prikazane kanonske revizije i prethodni ID izbora.
Prazno vreme znači uklanjanje podsetnika, ne završetak obaveze. Prošlo vreme,
nepostojeće ili dvosmisleno vreme pri pomeranju sata daje 422. Vreme nije
unapred izabrano umesto advokata.

Jedini novi trajni efekat je append-only `audit_immutable` akcija
`obaveza_podsetnik_izabran`, vezana za korisnika i `kind:id`, sa revizijom,
UTC vremenom i vremenskom zonom. Koristi se postojeći audit writer i šema;
nema nove migracije, queue-a, pravnog odobrenja, izračunavanja roka ili
promene ročišta. Odgovor se potvrđuje ponovnim čitanjem, uključujući gubitak
potvrde uspešnog upisa. Isti izbor je replay; stale prethodni ID daje 409.
Važeći prikaz čita poslednju odluku u sekvenci. Ovo ne obećava atomsku CAS
transakciju za dve različite istovremene korisničke odluke; izgubljen odgovor
ili drugi poslednji izbor zahteva readback, ne tvrdnju o uspehu.

Promena kanonskog reda, potvrde ili dostupnog dokumenta invalidira raniji
izbor (`SOURCE_CHANGED`). Odloženo/otkazano/održano ročište ne ulazi u aktivni
spisak. Novo zakazano ročište ima zaseban ID i nema nasleđeno vreme; raniji
izbor i ljudske odluke ostaju sačuvani. Promena tokom upisa ne objavljuje
lažni aktivni podsetnik. Nema novog paralelnog writer-a za pomeranje ročišta.

Podsetnik je **u aplikaciji**: `UNSET`, `SCHEDULED`, `DUE`, `CANCELLED` ili
`SOURCE_CHANGED`. Otvoren pogled ponovo čita bazu kada nastupi izabrano vreme;
ponovno otvaranje/refresh računa stanje iz sačuvanog izbora. Nema push/email/
SMS/voice slanja, rada iza zatvorenog browsera, oznake „dostavljeno“ niti
obećanja fizičke dostave. Takva aktivacija ostaje zasebno kvalifikovana.

Koristi se postojeća default-OFF kapija
`VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED`; nije uključena, nema novog flag-a.
OFF GET vraća samo `enabled:false` pre DB pristupa, OFF POST je 404 bez upisa;
V2 tada zadržava dosadašnji prikaz. Novi frontend podiže SW cache 183 → 184.

## Izvršene lokalne provere

| Provera | Ishod i stvarna granica |
|---|---|
| Početni RED | Nova ruta na neizmenjenoj osnovici vraća 404 (`obligations-RED.log`). |
| API i negativne kontrole | 14 PASS: izbor/replay, potvrđen rok + ročište, vreme i DST, otkazivanje, konflikt, izgubljena potvrda, neuspešan upis, izmenjen/nedostupan izvor, povučeno pravo, nedostupna baza i nepotpun readback. ASGI/Auth/DB dvojnici. |
| PostgreSQL | 1 PASS: stvarni PG 17.9, sirove kanonske migracije, postojeći audit writer; commit vidi nezavisna konekcija, novi Python proces vidi isti ID/vreme, replay ostavlja jedan red, tuđ korisnik nema redove, RLS skriva tuđe ročište i privatni audit, trigger odbija UPDATE istorije. Auth GUC i psycopg su LAB zamene, nisu GoTrue/PostgREST. |
| Novi V2 scenario | PASS: dva izvora, sačuvano vreme, reload, kontrolisani timer, DUE, otkazivanje, nepoznat ishod, promenjen izvor, odloženo/novo ročište, desktop/mobile, nedostupno i OFF. Stvarni Chromium, HTTP/Auth/DB dvojnici, 0 spoljnih pokušaja. |
| Postojeći V2 Danas | 54/54 PASS, neizmenjene assertions; stari backend 404 za novu rutu zadržava prethodni prikaz. |
| Pogođene Python regresije | 57/57 PASS ukupno (uključuje 14 novih API provera); bez novih SKIP/XFAIL. |

Sačuvani su početni import/fixture i sandbox initdb FAIL dokazi; nisu proglašeni
produkcijskim kvarovima. PostgreSQL je pokrenut kao postojeći korisnik jer
sandbox ne dozvoljava initdb. Koristi postojeći vlasnički LAB lifecycle;
`manifest.json` potvrđuje zaustavljanje i uklanjanje samo sopstvenog klastera.
Nema usvajanja postojeće baze. Artefakti ne sadrže pristupne podatke.

Komande iz korena, uz postojeće instalirane zavisnosti i lokalni PG:

```powershell
python -m pytest -q tests/test_night01_obligations.py tests/test_ns005_t11_rokovi_danas.py tests/test_s04_rociste_audit.py tests/test_s07_calendar_boundary.py tests/test_s07_hearing_boundary.py tests/test_g2_podsetnici_raspored.py tests/test_night01_code_off.py
python -m pytest -q tests/test_night01_obligations_postgres.py
$env:NIGHT01_EVIDENCE='<lokalni evidence direktorijum>'
node frontend-v2-ng/tests/night01-obligations.mjs
cd frontend-v2-ng
node tests/live-danas.mjs
```

U ovom Windows izvršavanju korišćen je Python 3.11.15 i spoljašnji lokalni
`../run_obligations_offline.py --analytics-double` pre pytest argumenata:
postavlja već sačuvani javni tokenizer cache, validne certifi CA korene i
fail-fast zabranu Python spoljne mreže pre kolekcije. PostgreSQL koristi
loopback kroz native libpq; Python socket brojač nije dokaz celog OS egress-a.
Browser blokira svaki host osim 127.0.0.1 i proverava broj pokušaja. Nijedan
model/OCR/mail/SMS/push ili drugi naplativ transport nije pozvan.

## Kapija pre budućeg izdanja

`NIGHT01_09_PASS_LOCAL_SCOPED`, ne MERGED/DEPLOYED/ACTIVATED. Lokalni browser
nije dokaz stvarnog GoTrue/PostgREST toka; kompletan servisni prihvat je
NOT_RUN jer Windows host nema potvrđen taj aktivni LAB. Raniji B4 ne pokriva
novu rutu. Za postojeći Ubuntu LAB treba posebno izvršiti novu rutu i V2
sa stvarnim servisima na pregledanom integrisanom kandidatu.

Pre merge-a moraju stvarno proći oba Test Suite posla (3.11/3.13), sva tri
Runtime Parity posla i šest Security poslova na istom PR merge checkout-u,
uz pregled informativnih nalaza. Novi Python node-ovi se sakupljaju u punom
suite-u; to treba potvrditi u rezultatima. Novi browser node zahteva izričito
izvršenje, ne stari zeleni S17 posao. Postojeći S17 job ima filter grane,
a B4 je push-only za `codex/night-01-ocr-language-local`; na ovoj grani nisu
dokaz prihvata. CI povezivanje i udaljeno izvršavanje nisu izvršeni niti se
preskočen posao računa kao PASS. Udaljeni CI i deploy nisu odobreni ovim korakom.

Nema izmene workflow-a, zavisnosti, produkcione konfiguracije, migracija,
billing-a, Gmail/OAuth-a, voice/avatar-a, novih servisa ili dodatnog troška.
#10 i sledeći sprint nisu pokrenuti. Svi raniji D2 i B4 dokazi ostaju sačuvani.

## Naknadno odobren servisni/CI i CODE_OFF paket

Osnivač je potom odobrio push, servisni prihvat, CI i uslovni merge/jedan
CODE_OFF deploy, bez migracija produkcije, aktivacije ili dodatnog troška.
Program ostaje tačno `0bff9ab7`; dopuna je samo workflow, LAB scenario i
njegove proverljive kapije u `scripts/night01_obligations/`.

Postojeći r13/B4 launcher, zaključani upstream, standardni Ubuntu 24.04 runner,
Docker internal network, GoTrue, PostgREST, PostgreSQL/RLS i isti V2 koriste se
ponovo. Nema novog cloud resursa, produkcionog kredencijala ni artifact/cache
upload-a. Generisane LAB tajne ostaju privatne, a izvoze se samo dozvoljeni
rezultati i sintetički snimci u logu. Sirove postojeće kanonske SQL datoteke
učitavaju se samo u novom, vlasnički potvrđenom, privremenom LAB-u; nema nove
migracione datoteke ili produkcione primene.

Workflow `night01-obligations.yml` prihvata samo isti javni repo, njegovu
odobrenu head granu i main base. Pre LAB-a runner potvrđuje stvarni Git HEAD,
tree, PR merge ref i tačne base/head roditelje. Metadata merge hint nije
autoritativan. Nedostajući objekti, pogrešno poreklo, checkout ili programska
izmena posle odobrenog `0bff9ab7` zaustavljaju rad. Lokalna CI delta ima 15/15
PASS sa sintetičkim eventima i stvarnim lokalnim Git objektima.

Servisni scenario mora stvarno izvršiti: GoTrue login, potvrdu postojećeg
sintetičkog roka, dva izvora u V2, izbor vremena, nezavisni SQL readback,
replay, refresh, restart samo aplikacije, isti ID izbora, promenu izvora,
postponement kroz postojećeg writer-a, novu obavezu bez starog vremena,
tuđ API pristup i direktan authenticated RLS, zatim OFF bez novih upisa i
zabranu spoljne mreže. LAB menja samo sopstvenu privremenu konfiguraciju pri
OFF probi. Cleanup je obavezan i pri FAIL-u; završni verdict odbija nedostajući,
preskočen ili neuspešan korak. Pre izdavanja se proverava i 11 redovnih CI
poslova na istom integrisanom kandidatu, bez preuzimanja starog zelenog statusa.

Rezultati udaljenog izvršavanja nisu unapred PASS: konačni run/head/base/merge/
tree, pregled i deploy identitet biće u jednom privatnom release paketu i PR
opisu. Bez njihovog potvrđenog prolaza nema merge-a/deploy-a. Render read-only
preflight potvrđuje postojeći `vindex-ai`, auto-deploy OFF, previews OFF i
odsutnu novu provenance kapiju. Postojeći Beni/voice režimi se ne menjaju.
