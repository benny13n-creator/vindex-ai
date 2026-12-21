# Bojan #10 — lokalni ugovor i review paket

Osnovica i Render LIVE su ponovo očitani read-only: `139d5e22003c68c4dc7c7c23b29dc5b20ec605d0`,
tree `11aa3142891ff95bb90ba85a3b22ccc2cf0717d3`, 21.12.2026.
Zaseban worktree `output10-repository`, grana `codex/night01-output10-local-20261221`.
Prethodni #133/#134 i S13 dokazi su istorijski: ne kvalifikuju novi put.
Nema odobrenja za push, PR, udaljeni CI, merge, deploy ili aktivaciju #10.

## 0 — mapa postojećeg puta i nezavisan oracle

| Izlaz | Postojeći klik → ruta → autoritet | Početni ishod / prava / trajnost |
| --- | --- | --- |
| Word | nacrt-predmeta.js docx() → routers/drafting.py staging_docx → staging_memory + sef_podesavanja → _nacrt_to_docx | DELIMIČNO. Owner scoped. V2 automatski snima nesnimljen tekst; nema eksplicitne revizije. Kancelarijsko zaglavlje je u telu, bez logo/memorandum ugovora. DOCX nije trajni artefakt za isti prilog. N07 zaštita ostaje. |
| Gmail | mailbox_security/runtime/readers i mailboxes rute → readonly prijem | NEDOSTAJE writer nacrta. Postojeći gmail.readonly/CONNECT_ONLY nije ovlašćenje za drafts.create. Lokalni EML/testni draft adapter mora biti jasno označen; LIVE_GMAIL_NOT_RUN. Faktura email ruta je slanje i zabranjena je. |
| Obračun/faktura | naplata-predmeta.js → billing.py faktura_create → fakture INSERT pa billing_entries UPDATE; billing_reports CSV/PDF | DELIMIČNO. Owner filter, ali dva commita i kompenzaciono brisanje ne dokazuju atomskost, izgubljen odgovor ili jedinstvenost za iste stavke. S13 PASS dokazuje N5 stavku i CSV, 0 faktura. Nacrt/izdata/plaćena ostaju odvojeni. |
| Spis | data_export.py /api/export/complete → 8 account tabela JSON ZIP; export.py PDF predmeta | NEDOSTAJE case ZIP s originalima. Ne koristiti account ZIP kao ceo spis. B4 reader smart_intake._intake_original_bytes već proverava originalni Storage hash i trenutna prava. |

Postojeći RBAC `shared/rbac.py` ima billing:r/w matricu, ali nema aktivnih pozivalaca
u billing ruteru i firma-membership skup je namerno drugi ugovor (kancelarija.py).
Ne izmišljati ulogu ni davati pravo iz request body-ja. Stvarni owner/delegation
put i čitaoca X treba posebno proveriti; service_role nije korisničko pravo.

Zamrznuti oracle je `tests/fixtures/output10/expected.json`. Izvorni PDF bajtovi i
PNG logo su sačuvani pre aplikacionog izlaza. Dva PDF-a imaju isti izdvojeni tekst,
različite otiske i isti prikazni naziv. Očekivani obračun je ručno deklarisan:
1200.50 + 800.25 = 2000.75; 20% = 400.15; ukupno 2400.90 RSD.
N5 neobračunato nije sinonim neodobrenog: neodobren predlog rada nije unapred
upisan kao odobrena N5 stavka. Odobrenje fakture vezuje tačan pregledani skup.

## Kapije i nepromenljive granice

1. Word: izabrana sačuvana rev2, sopstveni memorandum/logo, OOXML/header/footer,
   napomena/pisma/prelom; zabrana autosave-a i tuđeg scope-a; promena pre predaje
   prekida ili eksplicitno identifikuje tačnu verziju. Vizuelni čitač zaseban dokaz.
2. Gmail: isti već sačuvani DOCX po bajtovima, potvrđen primalac; MIME UTF-8;
   samo draft ugovor, nula sends; unknown nema slepog ponavljanja. EML nije Gmail.
3. Faktura: pregled bez upisa/broja, eksplicitna odluka o tačnoj verziji; postojeći
   canonical writer i decimalni iznos. Concurrent/replay/commit-ack/restart
   proveravaju trajno stanje. Bez SEF/banke/slanja/plaćeno. Nova SQL delta samo LAB.
4. ZIP: jedan predmet, kompletan snapshot, svi obavezni originalni bajtovi,
   bezbedna jedinstvena imena, hash/size/ID, završna prava pre prvog bajta,
   bez javnog URL-a/keša; nedostajući original ili batch nije potpun uspeh.
5. Jedan V2/GoTrue/PostgREST/PG/RLS/Storage tok dvaput od nule. Lokalni Windows
   host nema Docker binarni fajl; ne povezivati slučajnu bazu. PG17 je dostupan.
   Postojeći Ubuntu Actions LAB ostaje kandidat za buduće odobreno izvršavanje.
6. Jedan paket po stvarnim rezultatima. PASS_LOCAL, REAL_SERVICES, stvarni Gmail,
   pravnik, CI, merge, deploy i activation se ne poistovećuju.

Početno stanje: koraci 1–5 NOT_RUN; nije prihvaćen nijedan novi izlaz.
Dokazi komandi idu u sesijski `../output10-evidence`; tajne/runtime odvojeno
u sopstveni `../output10-runtime`. Stari runtime/evidence i WIP nisu dirani.
