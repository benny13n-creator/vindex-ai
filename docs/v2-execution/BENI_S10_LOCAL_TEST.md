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

Ako nesto odstupi, stanite i sacuvajte lokalni snimak pre ponovnog starta. Ne pokusavajte stvarni OAuth, slanje ili naplatu. U ovom lokalnom adapteru nejasan scope i nedostajuci prilog zaustavljaju rad, ali Beni lista cekanja i potpun autorizovan nastavak tih slucajeva jos nisu kvalifikovani. Ne predstavljaju se kao zavrsena funkcija.

## Zaustavljanje i cist pocetak

U terminalu ovog servera pritisnite Ctrl+C. Time se zatvara samo ta instanca. Ponovno pokretanje iste komande pravi novu memorijsku probu na reviziji 1; postojece EML, ocekivanja i evidencija u navedenom runtime-u su lokalni sinteticki artefakti. Za ocuvanje prethodne probe promenite samo `--runtime` na novi privatni direktorijum. Ne resetujte instance S06/S07 na 61740/61741.

Prihvatanje Bojana i produkcija su NOT RUN. Autoritet statusa i preostale blokade ostaju u BENI_REGISTAR_SPRINTOVA.md.
