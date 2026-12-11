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
- Potrebni lokalni podaci biblioteka moraju biti dostupni bez mreže. Ako import
  zahteva tokenizer cache, koristiti već pripremljen `TIKTOKEN_CACHE_DIR`.
  Offline import proba proverava ovo pre nastanka DB fajlova.
- Dozvola za sopstvene lokalne procese, loopback portove i pisanje u izlaznu
  fasciklu. Ne koristiti `.env` sa produkcionim pristupima u checkout-u.

## Jedna komanda iz korena repozitorijuma

```powershell
python scripts/test_db.py s13
```

Za proveru preduslova bez nastanka DB fajlova ili upisa:

```powershell
python scripts/test_db.py s13 --preflight-only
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
4. Privatni aplikacioni proces i lokalni SQL transport koriste postojeće N5/N6
   rutere i `IdempotencyMiddleware`. Auth je izričito lokalna potpisana sintetička
   JWT zamena, **nije GoTrue dokaz**. Legacy API pristupa bazi sa lokalnim
   `service_role`, kao postojeći ugovor; login nije superuser niti BYPASSRLS i
   eksplicitno preuzima svoju laboratorijsku ulogu. Odvojene stvarne `authenticated` role
   proveravaju kanonski RLS i odbijanje tuđeg predmeta/stavke. Ne tvrdi se da je
   service_role pristup korisničko ovlašćenje. Adapter prevodi samo ograničeni
   table-query protokol u parametrizovan SQL; svaka operacija je prava PG
   transakcija. Ne računa naknadu, ne odlučuje odobrenje i ne implementira replay.
   Ovo nije kvalifikacija PostgREST/Supabase mrežnog protokola ili GoTrue-a.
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
**sopstvenih** API/PG procesa. Roditeljski direktorijum dokaza se ne briše.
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
proveravaju guard. Dopuštene su samo veze ka njenom lokalnom PG-u i
stdlib socketpair. Native libpq transport koristi isključivo novostvoreni,
provereni loopback target i privatnu lokalnu konfiguraciju; nije obuhvaćen Python
socket brojačem. Ovo nije globalni OS firewall niti produkcioni egress audit.

## Razvojna kapija

`tests/test_s13_lab_bootstrap.py` proverava fail-closed preduslove, putanje,
promenjenu oznaku vlasništva, odbijanje brisanja živog servera, očuvanje tuđeg
resursa i evidencije, sirovi schema manifest i uklanjanje nasleđenih pristupa.
Unit testovi nisu zamena za dva izvršena servisna prolaza. S13 se ne zatvara samo
na osnovu ovog dokumenta. Trenutni stvarni rezultat vodi kanonski registar sprintova.

## Napomene za ponavljanje na drugom računaru

Postojeći installer je `scripts/install_dependencies.py`; ne instalirati upstream
orjson mimo postojeće meteorjson kompatibilnosti. Child koristi isto instalirano
okruženje sa njegovim startup hook-ovima. Nema nove zavisnosti ili preuzimanja.
Windows poziv izvršiti kao običan vlasnik računara, bez administratorske sesije.
Restricted sandbox token koji ne podržava initdb je blokator, ne povod za promenu
ACL-a ili priključivanje na postojeći servis. U ovoj sesiji initdb je zahtevao
izvršenje izvan sandboxa, bez administrativnih privilegija.

Pozive izvršavati redom: sačekati kompletan izlaz i cleanup pre sledećeg poziva.
Poređenje zahteva istu komandu i identitet alata. Nepotvrđen izlaz pg_ctl ne
dozvoljava brisanje čak ni kada je putanja sopstvena.

Na Windows-u child koristi stvarni interpreter umesto venv redirector-a. PID iz
autentifikovanog HTTP čitanja mora odgovarati procesu kojim launcher upravlja.
`restart-observation.json` čuva oba različita PID-a. Dokazuje se restart API-ja
uz istu trajnu bazu; nije dokaz izgubljene DB potvrde, pada OS-a ili PG restarta.
