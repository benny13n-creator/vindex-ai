# Beni — evidencija 16 sprintova

Koordinator ažurira ovaj registar posle proverenog zadatka ili promene izdanja. [Plan svih sprintova](BENI_PLAN_IMPLEMENTACIJE_2026-12-04.md) · [Mandat osnivača](https://github.com/benny13n-creator/vindex-ai/pull/109) · [Izdanje S01](https://github.com/benny13n-creator/vindex-ai/pull/110) · [Nalog za S02](BENI_S02_CODEX.md)

**Presek 5. decembra 2026.** Sprint 01 razvojno je završen, pregledan, spojen i objavljen. Bojanovo korisničko prihvatanje je otvoreno. Sprint 02 je u radu, a 03–16 čekaju. Završen je 1 od 16 sprintova. Do završetka preostaje aktivni sprint i 14 narednih. Procenu ponovo kalibrišemo po razvojnom zatvaranju S02.

**Odobrena odluka od 5. decembra.** Upravljani oblak sa zasebnom instancom i identitetom Benija za svaku kancelariju. Lokalna instalacija nije redovan proizvod. Izbor modela je potvrđen. Izolacija cloud infrastrukture i prihvatanje stvarnih podataka još čekaju dokaz. [Kanonska odluka](BENI_PLAN_IMPLEMENTACIJE_2026-12-04.md#odluka-osnivača-o-oblaku-od-5-decembra-2026) · [Draft PR za S02](https://github.com/benny13n-creator/vindex-ai/pull/111)

**Pravilo koordinacije.** Pre svakog izvršnog naloga koordinator pokušava da obori pretpostavke poređenjem sa kodom, dokazima i najmanje jednim konkretnim slučajem u kojem bi predlog dao pogrešan ishod. U nalog ulaze proverljivi razvojni zadaci za jedan poslovni rezultat, najmanje deset redom. Obim se kalibriše prema prethodnim završenim poslovima, dostupnom okruženju i posledici greške. Za svaki zadatak postoji uslov za prelaz. Otvorena zavisnost se prikazuje uz konkretan zadatak.

| Sprint | Isporuka iz plana | Razvoj | Dokaz ili sledeća obaveza |
| --- | --- | --- | --- |
| 01 | Izvor i odluka advokata | OBJAVLJEN | 12/12 zadataka, 12/12 primenljivih CI poslova, pregledan `f6055bd`. Produkcija služi `5a4c484`. Korisničko prihvatanje ostaje otvoreno. |
| 02 | Dozvole i režim poverljivosti | U RADU | 6/12. Prihvaćeni su i stvarni Auth/API tok i granica pre prvog sadržaja. Sledeći je S02-07, postojeći red i kontrolisano preuzimanje sopstvenih poslova. |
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
| S01-02 | Izvršiv sintetički primer sa nezavisnim očekivanjima | PRIHVAĆENO | Lokalni diff nad `7fc4e273`: `tests/beni_s01_case.py` + `tests/test_beni_s01_case.py`; `python -m pytest -q tests/test_beni_s01_case.py` → 5 PASS (Python 3.13.12). Oracle otkriva pogrešan predmet, spojena istoimena dokumenta, pogrešnu stranu i tuđeg vlasnika. Tri sintetička originalna tekstualna zapisa, ne OCR/PDF ili realni email dokaz; kasniji ishodi su samo očekivanja. |
| S01-03 | Test koji razlikuje grešku u prikazu od ispravnog odbijanja na serveru | PRIHVAĆENO | `node tests/beni-s01-source-e2e.mjs` nad neizmenjenim programskim kodom `7fc4e273`: validna potvrda GREEN; povučen izvor očekivani RED, HTTP 409, 0 odluka/0 podsetnika, ali UI pogrešno govori „npr. već je odbijen“. Četiri ciljane serverske provere iz `test_n03_deadline_gates.py` PASS. Privatno `s01-03-RED-app/proof.json` i snimci. Lokalni Chromium 1243, FastAPI, memorijska baza i testni Auth; nije produkcioni dokaz. |
| S01-04 | Prepoznatljiv serverski razlog za dve precizne situacije | PRIHVAĆENO | `routers/rok_odluka.py`: opciono `X-Vindex-Source-Reason`, samo SOURCE_WITHDRAWN/409 ili SOURCE_CHECK_UNAVAILABLE/503. Ista tela/statusi za stare klijente (postojeći API sanitizer i dalje skriva 503 detail). Ciljani `test_povucen_genome_izvor_sprecava_odluku_iz_otvorenog_prozora` + `test_razlog_izvora_ne_oznacava_drugi_konflikt_ili_kvar` → 5 PASS; bez novih odluka/podsetnika, druga greška ne nosi razlog. Pogrešno početno očekivanje nesanitizovanog 503 sačuvano u privatnom RED logu, ispravljena samo pretpostavka testa. |
| S01-05 | Prenos razloga kroz V2 klijent uz očuvanje nepoznatog ishoda | PRIHVAĆENO | `node --test tests/beni-s01-api.test.mjs` → 14 PASS. Samo POST potvrdi/ispravi + tačan status/zaglavlje dobijaju lokalnu poruku. Nepoznat razlog, stari server, druga ruta/metod, opšti 503 i izgubljen odgovor čuvaju prethodnu semantiku; nema prikaza sirovog detail-a ni automatskog ponavljanja. |
| S01-06 | Tačno objašnjenje pri potvrdi na ekranu Danas | PRIHVAĆENO | Stvarni Chromium→FastAPI: `node tests/beni-s01-source-e2e.mjs` → 3/3 (validan/409 izvor/503 provera), po 1 POST i 1 ciklus čitanja; validna potvrda ima jednu audit odluku, oba odbijena pokušaja 0 odluka/podsetnika. Različite lokalne poruke, postojeći link predmeta i nova kontrola Osveži pregled. Pregledan stvarni screenshot `s01-06/s01-withdrawn-1440.png`; nije produkcioni auth/DB dokaz. |
| S01-07 | Tačno objašnjenje pri ispravci datuma, uključujući ponovni zahtev | PRIHVAĆENO | `S01_ACTION=ispravi S01_CASES=valid,withdrawn,unavailable,partial node tests/beni-s01-source-e2e.mjs` → 4/4; odbijanje po osvežavanju je pozitivna kontrola. Dva otvorena prozora dokazuju raniji delimični upis, zatim 409 bez druge obaveze/odluke/podsetnika; poruka čuva raniju nepotvrđenu ispravku. RED opšti 503 otkrio stvarni JSON-text oblik audit metadata; najmanja korekcija `shared/rok_ispravka.py` čita tekst i objekat bez prepisivanja lanca. `tests/test_n4_ispravka_roka.py` → 8 PASS. |
| S01-08 | Istinita poruka kada pregled izvora nije dostupan | PRIHVAĆENO | `S01_CASES=initial-withdrawn,initial-unavailable node tests/beni-s01-source-e2e.mjs` → 2/2. Mešovit ekran: povučeni D1 bez Potvrdi/Ispravi, važeći D2 zadržava kontrole. Nedostupna provera ima zbirno objašnjenje za predloge i potvrđene rokove, bez tvrdnje da je određeni dokument obrisan; 0 POST. Pregledan screenshot `s01-08/s01-initial-withdrawn.png`. |
| S01-09 | Zaštita od dvostrukog klika, kasnog odgovora i automatskog ponavljanja upisa | PRIHVAĆENO | `S01_CASES=double,navigate,session,lost` sa obe vrednosti `S01_ACTION` → 8/8 Chromium/FastAPI scenarija. Barijera zadržava stvarni odgovor posle stvarnog upisa; nema izmišljenog odlučujućeg odgovora. Dvoklik 1 POST; promena ekrana/korisnika odbacuje zakašnjeli prikaz; izgubljeni odgovor daje nepoznat ishod + ručno osvežavanje, a readback nalazi jednu potvrdu. Postojeći generation/radi čuvari očuvani. |
| S01-10 | Chromium i lokalni FastAPI kroz stvarnu putanju korisnika | PRIHVAĆENO | Konektovani `s01-10-confirm` 3/3 i `s01-10-correction` 4/4: otvoren izvor → testna promena → stvarni POST → jedna automatska obnova → UI + nezavisni audit/hronologija/podsetnik readback. Potvrđen rezultat vidljiv u kalendaru; negativni pokušaj bez novih efekata; delimični zapis ostaje identičan. Pregledani stvarni desktop snimci. Chromium 1243/FastAPI/Python 3.13, memorijska baza/testni Auth; ne dokazuje produkciju, trajni DB/CAS ili rok-verziju iz S07. |
| S01-11 | Mobilni prikaz i kompatibilnost uspeha, odbijanja i nepoznatog ishoda | PRIHVAĆENO | Mobilnih 390 px: 3 potvrde + 4 ispravke PASS, pregledan snimak i upotrebljena kontrola odbijanja. Pogođeni Python skup (pet fajlova, komanda ispod) 180 PASS / 9 SKIP / 2 poznata XFAIL, JS API 14 PASS. Postojeći browser skupovi: rok-odluka 76/76, N4 12/12, Danas 54/54, send 100/100. RED zadržan: 2 očekivanja starog S08 teksta usklađena s novim preciznim tekstom uz očuvane kontrole; istorijski N4 primer 16.11.2026 sada mora ispravno očekivati ISTEKAO prema datumu, sve provere datuma/pravila ostaju. Nema fizičkog telefona, produkcionog auth-a ili dostave. |
| S01-12 | Provera kandidata, evidencija i predaja sprinta | PRIHVAĆENO | Interni pregled diff-a + nezavisan oracle/readback/JUnit pregled; početni RED sačuvan, završna nova matrica 24/24 i cleanup potvrđeni. `4638bef` / tree `8062d16c`; CI checkout `1cb66512` ima isti tree nad osnovicom `f4c6469c`. Sva 4 primenljiva workflow-a, 12/12 poslova, uspešno; brojevi i linkovi ispod. Isti Draft PR110, konačna dokumentaciona predaja ne menja testirani programski sadržaj. Nije izvršen spoljašnji ljudski review, merge, deploy ili korisničko prihvatanje. |

S01 CI RED na `5396fa6`, run `47434256412`: 62 FAIL / 13 ERROR / 105 PASS / 9 SKIP / 2 XFAIL. Novi izolovani runner nije prethodno učitao javni `cl100k_base` tokenizer, pa je postojeći offline harness ispravno odbio pokušaj preuzimanja pri uvozu aplikacije. Ispravljena isključivo priprema S01 CI-ja: javna zavisnost se učitava pre mrežne zabrane; zabrana ostaje netaknuta. Dodati postojeći OCR sistemski paketi na disposable runner-u da se izvrše i pogođene OCR provere. Nema izmene aplikacionog ponašanja radi CI prolaza.

### Završna kvalifikacija programskog kandidata

PR HEAD `4638bef1109a3a3c063cfc2855399ce61b20fae7`, tree `8062d16ceabd4353f4416988a8b42af553cb04c1`; testirani merge checkout `1cb665124195084956f0d994ac6bb0f6f0f610a2` ima identičan tree. Osnovica `f4c6469c4b16e14f82500a13347bc32a01726a5b`. Status potvrđen 4. decembra 2026, 22:27 UTC. Završni commit evidencije je samo dokumentacioni; identitet testiranog programa se ne prepisuje njegovim SHA-om.

| Provera na tom kandidatu | Stvarni ishod |
| --- | --- |
| [Test Suite](https://github.com/benny13n-creator/vindex-ai/actions/runs/47434789541) | Python 3.11 i 3.13: svaki 14.578 PASS / 189 SKIP / 2 XFAIL; oba posla SUCCESS |
| [Production Runtime Parity](https://github.com/benny13n-creator/vindex-ai/actions/runs/47434789616) | 3/3 SUCCESS; puna baterija 14.690 PASS / 87 SKIP / 2 XFAIL; dodatnih 67 OCR provera PASS, build/boot/compile uspešni |
| [S01 source decision acceptance](https://github.com/benny13n-creator/vindex-ai/actions/runs/47434789566) | 189 ciljanih Python PASS / 0 SKIP / 2 poznata XFAIL; 14 JS PASS; raniji browser skupovi 100/100, 54/54, 76/76, 12/12; novi scenariji 9+8+3+4 = 24/24, uz stvarni FastAPI i proveru cleanup-a |
| [Security](https://github.com/benny13n-creator/vindex-ai/actions/runs/47434789511) | 6/6 SUCCESS; postojeći informacioni nalazi i izuzeci nisu uklonjeni. SUCCESS nije tvrdnja o nuli nalaza |
| [S17 affected UI](https://github.com/benny13n-creator/vindex-ai/actions/runs/47434789599) | SKIPPED zbog postojeće branch granice; nije ubrojan u 12 primenljivih poslova. Pogođeni S01 UI čvorovi izvršeni su u S01 workflow-u |

Nezavisna kontrola očekivanja otkriva pogrešan predmet/spojene izvore; završni pregled poredi stvarni RED, autoritativan readback i JUnit, odvojeno od poruke UI-ja. To je interna razvojna provera, ne Bojanovo prihvatanje ili review drugog čoveka. Sopstveni procesi završeni, sva tri korišćena FastAPI porta oslobođena, manifestovani privremeni runtime obrisan nakon provere apsolutne putanje; radna kopija, zavisnosti i privatni dokazi ostaju sačuvani. Stari S14 Temp i tuđi worktree-ovi nisu dirani.

**Predaja:** razvoj S01 VERIFIED_LOCAL_AND_CI; NOT_MERGED / NOT_DEPLOYED / USER_ACCEPTANCE_NOT_RUN. Sledeća radnja je koordinatorov pregled kandidata i odluka o izdanju; S02 nije započet. S07 identitet/verzija izvora i dva postojeća XFAIL ostaju otvoreni. Ovaj paket ne zatvara N07, R13.4, N12, P, mailbox autonomiju ili ceo kanonski tok.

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

### Ponovljive komande i granice S01 kandidata

Iz korena (Python sa projektnim zavisnostima):

```text
python -m pytest -q tests/test_beni_s01_case.py tests/test_n03_deadline_gates.py tests/test_n4_ispravka_roka.py tests/test_mir001_t07_dogadjaj_posledica.py tests/test_ns2_a2_potvrda_samo_rok.py
```

Iz `frontend-v2-ng`, uz `VX_PYTHON` po potrebi:

```text
npm run verify:beni-s01-api
node tests/live-send.mjs
node tests/live-danas.mjs
npm run e2e:rok-odluka
node tests/live-n4-rokovi-e2e.mjs
npm run e2e:beni-s01-source
```

Za kompletnu novu matricu: četiri poziva `e2e:beni-s01-source` sa kombinacijama navedenim u `.github/workflows/beni-s01.yml` (9 + 8 desktop, 3 + 4 mobilnih scenarija). Privatni originalni RED/GREEN logovi, JUnit i pregledani PNG snimci ostaju lokalni, izvan Git-a; CI proizvodi samo sintetičke izlaze. Lokalni runtime: Python 3.13.12, Node 24.15.0, već instalirani Chromium 1243 preko eksplicitnog `VX_CHROMIUM`; CI koristi zaključani Playwright i njegov Chromium. Provera završetka sopstvenog test-servera je deo novog browser runner-a.

Promene aplikacije su ograničene na razlog izvora, bezbedno mapiranje/poruke Danas i čitanje postojeće veze ispravke u oba audit oblika. Nema migracije, backfill-a, izmene prava, novih worker-a, email/OAuth, provider/TTS poziva ili izmene prihvaćenog avatara. Dva postojeća XFAIL (FD2/FD6) ostaju otvorena; preskočeni čvorovi nisu PASS. S01 ne zatvara trajni identitet/verziju/TOCTOU iz S07, produkcionu autorizaciju ili ceo referentni poslovni tok. U trenutku razvojne predaje spajanje, objava i korisničko prihvatanje još su čekali. Ishod izdavanja je u zapisu ispod.


### Koordinatorski pregled i produkcijsko izdanje S01

- GitHub je za završni HEAD `f6055bdf3524bb809f047b1b8cd75ad21690668a` vratio 12 uspešnih primenljivih poslova. S17 je preskočen po uslovu grane. Završna prihvatna provera uključuje 189 uspešnih Python provera, dva očekivana pada, 14 uspešnih JS provera i 24 nova uspešna scenarija u pregledaču (9 + 8 + 3 + 4). Koordinator je zasebno pokrenuo svih 14 testova JS adaptera i pregledao serversku odluku i korisnički prikaz. [Završni prihvatni CI](https://github.com/benny13n-creator/vindex-ai/actions/runs/47438465885)
- Koordinator je po izričitom odobrenju osnivača spojio tačan HEAD. Stablo spojenog `5a4c484c53e1ee1a30b50391161e32426ef4e26c` jednako je stablu predatog kandidata `0736be4a2d6907da499e97977aa1f273e98b12fd`. Promena nema migraciju. [GitHub merge](https://github.com/benny13n-creator/vindex-ai/commit/5a4c484c53e1ee1a30b50391161e32426ef4e26c)
- Render je za servis `vindex-ai` i to izdanje prijavio `live` 4. decembra u 22:56:47 UTC. Prethodna aktivna verzija bila je `f4c6469`. [Render deploy](https://dashboard.render.com/web/srv-d7fvttpj2pic7383bc7g/deploys/dep-dc9ka2e7bikc73ejnrf0)
- Neautentifikovane provere na javnom servisu vratile su HTTP 200. `/health` je prijavio `ok` i `5a4c484`, a `/api/version` ceo merge SHA. Iz HTML-a sa `/app` očitane su stvarne adrese dva V2 fajla. Njihovi SHA-256 otisci jednaki su kandidatu za `src/api.js` i `src/danas.js`. Dokaz pokriva identitet i dostupnost izdanja. Poslovni upisi i podsetnici na stvarnom predmetu nisu korišćeni za proveru. Bojanovo prihvatanje i poznate granice FD2/FD6 ostaju odvojene obaveze.

## Sprint 02 — dozvole i poverljivost

[Sekvencijalni nalog sa dokazima za prelaz](BENI_S02_CODEX.md). Osnovica je objavljeni S01. Opseg je jedna namenski uključena putanja sa sintetičkim spisima. Odobrenje arhitekture je odluka o proizvodu. Razvoj, rezultat laboratorije, stvarna podešavanja provajdera i spremnost za pilot imaju zasebne statuse. Jedna stavka može biti aktivna.

| Stavka | Isporuka | Stanje | Dokaz ili sledeći uslov |
| --- | --- | --- | --- |
| S02-01 | Opseg i mapa kontrole sadržaja i odredišta | PRIHVAĆENO | Pregled stvarnog čitača, režima pregleda, sintetičkog prijema, radnika, procesora i indeksiranja na osnovici izdanja. Matrica i granice su u nalogu. |
| S02-02 | Dva sintetička radna procesa i nezavisan posmatrač | PRIHVAĆENO | Nad `8932db42`, novi `scripts/beni_office_lab/{cluster,observer,probe,measurement}.py`. `python -m scripts.beni_office_lab.measurement --runtime <own> --evidence <private>/s02-02.json` → PASS, PostgreSQL 17.9/psycopg, dva istovremeno živa procesa istog probe koda sa različitim LOGIN ulogama; treći proces posmatra stvarne HTTP bajtove, DB trigger beleži promene originalne073 intake_jobs tabele. Idle 0; svaka pozitivna kontrola daje 1 čitanje, 1 prihvaćen zahtev i 1 DB promenu, bez promene tuđih brojača tokom nje. U LAB fixture-u 2 predmeta A, 1 B sa istom javnom oznakom i član A bez drugog predmeta. Potvrđen cleanup. Prihvaćeno samo merilo, ne autoritativna članstva, protected worker ili konačna izolacija/grantovi; cloud NOT_VERIFIED. Windows sandbox initdb RED (restricted token87) i zasebno nasleđena pipe-drška sačuvani; popravljen isključivo sopstveni launcher, bez ACL/security prečice. |
| S02-03 | Trajan, verzionisan mandat za obradu | PRIHVAĆENO | `migrations/156_beni_office_mandates.sql`, `shared/office_mandates.py`, `scripts/beni_office_lab/mandate_qualification.py`. Native PostgreSQL17: `python -m scripts.beni_office_lab.mandate_qualification --runtime <own> --evidence <private>/s02-03.json` → PASS. Novi proces očita istu reviziju1; izdavanje/replay i opoziv su idempotentni, paralelni revise/revoke imaju jednog pobednika, zastarela revizija i replay ne oživljavaju mandat. Kontrolna/worker LOGIN uloga različite; worker ne izdaje/opoziva; B ne vidi A, globalni service_role nema direktan pristup novim tabelama. Metadata-only događaji slede revizije; postojeći red ostaje99. Slepo ponovno izvršavanje SQL-a odbijeno bez promene, zahteva pregled manifesta. Ovo nije još Auth/Storage ili sadržajni tok; cloud NOT_VERIFIED. |
| S02-04 | Identitet instance, prava na resurse i pristup predmetu | PRIHVAĆENO | `157_beni_office_resources.sql`, `OfficeInstance` i startup factory. Native PostgreSQL17 NOSUPERUSER operator/LOGIN/RLS: owner i aktivni delegate prolaze, ograničeni član nema A/TEST-02, tuđa čitanja/izmene/SET ROLE odbijeni; opozvano/nedostupno članstvo zatvara pristup. 11 startup + 7 izvornih RLS provera PASS. [Stvarni servisni CI](https://github.com/benny13n-creator/vindex-ai/actions/runs/47454767979), kandidat `b52be9a`: 3 GoTrue logina, dva istovremeno živa scoped procesa, isti kod; svaki Storage HTTP 200/53 dozvoljena bajta, 0 tuđih sadržajnih bajtova, 1 sopstveni DB red / 0 tuđih, A/TEST-02 bez mandata odbijen. Deca imaju samo sopstveni role token + anon ključ, bez service_role/signing/tuđeg ključa. Cleanup potvrđen. RED: prenos vlasništva bez potrebnog SET ROLE, pinned Supabase CURRENT_USER RoleSpec prekid veze, nepotreban reserved-admin grant i pogrešan service_role readiness oracle; korigovani uzrok, bez širenja aplikacionih grantova ili gašenja zaštita. SQL156/157 su kandidati, produkcija netaknuta; cloud NOT_VERIFIED. |
| S02-05 | Ovlašćeno izdavanje, pregled i opoziv mandata | PRIHVAĆENO | `routers/office_mandates.py`, SQL158, scoped klient hook u oba postojeća API/deps singletona. [Stvarni servisni CI](https://github.com/benny13n-creator/vindex-ai/actions/runs/47456370066), `2cd379c`: ceo `api:app`, stvarni GoTrue korisnici, postojeći get_current_user/PermissionService, scoped kontrolna uloga bez service_role/signing ključa. Za A i B: issue200/v1, isti replay jedan red, status GET, opoziv v2 + idempotentni replay, 2 audit događaja; 404 tuđi i ograničeni član, 401 anonimni; 0 queue/credit promena. Stvarni HTTP proxy prekida odgovor posle commit-a: status utvrđuje v1 bez ponovnog issue-a. Kontrolna politika/klasa dolaze sa servera i registrovanog izvora, ne iz klijentskog teksta; scope ID je vezan za instancu/aktera/izvor. Native SQL158 role proof + 21 ugovorni test PASS; naknadna bezbedna dijagnostika ima zaseban privacy unit (ukupno22). 166 mailbox regresija PASS. S02-04 ponovo PASS na istom CI kandidatu. Startup RED je stvarno izostali obavezni encryption key u LAB pripremi; svaki proces sada ima zaseban privremeni ključ, zaštita netaknuta. Nema novog procesiranja ili aktiviranja legacy petlji; cleanup potvrđen, cloud NOT_VERIFIED. |
| S02-06 | Provera pre pristupa sadržaju na novoj putanji | PRIHVAĆENO | SQL159 + `OfficeSource`; [stvarni servisni CI](https://github.com/benny13n-creator/vindex-ai/actions/runs/47458557459), `0e61374`. Spoljni forwarding posmatrač ne daje lažne odgovore: prenosi pravi PostgREST/Storage. UNKNOWN, FORMALLY_CLASSIFIED, stvarno istekli mandat, pogrešna svrha, OFF i obostrani cross-office daju 0 naziva / 0 objektnih čitanja / 0 sadržajnih bajtova. Pozitivne A/B kontrole svaka daju 1 stvarni naziv i 1 stvarni objekat; hash naziva i sadržaja potvrđen u zasebnom scoped procesu. Posle zaustavljanja sopstvenog forwarding listener-a: stvarni connection refusal, 0 novih bajtova; DB sam nije gašen. Istek je postignut tačnom DB clock barijerom, ne rewrite-om redova ili sleep-race-om. Raniji LAB UPDATE/EXECUTE fault-injection odbijeni su; nema proširenja privilegija. Native SQL metadata/revision test i 29 ugovornih provera PASS, S02-04/05 ponovo PASS, cleanup potvrđen. Adapter pre prvog sadržaja, još bez dokaza cele intake worker putanje iz07/08; cloud NOT_VERIFIED. |
| S02-07 | Razdvojeno preuzimanje i oporavak poslova, provera mandata posle restarta | U TOKU | SQL160 + OfficeQueue nad postojećim intake_jobs; native PG procesna provera PASS (nov proces, trajni backoff, stale40001, tuđe promene0, legacy zaštićen red42501, dva konkurentna claim-a daju jednog vlasnika). Stvarni Auth/API/PostgREST CI još nije prihvaćen; ovo nije dokaz OCR/rezultata iz08. 57 ciljanih unit/regresionih provera PASS. |
| S02-08 | Kontrola dokumenta pre dešifrovanja i OCR obrade | ČEKA | — |
| S02-09 | Dozvoljena odredišta i zaštita teksta u indeksu i dnevnicima | ČEKA | — |
| S02-10 | Opoziv i istek mandata između koraka | ČEKA | — |
| S02-11 | Proba izolacije, kompatibilnosti i primenljivog radnog toka | ČEKA | — |
| S02-12 | Završni kandidat, regresija, CI i predaja uslova za cloud pilot | ČEKA | — |
