# S13 / N5–N6 — ponovljiva lokalna PostgreSQL proba

Ulaz je postojeći kanonski bootstrap, proširen posebnom podkomandom. Ne pokretati
`up`, ne tražiti DSN, ne birati postojeću bazu i ne pripremati manifest ručno.

## Preduslovi

- Čist lokalni Git checkout kandidata; Python 3.11–3.13 i već instalirane postojeće
  `requirements.txt` / `requirements-dev.txt` kroz repo installer. Ova komanda
  ništa ne preuzima i ne instalira.
- Lokalni PostgreSQL 17 (`initdb`, `pg_ctl`, `psql`). Postojeće otkrivanje alata iz
  `scripts/test_db.py`: `VINDEX_PG_BIN`, PATH, zatim standardna Windows instalacija.
  Linux sesija ne sme biti root, Windows sesija ne sme biti elevated.
- Već instaliran PostgREST **13.0.8** na PATH-u ili prosleđen `--postgrest`.
- Potrebni lokalni podaci biblioteka moraju biti dostupni bez mreže. Ako import
  zahteva tokenizer cache, koristiti već pripremljen `TIKTOKEN_CACHE_DIR`.
  Offline import proba proverava ovo pre nastanka DB fajlova.
- Dozvola za sopstvene lokalne procese, loopback portove i pisanje u izlaznu
  fasciklu. Ne koristiti `.env` sa produkcionim pristupima u checkout-u.

## Jedna komanda iz korena repozitorijuma

```powershell
python scripts/test_db.py s13
```

Ako PostgREST nije na PATH-u, ista komanda sa eksplicitnim postojećim binarnim
fajlom; to nije adresa baze niti preuzimanje novog servisa:

```powershell
python scripts/test_db.py s13 --postgrest "C:\Tools\PostgREST\postgrest.exe"
```

Opcioni `--output "C:\...\s13-lab-runs"` bira samo fasciklu dokaza. Podrazumevana
je `../s13-lab-runs`, van Git checkout-a. Symlink/junction izlazi i izlazi unutar
izvornog repozitorijuma se odbijaju. Svaki poziv pravi novi UUID direktorijum.

## Šta se izvršava i šta je stvarno

1. Statički preduslovi, stvarni SHA/tree/čist status, verzije alata i offline
   import. Nedostatak vraća `BLOCKED`, exit 2, pre DB fajlova/upisa. Nema fallback-a
   na port 5432, 55432/3 ili korisnički DSN.
2. Novi, vlasnički označen native PostgreSQL klaster sa novom lokalnom lozinkom,
   SCRAM-om i loopback-only vezom. Prva konekcija je isključivo ka upravo nastalom
   procesu. `data_directory`, port, slušanje, bootstrap uloga i system identifier
   moraju odgovarati pre primene šeme.
3. Jedna transakcija primenjuje **cele kanonske SQL fajlove** navedene u
   `scripts/s13_finance_lab/schema.py`; manifest čuva njihove sirove bajtove/hash.
   Jedini laboratorijski SQL je infrastrukturni Auth/role/default-grant bootstrap.
   Ne zamenjuju se billing tabele, politike, numerički tipovi ili business funkcije.
4. Novi lokalni PostgREST i privatni aplikacioni proces koriste postojeće N5/N6
   rutere i `IdempotencyMiddleware`. Auth je izričito lokalna potpisana sintetička
   JWT zamena, **nije GoTrue dokaz**. Legacy API pristupa bazi sa lokalnim
   `service_role`, kao postojeći ugovor; odvojene stvarne `authenticated` role
   proveravaju kanonski RLS i odbijanje tuđeg predmeta/stavke. Ne tvrdi se da je
   service_role pristup korisničko ovlašćenje.
5. Nezavisna fixture očekuje 1200.50 RSD. Čitanje pregledanog nacrta ne kreira
   stavku. Neprijavljen pokušaj je odbijen, drugi korisnik odbijen, nedostajuća
   cena odbijena. Tek eksplicitni vlasnički N5 POST modeluje ljudsku odluku o
   evidenciji naknade. To nije stvarno Benjaminovo/Bojanovo stručno prihvatanje.
   Nezavisna PG konekcija meri iznos, vlasnika, predmet, broj stavki i trajni
   idempotency zapis. Isti ključ/telo i restart celog API procesa vraćaju isti ID,
   bez dodatne stavke; promenjeno telo pod istim ključem se odbija.
6. Tek posle sačuvanog `step5.json: PASS` sledi isti predmet/nacrt/zadatak/stavka
   i normalni CSV izvoz. Naziv predmeta, jedinstvena referenca rada/nacrta u opisu,
   iznos RSD i status se slažu sa nezavisnim SQL očitavanjem. Drugi poznati predmet
   bez odluke nema stavku; tuđ izvoz je prazan. Neobračunato nije plaćeno.

Pregledani nacrt je verzionisan sintetički **preduslov-snapshot**; ne izrađuje se
ponovo S12, ne poziva se model i ne proglašava pravno odobrenje. Prava za naplatu
ne nastaju čitanjem nacrta. Nema novih tarifa, faktura, slanja, SEF-a ili banke.
Novi source-bound automatski predlog naplate nije uveden niti kvalifikovan ovim
manualnim N5 ugovorom.

## Dokazi, prekid i čišćenje

U novom direktorijumu ostaju `manifest.json`, `step5.json`, `step6.json`, `report.csv`.
Manifest ne sadrži DSN, JWT, lozinku ili ključ šifrovanja. `runtime` sadrži samo
privremene lokalne konfiguracije i briše se nakon potvrđenog zaustavljanja
**sopstvenih** API/PostgREST/PG procesa. Roditeljski direktorijum dokaza se ne briše.
Oznaka vlasništva i apsolutni child-path moraju odgovarati; kod neusaglašenosti
čišćenje odbija brisanje. Ni shared TEMP ni postojeći PostgreSQL servis se ne diraju.

Kod neuspeha ostaje faza, tip greške, SQLSTATE gde je dostupan i lokacija u kodu,
bez sirovog SQL/HTTP/credential dump-a. Korak 6 ostaje NOT_RUN ako 5 nije prošao.
Nasilno gašenje samog launchera/računara nije automatski recovery dokaz: sačuvati
direktorijum i tražiti pregled njegovog vlasništva, ne pokretati generički `down`.

Ponoviti **istu komandu** nakon završetka prvog poziva. Drugi poziv uvek pravi
nov klaster, nove identitete i novu probu. Tek drugi uspešan, očišćen poziv nad
istim SHA/tree/šemom/fixture-om dobija `repeat_from_zero: PASS`, sa otiskom
prethodnog manifesta. Jedan prolaz nije dokaz ponovljivosti. Rezultat sa drugim
SHA-om ili preskočenim korakom nije taj dokaz.

Mrežni brojači su opaženi u child aplikaciji; dve namerno blokirane canary probe
proveravaju guard. Dopuštene su samo veze ka njenom lokalnom PG/PostgREST-u i
stdlib socketpair. Ovo nije globalni OS firewall niti produkcioni egress audit.

## Razvojna kapija

`tests/test_s13_lab_bootstrap.py` proverava fail-closed preduslove, putanje,
promenjenu oznaku vlasništva, odbijanje brisanja živog servera, očuvanje tuđeg
resursa i evidencije, sirovi schema manifest i uklanjanje nasleđenih pristupa.
Unit testovi nisu zamena za dva izvršena servisna prolaza. S13 se ne zatvara samo
na osnovu ovog dokumenta. Trenutni stvarni rezultat vodi kanonski registar sprintova.
