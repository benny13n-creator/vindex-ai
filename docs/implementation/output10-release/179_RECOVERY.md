# SQL 179 — ograničen postupak i oporavak (predlog, nije primenjeno)

Aktuelna lokalna dopuna 23.12.2026: [integracioni restore dokaz](../NIGHT01_OUTPUT10_INTEGRATION_QUALIFICATION.md) obuhvata novostvorenu sintetičku bazu,33 postuslova pre/posle, isti invoice replay i authenticated RLS. PostgreSQL logički restore menja deparse zapisa poznatog gmail claim indeksa; zaseban ograničen LAB recovery ponovo gradi isključivo tačan kanonski indeks177 i čuva originalni komentar. Nepoznat predikat je odbijen pre recovery DDL-a. Ovo ne odobrava automatsku obnovu produkcionog kataloga, vraćanje hosta/Storage-a ili skidanje guard-a. Raw174–179 i njihova istorija nisu menjani. Raniji tekst ispod ostaje safe-stop ugovor; novi dokaz nije produkcioni restore GO.

Ovo nije produkciono odobrenje. SQL 174–179 se izvršava samo u sopstvenom LAB-u.
179 zavisi od tačne funkcije 174, njenog vlasnika/search_path/efektivnog ACL-a,
numeracionog unique indeksa 104, audit 043/081 i ordinary kolona 178. Predecessor
hash/ACL se odbijaju pre novog DDL-a. Ne ponavljati prethodno primenjenu istoriju.

Pre buduće odluke operator mora potvrditi runtime→DB binding, backup i restore,
aktuelni metadata fingerprint, poreklo istorijskih faktura bez stavki, neusklađene
veze, tuđeg vlasnika/predmet i dupli poslovni audit. Faktura bez stavki sama po sebi
nije dokaz korupcije. Preflight zaključava relevantne tabele, čuva legitimne
entryless headere i odbija dokazane neispravne billed/ref/owner/predmet veze i
dupli audit, bez ispravke, brisanja ili backfill-a.
Jednokratna odluka o istorijskim zapisima je ljudska, uz nezavisno čitanje.

Prilikom odobrenog održavanja potrebno je zaustaviti/drain-ovati stare billing
writer-e. Nova DB zaštita odbija njihov INSERT i kompenzacioni DELETE. Stari proces
ne može bezbedno nastaviti izdavanje. Prvo kvalifikovana šema, zatim tačan novi
program; bez automatske startup migracije. #10 ostaje OFF. Novi ordinary writer
bez 179 vraća 503; **CODE_OFF ne znači kompatibilno ordinary pisanje bez šeme**.
Čitanje i boot nisu funkcionalni PASS za izdavanje.

Pre COMMIT-a neuspešna 179 ostavlja staru šemu; prvo očitati katalog ako odgovor
nedostaje. Posle COMMIT-a ne vraćati staru funkciju 174 i ne skidati guard. Recovery
je safe-stop finansijskih upisa, očuvanje faktura/stavki/audit snapshot-a i
kompatibilan forward fix. Rollback aplikacije na stari binarni kod dozvoljen je
samo uz blokirano izdavanje. Nema DROP CASCADE, brisanja faktura ili automatskog
ponovnog korišćenja broja. Potpuni DB restore zahteva zaseban potvrđen postupak
koji neće obrisati naknadni zakoniti rad. Ništa od toga ovde nije izvršeno.

Snapshot je trajni outbox za postojeći audit writer. Prekid između COMMIT-a i
audit-a ostaje pending. Replay istog ključa ili ograničeni GET rekoncilira ga;
unique(user_id,resource_id) ograničava poslovni događaj na jedan. Ne tvrdi se
trenutna atomska publikacija hash-chain audita u istoj finansijskoj transakciji.
Stariji pending zapis van stranice zahteva ciljani replay, nikad novi ključ.

Ordinary status ostaje `nacrt`, profaktura zadržava `PRF-YYYY/NNNN`; #10 zadržava
svoje izričito odobrenje i finansijski RBAC. Nema novog prava za izdavanje.
Broj se sada numerički bira pod zajedničkim actor lock-om; uklonjena je blokada
druge uzastopne profakture. NUMERIC/round prati postojeći SQL 174. Rubni primer
0,15 RSD × 10% daje 0,02 RSD umesto starog Python float 0,01: to je izričita poslovna
granica za pregled pre puštanja, nije prećutno potvrđena poreska odluka.

## Tekući lokalni recurring i numeracioni checkpoint

Program 10ca003d lokalno rešava raniju recurring nekompatibilnost: jedna backend-only transakcija, zaključan izvor i postojeći kalkulator, typed entryless snapshot i owner/template/period identitet bez fiktivnih stavki. Isti owner lock sa ordinary / #10 / conversion čuva numeraciju. Neaktivnost/zastareo izvor zaustavljaju novi upis; tačan replay čita postojeći rezultat. Početni PRF broj ostaje rezervisan u snapshot-u i posle konverzije. Izvršeno je 39 PG kontrola, 40 sa stvarnim V2/API/PG scenarijem, 14 #10 faza i 33 catalog/ACL postuslova. Svi prolaze u navedenom obimu. Auth/SQL su dvojnici, ne GoTrue/PostgREST.

Preflight sada čuva legitimne entryless istorijske headere bez pogađanja porekla, a odbija stvarno neispravne veze/billed stanje/vlasništvo i dupli audit. Ne rekonstruisati izgubljene stare PRF brojeve bez autoritativne evidencije. Sve dalje produkcione potvrde i safe-stop pravila iznad ostaju obavezni; ovo nije schema/migration/release odobrenje. Novi real-service ciklusi i Pillow/audit nisu prošli.

## Istorijski RED prethodnog predloga (ac57/e18, više nije tekući recurring kod)


Stvarni kanonski recurring writer (routers/recurring.py:397–399) ne koristi radne
stavke. U zasebnim čistim PG/HTTP probama pre 179 daje 201 i jednu legitimnu
entryless fakturu; posle 179 daje 500/WRITER_REQUIRED bez upisa. 30 unit PASS uz
dvojnik nije prihvat guard-a. Predlog179 se zato **ne sme primeniti** kao gotova
sanacija svih finansijskih writer-a. Ni preflight za entryless istoriju nije
automatski dokaz korupcije; potrebni su poreklo i pregled, bez zaključivanja iz
napomene, brisanja ili backfill-a.

Konkretan minimalan naredni ugovor za review: zadržati postojeći recurring tok,
njegovu fakturu bez fiktivnih billing_entries, eksplicitan ključ namere uz identitet
šablona/ciklusa/verzije, jednu transakciju fakture+datuma šablona i istu numeracionu
zaštitu. Stariji pozivalac bez ključa mora dobiti istinit postojeći rezultat ili
odbijanje neizvesne operacije; ne sme tiho proizvesti sledeći period. To nije
automatski prihvaćen poslovni izbor u ovom ordinary/#10 checkpointu.

Guard takođe sprečava fizičko brisanje faktura. Kompatibilnost sa odobrenim
postupkom zadržavanja/brisanja naloga zahteva pregled; nema novog prihvata te
politike niti produkcionog brisanja u ovom nalogu. Safe-stop je očuvanje podataka.
