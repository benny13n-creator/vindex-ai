# S08 — original, format i proverljivo poreklo izvoda

Osnivač je 7. decembra 2026. odobrio ograničenu kvalifikaciju dva postojeća režima bez dodatnog troška, zatim nastavak S08. Osnovica S08 je aktuelni main `5810bf94cb0e3b27a07949d9c6b66d6f16719fef`, tree `a3a6f75a548e23625d7f4023c5f8d38593317c30`; zasebna grana `codex/beni-office-sprint-08`. Priprema ograničene aktivacije je zaseban PR118, nije skrivena zavisnost ovog sprinta. Raniji WIP i ručne instance ostaju netaknuti.

## Ishod i granice

Za svaki primljeni sintetički fajl advokat nalazi pravi original i proverljivu vezu sa prijemom/predmetom, formatom i dostupnom lokacijom izvoda. PDF koristi stvarne fizičke strane; DOCX/TXT ne dobijaju izmišljen broj strane. Slika je jedan izvor slike, ne izmišljena PDF paginacija. Oštećen/nepodržan fajl ima vidljiv ishod. Nejasna pripadnost ili granica više dokumenata zaustavlja automatsko nastavljanje i ostavlja pregled, sa očuvanim originalom.

Reuse: postojeći upload/receipt, `RegisteredSyntheticSource`, `OfficeQueue`, `IntakeWorker`, `uploaded_doc.extractor`, kanonski intake result writer, `get_job_documents`, segmenti i postojeći V2 prijem. Nema drugog reda ili engine-a. Jedan Office prijem zadržava postojeći jedan poslovni rezultat; ne uvodi se neograničena automatska obrada mešovitog PDF paketa. S09/500 fajlova ostaje zaseban.

Produkcioni S02–S07 režimi ostaju OFF. Bez produkcionog DDL/DML, novih resursa, pravih spisa, Gmail-a, model/voice/push poziva, troška ili pravnih radnji. Model u laboratoriji je eksplicitni lokalni double; OCR mora biti stvaran kada se to tvrdi. Kvalitet stvarnog modela i poverljiva produkciona upotreba nisu kriterijumi koje sintetički PASS zatvara. Eventualni najmanji aditivni SQL ostaje isključivo izolovani LAB predlog, bez startup migracije ili prepisivanja 151–166.

## Redosled i uslov prelaza

| Korak | Provera/isporuka | Uslov |
| --- | --- | --- |
| 01 | Osnovica, postojeći izvori i vlasnici izvršavanja | Poznate putanje prijem → zakup → original → ekstrakcija → upis → običan korisnički read. |
| 02 | Nezavisan sintetički popis pre izmene programa | Fiksni događaji, formati, markeri/strane i očekivani ishodi. Izostavljen ili dupliran rezultat obara popis. |
| 03 | Neizmenjena osnovica | Izvršen format/original/opoziv/provenance RED ili pošten već postojeći PASS; ne samo pretpostavka. |
| 04 | Tačan original i aktuelno pravo | Isti raw bajtovi i hash; pogrešan vlasnik/predmet ili opaženi opoziv zaustavljaju predaju pre sadržaja. |
| 05 | Digitalni PDF po stranama | Redosled i markeri svake strane, bez preskakanja/dupliranja, proverljivo iz originala. |
| 06 | Skenirani PDF i PNG/JPEG | Stvarni OCR, izmerena pouzdanost i postojeći pregled nepouzdanih vrednosti. Bez lažnog OCR/READY. |
| 07 | DOCX i TXT | Tekst i tabele očuvani, nema izmišljene fizičke paginacije. |
| 08 | Oštećen/nepodržan sadržaj i nejasna pripadnost | Konkretan vidljiv ishod; nula neodobrenih procesora ili tihog pogrešnog predmeta. |
| 09 | Replay, nova dostava, verzija i drugi vlasnik | Stabilni identiteti; nova dostava istih bajtova ne nestaje; original/advokatska istorija se ne prepisuju. |
| 10 | Stvarni izolovani Auth/PG/Storage/worker/API | Nezavisna očitavanja i običan korisnički read; setup operator nije worker. |
| 11 | Postojeći V2 prijem i original | Stvarni browser, tačan izvor/lokacija, reload i očuvan postojeći editor; prikaz ne pokreće posao. |
| 12 | Regresije, pregled i kandidat | Tačan commit/tree, izvršeni ciljni CI čvorovi, očuvan RED/cleanup, zasebne granice aktivacije. |

