# #10 — lokalna dopuna: jedan testni vlasnik i Gmail draft adapter

Rad počinje sa 29732d1627bd8db1ab6e3a8e78bbb939f96b0b23 / tree 7a55da17cb2082305cea533073ff4b94c4cd566c. Nema produkcionih promena, push-a, udaljenog CI-ja, modelskih ili Gmail poziva. Prethodni PASS dokazi ostaju na svojim izvorima.

## Korak 1 — serverski opseg

VINDEX_MATTER_OUTPUTS_TEST_USER_ID je jedan kanonski UUID, uz postojeći VINDEX_MATTER_OUTPUTS_ENABLED=1. Nema wildcard-a, liste, email/admin fallback-a ili LAB izuzetka. Nedostajuća/neispravna vrednost zatvara #10. Kontekst za druge korisnike vraća enabled=false; upis/preuzimanje 404 pre konstrukcije DB klijenta. Postojeće vlasništvo predmeta i kancelarijska/finansijska prava se dodatno proveravaju. Pravo se ponovo proverava i tokom predaje fajla/izvoza.

Početni real-ASGI/sintetički Auth/DB/Storage RED: 11 FAIL. Prva korekcija: 62 PASS / 2 FAIL; preostali EML GET poziv nije prosledio aktora novoj kapiji. Uska korekcija tog poziva daje 64 PASS / 0 SKIP/XFAIL, 18 postojećih upozorenja. Nula neočekivanih izlaznih poziva. Sačuvani CANARY-RED, CANARY-GREEN i CANARY-GREEN2 logovi/XML/network su u sestrinskom output10-evidence/pillow-exposure-20261222.

Komanda: kvalifikovani Python3.11.15, postojeći offline targeted.py launcher, tests/test_output10_canary.py, test_output10_word.py, test_output10_eml.py, test_output10_invoice.py, test_output10_draft_adapter.py. Ovo nije stvarni Auth/RLS/Gmail dokaz.

Povezana kompatibilnost: običan invoice zahtev bez output10 odobrenja ostaje na starom writer-u i kada je novi režim uključen za testnog vlasnika. Ranije je globalni flag preusmeravao sve takve zahteve. Postojeće eksplicitno odobrenje i finansijska prava nisu ublaženi. LAB launcher-i dobijaju tačno svog sintetičkog korisnika, bez zaobilaženja nove kapije.

Stvarni Benjaminov auth UUID nije tražen u produkcionim redovima niti upisan u repo. Operator će ga uneti direktno u privatnu konfiguraciju po odobrenju; do tada produkcija ostaje nepromenjena i novi režim zatvoren.
