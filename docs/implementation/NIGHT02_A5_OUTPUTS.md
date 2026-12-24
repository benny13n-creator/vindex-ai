# A5 — četiri izlaza i njihove granice

App/SQL/frontend/OAuth/ZIP oracle su identični a78de2a7 (dokaz50 fajlova i
git diff od a78). Jedina dopuna testnog gate-a je imenovanje tri bootstrap guard
testa, bez promene ranijih očekivanja. Prethodni pojedinačni scoped LAB dokazi:

| Izlaz | Dokaz / granica |
| --- | --- |
| DOCX | izabrana sačuvana rev2, memorandum/napomena i OOXML oracle u test_output10_word; nije novi ljudski vizuelni prihvat. |
| Gmail draft | create/read testni adapter i MIME sa istim bajtovima; timeout/unknown/replay/revocation testovi, nula send poziva. |
| Faktura | preview bez upisa, izričita potvrda, native PG40/40 + SQL/audit/PDF/report/replay; postojeća ROUNDING_POLICY_PENDING. |
| Potpuni deklarisani spis |62 početne kategorije (61reader+legacy guard),6 dodatnih parent/entity putanja,73JSON kategorije/95identiteta/4originala u whole-case nezavisnom oracle-u. Neprazni legacy bez originala fail-closed. |

Pojedinačna klasifikacija svih62 je u NIGHT01_OUTPUT10_SCOPE_REVIEW.md i postojećem
scope/whole_inventory oracle-u. Nijedna kategorija se ne uklanja; iste bezbedne
projekcije, paginacija, SHA/bajtovi/verzije, prekid prenosa i prava. Novo nepokriveno
relevantno polje/tip obara gate. Izvorni PDF bajtovi nisu zamenjeni OCR-om.

To su PASS_LOCAL po imenovanom testnom obimu; novi povezani puni servisni tok
četiri izlaza na ovom kandidatu NOT_RUN. Ne predstavljati zbir testova kao taj tok.

Google [scope dokumentacija](https://developers.google.com/workspace/gmail/api/auth/scopes)
potvrđuje da gmail.compose omogućava i slanje. Vindexov create/read allowlist nije
uža Google OAuth dozvola. Stvarni sintetički nalog/grant nisu odobreni: REAL_GMAIL
NOT_RUN. Jednokratna buduća proba je postojeći output10-release/GMAIL_CONTROLLED_TEST.md:
jedan eksplicitno odobren korisnik, consent/state/PKCE, isti rev2DOCX hash, jedan
draft ID i nezavisni readback; unknown se prvo usaglašava, nikad slepi drugi create.
Nema otvaranja granta, čitanja stvarne pošte ili slanja ovim zadatkom.
