> Aktuelno24.12.2026: [FINAL SERVICE503 recovery](NIGHT01_OUTPUT10_503_RECOVERY.md).
> PR135 head38bbfdce/merge07f273c8 zavrsio je10SUCCESS/2FAIL. Novi lokalni
> programd534e21d/tree444f327e ima po211PASS naPython3.11/3.13, bezSKIP/XFAIL.
> LOCAL_DIAGNOSTIC_QUALIFIED; stvarni servisni uzrok jos UNKNOWN; novi ciklusi/CI
> NOT_RUN. SECURITY_BLOCKED / NO_GO_RELEASE. Nema novog push-a, merge-a,
> deploy-a ili aktivacije. Sledeci tekst je istorijski checkpoint, ne novi PASS.

---

> Aktuelno: [CI oporavak / revizija 7](NIGHT01_OUTPUT10_CI_RECOVERY.md). Odobreni 10494951 ima 9/12 SUCCESS; novi lokalni program 13dea7e0 ima zasebne dokaze i nije pushovan. Puni novi servisni ciklusi i CI NOT_RUN; NO_GO_RELEASE. Prethodna evidencija ispod je istorijska.

# Bojan #10 — lokalni ugovor i review paket

Aktuelna lokalna dopuna 22.12.2026: pravi Gmail create/read transport i serverski canary su implementirani na e0d630c9 / tree d046bd7d. Puna lokalna kapija ima 771 PASS / 1 obavezni ordinary invoice lost-ack FAIL; novi GATE2 i CI NOT_RUN. [Jedini ažurirani release paket](NIGHT01_OUTPUT10_RELEASE_PACKAGE.md) i [implementacioni dokaz](NIGHT01_OUTPUT10_GMAIL_IMPLEMENTATION.md) su aktuelni. Pillow pin/skener nisu menjani; produkcija nije menjana.

Istorijski izvršeni ishod na PR135 b7ff7722 / merge c7e2627d: GATE1 i GATE2 PASS u deklarisanom obimu; izdanje NO_GO zbog Pillow dependency-scan FAIL. [Tadašnji review](NIGHT01_OUTPUT10_FINAL_REVIEW.md) ne kvalifikuje novi lokalni adapter ili SQL177/178. Sledeći početni inventar i ranije zabrane objave su istorijski; kasnije uslovno ovlašćenje iskorišćeno je za taj PR135/CI, bez merge-a/deploy-a. Novi rad je ponovo LOCAL_ONLY.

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

## Nastavak zatvaranja kapija — 22.12.2026.

Ovaj odeljak dopunjuje prethodni dokaz; ne menja istorijskih 337 PASS/šest browser
scenarija u potvrdu novog sadržaja. Početni čist kandidat bio je d527f762910a0e2cbcb10a2d0bedfcf1217c466f,
tree e8ad73d090d99b4f3a88589958675fd9358c5e12. `git ls-remote https://github.com/benny13n-creator/vindex-ai.git refs/heads/main`
potvrdio je nepromenjen main/base 139d5e22003c68c4dc7c7c23b29dc5b20ec605d0.
Ista odvojena grana čuva istoriju i sve RED dokaze; nema reset-a ili tuđih izmena.

Programski checkpoint je **7a42e3ccc7f51c0d262f5fe40f913e12119f0cc3**, tree
**e0a9fe6c50560acafac931d74f96ca27c49ffb55**. Kasniji završni docs/manifest commit
ne menja program. Jedan postojeći `NIGHT01_OUTPUT10_REVIEW.json` čuva stare dokaze
i odvojeno `closure_20261222`, sa proverom jednakosti relevantnih fajlova.

### 1. Spis — zatvorene rupe i otvoren obuhvat

`NIGHT01_OUTPUT10_CASE_MATRIX.json` ima 69 statički pronađenih definicija tabela,
sa izvorom/linijom/hash-om, pozivaocima, scope-om, vlasnikom i statusom. Ovo nije
dokaz da je 69 modula izvršeno. Trinaest kategorija sada se izvozi; ostali podaci
imaju eksplicitnu granicu ili blokadu. Trezor i portal imaju druge kanonske
originale/dozvole; nisu zamenjeni OCR-om, rekonstruisanim PDF-om ili prećutno
izostavljeni kao uspešan ceo spis. Neprazna nekvalifikovana kategorija zaustavlja
izvoz. Nepoznata nova tabela, nedostupan katalog ili nepotpuna stranica takođe
ne daju uspešan ZIP. Prazan odgovor sa uskraćenim pravom nije dokaz odsutne šeme.

Dodati su istorija predmeta, dokazi, radni timeri, Case Actions i zadaci, kao i
poznata putanja ručno sačuvanog originala. I dalje se koristi postojeći AES/
Storage reader i B4 FK/hash put, bez novog skladišta ili alternativnog dešifrovanja.
Ručno sačuvan original bez kanonskog original-checksum polja proverava se ponovo
pre predaje; hash ekstrahovanog teksta ne postaje hash originala. Svaka kategorija
čita se stranicama 50, do pregledanog limita 200, uz tačan zbir i završni snapshot.
Te vrednosti su lokalni release limiti, ne kanonski kapacitet ili SLA.

Nezavisan `closure_expected.json` je zamrznut pre izmene exporter-a. Stroži API
test poredi ceo ZIP: članove/ID-jeve/bajtove/hash-eve/brojeve, tri originala uključujući
ručni upload, očuvane odluke i nedozvoljene markere. Izostavljen član i zamena
ID-a uz isti broj stavki obaraju kontrolu. Posebno je provereno 123 beleške preko
više stranica. Postojeće provere pokrivaju nestali/izmenjen original, skraćen batch,
opoziv, promenu snapshot-a, limite i cleanup privremenog ZIP-a/prekid stream-a.
Novi modul JSON ne iznosi ni ugnježdene application-only prompt/credential/storage
ključeve; originalni fajl i tekst nacrta se tim filterom ne prepravljaju.

RED: `01-scope-RED.log` (2 pada), `01-unqualified-RED.log` (2 pada),
`01-nested-metadata-RED.log` (1 pad), `07-complete-claim-RED.log` (1 pad).
To su sintetički nalazi, ne tvrdnja o opaženom curenju produkcionih podataka.
GREEN: konačnih 367 provera; V2 sada jasno kaže da ovo nije ceo spis svih modula,
a API vraća `complete:false` i `scope_version:qualified_case_snapshot_v1`.
**Kapija 1: PASS_LOCAL za navedene korekcije; BLOCKED za ukupan „ceo spis“.**

### 2. EML i testni nacrt — bez lažnog Gmail uspeha

Postojeći Gmail ugovor je readonly. Nije pronađen odobren draft/create/readback
writer ni potvrđen izolovan nalog/scope za ovu probu. Nema promene OAuth opsega,
traženja tokena, korišćenja produkcionog naloga ili stvarnog Google poziva.
**LIVE_GMAIL_NOT_RUN** ostaje tačan status.

