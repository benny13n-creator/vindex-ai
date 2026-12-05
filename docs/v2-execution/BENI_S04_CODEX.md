# Beni S04 — dozvoljeni mejl i prilog

Izvršna osnova: osnivačev nalog od 5. decembra 2026. da razvoj nastavi sa aktuelnog main-a, bez dodatnih troškova i bez uključivanja odloženog S02/S03 režima. [Plan](BENI_PLAN_IMPLEMENTACIJE_2026-12-04.md) i [jedinstveni registar](BENI_REGISTAR_SPRINTOVA.md) ostaju autoritet za proizvodni obim. Ovaj dokument razrađuje postojeći red 04; ne proširuje produkcioni consent.

Osnovica: `5f2c81f364ab92512d0073d22036ce870271addf`, tree `1d919570c5fe6cc0b45099b34f3480358c6111f7`. Grana: `codex/beni-office-sprint-04`. S02/S03 jesu u main-u i objavljenom kodu, ali Office režim i read proxy ostaju OFF. SQL156–165 nije primenjen u produkciji.

## Granice

- Samo sintetički sadržaj i postojeća izolovana laboratorija. Stvarni Google/OAuth i drugi nalog imaju zasebnu ličnu saglasnost; postojeći osnivački monitor nije dozvola za čitanje priloga ili za drugi nalog.
- Bez produkcionih izmena, SQL-a, promena tajni, novih servisa, modelskih/voice poziva ili kupovina. Merge/deploy ovog kandidata nisu nasleđeni iz prethodnog OFF izdanja.
- Jedan postojeći intake posao i izvršni vlasnik. Ne uvoditi drugi assistant engine ili red. Office zaštite se ne zaobilaze vraćanjem opšteg service-role ključa radniku.
- Konekcija, dozvola za prijem, pravo na predmet i dozvola za obradu sadržaja nisu isto. Nepoznata klasa ili nejasan predmet zaustavljaju sadržajnu obradu.
- Izbor Gmail oznake je aplikacioni filter, ne uži OAuth scope. Odmah arhivirana poruka sa odobrenom oznakom nije isto što i novi Inbox događaj.
- Ne čitati postojeće sanduče radi razvoja. Ne uključivati polling, S02/S03, slanje, pravno odobrenje ili nove modele u produkciji.

## Redosled kapija

| Red | Rezultat | Dokaz potreban za prelaz |
|---|---|---|
| 01 | Potvrđena osnovica i mapa postojećih pozivalaca | Git identitet, postojeći mailbox/Office ugovori, dokazano razdvajanje monitoringa i prijema |
| 02 | Zamrznute negativne granice priloga | Ispravan prilog ostaje isti; korumpiran MIME/base64 i nedostajući prilog ne postaju dokument; RED→GREEN |
| 03 | Izbor jedne konekcije i kancelarijski mandat | Stvarni Auth/PG opseg, veza owner–office–connection–selection; druga konekcija bez zasebnog mandata odbijena pre sadržaja |
| 04 | Stabilan identitet poruke, dostave i priloga | Replay isti posao; nova dostava istih bajtova ne nestaje; promenjen nepromenljiv sadržaj daje konflikt |
| 05 | Dozvola pre tela i svakog priloga | Opoziv, istekao mandat, nepoznata klasa i tuđi predmet daju nula novih sadržajnih pristupa |
| 06 | Obeležena, odmah arhivirana poruka | Odabrana korisnička oznaka radi bez INBOX; neodobrene poruke se ne učitavaju |
| 07 | Prilog kroz postojeći trajni prijem | Stvarni API/Auth/Storage/PG i postojeći worker; tačan predmet i izvor ili konkretno čekanje |
| 08 | Nečitljiv prilog, pogrešan predmet i prazna/nepoznata politika | Nema modelskog poziva, pogrešne pripadnosti ili lažnog uspeha; sačuvan bezbedan razlog |
| 09 | Prekid i ponovno preuzimanje | Novi proces, ista baza; kontrolisana potvrda/checkpoint, bez ponovljenog poslovnog efekta |
| 10 | Vidljivo ograničenje svežine | Provider greška, 429, istekao kursor i opoziv ne izgledaju kao prazan Inbox; ograničeni pokušaji |
| 11 | Korisnički rezultat i zaseban drugi nalog | Obična sesija otvara izvor/rezultat pod aktuelnim pravima; simulirani Google nije stvaran drugi nalog |
| 12 | Kandidat i usaglašena evidencija | Uski diff, pogođene regresije, stvarno izvršen ciljni CI, pregled i cleanup; razvoj/merge/deploy/aktivacija odvojeni |

## Postojeća mapa i otvorena veza

`shared/mailbox_inbox_worker.py` → `mailbox_inbox_reader.py` → `mailbox_inbox_store.py` predstavlja postojeći jedan osnivački Inbox monitor. Njegova projekcija teksta ne preuzima priloge i nije Office prijem.

