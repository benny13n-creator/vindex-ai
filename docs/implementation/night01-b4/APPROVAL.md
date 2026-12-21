> Latest actual B4: c539ec6b/treeb0432e4e PASS (50857867748), all11+cleanup.
> Full Test Suite reduced from6 FAIL to1 FAIL on each interpreter. Diagnostics
> prove different generated image-resource names but identical raster pixels.
> Programdce5f036 preserves those exact pixels with the existing invariant
> ReportLab PDF writer;23 local PASS/1 existing OCR SKIP on each interpreter.
> This package binds fresh B4/full CI to that program; no application/SQL change.
> Historical records below remain evidence of their own revision. Merge/deploy
> are still gated by new actual execution, never by the local OCR skip.

# Night 01 — osvežen ciljani B4 Actions paket

**LOCAL_FIXTURE_FIX_PASS — novi kandidat CI NOT_RUN.**
Poslednji udaljeni B4 krug na 99e0d7b6 je FAIL pre browsera; lokalna korekcija
je u [FIXTURE_FIX.md](FIXTURE_FIX.md). Paket je pripremljen za novi pregled, ne izvršavanje.
Prenos potvrđenog OCR jezika i čitljiv sintetički sken: PASS_LOCAL.
Puni B4 stvarni GoTrue/PostgREST/Storage/V2 tok: **NOT_RUN**. D2: NOT_RUN.
Ovaj status nije odobrenje za push/CI niti tvrdnja da je B4 završen.

## Tačan kandidat i istorija

- Programski commit: `81e67fddead2ec1c875d8ea975202264c9563fc3`.
- Programski tree: `e30eae2e324ee9806747388228b72d91cf265d8a`.
- Roditelj programa: `4e80ec03f57b607a3256c89ff0aaa233edc091a3`, prethodni B4 paket.
- Raniji program `d3a14bb356807d901d82a7513a073336e75cd982` i njegov tree
  `f44df1ed8947c81f2ae1c9f6d7d3b7143dc64f1c` ostaju očuvani u istoriji/grani.
- Nova lokalna review grana: `codex/night-01-ocr-language-local`.
- Završni paket HEAD/tree i binary patch/hash: sestrinski
  `evidence/B4_FIXTURE_REVIEW_PACKAGE.json`. To je manifest predaje;
  kanonski status ostaje u `BENI_REGISTAR_SPRINTOVA.md`.
- Lokalna fixture korekcija je `26644bd88692c515fd0d6e444c94b37aca674db1`,
  direktno na prethodno odobreni99e0d7b6. Završni docs/provenance checkpoint
  ima tog roditelja; aplikacioni program iznad je isti.
  Nijedan programski fajl ne sme odstupiti u tom poslednjem pakovanju.
- Ranije očitani main `adb211ec7e8dab89381b4ff1c0b8efbd6ef83ea3` nije proglašen
  aktuelnom integracionom osnovicom. Ovo je ciljana kvalifikacija programa,
  bez PR merge/main kvalifikacije, merge-a ili deploy-a.

## Zatvorena lokalna prepreka

Na d3 normalni prijem nije predavao potvrđeni OCR jezik. [Stari nalaz](known-gap.json)
i [stari manifest šest SQL dodataka](schema-d3.json) sačuvani su kao istorija.
Ne predstavljaju stanje popravljenog programa.

[Uska korekcija i stvarni dokazi](OCR_LANGUAGE.md): eksplicitan V2 izbor bez
default-a → validiran API → atomski queue/source upis → novi radnik čita jezik
iz trajnog posla. Postojeća OCR pravila nisu zamenjena. Isti receipt ne može
promeniti politiku; nepoznat upis razrešava se readback-om bez brisanja originala.
Feature-OFF zadržava stari RPC i ne zahteva novu šemu. Stari NULL redovi nisu
pretvoreni u dozvolu za OCR i nisu automatski nastavljeni.

