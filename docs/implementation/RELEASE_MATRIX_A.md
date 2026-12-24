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

## A2–A7 — završna lokalna predaja

| Kapija | Stanje / dokaz |
| --- | --- |
|A2 bootstrap|PASS_LOCAL; hash-pin84.1.0 u disposable3.11/3.13; po3 nove guard provere. NIGHT02_DEPENDENCIES.md.|
|Security release|BLOCKED: Pillow fix neobjavljen; pypdfCVE-2026-156183 obuhvata poslednji7.4.2. Audit oba profila exit1.|
|A3 review|PASS_LOCAL prenesen samo po dokazanoj byte-jednakosti; stvarni povezani novi tok NOT_RUN. NIGHT02_A3_REVIEW.md.|
|A4 finansije|Prethodni native40/40 očuvan; novi readonly10slučajeva po Pythonu; ROUNDING_POLICY_PENDING. NIGHT02_A4_FINANCE.md.|
|A5 četiri izlaza|983/983 po interpreteru na8e1fc500,0skip/xfail, source unchanged, external0. Nije stvarni povezani servisni PASS.|
|A6 servisi/CI|NOT_RUN/0od2; novi Docker probe nije potvrdio daemon; NIGHT02_A6_SERVICES_CI.md i mapa12poslova.|
|Gmail/Bojan|REAL_GMAIL_NOT_RUN / LAWYER_ACCEPTANCE_NOT_RUN; odvojeni vodič/rubrika, bez kontakta i OAuth-a.|
|A7 schema/rollout|Prethodni33/33pre/posle restore dokaz sačuvan; relevantan restore kod/rawSQL i runbook byte-identični a78. Bez ponavljanja neizmenjene probe.|

Postojeći rollout: output10-release/sql-manifest.json, metadata_preflight.sql,
postconditions.sql i179_RECOVERY.md. Canonical service_schema traži audit090 posle043;
176/179 samo LAB, preflight mora odbiti neočekivan ACL/katalog/nekonzistentne veze.
Target/owner/operator/backup/restore i računovodstvena odluka ostaju zaseban prihvat.
CODE_OFF ne rešava ordinary/recurring: bez179 upis staje503. Stari binarni kod
posle179 nije bezbedan rollback za izdavanje; safe-stop, očuvanje zapisa i kompatibilan
forward fix, nikad automatski DELETE ili vraćanje broja. Nema produkcionog SQL-a.

**NO_GO** za traženje pune12-job release kvalifikacije dok nema bezbednih zavisnosti.
Tehnički launcher spreman je za zasebno odobren ciljani servisni dokaz, ne za izdanje.
Objedinjeno buduće odobrenje mora imenovati konačni SHA/tree paketaA, nepromenjeni
main139d, postojeću PR135granu, zero-cost/RenderOFF preflight i tačno dogovorene
poslove. Ovde nema takvog odobrenja; NOT_PUSHED/REMOTE_CI_NOT_RUN/NOT_MERGED/
NOT_DEPLOYED/NO_ACTIVATION/NO_NEW_COST. PaketB iC počinju nezavisno od potvrđenog
main-a, bez ovog blokiranog aplikacionog kandidata.

Završno:983/983 na8e1fc500 i dodatnih73/73 ranijih #1–9 ugovora; svi kasniji A
commitovi menjaju samo dokumentaciju. Lokalni CI-equivalence/Semgrep/Security
izveštaji starog merge-a nisu preimenovani u nove. Odobrenje za10494951 je
iskorišćeno i ne prenosi se. Novi review identitet i svaki manifest hash su u
night-02/FINAL.json; puna tri-paketa predaja je VINDEX_NIGHT_WAR_ROOM_02_REPORT.md.

Poslednji review cele PR delte prema main-u našao je četiri nasleđena blank-EOF
nalaza (tri stara MD i test_output10_canary.py). Uklonjen je samo završni prazni red;
Python AST i svi preostali bajtovi su identični. A-EOF-REVIEW.json čuva heševe;
15/15 pogođenih canary testova ponovo prolazi na oba Pythona na6d7bf438. Zato
posle8e1 postoji i taj EOF-only test diff, ne samo docs-only. Nema ponavljanja celog
983 skupa za identičan izvršni test sadržaj. git diff --check prema main-u sada0.