Dodati adapter je izričito **LOCAL_TEST_DRAFT_ONLY**, bez live HTTP transporta ili
metode slanja. Uključivanje zahteva namenski LAB binding, `R13_OUTPUT10_ACCEPTANCE=1`
i lokalni gateway; u redovnom procesu adapter ne postoji. POST prvo trajno beleži
pokušaj preko kanonskog audit writer-a. Lokalni SQL175 predlaže jedinstvenost tog
pokušaja i ishoda. Izgubljena potvrda prvo čita evidenciju; nepoznat prihvaćen poziv
ne proizvodi automatsku novu create. Posebno se čuvaju NOT_SENT, OUTCOME_UNKNOWN i
potvrđen testni readback. NOT_SENT nema automatsko ponavljanje; kontrolisano ručno
razrešenje/nov pokušaj istog artefakta još nije implementiran kao live Gmail tok.

V2 prikazuje nepromenljivi sačuvani pregled primaoca, naslova, tela, naziva/MIME i
SHA-256 istog DOCX-a pre izričite potvrde. Provereni su dve konkurentne potvrde,
GET/replay, izgubljen audit ACK, pogrešan readback, drugi predmet i OFF. Konkurentni
ASGI test ima imenovan DB dvojnik; stvarni PG posebno dokazuje unique constraint.
To nije dokaz dva stvarna draft worker procesa ili servisnog restarta adaptera.
Tri browser probe potvrđuju refresh, predmet B i nula slanja; UNKNOWN ostaje vidljiv
bez drugog pokušaja. Statički RED starog d527 router-a (`02-baseline-static-RED.log`)
je samo dokaz odsutne putanje, ne izvršeni stari provider crash test.

**Kapija 2: PASS_LOCAL_TEST_ADAPTER / PASS_LOCAL_EML; pravi Gmail NOT_RUN.**

### 3. Izvršeni dokazi i granica pune servisne probe

Svi novi artefakti su u sestrinskom `output10-evidence/closure-20261222/`:

| Dokaz | Stvarno izvršenje | Identitet i ograničenje |
|---|---|---|
| `final-scope/ba84b6b3f0c24dd98c620216d5578574/manifest.json` | 367 PASS, 0 SKIP/XFAIL, exit 0, Python 3.11.15; 25 postojećih upozorenja | Čist bff79c47/tree3dfaa9fd; do 7a42e3cc promenjen samo browser selektor, svi fajlovi unit gate-a identični |
| `final-native/bb97ad5604194beca46d3563671b993c/manifest.json` | 12 faza, PG17.9; commit vidljiv nezavisnoj sesiji, gašenje pre ACK, novi API, isti ID/broj, različiti paralelni ključevi; cleanup=true | Čist 248be135/tree3ad7db7a; svi SQL/financial/API/native runner fajlovi identični završnom programu; Auth/native SQL transport dvojnik |
| `native/a1b1a4d56aae4b378a0d6447defc2fe7/manifest.json` | 12 faza; paralelni isti ključevi; cleanup=true | Raniji dirty identitet i hash-evi sačuvani, nije proglašen clean završnim SHA-om |
| `final-entry/{word-eml,test-draft,test-draft-unknown}/browser.json` | 3 PASS na čistom 7a42e3cc, desktop/mobile, tačni MIME/DOCX bajtovi, refresh i B | Stvarni Chromium/V2; HTTP/Auth/DB/Storage/provider dvojnici |
| `final-browser/{invoice,invoice-unknown,archive,archive-corrupt,archive-truncated}/` | 5 PASS na čistom bff79c47; isti produktni JS i testovi na 7a42e3cc | Dvojnici; ZIP je kvalifikovan podskup, ne kompletan spis |
| `08-manual-start-GREEN.log` | Proverena start komanda, lokalna ulazna stranica i čišćenje Node procesa | Sintetički memorijski fixture, ne GoTrue/DB acceptance |

Sačuvani su i pomoćni FAIL-ovi: `04-regression.log` (356 PASS + 10 setup ERROR),
sa zasebno potvrđenim `Filename too long` pri Git init. Ispravljena je samo
privremena fixture putanja; negativne provere stvarnih Git objekata/porekla su
prošle. `06-manual-start.log` beleži nedostupnu fixture ulaznu rutu; popravljena je
u lokalnom fixture API-ju. Browser snimak `final-browser/word-eml/FAIL.png` pokazuje
da je vidljivi predmet otvoren, dok je test čekao prvi skriveni link istog naziva.
Selektor je usmeren na postojeći vidljivi naslov, bez slabljenja očekivanja.
Završne probe su odvojene u `final-entry`, a stare greške nisu prepisane.

Postojeći odobreni puni LAB je Ubuntu Actions r13/B4/S13, sa sopstvenim imenovanim
resursima i cleanup-om. Ovde nije potvrđen odgovarajući lokalni Linux engine;
udaljeni CI za ovaj kandidat nije odobren. Dodatno, kapija 1 ne dozvoljava da se
podskup ZIP-a proglasi potpunim završnim servisnim rezultatom. Zbog toga nisu
izvedena dva čista #10 ciklusa GoTrue→PostgREST→PG/RLS→Storage→API→V2.
`service_contract.py` i 12 njegovih provera kvalifikuju samo buduću admission/
verdict proveru: stvarni merge ref/roditelje/tree, origin/branch, nedostajuće
objekte i odbijanje parcijalnog ZIP-a ili NOT_RUN koraka. Ne pokreću LAB.
Nedovršeni servisni nacrt je sačuvan privatno van kandidata; ne predaje se kao
pokretljiv puni prihvatni adapter. **Puna servisna komanda/adapter: BLOCKED pre
upotrebe kompletnog ZIP-a; izvršenje: NOT_RUN.** Stare S13/B4 komande nisu zamena.

SQL175 je novi **lokalni predlog**, bez startup/produkcione primene. Koristi
postojeći audit i backend-only metadata RPC sa proverom vlasnika; ne stvara nove
uloge. SQL174 i sve ranije migracije su nepromenjene. Tačni Git blob bytes/hash-evi
su u jednom review manifestu. CODE_OFF odbija putanje pre DB factory poziva,
ne aktivira adapter niti zahteva nove produkcione šeme. Nema promene plana,
tajni ili aktivacije. Safe-stop čuva fakture, povezane stavke, originale i audit;
nikakvo brisanje radi rollback-a niti povratak na nezaštićen ON writer.

### 4. Odluka i ponavljanje

**NO_GO za ukupno zatvaranje #10 ili release.** Lokalni dokazi ostaju ograničeni.
Prvi konkretan naredni zadatak je kvalifikacija originala iz Trezora/portala u
postojećem case izvozu, sa njihovim stvarnim kanonskim čitaocima i pravima;
bez toga nema „ceo spis“ PASS niti završne pune servisne probe. Ostali nerazjašnjeni
moduli su imenovani u matrici i blokiraju uspeh kada imaju podatke.