Stvarni lokalni Tesseract 5.5.6 pročitao je dvostrani raster kroz normalni
HTTP handler/worker (Auth/DB/Storage su u tom delu dvojnici). Zaseban novi proces
preuzeo je sačuvani posao/jezik iz stvarnog PG17 preko psycopg-a i ponovo pročitao
isti original. Nepotvrđen jezik: 0 dodatnih OCR poziva i vidljiv pregled.
Loš raster: 1 stvaran pokušaj, pregled, bez prikačenog rezultata.
To nisu GoTrue/PostgREST ni nezavisna modelska/pravna kvalifikacija.

## Jedan predloženi Actions posao

Workflow: `.github/workflows/night01-b4.yml`.

- Samo `push` na navedenu review granu. Nema PR-a/dispatch-a u ovom paketu.
- Jedan posao `b4-real-services`, standardni GitHub-hosted `ubuntu-24.04`,
  Python 3.11, konačan limit 45 minuta, `contents: read`.
- Checkout bez trajnih kredencijala; bez novih dozvola, self-hosted/larger
  runnera, artifact/cache upload-a, secrets, paid API-ja ili deploy koraka.
- Lokalna trigger provera svih postojećih workflow-a: taj push bira samo
  ovaj jedan workflow. Nedostajući korak ili SKIPPED nije PASS.
- Pre build-a/resursa: public destinacioni repo/event/ref/SHA, stvarni Git
  HEAD/tree/origin ref i roditelj `26644bd8…`, čist checkout i samo dozvoljena
  završna CI/test/docs delta. Pogrešan/missing podatak je FAIL.
- Reuse postojećeg `r13_ci_lab` i S13 build helpera; upstream compose/SQL lock
  ostaje `33b35d8bc181dcccec62165fdf9d8e2e9a74a4ed` sa postojećim SHA-256.
  Stvarni image digest-i i Tesseract verzija/paketi beleže se u samom poslu.
- Isti privremeni lokalni db/auth/rest/storage/api-gw/app kontejneri i tri
  isključivo sopstvena volumena u internoj mreži bez host portova. Nema novog
  cloud servisa, stalne infrastrukture ili usvajanja postojeće baze.
- Javni dependency download samo tokom pripreme/build-a. Aplikacioni runtime
  ima nezavisan Python/browser egress guard i internu Docker mrežu.
  Office/Beni/Gmail ostaju OFF; provenance je ON samo u toj potrošnoj LAB probi.

```sh
python -m scripts.night01_b4.runner preflight
python -m pip install PyYAML==6.0.3
python -m scripts.night01_b4.runner run
# always(), čak i posle neuspeha:
python -m scripts.night01_b4.runner cleanup
python -m scripts.night01_b4.runner verdict
```

Ovo nisu komande za lažiranje GitHub env-a na lokalnom hostu. Lokalni host
nije potvrđeni GoTrue/PostgREST LAB. Raniji S13 run `49036982678` ostaje samo
istorijski dokaz starog launchera/čišćenja, ne PASS ovog kandidata.

## Šema, uloge i bezbedno zaustavljanje

[schema.json](schema.json) dodaje izostavljeni kanonski 002 posle supabase_setup,
jer user_roles u starom CI manifestu ne postoji. [Prethodni manifest](schema-99e0d7b6.json)
i tačan CI popis su sačuvani.002: 11154 bajtova Git blob-a,
SHA-256 `09b232322efc9fb1b21972fd084693265161ab72c9ab1780f5b4eeeab3d94cf1`.
Nema promene izvornog SQL-a ni nove produkcione migracije.

[schema.json](schema.json) zatim zadržava redosled iste r13 baseline selekcije i sedam
celih kanonskih raw Git dodataka. Sirovi SQL167–172 su identični starom paketu.
Jedina nova šema je lokalni, aditivni predlog SQL173; nema udaljene primene.
Baseline manifest se očitava i ponovo beleži pri stvarnom CI izvršavanju.

