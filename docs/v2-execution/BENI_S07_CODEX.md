# S07 — odluka vezana za tačan izvor

Razvoj pre aktivacije S05/S06 izričito je dozvoljen 6. decembra 2026, bez dodatnih troškova. Osnovica ovog zasebnog worktree-a je S06 `9078b67e5ab6a694499fcbbadd6935f088fac713`, nad S05 `b02c4c3` i main `ae28c657`. Ovo je razvojni kandidat, ne potvrda produkcione aktivacije ili završenog celog S07.

## Reuse i najmanja promena

`rok_potvrda` ostaje jedini writer i čitač istorijske odluke. Njegov postojeći neizmenjivi audit čuva i serverom formiran `source_binding_v1`: identitet predmeta, izvora i obaveze, datum, poreklo, hash izvornog fajla i trenutnog teksta. Opis obaveze se vezuje hash-em, ne kopira u novi dokaz. Nema nove tabele, migracije, queue-a, pravnog kalkulatora ili slanja.

`rok_source_approval` odvaja istorijsku potvrdu od trenutne izvršivosti. Jedinstveni `rokovi.sme_pristupiti` / `sme_pokrenuti_obavezu` traži aktuelnu vezu za ACTION, CLIENT i EXPORT_EXTERNAL, čak i ako pozivalac donese zastareli skup CONFIRMED. REJECTED ostaje apsorbujuće stanje. INTERNAL je istorijski prikaz, ne potvrda pristupa: rute i dalje moraju autorizovati čitaoca.

Podrazumevano OFF: `VINDEX_BENI_SOURCE_APPROVAL_ENABLED`. Za kontrolisanu kvalifikaciju potreban je eksplicitan serverski UUID spisak `VINDEX_BENI_SOURCE_APPROVAL_MATTERS`. Pogrešan ili prazan konfigurisan opseg ne otvara obradu. Nema proširenja postojećih synthetic grants ili cloud dozvole.

Pre potvrde/ispravke V2 šalje samo opaque otisak prikazane osnove. Server ponovo čita vlasništvo, predmet, dokument i reviziju; zastarela osnova daje 409 pre upisa, nepoznata 503. Odbijanje ostaje moguće. Ispravka čuva staru odluku i vezuje novu za isti izvor; postojeći delimični upis se ne predstavlja kao da ništa ranije nije upisano.

Promena između provere i audit upisa ne menja prethodno viđenu osnovu: istorijska odluka se može sačuvati, ali ponovni readback i izvršni gejt ne kvalifikuju novi izvor. To nije obećanje atomske transakcije sa svim promenama izvora. Izlazni kanal mora proveriti centralni gejt neposredno pre svoje radnje; već poslati sadržaj ne može biti povučen.

## Izvršeni dokazi

- Neizmenjeni S06 kandidat: normalni HTTP tok potvrdi rok, zatim promena teksta uz isti raw-file hash; ACTION je ostao dozvoljen. Sačuvan RED. To je nedostajući S07 ugovor, nije potvrđena produkciona ranjivost.
- Ciljane Python/HTTP probe: promena teksta/hash-a/veze, zamena istog naziva, nestali izvor, nedostupna provera, stari prikaz, odbijanje, replay, ispravka i opoziv pristupa. Auth/DB su eksplicitni dublovi.
- `python -m tests.s07_native --runtime <owned> --evidence <private>`: stvarne PG LOGIN/RLS uloge i kanonski audit writer/čitači. Nezavisna konekcija potvrđuje commit; JSON TEXT metadata se stvarno čita, promena izvora zaustavlja radnju uz očuvanu potvrdu, novi eksplicitan pregled radi, odbijanje ostaje završno, tuđi read/forgery i DELETE odbijeni. Minimalna šema nije produkciona schema parity, GoTrue ili PostgREST dokaz. Nula provider poziva.
- `node tests/beni-s07-source-e2e.mjs`: 7 stvarnih V2→FastAPI browser provera, sa Auth/DB dublovima. Desktop/390px snimci pregledani. Zastareli prikaz nema audit upis; posle promene potvrđenog izvora ostaje istorija i vidljivo ograničenje u Obavezama i Kalendaru. Nepoznat izvor blokira potvrdu/ispravku, ne odbijanje. Nula spoljnog saobraćaja.
- `node --test tests/beni-s01-api.test.mjs`: 17 PASS. Samo tačno imenovani prewrite SOURCE_CHANGED prevodi se u poznat neuspeh bez upisa. Nepoznat/izgubljen ishod se ne pretvara u siguran neuspeh niti ponavlja.
- Pogođeni postojeći Python skup: 302 PASS, 7 SKIP, 2 XFAIL (nasleđene granice nisu PASS). Zasebno stvarna PG regresija `tests/test_ba05_migracija_144_postgres.py`: 9 PASS. Postojeći identitet različitih obaveza i odbijene preformulacije ponovo se koristi; nije nov razvojni dug.

## Otvoreno pre zatvaranja i aktivacije

Ovaj kandidat pokriva dokumentom vezane rokove u eksplicitnom canary opsegu i njihove postojeće centralne potrošače. Potpuna matrica svih ročišta, izvan-kronologijskih podsetnika, svih izlaznih kanala i njihove stvarne granice slanja još nije kvalifikovana. Nema tvrdnje da je ceo S07 završen ili da je svaki interni čitač već proverio pristup. Nema produkcionog modela, fizičke push dostave, aktivacije ili opšteg P/N07/beta zatvaranja.

CI mora stvarno izvršiti novi S07 čvor; preskočeni drugi sprintovi nisu PASS. S06 ostaje zaseban OPEN zbog prvog automatizovanog nacrta i stvarnog kvalifikovanog modela. S05 aktivacija/telefon ostaju otvoreni. Ne mergeovati stacked zavisnosti pre njihovih required provera, review-a i konkretnog kvalifikovanog release paketa.

Dodatna granica: nasleđeni N03 FD2/FD6 XFAIL ostaju otvoreni za tvrdnje/izvore bez autoritativne veze; modelom pripisan dokument_id sam po sebi nije dokaz porekla. Zasebna tabela rocista i njen ručni nalog nisu automatski dokumentom vezana odluka iz ovog kandidata. Za eventualnu aktivaciju, safe-stop mora zaustaviti relevantne izlazne radnje; isključivanje samo novog gate-a može vratiti staro ponašanje i nije kvalifikovan recovery. Lokalni S01 browser sa S07 OFF: 3 PASS. S07 target47591120665 i Security47591120658 SUCCESS na programskom6076e3e; puni suite/runtime još rade pri ovom preseku.

### Aktuelna osnova ročišta

Opt-in hearing_current/filter_hearings proverava postojeći kanonski zapis, isti predmet/vlasnika, zakazano stanje i prikazana polja/reviziju. Ne daje dokumentom izvedeno pravno odobrenje. Povezani ICS, email, SMS, Viber, WhatsApp i briefing čitaoci ne koriste zastareo ili nedostupan snapshot za novi izlaz. Izvoz vraća503 na neizvesnost; briefing čuva unavailable status, bez lažne praznine. Testovi tests/test_s07_hearing_boundary.py i minimalni native PG proveravaju ovu granicu. To nije dokaz fizičke dostave ili atomskog opoziva već poslatog sadržaja. S06 automatski prvi nacrt i dokument-izvor/ročište ugovor ostaju zasebno otvoreni.
