# Beni S05 — interno obaveštavanje i nezavisan nadzor prijema

Noćni nalog od 5. decembra 2026. obuhvata S05, S06 i S07 redom, bez renumeracije. Naknadna izričita odluka: pripremiti tačan paket za **aktivne** funkcije i čekati konkretnu saglasnost. To nije odobrenje troška, produkcionog SQL-a, novih resursa, tajni ili modelskih poziva. S06 ne počinje pre stvarno zatvorenog S05. Jedini registar je [BENI_REGISTAR_SPRINTOVA.md](BENI_REGISTAR_SPRINTOVA.md).

Osnovica: main `ae28c6577164eb5fbfc9ae421f7a1ece7d2511a2`, tree `ec80153bc0ad3c1c02d4ad5f520566649c91054d`. Zaseban worktree/grana `codex/beni-office-sprint-05`; S02–S04 i njihovi dokazi ostaju očuvani. Prethodno izdanje je DEPLOYED_CODE_OFF, ne aktivan Office prijem.

## Zaključane granice

- Samo sintetički podaci i postojeća izolovana laboratorija tokom razvoja. Nema stvarnog slanja, Google/model/TTS poziva ili produkcionih upisa ovim pripremnim korakom.
- Posao ostaje postojeći autoritativni intake/rezultat. Evidencija dostave ne postaje poslovni status ili drugi assistant engine.
- Browser dozvola, registrovan uređaj, pravo na predmet i dozvoljeni kanal proveravaju se odvojeno. Provider je prihvatio zahtev nije dokaz da je telefon pokazao obaveštenje ili advokat otvorio posao.
- Spoljašnji signal je neutralan. Nema naziva predmeta, teksta dokumenta, sažetka, pravnog roka ili proizvoljnog URL-a. Opaque referenca se razrešava tek u autentifikovanoj aplikaciji sa aktuelnim pravima.
- Hitnost ima postojeći potvrđeni osnov i reviziju; ne određuje je model ili sadržaj push poruke.
- Nema slepog ponovnog slanja pri nepoznatom prihvaćenom provider ishodu. Nema globalnog obećanja exactly-once.
- Ne preuzimati druge Free aplikacije, dodavati keepalive radi zaobilaženja uspavljivanja ili uključivati Office na zajedničkom broad-key webu.
- Ovaj WIP se ne mergeuje: resolver rute i serverski tok još nisu implementirani. Service-worker protokol sam ne kvalifikuje S05.

## Redosled dokaznih kapija

| Red | Zadatak | Potreban dokaz |
|---|---|---|
| 01 | Osnovica i postojeći pozivaoci | Stvarni main/tree, postojeći Web Push/SW, S04 prijem i izveden prikaz; razlikovati in-memory i durable outbox. |
| 02 | Zamrznuti protokol i negativna proba | Neutralan payload, kontrolisan opaque ID, bez proizvoljnog URL-a, zatvaranje bez navigacije; RED→GREEN bez stvarnog push poziva. |
| 03 | Trajan prijem obaveštenja | Događaj i revizija daju jednu logičku stavku; restart/replay iz autoritativnog posla ne gubi signal. SQL samo u LAB-u i samo ako reuse ne pokriva ugovor. |
| 04 | Uređaj, kancelarija i prava | Stvarni Auth/PG, eksplicitan kanal; tuđi uređaj/predmet, opoziv i istek zaustavljaju nedozvoljen pristup. |
| 05 | Ekskluzivno preuzimanje dostave | Dva procesa, lease/generacija, granica pre provider poziva i kasni pokušaj. Dostava ne pokreće ponovo poslovni posao. |
| 06 | Poznat i nepoznat transportni ishod | Bounded retry samo za bezbedno ponovljiv neuspeh; 404/410 uređaj, timeout/429, nepoznat prihvaćen ishod i ugašena funkcija imaju različita trajna stanja. |
| 07 | Aktuelni korisnički resolver | Normalna V2 sesija otvara baš isti posao/reviziju; promena korisnika, opoziv i uklonjen izvor ne otkrivaju podatke. |
| 08 | Nezavisan nadzor prijema | Provera nije u procesu koji nadzire. Mrtav prijem/worker i zastareo ili nepoznat heartbeat ne izgledaju kao prazna lista. |
| 09 | Stvarni procesni prekidi | Ista baza, nov proces bez browsera; upis pre izgubljene potvrde, readback, bez duplog poslovnog efekta/debita. |
| 10 | Stvarni browser i UI | Prijavljena sesija, čitanje statusa, odbijena dozvola i neisporučen uređaj; screenshot pregledan. Mock SW nije ovaj dokaz. |
| 11 | Fizički telefon sa zatvorenim Vindexom | Korisnik potvrđuje uređaj/kanal i stvarnu dostavu; zabeleženi prijem, spremnost i prikaz/otvaranje. Bez operatora je NOT_RUN. |
| 12 | Pregled, CI i kontrolisano izdanje | Konačan SHA/tree, relevantni stvarno izvršeni čvorovi, konkretan odobren produkcioni paket, regularni merge/deploy/smoke. Tek potom S06. |

