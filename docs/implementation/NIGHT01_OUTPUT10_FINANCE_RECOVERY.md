# #10 — finansijski oporavak i Gmail grant, lokalna završna sanacija

Ulaz 3eb5ec53422af40628ddacd31099509fbba7b7a4 / tree 1789399390fcf093d1a59a6e21ca5af2eb415641. Program e0d630c9 / tree d046bd7d ima isti izvršni sadržaj; razlika je šest dokumentacionih fajlova. Main139d5e22 i PR135 b7ff7722/c7e2627d potvrđeni read-only22:01 UTC, bez drifta ili udaljenih mutacija. Radno stablo je bilo čisto.

## Kapija 0 — RED pre promene programa

Postojeći puni 771 PASS / 1 FAIL i invoice-RED.json ostaju netaknuti. Novi privatni launcher legacy_red.py učitava tačne Git blobove routers/billing.py na main139d5e22 i kandidatu3eb5ec53, u odvojenim procesima, nad istim kanonskim sopstvenim PG17/RLS uslovima. Koristi stvarni HTTP/ASGI i stvarne transakcije, sa imenovanim Auth/SQL transportom i audit dvojnikom; nije GoTrue/PostgREST ili produkcioni incident.

Oba izvora reprodukuju: INSERT commit/izgubljen odgovor → header bez veza; UPDATE commit/izgubljen odgovor → kompenzacioni DELETE i billed stavke bez fakture; nestanak procesa pre UPDATE-a → orphan header; kontrolisani preklapajući paralelni skupovi → delimično povezivanje, zatim DELETE i orphan billed stavka. Event/Barrier imaju konačne limite; nema nasumičnog ponavljanja. Nezavisna DB sesija očitava sve ID-jeve i veze. Dokaz finance-gmail-final-20261222/red-b12329a797df4a7284220232b8d12929/manifest.json, status RED_REPRODUCED_BOTH_SOURCES_FOUR_BOUNDARIES, cleanup/source_unchanged true. Prvi pripremni launcher je pogrešno filtrirao Windows environment posle clear-a; njegov FAIL i cleanup ostaju sačuvani, pa je ispravljen samo launcher.

## Zamrznut ugovor sanacije

Obična ruta i profaktura ostaju eksplicitni korisnički POST i status nacrt, bez #10 ljudskog approval ugovora, klijentskog ograničenja na fizičko lice ili novog RBAC-a. Vlasništvo svih stavki i predmeta, važeća kancelarijska pripadnost kada postoji i tačan kompletan skup proveravaju se u istoj backend-only PostgreSQL transakciji kao numeracija, račun, INSERT i povezivanje. #10 zadržava svoj postojeći approval i finansijski RBAC.

Nova namera ima trajan UUID u telu. Jednako telo/isti ključ vraćaju isti račun; izmenjeno telo/isti ključ je konflikt. Bez ključa se koristi stabilna identifikacija vlasnik/predmet/sortiran komplet stavki, uz istinito odbijanje ponovnog kreiranja starijeg klijenta i bez duplikata. V2 čuva samo intent UUID i otisak, bez sadržaja spisa/klijenta. Broj ostaje YYYY/NNNN, profaktura PRF-YYYY/NNNN. Ordinary i #10 dele isti actor lock; zasebne/uzastopne profakture ne smeju zapeti u starom SELECT MAX obrascu. Nikada se ne ponavlja INSERT zbog izgubljenog odgovora.

Sačuvani finansijski snapshot je trajni outbox za postojeći jedini audit writer. Unique poslovni audit i read/replay rekoncilijacija čuvaju tačno jedan događaj; prekid pre audit-a nije razlog za novu fakturu ili brisanje. Stari orphan reaper postaje pregled bez brisanja. Nova DB kapija odbija stare višezahtevne writer-e, i kada je #10 OFF. Postojeći nekonzistentni finansijski redovi zaustavljaju migracioni preflight, bez backfill-a, brisanja ili automatskog razrešenja stvarnih podataka. Produkcioni SQL nije odobren/izvršen; bez nove šeme pisanje mora fail-closed, ne pasti na raniji nebezbedni writer.

Račun koristi postojeći kanonski NUMERIC/round ugovor SQL174; stope, poreski osnov ordinary zahteva i datum/napomena se ne izmišljaju. Svaka razlika naspram starog float rubnog slučaja mora biti posebno prikazana i ostaje predmet poslovnog pregleda pre aktivacije. Nova matematička ili poreska pretpostavka nije skrivena u zelenom broju testova.

Implementacija/provere slede na ovoj osnovi; ovaj zapis nije PASS kapije1–6.
