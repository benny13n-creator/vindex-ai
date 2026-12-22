# #10 — odvojena kontrolna rubrika

Sintetička očekivanja: `tests/fixtures/output10/expected.json` i zasebno
`closure_expected.json`. Ne generišu se iz exporter-ove liste tabela ili iz
obračunatog rezultata. Ovu rubriku ne uključivati u uputstvo slepe probe.

| Izlaz/kontrola | Nezavisno očekivanje | Granica |
|---|---|---|
| Word | Izabrani A/rev2, 20.000, očuvana napomena, ćirilica/latinica i prelom, memorandum X; isti DOCX bajtovi kasnije u EML | OOXML i browser download; stvarni ljudski vizuelni prihvat NOT_RUN |
| EML/testni nacrt | Tačan potvrđen primalac, naslov i telo iz fixture-a; jedan DOCX prilog, isti dekodirani SHA-256; test create/read po jednom, send 0 | Provider je imenovani dvojnik; nije Gmail |
| Nepoznat nacrt | Prihvaćen zahtev bez pouzdanog odgovora: UNKNOWN, bez nove create pri GET/replay; sigurno neposlat: NOT_SENT, bez automatskog retry-a | Restart stvarnog servisnog draft adaptera još nije dokazan |
| Faktura | Osnovica 2000.75 + PDV 400.15 = 2400.90 RSD; pre odobrenja 0 novih faktura; posle 1, izdata, ne plaćena/neposlata; dve vezane stavke; isti ID/broj pri replay-u | Stvarni PG17/RLS i API, Auth/native SQL transport su dvojnici |
| ZIP standardne lokalne probe | Dva različita originalna PDF-a sa istim nazivom/ekstrahovanim tekstom i različitim stvarnim bajtovima; izvoz 13 kvalifikovanih kategorija | Nije ceo spis svih modula |
| ZIP strože API probe | Treći manual original; tačni članovi, ID-jevi, broj zapisa i svaki hash iz `closure_expected.json`; 123 beleške preko više stranica | Posebna API proba, ne dodatni sadržaj ručne V2 fixture probe |
| Nezavisnost rubrike | Izostavljen član ili zamena ID-a uz isti zbir moraju pasti | Izvršene negativne samokontrole |
| B/Y i prava | Nema mešanja A sa B/Y; bez finansijskog prava nema odobrenja; nema pravljenja tuđeg testnog nacrta | Ne prenositi mock filtere kao dokaz stvarnog Auth/Storage lanca |
| OFF | Nove rute ne konstruišu DB klijent, ne čitaju katalog, ne zovu adapter; stari izvozi i naplata ostaju | Lokalna regresija; aktivacija OFF |

Tester beleži početak/kraj, trajanje mašinskih koraka naspram svojih radnji,
broj prepisivanja, greške i potreban ručni pregled. Ova polja ostaju prazna dok
čovek stvarno ne izvede probu. Nema izmišljene stručne ocene ili uštede vremena.

Četiri tehnička izlaza kroz jedan pravi servisni lanac nisu potvrđena. Za ukupan
prihvat moraju se zasebno zatvoriti potpun obuhvat spisa, pravi servisni lanac,
odobreni Gmail draft/readback i lični stručni prihvat. Ova rubrika ih ne odobrava.
