# #10 — lokalna Pillow izloženost i otpornost OCR/upload toka

Datum: 22.12.2026. Osnovica lokalnog rada `0726fae7f7f796584e3213278a9b5f51e6d370e8`, tree `8513d99000689cded1d6837801c8b1308a9568af`. PR135/main nisu menjani. Ovo je lokalna odbrambena provera, ne izdanje ili nova sanacija CVE-a.

**LOCAL_HARDENING_PASS u navedenom obimu; RELEASE_NO_GO ostaje.** Pronađen je jedan reprodukovan defekt granice dekodera logotipa i ispravljen jednim argumentom u postojećem reader-u. Pillow 13.0.0 je i dalje instaliran i njegova ranjivost nije uklonjena.

## Nalaz i minimalna izmena

`shared/office_memorandum.py:18` je prihvatao samo PNG kao rezultat, ali je `Image.open` pre te provere mogao izabrati TIFF/JPEG/WebP/BMP dekoder. Četiri prava mala sintetička fajla pokazuju da se njihov decoder _open zaista izvrši pre 409 odbijanja. To je dokazana nedovoljno rana PNG-only provera, **nije dokaz da taj prolaz izvršava ranjivu ImageMath aritmetiku**.

Minimalna ispravka: isti `Image.open(..., formats=('PNG',))`. Postojeći format/dimenzije/base64/262144-bajtni limit, verify, odgovor 409 i normalni PNG bajtovi ostaju. Nema promene drugih upload formata, MIME politike, rasterizacije, prava, OCR limita, zavisnosti, skenera ili SQL-a.

`tests/test_pillow_ingress_boundary.py`: četiri stvarna non-PNG dekodera moraju ostati nepozvana; četiri validna PNG moda čuvaju iste bajtove; tri neispravna ulaza i prevelike dimenzije daju kontrolisan 409.

RED na starom reader-u:4 FAIL + 8 PASS. GREEN sa istim testovima:12 PASS. RED identitet je 0726fae7 sa novim tada nekomitovanim testnim fajlom, ne lažno čist Git tree. Testni fajl nije menjan između RED i GREEN; njegov konačni hash i blob sačuvani su u završnom manifestu.

## Izloženost: izvor i stvarni pozivi

AST je pročitao svih 444 praćenih aplikacionih Python fajlova (bez tests/scripts/data),0 parse grešaka. Direktni PIL uvozi postoje u `uploaded_doc/extractor.py` i novom `shared/office_memorandum.py`. Literalni dinamički PIL uvozi nisu pronađeni. Na main osnovici 139d5e22 direktni PIL uvozi su samo u neizmenjenom extractor-u; novi memorandum pripada #10.

Pregledani su stvarni instalirani izvori PIL, pytesseract, pdf2image, reportlab, pypdf, python-docx i PyMuPDF, njihovi Requires-Dist i reverse graph (sedam deklaracija, uključujući neaktivne extras). ImageMath/lambda_eval/unsafe_eval/_imagingmath pominjanja u tom skupu su samo u PIL/ImageMath.py. Zabeleženi su metadata hash-evi i native .pyd hash-evi, jedan Pillow distribution provider. Ovo nije dokaz za sve moguće buduće plugin-e, dinamički proizvedene importe ili svaki payload.

