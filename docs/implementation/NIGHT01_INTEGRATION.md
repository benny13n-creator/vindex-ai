# Night 01 C5 — integrisani lokalni obim

Početni C5 commit `49986e88`. Izvršeno je 290 PASS i dva postojeća N03 FD2/FD6
XFAIL (nisu PASS). Nezavisni originali očekivanja iz A4 ostaju nepromenjeni.

Komanda: `python ../run_offline_checks.py --analytics-double -q tests/test_night01_confirmed_fields.py tests/test_night01_source.py tests/test_night01_summons.py tests/test_night01_taxonomy.py tests/test_night01_draft.py tests/test_night01_search.py tests/test_night01_original_duplicate.py tests/test_s08_provenance.py tests/test_s08_source_boundary.py tests/test_case_assimilation.py tests/test_ocr001_finalizacija.py tests/test_n03_deadline_gates.py tests/test_ns3_n05_klijent_veza_smart_intake.py tests/test_ns3_n12_pretraga_tombstone.py tests/test_intake_e2e_restart.py tests/test_osb002_solo_tok.py tests/test_wave11_release_identity.py tests/test_bu002_search_schema_contract.py --tb=short`.
Exit 0, mreža 0 (60f50ea25580401486fcb44f60750d31).

Prvi prošireni prolaz: 2 FAIL/261 PASS/2 XFAIL, C5-regression.txt sačuvan.
Problem: legacy schema fixture nema novu RPC i daje prazan MagicMock odgovor.
Sada eksplicitno modeluje odsutnu RPC. Produkcioni search zadržava raniji owner
read samo za tačan PGRST202/42883 (odsutna funkcija); greška konekcije/auth ili
kolone ne pokreće fallback. UI izričito prikazuje da normalizacija nije dostupna.
33 ciljane compatibility provere PASS, zatim gornji ceo pogođeni skup PASS.
Ovo dopunjava C3 granicu: bez SQL171 stara pretraga radi, uz upozorenje; nije
potvrđena normalizacija niti lažan prazan rezultat. Sâm SQL171 nije menjan.

Browser: `node frontend-v2-ng/tests/<ime>.mjs` za night01-fields, source,
summons, taxonomy, draft, search, duplicate, integrated — osam PASS.
HTTP/Auth/DB/Storage su dvojnici. Integrisani tok koristi dva korisnika,
odvojene poslove istih bajtova, nov browser context bez prethodne memorije,
server readback istog nezavršenog prijema; B ne čita A niti nasleđuje njegov unos.
Actual native PG17/RLS proof: C4-PG.txt 23 PASS, raw SQL167–172 neizmenjen.
Ne izjednačavati ova dva dokaza sa GoTrue/PostgREST servisnim tokom.

Legacy `live-api` 49/49, `live-nov-predmet` 41/41,
`live-rocista-pretraga` 38/38, `live-prijem` 53/53.
Prvi prijem browser 52/53 (C5-live-prijem-RED.txt): nova dostava istih bajtova
sada traži izričitu potvrdu. Test je dodao taj klik, zadržao dva različita
receipt/job ID-a, isti original i sve stare assertions (nema weakening-a).
Fixture provere originala/receipt potvrda dodatno su vezane za vlasnika i job,
umesto jednog globalnog testnog receipt poređenja.

## Ručno pokretanje bez tajni

Radni direktorijum: ovaj izolovani repository (`night-01-scan-intake/repository`).
Preduslovi: postojeći Node i Playwright/Chromium iz lokalnog node_modules junction-a.
Nema npm install-a niti mrežnih preuzimanja. Na ovom računaru komanda je proverena:

```powershell
node frontend-v2-ng/tests/night01-manual.mjs
```

`LOCAL_SYNTHETIC_READY http://127.0.0.1:<port>/api/__night01` je znak uspeha.
Otvoriti adresu iz izlaza, kliknuti sintetički A; preuzeti ponuđeni testni PDF,
otpremiti ga i proveriti stranu 2 / polja. Za prijem u nastajanju izabrati Nov
predmet, uneti naziv/napomenu/postupak, Sačuvaj, osvežiti i Učitaj sačuvani prijem.
Drugi testni identitet se bira na početnoj lokalnoj adresi (najlakše druga
privatna browser sesija); nikad produkciona prijava ili pravi podaci.
Ctrl+C gasi samo taj server. Ponovni start pravi novu sintetičku memoriju;
ne resetuje postojeće probe na drugim portovima. Manifest je runtime/manual-*/manifest.json.

`node frontend-v2-ng/tests/night01-manual.mjs --check`: stvarni lokalni browser
otvara entry i postojeći V2. PASS i zatvaranje servera/browsera; bez spoljnih veza.
Ovaj ručni server je SVESNO HTTP/Auth/DB dvojnik, ne stvarni servisni B4 dokaz.
Nema produkcionih testnih ruta niti uklanjanja stvarne autentikacije.

B4 ostaje konkretan BLOCKED: Windows host nema Docker/GoTrue/PostgREST za
postojeći Ubuntu r13 launcher. Ne pravi se novi target niti koristi produkcija.
D2 nije dozvoljeno otvoriti dok A–C nemaju kompletan traženi dokaz.
