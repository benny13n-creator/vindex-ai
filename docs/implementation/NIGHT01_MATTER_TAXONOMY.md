# Night 01 C1 — odvojeni podaci predmeta

Osnovica ove jedinice `22b13e4b`. Staro `tip` ostaje sačuvano. Novi eksplicitni
podaci nisu prava niti zamena globalnog RBAC-a. JSON katalog je isti izvor za
API i browser fixture. Nije uvedeno automatsko određivanje pravnog postupka.
Parnični tužilac/tuženi ne prenose se na drugi postupak. Nepotpuni par ime/uloga
se odbija; novi B nema nijedan podatak naše stranke iz A.

SQL169 je lokalni aditivni predlog, bez backfill-a. Čuva 167 writer i njegov
owner/ACL, proverava tačan prethodni body/config/effective ACL pre zamene.
PG negativna kontrola dodatnog PUBLIC EXECUTE odbija ceo SQL bez promene
funkcije ili kolona. Nepartnični predmet odbija PLD publikaciju sa PT422.
Nijedna migracija nije primenjena na udaljenu bazu.

## Izvršeni dokaz

- `python ../run_offline_checks.py --analytics-double -q tests/test_night01_taxonomy.py tests/test_night01_confirmed_fields.py tests/test_ns005_t2_nov_predmet.py tests/test_vcr001_t02_carobnjak_api.py tests/test_ocr001_finalizacija.py tests/test_ns3_n05_klijent_veza_smart_intake.py`: 47 PASS, exit 0, nula spoljnih pokušaja. RED pre izmene sačuvan (2 FAIL).
- `python -m pytest -q tests/test_night01_fields_postgres.py --tb=short -p no:cacheprovider` sa sopstvenim NIGHT01_RUNTIME/PG_BIN: 20 PASS, fresh PG17/RLS, owned cleanup. Auth GUC/SQL transport su zamene, nisu GoTrue/PostgREST.
- `node frontend-v2-ng/tests/night01-taxonomy.mjs`: PASS; pregledani C1-matter-A/C1-clean-B snimci, HTTP/Auth/DB dvojnici.
- `node frontend-v2-ng/tests/live-nov-predmet.mjs`: 41/41, exit 0.

Privatni artefakti su u sestrinskom night-01-scan-intake direktorijumu:
C1-RED.txt, C1-regression.txt, C1-PG.txt, evidence/C1-browser,
C1-legacy-browser.txt, C1-baseline-legacy-browser.txt,
C1-transport-diagnostic.txt, C1-legacy-browser-GREEN.txt.

## Precizna granica browser regresije

Stari test sa praznim TCP resetom: kandidat 40/41, osnovica adb211ec 41/41.
Dodatno instrumentisanje kandidata dokazuje 1 JavaScript fetch, a 3 fizička
POST pokušaja na browser transportu. To nije tri aplikaciona retry-a.
Stari test dozvoljavao je do 2 POST-a i nije razdvajao te granice.
Nedovršen HTTP odgovor sada određuje proverljivu granicu posle primljenog
zahteva i započetog odgovora. Očekivanje je pooštreno na tačno 1 fetch i 1 POST;
poruka nepoznatog ishoda, sačuvan unos i zabrana ponavljanja ostaju.
Prazan reset i njegov RED nisu obrisani niti predstavljeni kao dokaz DB commit-a.
Produkcioni fetch/retry put nije menjan radi ovog testa.

Stvarni ceo servisni lanac i OCR kvalitet ostaju izvan ovog lokalnog dokaza.
