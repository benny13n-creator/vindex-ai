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

## 4 — originali: PASS_LOCAL_SCOPED; tvrdnja o celom spisu ostaje ograničena

Nova autentifikovana GET/POST `/api/export/predmet/{id}` putanja i V2 dugme
iz istog predmeta koriste snapshot fingerprint. B4 `_intake_original_bytes` ostaje
jedini original reader; dodat je opcioni bounded wire read u postojećem radniku.
Obični pozivaoci bez max_bytes zadržavaju isti SDK/decrypt put. Novi transport
koristi postojeći Storage3 sync klijent, bez redirect-a/unbounded fallback-a;
proverava Content-Length, encoding i stvarno primljene bajtove pre dešifrovanja.
Nije uveden novi upload, arhiva originala ni crypto format. OfficeSourceContext
bez bounded ugovora se izričito odbija, ne pretvara u ručni upload.

`04-archive-RED.log`: nepostojeća ruta 404. `04-targeted-checkpoint.log`:
23 PASS bez SKIP/XFAIL, exit 0. Dva različita PDF-a istog naziva i istog teksta
su nezavisno raspakovana i poređena bajt-po-bajt sa zamrznutim fixture-ima;
manifest daje ID, izvorni ID/verziju-hash, bezbedno jedinstveno ime, bajtove i hash.
Sačuvani DOCX/EML se čitaju bez nove generacije; istorija nacrta i napomena ostaju.
B/Y nisu u A; B ima svoj snapshot. Nepotpun stvarni query rezultat, nedostupan/
izmenjen original, neproverljivo poreklo, stari snapshot, opoziv na završnoj granici,
failed audit i limiti odbijaju arhivu. Tempfile se zatvara pri grešci i prekidu
iteratora; pravo i OFF se proveravaju pre prvog i narednih blokova. Već predati
bajtovi se ne mogu naknadno povući. Server ne tvrdi da je download primljen.

Predloženi review limiti: 25 MiB original/izlaz, 64 MiB ukupnih ulaznih bajtova,
72 MiB ZIP, 200 redova po kategoriji, 2 MiB metadata, 64 KiB transportni blok.
Arhiva je u sopstvenom TemporaryFile-u, ne u celini u RAM-u. AES/base64 i browser
Blob i dalje imaju ograničen memorijski overhead; produkcioni kapacitet/peak RSS
nisu izmereni. Prekoračenje nema delimičan uspeh. Ne podržava se neproverljiv
legacy original bez B4 veze; takav predmet je BLOCKED, ništa se tiho ne izostavlja.

V2 `tests/output10_archive_browser.py`: `04-browser-fixed.log` PASS, stvarni
Chromium preuzima ASGI-proizveden ZIP kroz HTTP dvojnik; nezavisno raspakivanje,
refresh, B fail-closed, desktop/mobile i 0 spoljnih pokušaja. Pogrešan hash i
stvarno skraćen lokalni HTTP odgovor: `04-browser-corrupt.log` i
`04-browser-truncated.log` PASS, 0 downloads. Prvi UI FAIL/snimak ostaju:
test je koristio nepostojeću `/pregled` hash rutu; ispravljen je samo test na
redovan `#/predmeti/{id}`. Browser nije dokaz stvarnog Auth/Storage/DB lanca.

Važna granica: ZIP je `qualified_case_snapshot_v1`, čiji UI i manifest navode
kategorije (dokumenti/originali, nacrti/revizije, beleške, hronologija, ročišta,
komentari, N5 i fakture). Drugi moduli nisu kvalifikovani. Ovaj ograničen dokaz
**nije PASS za apsolutnu tvrdnju ceo spis svih modula**. Legacy poreklo, kompletnost
ostalih relevantnih proizvoda i pravo delegiranog korisnika zahtevaju dopunu.

## 5 — zajednička kapija i regresije

`python -m scripts.output10_lab.check --output <outside-source> --tokenizer-cache <existing-cache>`
je verzionisana offline komanda bez instalacije/preuzimanja. Preduslovi:
postojeći Python 3.11 + repo zavisnosti, postojeći javni tokenizer cache, Git
objekti i odsustvo `.env`. Mreža je fail-fast zaključana pre aplikacionih importa;
Auth/DB/Storage/analytics su imenovani dvojnici. JUnit, source fingerprint,
brojači stvarnih pokušaja i artefakti idu u nov UUID direktorijum van izvora.
Prvi launcher ImportError (pogrešno ime lokalnog TLS helpera) je sačuvan u
`05-repeatable-first.log`; ispravljen samo poziv helpera. `05-repeatable-second.log`
ima 333 PASS, 0 SKIP/XFAIL, source unchanged, exit 0 (pre 4 dodatne OFF/batch probe).
Posle završnog pregleda pronađene su dve OFF factory greške: novi invoice preview
/ ZIP POST su konstruisali DB klijent pre require(). `05-off-factory-RED.log`:
2 FAIL; minimalni guard pre factory, `05-off-factory-GREEN.log`: 42 PASS.
Završni zajednički skup na checkpoint-u beleži se ispod, bez zamene starog RED-a.