Za pet minuta može se ponoviti lokalni gate komandom `python -m scripts.output10_lab.check`
iz prethodnog odeljka ili otvoriti provereni fixture komandom iz
`NIGHT01_OUTPUT10_BOJAN_GUIDE.md`. Vodič ne sadrži kontrolne rezultate; rubrika je
zasebna u `NIGHT01_OUTPUT10_CONTROL_RUBRIC.md`. Bojan nije kontaktiran niti je
popunjeno vreme/stručna ocena u njegovo ime. LAWYER_ACCEPTANCE_NOT_RUN.

Nema push-a, PR-a, CI-ja, merge-a, deploy-a, produkcionih poziva/migracija, stvarnih
spisa, Gmail-a, slanja, naplate, SEF-a, aktivacije ili novog troška. Nije otvoren
sledeći sprint. Budući Actions obim i raspoloživa kvota ostaju UNKNOWN dok nisu
konkretno provereni pre zasebno odobrenog izvršavanja.

## Uslovni završni nalog — novi lokalni checkpoint

Nalog sada izričito odobrava uslovni push/Draft PR/besplatni CI/merge i jedan
CODE_OFF deploy za #10. Ranije rečenice o nepostojanju tog odobrenja opisuju
istorijski presek. Udaljene radnje nisu izvršene: **GATE 1 još pada**. Nije
proglašen PASS svih tehničkih kapija niti je zatražen ponovljen opšti pristanak.

Početak: čist 3b831c49e0e4c5ba3ac286c9e0d9ef9414370662 / tree
04d6291dcd304934c73f3eb777e99f9c76a00ac8, nad nepromenjenim main-om
139d5e22003c68c4dc7c7c23b29dc5b20ec605d0. GitHub main ponovo potvrđen konektorom
na početku i pri predaji. Render get_service/list_deploys potvrđuje postojeći
workspace tea-d7fvkmn7f7vs73dk4ld0 i vindex-ai srv-d7fvttpj2pic7383bc7g, isti live
SHA, prethodni zdrav deploy dep-dckphi5bedkc7382grcg, main granu, auto-deploy OFF i
previews OFF. Postojeći Starter plan nije promenjen. Nije očitavan ceo env niti
produkcioni redovi/ključevi. Preflight dokaz: final-release-20261222/PREFLIGHT.json.
Aktuelna Actions kvota nije proglašena potvrđenom; ništa nije pushovano/dispatch-ovano.

### Izvršene korekcije

- Trezor koristi isti postojeći Storage/AES format. `_stored_klijent_original`
  je izdvojen iz postojećeg reader-a, a redovno PDF preuzimanje i dalje dodaje
  watermark. Namenska arhiva čuva originalne bajtove, uz postojeći download_document
  minimum role, vlasništvo klijenta, pripadnost dokumenta predmetu, vidljivost
  neobrisanog dokumenta i strogi postojeći klijentski audit pre čitanja.
- Portal koristi postojeći privatni plaintext bucket, case/advokat provere,
  poznati owner/case Storage prefiks i bounded transport. Nema signed URL-a,
  token_hash-a ili preuzimanja URL-a iz zapisa u arhivi. Proveravaju se stvarna
  veličina, ponovljeno čitanje i trenutna prava pre i tokom predaje.
- Case/client veze izvoze se kao postojeći predmetni metapodaci sa složenim
  ključem, uz case-owner granicu. Ne čita se ceo klijentski profil ili njegov
  dosije. Poverljivi identifikatori klijenta nisu implicitno otkriveni.
- Dodati su nezavisan fixture/manifest i A/B/C kontrolni originali. Za A se
  proveravaju svi ZIP članovi, ID-jevi, dužine/hash-evi i četiri stvarna originala.
  Posebno se proveravaju po 52 Trezor/portal originala preko dve stranice, iste
  prikazne datoteke, druge kancelarije, promena sadržaja bez promene veličine,
  pad Storage-a/audita, opoziv role i promena prava tokom stream-a. Soft-deleted
  Trezor dokument ostaje sakriven po postojećem reader ugovoru.

Nisu dodati SQL, zavisnosti, workflow, prava, flagovi, konfiguracija ili usluge u
ovom nastavku. SQL174/175 ostaju raniji lokalni predlozi; ništa nije primenjeno
u produkciji. Kanonski klijentski role/ownership helper-i su ponovo upotrebljeni;
nije uveden novi RBAC niti writer originala.

### Tačni dokazi i kapije

Programski checkpoint: **f972914cd16484640779df371a41c463d172d581**, tree
**42f64c9e2c40fbc95c930915d53bfc2d477ceef4**. Posle testiranog čistog 4770ab2d
dodat je samo eksplicitan RED acceptance node; aplikacioni fajlovi su identični.
Završni docs commit je zaseban i ne menja program. Svi dokazi su u sopstvenom
`output10-evidence/final-release-20261222/` i vezani za svoje izvršene identitete.

| Provera | Ishod | Dokaz i granica |
|---|---|---|
| Trezor/portal početni prihvat | RED → GREEN | 01-linked-RED.log, 18 ciljanih provera u 05-linked-pages.log; Auth/Storage dvojnici |
| Case/client veza | RED → GREEN | 07-case-link-RED.log i 07-case-link-GREEN.log (27 povezanih provera) |
| Pogođene regresije | 427 PASS, 0 SKIP/XFAIL, exit 0 | final/4509e24f3b80495db25321343cbebc21/manifest.json; čist 4770ab2d, 25 postojećih upozorenja; zadržane stare provere i dodat klijentski/portal regresioni obim |
| PostgreSQL politike i module guard-i | 7/7 PASS_LOCAL_POLICY_ONLY, PG17.9 | final-policies/b7bb0b5c56a24196bdc6b030d98c42b3/manifest.json; stvarne DB uloge/RLS, Auth funkcije i query transport su imenovani LAB dvojnici |
| Faktura, commit/ACK, restart i paralelni replay | 12 faza PASS_LOCAL_PG_SCOPED | final-invoice/0616318943e4421fabfede568f8142d7/manifest.json; isti ID/broj, nezavisan commit readback, dve stavke, rollback kontrola, PDF/CSV; Auth/native SQL transport dvojnici |
| Novi ZIP kroz V2 | PASS_LOCAL | linked-browser/archive-browser.json + desktop/mobile snimci; stvarni Chromium, HTTP/Auth/DB/Storage dvojnici, nezavisno raspakivanje četiri originala, 0 spoljnih pokušaja |
| Pokretanje privatne ručne probe | PASS_LOCAL_FIXTURE_START | 10-manual-start.log; komanda u Bojanovom vodiču; fixture se po zaustavljanju očisti, nije pravi servisni restart |
| **GATE 1: ceo predmetni spis** | **FAIL** | 09-GATE1-RED.log, `tests/output10_whole_case_acceptance.py::test_whole_case_claim_is_required_before_service_acceptance`; `GATE1_WHOLE_CASE_NOT_QUALIFIED`, API complete=false |
| GATE 2: dva cela real-service ciklusa | NOT_RUN | Zavisna kapija ne može koristiti nepotpun ZIP; kompletan #10 launcher još nije kvalifikovan |
| Stvarni Gmail / Bojan | NOT_RUN / NOT_RUN | Nema potvrđenog Vindex draft/write test naloga i readback-a; nema ličnog prihvata |
| Push / CI / merge / deploy | NOT_RUN | Uslov za udaljeni release nije prošao; nijedan CI SUCCESS nije prisvojen |

