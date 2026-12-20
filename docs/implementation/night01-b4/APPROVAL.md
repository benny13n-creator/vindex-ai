# Night 01 — ciljani B4 Actions paket

Status paketa: PREPARED_LOCAL / pregledan lokalno. **NO_GO za CI koji treba da zatvori B4 na d3a14bb3.**
B4 stvarni servisni tok: BLOCKED / NOT_RUN. D2: NOT_RUN.

## Identitet i sačuvani rad

- Program: `d3a14bb356807d901d82a7513a073336e75cd982`.
- Program tree: `f44df1ed8947c81f2ae1c9f6d7d3b7143dc64f1c`.
- Lokalna review grana: `codex/night-01-b4-lab-review`.
- Tačan novi paket HEAD/tree, patch/hash i lokalni logovi: sestrinski
  `evidence/B4_APPROVAL_PACKAGE.json`. To je manifest ove predaje, ne drugi registar.
- Jedan lokalni commit direktno na d3; program, postojeći launcher i SQL ostaju identični d3.
- Kanonska evidencija je dopunjena u `BENI_REGISTAR_SPRINTOVA.md`; raniji PASS i RED nisu prepisani.
- Prethodno očitani main je `adb211ec7e8dab89381b4ff1c0b8efbd6ef83ea3`.
  Ovaj paket testira d3, ne aktuelni PR merge/main i ne daje merge kvalifikaciju.

## Otkrivena obavezna prepreka pre odobrenja izvršavanja

B4 iz izvornog naloga zahteva **sken**, ne samo digitalni PDF. Paket koristi
nov, jasan dvostrani raster PDF bez skrivenog tekstualnog sloja. Digitalni
PDF je sačuvan samo kao lokalna pozitivna kontrola i nije prijem B4.

Na d3 normalni `routers/smart_intake.py::upload_intake_documents` nema ulaz niti
upis `ocr_language`. `shared/intake_worker.py::_process` uz uključen provenance
traži taj potvrđeni jezik za PDF/sliku. `shared/ocr_language.py::resolve` odbija
odsutnu vrednost pre Tesseract-a. Stvarni `extract_pdf` zadržava strane, vraća
`is_scanned=True`, `ocr_used=False` i prazan tekst za čitljiv raster.

To je **lokalno izvršen dokaz granice**, ne pretpostavka o nedostajućoj OCR
biblioteci niti produkcioni incident. Puni GoTrue/DB tok još nije izvršen.
Tačan test i opažene vrednosti su u [known-gap.json](known-gap.json).
Raster strane 2 je i vizuelno pregledan; snimak fixture-a je sačuvan kao
`evidence/B4-clear-scan-page2.png`. To nije snimak izvršenog servisnog B4 testa.
Browser zahteva `ocr_koriscen=true` i završava neuspehom
`B4_POSITIVE_SCAN_NOT_READ` ako se ova prepreka potvrdi u stvarnom LAB-u.
Digitalni uspeh ili ručno popunjavanje bez OCR-a ne mogu proizvesti B4 PASS.

**Jedan sledeći zadatak:** povezati postojeće eksplicitno potvrđivanje jezika
izvora sa normalnim Smart Intake prijemom, trajnim poslom i radnikom, uz čuvanje
politike izvora. Ne pretpostaviti `eng`, ne prepisati posao SQL-om u fixture-u,
ne uključiti drugu Office putanju i ne podmetnuti OCR rezultat. To je programska
korekcija izvan ovog CI paketa; zahteva nov programski kandidat i novu pregledanu
osnovicu paketa. Sada ne trošiti Actions krug radi očekivanog B4 neuspeha.

## Predloženi jedan posao, posle odgovarajućeg odobrenja

Verzionisani workflow: `.github/workflows/night01-b4.yml`.

- Jedino `push` na tačnu review granu, bez PR-a/dispatch-a, jedan
  `b4-real-services` posao, standardni `ubuntu-24.04`, Python 3.11, 45 minuta.
- `contents: read`, checkout bez trajnih kredencijala, bez promena dozvola,
  self-hosted/larger runnera, cache/artifact upload-a, tajni ili deploy koraka.
- Lokalni pregled svih postojećih workflow trigger-a potvrđuje da taj push bira
  samo ovaj jedan workflow. Otvaranje PR-a nije deo paketa/odobrenja.
- Pre bilo kog Docker resursa: stvarni Git objekti, HEAD/tree/origin ref,
  push event/repo/public/branch, parent d3, čist checkout i samo CI/test/docs delta.
  Nedostajuća, pogrešna ili neusaglašena polja su FAIL, ne SKIPPED.