| Fajl | Bajtovi | SHA-256 sirovog Git blob-a |
| --- | ---: | --- |
| `migrations/167_intake_confirmed_fields.sql` | 7989 | `de225e42d3ba2bcd896b421a18c9f4c71eed66591ffe2fb507e8b5e9ccf5568d` |
| `migrations/168_intake_source_review.sql` | 788 | `0e3999b178da93ae6935c62fe99e797090b7e6034ed40ec078a752937f5f67e3` |
| `migrations/169_matter_taxonomy.sql` | 2813 | `39ee6f5e0a334b275bfaaa6ad2bd7f3b96e28653ff32c2edb69cca89ce0d91a4` |
| `migrations/170_intake_draft.sql` | 3520 | `30985aa5ce98708d1457c8b9222ddce72a7848aecd141ce1ef700439b6d5dd8a` |
| `migrations/171_serbian_matter_search.sql` | 2822 | `3075817b7c9a3ad2c496f741efb6260297d67d05e5f65d80c638bb6ab4c48881` |
| `migrations/172_intake_original_warning.sql` | 795 | `14325a5b9ad0a5d9dd887b3ef476dff3f4af6f92cb6ca8198732bc0bc1aee5ba` |
| `migrations/173_intake_ocr_source.sql` | 2770 | `30e2df96b4b60d5c63a2cad04b39af61a39654a1404ada43949f7f7f194daaf4` |

SQL se primenjuje samo nad novim, verifikovanim sopstvenim Docker projektom.
Nema release paketa 151–166, startup migracije, DROP-a ili backfill-a starih
redova. SQL173 dozvoljava izvršavanje samo postojećem `service_role` u LAB-u,
bez širenja prava anonimnog/authenticated korisnika. Legacy RPC je netaknut.
Ako bilo koja faza ne prođe, nema dalje obrade; `finally` i zaseban `always()`
cleanup rade samo nad tačnim project/path/owner label-ima. Ne koristi se prune.
Povratak nije downgrade aktivnog posla: ovde nema produkcionog rollout-a.

GoTrue kreira dva sintetička korisnika. Browser se zaista prijavljuje preko
GoTrue-a; nema test JWT-a ni zamene auth/deps/DB klijenta. Aplikacija koristi
normalni API/radnik i PostgREST. RLS se proverava stvarnim korisničkim tokenima;
nezavisni PG posmatrač je samo read-only dokaz, ne aplikacioni adapter.

## Obavezni scenariji na stvarnim servisima

| Provera | Uslov za PASS |
| --- | --- |
| Čitljiv sken | UI eksplicitno bira eng; stvarni lokalni OCR i isti trajni jezik, pikseli strane 2, pet ispravljenih/potvrđenih polja |
| Konflikt | Bez saglasnosti 0 odluka i stara vrednost; posle saglasnosti tačna polja/1 odluka |
| Replay | Isti decision ID i trajni rezultat, bez dodatne odluke |
| Ponovno otvaranje | Isti predmet/polja/odluka posle refresh-a i app-only restarta; DB/Auth/Rest/Storage nisu resetovani |
| Loš sken | Pregled/neuspeh vidljiv, bez prikačenog dokumenta ili lažne pročitanosti |
| Poziv bez dostave | Datum/vreme/sala iz izvora; dostava i kalendarski datum relativnog roka ostaju null |
| Prava | A vidi svoj predmet, B dobija prazno stvarnim RLS-om i 404 normalnim API-jem; predmet B nepromenjen |
| Identiteti | 3 unapred popisana source hash-a → 3 tačna job ID-a sa eng, 1 prikačen dokument i 1 potvrda na pravom predmetu; bajtovi originala očuvani |
| Spoljni efekti | 0 neočekivanih Python/browser izlaznih pokušaja, nema provider transporta/slanja/Gmail-a/finansija |
| Cleanup | Sopstveni kontejneri/mreža/volumeni/test slika uklonjeni; tuđi resursi se odbijaju |