Sopstveni PG klasteri i API procesi iz navedenih proba imaju cleanup potvrdu;
raniji RED/PASS i stari korisnikovi serveri nisu resetovani ili brisani. Nula
stvarnih modelskih/Gmail/send/SEF/payment poziva i nula dodatnog troška.

### Preostali stvarni razvojni posao — bez ublažavanja kriterijuma

Matrica sada razlikuje **16 izvoznih kategorija, 46 nekvalifikovanih definicija,
6 izričitih tehničkih/pristupnih isključenja i 1 delimičan intake source reader**.
GATE 1 nije zatvoren samo zato što su Trezor i portal dodati. Neprazan preostali
modul i dalje odbija kompletan izvoz. Nije preimenovan u opcioni sadržaj.

Konkretni otvoreni primeri: workflow instances/koraci zahtevaju njihove kancelarijske
provere, intake child zapisi svoje parent/source veze, a Beni/autonomy projekcije
trenutnu vidljivost izvora. Direktan owner-filter nije zamena za te ugovore.
Pored toga kanonski `uploaded_documents` iz 057 ima extracted_text, naziv/tip i
predmet, bez Storage/original reference; iz samog teksta nije moguće dokazati
originalni fajl. Takav zapis ostaje nepotpun dok se poreklo stvarno ne razreši.
`MODULE_READERS.json` u evidence-u mapira postojeće pozivaoce za nastavak; nije
potvrda da su ti moduli kvalifikovani ili da se stari redovi smeju backfill-ovati.

Ovo je preostala implementacija i dokazivanje. Nije proglašena spoljnim operator-
odobrenjem koje bi Benjamin trebalo ponovo da daje. Za CODE_OFF release ostaju
obavezni završetak GATE 1, kvalifikovan jednokomandni servisni launcher i dva čista
GoTrue/PostgREST/PG/RLS/Storage/V2 ciklusa, review i 11+1 stvarno izvršenih CI poslova
na istom PR merge checkout-u, pa post-merge rezultat. Nijedan od tih koraka nije
zamenjen ranijim lokalnim PASS-om. **NO_GO za merge i deploy; #10 nije zatvoren.**


## Završni korektivni nalog — pregled svih 62 kategorije (2026-12-22)

Program e380d56e37564abf79f97d6aa180d3e510331d4c / tree
9f05b33331f17086ec32bf826bf70938ee2c14f7, nad main-om 139d5e22.
Jedina CASE_MATRIX.json sada klasifikuje svih 62: 35 obaveznih, 20 zaštićenih
projekcija, 5 izvedenih koji se čuvaju, 2 nerazjašnjene istorijske kategorije.
`events` nije proglašen u celini sistemskim, jer payload nosi poslovne odluke.
Dodatno su dokazani workflow_steps i memory_entries kao parent/entity putanje.
Potpuna tabela, razlozi, kanonske reference i otvorene granice su u
NIGHT01_OUTPUT10_SCOPE_REVIEW.md. Ovo nije implementacioni PASS 62 kategorije.

Sačuvan RED za wildcard predmet_klijenti: nova kolona ulazila je u ZIP.
Fiksna lista dozvoljenih polja rešava taj slučaj. SQL175 na stvarnom PG17
ne vidi neprazne child/entity zapise. Novi aditivni lokalni SQL176 otkriva
roditeljsko/FK zatvaranje i entity veze; 7/7 catalog/ACL provera PASS, uključujući
nepoznat novi child tip i odbijanje PUBLIC/grant-option/NULL-default ACL drifta
bez izmene funkcije. Runtime odbija neprazne još nekvalifikovane child zapise.
Ne daje im izvozno ovlašćenje niti zaobilazi module guard-e.

516 lokalnih provera PASS, 0 SKIP/XFAIL, 25 postojećih upozorenja, na čistom
e380d56e. Prvobitni GATE1 test je zasebno izvršen i ponovo je FAIL
GATE1_WHOLE_CASE_NOT_QUALIFIED. 16 parcijalnih reader-a ostaje; 46 još nije
potpuno implementirano/kvalifikovano, uz dve dodatne parent/entity obaveze.
GATE2 i uslovno izdanje nisu izvršeni. Kompletan #10 launcher/workflow nije
kvalifikovan. Nije predstavljeno da je nedostajući izvršni kod spoljašnja
operator-odobrenje blokada ili da Windows Docker zaustavlja dozvoljeni Ubuntu CI.

Novi dokaz: scope62-corrective/final-regression/5472eb3c51964ec7bec37cfa5357ce37/
manifest.json i final-catalog-pg/c69caef08ad54773b07cc966316bab81/manifest.json.
PG17/catalog dokaz koristi Auth funkcije i Storage metadata dvojnike; nije
GoTrue/PostgREST/Storage/V2 PASS. Cleanup potvrđen i posle ranijeg 42P01 FAIL-a.
427/7/12/četiri originala i raniji RED ostaju sa svojim starim izvorima.
Nema promene finansijskog writer-a, 174/175, kanonskih original reader-a ili UI-ja.
Nema push-a, CI-ja, merge-a, deploy-a, produkcionog SQL-a/konfiguracije,
aktivacije, stvarnog Gmail-a, slanja, spisa ili dodatnog troška. **NO_GO.**


## Izvršni nastavak svih grupa — ff7636a7

Program `ff7636a7f3d056b3022c7bb0ef5b271778dbf6ee` / tree `5f42b35a76156658261b63043050b300d8909ba9`: 62 početne kategorije, šest parent/entity putanja i osnovne party/decision/invoice-log projekcije povezane su sa postojećim exporter-om. Zajednički nezavisan manifest: 73 JSON kategorije, 95 identiteta i četiri originala; namerno izostavljanje ili jednako brojna zamena pada. Neprazna legacy tabela bez originala dobija LEGACY_ORIGINAL_UNAVAILABLE; nema rekonstrukcije ili tihog izostavljanja. Puni trenutni pregled je NIGHT01_OUTPUT10_SCOPE_REVIEW.md.