## Prvi stvarni nalaz i minimalna korekcija

`routers/push.py` koristi postojeće VAPID/Web Push i `push_subscriptions`, a `static/sw.js` prikazuje payload i otvara njegov URL. To nije Office-scoped admission ili dokaz dostave. `services/event_bus.py::emit_durable` upisuje postojeći events outbox; njegov globalni dispatcher nije automatski ovlašćeni Office sender. `OfficeInstance` odbija service-role/JWT signing key u runtime-u. Zadržati te zaštite.

S05 protokol `beni-office-notice-v1` prenosi samo referencu. WIP SW za njega sam konstruiše neutralan naslov/telo i `/app#/obavestenja/<id>`; ne uzima naslov, tekst ili URL iz payload-a. Tag je stabilan po logičkom obaveštenju. Tag je browser mehanizam zamene prikaza, nije potvrda server-side deduplikacije/dostave. Novi resolver nije završen; protokol nije spreman za aktivaciju.

`node scripts/beni_office_lab/s05_sw_contract.mjs`: prvo 6 FAIL/2 PASS nad neizmenjenim SW, zatim 8 PASS posle minimalne korekcije. Prvobitna samoprovera taga dopuštala je undefined==undefined; pre programske korekcije pojačana je proverom tačnog taga i ponovljeni RED je sačuvan. Ne tvrditi browser/telefon/Auth/PG dokaz iz VM-a. Nema mreže ili stvarnog uređaja u toj probi.

## Produkciona odluka koja prethodi aktivaciji

Postojeći privatni `PRODUCTION-APPROVAL-PACKAGE.json` iz S02 dopunjuje se sekcijom noćnog naloga; ne stvara se drugi approval autoritet. Aktuelni paket156–166 ima tačne raw Git hash-eve, ali još nema odobrenu produkcionu primenu, potvrđenog DDL operatora niti scoped resurse. Postojeće Free aplikacije pripadaju drugim repozitorijumima. Nisu potvrđena zamena za ove resurse i ne menjaju se.

Prvi paket je **odluka o preduslovima**, ne završno odobrenje produkcionog S05 SQL-a ili nepostojećeg završnog kandidata. Nije READY_FOR_EXECUTION. Sadrži postojeći cilj, tačan metadata-only preflight koji tek traži saglasnost, prethodni resursni predlog i stvarne nedostatke. Konačan S05 migration/write-set/hash i rollout ne smeju biti izmišljeni pre implementacije i kvalifikacije. Pozitivan budžet nije odobren. Model, stvarni klijentski podaci i S06/S07 nisu ovim aktivirani.


## Nastavak implementacije — 6. decembar 2026, razvojni checkpoint

Main je ponovo potvrđen: `ae28c6577164eb5fbfc9ae421f7a1ece7d2511a2`, bez delte osnovice. Osnivač je potvrdio **iPhone i Vindex dodat na početni ekran**. To nije potvrda dozvole ili prijema obaveštenja.

Implementirani su scoped ledger, ograničen keyset reconcile i opt-in lifecycle, resolver sa svežom Auth/permission proverom, registracija/opoziv uređaja, trajan identitet zahteva registracije, generacijski zakup dostave i readback poznatog internog commita. Nepoznat in-flight ishod ne postaje ponovo ready. Provider acceptance nije potvrda fizičkog uređaja. V2 otvara postojeći rezultat i čuva granicu sesije. Aktivni editor se ne reload-uje iz SW-a: postojeći prozor dobija neutralnu poruku, a V2 proverava postojeću zaštitu nesnimljenog nacrta pre navigacije.

Transport koristi postojeći pywebpush/VAPID, bez novog dobavljača. Prvi kvalifikacioni kandidat je Apple Web Push sa **tačno** `web.push.apple.com`, HTTPS, bez portova, preusmeravanja i environment proxy-ja. Drugačiji endpoint se zaustavlja; nema tihog fallback-a. VAPID par i P-256 kriva proveravaju se pre pokretanja. Ključevi se ne iznose u javni dokaz. Browser traži dozvolu samo posle klika. Odbijanje ne sakriva sačuvan posao. Registracija čuva zasebnu Office saglasnost za postojeću push pretplatu; ne prenosi vlasništvo postojeće pretplate i ne briše je pri Office opozivu.