Dokaz i status svakog koraka vode se u [jednom postojećem registru](BENI_REGISTAR_SPRINTOVA.md). Nedostajući dokaz ostaje NOT_RUN/BLOCKED, preskočeni posao nije PASS. Ne aktivirati S09.

## Aditivni LAB ugovor i zaustavljanje

`S08_DOCUMENT_PROVENANCE_PROPOSAL.sql` dodaje samo nullable `intake_documents.source_provenance` i dopunjava postojeće fenced result/receive/readback funkcije. Stare migracije i redovi ostaju netaknuti. Preduslov je tačno poznato telo, vlasnik, SECURITY DEFINER/search_path i efektivni EXECUTE ACL prethodnika; drift se odbija pre DDL-a. Jedna transakcija, lock timeout 5 s / statement timeout 60 s. Nema startup izvršavanja.

`VINDEX_BENI_DOCUMENT_PROVENANCE_ENABLED` mora biti eksplicitno `1` za novi Office zapis porekla; odsutan flag je OFF. Bez nove LAB šeme taj režim ne aktivirati. Safe-stop celog Office rada koristi postojeće isključenje Office režima i uredno gašenje radnika, uz očuvane poslove/originale. Ne brisati kolonu ni rezultate radi povratka. Stari provereni worker ne sme dobiti novi flag niti se predstavljati kao writer porekla. Produkcioni target/operator/DDL/aktivacija nisu odobreni ovim kandidatom.

Lokacija entiteta se zasniva samo na doslovnom podudaranju u pročitanom izvorniku. Više strana znači eksplicitno više kandidata; normalizovan datum/iznos bez doslovnog podudaranja ostaje `NOT_LOCATED`. Nema nagađanja broja strane ili dupliranja punog teksta u metapodacima.

## Izričit jezik registrovanog OCR izvora

Nije promenjen podrazumevani legacy OCR izbor. Za S08 Office izvor koji stvarno zahteva OCR bira se izričit `ocr_language` iz serverskog manifesta, trajno sačuvan u izvoru i obnovljen kroz isti fenced metadata RPC: `eng`, `srp_latn+eng` ili `srp+eng`. Klijent i dalje šalje samo referencu izvora, ne proizvoljan jezik/tekst/URL. Nepostojeći paket ili nepotvrđen izbor zaustavlja obradu; izričita putanja nema tihi eng fallback ni automatsku transliteraciju/ispravku teksta. ContextVar izoluje paralelne poslove, a zapis porekla beleži stvarno izabran jezik samo kada je OCR korišćen. Nova LAB delta dodaje nullable kolonu u `beni_processing_sources` i proširuje postojeće receive/operation/result funkcije uz tačne predecessor/ACL kontrole. Stari redovi ostaju neizmenjeni; uključivanje novog režima nad izvorom bez jezika nije skriveni backfill. Promena jezika pod istim događajem daje konflikt.

To je kontrola procesorske konfiguracije, ne garancija savršene OCR tačnosti. Legacy negativni otisci i njihovo obavezno ljudsko pregledanje ostaju u dokazima. Šira produkciona obrada mora posebno potvrditi ko registruje jezik stvarnog izvora i postupak dopune kada nije poznat. Ovaj kandidat to ne aktivira.

Digitalni PDF i tekstualni formati se i dalje čitaju bez OCR jezičkog paketa. Izabrani paket proverava se na stvarnoj OCR granici, a ne pre čitanja tekstualnog sloja. Ako za potreban OCR jezik nije potvrđen, nema automatskog izbora jezika; original ostaje sačuvan, obrada staje ili traži pregled prema postojećem fail-soft ugovoru.
