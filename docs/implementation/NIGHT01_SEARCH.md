# Night 01 C3 — srpska pretraga

Početni commit `1cd83359`. Postojeći vlasnički globalni search predmeta čitao
je samo naziv/opis ilike. Isti endpoint sada koristi jednu read-only SQL RPC
171: actor dolazi iz get_current_user, invoker i zatvoren EXECUTE, bez proširenja
prava. SQL filtrira vlasnika/tombstone pre ograničenja. Drugi tipovi pretrage
nisu menjani. Ne interpolira se korisnički filter niti se preuzima cela baza.

Ćirilica/latinica, č/ć/š/ž/đ i formatni separatori se normalizuju za pretragu.
Godina se NE nagađa/proširuje (postojeći normalize_case_number takođe čuva godinu).
Ovo nije novi ključ identiteta ili automatsko spajanje. Dva suda/ista oznaka
vraćaju dva ID-a sa brojem i sudom u preview-u; original ostaje neizmenjen.
Bez SQL171 pretraga predmeta je izričito nepotpuna, nije lažna nula.

- `python ../run_offline_checks.py --analytics-double -q tests/test_night01_search.py tests/test_search.py tests/test_ns005_t5_rocista_pretraga.py`: 36 PASS, exit 0, mreža 0. Namenski RED sačuvan u C3-RED.txt.
- `python -m pytest -q tests/test_night01_fields_postgres.py --tb=short -p no:cacheprovider`: 22 PASS nad novim PG17/RLS i owned cleanup; stvarni SQL potvrđuje ista pravila za sve varijante, tuđi vlasnik i tombstone ne izlaze, direct authenticated RPC zabranjen.
- `node frontend-v2-ng/tests/night01-search.mjs`: PASS kroz normalni V2; HTTP/Auth/DB dvojnici (nisu PG/Auth dokaz).

Fixture-i su usklađeni sa novim RPC read ugovorom, kontrole vlasnika/pada ostaju.
Prvi regresioni wrapper imao je 36 test PASS, ali exit 1: stari unauth test
pokušava audit mrežu. Na neizmenjenom adb211ec isti pojedinačni test daje PASS
ali isti audit network-denial i exit 1. Test sada eksplicitno koristi lokalni
audit transport i potvrđuje jedan audit insert uz isti HTTP401, bez produkcione
promene audita. Početni rezultat i baseline ostaju C3-regression-GREEN.txt i
C3-baseline-auth-audit.txt; završni je C3-regression-final.txt.

Privatni PG/browser logovi C3-PG.txt/C3-browser.txt; mrežni dokaz
6418ad16ecae456783689d5baec0b46e. Nema udaljenih migracija, stvarnog izvora,
servisnog Auth/PostgREST prihvata ili produkcionog PASS-a.
