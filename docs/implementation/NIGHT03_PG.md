# NIGHT03 — PG preskoci

Četiri node-a iz Python 3.11 CI-ja na bd7a imaju zajednički razlog: klaster 55434 nije podignut, kod 1. Child stderr nije sačuvan; konkretan istorijski razlog tog koda nije moguće pouzdano rekonstruisati iz postojećeg loga. Byte-identični test/launcher/workflow na main-u ili ranijem zelenom SHA-u to ne razjašnjavaju sami po sebi.

Kontrolisani lokalni RED pokazuje da postojeća fixture pretvara neuspeh starta u Skip (B-RED, 1 FAIL). Nova fixture zahteva prethodno nezauzet port, svoj temp, FAIL sa scrub-ovanim stdout/stderr i provereno uklanjanje sopstvenog klastera. Isti failure oracle je GREEN (B-GREEN, 1 PASS), bez oslabljenog očekivanja.

Tačna četiri originalna node-a izvršena su na stvarnom PG17: B311 i B313 po 4 PASS / 0 SKIP, originalni assert-i nepromenjeni, cleanup potvrđen. Python 3.11.15 i 3.13.12 su postojeći lokalni runtime-i; nisu CI Linux 3.11.18/3.13.18. Node skup i source/patch identiteti su u night-03/evidence/B311/manifest.json i B313/manifest.json.

Status: LOCAL_TARGETS_PASS, HISTORICAL_START_REASON_NOT_RECOVERABLE, UBUNTU_REVALIDATION_NOT_RUN. Nova CI verzija više ne može taj neuspeh prikazati kao preskok. Nema tvrdnje o potpunom GATE B PASS-u dok nije izvršena aktuelna Ubuntu provera; ostali nezavisni zadaci se nastavljaju.

## Dodatni production-container preduslov

Završni pregled je utvrdio poseban slučaj: production full-suite je u `python:3.11-slim` root kontekstu, dok postojeći workflow zajednički klaster već podiže kao OS korisnik postgres. Stari testni helper je sopstveni initdb poziv ipak slao kao root. To nije objašnjenje četiri istorijska nonroot Ubuntu3.11 preskoka; njihov stderr i dalje nedostaje.

`B-root-RED.log` kontrolisano emulira POSIX UID0 i beleži stvarni konstruisani argv: stari helper ne spušta privilegije. Nova test-only korekcija koristi postojeći `su`/postgres nalog iz istog workflow-a i čuva tačne argumente preko POSIX quoting-a. Root fixture dobija samo svoj novi namespace direktno u `/tmp`, chown samo tog novog direktorijuma, pa provereni down/purge i cleanup samo njega; ne menja pytest roditeljske direktorijume, produkcioni launcher ili prava aplikacije. Nedostajući nalog/su ili root target su FAIL pre subprocess-a.

Pozitivni quoting/privilege-drop oracle i tri negativna preduslova zajedno sa postojećim named-execution testovima daju po17PASS na3.11/3.13 (`B-root-GREEN-*-owned.log`). To su kontrolisani metadata/argv testovi, **nisu stvarni Linux root/initdb PASS**. Prvi pogrešan lokalni default temp pokušaj je sačuvan kao PermissionError, potom korišćen sopstveni eksplicitni basetemp bez izmene očekivanja. Novi čisti programski checkpoint i pogođene native/pune regresije beleže se u konačnom indeksu. Stvarni Ubuntu root/nonroot i GoTrue/PostgREST prihvat ostaju obavezni u odobrenom CI-ju.

