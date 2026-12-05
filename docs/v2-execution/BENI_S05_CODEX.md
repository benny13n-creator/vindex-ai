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
