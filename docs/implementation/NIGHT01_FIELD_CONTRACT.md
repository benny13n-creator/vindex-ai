# Noćni sprint 01 — potvrda polja (lokalni kandidat)

V2: Prijem dokumenata → ispravi/potvrdi pojedinačno polje → pregled dokumenta
→ prikači original → „Pregledaj upis potvrđenih polja“ → izbor i potvrda upisa.
Prikačivanje i upis činjenica su odvojene korisničke odluke. Visoka pouzdanost
modela nije potvrda. Stari klijenti finalizacije zadržavaju svoj ugovor; V2 šalje
`reviewed_fields_only=true`, pa novi predmet ne dobija nerevidirani broj/naslov.

| Entitet | Polje predmeta | Uslov |
| --- | --- | --- |
| case_number | broj_predmeta | pregledano, izabrano, isti izvor i vrednost |
| plaintiff | tuzilac | isto; značenje uloga u drugim postupcima nije ovde zaključeno |
| defendant | tuzeni | isto |
| court | sud_naziv | nova aditivna kolona, SQL 167 |
| amount | vrednost_spora | nedvosmislen RSD zapis, decimalni tekst, bez konverzije valute |

GET/POST `/api/smart-intake/jobs/{id}/fields` koristi postojeći identitet sesije.
Klijent ne određuje aktera. SQL ponovo proverava vlasnika posla i predmeta,
tombstone, završeno prikačivanje, pregled entiteta i nepromenjen izvorni otisak.
Izbor mora odgovarati konkretnim ID-evima i sačuvanim vrednostima entiteta.
Dupli entiteti istog tipa zahtevaju razjašnjenje, ne „poslednji pobeđuje“.
Postojeći podatak mora odgovarati prikazanom snapshot-u; različita neprazna
vrednost zahteva i posebnu saglasnost za zamenu. Nerevidirana/nezabrana polja,
opis i naknadne ručne izmene ostaju očuvani.

`apply_intake_fields` je SECURITY INVOKER, EXECUTE samo za postojeći service_role.
To nije korisničko ovlašćenje: autoritativni akter dolazi iz API sesije i proverava
se u SQL-u. Korisnička uloga nema EXECUTE niti direktan INSERT/UPDATE/DELETE
evidencije. RLS ograničava čitanje odluke na njenog aktera koji i dalje poseduje
aktivan predmet. Delegirano pisanje nije uvedeno.

Jedna kratka transakcija: posao → predmet → entiteti pod lock-om → upis polja i
odluke. Nema provider poziva. Odluka čuva originalnu i potvrđenu vrednost,
entitet/dokument, otisak izvora i pre/posle stanje. Isti skup entiteta/vrednosti
istog posla vraća istu odluku bez ponovnog pisanja; redosled u zahtevu nije ključ.
Izgubljen odgovor zato dozvoljava readback i isti zahtev. Greška upisa odluke
rollback-uje polja. Odluka prati kanonski purge posla/predmeta preko uskih FK
cascade veza; ne blokira postojeće brisanje. Ona nije novo pravno odobrenje.

## SQL i granica isporuke

`migrations/167_intake_confirmed_fields.sql` je **lokalni aditivni predlog**, ne
primenjena produkciona šema. Broj je proveren kao slobodan na osnovici adb211ec.
Pre bilo kakve buduće primene potrebni su pregled trenutne šeme, tipova i prava
za predmeti/intake_jobs/intake_documents/extracted_entities, kanonski prethodnici
015/073/074/093/094/095/114, potvrda da 167 objekti ne postoje, usko odobrenje
targeta/operatora i sačuvan manifest sirovih bajtova. Nema startup migracije.

Postuslovi: nova kolona, tabela i RLS/policy; RPC i decimalni helper kao invoker;
PUBLIC/anon/authenticated nemaju EXECUTE; samo read vlasničke evidencije za
authenticated; service_role ima SELECT/INSERT evidencije, bez UPDATE/DELETE.
Testirati atomsku potvrdu, konflikt, replay i očuvanje drugog predmeta.
Ako šema nije dostupna, upis polja vraća vidljiv zastoj. Ne prikazivati uspeh.
Safe-stop čuva original, posao, postojeće vrednosti i odluke; ne brisati objekte
ili vraćati nerevidirano popunjavanje kao oporavak.

## Izvršeni dokaz i ograničenja

Izolovani PG17 koristi postojeći `OwnedPostgres`: nov direktorijum/port/lozinka,
prvo read-only potvrda identiteta servera, zatim sirovi kanonski SQL i synthetic
podaci; čišćenje proverava vlasništvo i ugašen proces. GUC za auth.uid je LAB
zamena; psycopg nije PostgREST. Nema GoTrue prihvata u ovom dokazu.

Komande iz korena, Python 3.11.15:

```powershell
$env:NIGHT01_RUNTIME='<session>/night-01-scan-intake/runtime'
$env:NIGHT01_PG_BIN='C:/Program Files/PostgreSQL/17/bin'
python -m pytest -q tests/test_night01_fields_postgres.py -p no:cacheprovider
```

V2 browser: `node frontend-v2-ng/tests/night01-fields.mjs`, uz
`NIGHT01_EVIDENCE` koji pokazuje na zaseban direktorijum artefakata i postojeći
Playwright. To je stvarni V2/HTTP UI sa eksplicitnim Auth/DB/OCR dvojnicima,
odvojeno od PG/RLS testa. Snimci konflikta i ponovnog otvaranja su pregledani.
Nije dokazan kvalitet OCR-a/modela ni objedinjeni stvarni servisni lanac.