| Ulaz / autoritet | Putanja / format | Dokaz i preostala granica |
|---|---|---|
| Predmet upload, prijavljen vlasnik i postojeća permission provera | api.py:6179/6214 → extract → JPEG/PNG potpis i ograničeni dekoderi | Postojeće upload regresije PASS; sintetički Auth/DB/Storage, ne realni RLS. MIME/sufiks se ne proglašavaju dokazom formata. |
| Smart Intake, postojeći autorizovani korisnik | smart_intake.py:239/274 → prijem → intake_worker.py:728 → extract | Postojeće admission kontrole i jedan stvarni lokalni HTTP/worker/Tesseract scenario PASS. Auth/DB/Storage/entity/model transporti imenovani dvojnici; nema mrežnog providera. |
| Finalizacija i ponovna obrada | smart_intake.py:2371 / dokument.py:236 → zajednički extractor | Statički utvrđen isti reader. Svaki caller nije zasebno kvalifikovan stvarnim servisima u ovoj sesiji. |
| PDF raster i ugrađena slika | extractor.py:292/319, MuPDF is_pdf, raster limits, PNG iz sopstvenog rastera | Stvaran dvostrani skenirani PDF PASS; original hash nepromenjen. Nema opaženog ImageMath poziva. |
| Direktna slika i OCR | extractor.py:1488, JPEG/PNG potpis, allowlist,40 MP i 150 MiB postojeći admission limiti, process lock | RGB/RGBA/L PNG, JPEG, eng/srp+eng/srp_latn+eng PASS. TIFF mode-I preimenovan u PNG/JPEG odbijen pre OCR-a. |
| Memorandum / Word, postojeće pravo na predmet/kancelariju, #10 default OFF | office_memorandum.py:18 → python-docx | Novi RED/GREEN decoder test + postojeći OOXML/revizija/napomena/isolation/OFF testovi PASS. Nema tvrdnje o stručnom vizuelnom prihvatu. |
| Klijentski portal, aktivan ograničen portal token | client_portal.py upload je default OFF; ON put čuva original, ne poziva Pillow | Postojeći readonly/OFF regresioni modul PASS. ON cross-MIME ugovor i realni portal/RLS nisu novim dokazom potvrđeni; produkcioni flag nije čitan/menjan. |
| Lokalni CLI i druge posredne biblioteke | uploaded_doc/__main__.py → isti extract; reportlab/pypdf itd. | Statički inventar sa tačnim verzijama. Nema univerzalne NOT_AFFECTED tvrdnje niti kvalifikacije svih opcionih extras. |

U dva odvojena malena child procesa direktna upstream aritmetička kontrola nad instaliranim neizmenjenim Pillow-om daje izlaz 3221225621 (Windows 0xC0000095), bez timeout-a, sa oko 21–22 MiB. To potvrđuje stvarni native kvar u ovom runtime-u. Nije izvršeno kroz server niti nad pravim fajlom; ne dokazuje dostupnost preko Vindex upload-a.

Tokom deklarisanog normalnog native korpusa trap/observer na ImageMath operacijama beleži **0 poziva**. Zaključak je `NO_UNSAFE_CALL_OBSERVED_IN_TESTED_PATHS`, ne NOT_AFFECTED. Ranjiva distribucija ostaje razlog crvene audit kapije.

## Izvršeni rezultati

| Proba | Stvarni ishod | Granica |
|---|---|---|
| Novi logo test na starom kodu |4 FAIL / 8 PASS, exit 1, 0 SKIP | Prava četiri decoder poziva; kontrolisan 409 nije dovoljan za pre-decode granicu. |
| Isti logo test posle korekcije |12 PASS, exit 0 | Isti izvor testa i isti ulazi. |
| Pogođeni regression skup |131 PASS, 0 SKIP/XFAIL, 18 postojećih upozorenja, exit 0 | Novi logo + image/PDF OCR + JPEG memory guard + N02 memory + Smart Intake/obični upload + Word + portal readonly. OCR/transport dvojnici su postojeći i imenovani. |
| Postojeći B4 normalni HTTP/worker sa stvarnim lokalnim Tesseract-om |1 PASS, 0 SKIP/XFAIL, 19 upozorenja, exit 0 | Potvrđen jezik, dve strane; neodobren jezik ne poziva OCR; loš sken ide na pregled. Auth/DB/Storage i entity obrada su dvojnici. |
| Poseban native korpus |13 ulaznih proba + dva konkurentna poziva PASS,11 stvarnih OCR poziva | JPEG/PNG, latinica/ćirilica, dvostrani sken, pet kontrolisanih odbijanja bez OCR-a, validan dokument posle grešaka, nepromenjeni originali. |
| Konkurentnost i memorija tog korpusa | Postojeći lock čuva max 1 aktivni OCR; oko 158.82 MiB zbirnog RSS procesa i potomaka | Mali lokalni Windows korpus, ne Linux/cgroup 512 MiB stres kvalifikacija niti produkcioni SLA. Pragovi nisu menjani. |
| ImageMath kontrolni procesi | Oba se završavaju native greškom, bez timeout-a | Potvrđuje CVE kontrolu, nije PASS sanacije. |
| Egress |0 neočekivanih Python DNS/TCP pokušaja | Postojeći fail-fast guard; ASGI/socketpair samo za lokalne testove. Tesseract je poznat lokalni executable sa lokalnim fajlovima, ovo nije OS-wide packet capture dokaz. |

