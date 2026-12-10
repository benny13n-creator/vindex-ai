# S11: evidencija kontinuiteta javnih objava (laboratorija)

Kandidat nad `BENI_S11_PUBLIC_FEED_ADMISSION.md`. Lokalni SQLite registar čuva javne objave i priznaje presek pokrivenosti samo za datume za koje se pročitani rezultat tačno slaže sa nezavisno ustanovljenim, potpunim inventarom arhive. Taj inventar je sintetički u svim trenutnim testovima. Običan ili nedostupan RSS nikad sam ne zatvara dan. Posle ponovnog pokretanja vide se iste datumske praznine; nadoknada može zatvoriti samo konkretno dokazan dan. Naknadno uočena objava mimo zatvorenog inventara ponovo otvara proveru tog dana. Neuspešan upis ne ostavlja delimičnu potvrdu.

Nema izmene sadašnjeg crona, produkcione baze, konekcije s kancelarijskim predmetima, niti stvarnog zahteva javnom izvoru. Vlasnik adaptera za službenu arhivu mora dokazati poreklo, granicu arhive i potpun inventar (uključujući stvarno prazne dane). Registar ne može sam da potvrdi autentičnost ulaza i ne rešava ispravke inventara bez eksplicitnog usklađivanja. Bez tog ugovora nema produkcione tvrdnje o potpunosti, važenju ili 24/7 radu.

Proba: `python -m pytest -q tests/test_beni_legal_feed.py tests/test_beni_legal_coverage.py`. Sledeće: kvalifikovati službeni arhivski adapter, proveriti ponovljenu dopunu i uvezati sa postojećim raspoređivačem bez pravnih odluka ili slanja.
