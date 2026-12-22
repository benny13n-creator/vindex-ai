# SQL179 — ograničen postupak i oporavak (predlog, nije primenjeno)

Ovo nije produkciono odobrenje. SQL174–179 se izvršava samo u sopstvenom LAB-u.
179 zavisi od tačne funkcije174, njenog vlasnika/search_path/efektivnog ACL-a,
numeracionog unique indeksa104, audit043/081 i ordinary kolona178. Predecessor
hash/ACL se odbijaju pre novog DDL-a. Ne ponavljati prethodno primenjenu istoriju.

Pre buduće odluke operator mora potvrditi runtime→DB binding, backup i restore,
aktuelni metadata fingerprint, postojeće fakture bez stavki, neusklađene veze,
tuđeg vlasnika/predmet i dupli poslovni audit. Preflight zaključava relevantne
tabele i odbija svaku takvu nekonzistentnost bez ispravke, brisanja ili backfill-a.
Jednokratna odluka o istorijskim zapisima je ljudska, uz nezavisno čitanje.

Prilikom odobrenog održavanja potrebno je zaustaviti/drain-ovati stare billing
writer-e. Nova DB zaštita odbija njihov INSERT i kompenzacioni DELETE. Stari proces
ne može bezbedno nastaviti izdavanje. Prvo kvalifikovana šema, zatim tačan novi
program; bez automatske startup migracije. #10 ostaje OFF. Novi ordinary writer
bez179 vraća503; **CODE_OFF ne znači kompatibilno ordinary pisanje bez šeme**.
Čitanje i boot nisu funkcionalni PASS za izdavanje.

Pre COMMIT-a neuspešna179 ostavlja staru šemu; prvo očitati katalog ako odgovor
nedostaje. Posle COMMIT-a ne vraćati staru funkciju174 i ne skidati guard. Recovery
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
druge uzastopne profakture. NUMERIC/round prati postojeći SQL174. Rubni primer
0,15 RSD ×10% daje0,02 RSD umesto starog Python float 0,01: to je izričita poslovna
granica za pregled pre puštanja, nije prećutno potvrđena poreska odluka.

## Potvrđena release blokada ovog predloga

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
