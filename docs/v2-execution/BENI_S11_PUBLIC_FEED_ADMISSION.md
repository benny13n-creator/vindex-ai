# S11: prvi korak prijema javnih objava

Beni treba da reaguje na novu informaciju i pripremi sledeći korak pre instrukcije advokata. Javna provera propisa je odvojena od predmeta i obrađuje samo javne izvore. Ovaj kandidat implementira ugovor prijema jednog RSS snimka u `shared.beni_legal_feed.read_law_feed`. Ne menja postojeći cron ni produkcioni tok.

- Uredno prazan snimak, nedostupan izvor, nečitljiv snimak i delimičan rezultat imaju različite ishode.
- Različite stavke nisu odsečene na 50; duplikati istog sadržaja označavaju se stabilnim otiskom unutar snimka. Otisak nije dokaz izdanja ili verzije člana.
- Nevažeći datum nema zamenu današnjim; adrese van odobrenih javnih hostova ne prolaze. Modul sam ne otvara adrese iz stavki.
- Sintetičko očekivanje: 64 dostave daju 61 različitu objavu i 3 ponovljene. Rezultat svih nevažećih stavki ostaje delimičan, ne prazan.
- Ograničenje: ovo ne dokazuje potpunost izvora, važenje propisa, pravnu primenljivost, deduplikaciju između ciklusa, raspored, oporavak iz arhive, automatsku pripremu ili upotrebu stvarnih predmeta.
- Nastavak: potvrditi režim službenog izvora i arhive; povezati dokaz pokrivenosti i trajni prijem sa postojeće odobrenim radnikom. Procena uticaja i nacrt zahtevaju važeći mandat po predmetu, izvor i pregled advokata. Bez slanja klijentu/sudu.

`python -m pytest -q tests/test_beni_legal_feed.py` koristi samo sintetički ulaz, bez mreže ili baze.
