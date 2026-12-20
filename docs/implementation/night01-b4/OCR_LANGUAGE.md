# Potvrđeni OCR jezik — uska lokalna korekcija

Polazište: program d3a14bb3 i lokalni B4 paket 4e80ec03 ostaju očuvani.
Novi programski SHA/tree je u završnom `evidence/B4_OCR_APPROVAL_PACKAGE.json`.

## Uzrok i izmena

V2 i normalni upload nisu predavali potvrđeni jezik. Worker je već ispravno
zahtevao trajnu per-source politiku; njegova OCR pravila nisu menjana.

V2 sada od autentifikovanog capabilities read-a dobija da li postojeći
provenance režim podržava potvrdu, pa prikazuje izbor bez podrazumevanog jezika
u oba postojeća prijema (u predmet i nov predmet). Izbor važi za PDF/slike u
konkretnom slanju; različiti jezici zahtevaju odvojena slanja. Ne čuva se JWT u
poslu. Nepotvrđeni sken ostaje na pregledu, a digitalni tekst ne zahteva OCR.
Pri nepoznatom ishodu isti receipt ne sme promeniti potvrdu jezika.

API validira istu postojeću listu jezika, uzima vlasnika iz sesije i predaje
metapodatke postojećem redu. Lokalni aditivni **SQL173** dodaje nullable jezik i
uski queue RPC koji zajedno upisuje posao/jezik/MIME/naziv/audit/event. Radnik ne
može videti preuzet posao bez njegove parsing politike. Isti receipt sa drugom
politikom daje konflikt, bez prepisivanja, duplikata ili brisanja originala.
Metadata prvog Storage receipt upisa takođe vezuje jezik pre enqueue-a.

073–172, stari RPC i raniji redovi ostaju neizmenjeni; SQL173 nad već postojećim
redom zadržava status/attempts/hash/MIME i NULL jezik, bez automatskog nastavka.
Stari feature-OFF put ne zahteva novu šemu; nova eksplicitna politika se na OFF
odbijа pre prijema. Nema startup migracije ili produkcione primene.

## Izvršeni dokazi

- API početni RED je sačuvan: jezik je ignorisan i CODE_OFF ga nije odbijao.
  Jedan početni testni Storage fixture bio je nepotpun (`info`); taj pad nije
  proglašen dokazom programske greške. Dopunjen je samo testni adapter.
- 64 ciljane API/queue/worker/restart/source/poziv/fields/duplicate regresije:
  PASS, exit 0, bez SKIP/XFAIL i neočekivanog Python mrežnog pokušaja.
- Stvarni PG17: SQL173 prvi RED na neusklađenom ON CONFLICT uslovu parcijalnog
  indeksa je sačuvan. Ispravljen uslov, bez menjanja indeksa/istorije. Testirani
  atomskost, rollback/readback, replay, konkurentni upis, konflikt, prava i
  očuvanje starog reda. Prethodne 23 SQL provere ostaju PASS.
- Završni objedinjeni native skup: **28 PASS** (26 PG + 2 native OCR), exit 0,
  bez SKIP/XFAIL. Stvarni lokalni Tesseract 5.5.6 čita dvostrani raster:
  2 fizička OCR poziva, pronađen sud na strani 2. Normalni HTTP handler i novi
  worker koriste isti job ID i sačuvani `eng`. Auth/DB/Storage u HTTP delu su
  eksplicitni testni dvojnici.
- Zaseban novi proces preuzima posao iz stvarnog PG-a i čita njegov sačuvani
  jezik/MIME pre stvarnog OCR-a istog originala. Input hash:
  `de2bea1ad5a04e915ccc3f853f137b170e1a5699acada80ce11dbf13cf194a75`.
  To je stvarni PG/psycopg put sa LAB Auth GUC-om, ne GoTrue/PostgREST.
- Isti sken bez potvrde: awaiting_review/ocr_failed, 0 dodatnih OCR poziva.
  Loš raster sa potvrđenim eng: 1 stvaran pokušaj, ostaje na pregledu, nije prikačen.
- V2 browser: izbor → stvarni multipart, prazan default/reset, stabilan receipt,
  odbijena promena nepoznatog pokušaja i skriven/nepromenjen OFF put PASS.
  Pogođeni fields/source/integrated A/B browser scenariji takođe PASS.
  To su sintetički HTTP/Auth/DB adapteri, ne servisni prihvat.

## Preduslovi i ponavljanje

Postojeći Windows Python 3.11.15/PG17/Node/Playwright su ponovo upotrebljeni.
Nedostajući, već zahtevan native Tesseract pripremljen je samo u sopstvenom
`runtime/ocr-tools` preko javnog besplatnog conda-forge paketa. Nema promene
requirements-a, globalnog PATH-a, korisničke Conda postavke ili sistemske
instalacije. 31 arhiva je proverena SHA-256; binarni i eng pack otisci su u
`evidence/OCR_NATIVE_RUNTIME.json`. To nije novi servis ili modelski provider.
Privremeni PG procesi su ugašeni, samo sopstveni klasteri uklonjeni; manifesti
su sačuvani. Native alat/cache ostaje za ponavljanje, bez aktivnog servisa.

Iz ovog repository direktorijuma, uz postojeći sesijski offline wrapper:

```powershell
$py='C:/Users/Benny/miniconda3/envs/vindex_py311/python.exe'
$env:NIGHT01_RUNTIME=(Resolve-Path ../runtime).Path
$env:NIGHT01_PG_BIN='C:/Program Files/PostgreSQL/17/bin'
$env:NIGHT01_TESSERACT=(Resolve-Path ../runtime/ocr-tools/Library/bin/tesseract.exe).Path
$env:TESSDATA_PREFIX=(Resolve-Path ../runtime/ocr-tools/share/tessdata).Path
& $py ../run_offline_checks.py --analytics-double -q -s tests/test_night01_fields_postgres.py tests/night01_b4/native_ocr.py --tb=short
$env:NIGHT01_EVIDENCE=(Resolve-Path ../evidence).Path
node frontend-v2-ng/tests/night01-ocr-language.mjs
```

Windows initdb zahteva isti ranije provereni korisnički izvršni kontekst; ne
usvajati drugi PG proces/bazu ako start nije moguć. Native čvor je eksplicitan
`native_ocr.py`, ne automatski test koji prikriveno zavisi od sistemskog alata.

## Granica

Prenos jezika i čitljiv sintetički sken: PASS_LOCAL. Modeli/vector su dvojnici,
ne dokaz njihovog kvaliteta. Puni B4 sa GoTrue/PostgREST/Storage/browser na
odobrenom Actions LAB-u ostaje NOT_RUN, a D2 NOT_RUN. B4 paket se zasebno vezuje
za novi programski kandidat. Nema push-a, CI-ja, produkcije, aktivacije, stvarnih
spisa ili dodatnog troška. SQL173 je samo lokalni, verzionisani predlog.
