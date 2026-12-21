# Bojan #10 — lokalni ugovor i review paket

Osnovica i Render LIVE su ponovo očitani read-only: `139d5e22003c68c4dc7c7c23b29dc5b20ec605d0`,
tree `11aa3142891ff95bb90ba85a3b22ccc2cf0717d3`, 21.12.2026.
Zaseban worktree `output10-repository`, grana `codex/night01-output10-local-20261221`.
Prethodni #133/#134 i S13 dokazi su istorijski: ne kvalifikuju novi put.
Nema odobrenja za push, PR, udaljeni CI, merge, deploy ili aktivaciju #10.

## 0 — mapa postojećeg puta i nezavisan oracle

| Izlaz | Postojeći klik → ruta → autoritet | Početni ishod / prava / trajnost |
| --- | --- | --- |
| Word | nacrt-predmeta.js docx() → routers/drafting.py staging_docx → staging_memory + sef_podesavanja → _nacrt_to_docx | DELIMIČNO. Owner scoped. V2 automatski snima nesnimljen tekst; nema eksplicitne revizije. Kancelarijsko zaglavlje je u telu, bez logo/memorandum ugovora. DOCX nije trajni artefakt za isti prilog. N07 zaštita ostaje. |
| Gmail | mailbox_security/runtime/readers i mailboxes rute → readonly prijem | NEDOSTAJE writer nacrta. Postojeći gmail.readonly/CONNECT_ONLY nije ovlašćenje za drafts.create. Lokalni EML/testni draft adapter mora biti jasno označen; LIVE_GMAIL_NOT_RUN. Faktura email ruta je slanje i zabranjena je. |
| Obračun/faktura | naplata-predmeta.js → billing.py faktura_create → fakture INSERT pa billing_entries UPDATE; billing_reports CSV/PDF | DELIMIČNO. Owner filter, ali dva commita i kompenzaciono brisanje ne dokazuju atomskost, izgubljen odgovor ili jedinstvenost za iste stavke. S13 PASS dokazuje N5 stavku i CSV, 0 faktura. Nacrt/izdata/plaćena ostaju odvojeni. |
| Spis | data_export.py /api/export/complete → 8 account tabela JSON ZIP; export.py PDF predmeta | NEDOSTAJE case ZIP s originalima. Ne koristiti account ZIP kao ceo spis. B4 reader smart_intake._intake_original_bytes već proverava originalni Storage hash i trenutna prava. |

Postojeći RBAC `shared/rbac.py` ima billing:r/w matricu, ali nema aktivnih pozivalaca
u billing ruteru i firma-membership skup je namerno drugi ugovor (kancelarija.py).
Ne izmišljati ulogu ni davati pravo iz request body-ja. Stvarni owner/delegation
put i čitaoca X treba posebno proveriti; service_role nije korisničko pravo.

Zamrznuti oracle je `tests/fixtures/output10/expected.json`. Izvorni PDF bajtovi i
PNG logo su sačuvani pre aplikacionog izlaza. Dva PDF-a imaju isti izdvojeni tekst,
različite otiske i isti prikazni naziv. Očekivani obračun je ručno deklarisan:
1200.50 + 800.25 = 2000.75; 20% = 400.15; ukupno 2400.90 RSD.
N5 neobračunato nije sinonim neodobrenog: neodobren predlog rada nije unapred
upisan kao odobrena N5 stavka. Odobrenje fakture vezuje tačan pregledani skup.

## Kapije i nepromenljive granice

1. Word: izabrana sačuvana rev2, sopstveni memorandum/logo, OOXML/header/footer,
   napomena/pisma/prelom; zabrana autosave-a i tuđeg scope-a; promena pre predaje
   prekida ili eksplicitno identifikuje tačnu verziju. Vizuelni čitač zaseban dokaz.
2. Gmail: isti već sačuvani DOCX po bajtovima, potvrđen primalac; MIME UTF-8;
   samo draft ugovor, nula sends; unknown nema slepog ponavljanja. EML nije Gmail.
3. Faktura: pregled bez upisa/broja, eksplicitna odluka o tačnoj verziji; postojeći
   canonical writer i decimalni iznos. Concurrent/replay/commit-ack/restart
   proveravaju trajno stanje. Bez SEF/banke/slanja/plaćeno. Nova SQL delta samo LAB.