SQL je u tri **LAB predloga**, ne u produkcionoj migraciji: `scripts/beni_office_lab/s05_notice_proposal.sql`, `s05_delivery_proposal.sql`, `s05_watchdog_proposal.sql`. Nisu startup hook i ne primenjuju se u produkciji. Numerisana/release migracija i njen konačan otisak još nisu zaključeni. Prethodni SQL 151–166 ostaje netaknut.

Predložene razvojne vrednosti (nisu kanonski SLA niti odobrena aktivacija): scan 30 s / stranica do 50 izvora (5 s u LAB-u), zakup dostave 30 s, do 3 pokušaja uz 60 s razmaka samo za potvrđeno not-sent/429, najviše 3 aktivna uređaja po akteru, dozvola uređaja 24 h za canary (serverski plafon 30 dana), neutralni push TTL 300 s, nepouzdana aktivnost posle 300 s. Te vrednosti ulaze u budući tačan approval paket. Pravo obrade i pravo čitanja prethodno sačuvanog rezultata ostaju različiti.

Poseban operativni prioritet ima potvrđeno zaustavljen posao dok autoritativni `intake_jobs` i dalje kaže failed. Nema proglašavanja izvučenog datuma pravnim rokom ili hitnosti na osnovu tona teksta. S07 i postojeće pravne granice nisu zatvoreni ovim prioritetom.

Nadzor: kontroler čita aktivnost odvojenog intake procesa, intake proces čita aktivnost mailbox kontrolera. Pisac može osvežiti samo sopstvenu komponentu; vreme dolazi iz DB-a. Recent je potvrda izvršenog ciklusa, **ne** uspešne Google provere. S04 `last_successful_check` ostaje zaseban. Ako oba procesa stanu, nema tvrdnje o spoljašnjoj dojavi ili stalno aktivnom eksternom monitoru. Posle povratka DB readback prikazuje unknown/stale, a ne prazno sanduče.

Lokalni dokazi: 96 ciljanih Python provera PASS; 12 native PG ledger/watch provera PASS; 12 native PG delivery provera PASS (4 lokalna transport-double poziva / 0 stvarnih provider poziva); 11 stvarnih Chromium DOM scenarija sa HTTP/Auth/push dublovima PASS; 9 SW VM provera PASS. Desktop/390px snimci su pregledani. Stvarni Auth/API/PG/Storage i kombinovani browser dokaz čekaju izvršenje novog S05 CI čvora. Nijedan od tih lokalnih dokaza nije fizički iPhone/PWA delivery PASS.

Sačuvani RED: odsutan ledger na neizmenjenoj osnovici, sandbox initdb ograničenje, Windows Event teardown u crash harness-u (zamenjen pipe barijerom), pokušaj nove push politike da čita nedodeljenu metadata tabelu, odbijen sa InsufficientPrivilege (zamenjen postojećim scoped actor helperom bez novih metadata grantova), OFF hook regresija (ispravljen guard pre runtime bindinga), razlika backend `protocol` / zamrznuti SW `kind` (usklađeno na kind). Originalne assertions nisu oslabljene. Tačni ishodi ostaju u istom registru i privatnom evidence direktorijumu.

Nema produkcione aktivacije, novog troška, stvarnog push-a, promene tajni ili merge/deploy-a ovim checkpoint-om. S06/S07 nisu započeti. S05 mora najpre proći relevantni CI i konačnu release kapiju; aktivni cilj, preflight delte postojeće claim funkcije, resursni budžet/operator i fizički telefon ostaju otvoreni.


### Dopuna posle prvog S05 CI RED-a

Prvi programski kandidat 0b98a16 u Draft PR114 nije konačno prihvaćen: ciljni CI47582881649 FAIL. Prvi realni V2 render je pregledan, a nepotpun browser handshake ostaje RED. Eksplicitni reload i sanitizovane faze kvara dopunjuju harness; minimalne postojeće FastAPI/HTTPX host zavisnosti uklanjaju native ModuleNotFoundError. Produkcioni requirements nisu menjani.

Stroži readback protokol sada odbija rezultat koji protivreči poznatom ishodu transporta. Fenced quarantine trajno beleži unknown; ako commit nije pouzdan, sender se zaustavlja dok se stanje ne razjasni, uz nastavak izvedenog read reconciliation-a. Ugašen push ne claim-uje posao. Korisnički prikaz odvaja accepted od stvarnog prijema, unknown od bezbednog retry-a i isteklo/ukinuto pravo uređaja od stanja poslovnog posla. Lokalni obnovljeni skup: 99 Python, 14 native delivery, 12 DOM PASS; 0 stvarnih provider poziva. To nije konačan CI ili produkcioni PASS.