649 komponentnih/GATE1 provera PASS na čistom programu, bez SKIP/XFAIL, 25 postojećih upozorenja. SQL176 12 PG17/catalog/ACL PASS, puni kanonski bootstrap/kolone PASS i 12 finansijskih faza PASS uz imenovane Auth/transport/Storage metadata dvojnike. Četiri Chromium scenarija (ispravan ZIP, pogrešan hash, prekinut download, nepotvrđen obuhvat) PASS; desktop/mobile snimci pregledani. Sve komande, source fingerprints i stari RED ostaju u executable-readers evidence-u.

Implementirani su jednokomandni r13/B4 servisni launcher i jedan ciljani workflow za dva čista ciklusa. Puni audit090 ide posle043/081, a stvarni PG17/REST preflight pre fixture-a. GoTrue i PostgREST se ne menjaju dvojnicima. Lokalni create/read MIME witness je jedini provajderski dvojnik; nema send ugovora. GATE2/udaljeni CI još NOT_RUN, pa merge/deploy još nisu dozvoljeni tehničkim rezultatom. Ranije uslovno ovlašćenje za besplatni CI/izdanje važi tek posle stvarnih zelenih kapija.

CI dopuna: postojećih 11 redovnih poslova sada primenjuje isti strogi #10 Git/origin/merge-ref/parent/tree ugovor umesto NOT_APPLICABLE. Dve nove regresije prvo RED, zatim ceo pogođeni CI skup 137 PASS, 0 SKIP/XFAIL, Python3.11.15/seed20261222/exit0. Sačuvani su konkretni dijagnostički padovi nepotpune procesne Git konfiguracije i Windows cp1252 čitanja; procesna izolacija i -X utf8 daju GREEN bez promene starih očekivanja. Runtime, SQL i servisni launcher ostaju jednaki testiranom ff7636a7. Novi udaljeni CI i oba servisna ciklusa i dalje NOT_RUN u ovom checkpoint-u.


## Prvi PR135 servisni/CI pokušaj — sačuvan RED

PR135 head cd65205552486b747db9b6769754413cafcc0b96, stvarni merge1c3267160cbc4551d535af6e77910ba6eded5a3e/tree5990858b7159e838da838692ac5a922cccb90724 nad139d5e22. Run51023346697/job157528656586 je primenio puni kanonski bootstrap/REST preflight i podigao stvarni PostgreSQL17.6, GoTrue, PostgREST i Storage. Fixture je FAIL pre browsera; phase dijagnostika nije pokrila sve izuzetke. Oba ciklusa nisu izvršena. Cleanup sopstvenog c1 klastera/kontejnera/mreže/volumena i build image-a PASS. To nije GATE2 PASS.

Security run51023346048: core Bandit i Semgrep PASS; Gitleaks prijavljuje0leaks, ali završna stroga source provera pada zbog generated results.sarif. Isti uzrok pogađa bandit/semgrep JSON izveštaje unutar checkout-a. Ispravka pomera samo te proverene output putanje u RUNNER_TEMP, ne ignoriše dirty source niti menja skenere/pravila/nalaze. Početni2RED →139PASS; dopuna svih3report putanja i bezbedne fixture dijagnostike17PASS. Udaljeni novi tree još NOT_RUN.

Dependency scan je FAIL za pillow13.0.0 / CVE-2026-137940. Zvanični advisory GHSA-rr9w-vmjp-9cg9 navodi patched13.1.0; javni PyPI metadata u ovoj proveri ima latest13.0.0 i nema13.1.0. Nema novog scanner izuzetka ili neslužbenog binarnog backport-a. Ovo blokira merge/deploy dok objavljena i kvalifikovana ispravka ne postoji ili zasebna važeća bezbednosna odluka ne promeni taj uslov. Ne blokira nezavisan završetak servisnog dokaza. Izvori: https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9 i https://pypi.org/pypi/Pillow/json.

PR135 drugi servisni pokušaj: run51024441012/job157532359989, merge3b8c99ca5d34c6234ad749b0e25d6ac9a5402934/treeb3559fc600f45ecd57fcef8cabe4f3ce92fa747c. Dokazan prvi uzrok: PRIVATE_BUCKET_LOOKUP/HTTP400/OUTPUT10_PRIVATE_OWNED_BUCKET_REQUIRED. Pinned Storage API vraća400 za odsutan bucket; fixture je prihvatao samo404. Uska LAB korekcija koristi create-only operaciju u sopstvenom svežem targetu, zatim zahteva nezavisni GET sa istim ID-jem i public=false. Ne odobrava401/403/500, javni bucket ili nepoznato ime. 22 ciljana testa PASS, exit0; to nije stvarni Storage/browser PASS novog tree-a. Drugi pokušaj cleanup PASS; sva tri Security report/checkout problema zatvorena novim CI-jem, dependency Pillow i dalje FAIL. GATE2 i merge/deploy još nisu kvalifikovani.

Treći servisni RED (run51025390874/job157535590380, headc082eb58/mergee100b35a/treeed580a64): PRIVATE_BUCKET priprema je prošla; REAL_RLS_KLIJENT_DOKUMENTI/HTTP200 odbija pogrešno fixture očekivanje jednog direktno vidljivog reda. Kanonski002 kdok_service_all dopušta samo service_role; raniji neizmenjeni linked_policies.py:103 već zahteva authenticated owner=[] i backend module guard za pozitivno čitanje. Fixture je usklađen sa tim ugovorom, bez promene RLS-a ili prava: vault owner/foreign oba0; predmeti/portal tačan izabrani ID za vlasnika i0za tuđeg. Prazan vlasnički predmet/portal, bilo koji tuđi red i direktan vault sadržaj ostaju FAIL. Pozitivan Trezor prolaz i dalje zahteva stvarni kanonski backend reader i iste originalne bajtove u browser ZIP-u; nije zamenjen ovom proverom nule. Cleanup trećeg pokušaja PASS.

Prvi puni Python3.13 CI (run51023346140/job157528654438):16021PASS/1FAIL/189SKIP/2XFAIL/13subtests. Jedini FAIL je postojeća obavezna kapija test_z017_registar_offset.py::test_nijedan_range_nije_nezasticen za dva nova archive reader-a. Minimalna korekcija stvarno koristi shared.stranicenje.strana_ili_prazna sa novom identično filtriranom count-query instancom. Strogi snapshot count/length uslovi ostaju: nestanak redova između stranica daje503, ne potpuni ZIP; samo PGRST103 se prevodi u proverenu praznu stranu, PGRST301 se propagira. Novi8pagination i postojećih9Z017 provera17PASS/exit0. Prvi lokalni testni pokušaj je imao pogrešan owner-filter fixture za case-scoped beleske; sačuvan je, a kontrola je preneta na kanonski owner-scoped predmet_dokumenti bez promene pristupnih pravila. Pogođeni kompletni offline/GATE1 skup se ponovo kvalifikuje na novom programskom checkpoint-u.