4. ZIP: jedan predmet, kompletan snapshot, svi obavezni originalni bajtovi,
   bezbedna jedinstvena imena, hash/size/ID, završna prava pre prvog bajta,
   bez javnog URL-a/keša; nedostajući original ili batch nije potpun uspeh.
5. Jedan V2/GoTrue/PostgREST/PG/RLS/Storage tok dvaput od nule. Docker nije u PATH-u;
   naknadno je pronađen postojeći korisnički CLI 29.10.2. Read-only `version`
   u sandbox-u dobija odbijen pristup. Naknadna odobrena read-only provera
   stvarnog korisničkog context-a dockerDesktopLinuxEngine traje do ograničenja
   od 15 s bez odgovora servera. WSL lista je prazna. Engine nije potvrđen niti
   pokrenut; ne diraju se tuđi kontejneri. Postojeći
   r13 launcher zahteva Linux, Python 3.11 i odobren Actions događaj; ne lažirati
   te uslove na Windows-u. PG17 sam nije dokaz servisnog lanca. Ne povezivati
   slučajnu bazu niti menjati prava. Servisna kapija zasad BLOCKED.
6. Jedan paket po stvarnim rezultatima. PASS_LOCAL, REAL_SERVICES, stvarni Gmail,
   pravnik, CI, merge, deploy i activation se ne poistovećuju.

Početno stanje: koraci 1–5 NOT_RUN; nije prihvaćen nijedan novi izlaz.
Dokazi komandi idu u sesijski `../output10-evidence`; tajne/runtime odvojeno
u sopstveni `../output10-runtime`. Stari runtime/evidence i WIP nisu dirani.

## 1 — Word: PASS_LOCAL_SCOPED

Početni API RED: `01-word-RED.log` (nova ruta 404); UI RED nad neizmenjenim
JS iz `57381b1f`: `01-ui-RED.log` / `01-ui-RED.png` (nema birača revizije).
Nova ruta bira tačnu sačuvanu reviziju i memorandum iz postojeće kancelarije,
čuva šifrovan DOCX u postojećem privatnom bucket-u i njegov identitet/otisak
u postojećem immutable audit-u. Nema nove šeme, servisa, zavisnosti ni pravnog
odobrenja. Konfigurisan memorandum je potreban; nepotpun/nepostojeći je 409.
Ovaj uski tok podržava radni odgovor klijentu; ne zaobilazi N07 za sudske dokumente.

Zasebna zastavica `VINDEX_MATTER_OUTPUTS_ENABLED` je podrazumevano OFF.
Postojeća zastavica porekla dokumenata ga ne uključuje. OFF ne čita bazu/Storage.
Korisnik u V2 bira sačuvanu reviziju; nesnimljen editor ne menja ni fajl ni bazu.
Prava, izabrani otisak, memorandum i stanje nacrta se ponovo proveravaju pre
čuvanja i pre predaje bajtova; opažena promena prekida preuzimanje.

Izvršeno: `run_output10_offline.py --analytics-double -q`
`tests/test_output10_manifest.py tests/test_output10_word.py`
`tests/test_ns005_t8_nacrti.py tests/test_wave11_release_identity.py --tb=short`
→ **41 PASS, 0 SKIP/XFAIL**, exit 0; `01-word-regression.log`, mrežni zapis
`b0df373e0271401998d455366d6996d8`: 0 neočekivanih izlaznih pokušaja.
Auth, DB i Storage ovde su eksplicitni dvojnici; stvarni ASGI, renderer i
OOXML/enkripcija/readback se izvršavaju. Uključene su istorijska rev1, rev2,
revokacija/promenjen tekst/memorandum/OFF na poslednjoj granici i drugi predmet.

`OUTPUT10_WORD_FILE=<word-rev2.docx> OUTPUT10_EVIDENCE=<owned-folder>`
`python tests/output10_word_browser.py` → PASS, `01-ui-final.log`, `browser.json`.
Stvarni V2 Chromium, HTTP/Auth/DB dvojnici: isti DOCX po bajtovima, 0 autosave
upisa, refresh, B netaknut, nedostupnost fail-closed, desktop/mobile i 0 spoljnih
pokušaja. Pregledani su `word-desktop.png` i `word-mobile.png`. Raniji nepotpun
fixture nije označio aktuelan izvor, pa je editor pravilno bio read-only;
sačuvano u `01-ui-fixture-failure.log`, ispravljen samo fixture.

