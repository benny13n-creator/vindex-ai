# Night 01 C2 — nezavršen prijem

Početni commit `620c751b`. Postojeći sessionStorage nastavak postoji samo za
prijem u već otvoreni predmet. Ne postoji trajan sirovi obrazac novog predmeta.
Nije korišćena staging_memory (pravni nacrti), istorija pitanja ili druga queue.

Lokalni SQL170 predlog čuva jedan trenutni nezavršeni unos po korisniku,
bez stvaranja predmeta/klijenta/radnika. Invoker RPC je ograničen na postojeći
service_role; server određuje actor. RLS dopušta authenticated samo sopstveno
čitanje, nema direktnog pisanja. Referencirani poslovi moraju biti korisnikovi,
a predmet dostupan i bez tombstone-a. Auth/COI odluke, tokeni i neotpremljeni
File objekti ne čuvaju se. Napravljene su samo nullable/odvojene aditivne
lokalne šeme; ništa udaljeno nije menjano.

UI jasno navodi podržani sadržaj: naziv, ručni opis ili početni opis problema,
podaci postupka i već prihvaćeni poslovi. Predlog iz modela i izbor klijenta/
pravne potvrde pregledaju se ponovo. Sačuvani prijem se eksplicitno učitava,
ne prenosi se automatski na novi unos. Nema automatskog finalizovanja.
Version CAS odbija konkurentan overwrite, isti sačuvani payload nakon izgubljenog
odgovora ne pravi novu verziju. Nepotvrđen upis zahteva readback pre ponavljanja.

## Izvršeno

- `python ../run_offline_checks.py --analytics-double -q tests/test_night01_draft.py`: RED 404, zatim PASS. Server writer actor iz sesije; nepodržani token field 422; nikakav matter writer nije pozvan.
- `python -m pytest -q tests/test_night01_fields_postgres.py --tb=short -p no:cacheprovider` uz owned NIGHT01_RUNTIME/PG_BIN: 21 PASS, PG17/RLS. Sveža konekcija vidi isti payload/verziju; replay, CAS konflikt, tuđi job i RLS provereni, nema novog predmeta. Prvi PG RED (kanonski text/uuid tip) je sačuvan, ispravljeni su samo cast-ovi.
- `node frontend-v2-ng/tests/night01-draft.mjs`: PASS kroz stvarni V2, HTTP/Auth/DB dvojnici. Refresh i odlazak na drugi predmet ne gube sačuvan unos; eksplicitno vraćen isti upload job; 503 ne menja sačuvani unos; finalni predmet nije nastao. Snimak C2-resumed.png pregledan.

Privatni dokazi: C2-RED.txt, C2-api.txt, C2-PG-RED.txt,
C2-PG-GREEN.txt, C2-browser-final.txt, C2-regression.txt,
evidence/C2-browser. PostgreSQL klaster je ugašen i njegov sopstveni data
folder uklonjen. Direktni SQL/Auth GUC nisu GoTrue/PostgREST; objedinjeni
servisni dokaz ostaje B4 BLOCKED. Ne postoji produkcioni prihvat/migracija.