`shared/mailbox_ingress.py::MailboxPoller` → `GmailReader.history_page/raw_message` → `normalize` → trajne mailbox intake veze → `IntakeBridge.upload` → postojeći Smart Intake i `durable_mailbox_job` predstavljaju postojeći sintetički mailbox prijem. Taj repository zahteva service-role; to se ne može samo preneti u S02 scoped worker.

`routers/office_mandates.py` → `OfficeQueue.receive/admit` → `workers.office_intake` → `office_results` → postojeći user result readback predstavlja S02/S03 dokazanu scoped putanju, samo kada je izričito aktivirana u laboratoriji. Potrebno je kvalifikovati kancelarijsku vezu sa konekcijom i mailbox prijemom; postojanje oba lanca nije dokaz njihove integracije.

Za kapije 03–11 izvršiti postojeći izolovani backend sa stvarnim ulogama. Python/HTTP dublovi dokazuju transportni protokol, ne trajnost, tenant izolaciju ili stvarni Gmail. Nedostajući dokaz ostaje NOT_RUN/IN_PROGRESS; ne zatvarati ga brojem unit testova.


## Izvršivi kandidat i granice aktivacije

S04 put je `office_mailboxes.authorize` → SQL166 grant + postojeći receive/mandate u istoj transakciji → kontrolerski lifecycle sa vezom/lease-om → postojeći GmailReader/normalize → scoped Storage/AES → atomski admit + checkpoint → postojeći OfficeQueue/IntakeWorker → postojeći result readback/V2. Kontroler ima samo sopstveni office role i office-scoped ključ omotača; radnik nema Google ključ, token mapu ili service-role. Interna NOLOGIN store uloga preko zatvorenih funkcija dobija RLS-ograničen SELECT konekcija i UPDATE samo tri lease kolone. DDL zahteva postojeću ovlašćenu vlasničku ulogu sa REFERENCES pravima; članstvo i prava operatora se ne proširuju radi prolaza. LAB pokretač proverava da li je dostupan postojeći ovlašćeni supabase_admin i koristi ga samo za DDL; bez njega staje. Ta produkciona operatorska putanja nije kvalifikovana. Runtime uloge ne dobijaju to članstvo.

Nova konfiguracija je default-OFF `VINDEX_BENI_OFFICE_MAILBOX_ENABLED`. I kontroler i radnik zahtevaju S02 Office ON u izolovanom testu, ali produkcija ostaje OFF. Stari `VINDEX_MAILBOX_POLL_ENABLED` mora ostati OFF; njegov ON isključuje novi put. Nema novog servisa, scheduler-a, queue-a ili globalnog owner-a. Kontroler radi najviše jednu ograničenu proveru po referenci u ciklusu od 60 sekundi i odmah se budi posle izričitog mandata. Koristi postojeći 60s lease konekcije, najviše 3 neuspešna sadržajna pokušaja; uspešna provera bez događaja nije neuspešan pokušaj. Token se automatski ne osvežava: istek jasno zaustavlja prijem. Ponovno lično povezivanje ostaje zaseban OAuth tok.

Prvi obim je isključivo unapred zamrznuta serverska SYNTHETIC referenca i jedan tačno otisnut prilog po poruci. Klijent ne šalje sirovi sadržaj, proizvoljan predmet, procesor ili politiku. Dodatni/nejasni prilozi ostaju na pregledu; to nije dokaz opšte obrade svakog mejla. Druga konekcija nije nasleđeni mandat. Nova stvarna dostava istih bajtova ima svoj message occurrence i posao; fizički replay istog događaja ima isti posao. Stvarni Google transport nije zamenjen demo servisom u proizvodnom kodu: samo privatni LAB entry koristi HTTPX Google dubl.

### Drugi stvarni nalog — posebna buduća kvalifikacija, NOT_RUN

Ovlašćeni vlasnik lično prolazi postojeći Vindex OAuth tok za taj nalog i njegovu postojeću korisničku oznaku. Readonly scope je na nivou sandučeta; oznaka je filter. Tek nakon potvrde konekcije i zasebne politike/mandata na odobrenom cilju proverava se jedan sintetički prilog. To se ne izvršava u ovom razvojnom zadatku, ne podrazumeva novu cloud aktivaciju i ne dobija PASS iz laboratorijske druge konekcije.

Safe-stop: prvo ugasiti novi S04 flag na kontroleru i radniku (u budućem posebno odobrenom izdanju). Time staju novi pristupi sadržaju, claim i reap novih mejl poslova; podaci i zakonito sačuvani rezultati ostaju. Ne vraćati starog izvršioca koji zaobilazi 166 provere. Ne brisati grantove, konekcije, poslove ili Storage radi oporavka. SQL166 je aditivni predlog, bez automatske primene ili rollback DDL-a. Pre budućeg izdanja potrebni su tačan target/operator, schema preflight, kompletna konfiguracija, dozvoljena obrada i kompatibilan recovery; ova predaja to ne aktivira.