Postojeći regresioni API skup za original/account ZIP/audit/cache:
`04-regression-first.log` 119 PASS. Postojeći neizmenjeni V2 `live-naplata.mjs`:
83/83 PASS (`05-legacy-billing-browser.log`), uključuje OFF legacy nacrt fakture,
unknown upis, izolaciju, desktop/mobile i 0 spoljnih pokušaja. Postojeći
`night01-obligations.mjs` PASS (`05-obligations-browser.log`), vreme podsetnika,
replay/reload/opoziv izvora/OFF, 0 spoljnih pokušaja. Koristi se postojeći JS
Playwright paket iz Python instalacije kroz lokalni ESM resolver, bez npm install-a.

**PASS_REAL_SERVICES_LAB: BLOCKED.** Windows ima PG17, ali nema potvrđenog
postojećeg živog Linux Docker engine-a niti WSL distribucije. Postojeći r13/B4
launcher je Ubuntu/Actions-only i vezan za svoje odobrene grane i šeme; ne menja
se njegov autoritet radi lokalnog prolaza i ne šalje se remote job. Novi #10
servisni adapter/scenario, tačan merge checkout i dvostruki čisti GoTrue →
PostgREST → PG/RLS → Storage → API → V2 prihvat tek treba kvalifikovati na tom
postojećem LAB-u pod posebnim ovlašćenjem. Pojedinačne native PG i browser probe
se ne sabiraju u lažni kompletan servisni PASS.

## 6 — lokalna odluka i preostale release kapije

| Tvrdnja | Stanje | Otvorena granica |
| --- | --- | --- |
| Word na memorandumu | PASS_LOCAL_SCOPED | Pravi servisni tok, korisnička stručna ocena |
| Isti DOCX u neposlatoj EML | PASS_LOCAL_EML | LIVE_GMAIL_NOT_RUN; nema Gmail writer-a/scope odobrenja |
| Eksplicitna faktura | PASS_LOCAL_PG_SCOPED | Auth/SQL transport dvojnik, SQL174 nije produkciono odobren |
| Originali u case snapshot-u | PASS_LOCAL_SCOPED | Ceo spis svih modula/legacy nije kvalifikovan |
| OFF i relevantne regresije | PASS u navedenim lokalnim proverama | Puni runtime/CI nije izvršen |
| Jedna dvostruka puna servisna proba | BLOCKED | Nepotvrđen lokalni Linux engine i nepripremljen/nekvalifikovan #10 Actions adapter |
| LAWYER_ACCEPTANCE | NOT_RUN | Lični pregled stručnjaka |
| CI / MERGE / DEPLOY / ACTIVATION | NOT_RUN | Nema #10 udaljenog/release ovlašćenja |

Odluka: **NO_GO za zatvaranje celog #10 / merge / aktivaciju.** Lokalni parcijalni
kandidat je sačuvan za review; nema automatske pretpostavke potpunosti ni Gmail-a.
Bez push-a, PR-a, udaljenog CI-ja, produkcionog SQL-a/poziva, slanja ili troška.
Jedan bezbedan sledeći korak je pregled ovog paketa i priprema posebnog #10
servisnog adaptera u postojećem besplatnom Actions LAB-u; ne novi servis/baza.

CODE_OFF kod ne zahteva SQL174: nijedan novi put nije izvršiv dok zastavica nije
uključena. Nema startup DDL-a niti promene produkcione konfiguracije u diff-u.
SQL174 ostaje izdvojen lokalni predlog (tačni Git blob bytes/hash u release manifestu).
Za buduću odluku: target/operator/backup-restore/preflight/RLS/effective grants i
zabrana starih worker/API binarija dok je režim ON moraju biti konkretno potvrđeni.
Safe-stop: admission/download/approval OFF, sačuvati postojeće fakture/veze/audit i
Storage; ne DROP-ovati podatke ili vraćati nezaštićen aktivni writer kao oporavak.
CODE_OFF rollback je kod na prethodni zdrav release, bez schema rollback-a;
ni ta operacija nije izvedena. Postojeći S13/R13.4 i #133/#134 statusi se ne menjaju.

## Završni pregled identiteta i petominutno ponavljanje

Programski kandidat: `1468b3e06f78ebf56d595cd5315f935828b0a819`, tree
`803f782080315c6f625040010453cb64d08c7b8d`; osnovica ostaje
`139d5e22003c68c4dc7c7c23b29dc5b20ec605d0`. Završni docs/manifest commit
ne menja programske fajlove. `NIGHT01_OUTPUT10_REVIEW.json` daje sirove Git blob
bajtove/SHA-256 svih 48 fajlova programskog kandidata i jedinstvenu mapu kapija.
SQL174 Git blob je 14258 bajtova, SHA-256
`0ea273d504b0f52c17e116b57bb7133f4cda617fd9ab9dc05ad8557e0fd277ed`.
Raniji SQL fajlovi nisu promenjeni. Nema novih zavisnosti/workflow-a/produkcione
konfiguracije, niti izvršavanja startup SQL-a.