131 regresioni test već uključuje 12 novih logo testova; ne sabiraju se dva puta. Ukupno dva završna pytest posla imaju 132 PASS. Stari istorijski 691 / #10 GATE1 i 2/2 remote GATE2 nisu ponavljani niti pripisani ovom novom kandidatu.

## Sačuvani neuspešni pokušaji i kontroler

Prva regression kolekcija je stala na neispravnom Windows certificate-store-u. Reuse postojeće scripts/output10_lab/tls.prepare sa certifi, CERT_REQUIRED i check_hostname=true rešava tačan import preduslov bez TLS bypass-a. Naredna kolekcija je stala jer je očišćeno okruženje uklonilo OpenAI ključ potreban samo za import. Wrapper sada daje očigledno sintetičku lokalnu vrednost, a svaki mrežni poziv ostaje zabranjen. Nema stvarnog modelskog zahteva ili produkcionog .env. Oba prvobitna ERROR loga ostaju, nisu PASS.

Prvi širi native kontroler dostigao je 150 s, bez završenog rezultata. On je čekao child exit pre čitanja PIPE izlaza. Ne pripisuje se aplikacionom OCR timeout-u. Naknadna ograničena kontrola sa tačno 4698 bajtova dokazuje da taj obrazac blokira, a da čitanje PIPE-a oslobađa isti child, exit 0; isti sadržaj u fajl završava normalno. Izlaz u fajlove zatim izvršava i identične OCR scenarije bez dodatih faznih opažanja za 3.906 s, 11 poziva, exit 0. Traced/file ciklus traje 3.984 s. Izvorni timeout i njegove sintetičke fixture/hash-evi ostaju `native-attempt1/` i FAILED_NATIVE_FIXTURES.json. Nema produženja aplikacionih timeout-a ili oslabljenog assertion-a.

Sopstveni child/Tesseract procesi su završeni/ugašeni; uspešni privremeni direktorijumi su uklonjeni. Neuspešni sintetički fixture je namerno zadržan kao RED dokaz. Nisu kreirani DB/servisi/kontejneri, niti dirane postojeće ručne probe.

## Komande i identitet dokaza

Iz workdir-a output10-repository, interpreter Python 3.11.15, Pillow 13.0.0, Tesseract 5.5.5, stvarni eng/srp/srp_latn paketi:
```powershell
python -X utf8 ../output10-evidence/pillow-exposure-20261222/targeted.py logo-RED tests/test_pillow_ingress_boundary.py
python -X utf8 ../output10-evidence/pillow-exposure-20261222/targeted.py logo-GREEN tests/test_pillow_ingress_boundary.py
python -X utf8 ../output10-evidence/pillow-exposure-20261222/inventory.py
python -X utf8 ../output10-evidence/pillow-exposure-20261222/controller2.py
python -X utf8 ../output10-evidence/pillow-exposure-20261222/pipe_control.py
```
Prve dve komande su istorijski RED/GREEN redosled, ne poziv da se gotov program vraća. Tačne regression i native-http invokacije, synthetic-only engine putanje, JUnit/network i izvorne hash-eve čuva sestrinski evidence direktorijum. Za ponavljanje prvo otvoriti novi sopstveni evidence direktorijum; ne prepisivati sačuvani RED.

Izmenjeni programski fajl je samo office_memorandum.py, jedna linija. Novi regression fajl je test_pillow_ingress_boundary.py. Dokument i registar su odvojena evidencija. Testirani dirty source i konačna Git jednakost imaju zaseban manifest; stari HEAD nije predstavljen kao identitet promenjenog sadržaja.

## Odluka

Minimalna lokalna PNG granica je proverena i spremna za budući pregled. Nema dokaza univerzalne neizloženosti, zakrpljenog Pillow native modula, nove pune GATE1/GATE2 kvalifikacije, Python 3.13 / Linux matrice ili udaljenog CI-ja. Ne može se izdati GO_FOR_HUMAN_RELEASE_REVIEW_CODE_OFF dok dependency audit ostaje nerešen.

NOT_PUSHED / REMOTE_CI_NOT_RUN / NOT_MERGED / NOT_DEPLOYED / NO_ACTIVATION / NO_NEW_COST. Nema produkcionih poziva, pravih spisa, slanja, SQL-a ili promene skenera. Sledeći tehnički korak ostaje kvalifikacija zvaničnog fixed paketa; ovaj hardening ga ne zamenjuje.

