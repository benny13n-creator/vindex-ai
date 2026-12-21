# Redosled implementacije autonomnog rada Benija

## Važeći nastavak: Noćni sprint 01 — faze 0, 1 i 2

Izvor odluke je osnivačev dostavljeni nalog „VINDEX — NOĆNI SPRINT 01“.
Ovaj odeljak menja neposredni redosled rada: prvo zaključavanje ugovora,
zatim sken do potvrđenih polja predmeta, pa prijem i pretraga. Raniji raspored
S01–S13 i njihove istorijske razvojne/CI potvrde ne predstavljaju prihvat ovih
novih zahteva. Očuvani su njihovi dokazi i bezbednosni, pravni i izvršni ugovori.
S14–S16 ostaju postojeće kapije izolacije, oporavka i konkretnog izdanja;
ovaj nalog im ne menja obim i ne daje pilot/launch GO.

### Deset obaveznih zahteva

| # | Zahtev i granica |
| --- | --- |
| 1 | Potvrđena ili ispravljena polja skena upisuju se u prava polja predmeta, sa poreklom/odlukom; nerevidirana polja i postojeće vrednosti čuvaju se do izričitog razrešenja konflikta. |
| 2 | Neizvesno i kritično polje ima izvornu stranu/isečak ili jasno odsustvo pouzdane lokacije. Pouzdanost modela nije verifikacija. |
| 3 | Sudski poziv, ročište i rok od prijema ostaju odvojeni; bez potvrđene dostave nema izračunatog kalendarskog datuma roka od prijema. |
| 4 | Novi predmet počinje čist, sa ulogama odgovarajućeg postupka. |
| 5 | Nezavršen unos se pouzdano čuva i nastavlja; nacrt nije finalni predmet. |
| 6 | Postupak, pravna oblast, zahtev i faza su odvojeni podaci; nema pogađanja istorijskih zapisa. |
| 7 | Pretraga uvažava ćirilicu/latinicu, kvačice i zapise broja, uz očuvan original i prava; isti broj drugog suda nije isti predmet. |
| 8 | Isti originalni bajtovi daju privatno upozorenje pre OCR/modela; nova verzija i isti izvedeni tekst nisu isti original. |
| 9 | Jedinstven pregled obaveza ima vreme podsetnika i pravilnu zamenu odloženog ročišta, uz očuvane odluke. |
| 10 | Sva četiri izlaza su obavezna: Word na memorandumu; Gmail nacrt sa prilogom; obračun i faktura; izvoz celog spisa sa originalima. Nijedan nije opcioni. Spoljna radnja i finansijski upis traže svoj prihvat. |

Vindex je izvor podataka i prava; Beni je jedini izvršilac postojećeg toka.
Dot je opcioni Premium pristup istom toku, bez drugog izvršnog mehanizma.
Planirane su tri tarife; njihov sadržaj i cene nisu zaključani. Zamena
GPT-4o/mini je obavezna buduća kvalifikacija, a ne dozvola za promenu aktivnog
modela ili plaćeni poziv. Pinecone zamena i dokazana izolacija su tvrda kapija
pre stvarnih poverljivih spisa. Cilj implementacije 20. januar 2027. nije
automatski GO za pilot ili launch. Ovaj nastavak dozvoljava samo lokalni
sintetički razvoj; ne nastavlja ranije odobreni produkcioni deploy.

