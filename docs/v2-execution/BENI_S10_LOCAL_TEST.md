# S10 - privatni sinteticki prolaz

Ovo je lokalni razvojni test. Auth, baza i model su kontrolisani dvojnici. Nema Gmail-a, pravne ocene, slanja ili naplate. Ne unosite stvarne spise. Prvi nacrt nastaje iz EML-a preko postojeceg prijema i radnika; nije unapred upisan.

## Pokretanje

Iz korena lokalnog kandidata (putanja u privatnom LOCAL_HANDOFF.json):

```powershell
$env:PYTHON_DOTENV_DISABLED='1'
$env:PYTHONUTF8='1'
$env:TEMP=(Resolve-Path ../runtime).Path
$env:TMP=$env:TEMP
$env:TIKTOKEN_CACHE_DIR=$env:TEMP+'/public-tokenizer'
python -X utf8 -m tests.beni_night.s10_server --port 61750 --runtime ../runtime/s10-manual
```

Preduslovi: postojece Python zavisnosti ovog repoa i lokalni javni tokenizer cache iz pripremljenog runtime-a. Komanda ne instalira pakete i ne preuzima modele. Spreman start ispisuje `S10_LOCAL_READY 61750`. Ako je port zauzet, ne gasite nepoznati proces: izaberite slobodan port argumentom `--port`.

Otvorite http://127.0.0.1:61750/__night . Kliknite **Udi u sinteticku sesiju**, pa **Otvori sacuvani nacrt**. To je odvojeni testni identitet; nema root preusmeravanja u stvarni nalog. Ovo je localhost na racunaru koji pokrece komandu, nije javni link ili tunel.

## Samostalan prolaz (bez kljuca odgovora)

1. Otvorite izvorni dokument u postojecem predmetu i procitajte ga. Otvorite povezani sacuvani nacrt i uporedite ih. Pre promene zabelezite sta smatrate pogresnim ili izostavljenim. Test sadrzi namerne nedostatke; ovaj vodic ne navodi resenje.
2. Dopisite jednu svoju neutralnu napomenu u nacrt i sacuvajte je. Proverite da je ostala posle ponovnog otvaranja.
3. U postojecem polju za instrukciju trazite ciljanu ispravku onoga sto ste uocili. Ovaj model double podrzava samo pripremljeni mali sinteticki skup; ne predstavlja opsti model.
4. Pregledajte izvor, novu verziju i razliku. Proverite da vasa napomena nije nestala, da je to isti nacrt i da nije poslat ili odobren. Osvezite stranicu i ponovo proverite.
5. Proverite uzak viewport, ako zelite. To nije fizicki iPhone niti dokaz prijema obavestenja.
6. Vratite nalaz: da li ste samostalno otvorili pravi izvor/nacrt, koje nedostatke ste uocili pre ispravke, sta ste promenili, da li su napomena i ranija verzija ostale i da li je bilo odstupanja. Vreme testera unosi tester; automatski izvestaj ga ne izmislja.

Ako nesto odstupi, stanite i sacuvajte lokalni snimak pre ponovnog starta. Ne pokusavajte stvarni OAuth, slanje ili naplatu. Nejasan scope ne daje dozvolu za obradu. Za izricito potreban nedostajuci prilog postoji odvojena proba u nastavku; to nije automatsko pogadjanje svrhe ili potrebnih priloga iz teksta mejla.

## Dopuna poznate poruke klijenta potrebnim prilogom

Iz istog korena i sa istim lokalnim cache/TEMP podesavanjima:

```powershell
python -X utf8 -m tests.beni_night.s10_question_server --client --port 61754 --runtime ../runtime/s10-client-user
```

Spreman start ispisuje `S10_QUESTION_READY 61754`. Otvorite http://127.0.0.1:61754/__question, kliknite **Sinteticka sesija**, zatim **Otvori sacuvano pitanje**. Pocetno stanje je pitanje, bez nacrta i bez modelskog poziva. Poznata poruka i potvrdeni zadatak ostaju sacuvani. Naknadni sinteticni dokument je pripremljen normalnim upload/worker/review/finalize putem; nije unapred upisan nacrt.