DOCX je otvoren u postojećem Microsoft Word-u: dve strane, logo/header/footer,
PAGE 1/2, 20.000, napomena, latinica i ćirilica. Word je prikazao licencni dijalog;
ništa nije aktivirano/prijavljeno/sačuvano. Ovo je ograničen vizuelni pregled,
ne stručni prihvat. OOXML proverava i logo/hash, prelom i odsustvo spoljnih relacija.
Browser/Word procesi otvoreni ovom probom su zatvoreni; sintetički artefakti i
RED/GREEN dokazi ostaju. Puni servisni lanac ostaje zasebna kapija.

## 2 — neposlata poruka: PASS_LOCAL_EML; LIVE_GMAIL_NOT_RUN

API RED `02-eml-RED.log`: ruta nije postojala. Uska lokalna putanja sada
pravi RFC 5322 `.eml`, proverava eksplicitno potvrđenog primaoca i koristi
**bajtove već sačuvanog DOCX-a**, bez ponovnog renderovanja. Prilog/subject/body
su vidljivi pre klika; novi unos primaoca nije izveden iz OCR-a. UI i odgovor
izričito kažu da Gmail nacrt nije kreiran i ništa nije poslato. Ne postoji
Gmail/SMTP/SEF transportni poziv u ovoj putanji, nema OAuth promene.

Artefakt je šifrovan u postojećem privatnom Storage-u; audit sadrži reference i
otiske, bez primaoca/tela u metadata. Stabilni identitet obuhvata poruku i prilog.
Storage nepoznat upis prvo čita istu putanju. Nepotvrđen audit ne daje lažni
uspeh; readback i isto ponavljanje vraćaju isti artefakt. Prava i aktuelnost
priloga proveravaju se i pri preuzimanju. Dva paralelna zahteva daju jedan
identitet/privatni objekat; tehnička audit evidencija može imati više identičnih
opažanja, što nije nova poruka. Dokaz koristi DB/Storage dvojnike, nije PG CAS.

`tests/test_output10_eml.py` proverava pun MIME: UTF-8, svaki dekodirani red
tela, To/Subject, ime/tip priloga i njegov SHA-256; odbija header injection,
nepotvrđenog primaoca (uključujući integer 1), nestao/zastareo/tuđ prilog,
promenu teksta i OFF. Kontrolisani timeout pre upisa i posle audit commita,
replay/readback i konkurentna priprema su izvršeni. SMTP CRLF je proverena
normalizacija po RFC-u, ne izmena sadržaja (`02-eml-first.log` čuva taj nalaz).

Završna komanda za pet imenovanih modula iz etape 1 + `test_output10_eml.py`:
`02-final-regression.log` → **53 PASS, 0 SKIP/XFAIL**, exit 0. Mrežni zapis
`3f9a95dae1d34dff94d2ee4b179816de`: 0 neočekivanih izlaznih pokušaja.
`OUTPUT10_EML_FILE=<unsent-rev2.eml>` uz Word browser komandu →
`02-eml-browser.log` PASS; `browser-unsent.eml`, `eml-preview.png`, `browser.json`:
nepotvrđen primalac 0 priprema, potvrđen 1 priprema/1 download, isti DOCX bajtovi.

**Granica:** EML ne dokazuje `drafts.create`, provider timeout/status/idempotency
ili readback stvarnog Gmail nacrta. Nije pozvan provider i nema nepoznatog
provider ishoda koji bi se automatski ponavljao. To ostaje NOT_RUN, uz potreban
poseban nalog/scope/pristanak i dokumentovan bezbedan transport. Ceo #10 nije
zatvoren ovom tehničkom alternativom. Aplikacioni restart sa stvarnim trajnim
servisima takođe ostaje u kapiji 5, ne izvodi se iz memorijskog harness-a.


## 3 — faktura: PASS_LOCAL_PG_SCOPED; puna servisna kapija otvorena

