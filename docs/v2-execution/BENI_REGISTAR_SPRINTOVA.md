# Beni — evidencija 16 sprintova

Koordinator ažurira ovaj registar posle proverenog zadatka ili promene statusa izdanja. [Plan i kriterijumi svih sprintova](BENI_PLAN_IMPLEMENTACIJE_2026-12-04.md) · [Odluka osnivača, PR 109](https://github.com/benny13n-creator/vindex-ai/pull/109) · [Radni kandidat, PR 110](https://github.com/benny13n-creator/vindex-ai/pull/110)

**Presek 4. decembra 2026.** Zatvoreno 0/16. Sprint 01 je u radu. Sprintovi 02–16 čekaju. Do zatvaranja programa preostaju aktivni sprint i 15 narednih. Centralna procena je 16 sprintova. Prva ponovna procena sledi posle dva zatvorena sprinta.

**Pravilo koordinacije.** Pre svakog izvršnog naloga koordinator pokušava da obori pretpostavke poređenjem sa kodom, dokazima i najmanje jednim konkretnim slučajem u kojem bi predlog dao pogrešan ishod. U nalog ulaze proverljivi razvojni zadaci za jedan poslovni rezultat, najmanje deset redom. Obim se kalibriše prema prethodnim završenim poslovima, dostupnom okruženju i posledici greške. Za svaki zadatak postoji uslov za prelaz. Otvorena zavisnost se prikazuje uz konkretan zadatak.

| Sprint | Isporuka iz plana | Razvoj | Dokaz ili sledeća obaveza |
| --- | --- | --- | --- |
| 01 | Izvor i odluka advokata | U RADU | Postojeća serverska zaštita u #110. Mapa prvog predmeta završena. Sledeći zadatak je S01-02. |
| 02 | Dozvole i režim poverljivosti | ČEKA | Mandat po kancelariji, predmetu, izvoru i svrsi |
| 03 | Trajni interni posao | ČEKA | Ponovljeni događaj i oporavak sa jednim ishodom |
| 04 | Dozvoljeni mejl i prilog | ČEKA | Posao, predmet ili razlog izdvajanja za svaki ulaz |
| 05 | Obaveštavanje i prekid prijema | ČEKA | Isporuka i otvaranje pravog posla na zatvorenom telefonu |
| 06 | Prvi celovit sintetički predmet | ČEKA | Od prijema do osporavanja i nove revizije |
| 07 | Rok i verzija dokaza | ČEKA | Identitet obaveze i važenje odluke u svim kanalima |
| 08 | Dokumenti i arhiva | ČEKA | Provera strane, originala i nejasne veze |
| 09 | Mešovit paket od 500 fajlova | ČEKA | Svih 500 ishoda, oporavak i hitan konkurentni posao |
| 10 | Bojanov samostalni pilot | ČEKA | Prihvatanje na njegovom nalogu i izmerena ušteda |
| 11 | Praćenje kancelarije | ČEKA | Izostala dopuna, zamena i eskalacija |
| 12 | Stručna priprema | ČEKA | Nezavisno proverene činjenice, iznosi i citati |
| 13 | Naplata, izveštaji i ručni koraci | ČEKA | Popis pokrivenih poslova i razlog za svaki izuzetak |
| 14 | Druga kancelarija | ČEKA | Odvojeni predmeti, uređaji, podaci i rezultati |
| 15 | Kvarovi, obnova i cena | ČEKA | Usklađivanje evidencija posle obnove pod opterećenjem |
| 16 | Kvalifikovano izdanje | ČEKA | Obuka, prihvatanje, podrška i odluka za popisani obim |

## Sprint 01 — izvor i odluka

**Nasleđeni rezultat.** Programski kandidat `8a408d83f95f43f5e13f0eddbd202a01280740ed` ima lokalni dokaz za server. Pre izmene četiri zahteva pogrešno su uspela. Posle izmene prošlo je 316 testova u osam ciljanih celina uz dva poznata očekivana pada. To su raniji rezultati kandidata. Pet usko odabranih slučajeva pokriva potvrdu, ispravku, nedostupnu proveru i nastavak posle delimične ispravke. Datum i verzija izvora pri samom upisu, istoimeni fajlovi i stara odobrenja pripadaju sprintu 07.

**Izdanje.** Pri početku koordinacije PR 109 i 110 su zasebni otvoreni draftovi. Osnovica je `f4c6469`. Razvojno zatvaranje sprinta, status CI na tačnom kandidatu, spajanje, objava i Bojanovo prihvatanje vode se odvojeno. Dokaz za jedan od tih događaja ne popunjava ostala polja.

**Kontrola pre masterprompta.** Koordinator je na programskoj reviziji `8a408d8` pokrenuo dva postojeća parametrizovana ili pojedinačna testa za povučeni izvor i prekinutu ispravku. Komanda iz korena je `python -m pytest -q tests/test_n03_deadline_gates.py::test_povucen_genome_izvor_sprecava_odluku_iz_otvorenog_prozora tests/test_n4_ispravka_roka.py::test_povucen_izvor_tok_ispravke_ne_dovrsava_nepotvrdjenu_ispravku`. Svih 5 slučajeva prošlo je lokalno. Pregled koda V2 pokazuje da ista HTTP oznaka 409 ima više poslovnih značenja i da opšti 503 ostavlja mogućnost izvršenog upisa. Zbog toga zadaci 04–08 zahtevaju poseban dokaz za prikaz svake poruke. Pregledački dokaz za nov prikaz tek predstoji.

### Radni paket

[Masterprompt za S01](BENI_S01_CODEX.md) opisuje izlaz i proveru za svaki red. Aktivna može biti samo jedna stavka. Za prihvaćenu stavku upisati rezultat, proverenu reviziju ili opseg izmena, komandu ili referencu na proveru, opaženi ishod i ograničenje. Na ponovnom ulazu krenuti od prvog nezavršenog reda. Ako se promenila zavisnost zatvorenog reda, prvo proveriti pogođeni deo.

| Stavka | Isporuka | Stanje | Poslednji dokaz |
| --- | --- | --- | --- |
| S01-01 | Mapa odgovornosti i početni popis ručnog rada | PRIHVAĆENO | Mapa ispod. Proverena prema referentnom predmetu, prvobitnom Bojanovom zahtevu i javnim rutama kandidata `8a408d8`. |
| S01-02 | Izvršiv sintetički primer sa nezavisnim očekivanjima | SLEDEĆI | — |
| S01-03 | Test koji razlikuje grešku u prikazu od ispravnog odbijanja na serveru | ČEKA | — |
| S01-04 | Prepoznatljiv serverski razlog za dve precizne situacije | ČEKA | — |
| S01-05 | Prenos razloga kroz V2 klijent uz očuvanje nepoznatog ishoda | ČEKA | — |
| S01-06 | Tačno objašnjenje pri potvrdi na ekranu Danas | ČEKA | — |
| S01-07 | Tačno objašnjenje pri ispravci datuma, uključujući ponovni zahtev | ČEKA | — |
| S01-08 | Istinita poruka kada pregled izvora nije dostupan | ČEKA | — |
| S01-09 | Zaštita od dvostrukog klika, kasnog odgovora i automatskog ponavljanja upisa | ČEKA | — |
| S01-10 | Chromium i lokalni FastAPI kroz stvarnu putanju korisnika | ČEKA | — |
| S01-11 | Mobilni prikaz i kompatibilnost uspeha, odbijanja i nepoznatog ishoda | ČEKA | — |
| S01-12 | Provera kandidata, evidencija i predaja sprinta | ČEKA | — |

### Početni popis rada na referentnom predmetu

Ovo je početak popisa prema [Bojanovom zahtevu koji je preneo osnivač](VINDEX_BOJAN_ORIGINAL_REQUIREMENTS_2026-10-26.md) i sintetičkom primeru. Bojan tek treba da potvrdi stvarni redosled rada u svojoj kancelariji.

| Povod i ovlašćenje | Ko izvršava | Očekivana posledica i dokaz | Kada čovek mora da se uključi | Sprint provere |
| --- | --- | --- | --- | --- |
| M1 stiže na odobrenu konekciju kancelarije A | Beni evidentira prijem i otvara pripremu za TEST-01 | Jedan izvorni događaj i jedan radni nalog i posle ponavljanja M1 | Advokat daje mandat za konekciju i obim sadržaja | 02–04 |
| D1 na strani 2 pominje mogući datum | Beni priprema upozorenje sa dokazom, advokat proverava dostavu i pravnu posledicu | Označen predlog i strana dokumenta. Priprema sama ne daje formalno potvrđen rok | Advokat usvaja ili osporava određenu obavezu | 01 za granicu odluke, 05–07 za ceo tok |
| Advokat je otvorio predlog, veza ka dokumentu nestane ili ga sistem privremeno ne može proveriti | Server proverava, V2 prikazuje razlog i omogućava ponovni pregled | Evidencija pokazuje da za ovaj zaustavljeni pokušaj nema nove odluke, roka ili podsetnika | Advokat može da odbije predlog ili da zasebno unese drugi, provereni osnov | 01 |
| M2 donosi D2 sa ispravkom i D3 sa istim nazivom i nejasnim predmetom | Beni čuva oba originala, priprema novu verziju za D2 i izdvaja D3 | Dva različita izvornika. Veza za D3 ostaje otvorena. Kancelarija B sa istoimenim predmetom ostaje odvojena | Ovlašćena osoba odlučuje o nejasnoj vezi, advokat pregleda izmenjenu pravnu osnovu | 04, 07, 08, 14 |
| Advokat ospori iznos u nacrtu | Beni čuva korekciju i priprema novu verziju | Uočljiva razlika i trag odluke. Nula samostalnih slanja klijentu | Advokat odlučuje o konkretnoj verziji i spoljnoj radnji | 06, 07 |
| Obećana dopuna izostane | Beni pokreće novo interno praćenje | Jedan otvoren posao sa razlogom, vlasnikom i očekivanim sledećim događajem | Advokat odlučuje o kontaktu sa klijentom | 11 |
