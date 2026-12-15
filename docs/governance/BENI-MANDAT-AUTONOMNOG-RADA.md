# Beni — mandat autonomnog rada u advokatskoj kancelariji

Odluka osnivača od 4. decembra 2026. Obavezujući ciljni pravac za proizvod, specifikacije, implementaciju i proveru. Stvarna pokrivenost se dokazuje za svaku sposobnost, vrstu podataka i okruženje.

## Podela rada

Beni radi 24/7. Za svaki posao u okviru mandata kancelarije koji može bezbedno da uradi bez odluke advokata, Beni sam prepoznaje povod, otvara interni radni nalog, izvršava sve dopuštene korake, proverava ishod i predaje rezultat. Prati i očekivane događaje koji su izostali. Advokat ne treba da prati sanduče umesto Benija, pokreće ponovnu obradu ili ručno prenosi podatke između koraka.

Advokat odlučuje o pravnom pitanju, usvaja ili osporava konkretnu verziju, može da je izmeni, zaustavi obradu i opozove mandat. Zadržava potpis, predaju, slanje mejla i kontakt sa klijentom pod svojom neposrednom kontrolom. Odobrenje sadržine nacrta samo po sebi ne pokreće slanje. Interno upozorenje prima ovlašćeni član kancelarije. Prava pristupa ograničavaju rad i obaveštavanje na odgovarajuću kancelariju, predmet i osobu.

## Šta svaki tok mora da pokrije

| Povod | Benijeva dužnost |
| --- | --- |
| Novi mejl, prilog, dokument ili paket spisa | Evidentira svaki dozvoljeni prijem, obaveštava advokata o svakom novom mejlu, čuva izvor i vezu sa obradom. Obradi svaki podržani fajl, povezuje ga i arhivira uz dokazivu vezu sa predmetom. Nejasan slučaj izdvaja za odluku. Za paketni prijem cilj verifikacije je 500 mešovitih fajlova uz ishod za svaki ulaz. |
| Promena predmeta, dokaz, ročište ili mogući rok | Ažurira dozvoljene interne evidencije, prikuplja materijal, otvara posao i po potrebi odmah šalje interno upozorenje. Uz predloženi rok prikazuje izvor, relevantne datume i pretpostavke. Formalni rok ili pravna obaveza čekaju potvrdu advokata. |
| Sazrela obaveza, ispravljen izvor, protek vremena ili izostala dopuna | Sam nastavlja pripremu, izrađuje nacrt odgovora ili podneska, prati podsetnike, naplatu i izveštaje u granicama dozvoljenih evidencija. Ponovo otvara deo rada na koji utiče izmena. Eskalira nerešenu hitnost ovlašćenoj osobi. |
| Nedostaje činjenica, ovlašćenje ili podržani način obrade | Završava nezavisne dopuštene korake. Prikazuje tačno šta nedostaje, posledicu čekanja i najmanje pitanje koje čovek treba da reši. Događaje van dostupnih izvora može obrađivati kad dobije ovlašćen zapis o njima. |

Specifikacija svakog toka mora navesti povod, izvor i dozvolu, odgovornog izvršioca, rezultat, dokaz završetka i ponašanje pri prekidu. Svaki korak koji još obavlja advokat mora imati razlog. Pravna odluka, spoljna radnja pod njegovom kontrolom ili podatak koji samo čovek može dati jesu granice mandata. Ručno pokretanje, prepisivanje ili praćenje koje se može bezbedno automatizovati vodi se kao otvoren razvojni zadatak sa kriterijumom zatvaranja.

## Stvarni nadzor i odgovorna upotreba