1. Proverite da pitanje trazi potreban dokument, a ne ponovno kucanje poruke. Osvezite stranicu: ista priprema mora ostati.
2. Otvorite izvor u istom predmetu. U pitanju izaberite taj dokument i kliknite **Sacuvaj dopunu i nastavi** samo jednom.
3. Posle obrade kliknite **Proveri sacuvano stanje** ili osvezite stranicu. Otvara se povezani interni nacrt na pregled; ne novi predmet ili pravno odobrenje.
4. Ponovo osvezite i proverite isti rezultat. Nista se ne salje. Za proveru spornih podataka koristite samostalni prolaz iznad, bez kljuca odgovora u ovom vodicu.

Ovde su Auth/DB/model i mailbox eksplicitni lokalni dvojnici, a projekcija je SQLite. Nije dokaz stvarnog Gmail-a, produkcione trajnosti C/E/K callback-a, strucnog kvaliteta ili ljudske slepe probe. Podrazumevani C tok bez izricitog zahteva za prilog ostaje kompatibilan. Postojeci E/K izbor izvora ostaje odvojen.

## Zaustavljanje i cist pocetak

U terminalu ovog servera pritisnite Ctrl+C. Time se zatvara samo ta instanca. Ponovno pokretanje iste komande pravi novu memorijsku probu na reviziji 1; postojece EML, ocekivanja i evidencija u navedenom runtime-u su lokalni sinteticki artefakti. Za ocuvanje prethodne probe promenite samo `--runtime` na novi privatni direktorijum. Ne resetujte instance S06/S07 na 61740/61741.

Prihvatanje Bojana i produkcija su NOT RUN. Autoritet statusa i preostale blokade ostaju u BENI_REGISTAR_SPRINTOVA.md.

## Odvojena proba instrukcije — 10. decembar 2026.

Stanje stare probe 61765 sačuvano je bez reseta. Ta proba koristi stari dvojnik
koji je dodavao Prilog B i kada je instrukcija tražila samo promenu iznosa.
Njen raniji prolaz nije dokaz očuvanja ostatka teksta pri takvoj instrukciji.

Za ponavljanje samo izmene postoje dve zasebne čiste instance. Svaka počinje na
reviziji 2: početnih 18.000 dinara, bez Priloga B, sa napomenom
„Advokatska napomena ostaje.“ Napomena je već sačuvana normalnom API rutom;
prvi nacrt je napravljen postojećim writer-om sa lokalnim modelskim dvojnikom.

Iz korena ovog lokalnog worktree-a proverene komande su:

```powershell
python -X utf8 ../runtime/probe.py manual amount-only
python -X utf8 ../runtime/probe.py manual appendix-only
```

Komanda ispisuje adresu `/__instruction`; privatni manifest čuva izabrani slobodan
port, PID, kandidat i početno stanje. Ne koristi se reset stare probe. Otvorite
adresu, kliknite **Sintetička sesija**, pa **Otvori pripremljenu reviziju 2**.
U polje instrukcije unesite samo odgovarajući zahtev:

- Prva instanca: `Promeni samo iznos sa 18.000 na 20.000. Sačuvaj napomenu.`
- Druga instanca: `Dodaj Prilog B. Ostali tekst i napomenu ne menjaj.`

Primenite instrukciju jednom, osvežite i uporedite revizije. Prva mora promeniti
samo iznos; druga mora dodati samo rečenicu o Prilogu B i ostaviti 18.000.
Obe moraju zadržati ID i napomenu i napraviti tačno reviziju 3. Automatska provera
poredi ceo sačuvani tekst, a ne samo prisustvo traženih reči. Ručno prihvatanje
ove nove probe ostaje NOT_RUN dok ga tester ne obavi.

`python -X utf8 ../runtime/probe.py status amount-only` proverava svoju instancu,
a `stop amount-only` gasi samo njen manifestovani proces. Isto važi za
`appendix-only`. Za novi čist početak treba nova privatna runtime putanja i
manifest; ne prepisivati postojeće dokaze. Probe imaju sintetički Auth/DB/model,
postojeći V2/API i writer. Nisu dokaz stvarnog modela, produkcionog Auth/RLS ili
trajne baze nakon gašenja ovog memorijskog dvojnika. Spoljni pozivi su blokirani.

Benjamin je 10. decembra potvrdio ciljani ručni PASS na `62cef75a` za ova dva
scenarija. Ovaj prihvat važi za taj SHA. Lokalni review kandidat S09/S10 na
aktuelnom main-u ponovo izvršava oba scenarija automatski; njegov novi SHA i
snimci navedeni su u privatnom `S09_S10_LOCAL_CANDIDATE.json`. Stare ručne
instance nisu resetovane ni ponovo korišćene za taj automatski dokaz.