Četvrti servisni pokušaj (run51026278237/job157538608805, head25a8c98b/merge952f4d76282e8961bbf17d46fd609ffc93b7882f/tree5528efae): stvarni GoTrue login PASS, fixture4Storage originala PASS, šest stvarnih RLS proba PASS (vlasnik predmet1/portal1/vault0, tuđi0/0/0). Browser je FAIL u WORD fazi/TimeoutError; snimak sačuvan i pregledan, ne resetuje se radi tvrdnje PASS. Dijagnostika je dopunjena sa isključivo method/path/status, nazivom čekanog DOM selektora i ograničenom JS klasom/propertijem, bez zaglavlja/tela/tokena. Pozitivan Word/ZIP browser dokaz još nije izvršen. Cleanup PASS. Puni lokalni pogođeni skup posle paginacije:678PASS/2FAIL, oba FAIL su tačan reader-hash drift u verzionisanoj scope matrici. Matrica je osvežena postojećom --write komandom; poslovni očekivani manifest nije promenjen.

Na čistom9852d779/tree8fe9d0a5 svih680offline/GATE1/regresionih provera PASS,0SKIP/XFAIL,25postojećih upozorenja, source_unchanged=true, network unexpected=0. Manifest executable-readers/frozen-qualified/5b5a426c48984558b80fdb5ba71fd3d5/manifest.json. Prethodnih680PASS sa source_unchanged=false ostaje NEKVALIFIKOVAN pokušaj, nije zamenjen zelenim zbirom.
Peti stvarni servisni pokušaj (run51028066843/job157544728430, merge927868d5b1b96d1f5220cc1e7e2adaaab4265210) dokazuje WORD_CONTEXT_HTTP200, current_revision2 i vidljivu izvozni kontrolu, bez JS greške. Tačan timeout je nc-tekst.fill: izvorni fixture je imao samo n06.rev i nije uključio kanonski152 source revision, pa normalni GET ispravno označava izvor nepouzdanim i zaključava editor. Umesto DOM/readonly zaobilaženja, LAB bootstrap je dopunjen celom neizmenjenom152, a početni sintetički nacrti sada nastaju posle originala sa snimkom iz postojećeg _kontekst_predmeta, pravim hashom/istorijom i nezavisnim _n06_izvori_svezi readback-om. Nema modela/generisanja/odobrenja; ovo ostaje imenovan seed za #10 početnu reviziju. 38ciljanih launcher/source provera PASS; novi puni SQL bootstrap i stvarni servisni pokušaj još zahtevaju dokaz. Cleanup petog pokušaja PASS.

Dopunjeni bootstrap sa celom kanonskom152/174/175/176 je PASS_LOCAL_SQL_REHEARSAL_ONLY na čistomb4d5ccbc/tree00a09d6f, stvarniPG17 i neizmenjeni raw SQL, manifest output10-evidence/p152/512ccbb1c1c64f94a418151468b859a8/manifest.json. Prvi152 preflight je očekivano odbio native owner s13_lab_bootstrap umesto postgres; rehearsal infrastruktura sada pravi postgres NOLOGIN samo u svom novom klasteru i pod njim kreira objekte, bez slabljenja kanonske provere. Dve duže native output putanje nisu pokrenule initdb; kraći sopstveni output (data183umesto223znaka) radi. Sačuvani su svi FAIL pokušaji i cleanup; nije pripisan nedokazan konkretan Windows uzrok. Auth funkcije i Storage metadata i dalje su izričito native infrastrukturni dvojnici, ne GoTrue/PostgREST dokaz. Stvarni Ubuntu servisni ciklusi tek slede na ovom kandidatu. Nema produkcionog SQL-a, prava ili konfiguracije.

Lokalni privatni IPC preflight: postojeći API kontejner je podrazumevano root, dok fixture/browser/host witness koriste runner UID, a MIME/session fajlovi su0600. Nova eksplicitna kontrola je RED za različit UID; LAB configure sada koristi isti neprivilegovani UID:GID. Provider direktorijum je0700, saved MIME se kreira0600 sa O_EXCL. Nema chmod proširenja privatnih fajlova ili produkcione Docker/config promene. 39 launcher/source/witness provera PASS,0SKIP/XFAIL, exit0. To je lokalni lifecycle dokaz, ne još izvršen Ubuntu/Gmail PASS.

Šesti servisni pokušaj (run51029859345/job157550795290, head71a1ed0c/merge2c475fc201bd31cc60feb7822c2217e1d6ff5260/tree5980d7e6): puni152 bootstrap i aktuelni source fixture PASS; GoTrue login i Word browser PASS, DOCX prepare/downloadHTTP200, EML prepare/downloadHTTP200. DRAFT_ADAPTER ostajeFAIL/timeout, a spoljašnji runner beležiPermissionError na privatnoj IPC granici. Statička UID kontrola i minimalna korekcija su već sačuvani u2bc90ba6. Docker containers/network/volumes jesu prijavljeni uklonjeni, ali staro ok=true ne dokazuje uklanjanje privatnog direktorijuma posle PermissionError-a. Novi završni guard obavezno zahteva odsustvo oba tačna cycle direktorijuma, zadržava active manifest pri preostaloj privatnoj kopiji i odbija lažni cleanupPASS; nova negativna proba to dokazuje.40ciljanih kontrola PASS. Nema tvrdnje da je ceo šesti ciklus/GATE2 prošao; nema Gmail poziva/slanja.


## Sedmi servisni RED i dve korekcije LAB pripreme

Na head-u `4a28b967` / merge `426a8c58118fc4bc76f953b089383bbf7c53c967` / tree `59617050b82111ebcff45ace59164ce250850334`, run 51031074869 / job 157554976191: stvarni GoTrue login, Word i create/read testni nacrt PASS. Predaja MIME-a je jednom izvršena i pročitana, bez slanja. PREVIEW je FAIL posle HTTP 200. Snimak i `CI7-TARGET-RED.json` su sačuvani. Cleanup potvrđuje i uklanjanje oba tačna privatna cycle direktorijuma.

Nezavisna Chromium proba potvrđuje da `http://app:8000` nije secure context i nema `crypto.randomUUID`, koji UI koristi nakon odgovora pregleda. Isti browser na `*.localhost` ima tu standardnu funkciju. LAB sada mapira samo tačan `app.localhost` na privatnu IP adresu već podignutog app servisa. Ne uvodi se UUID dvojnik, TLS ignorisanje ili disable-web-security. Produkcioni JS i HTTPS ostaju isti. Proba sa stvarnim sopstvenim HTTP serverom: jedan zahtev, secure context i važeći UUID, nula spoljnih zahteva; server/nit očišćeni.