Digitalni kontrolni PDF se ne otprema umesto skena. `B4_POSITIVE_SCAN_REQUIRED`
i provereni jezik u poslovnim redovima sprečavaju taj lažni prolaz. Modelski
classification/entity i no-index vector adapteri ostaju eksplicitni dvojnici.
`sacuvano` nije lažno indeksiran rezultat. Stvarni OCR se ne zamenjuje.
Python/browser brojači nisu globalni OS egress audit niti dokaz P kvalifikacije.

## Izvršeno lokalno, nije CI

| Skup | Opaženi rezultat |
| --- | --- |
| Pogođene API/queue/worker/restart/source/poziv/fields/duplicate regresije | 64 PASS, exit 0, bez SKIP/XFAIL |
| Stvarni PG17 + native OCR + cold-reader proces | 28 PASS, exit 0; 26 PG i 2 native čvora, bez SKIP/XFAIL |
| Novi V2 jezik/multipart/unknown receipt/OFF | PASS; pregledani snimak i sačuvan početni testni FAIL |
| Fields/source/integrated A/B browser regresije | 3 PASS, sintetički Auth/HTTP/DB |
| Izbor workflow-a/admission/raw SQL/cleanup/jezik i nova fixture dijagnostika | 74 PASS, exit 0, bez SKIP/XFAIL |
| Nova native fixture šema pre/posle 002 | 2 PASS na stvarnom PG 17.9; Auth/HTTP su dvojnici |
| Puni B4 stvarni GoTrue/PostgREST/Storage/browser | NOT_RUN |
| D2 | NOT_RUN |

Prethodni CI 50747582640 je FAIL `B4_REAL_FIXTURE_FAILED`, uz cleanup PASS;
novi CI nije pokrenut. [Lokalna reprodukcija i granice](FIXTURE_FIX.md).
Novi `b4-fixture-result.json` se izvozi tek posle stroge provere; nema child
stderr-a ili tela odgovora u izveštaju. Stari FAIL dokazi nisu prepisani.

Sve su ovo lokalni dokazi. Mrežni guardi beleže 0 neočekivanih pokušaja.
Logovi/RED/manifesti su u sestrinskom `evidence` direktorijumu; public sažetak
je [ocr-result.json](ocr-result.json). Native alat/cache zadržan je u sopstvenom
runtime-u za ponavljanje; svi sopstveni PG klasteri su očišćeni. Stare demo
instance/portovi nisu resetovani. Modelski kvalitet i stručni prihvat ostaju otvoreni.

## Trošak i tačno buduće odobrenje

Izvršeno lokalno: 0 dodatnog troška, 0 novih cloud resursa, bez push-a/CI-ja,
produkcione primene ili aktivacije. Nema promene plana, naplate, dependencies-a
projekta ili produkcione konfiguracije. Native Tesseract je besplatan postojeći
preduslov projekta, instaliran samo u sopstvenom lokalnom runtime-u.

Predloženi budući krug koristi isti standardni Ubuntu LAB javnog repozitorijuma,
bez artifact/cache skladišta. Ranije potvrđeni Actions budžet $0 sa blokiranom
potrošnjom ne menja se. Pre budućeg odobrenog push-a mora ostati potvrđeno javno
poreklo, standardni runner, nepromenjena naplata i odsustvo auto deploy/previews.
Lokalni YAML pregled ne potvrđuje trenutno stanje naloga/kvotu. Ako potvrda
nedostaje, STOP pre push-a, bez promene limita.

Izvoz je allowlist JSON/PNG sa SHA-256 u Actions logu: source/schema/image,
merena sintetička stanja, brojači, snimci i cleanup. Bez tokena/env-a/privatnih
session fixture-a/HAR-a ili sirovih service logova. Odsečen log nije PASS.
`verdict` zahteva stvarno izvršen uspešan scenario i uspešno čišćenje na istom
SHA/tree-u; SKIPPED ili rezultat starog kandidata se ne priznaje.

Paket se predaje za jedno naredno konkretno odobrenje: tačan završni HEAD/tree,
push bez force-a na review granu i jedan ciljani Actions krug. Sada ništa od
toga nije pokrenuto. Bez PR-a, merge-a, deploy-a, aktivacije ili automatskog D2.