- Zatim isti odobreni `scripts.r13_ci_lab.runner` i S13 build helper, sa zasebnim
  namespace-om izvršavanja. Nema novog cloud servisa ili baze koja se usvaja.
- Šest privremenih lokalnih kontejnera: db, auth, rest, storage, api-gw i app;
  tri isključivo sopstvena volumena, interna mreža, bez host portova.
  To su potrošni resursi starog LAB-a na runneru, ne postojeća produkciona baza.
- Izvorni Supabase compose/SQL fajlovi ostaju zaključani na postojeći upstream
  `33b35d8bc181dcccec62165fdf9d8e2e9a74a4ed` i postojeće SHA-256 vrednosti.
  Stvarni image digest-i beleže se pri izvršavanju. Javni download samo tokom
  pripreme/build-a; aplikacioni runtime ima zaseban egress guard i internu mrežu.

Tačan sled u jednom poslu:

```sh
python -m scripts.night01_b4.runner preflight
python -m pip install PyYAML==6.0.3
python -m scripts.night01_b4.runner run
# always(), čak i posle neuspeha:
python -m scripts.night01_b4.runner cleanup
python -m scripts.night01_b4.runner verdict
```

Komande nisu put za lokalno lažiranje GitHub env-a. Na ovom Windows hostu
preflight je izvršen i odbijen pre uvoza launchera, bez kreiranja LAB resursa.

## Šema i prava samo u sopstvenom LAB-u

[schema.json](schema.json) sadrži redosled postojeće r13 canonical baseline
selekcije i tačne sirove hash-eve šest neizmenjenih dodataka. Baseline manifest
je lokalno očitan; CI dodatno beleži stvarno učitane bajtove i izvršeni tekst.
Selekcije su već postojeći bootstrap ugovor, ne kopirana zamenska poslovna šema.
Nema automatske primene release paketa 151–166 niti startup/udaljene migracije.

| Fajl | Bajtovi | SHA-256 sirovog Git blob-a na d3 |
| --- | ---: | --- |
| `migrations/167_intake_confirmed_fields.sql` | 7989 | `de225e42d3ba2bcd896b421a18c9f4c71eed66591ffe2fb507e8b5e9ccf5568d` |
| `migrations/168_intake_source_review.sql` | 788 | `0e3999b178da93ae6935c62fe99e797090b7e6034ed40ec078a752937f5f67e3` |
| `migrations/169_matter_taxonomy.sql` | 2813 | `39ee6f5e0a334b275bfaaa6ad2bd7f3b96e28653ff32c2edb69cca89ce0d91a4` |
| `migrations/170_intake_draft.sql` | 3520 | `30985aa5ce98708d1457c8b9222ddce72a7848aecd141ce1ef700439b6d5dd8a` |
| `migrations/171_serbian_matter_search.sql` | 2822 | `3075817b7c9a3ad2c496f741efb6260297d67d05e5f65d80c638bb6ab4c48881` |
| `migrations/172_intake_original_warning.sql` | 795 | `14325a5b9ad0a5d9dd887b3ef476dff3f4af6f92cb6ca8198732bc0bc1aee5ba` |

SQL se primenjuje samo nakon potvrđenog vlasništva privremenog Docker projekta,
interne mreže i odsustva host bind-a. GoTrue kreira dva sintetička korisnika;
privremeni service-role služi samo u odvojenom LAB-u za bootstrap i postojeći
server. Browser dobija stvarnu GoTrue korisničku sesiju, ne test JWT. Aplikacija
koristi neizmenjeni auth/permission/PostgREST put. RLS se proverava stvarnim
korisničkim tokenima, a nezavisni PG read-only posmatrač samo očitava rezultat.

## Scenariji i očekivano trajno stanje

| Provera | Potreban stvarni dokaz |
| --- | --- |
| Pozitivan sken | Stvarni lokalni OCR, pregled piksela strane 2 istog originala, ispravka/potvrda pet polja, bez proglašavanja modelskog kvaliteta |
| Konflikt | Pre izričite zamene 0 odluka i stara vrednost; potom tačna polja i 1 odluka |
| Replay | Isti ID odluke i isti trajni rezultat, bez dodatnog upisa |
| Refresh/restart | Isti predmet/polja/odluka posle app-only restarta; DB/Auth/Rest/Storage nisu resetovani |
| Loš sken | Vidljiv pregled/neuspeh, bez prikačenog rezultata i lažne pročitanosti |
| Poziv bez dostave | Datum/vreme/sala iz izvora; datum dostave i izvedeni kalendarski rok ostaju null |
| Dva korisnika | Vlasnik vidi A, drugi korisnik dobija prazno stvarnim RLS-om i 404 normalnim API-jem; B ostaje netaknut |
| Sadržaj i identitet | 3 unapred popisana izvornika/hash-a → tačno 3 job ID-a, 1 prikačen dokument i 1 potvrda na pravom predmetu; originalni bajtovi očuvani |
| Spoljni efekti | 0 neočekivanih Python/browser izlaznih pokušaja, 0 provider poziva; nema slanja, Gmail-a, finansija ili novih poslova drugih režima |
| Čišćenje | Samo tačni project/path/label resursi i sopstvena test slika; odbijanje tuđeg vlasništva, bez prune-a ili postojeće baze |