Zasebni `/billing/tarifa` HTTP 500 prati odsustvo kanonske `006_tarife.sql` i njene `tarifne_stavke_custom` iz LAB bootstrap-a. Dodaje se cela postojeća migracija samo u sveži izolovani LAB. Dve nove kontrole prvo RED; zatim 42 launcher/source kontrole PASS, 0 SKIP/XFAIL, exit 0. Novi stvarni servisni tok i puna šema moraju ponovo dobiti dokaz. GATE2 još FAIL; Pillow dependency blokada ostaje i nema merge-a/deploy-a.


Osmi servisni RED: run 51032767825 / job 157560759186, head 294177a1 / merge 1718711a / tree 80234f47. Stvarni GoTrue login i izričita browser secure-context provera prolaze. Naredni APIRequestContext poziv ne koristi Chromium host-resolver mapu. Razdvojene su samo LAB adrese: V2 browser koristi tačan app.localhost alias, a zasebni autentifikovani HTTP klijent postojeći app DNS servis. Nema odgovora iz dvojnika, nove sesije ili promene API-ja. Nova kontrola prvo RED, zatim 43 launcher/source kontrole PASS. Sačuvani CI8-TARGET-RED i cleanup privatnih direktorijuma PASS. Puna nova servisna potvrda još nije data.

Kanonski SQL006/152/174/175/176 bootstrap i reader kolone prošli su na čistom 294177a1/tree80234f47 u sopstvenom PG17, source_unchanged=true i prazan patch hash: p006q/9f199089703047ab813f6823f6a9c8c0/manifest.json. Prvi p006 manifest sa nenultim patch hash-om nije korišćen kao dokaz čistog commita; sačuvan je, a njegova razlika nije naknadno pripisana nedokazanom uzroku. Novi kvalifikovani native klaster ugašen i uklonjen. To ostaje SQL rehearsal sa imenovanim infrastrukturnim dvojnicima, ne GATE2 PASS.


Deveti servisni pokušaj (run 51033691115 / job 157563932676, head 1163abdf / merge 1ea06d5a / tree 7a8d9eee) ostaje FAIL. Fixture/šema jesu izvršeni i cleanup je PASS, ali browser.json nije nastao, pa prethodna pretpostavka o mestu narednog pada nije potvrđena. Dodat je uzak sadržajno prazan early-failure zapis pre unutrašnjeg browser try/finally; čuva samo fazu, klasu i tačan dozvoljeni OUTPUT10 kod, ne tekst izuzetka, URL ili konfiguraciju. Postojeći FAIL zapis se ne prepisuje. Lokalno 44 launcher/source kontrole PASS, uključujući zaštitu tajne i očuvanje prvog dokaza. Novi CI je potreban za tačan uzrok; nema GATE2 PASS tvrdnje.


Deseti servisni pokušaj (run 51034728820 / job 157567500614, head 7f69413b) ponovo nema browser.json uprkos early handler-u. Uzrok nije proglašen poznatim. Dodat je isključivo subprocess-boundary dokaz: exit code, dužina/hash izlaza, klasa Python greške i javne scripts/output10_lab lokacije/linije; bez proizvoljnog stderr/stdout-a, URL-a ili konfiguracije. Negativna kontrola sa sintetičkom tajnom potvrđuje da se ona ne iznosi. 45 launcher/source kontrola PASS. Čišćenje desetog pokušaja PASS; GATE2 i dalje nije kvalifikovan. Ovo je odobrena uska dijagnostika, ne izmena poslovnog toka.


Jedanaesti procesni dokaz (run 51035760042 / job 157571013927, head fc4d8085) daje exit137, stderr jedan newline, bez Python izuzetka. To nije dokaz OOM-a. Kontroler je za namerni prekid koristio compose kill app, dok browser radi kao one-off istog app servisa. Nova negativna kontrola obara taj preširoki izbor. Sada se bira tačno jedan ne-oneoff API kontejner uz proveru ID-ja, owner label-a i jedine sopstvene mreže; SIGKILL/restart ciljaju samo taj ID. Tuđi owner se odbija pre signala. Ne menja se jačina crash probe niti se preskače browser. Neposredno pre signala čuva se nezavisan potvrđeni invoice readback i tačan API target; browser mora nastaviti do kraja da bi GATE2 prošao. 46 launcher/source provera PASS. Stari exit137 i cleanup PASS sačuvani; istorijski konkretan uzrok nije proglašen potpuno dokazanim samo na osnovu exit koda. Sledeći stvarni ciklus proverava precizno ciljanje i celu kapiju.


Dvanaesti servisni pokušaj (run 51037181467 / job 157575865808, head 923d1c9f / merge 80d1b593 / tree 0b9ca07d) prokazuje novu stvarnu granicu: GoTrue, Word, testni create/read nacrt, pregled bez upisa i trajni invoice commit pre izgubljene potvrde PASS. Nezavisan posmatrač pre SIGKILL vidi jednu fakturu 2030/0001, dve povezane stavke i 2400.90 RSD; ciljan je samo verifikovani API container ID, browser više nema exit137. GATE2 još FAIL: čeka PDF posle open_section iste hash adrese.

Snimak pokazuje istinitu poruku nepoznatog ishoda. Stvarni nezavisni Chromium/HTTP probe potvrđuje: prvi /app zahtev=1; goto iste pune hash adrese ostavlja zbir1; stvarni reload daje2. Testni reopen sada izričito radi reload kada je adresa identična, umesto da čeka promenu neosveženog SPA prikaza. Produkcioni UI/API nisu menjani. Isti stvarni HTTP scenario sa implementiranim reopen daje GREEN; 47 launcher/source kontrola PASS, 0 SKIP/XFAIL. Prvi spoljni probe import nije našao repo paket; sačuvan je kao neuspešna invokacija, pa je sys.path eksplicitno postavljen na sopstveni cwd bez promene programa. CI12-TARGET-RED, snimak, commit-barrier i cleanup PASS ostaju sačuvani. Replay/PDF/ZIP i drugi ciklus još zahtevaju stvarni dokaz.


Trinaesti stvarni servisni pokušaj (run 51038491209 / job 157580328889, head c9a186ba / merge ed94fe4) prolazi login, Word, testni nacrt, pregled bez upisa, commit pre izgubljene potvrde, paralelni replay/restart i PDF/izveštaj. Ostaje isti ID/broj i jedan efekat. COMPLETE_ZIP FAIL: server POST200, a postojeća stroga UI kontrola odbija integritet; snimak sačuvan. Cleanup PASS.

Novi RED kroz stvarni api.app/GZipMiddleware sa imenovanim Auth/DB/Storage dvojnicima potvrđuje: SHA-256 raspakovanog ZIP-a je ispravan, HTTP Content-Length je odsutan ili opisuje kompresovani prenos, pa nije ispravan kriterijum za dužinu fetch Blob-a. Dodaje se X-Vindex-Archive-Bytes za stvarne ZIP bajtove. UI zahteva tu pozitivnu decimalnu dužinu, njenu tačnu jednakost Blob-u i isti obavezni SHA-256. Nema uklanjanja kontrole, gzip-a ili fallback-a na nepotvrđenu dužinu. Keš frontend-a podignut na v192. Stari account export i finansijska pravila nisu menjani.

