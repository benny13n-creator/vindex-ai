# NIGHT WAR ROOM 02 — paket A

## A1 — polazište, 23.12.2026.

GitHub read-only potvrda: main/base `139d5e22003c68c4dc7c7c23b29dc5b20ec605d0`;
PR #135 Draft head `1049495146b5131b12cf7f273ff640508f225f83`, merge
`6d11063201ec92e5da4556af228d335458ca01ee`. Lokalni početak je čist
`a78de2a743d773ea880d8b1cfd3d3753501506df`, tree
`8d0673d5ad3a6d4e922d73254883972be294d546`.

[CI_RECOVERY](NIGHT01_OUTPUT10_CI_RECOVERY.md) sadrži svih 12 poslova i linkove:
9 SUCCESS / 3 FAIL važi samo za stari merge checkout, ne za ovaj kandidat.
Servisni FAIL: prerano zadovoljen tekstualni marker i jednokratna provera kontrole;
kontrolisane browser barijere daju 2 EXPECTED_RED + 2 GREEN. Istorijski raspored
nije sačuvan. Runtime FAIL: stabilni pogled fixture kataloga izgubljen pri zameni
rečnika; isti API/fixture slučaj na main-u prolazi, stari kandidat pada, korekcija
prolazi bez dodavanja reda u assertion. Dependency FAIL ostaje zaseban.

Lokalni 980/980 na 3.11/3.13 pripadaju programu `13dea7e0`; a78 je docs-only.
Native 40/40 je na `d9084778`, uz byte-identičan finansijski runtime na a78.
Auth/SQL transport dvojnici nisu GoTrue/PostgREST dokaz. Novi 12-job CI i dva nova
stvarna servisna ciklusa NOT_RUN. Prethodne manifest datoteke ostaju u
`output10-evidence/service-ci-10494951-20261223`, bez menjanja RED dokaza.

Delta a78 prema 1049: pypdf pin; LAB browser/readback i bezbedna projekcija dokaza;
testni finansijski katalog i regresije; dokumentacija. Produkcioni routers/shared,
SQL, frontend, service worker, workflow i security politika su identični.

Status A1: PASS (rekonstrukcija i mapa dokaza), ne CI_PASS. Novi posao na Ubuntu
mora izvršiti puni Bojan OCR čvor i oba kompletna servisna ciklusa; standardni
suite taj čvor ranije preskače zbog odsutnog OCR-a.

Bez push-a, CI-ja, merge-a, deploy-a ili aktivacije. Sledeće A2: aktuelni advisory
inventar i lokalni bootstrap; prethodni audit nije dokaz novih advisory-ja.