Lokalni modeli/classification/entity extraction i no-index vector adapter su
izričite zamene. Stvarni OCR se ne zamenjuje. `sacuvano` nije lažno indeksiran
rezultat. GoTrue, PostgREST, PostgreSQL/RLS, Storage, normalni worker/API i V2
moraju zaista raditi za servisni PASS. Merenje Python/browser granice nije
obećanje opšteg OS egress audita. Puni model, P i stručni prihvat nisu dokazani.

## Lokalno izvršeni dokazi i ono što nije izvršeno

- Prvobitni paket: 41 PASS; zatim sačuvan RED 2 FAIL — nedostajući event fajl
  i prihvatanje digitalnog PDF-a kao skena.
- Završna ciljana provera: **48 PASS, 0 FAIL/SKIP/XFAIL, exit 0**, Python 3.11.15.
  Obuhvata stvarne lokalne Git objekte, 11 negativnih event kontrola, host/credential
  odbijanja, identitete rezultata, false-green kontrole, vlasništvo čišćenja,
  izbor jednog workflow-a i stvarnu lokalnu granicu raster/OCR politike.
- Komanda iz ovog repository direktorijuma:
  `python ../run_offline_checks.py --analytics-double -q tests/night01_b4/test_package.py --tb=short`.
  Wrapper je postojeći sesijski lokalni egress/cached-tokenizer/CA/temp postupak.
  Log `evidence/B4-package-local-final.txt`, network ID `2de70ce0b9304ab3b18b8b2de17e51a7`:
  0 neočekivanih mrežnih pokušaja. Testovi nisu stvarni GoTrue/Storage browser PASS.
- B4 Actions/servis/browser: **NOT_RUN / BLOCKED**. Stvarna nečitljivost OCR
  zbog nedostajuće potvrde jezika je otvorena; ne preimenovati u prolaz.
- Istorijski uspeh S13 run `49036982678` potvrđuje postojeći launcher i očišćene
  resurse na starom checkout-u. Ne potvrđuje d3 ili ovaj paket.
- D2: NOT_RUN. Ručna demo instanca 58344 i stari portovi nisu resetovani.

## Trošak, čuvanje dokaza i granica odobrenja

Ovaj lokalni nalog: 0 dodatnog troška, 0 novih cloud resursa. Ništa nije
push-ovano niti je CI pokrenut. Ne podiže se zaseban staging ili produkciona baza.

Predloženi budući posao koristi isključivo standardni GitHub-hosted Ubuntu javnog
repozitorijuma, kao raniji odobreni LAB. Ranije je potvrđen Actions budžet $0 sa
blokiranom dodatnom potrošnjom; ovaj paket ga ne menja niti troši plaćeni servis.
Pre eventualnog budućeg push-a mora ostati potvrđeno javno vlasničko poreklo,
standardni runner, nepromenjena naplata i odsustvo automatskog deploy-a/previews.
Sama lokalna provera YAML-a ne potvrđuje trenutno stanje naloga ili kvotu.
Ako to nije potvrđeno, STOP; ne podizati limit da bi posao krenuo.

Dokazi se iznose samo iz eksplicitne allowlist-e kao JSON/PNG sa SHA-256 u
Actions logu: source/schema/image manifest, brojači, sintetički ID-evi, snimci,
restart i cleanup. Nema artifact/cache skladišta, privatnih fixture sesija,
tokena, env-a, SQL sadržaja iz predmeta ili sirovih service logova. Prazan ili
odsečen log nije dokaz PASS-a; sačuvati kompletan dozvoljeni izvoz nakon probe.
`verdict` zahteva izvršen uspešan scenario i uspešno čišćenje na istom SHA/tree-u.

Odobrenje koje bi kasnije bilo potrebno odnosi se na pregledani tačan HEAD/tree,
jedan push bez force-a i jedan ciljani Actions krug; bez PR-a, merge-a, deploy-a,
aktivacije ili daljih automatskih koraka. **Sada je preporuka NO_GO za taj krug**
dok se otvorena programska granica ne otkloni i paket ne preveže na novi kandidat.