69 ciljanih provera PASS posle korekcije, uključujući isti GZip RED/GREEN. Browser fixture dobija stvarni gzip režim i negativnu kontrolu pogrešne ZIP dužine, uz očuvane corrupt/truncated scenarije. Reader otisci ažurirani postojećom scope --write komandom, bez promene poslovnog oracle-a ili klasifikacije 62 kategorije. Puna GATE1/UI i stvarna GATE2 kvalifikacija novog tree-a još sledi; raniji 680 PASS nije automatski prenet na izmenjeni exporter.


## Aktuelna lokalna kapija posle GZip korekcije

Čist program 611aff2b5fd74ae107639143b203d7d499b6ca23 / tree 861888684ac9966d494fc1205d3c1e896a7d7f63: 691 PASS, 0 SKIP/XFAIL, 25 postojećih upozorenja, source_unchanged=true, unexpected_outbound_attempts=0. Izvršen i obavezni whole-case čvor. Manifest gzipq/f2b5012fa0904c80a414f7539697153b/manifest.json. Ranijih 691 node PASS sa promenjenim fingerprint-om ostaje neuspešna kvalifikacija, sačuvana zasebno; početni uzrok patch razlike nije izmišljen.

Šest stvarnih Chromium/loopback HTTP scenarija na istom čistom programu PASS: običan i gzip ZIP po jedan tačan download, pogrešan hash, pogrešna ZIP dužina, skraćen prenos i nepotvrđen obuhvat po nula download-a. Svi imaju nepromenjen prazan patch/untracked source i nula spoljnih zahteva; desktop/mobile gzip i negativni length snimci pregledani. Auth/DB/Storage su imenovani dvojnici, ne stvarni servisi.

Prvi lokalni browser launcher bez TEMP/TMP nailazi na EPERM za Windows temp. Sledeći filtrirani environment bez SystemDrive pravi doslovni %SystemDrive% cache direktorijum u checkout-u i završni source guard ga ispravno odbija. Četiri tačno identifikovana probe cache fajla su sa hash-evima privatno sačuvana, pa je uklonjen samo taj verifikovani novi direktorijum unutar sopstvenog workspace-a. Šest ranijih browser prolaza sa tim untracked fajlovima nije kvalifikacija čistog kandidata. Konačni launcher prosleđuje samo potrebne sistemske putanje i sopstveni TEMP/TMP; svih šest čistih dokaza je u gzipclean-browser-<mode>, deca i privremeni direktorijumi očišćeni. Nisu brisani korisnički WIP ili stari dokazi.

Ovaj docs/review checkpoint ne menja testirani program. GATE2 još mora proći dva nova stvarna ciklusa. Pillow blokada, LIVE_GMAIL_NOT_RUN i LAWYER_ACCEPTANCE_NOT_RUN ostaju. Nema merge-a, deploy-a, produkcionog SQL-a, konfiguracije, aktivacije ili dodatnog troška.


## Završni servisni i CI presek — 22.12.2026.

GATE1 PASS_LOCAL: 691 čistih provera i šest stvarnih Chromium/HTTP scenarija. Početne 62 kategorije ostaju proverljive u scope matrici: 61 reader i fail-closed legacy-original guard, šest parent/entity putanja. SQL176 ostaje samo LAB.

GATE2 PASS_REAL_SERVICES_DECLARED_SCOPE: dva sveža GoTrue/PostgREST/PG 17.6 / RLS/Storage/API/V2 ciklusa prošla su svih 11 koraka i OFF. Nezavisna konekcija vidi invoice commit pre gubitka odgovora; restart samo API-ja i paralelni replay daju isti ID/broj, jednu fakturu i dve stavke. OOXML/MIME/PDF/CSV/ZIP readback-i i četiri originala odgovaraju očekivanju. Sopstveni resursi i oba privatna direktorijuma očišćeni. Lokalni create/read MIME witness nije stvarni Gmail. Puna neprazna 73-kategorijska matrica ostaje zaseban GATE1 dokaz sa imenovanim dvojnicima.

Testirani PR135 head b7ff772253c79ec0154f2c73c82111605404b1fc, merge checkout c7e2627df99b8146ae74e3984becea57c2e52d70, tree 2a0d49ba50018d516578e81d7b07d7c4a35584fc, roditelji 139d5e22 i b7ff7722. Svi 11 redovnih poslova imaju potvrđene source bookend-e pre/posle; ciljani posao potvrđuje isti izvor. Test Suite 3.11/3.13: po 16053 PASS / 189 SKIP / 2 XFAIL. Runtime Parity: 16165 PASS / 87 SKIP / 2 XFAIL, 67 dodatnih OCR PASS; build i compile PASS. Svih 383 output10 izvršenja u punom Runtime logu je PASSED, bez target preskoka. Istorijski preskoci i razlozi ostaju sačuvani, nisu predstavljeni kao ciljani PASS.

Konačno: 10/11 redovnih poslova PASS, dependency-scan FAIL; ciljani posao PASS. Ukupno 11/12, ne 12/12. Pillow 13.0.0 / CVE-2026-137940 je stvarna blokada izdanja. Zvanično navedena ispravka 13.1.0 u proveri PyPI 11:12 UTC nije objavljena. Nema scanner izuzetka, ponavljanja radi slučajnog prolaza ili preuzimanja neslužbenog backport-a. Pregledani Semgrep 60 / Bandit 1977, nula novih HIGH u delti; dva istorijska api.py timeout-a ostaju otvorena granica pokrivenosti, Gitleaks 0 leaks.

MERGE/DEPLOY NOT_RUN, PR135 Draft. Postojeći Render LIVE ostaje 139d5e22; read-only health/version/app 200 potvrđuju baseline, ne novi kandidat. Nema produkcionog SQL/config/aktivacije, stvarnih spisa, Gmail/send/model poziva, novih resursa ili dodatnog troška. LIVE_GMAIL_NOT_RUN i LAWYER_ACCEPTANCE_NOT_RUN ostaju. Sledeći korak je kvalifikacija zvanične dostupne Pillow zakrpe i pogođenih obaveznih provera na novom kandidatu, pre bilo kog merge-a/deploy-a.

Potpuna tabela svih 12 poslova, linkovi, dokazi, komande i granice: [završni review](NIGHT01_OUTPUT10_FINAL_REVIEW.md). Ovaj checkpoint menja samo dokumentaciju; ne prenosi CI na novi lokalni dokumentacioni SHA i nije ponovo pushovan radi redundantnog CI-ja.