Završni regresioni pokušaj na 61ff0217 je imao 334 PASS + 3 SKIP zbog Git
istorijskih lookup-a; strogi novi gate ga je pravilno označio FAIL, iako je
pytest vratio 0. To ostaje u `06-final-regression.log` / manifestu
`0f0fc423f0824eee968dd0b2d46c08b5`. Zaseban neizmenjen istorijski modul je
prošao 5/5 (`06-git-skip-diagnostic.log`); objekti nisu nedostajali. LAB launcher
sada postavlja kompletnu procesnu Git konfiguraciju samo za sopstveni checkout,
proverava stvarne HEAD i istorijske Git objekte pre kolekcije i ne menja test,
korisničku/globalnu konfiguraciju ili Git istoriju. Novi pokušaj:
**337 PASS, 0 SKIP, 0 XFAIL, exit 0**, Python 3.11.15, `06-final-regression-gitfix.log`,
manifest `final-checkpoint/ec75d2102eaf45c38e342f280e48acfb/manifest.json`.
Testiran je dirty patch SHA-256
`17646b6c0466c681ebef085668b32a33060683f68f178f9b4e1833b3d09610a0` nad
61ff0217; nezavisno je potvrđeno da je identičan commit delta-i 61ff0217→1468b3e0.
Nijedna preskočena provera nije prihvaćena kao PASS. Ostaju 25 upozorenja o
postojećim deprecated API-jima/test pluginima i Storage URL normalizaciji.

Native završna proba: `final-native/492c121771bd4a0db043a6d716526823/manifest.json`,
11/11 faza PASS, PG17.9, clean 61ff0217/tree12b11d58, `source_unchanged=true`.
Razlika do 1468b3e0 je samo offline testni launcher; svi app/SQL/native proof
fajlovi su identični. Cleanup=true. Svi stari RED i dva ranija čista ciklusa
ostaju. `cleanup-readback.json` naknadno potvrđuje odsustvo klastera i privatnih
app/commit konfiguracija za svih 11 poznatih sopstvenih run-ova, uključujući
prvi pad završnog Git zapisivanja; nije rađeno novo brisanje drugih resursa.

Šest novih Chromium izvršavanja na CLEAN 1468b3e0/tree803f7820, bez promena tokom
probe, nalazi se u `final-browser/`: word-eml, invoice, invoice-unknown, archive,
archive-corrupt i archive-truncated. Svako ima JSON/source identity, execution.log
i snimke. Sve PASS; 0 spoljnih pokušaja. Pregledani desktop/mobile snimci potvrđuju
raspored. Jedan browser nije prošao kompletan stvarni DB/Storage/Auth lanac;
razdvajanje dvojnika je zadržano. Primarna OS/SDK mrežna izolacija van navedenih
procesnih brojača nije ovim proglašena dokazanom.

Iz korena ovog checkout-a, sa već instaliranim Python zavisnostima i postojećim
javnim tokenizer cache-om (bez preuzimanja), ponovljivo za manje od pet minuta:

```text
python -m scripts.output10_lab.check --output ../output10-repeat --tokenizer-cache <postojeci-TIKTOKEN_CACHE_DIR>
```

Komanda ispisuje novi manifest i čuva stvarne DOCX/EML/ZIP fajlove i JUnit.
Za zasebnu stvarnu lokalnu DB crash probu (PG17 alati, ne root/admin):

```text
python -m scripts.output10_lab.invoice --output ../output10-repeat-pg
python -m scripts.output10_lab.invoice --output ../output10-repeat-pg --different-keys
```

Svaki poziv mora da završi i potvrdi cleanup pre sledećeg. Za browser se koriste
postojeći Python Playwright/Chromium i Node: `tests/output10_word_browser.py`,
`tests/output10_invoice_browser.py`, `tests/output10_archive_browser.py`.
`OUTPUT10_WORD_FILE`, `OUTPUT10_EML_FILE`, `OUTPUT10_ARCHIVE_FILE` se postavljaju
na artefakte prethodnog manifest run-a; `OUTPUT10_INVOICE_MANIFEST` na njegovu
zasebnu native PG probu; `OUTPUT10_EVIDENCE` na novi sopstveni direktorijum.
Unknown/corrupt/truncated varijante imaju zasebne 0/1 promenljive opisane u testu.
Ove adrese/fajlovi nisu prava Vindex/Gmail sesija i ne daju pristup produkciji.

Budući CI: Test Suite 2 + Runtime 3 + Security 6 = 11 postojećih poslova nad
stvarnim PR merge checkout-om. Pored njih nedostaju kvalifikovan #10 servisni
adapter/dva čista ciklusa i poseban browser/file gate. S17/B4/#9/S13 ograničenja
grane i V2 NG push-only filter ne smeju dati lažni PASS preskakanjem. Puni SAST/
Semgrep informativni nalazi i timeout-i moraju biti pročitani, ne izjednačeni sa
nula nalaza. Nijedan od tih CI poslova nije pokrenut ovim nalogom. Aktuelna
raspoloživa buduća kvota/trošak je UNKNOWN dok se ne potvrdi pre konkretnog
odobrenog dispatch-a; izvršene lokalne radnje imaju dodatni trošak 0.
