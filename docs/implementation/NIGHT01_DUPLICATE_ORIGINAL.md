# Night 01 C4 — original i nova dostava

Početni commit `a9925e8c`. V2 traži vlasničku hash proveru nakon replay readback-a,
a pre enkripcije/Storage/enqueue. SQL172 daje samo boolean za dostupne originalne
bajtove istog vlasnika, bez identiteta tuđih redova. Tombstone i izgubljen pristup
predmetu isključuju prethodni original. Neizvesna DB provera ne zakazuje novu obradu.
Legacy/API i email prijem ugovori nisu izmenjeni niti ovaj checkbox daje email pravo.

Isti receipt i isti bajtovi vraćaju isti posao. Novi receipt istih bajtova dobija
odbijen prijem sa upozorenjem, bez job_id i bez novog efekta. Eksplicitna korisnička
potvrda nove dostave dozvoljava novi receipt/posao, umesto tihog hash spajanja.
Drugi bajtovi istog naziva prolaze i kad daju isti PDF tekst. Forma resetuje
checkbox po zahtevu. Ne porede se izdvojeni tekst ili model output.

Ovo je pre-admission upozorenje, ne novi globalni deduplikacioni ključ i ne
obećanje exactly-once između dva istovremena RAZLIČITA poslovna receipt-a.
Kanonski UNIQUE receipt ključ ostaje autoritet za ponovljeni isti događaj.
Nije menjana politika naplate, original niti Office lifecycle.

## RED / GREEN

Prvi pokušaj C4 testa nije dokaz kvara: stari SOLO Storage dvojnik nema info()
za receipt metadata i test staje pre kriterijuma. Taj rezultat je sačuvan.
Dopunjen je samo testni Storage adapter (immutable objekat+metadata+404),
kao i ispravna sync staticmethod sonda stvarnog extractor poziva.
Na neizmenjenom adb211ec zatim je izvršen isti popravljeni test: potvrđeni
C4-confirmed-baseline-RED.txt pada baš jer novi receipt istih bajtova daje ok=true.

`python ../run_offline_checks.py --analytics-double -q tests/test_night01_original_duplicate.py tests/test_n02_ocr_memorija.py tests/test_intake_phase0.py`:
41 PASS, exit 0, mreža 0 (9e3fbf560110495baedaed8ef25e1525).
Prvi normalni prihvat → stvarni worker i PDF read jednom, lokalni model adapter
jednom. Isti receipt i novi receipt istog originala → worker nema novi posao,
0 dodatnih read/OCR boundary/model poziva, 0 novih objekata/naplata/poslova.
Poređeni su stvarni brojači i sačuvane liste; nisu upisane konstantne nule.
Test posebno proverava novu dostavu, novu verziju istog teksta, drugo ime,
privatnost prema B i DB nedostupnost. Auth/DB/Storage su lokalni dvojnici;
provenance fixture uid-A nije produkcioni UUID identitet.

`python -m pytest -q tests/test_night01_fields_postgres.py --tb=short -p no:cacheprovider`:
23 PASS u svežem owned PG17/RLS, bez tuđeg hash upozorenja, bez tombstone-a,
bez direct authenticated RPC prava; cleanup potvrđen.
`node frontend-v2-ng/tests/night01-duplicate.mjs`: V2 PASS, servisni dvojnici.
Privatni logovi C4-api-GREEN.txt/C4-regression.txt/C4-PG.txt/C4-browser.txt.
Nema plaćenog OCR/model poziva, mrežnog izvora ili udaljene migracije.