Offline poređenje već dozvoljenog metadata dokaza pokazalo je da se legacy claim telo razlikuje od SQL073 isključivo po 15 CRLF parova; posle CRLF→LF bajt-po-bajt je kanonsko telo. Strogi SQL160 hash gate ipak nije prošao na posmatranim sirovim bajtovima. To zahteva tačno pregledanu kompatibilnost pre primene, ne ponovljen opšti audit, novu produkcionu proveru ili zaključak o logičkom defektu. Raniji SQL fajlovi nisu izmenjeni.


### S05 — završna dopuna kompatibilnosti i prikaza, 6. decembar 2026.

- Kandidat `976826d733ebdeadb2c8d7ec0904564355f650d6`, tree `f8e6fd6990a0ef96cabba6aa7d1b6d30f9d74bfd`: ciljni [S05 CI 47584140035](https://github.com/benny13n-creator/vindex-ai/actions/runs/47584140035) SUCCESS. Stvarni scoped Auth/PostgreSQL/PostgREST/Storage, kombinovani V2 browser, dva native S05 čvora, SQL prefix i cleanup stvarno su izvršeni. Security 47584139994 SUCCESS nije tvrdnja o nula nalaza. Opšti Python i Production Runtime tada su još radili; konačni status prati se odvojeno. Istorijski 0b98 CI RED ostaje sačuvan.
- `python -m scripts.beni_office_lab.s05_claim_crlf_qualification --runtime <owned> --evidence <private>`: 8 native PostgreSQL provera PASS. Prethodnik claim funkcije iz već odobrenog metadata očitanja razlikuje se isključivo po 15 CRLF parova. LAB predlog prihvata samo tačan poznati preimage/owner/search_path/efektivni ACL; promenjeno telo, PUBLIC EXECUTE i NULL/default ACL odbija bez izmene. Posle normalizacije ostali atributi funkcije i obični redovi su nepromenjeni, kanonski replay nema DDL, originalni SQL160–165 prolazi. Superuser LAB fixture nije dokaz produkcionih privilegija. Nema produkcione primene niti prepisivanja istorijskih migracija. Ovaj novi čvor je dodat istom S05 CI-ju i čeka izvršenje na sledećem kandidatu.
- `node tests/beni-s05-notice.mjs`: 14 PASS, 0 stvarnih provider poziva; stvarni Chromium DOM sa eksplicitnim HTTP/Auth/push dublovima. Dopuna uklanja prazna polja, čuva nulu i označava nerazrešene stavke pregleda. Samoprovera je prvo pogrešno očekivala sirovu oznaku umesto postojećeg kanonskog naziva; ispravljena je samo fixture assertion, bez promene kanonskih naziva. Desktop/390px snimci sa novom dopunom su pregledani. Ovo nije fizički iPhone dokaz.
- Osnivač je potvrdio iPhone sa Vindex PWA; dozvola i stvarni prijem su NOT_RUN. Draft PR114 ostaje NOT_MERGED / NOT_DEPLOYED. Aktivacija, novi resursi/trošak, scoped konfiguracija/operator/restore i konačan SQL paket nisu odobreni. S06/S07 čekaju S05 release kapiju.


### S05/S06 redosled — izričita odluka osnivača, 6. decembar

Osnivač je dozvolio razvoj i izolovane testove S06/S07 pre aktivacije S05, uz zabranu dodatnih troškova. Ovo menja razvojni redosled, ne pretvara fizički telefon ili aktivni deploy u PASS. S05 ciljni CI47584950096 i Security47584950071 su SUCCESS na 1bd2109; stvarni Auth/PG/Storage/V2 snimci su preuzeti, SHA256 artefakta potvrđen i pregledani. Puna baterija47584950039: oba Python posla FAIL zbog jednog novog testa čiji log capture nije izolovan od legacy logging.disable(CRITICAL); 3.13 je imao 14.783 PASS, 189 SKIP, 2 XFAIL i 1 FAIL. Deterministički isti disable reproduktor sačuvan RED; caplog.set_level popravlja samo testnu izolaciju, identičan reproduktor 1 PASS. Nijedan assertion nije uklonjen. Konačni CI posle te korekcije mora se posebno potvrditi. Produkcija nije menjana, scoped runtime i fizički prijem ostaju otvoreni. S06 nastavlja razvoj na ovoj zavisnosti bez produkcionih ili modelskih poziva.
