# #10 — jedan paket za odobrenje puštanja u rad

Paket: **OUTPUT10-ACTIVATION-REVIEW-20261222**, stanje 22.12.2026.
**Odluka: NO_GO za produkcionu promenu i aktivaciju.** Ovo je popunjen pregled
poznatih promena, redosleda, dokaza i prekida. Nije nalog za njihovo izvršenje,
niti odobrenje budućeg nepoznatog SHA-a. U ovoj pripremi nema produkcionih DB
upita, SQL-a, konfiguracionih izmena, push-a, CI-ja, merge-a ili deploy-a.

Željeni ishod je sva četiri izlaza iz istog predmeta: DOCX na memorandumu,
**pravi Gmail nacrt** sa identičnim prilogom bez slanja, eksplicitno odobrena
faktura i potpuni deklarisani spis sa originalima. EML ostaje koristan lokalni
izlaz, ali ne zatvara Gmail zahtev. CODE_OFF objava koda sama ne daje taj ishod.

## 1. Zaključani ulaz i stanje servisa

| Stavka | Provereno stanje | Granica |
|---|---|---|
| Lokalni programski ulaz | `52fe43f994b38312e333d44bb2b3cd22a29f6de6`, tree `542dc49ee62cbecef06294a9683ddb7a09e6d558` | Poslednji PNG-only fix; ovaj paket dodaje samo dokumentaciju/upite. Završni release SHA još ne postoji. |
| [PR #135](https://github.com/benny13n-creator/vindex-ai/pull/135) | Draft, head `b7ff772253c79ec0154f2c73c82111605404b1fc` | Nije lokalni novi program; nije spojen. |
| main / sadašnji LIVE | `139d5e22003c68c4dc7c7c23b29dc5b20ec605d0` | Novi #10 nije LIVE. |
| Istorijski CI merge | `c7e2627df99b8146ae74e3984becea57c2e52d70`, tree `2a0d49ba50018d516578e81d7b07d7c4a35584fc` | Roditelji main/head iz ovog reda; 11/12, dependency FAIL. |
| Render | Postojeći vindex-ai, My Workspace, Starter, jedna instanca, Docker, main, auto-deploy OFF, previews OFF | Potvrđeno servisnim metapodacima; bez promene plana, regiona ili start komande. |
| Supabase inventar | Postojeći VindexAI, eu-west-1, PostgreSQL 17.6.1.104, ACTIVE_HEALTHY | Ime projekta **ne dokazuje** da Render runtime koristi baš njega. Ta veza ostaje UNKNOWN. |
| Zaštita main-a | API ne prijavljuje branch protection/ruleset | Ne ukida ručnu obaveznu kapiju svih 12 poslova i pregled. |

Privatni ciljni ID-jevi, deployment identitet i mesta za potvrde su u jednom
sestrinskom `output10-evidence/PRODUCTION-APPROVAL-PACKAGE.json`. Nisu tajne,
ali se ne objavljuju uz javni dokaz. Efektivne vrednosti env promenljivih,
tokene, DSN i podatke korisnika nismo čitali. Names-only Render inventar ne
obuhvata vrednosti niti dokazuje stanje povezanih env grupa.

## 2. Šta još sprečava stvarno uključivanje

| Blokada | Konkretan potreban rezultat | Vlasnik / preostali dokaz |
|---|---|---|
| **Pillow / dependency audit** | Zvaničan stabilan paket sa stvarnom zakrpom, kompatibilnim wheel-ovima i nepromenjenim audit pravilima; novi runtime/regresije | Codex, nakon dostupnosti upstream rešenja. Poslednja provera: 13.1.0 unreleased/nema distribucije. 13.0.0 nije saniran PNG fix-om. |
| **Pravi Gmail writer nedostaje** | Implementiran i pregledan create/read adapter, trajno razrešenje nepoznatog ishoda, tačan odobreni nalog, OAuth dozvola i readback istog priloga | Codex implementacija + Benjamin lična Google saglasnost. Postojeći adapter je isključivo LAB i u produkciji vraća 404. Nije problem koji rešava samo env flag. |
| **Nema ograničenja aktivacije na jedan nalog** | Dokazano serversko ograničenje odobrenog korisnika/kancelarije ili izričita odluka za globalni opseg uz novu kvalifikaciju | Codex + Benjamin. Trenutni jedini flag je globalan za sve inače ovlašćene korisnike; founder-only canary nije implementiran. |
| **Produkcijska šema / binding UNKNOWN** | Operator potvrđuje da postojeći Render runtime koristi tačno odobreni projekat, pa izvršava samo priloženi metadata preflight; poređenje sa kvalifikovanim LAB katalogom | Ovlašćeni operator, predložen Benjamin Nađ. Bez DSN-a/ključa u chatu. Nema produkcionog SQL odobrenja u ovoj etapi. |
| **Legacy finansijski upisi / rollback** | Na kopiji odgovarajuće šeme dokazati stare invoice i billing writer-e sa SQL174 i starim/novim kodom; potvrditi drain i bezbedan oporavak | Codex/LAB + operator. SQL174 utiče i na obične upise dok je novi UI OFF. |
| **Restore i Storage zaštita UNKNOWN** | Postojeći upotrebljiv DB restore point, odobren operator i zasebna zaštita originalnih Storage objekata; proverena kompatibilnost prethodnog koda | Operator. DB backup sam ne sadrži bajtove Storage objekata. Bez novog plaćenog PITR-a ili pretpostavke da je restore moguć. |
| **Nulta dodatna potrošnja nije potvrđena za aktivaciju** | Potvrđeni postojeći limiti/billing cap i slobodan DB/Storage/egress prostor; Google verification izuzetak ili besplatna dozvoljena putanja | Benjamin/operator, privatna potvrda konzole bez tajni. Bez takve potvrde nema uključivanja niti plaćene verifikacije. |
| **Stvarno spreman sintetički predmet** | Postojeći dozvoljeni nacrt odgovarajućeg tipa/revizije, memorandum, originali, fizičko lice-klijent, kancelarijske/finansijske uloge i potvrđeni podaci izdavaoca | Benjamin kao vlasnik podataka + operator. U ovom nalogu nisu čitani poslovni redovi. Nema LLM poziva za stvaranje uslova. |
| **Novi konačni kandidat / CI / pregled** | Zamrznut HEAD/tree, 12/12 na stvarnom PR merge checkout-u, dva nova servisna ciklusa i pregled uske delte/bezbednosnih granica | Codex za tehnički deo, vlasnik za poslovni/stručni prihvat. Stari 11/12 nije prihvat novog dependency-ja ili adaptera. |

Prva bezbedna izvršna celina pre produkcije je lokalna implementacija preostalih
Gmail/scope kontrola i kvalifikacija objavljene Pillow zakrpe kada bude dostupna.
Ovaj paket ih opisuje kao nedostajuće; ne tvrdi da su već implementirane.
Nije potrebno razvijati novi sprint ili ponovo pisati postojeća tri izlaza.

### Granice prava i izlaza koje treba odobriti

- DOCX put podržava sačuvani `odgovor_klijentu` u pending/approved stanju sa
  važećom N06 istorijom. Nije opšti novi court-draft writer.
- Vlasništvo predmeta i kancelarija se proveravaju. Word proverava članstvo sa
  statusom `ACTIVE`; faktura prihvata active/aktivan i admin/partner. Stvarne
  dozvoljene uloge/statusi moraju odgovarati ugovoru, bez prepravljanja RBAC-a.
- Faktura trenutno podržava fizičko lice i RSD sa izričitim poreskim osnovom,
  stopom, datumima i podacima izdavaoca. Nema izmišljanja tarife, zakonske
  valjanosti, automatskog izdavanja, slanja, SEF-a ili statusa paid.
- `gmail.compose` je najmanji predloženi Google write scope za draft operacije,
  ali **omogućava i slanje**. No-send je kontrola Vindex adaptera, ne OAuth
  obećanje. Prethodni CONNECT_ONLY/gmail.readonly ne daje ovo pravo.
  Nova saglasnost, ako bude potrebna, jeste drugi konkretan obim.
- Predloženi budući adapter dopušta samo draft create i read po poznatom ID-ju:
  `POST /gmail/v1/users/me/drafts` i
  `GET /gmail/v1/users/me/drafts/{id}?format=raw` na Google API-ju.
  Nema send, mailbox poll/list, history, obrade stvarnih spisa ili slepog retry-a.
  Claim/UNKNOWN/readback protokol mora biti stvarno implementiran pre prihvata.
- Restricted-scope verifikacija ili security assessment mogu zahtevati trošak.
  Ispunjavanje besplatnog izuzetka nije potvrđeno; posedovanje ključa nije
  dozvola. Ne kupujemo verifikaciju niti uključujemo javnu produkcionu Gmail
  upotrebu pretpostavkom da je besplatna.

## 3. Tačan poznati produkcioni paket — još nije odobren za primenu

### SQL, strogo redom, samo utvrđen nedostajući nastavak

Izvor bajtova je Git blob sa navedenog ulaznog HEAD-a. Ne koristiti PowerShell
Out-File/UTF-16 niti radnu kopiju sa neproverenim CRLF-om. Tačan mašinski manifest,
Git blobovi i prosrc MD5 otisci po potvrđenom prefiksu:
[sql-manifest.json](output10-release/sql-manifest.json).

| Red | Putanja | Bajtovi | SHA-256 |
|---|---|---:|---|
| 174 | `migrations/174_matter_invoice_atomic.sql` | 14258 | `0ea273d504b0f52c17e116b57bb7133f4cda617fd9ab9dc05ad8557e0fd277ed` |
| 175 | `migrations/175_output10_test_draft_claim.sql` | 1733 | `0269f4d1789e84c508a7c39219b07b113875bc3e0af8596408208b8a66c62ea7` |
| 176 | `migrations/176_output10_case_relation_closure.sql` | 7532 | `e7fdd5fb693e459bc0d0837ef21730925ce3dac864df1484525789312d31e74b` |

- Svaki fajl ima svoj BEGIN/COMMIT, lock_timeout 5 s i statement_timeout 60 s.
  174–176 nisu jedna atomska transakcija. Posle svakog treba potvrditi katalog.
- 174 dodaje tri output10 kolone fakturama, CHECK, jedinstvene indekse, atomski
  RPC i dva trigger-a. **Trigger fakture zahteva service_role za sve INSERT-e**;
  trigger stavki traži service_role za promenu faktura_id/obracunato. To nije
  izolovana promena samo novih #10 redova. Ne menjamo identitete/rute da zaobiđemo kontrolu.
- 175 čuva jedinstvenost test draft attempt/result audita i uvodi prvi katalog.
  Taj indeks nije pravi Gmail writer. 175 se ne preskače: 176 zahteva baš njegov
  prosrc `ad8fdab18c806dcd642bf4ca50955439`, owner/config/effective ACL.
- 176 proširuje katalog kroz parent/entity veze i uvodi dve uske metadata
  funkcije. Četiri backend RPC-a su invoker/service_role; dve trigger funkcije
  pregledaju se odvojeno, ne predstavljaju se kao da imaju isti eksplicitni ACL.
- Nema kreiranja novih login uloga, RLS bypass-a, promene globalnog RBAC-a,
  brisanja/backfill-a, production seed-a ili ponavljanja migracija 1–173.
- Sadašnje stanje tih objekata u produkciji je **UNKNOWN**. Ako već postoje,
  ne izvršavati ponovo: utvrditi tačan potvrđeni prefiks. Nepoznat/izmenjen
  objekat ili predecessor znači STOP i novi pregled minimalne delte.
- Gmail/scope dopuna može promeniti potreban release paket. Nije dozvoljena
  automatska saglasnost za dodatni SQL, nove tajne ili budući nepoznati kod.

### Ograničena proverna čitanja

Predlog za posebno odobreni operator execution:
[metadata_preflight.sql](output10-release/metadata_preflight.sql), zatim
[postconditions.sql](output10-release/postconditions.sql).

Oba su READ ONLY, 5 s lock / 60 s statement limit. Prvi popisuje samo relevantne
relacije/kolone/vlasnike/RLS/grantove/policy otiske, preduslovni indeks 104, šest
funkcija i triggere. Detektuje dodatni tip relacije sa vezom na predmet koji
nije u inventaru. Ne čita sadržaj, env, Storage redove, tokene ili poslovne
podatke. Rezultat se čuva privatno; nema proširivanja upita na celu bazu.

Postconditions je minimalna strukturna kapija, ne samostalni dokaz jednakosti
šeme: svih 16 ok vrednosti mora biti true, a puni katalog/izvorni MD5, ACL
(grantee/grantor/grantoption), owner/config, indeksi/constraint/trigger otisci
moraju odgovarati odobrenom LAB profilu i prefiksu iz manifesta. Ne postoji
već izmeren produkcioni expected fingerprint koji bismo mogli proglasiti PASS.

Lokalno su oba upita izvršena na novom sopstvenom praznom PG17.9 klasteru:
sintaksa PASS, svih 16 postuslova false kako se i očekuje bez šeme; cleanup
PASS, 0 produkcionih upita i 0 aplikacionih migracija. Prvi sandbox start FAIL
je sačuvan. Ovo nije dokaz produkcione kompatibilnosti, niti nova S13/GATE2 proba.

### Konfiguracija, resursi i tačno gde se staje

| Predlog | Vrednost / granica |
|---|---|
| Novi release kod | Jedan budući pregledani merge SHA na postojećem Render servisu; sada UNFROZEN. Main i runtime moraju imati isti SHA. |
| Jedini sada poznati novi feature flag | `VINDEX_MATTER_OUTPUTS_ENABLED=1`, tek posle svih kapija i odluke o opsegu; povratna vrednost `0`. Efektivno sadašnje stanje mora privatno potvrditi operator. |
| Ostali flagovi | Ne menjati Beni/Office, mailbox/poll, S02/S03, voice/avatar ili autonomiju. Uključivanje #10 nije njihovo uključivanje. |
| Tajne | Postojeće reference SUPABASE_URL / SERVICE_KEY / FIELD_ENCRYPTION_KEY ostaju. Nema čitanja ili promene njihovih vrednosti. Za neimplementirani pravi Gmail adapter tačan novi privatni config ugovor još ne postoji; ne izmišljamo nazive ili opseg pristupa. |
| Test režim | R13_OUTPUT10_ACCEPTANCE i LAB adapter nikad u produkciju; SUPABASE_URL nikad ne preusmeravati na LAB. |
| Kapacitet | Isti Starter/1 instanca/region/Docker start; bez novog workera, queue-a, database plana, diska ili plaćenog provajdera. |
| Održavanje | Privremeno existing Render maintenance mode sa podrazumevanom stranicom, ako operator odobri. Blokira javni saobraćaj, ali **ne** private/inflight/background upise. Potreban dokazan drain svih finansijskih writer-a. |
| Čuvanje env promene | Ako kasnije bude odobreno, eksplicitno `deploy:false, replace:false`; ne koristiti podrazumevani deploy=true i ne prepisati celu env listu. Zatim tačno jedan nameran deploy odobrenog SHA. |
| Limiti | Postojeći: DOCX 2 MiB, EML 4 MiB; izvoz 200 redova/kategorija, batch 50, original 25 MiB, zbir originala 64 MiB, metadata 2 MiB, ZIP 72 MiB. Nema podizanja limita radi probe. |

## 4. Redosled izvršenja posle nove konkretne saglasnosti

1. **Pre produkcije:** zatvoriti blokade iz odeljka 2 i zamrznuti finalni
   HEAD/base/merge/tree, dependency manifest i pregledanu deltu. Promena bilo
   kog materijalnog dela vraća paket na pregled. Ovo izdanje nije spremno za
   odobrenje generičkim „uključi sve“.
2. **Kvalifikacija:** GATE1 kompletan oracle + PNG/OCR/pogođene regresije na novom
   runtime-u; 12 PG catalog/ACL i 12 finansijskih faza. Dva nova čista stvarna
   GoTrue/PostgREST/PG17/RLS/Storage/API/V2 ciklusa, c1 cleanup pre c2.
   Gmail dvojnik ima deklarisanu granicu; pravi adapter posebno jedan sintetički
   create/read i identičan decoded attachment, 0 send.
3. **CI i pregled:** svih 12 poslova iz sledećeg odeljka na istom stvarnom GitHub
   PR merge ref-u i potvrđenim roditeljima/tree-u. Nije dovoljan head-only,
   event hint, stari SHA ili SKIPPED. Pročitati informativne security nalaze i
   timeout granice; bez novih izuzetaka i produžavanja starih odobrenja.
4. **Operativni preflight:** potvrditi private runtime→project binding,
   efektivni OFF, quota/hard cost cap, operatora, backup i rollback. Izvršiti
   odobreni metadata preflight; uporediti sa LAB profilom. Ako nije tačno poznat
   prefiks/owner/ACL/predecessor ili ima nepokrivene kategorije, STOP.
5. **Zaustaviti nove upise i isprazniti in-flight rad:** održavanje samo po sebi
   nije drain. Ne uključivati flag na starom kodu. Ako ne možemo dokazati
   zaustavljanje svih starih invoice writer-a, ne primenjivati SQL174.
6. **SQL:** operator primenjuje samo odobreni nedostajući nastavak 174→175→176,
   svaki raw blob/hash proverava pre izvršenja, metadata readback posle svakog.
   Izgubljen odgovor se prvo razrešava kataloškim čitanjem iz nove sesije:
   potvrđen prethodni prefiks→nastaviti odgovarajući sledeći korak;
   potvrđen commit→ne ponavljati; nepoznat/mešovit otisak→STOP. Bez slepog
   pokretanja celog paketa ili pokušaja popravke kroz generički db push.
7. **Merge/deploy:** ponovo potvrditi head/base/tree i odobrene provere,
   regularan merge, post-merge obavezni CI i jednak integrisani tree. U
   održavanju sačuvati samo tačno odobrenu konfiguracionu deltu bez deploy-a,
   pa jedan manual deploy tačnog main SHA. Ne menjati auto-deploy/previews.
   Ako platforma već izvršava odobreni deploy, sačekati taj, bez duplog trigger-a.
8. **Read-only smoke pre otvaranja:** Render live + isti SHA, /health,
   /api/version, /app i V2/cache, bez novih 5xx. Render TCP live nije
   funkcionalni PASS. Potvrditi da sva nepovezana isključena ponašanja ostaju OFF.
9. **Samo odobreni sintetički canary u stvarnom opsegu:** sa redovnom sesijom iz
   istog dozvoljenog predmeta preuzeti izabranu reviziju DOCX-a, potvrditi
   primaoca i napraviti/pročitati jedan Gmail nacrt, pregledati obračun bez
   upisa, zatim izričito odobriti jednu fakturu, osvežiti i bez resetovanja
   proveriti isti ID/broj/iznos; proveriti izveštaj i raspakovani ZIP/originale.
   Koristiti odvojenu već odobrenu sintetičku finansijsku identifikaciju.
   SQL174 pravi **izdata**, ne proforma: troši trajan broj i audit. To zahteva
   izričitu saglasnost za taj tačan efekat; ne koristiti klijentski predmet ili
   stvarni brojni niz kao nevidljiv test. Nema brisanja testa/reupotrebe broja.
   Restart/crash/gubitak odgovora se dokazuje u LAB-u, ne rušenjem produkcije.
10. **Otvaranje korisnicima:** tek posle canary PASS, stručnog/poslovnog prihvata
    i potvrđenog scope-a. Promena na globalni pristup nije automatski deo
    founder canary odobrenja. Nema autonomnog slanja ili obrade pravih spisa
    ovim sintetičkim odobrenjem.

### Obaveznih 12 poslova

Pytest 3.11; pytest 3.13; production image build/import/boot; production full
suite na 3.11 sa 67 OCR; production byte-compile; sast-core; sast-full;
semgrep-core; semgrep-full; secret-scan; dependency-scan; output10-real-services.
Poslednji mora izvršiti oba ciklusa i cleanup na odobrenoj postojećoj grani
`codex/night01-output10-local-20261221` iz istog repozitorijuma. Branch guard
se ne zaobilazi novim imenom. GitHub ruleset odsustvo nije dozvola za merge
bez ovih dokaza.

Istorijski: [11/12 i kompletan pregled](NIGHT01_OUTPUT10_FINAL_REVIEW.md),
[dva stvarna ciklusa](https://github.com/benny13n-creator/vindex-ai/actions/runs/51041075339/job/157589109440),
[neuspešan dependency audit](https://github.com/benny13n-creator/vindex-ai/actions/runs/51041075359/job/157589109814).
Na novom dependency/adapterskom tree-u svi pogođeni dokazi moraju biti obnovljeni.
189/87 istorijskih SKIP i 2 XFAIL nisu target PASS niti dozvola za nova preskakanja.
Dva istorijska api.py Semgrep timeout-a ostaju ograničenje dok nisu posebno
razrešena. Pojedinačna mapa tri ignorisana audit nalaza/aliasa ostaje otvorena.
Python-jose izuzetak važi do 09.01.2027; ne produžava se automatski.

## 5. Prekid i povratak bez gubitka podataka

| Okidač | Bezbedna radnja | Šta ne raditi |
|---|---|---|
| Pre SQL-a nepoznat target/prefix/quota/drain | Ne počinjati; ostaje sadašnji LIVE i OFF | Ne birati bazu po sličnom imenu |
| Greška/timeout SQL-a | Zadržati režim OFF/održavanje, nezavisno utvrditi potvrđeni prefiks i razlog | Ne ponavljati ne-idempotentni 174 naslepo |
| Loš novi deploy pre upotrebe | Zadržati pristup blokiranim; povratak na prethodni artefakt samo uz dokazan schema/code compatibility | Ne zvati staru verziju bezbednom samo jer je ranije bila zdrava |
| Greška posle prve fakture/originala/Gmail nacrta | Safe-stop: flag 0 uz potreban kontrolisan apply/deploy, sprečiti nove zahteve, sačuvati novi kvalifikovani kod i sve trajne zapise, usaglasiti UNKNOWN | Ne brisati fakture, audit, originale ili Gmail nacrt; ne ponavljati create/send |
| Ozbiljan problem integriteta | Operator čuva dokaze i donosi odvojenu odluku o oporavku DB + Storage | Nema automatskog restore-a preko novijih tuđih podataka, DROP/DOWN/RLS-off ili resetovanja baze |

Prethodni zdrav LIVE je postojeći deployment zabeležen privatnim identitetom u
approval manifestu (commit 139d5e22). Njegova dostupnost za rollback i ponašanje
sa SQL174–176 i novim redovima **nisu potvrđeni ovom listom deployment-a**.
Render rollback koda ne vraća šemu, podatke, već napravljen Gmail nacrt ili
OAuth saglasnost. Backup baze ne vraća izgubljene Storage bajtove.
Podrazumevani oporavak je OFF na novom kompatibilnom kodu, ne brisanje novih
garancija i faktura. Recovery deploy, ako zatreba, jeste posebna odobrena
kontingencija, ne drugi rutinski trigger.

## 6. Veza nalaza sa stvarnim kodom

| Nalaz | Izvor koji je pregledan |
|---|---|
| Globalni prekidač i owner/case/office/saved revision granice | [shared/matter_output_docx.py](../../shared/matter_output_docx.py), enabled/require/matter/office/snapshot |
| EML nije Gmail, LAB-only adapter | [shared/matter_output_eml.py](../../shared/matter_output_eml.py) i [shared/matter_draft_adapter.py](../../shared/matter_draft_adapter.py), configure_test_adapter/prepare/public |
| Postojeće rute, bez novog paralelnog writer-a | [routers/drafting.py](../../routers/drafting.py), matter_word_*, matter_eml_*, matter_test_draft_*; [routers/billing.py](../../routers/billing.py) |
| Atomsko izdavanje i globalni trigger uticaj | [SQL174](../../migrations/174_matter_invoice_atomic.sql), matter_invoice_atomic i snapshot/entry guard |
| Obavezni predecessor i effective ACL | [SQL175](../../migrations/175_output10_test_draft_claim.sql) i [SQL176](../../migrations/176_output10_case_relation_closure.sql) |
| Ceo deklarisani ZIP i granice inventara | [NIGHT01_OUTPUT10_SCOPE_REVIEW.md](NIGHT01_OUTPUT10_SCOPE_REVIEW.md), postojeći reader oracle; [završni review](NIGHT01_OUTPUT10_FINAL_REVIEW.md) |
| Tačna grana, stvarni merge checkout, dva ciklusa i cleanup | [.github/workflows/night01-output10.yml](../../.github/workflows/night01-output10.yml) i scripts/output10_lab/services.py |
| PNG hardening ne uklanja globalni CVE | [Pillow/OCR lokalni izveštaj](NIGHT01_OUTPUT10_PILLOW_EXPOSURE.md), [security recovery](NIGHT01_OUTPUT10_SECURITY_RECOVERY.md) |

## 7. Nulti trošak i objedinjena odluka vlasnika

U pripremi: **0 dodatnog troška**; samo postojeći lokalni PostgreSQL za proveru
upita i read-only servisni metapodaci. Nema novih resursa ili poziva provajderu.
Za buduće izdanje: postojeći javni standardni Ubuntu Actions uz ranije potvrđen
$0 dodatni budžet, bez novih artifact/cache upload-a; ponovo potvrditi da uslovi
nisu promenjeni, ne menjati limit. Aktivacija dodaje Storage/egress/DB rad,
zato je postojeća besplatna rezerva/hard cap konkretan preduslov, ne obećanje.
Ako je Google security assessment obavezan i naplativ, full-Gmail paket ostaje
BLOCKED_ZERO_COST_GOOGLE_QUALIFICATION.

Jedna buduća saglasnost treba da navede zajedno:

- konačni HEAD/base/merge/tree i dependency manifest, 12/12 dokaz i pregled;
- privatno potvrđen postojeći service→project binding i operator/restore;
- iste SQL174–176 bajtove/hash-eve i potvrđeni nedostajući prefiks, ili novi
  posebno pregledani manifest ako implementacija promeni potrebu;
- tačan serverski opseg korisnik/kancelarija/predmet i trenutak uključivanja;
- Gmail nalog/scope/private config reference i 0-send/0-cost dokaz;
- jednu tačnu sintetičku probu, dozvoljen trajan broj fakture i pravni/stručni
  prihvat, uz potvrđen Storage/backup/quota;
- održavanje/drain, jednu namernu objavu i gore navedeni safe-stop/recovery.

Polja koja nisu dokazana nisu čekirana niti podrazumevano odobrena.
**Sada: NOT_MERGED / NOT_DEPLOYED / NO_ACTIVATION / NO_NEW_COST.**
LIVE_GMAIL_NOT_RUN, LAWYER_ACCEPTANCE_NOT_RUN i stvarna produkciona kvalifikacija
ostaju zasebne otvorene stavke. Ne proglašavamo puni #10 završenim ovim paketom.

Izvori: [Pillow advisory](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9),
[Google scope-ovi](https://developers.google.com/workspace/gmail/api/auth/scopes),
[Google drafts.create](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.drafts/create),
[Google drafts.get](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.drafts/get),
[Google verification izuzeci](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification),
[Supabase backups](https://supabase.com/docs/guides/platform/backups).
