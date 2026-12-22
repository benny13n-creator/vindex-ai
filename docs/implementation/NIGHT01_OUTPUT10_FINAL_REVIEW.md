# #10 — izvršena implementacija, servisni prihvat i blokada izdanja

## Identitet

- Base/main: `139d5e22003c68c4dc7c7c23b29dc5b20ec605d0`.
- Testirani/pushovani PR HEAD: `b7ff772253c79ec0154f2c73c82111605404b1fc`, tree `2a0d49ba50018d516578e81d7b07d7c4a35584fc`.
- Stvarni GitHub merge checkout: `c7e2627df99b8146ae74e3984becea57c2e52d70`; roditelji su tačan base i head.
- [PR #135](https://github.com/benny13n-creator/vindex-ai/pull/135) ostaje Draft.
- Lokalni program: `611aff2b5fd74ae107639143b203d7d499b6ca23`, tree `861888684ac9966d494fc1205d3c1e896a7d7f63`; PR head dodaje samo četiri dokumenta, programski blobovi su jednaki.
- Ovaj završni dokument i prateća evidencija su lokalna dokumentaciona delta posle testiranog head-a. Nisu novi CI dokaz niti automatsko ovlašćenje za izdanje preko crvene kapije.

## Izvršenje

| Kapija / izlaz | Ishod | Dokaz i granica |
|---|---|---|
| GATE1, svih 62 početne kategorije | PASS_LOCAL | 61 content reader + obavezan legacy-original guard; šest parent/entity putanja. Scope matrica zadržava sve početne kategorije, bez proizvoljnih opcionih isključenja. |
| Nezavisan ZIP oracle | PASS_LOCAL | 73 JSON kategorije, 95 identiteta/zapisa, četiri originala; tačna polja/verzije/bajtovi/hash-evi, A/B/Y izolacija, nedostajanje/jednako brojna zamena obaraju proveru. |
| Pogođene regresije | PASS_LOCAL | 691 PASS, 0 SKIP/XFAIL, 25 postojećih upozorenja, čist nepromenjen source i 0 neočekivanih izlaznih poziva. |
| V2 ZIP provere | PASS_LOCAL | Šest čistih stvarnih Chromium/HTTP scenarija: običan/gzip po jedan download; hash/dužina/skraćen/nepotvrđen po nula. Auth/DB/Storage dvojnici su imenovani. |
| Word na memorandumu | PASS_REAL_SERVICES_DECLARED_SCOPE | Oba stvarna ciklusa: sačuvana revizija 2, napomena, OOXML/header/footer/logo/prelom/latinica/ćirilica. Nema promene nacrta samim izvozom; stručni vizuelni prihvat nije obavljen. |
| Nacrt s istim DOCX-om | PASS_TEST_ADAPTER | Oba ciklusa: eksplicitan primalac, MIME create/read witness i identični bajtovi priloga; 0 slanja. Ovo nije pravi Gmail. |
| Faktura / izveštaj | PASS_REAL_SERVICES_DECLARED_SCOPE | Pregled pre odobrenja bez fakture; 2400.90 RSD, dve stavke. Nezavisna DB konekcija vidi commit pre zadržanog odgovora, zatim SIGKILL samo API-ja, restart i dva paralelna replay-a; isti ID/broj, jedna faktura, jedan audit, bez siročeta. PDF/CSV odgovaraju zapisu. |
| Potpuni deklarisani spis | PASS_REAL_SERVICES_DECLARED_SCOPE | Isti predmet u oba ciklusa, četiri kanonska originala i nezavisna provera svih ZIP članova/bajtova/hash-eva. Puna neprazna matrica svih kategorija je zaseban GATE1 dokaz sa dvojnicima, nije predstavljena kao neprazan real-service fixture. |
| GATE2 i čišćenje | PASS, 2/2 | Stvarni GoTrue, PostgREST, PG17.6/RLS, Storage, API i V2; 11 imenovanih koraka + OFF po ciklusu. Sopstveni prvi resursi uklonjeni pre drugog; završno uklonjena oba privatna direktorijuma. |
| SQL 176 | PASS_LAB_ONLY | 12 stvarnih PG17/catalog/ACL provera i kanonski bootstrap. Produkciono nije primenjen; 174–176 ostaju zasebna buduća odluka. |
| Novi režim OFF | PASS_DECLARED_SCOPE | Pokretanje bez novih SQL/tajni i bez novog rada; produkciona konfiguracija nije menjana. |

GATE1 izvršenje: `C:/Users/Benny/miniconda3/envs/vindex_py311/python.exe -X utf8 ../output10-evidence/executable-readers/frozen_gzip_check.py`, koji poziva verzionisani `scripts.output10_lab.check --output ../output10-evidence/gzipq --tokenizer-cache <postojeći odobreni lokalni cache>`. Wrapper i manifest čuvaju tačnu putanju/prazan source; nema preuzimanja tokenizer-a.
GATE2 komande iz postojećeg `.github/workflows/night01-output10.yml`: `python -m scripts.output10_lab.services preflight --head <HEAD> --base <BASE>`, zatim `run`, uvek `cleanup`, pa `verdict` sa istim argumentima; dva čista ciklusa u jednom poslu, [stvarni ciljani posao](https://github.com/benny13n-creator/vindex-ai/actions/runs/51041075339/job/157589109440).
Nema novog servisa, paralelnog writer-a, generičkog database dump-a ili širokog novog prava.

## CI na istom integrisanom checkout-u

| Posao | Ishod | Rezultat |
|---|---|---|
| [pytest (Python 3.11)](https://github.com/benny13n-creator/vindex-ai/actions/runs/51041075442/job/157589109105) | PASS | 16.053 PASS / 189 SKIP / 2 XFAIL; 13 subtestova |
| [pytest (Python 3.13)](https://github.com/benny13n-creator/vindex-ai/actions/runs/51041075442/job/157589109915) | PASS | 16.053 PASS / 189 SKIP / 2 XFAIL; 13 subtestova |
| [Build production image and boot-check it](https://github.com/benny13n-creator/vindex-ai/actions/runs/51041075329/job/157589197757) | PASS | Stvarno izvršeno |
| [Import app + full suite on production Python (3.11)](https://github.com/benny13n-creator/vindex-ai/actions/runs/51041075329/job/157589198212) | PASS | 16.165 PASS / 87 SKIP / 2 XFAIL; 13 subtestova + 67 OCR PASS |
| [Byte-compile on production Python (3.11)](https://github.com/benny13n-creator/vindex-ai/actions/runs/51041075329/job/157589198471) | PASS | Stvarno izvršeno |
| [sast-full](https://github.com/benny13n-creator/vindex-ai/actions/runs/51041075359/job/157589109721) | PASS | 1977 nalaza; delta pregledana |
| [dependency-scan](https://github.com/benny13n-creator/vindex-ai/actions/runs/51041075359/job/157589109814) | FAIL | Pillow 13.0.0 / CVE-2026-137940 |
| [semgrep-core](https://github.com/benny13n-creator/vindex-ai/actions/runs/51041075359/job/157589109870) | PASS | Stvarno izvršeno |
| [sast-core](https://github.com/benny13n-creator/vindex-ai/actions/runs/51041075359/job/157589109947) | PASS | Stvarno izvršeno |
| [secret-scan](https://github.com/benny13n-creator/vindex-ai/actions/runs/51041075359/job/157589109997) | PASS | 0 leaks |
| [semgrep-full](https://github.com/benny13n-creator/vindex-ai/actions/runs/51041075359/job/157589110044) | PASS | 60 nalaza; dva istorijska api.py timeout-a |
| [output10-real-services](https://github.com/benny13n-creator/vindex-ai/actions/runs/51041075339/job/157589109440) | PASS | 2/2 stvarna ciklusa + OFF + cleanup |

Konačno: 10/11 redovnih poslova PASS + ciljani posao PASS = 11/12 PASS; dependency scan je jedini FAIL. Sva 383 output10 testna izvršenja u punom Runtime prolazu su PASSED; nijedno nije SKIPPED/XFAIL. Preostali istorijski preskoci imaju izvučene nazive/razloge u CI14-RUNTIME-SUMMARY.json (npr. nema Playwright-a u tom interpreteru, root-initdb, Redis i istorijski uklonjeni legacy ugovor); nisu pripisani novim target kapijama.

Pojedinačni source bookend-i pre/posle svakog redovnog posla i ciljani manifest proveravaju stvarni merge SHA/tree/ref/tačne roditelje/poreklo i čist source. Event `merge_commit_sha` sam nije dokaz. Neprimenljivi branch-gated poslovi su SKIPPED i ne računaju se kao PASS.

Security pregled: Bandit 1977, Semgrep 60 nalaza. Novi relevantni delta nalazi pregledani su u `CI14-SECURITY-REVIEW.json`: 0 novih HIGH, sedam MEDIUM sa ograničenjem na provereni LAB/owned loopback/CAS SQL i očuvanim unknown-commit ishodom. Gitleaks 0 leaks. Dva istorijska `api.py` Semgrep timeout-a ostaju otvorena granica pokrivenosti. SUCCESS nije nula nalaza ili potpuna analiziranost.

## Stvarna blokada i odluka

**NO_GO za merge/deploy: dependency-scan je FAIL za Pillow 13.0.0 / CVE-2026-137940.** [Zvanični advisory](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9) navodi ispravku 13.1.0; provera javnog PyPI 22.12.2026. u 11:12 UTC nalazi latest 13.0.0 i nula fajlova za 13.1.0. Nije dodat izuzetak, promenjen skener, izmišljena verzija ili preuzet neslužbeni binarni backport.

Jedan sledeći bezbedan korak: kada je zvanična zakrpa dostupna, kvalifikovati usku promenu zavisnosti i obavezne provere na novom tačnom kandidatu. Dotad nema merge-a/deploy-a preko obavezne crvene provere.

- MERGED: ne. DEPLOYED: ne. VERIFIED LIVE novog kandidata: ne. ACTIVATED: ne.
- Postojeći Render `vindex-ai` ostaje na `139d5e22003c68c4dc7c7c23b29dc5b20ec605d0`, deployment `dep-dckphi5bedkc7382grcg`.
- [Postojeći servis](https://dashboard.render.com/web/srv-d7fvttpj2pic7383bc7g): auto-deploy/previews OFF; poslednji read-only baseline smoke /health, /api/version i /app su HTTP 200 sa starim potvrđenim SHA-om. Ovo nije verifikacija novog izdanja.
- Produkcioni SQL/config/ključevi/plan nisu menjani. Dodatni trošak 0, bez novih cloud resursa, plaćenih poziva, pravih spisa ili poruka.
- LIVE_GMAIL_NOT_RUN i LAWYER_ACCEPTANCE_NOT_RUN. Nema tvrdnje da je puni #10 korisnički prihvat završen.

## Dokazi i ponavljanje

Privatni nesenzitivni dokazi su u sestrinskom `output10-evidence`: `executable-readers/CI14-TARGET-PASS.json`, `CI14-SOURCE-ATTESTATIONS.json`, `CI14-SECURITY-REVIEW.json`, osam pregledanih `CI14-c*-*.png`, šest `gzipclean-browser-*/archive-browser.json`, GATE1 manifest i sačuvani RED pokušaji. Neobjavljene tajne ili sirovi korisnički podaci nisu uključeni u paket.

Za kratku lokalnu sintetičku probu koristiti verzionisani Bojan guide i postojeći manual launcher. On je imenovani lokalni dvojnik i ne kvalifikuje GoTrue/Gmail/produkciju. Dva stvarna servisna ciklusa imaju ponovljivu Ubuntu komandu u workflow-u; nisu obećani kao petominutna proba na Windows-u bez Docker-a. Ne pokreće se sledeći sprint.

