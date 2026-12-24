# NIGHT03 — PG preskoci

Četiri node-a iz Python 3.11 CI-ja na bd7a imaju zajednički razlog: klaster 55434 nije podignut, kod 1. Child stderr nije sačuvan; konkretan istorijski razlog tog koda nije moguće pouzdano rekonstruisati iz postojećeg loga. Byte-identični test/launcher/workflow na main-u ili ranijem zelenom SHA-u to ne razjašnjavaju sami po sebi.

Kontrolisani lokalni RED pokazuje da postojeća fixture pretvara neuspeh starta u Skip (B-RED, 1 FAIL). Nova fixture zahteva prethodno nezauzet port, svoj temp, FAIL sa scrub-ovanim stdout/stderr i provereno uklanjanje sopstvenog klastera. Isti failure oracle je GREEN (B-GREEN, 1 PASS), bez oslabljenog očekivanja.

Tačna četiri originalna node-a izvršena su na stvarnom PG17: B311 i B313 po 4 PASS / 0 SKIP, originalni assert-i nepromenjeni, cleanup potvrđen. Python 3.11.15 i 3.13.12 su postojeći lokalni runtime-i; nisu CI Linux 3.11.18/3.13.18. Node skup i source/patch identiteti su u night-03/evidence/B311/manifest.json i B313/manifest.json.

Status: LOCAL_TARGETS_PASS, HISTORICAL_START_REASON_NOT_RECOVERABLE, UBUNTU_REVALIDATION_NOT_RUN. Nova CI verzija više ne može taj neuspeh prikazati kao preskok. Nema tvrdnje o potpunom GATE B PASS-u dok nije izvršena aktuelna Ubuntu provera; ostali nezavisni zadaci se nastavljaju.