Početni `03-invoice-RED.log` dokazuje izgubljen odgovor posle INSERT-a u starom
writer-u: faktura bez vezanih stavki. To je ASGI/DB double dokaz mehanizma,
ne stvarni crash. OFF zadržava stari writer i njegova ograničenja. Novi režim
koristi isti billing API, N5 stavke i kanonske fakture, uz najmanju novu SQL
transakciju `migrations/174_matter_invoice_atomic.sql` (samo LAB/predlog).
Pregled nema broj/upis. Eksplicitno odobrenje vezuje klijenta, kancelariju,
stavke, iznos, PDV/osnov, oba datuma i fingerprint; NUMERIC obračun je
2000.75 + 400.15 = 2400.90 RSD. Bez slanja, SEF-a, plaćanja ili nove tarife.

Stvarni PG17.9/RLS, Python 3.11.15, odvojeni API proces i nezavisna konekcija:
`python -m scripts.output10_lab.invoice --output <owned-folder>` i ista komanda
sa `--different-keys` → oba PASS, redom manifesti
`0610f206df5a432fa00690d496792f10` i `98d61678e0bc4e738df7d3f8cc08fd52`.
Jedanaest faza uključuje pogrešan prethodnik/rollback bez delte, očuvan stari
račun, zabrane bez odobrenja i pogrešnog klijenta/predmeta, promenu klijenta,
realan rollback posle INSERT-a, konkurentne prve zahteve i izgubljen ACK.
Nezavisna DB sesija vidi commit i obe veze pre nasilnog gašenja sopstvenog API-ja;
nov API nad istom bazom vraća isti ID/broj. Isti ili različiti ključevi ne izdaju
drugu fakturu za iste stavke. PDF/CSV/DB odgovaraju. Jedan kanonski audit potvrde.
Y i B ostaju neizmenjeni; uloga citanje ima svoj RLS-vidljiv predmet, ali nema
finansijski upis. To nije dokaz delegiranog čitanja A. Cleanup oba klastera/API-ja
je potvrđen, source_unchanged_during_run=true. Auth i SQL transport su eksplicitni
dvojnici: NIJE GoTrue/PostgREST ili kompletna browser-servis proba.

`03-native-final.log` čuva FAIL završnog Git identity zapisivanja (nasleđeni
nepotpuni GIT_CONFIG). Popravljen samo read-only procesni Git env u LAB-u;
`03-native-sourcefix.log` i `03-native-different-keys.log` su novi dokazi.
Raniji REPORT_SAME_AMOUNT FAIL je očuvan: stari N5 CSV prikazuje osnovu rada,
ne bruto fakturu. Novi pojedinačni CSV čita baš fakturu, bez izmene starog CSV-a.
Metadata kanonskog audita može biti JSONB string: DOCX/EML readback sada koristi
stabilni compound resource_id i strogo normalizuje tu vrednost; RED je sačuvan.

`03-local-current.log`: 182 PASS, 0 SKIP/XFAIL, exit 0; offline mrežni zapis
8d0d7edf3da44720a2928ed33f2f35d6, 0 neočekivanih izlaznih pokušaja.
V2 Chromium `tests/output10_invoice_browser.py`: preview 0, odobrenje 1,
refresh isti ID/lista, PDF/CSV, B bez fakture, mobilni prikaz i 0 spoljnjih pokušaja.
Zasebno izgubljen odgovor daje vidljivo nepoznato stanje bez auto-replay-a;
refresh nalazi jedan zapis. `03-browser-final.log`, `03-browser-unknown-final.log`,
invoice-browser-final i invoice-browser-unknown-final. Browser koristi HTTP/Auth/DB
dvojnike i PDF iz ranije PG probe, nije istovremeni stvarni servisni lanac.

SQL174 nije primenjen van sopstvenih LAB klastera. Dodaje nullable approval polja,
unique ključ, backend-only RPC i guard triggere, uz očuvane stare redove. Sužavanje
direktnog authenticated INSERT-a je materijalna buduća odluka o pravima; bez
konkretnog odobrenja nema produkcione primene. Aktivacija zahteva pražnjenje starih
binarnih instanci i kvalifikaciju stvarnih uloga. Poslovni klijent sa nekvalifikovanim
PIB-om blokira; trenutna sintetička proba pokriva fizičko lice. Stručna/porezna
valjanost nije prihvaćena. Bez nove šeme režim mora ostati OFF.