1. Pred odlukom advokat dobija predmet, obrazloženje, tačnu verziju, izvore sa relevantnom stranom ili odredbom, bitnu neizvesnost, izmene i očekivanu posledicu odluke. Može da pregleda original i odluči na računaru ili telefonu. Ćutanje, protek vremena i ponovljen zahtev ne daju saglasnost.
2. Kod osporavanja Beni beleži razlog ako je naveden, čuva advokatovu izmenu i ponavlja pogođeni rad. Prikazuje novu verziju i razliku. Prethodno odbijen predlog ne sme ponovo predstavljati kao nov samo zato što je preformulisan. Izmena bitnog izvora ili sadržine zahteva nov pregled pre oslanjanja na ranije odobrenje.
3. Advokat preuzima profesionalnu odluku na osnovu rada koji je mogao da proveri. Vindex tim je odgovoran za tehničke zaštite, kvalitet, otkrivanje i ispravku grešaka, obaveštavanje pogođenih korisnika i proveru posledica. Ovaj mandat uređuje rad proizvoda. O raspodeli pravne odgovornosti u konkretnom slučaju odlučuje se po primenljivim pravilima.
4. Odgovorna upotreba uči se na sintetičkom predmetu. Advokat sam nalazi pogrešan iznos ili citat, uočava propuštenu obavezu u prilogu, otvara izvor, osporava nacrt, proverava ispravku i koristi prekid rada ili prijavu greške. Uspeh se vidi iz tih radnji. Osnovna navigacija mora biti razumljiva bez obuke.

## Veza sa postojećim kanonom i uslovi za izdanje

- [PAD-001](../v2/VINDEX_V2_PRODUCT_ARCHITECTURE_DECISION_PAD_001.md) određuje arhitekturu i nivoe A0–A5. Case Actions vodi potrebne radnje. Beni izvršava i upisuje rezultate u postojeće evidencije. A2/A3 su postojeći beta cilj. A4 obuhvata interno izvršenje u odobrenom obimu. A5 zahteva izričitu ljudsku odluku o konkretnoj spoljnoj radnji. [Izvršni pravac osnivača](../v2-execution/VINDEX_V2_FOUNDER_EXECUTION_DIRECTION.md) uređuje aktivaciju i izdavanje.
- Svaka radnja dobija režim po [ADR-0017](../adr/0017-automation-safety-levels.md). Nejasno povezivanje i mogući duplikat idu na pregled. Promene statusa, finansijski upisi i destruktivne radnje imaju postojeće kapije potvrde. [ADR-0016](../adr/0016-intent-engine-deferred.md) i dalje uređuje izvođenje poslovne namere iz sadržaja. Za promenu režima potreban je zaseban zapis odluke i dokaz. [Bojanov izvorni zahtev](../v2-execution/VINDEX_BOJAN_ORIGINAL_REQUIREMENTS_2026-10-26.md) čuva posebnu potvrdu za predlog pravnog roka ili obaveze.
- Dozvoljena obrada zavisi od vrste podataka i okruženja. Pre preuzimanja sadržaja proveriti mandat, pristup i dozvoljeni način obrade. To obuhvata i OCR, AI, pretragu, obaveštenja, dnevnike i rezervne kopije. Kada se granica ne može pouzdano utvrditi, sadržaj ostaje izvan neodobrene obrade.
- Pre tvrdnje da tok radi 24/7 uporediti izvorne događaje sa evidentiranim poslovima i ishodima. Proveriti prijem sa zatvorenom aplikacijom, blagovremeno upozorenje, prekid radnika, nestanak dozvole, duplikat i nadoknadu bez dvostrukog efekta. Pre izdavanja proveriti i pogrešan predmet, zastarelu potvrdu, osporavanje i ispravku. Propust kritične obaveze, neovlašćeno otkrivanje podataka ili spoljna radnja bez odluke advokata zaustavlja pogođenu sposobnost do ispravke i ponovne provere.

Pokrivenost se meri prema stvarnim poslovima kancelarije, uključujući ono što je Beni propustio. Demonstracija jednog uspešnog predmeta dokazuje taj tok. Tvrdnja o celoj kancelariji zahteva popis poslova, obuhvat izvora, rezultate provera i objašnjenje svakog preostalog ručnog koraka.