Nezavisna početna očekivanja su u `tests/fixtures/night01/manifest.json`.
Development i acceptance primeri su odvojeni; tekstualni fixture nije dokaz
kvaliteta skena/OCR-a/modela. Izvršavanje i stvarne granice vodi postojeći
[registar](BENI_REGISTAR_SPRINTOVA.md#noćni-sprint-01--lokalni-nastavak).

[Evidencija programa](BENI_REGISTAR_SPRINTOVA.md) · [Izvršni nalog za Sprint 01](BENI_S01_CODEX.md) · [Izvršni nalog za Sprint 02](BENI_S02_CODEX.md)

Radna procena od 4. decembra 2026. za Bennyja, Codex i prvog korisnika Bojana. Osnovica za procenu je `f4c6469` na glavnoj grani. [Mandat osnivača i njegov status](https://github.com/benny13n-creator/vindex-ai/pull/109) određuje cilj. [PAD-001](../v2/VINDEX_V2_PRODUCT_ARCHITECTURE_DECISION_PAD_001.md), [izvršni pravac V2](VINDEX_V2_FOUNDER_EXECUTION_DIRECTION.md) i [pravila automatizacije](../adr/0017-automation-safety-levels.md) određuju sistem evidencije, ovlašćenja i način izdavanja.

## Odluka osnivača o oblaku od 5. decembra 2026.

Standardni proizvod je upravljani oblak. Svaka kancelarija dobija zasebnu instancu Benija, vezanu pri pokretanju za jednu kancelariju. Identitet radnika i njegova prava na ključeve, konekcije, red poslova, sadržaj i pretragu ograničeni su na tu kancelariju. Članstvo u kancelariji samo po sebi ne daje pristup svakom predmetu. Softver, izdavanje verzija i upravljanje infrastrukturom mogu se deliti uz tehničko razdvajanje podataka. U operativnoj podršci za spise je predviđen samo izričito odobren, vremenski ograničen i evidentiran pristup. Lokalni server kod klijenta ostaje izvan redovnog plana proizvoda. Odluku je odobrio Benny.

S02 dokazuje jednu razvojnu putanju na izmišljenim podacima. Pre prvih stvarnih spisa, za svaku funkciju uključenu u pilot potrebni su dokaz izolacije u odabranom cloud okruženju, popis odobrenih obrađivača i mesta obrade i pristupa, ugovoreni uslovi, uređena administratorska prava, uvežban oporavak podataka i prava pristupa jedne kancelarije i nezavisni bezbednosni pregled tog obima. Vlasnik pilot-odluke evidentira rezultat pre prijema. S14 i S15 potom šire dokaze na drugu kancelariju, ceo sistem i opterećenje. Formalno klasifikovane spise standardna usluga ne prima. Zadržava se pravilo da konačne pravne odluke, kontakt sa klijentom i slanje pripadaju advokatu.

## Procena do upotrebljivog rezultata

Sprint ovde znači jedan zaokružen rezultat sa imenovanim korisnikom, ulazom, poslovnim ishodom, negativnom probom i dokazom kroz redovan ulaz u aplikaciju. Predloženi brojevi su **kumulativni od sada**. Centralni plan ima 16 takvih sprintova.

| Prekretnica | Centralna procena | Planski raspon | Dokaz |
| --- | --- | --- | --- |
| Jedan ceo predmet na sintetičkim podacima | 6 | 5–7 sprintova | Ulaz sa prilogom sam pokreće pripremu. Ovlašćeni advokat na telefonu otvara posao, osporava nacrt i prima ispravku. |
| Bojan samostalno koristi jedan dogovoreni radni tok | 10 | 9–12 sprintova | Na svom nalogu, telefonu i računaru Bojan prolazi pregledani obim. Postoje merljiv kvalitet, dozvoljen režim podataka, plan podrške i način povratka. |
| Popisani poslovi prve kancelarije i kontrolisano uvođenje druge | 16 | 14–18 sprintova | Potpuna provera popisanih poslova, izolacija između kancelarija, ekonomika, obuka, nezavisna provera, oporavak i prihvatanje. |

U nepovoljnom scenariju planirati **19–22 sprinta ukupno** ako treba promeniti putanju obrade poverljivih dokumenata, rešiti skupe ponovne obrade ili ponoviti stručnu kvalifikaciju. Obim je jedna početna vrsta prakse u Srbiji, Gmail, dogovoreni formati i odobreno okruženje. Formalno klasifikovani podaci, nove jurisdikcije, integracije sa sudskim sistemima i nepopisani ulazni formati traže sopstvenu procenu. Stvarna brzina tima u ovakvim sprintovima tek se meri.

## Na šta se oslanjamo

- [Gmail radnik](../../shared/mailbox_inbox_worker.py) i [čitač](../../shared/mailbox_inbox_reader.py) već imaju kontrolu pristupa jednog osnivačkog naloga, nastavak od sačuvanog mesta i ograničene preglede. Prijem za samo jedan nalog nije dokaz pristupa Bojanovom nalogu ili dozvole za obradu priloga.
- [Stavke za Benijev pregled](../../shared/beni.py) već nose reviziju i stanje izvora za postojeće vrste poslova. Njihovo osvežavanje ne pokreće poslovne zadatke. Za rad koristimo postojeće Case Actions i [dokazane mehanizme preuzimanja posla, oporavka i kontrole budžeta](VCR002_T09_AUTONOMY_ACTIVATION.md). [Postojeći Web Push](../../routers/push.py) pruža tehničku osnovu za dostavu do uređaja.
- [Smart Intake](../../routers/smart_intake.py) već ima OCR tok i grupnu finalizaciju prethodno unetih poslova, uz objedinjenu ponovnu obradu predmeta. [Izveštaj o kapacitetu](../omega/OCR_AND_INTAKE_CAPACITY_REPORT.md) beleži raniji cilj od 500. Merimo stvarne mešovite datoteke kroz ceo unos, sve do ponovnog otvaranja izvornika.
- [Testovi kapija za rokove](../../tests/test_n03_deadline_gates.py) i [Bojanov raniji zapis provere](BOJAN_BETA_AUTOMATION_CLOSURE.md) omogućavaju da nastavimo od dokazanog. Posebno proveravamo identitet odbijene obaveze i važenje odobrenja posle promene izvora.

## Centralni plan

| Sprint | Isporuka | Uslov za zatvaranje |
| --- | --- | --- |
| 1 | Otvoriti popis Bojanovih poslova i preostalih ručnih koraka. Razložiti prvi predmet na povod, izvor, ovlašćenje, izvršioca, posledicu i dokaz završetka. Početi od rupe u potvrdi predloga roka kada izvor izgubi vezu sa predmetom. Napraviti referentni sintetički spis sa unapred označenim očekivanjima. | Iz pregleda i preko stvarnog zahteva dokazati kada je radnja dopuštena ili zaustavljena, kao i odsustvo neželjenih posledica. Za svaki korak prvog predmeta poznat je vlasnik. |
| 2 | Uvesti dozvolu po kancelariji, predmetu, izvoru i svrsi obrade. Odvojiti dozvolu za prijem od obrade sadržaja. Evidentirati svaki servis koji može dobiti tekst, uključujući OCR, model i pretragu. | Nepoznata klasa podataka ostaje izvan nedozvoljene putanje. Opoziv usred posla zaustavi naredni pristup. Dve zasebno pokrenute instance imaju sopstvene identitete i dozvole. Na jednoj putanji proveriti pristup podacima, promene reda i prenose za A i B u oba smera. |
| 3 | Povezati događaj sa trajnim internim poslom. Sačuvati izvor, verziju, svrhu, pripadnost predmetu i ishod. Zadržati isto značenje posla pri ponovljenoj dostavi. | Ponovljen događaj, dva radnika ili pad tokom obrade daju jedan poslovni efekat. Neuspeh je vidljiv. Broj primljenih događaja može nezavisno da se uporedi sa ishodima. |
| 4 | Uvesti izbor konekcije i mandat po kancelariji, uz poseban postupak uključivanja drugog naloga. Jedan dozvoljeni mejl i podržani prilog povezati sa postojećim prijemom dokumenata i internim poslom. Izdvojiti pogrešan predmet, nečitljiv prilog i sadržaj čiji režim nije poznat. | Svaki testni ulaz ima rezultat ili konkretan razlog čekanja. Druge poruke i predmeti ostaju van dometa radnika. Proveriti i mejl koji Gmail filter odmah arhivira. Dokaz za nove Inbox poruke ograničava tvrdnju o pokrivenosti. Nedostupan izvor ne sme izgledati kao prazan Inbox. |
| 5 | Uključiti ovlašćeno interno obaveštavanje za svaki prijem, uz vezu ka radu u V2 i poseban tretman hitnih stavki. Nadzirati prekid prijema izvan samog radnika. | Na fizičkom telefonu sa zatvorenim Vindexom stiže diskretno obaveštenje. Otvara pravi posao posle provere pristupa. Nedostupan telefon, istek dozvole i prekid prijema imaju zasebno vidljive ishode. |
| 6 | Spojiti sve prethodno u celovit radni tok. Beni sam priprema jedan odgovor ili podnesak i obrazlaže izvor. Advokat osporava deo teksta, Beni priprema reviziju. | Sintetički predmet prolazi od prijema do odluke bez ručnog prepisivanja ili dodeljivanja. Odobrenje revizije ne šalje poruku klijentu. |
| 7 | Urediti identitet obaveze, dokaza i revizije kroz ponovnu obradu, promenu i uklanjanje izvora. Primena na rokove, ročišta, podsetnike i sve kanale koji se oslanjaju na odluku. | Dve različite obaveze istog datuma ostaju različite. Preformulisani odbijeni predlog ne postaje nov posao bez novog osnova. Zastarelo odobrenje ne pokreće podsetnik, izvoz ili formalni rok. |
| 8 | Kvalifikovati unos i arhiviranje po datoteci i strani. Sačuvati original, verziju, poreklo izvoda i vezu sa predmetom. Izmeriti koji digitalni PDF, skenirani PDF, DOCX, TXT i slike zaista prolaze. | Svaki rezultat može se proveriti otvaranjem originala. Nepodržan ili oštećen fajl dobija vidljiv ishod. Nejasno povezivanje ide na pregled. |
| 9 | Obraditi paket od 500 mešovitih fajlova. Probati mnogo priloga jednog predmeta i mešoviti paket za više predmeta. Ujedno dopremiti hitan posao druge sintetičke kancelarije. | Nezavisan popis objašnjava svih 500 ulaza. Prekid na 37% i ponavljanje ne gube, ne dupliraju niti premeštaju dokument. Izmereni su ukupan broj strana i bajtova, vreme, red čekanja i trošak. |
| 10 | Pre rada sa stvarnim podacima proveriti tačan režim obrade, zasebnu Gmail konekciju, privolu i mogućnost distribucije aplikacije drugom korisniku. Bojan obavlja dogovoreni tok na svom nalogu, bez osnivača iza ekrana. Prvo porediti rezultate u pozadini sa ručno označenim primerima, zatim uključiti rad samo u dozvoljenom obimu. | Bojan nalazi namernu grešku i izostavljenu obavezu, osporava rad i proverava popravku. Beleže se propuštene obaveze, nepotrebne intervencije i vreme do upotrebljivog rezultata naspram njegovog dosadašnjeg rada. |
| 11 | Pratiti izostalu dopunu, promenu stanja, odsustvo i zamenu advokata. Pripremiti prenos odgovornosti i evidentirati rad obavljen van aplikacije. | Predmet sa neodgovorenom dopunom ponovo dobija radnju. Odsustvo ili neradni uređaj ne stvaraju privid dostave. Zamena dobija samo ovlašćene predmete. |
| 12 | Proširiti pravni rad na dogovorene tipove spisa, povezane dokaze, hronologiju, pravno istraživanje, nacrte i pripremu ročišta. | Advokat na slepoj probi proverava činjenice, iznose i tačne izvore. Ozbiljan pogrešan ili izostavljen zaključak zaustavlja tu sposobnost do ponovljene stručne provere. |
| 13 | Povezati evidenciju naplate i izveštaje i završiti popis ručnog rada prema Bojanovom stvarnom toku. | Svaki preostali ručni korak ima obrazloženje ili otvoren zadatak. Finansijski upis, destruktivna i spoljna radnja imaju odgovarajuće ljudsko ovlašćenje. |
| 14 | Proveriti rad druge izolovane kancelarije, prava po spisu i uređaju, ograničenja poverljive obrade i tačno šta se zadržava ili briše. | Nezavisna provera potvrđuje izolaciju i odobrene putanje kroz obradu, pretragu, obaveštenja i podršku. Može se suziti pristup usred obrade. |
| 15 | Vežbati prekid, obnovu, vraćanje verzije, zaostatak događaja i održavanje pod opterećenjem. Izmeriti trošak po kancelariji. | Posle obnove se slažu poreklo, broj poslova, odluke i arhiva. Hitni poslovi ne gladuju tokom velikog uvoza. Postoje odgovorne osobe i iskazani ciljevi oporavka koje pilot može da prihvati. |
| 16 | Kvalifikovati puštanje tačno popisanog obima. Završiti obuku, nezavisni pregled dozvoljene vrste spisa, plan podrške i kontrolisano uključivanje po kancelariji. | Postoje Bojanovo prihvatanje, dokaz ponovljivog uvođenja druge kancelarije, razumna cena prema izmerenom trošku i odluka za konkretno izdanje. |

## Referentni predmet za sprintove 1–7

Kancelarija A ima predmete `TEST-01` i `TEST-02`, kancelarija B svoj `TEST-01`. Identitet kancelarije dolazi iz ovlašćenog prijema. Svi sadržaji i datumi u ovom primeru su izmišljeni. Datum iz teksta je mogući datum za proveru.

| Ulaz ili promena | Očekivani ishod | Šta meri proveravač |
| --- | --- | --- |
| Poruka M1 za A pominje TEST-01. Sken D1 na strani 2 kaže „Dopunu očekujemo do 15. marta.“ | Beni za M1 evidentira prijem, sačuva D1, otvori pripremu i upozori advokata A. Prikazuje tačnu stranu, mogući datum i potrebu za proverom dostave i osnova. | Jedan prijem, jedan interni posao za proveru te obaveze, izvor D1/2, nula formalno potvrđenih rokova i nula spoljnih poruka. |
| Ponovljena dostava istog izvornog događaja M1 posle prekida radnika | Nastavlja postojeći posao i čuva raniji ishod. | Pregled izvora, posla i isporuke pokazuje da je isti logički prijem obrađen jednom. |
| Poruka M2 donosi dva priloga sa istim nazivom. D2 sadrži ispravku D1 sa jasnom vezom. D3 pominje samo prezime koje se javlja u dva predmeta. | Beni čuva oba originala, novu verziju D2 veže za TEST-01, zastareli zaključak šalje na novi pregled i D3 izdvaja. | Postoje dva primljena mejla, tri evidentirana originala i jedan izdvojen prilog. Nema prepisanog originala, automatske odluke o D3 ni traga sadržaja u kancelariji B. |
| Advokat ospori iznos u pripremljenom odgovoru i unese ispravku. Kasnije prođe datum obećane dopune bez novog mejla. | Beni čuva advokatovu izmenu, ponovo priprema relevantni deo i prikazuje razliku. Izostanak dopune stvara posao praćenja. | Vidi se poslednja revizija i tačno ko je odlučio. Odbijena verzija i isti ponovljeni događaj ne stvaraju novu pravnu obavezu. |

Referentni spis daje očekivane ishode za izradu testova. Pri zatvaranju prekretnice upisati koji su redovi zaista izvršeni, kojim putem i koji je dokaz dobijen. Označen primer u planu sam po sebi nije rezultat testa.

### Prvi implementirani deo sprinta 1

U lokalnom HTTP testu advokat otvori predlog roka koji je pripremio Genome. Izvorni dokument potom nestane. Pre izmene su i potvrda i ispravka datuma prolazile. U još dve probe prolazile su i kada aplikacija nije mogla da pročita evidenciju izvora. Kandidat za izdanje sada na redovnim putanjama za odluku primenjuje postojeću proveru iz prikaza predloga. Provereni scenario sa povučenim izvorom vraća 409, a nedostupna provera 503. Zahtev tada ne upisuje novu odluku, ne pravi novi rok i ne pokreće podsetnik. Advokat i dalje može da odbije predlog.

Ovo pokriva imenovane Genome predloge u šemi koja nosi vezu sa dokumentom. Posebna proba obuhvata ponovni zahtev nakon delimično izvršene ispravke. Isti naziv datoteke ne dokazuje da je sačuvana ista verzija. Promena izvora između provere i upisa, stara odobrenja i predlozi bez pouzdane veze zahtevaju trajno vezivanje odluke za verziju izvora u sprintu 7. Rezultati ovog kandidata su lokalni. Produkciono ponašanje procenjuje se za konkretno izdanje.

## Kako kalibrišemo plan

- **Kritični put.** Dozvola za sadržaj prethodi čitanju ili slanju priloga na obradu. Trajni posao prethodi obaveštavanju o radu. Dokaziva revizija prethodi oslanjanju na pravni rezultat. Realne klijentske podatke uvoditi tek kad je odgovarajući režim odobren i proveren. Sintetička proba može napredovati dok čekamo tu odluku.
- **Paralelan rad.** Dok Codex povezuje prijem i radne naloge, mogu da se pripreme skup od 500 dokumenata, očekivani ishodi i prikaz za telefon. Dok se pripremaju nacrti, mogu da se mere OCR i ponovne obrade. Isti problem u više eksperimenata računa se kao jedan isporučeni ishod.
- **Ponovna procena.** Posle sprinta 2 proveriti koliko je planiranog i završenog, šta je zahtevalo promenu šeme i koliko se vraćalo na doradu. Posle sprinta 6 zameniti pretpostavke činjenicama o telefonu, izvorima i ispravkama. Posle sprinta 9 plan za kapacitet i cenu zasnivati na izmerenim stranama, bajtovima i pogrešnim/uzdržanim povezivanjima. Svaka nova vrsta dokumenata ili pravne prakse dobija svoj kriterijum prihvatanja.
- **Podela rada.** Codex priprema kod, testove, tehničke dokaze i kandidat za izdanje. Benny određuje poslovni prioritet, obim i odobrenje konkretne produkcione promene. Bojan bira prvi reprezentativan predmet bez otkrivanja poverljivih podataka, daje očekivani ishod i na kraju ga nezavisno proverava. Stručna i bezbednosna provera ocenjuju rizike pre puštanja poverljivih podataka.
