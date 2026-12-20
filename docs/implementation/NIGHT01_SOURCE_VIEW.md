# B2 — izvor uz polje

Na checkpoint-u f0891fe2 lokacija se prikazivala samo kao tekst. Visoka
pouzdanost nije bila dokaz verifikacije; taj deo je već ispravljen u B1.
Sačuvani RED: ne postoji „Prikaži stranu 2 originala“. Prvi pokušaj sa PDF
iframe-om uhvatio je drugu rupu: URL postoji, ali prikaz ne završava load.
Taj pokušaj nije prihvaćen kao dokaz.

Postojeći GET originala i novi read-only GET
`/api/smart-intake/jobs/{job_id}/original/pages/{page}` koriste isti reader:
posao vlasnika → aktuelno pravo na predmet → original iz postojećeg Storage
puta → SHA-256 → ponovna provera prava. PNG put zatim lokalno renderuje stranu
i **još jednom** proverava pravo pred predaju. Ne poziva OCR/model, ne menja
original, izvod ili potvrdu. Koristi postojeći PyMuPDF. Nov servis nije uveden.

V2 prikazuje dugme samo za stranu iz vezanog porekla istog posla i potvrđenog
spiska strana. Potvrđuje izvorni otisak i broj strane iz odgovora, kao i SHA
primljenog PNG-a. Slika mora uspešno da se dekodira pre poruke uspeha. Raniji
prikaz se uklanja pre novog pokušaja. Nema tokena u URL-u; response je private,
no-store. Prazno/nepouzdano poreklo, ručna ispravka i NOT_LOCATED ne dobijaju
izmišljenu stranu ili isečak. Ako bbox ne postoji, prikazuje se cela strana uz
izričito upozorenje da polje nije posebno označeno. Otvaranje nije potvrda.

Render limit: preuzeti postojeći maksimum originala 25 MiB, najviše 2.000
strana kao u postojećem evidencionom ugovoru; dodatni tehnički raster limit
16 miliona piksela, pre alokacije, približno 64 MB za četvorokanalni raster.
Skala 1,25 je pregled, ne OCR kvalitet. Te vrednosti nisu novi proizvodni kanon.
Prekoračenje daje vidljiv neuspeh i mogućnost preuzimanja originala.

Izvršeno: `python ../run_offline_checks.py --analytics-double -q
tests/test_night01_source.py tests/test_s08_source_boundary.py
tests/test_s08_provenance.py`; normalne API rute sa naslednim Auth/DB/Storage
dvojnicima, stvarni PDF parser/render i provera opoziva tokom renderovanja.
Za Windows pytest temp koristi se nov sopstveni direktorijum, ne prethodno
nedostupan globalni pytest-of-Benny. Prvi rezultat 20 PASS/3 ERROR zbog tog
temp-a je sačuvan, ne proglašen greškom programa.

`node frontend-v2-ng/tests/night01-source.mjs` koristi stvarni V2 browser i
eksplicitni HTTP/Auth dvojnik. Proverava prikazane piksele, hash mismatch,
tuđ source ID i nepotvrđen pogrešan broj. `B2-page2-pixels.png` je pregledan;
poznat sintetički tekst suda i P 123/26 vide se na drugoj strani. Ovo nije
potvrda stvarnog Auth/PostgREST lanca, sken/OCR kvaliteta ili stručnog prihvata.
