# B3 — poziv, ročište i relativni rok

Početni dokaz na 617bd217: tri FAIL i dva PASS. Latinični/ćirilični sudski
poziv koji u prilogu pominje tužbu klasifikovan je kao lawsuit; postojeći
parser ročišta nije čuvao „sala 2“. Relativni rok je već ostajao bez datuma.
Ta ispravna granica je sačuvana; deadline_parser nije menjan.

Minimalna korekcija koristi postojeću klasifikaciju i parser ročišta. Jasan
naslov „SUDSKI POZIV“ daje other + obavezan pregled (nema nove enum vrste).
Pominjanje tužbe daje protivrečne signale/0.0, umesto prinudnog izbora tužbe.
Prelomi/razmaci u naslovu ne zaobilaze tu proveru. Obična tužba ostaje lawsuit.
Postojeći parser prihvata salu/sudnicu; predlog datuma, vremena i prostorije
ima izvod izvora. Nije zakazivanje niti pravni rok.

`review_context` ponovo koristi `nadji_rocista` i `ekstrahuj_rokove`. Odvojena
su polja za tekst relativnog roka, okidač, potvrđenu dostavu i kalendarski
datum. **Datum dostave se ovde ne potvrđuje.** Izvorni datum dokumenta,
ročišta, OCR-a ili tekst pečata nisu ljudska odluka o dostavi. Oba poslednja
polja ostaju null. Potvrda dostave i račun konačnog roka pripadaju postojećem
advokatskom workflow-u; nije uveden drugi writer ili kalkulator.

## Čuvanje i kompatibilnost

Uz već postojeći `VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED=1`, obični worker
proverava original i čuva izvorno vezan snapshot u novom `source_review` JSON-u.
SQL 168 je aditivni **lokalni predlog** za tu jednu kolonu, sa podrazumevanim
null za stare redove, bez backfill-a ili promena RLS/grantova. Normalni writer
ostaje isti `intake_documents.create_document`. API proverava ID posla i
originalni hash pre prikaza. Nerevidirano/bespredmetno poreklo ne dobija lažni
prikaz datuma. Model/OCR kvalitet nije potvrđen ovim JSON zapisom.

Stari S08 Office SQL predlog i njegov `source_provenance` stubac **nisu
prepisani**. Novi normalni snapshot nosi poreklo kao ugnježden objekat;
ne zauzima stubac koji raniji preflight očekuje odsutan. Office payload/guard
ostaju zatvoreni; novi `source_review` se ne šalje tom writer-u. Njegova šira
servisna kvalifikacija nije ovim ponovljena. Podrazumevana zastavica ostaje OFF.

Snapshot je ograničen na 64 predloga po vrsti uz vidljiv `truncated`, ne lažnu
potpunost; limit JSON-a 2 MiB pokriva i postojeće poreklo do 2.000 strana.
To su tehničke granice ovog lokalnog kandidata, ne nova pravna pravila.
Segmentirana putanja još ne proizvodi ovaj novi normalni review snapshot;
nedostajući pregled je izričito označen. Ne izvodi se tvrdnja o odsustvu rokova.

Izvršeno na Pythonu 3.11.15, sa lokalnim CA/tokenizer/analytics dvojnicima i
fail-fast mrežnom zaštitom opisanim u registru:

```text
python ../run_offline_checks.py --analytics-double -q tests/test_night01_summons.py tests/test_intake_classify.py tests/test_intake_extract.py tests/test_deadline_parser.py tests/test_n03_deadline_gates.py tests/test_n3_rocista.py tests/test_s1_rocista_otkazivanje.py tests/test_s08_provenance.py tests/test_s08_source_boundary.py
```

310 PASS, dva postojeća XFAIL FD2/FD6, exit 0. Nema novog SKIP/XFAIL.
Stvarni normalni API/worker/native PDF parser piše i ponovo čita source
snapshot; Auth/DB/Storage i slobodna ekstrakcija su eksplicitne zamene.
Brojači: 0 classifier model poziva, 1 lokalna free-text zamena, 0 novih pri
ponovljenom tick-u, 0 debit/vector efekata. Spoljna mreža: 0 dozvoljenih veza,
0 neočekivanih pokušaja u završnom testnom procesu.

Odvojeni PG17: 18 PASS (167 regresija + trajni JSON/RLS), nov sopstveni klaster,
potvrđeno čišćenje. Auth GUC i psycopg nisu GoTrue/PostgREST.
Browser `node frontend-v2-ng/tests/night01-summons.mjs`: datum 2030-03-15,
10:30, prostorija 2; „8 dana od prijema“, dostava nepotvrđena, kalendarski
datum nije izračunat; isti prikaz posle reload-a; 0 odluka/kalendarskih POST-ova.
Snimak pregledan. To je V2/HTTP sa dvojnicima, ne stručni prihvat.

## B4 granica

Objedinjeni stvarni Auth/PostgREST/PostgreSQL/browser tok nije izvršen.
Na ovom hostu postoji kvalifikovan PG17, ali nema Docker CLI-ja ni potvrđenog
aktivnog lokalnog GoTrue/PostgREST targeta. Postojeći r13 launcher zahteva
Linux/Ubuntu, non-root i Docker; ne falsifikuju se njegove provere. Stari S13
CI nije dokaz ove nove putanje/šeme. Potreban je odobren postojeći Ubuntu LAB
za tačan kandidat + 167/168 i proširen odgovarajući scenario; udaljeni CI nije
odobren ovim noćnim nalogom. B4 ostaje BLOCKED, a C može nastaviti nezavisno.
