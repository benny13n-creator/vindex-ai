# #10 — lokalna dopuna: jedan testni vlasnik i Gmail draft adapter

Rad počinje sa 29732d1627bd8db1ab6e3a8e78bbb939f96b0b23 / tree 7a55da17cb2082305cea533073ff4b94c4cd566c. Nema produkcionih promena, push-a, udaljenog CI-ja, modelskih ili Gmail poziva. Prethodni PASS dokazi ostaju na svojim izvorima.

## Korak 1 — serverski opseg

VINDEX_MATTER_OUTPUTS_TEST_USER_ID je jedan kanonski UUID, uz postojeći VINDEX_MATTER_OUTPUTS_ENABLED=1. Nema wildcard-a, liste, email/admin fallback-a ili LAB izuzetka. Nedostajuća/neispravna vrednost zatvara #10. Kontekst za druge korisnike vraća enabled=false; upis/preuzimanje 404 pre konstrukcije DB klijenta. Postojeće vlasništvo predmeta i kancelarijska/finansijska prava se dodatno proveravaju. Pravo se ponovo proverava i tokom predaje fajla/izvoza.

Početni real-ASGI/sintetički Auth/DB/Storage RED: 11 FAIL. Prva korekcija: 62 PASS / 2 FAIL; preostali EML GET poziv nije prosledio aktora novoj kapiji. Uska korekcija tog poziva daje 64 PASS / 0 SKIP/XFAIL, 18 postojećih upozorenja. Nula neočekivanih izlaznih poziva. Sačuvani CANARY-RED, CANARY-GREEN i CANARY-GREEN2 logovi/XML/network su u sestrinskom output10-evidence/pillow-exposure-20261222.

Komanda: kvalifikovani Python3.11.15, postojeći offline targeted.py launcher, tests/test_output10_canary.py, test_output10_word.py, test_output10_eml.py, test_output10_invoice.py, test_output10_draft_adapter.py. Ovo nije stvarni Auth/RLS/Gmail dokaz.

Povezana kompatibilnost: običan invoice zahtev bez output10 odobrenja ostaje na starom writer-u i kada je novi režim uključen za testnog vlasnika. Ranije je globalni flag preusmeravao sve takve zahteve. Postojeće eksplicitno odobrenje i finansijska prava nisu ublaženi. LAB launcher-i dobijaju tačno svog sintetičkog korisnika, bez zaobilaženja nove kapije.

Stvarni Benjaminov auth UUID nije tražen u produkcionim redovima niti upisan u repo. Operator će ga uneti direktno u privatnu konfiguraciju po odobrenju; do tada produkcija ostaje nepromenjena i novi režim zatvoren.

## Korak 2 — pravi HTTP adapter i trajni ishod

shared/matter_gmail_transport.py je novi stvarni HTTPX klijent: samo zvanični HTTPS token refresh, OpenID userinfo i Gmail drafts create/raw-read endpoint-i, bez proxy env-a, redirect-a, automatskog retry-a, send/list/history/message operacija ili endpointa iz zahteva. Obnovljeni scope mora biti tačno gmail.compose + openid + email; širi ili read-only scope se odbija. Google vraćen subject/email/verified moraju odgovarati zasebnom grantu i aktoru. Postojeći CONNECT_ONLY runtime/repository/scopes nisu menjani, a njihov credential payload se ovde odbija.

Grant je serverski privatni JSON sa jednim owner_id/grant_id, Google email/sub, revizijom, istekom i purpose-bound TokenCipher omotačem. Koriste se postojeće privatne key/client reference; nema novog provajdera ili servisa. Raw tokeni ne idu u browser, log ili audit. Potrošač granta nije OAuth onboarding: postojeći Vindex CONNECT_ONLY callback ne može da izda compose grant. Legitimno izdavanje/provisioning tog granta i lična Google saglasnost još nisu izvršeni niti se zamenjuju Playground-om, ručnom razmenom koda ili tokenom drugog konektora. Ako odobrenog odgovarajućeg granta nema, aktivacija ostaje blokirana dok se ne obezbedi podržan issuer tok.

shared/matter_gmail_drafts.py koristi isključivo kanonski append-only audit: attempt → created (poznat provider ID) → result posle tačnog MIME readback-a. SQL177 dodaje uski unique indeks i backend-only readiness RPC. Stari SQL174–176 nisu prepravljani. Izgubljen create odgovor bez ID-ja ostaje UNKNOWN bez novog create-a. Poznat ID uz nedostupan readback dozvoljava samo izričit read. Izgubljena potvrda internog upisa razrešava se tačnim DB čitanjem. Proveravaju se predmet/kancelarija, izvor i grant i na poslednjoj granici odgovora. Nepotvrđen ili izmenjen MIME nije uspeh; dodatni Bcc/Cc/HTML, dupli To, tuđi From i promenjen Message-ID se odbijaju.

V2 koristi postojeću sačuvanu EML poruku kao eksplicitno potvrđen pregled primaoca/tela/identičnog DOCX-a, a poseban taster poziva Gmail rutu. EML preuzimanje samo ne pravi Gmail nacrt. UI prikazuje potvrđen ishod, UNKNOWN ili read-only proveru poznatog ID-ja. Keš v192→v193. Desktop i mobile pregledani; uočen odsečen preview sačuvan pre uskog pre-wrap/overflow-wrap fix-a. Tri browser scenarija PASS (confirmed, unknown, pending→read), refresh, dvostruki klik, B i nula spoljnih zahteva. Auth/DB/Storage/Gmail protokol su dvojnici; LIVE_GMAIL_NOT_RUN.

Početna Gmail ruta RED (404 umesto credential-gated 503) sačuvana je kao GMAIL-ENTRY-RED. Prošireni ciljani skup: 163 PASS na Python3.11.15/Pillow13.0.0, 0 SKIP/XFAIL, 18 upozorenja. Dodatni Python3.13.12 skup takođe ima 163 PASS, ali tamo je Pillow12.3.0 i druge verzije biblioteka: to nije kvalifikacija deklarisanog 3.13 pinned runtime-a ili CVE sanacije. Novi LAB HTTP bridge/verdict skup 53 PASS; servisni posao sada zahteva novi transport + tri stvarna audit zapisa + replay posle restart-a API-ja, ne stari test adapter. To su lokalni unit/predicate dokazi; dva nova puna GoTrue/PostgREST servisna ciklusa još NOT_RUN.

## Korak 3 — finansijska kompatibilnost i proposal šema

Sačuvani real-PG RED-ovi: Y positive je bio izvan novog canary-ja; zatim običan invoice put nije bio podržan testnim IN/LIKE transportom; sledeći pokušaj je dokazao 42703 u kanonskoj šemi bez is_proforma/datum_dospeca. Y i reader pozitivna/finansijska negativna očekivanja ostaju ista, uz odvojenu poznatu LAB canary konfiguraciju po aplikacionom procesu. Dodata su samo dva nedostajuća parametrizovana operatora u testni SQL transport, ne poslovni račun.

SQL178 je lokalni aditivni predlog: dve nullable kolone postojećeg invoice API-ja, bez default-a/backfill-a/izmišljanja proforme ili datuma. Nepoznat tip, generated/identity, NOT NULL ili default odbijaju se pre sledećeg DDL-a; ne popravljaju se nepoznati produkcioni objekti. Postojeće istorijske vrednosti ostaju iste, nova nepoznata polja su NULL. Exporter eksplicitno uključuje is_proforma uz već podržan datum_dospeca; nova polja nisu tiho odbačena niti je menjana klasifikacija spisa.

Nativni finansijski tok konačno ima svih 14 PASS faza: starih 12, plus OFF safe-stop sa istim sačuvanim izdatim zapisom i običan writer na drugom sintetičkom predmetu/aktoru. Nezavisan PG potvrđuje 1200.50 RSD/nacrt i vezu stare obične stavke; #10 slučaj zadržava svoj ID/broj/2400.90 RSD. To nije produkcijski niti GoTrue/PostgREST dokaz.

SQL177/178: 15 stvarnih PG17 provera PASS, dve nezavisne sesije/jedan claim, reopening/replay, role/RLS/admission, nedostajući/promenjen indeks, pogrešan tip/default i očuvanje istorije. Pun kanonski schema rehearsal i 20/20 metadata postuslova PASS. Prvi rehearsal sa novom is_proforma kolonom bio je opravdano fail-closed dok eksplicitni exporter policy nije dopunjen. Svi PG/API/privatni runtime resursi očišćeni. Dokazi su u output10-evidence/gmail-adapter-20261222; prethodni FAIL-ovi i snimci nisu brisani.

Sveža javna GATE A provera 22.12.2026. u 21:21 UTC: BLOCKED_UPSTREAM_FIXED_RELEASE_UNAVAILABLE, 13.1.0 još nema distribuciju. Nema promene pina/skenera/izuzetka. Ovo ostaje tehnička prepreka izdanju, zajedno sa novim obaveznim CI-jem, stvarnim grantom/Gmail probom i operatorovim produkcionim preflight-om. Dalji završni paket referencira poslednji kvalifikovani programski SHA i odvojeni dokumentacioni checkpoint.

## Korak 4 — puna regresija je otvorila dodatnu granicu

Na čistom 74f626916fa406a313d9f3f5e0f0a8d14c43461b / tree 0a381b34407ce5651a26b40022616ce4f8fb741f izvršena su sva 772 čvora: 768 PASS, 4 FAIL, 0 SKIP/XFAIL. Whole-case oracle je izvršen. Tri pada su postojeći testovi koji nisu posebno primili sintetičkog Y aktora u novi canary: pozitivan Y izvoz i dalje mora proći, a stvarni tuđi predmet mora dobiti 404 i kada je aktor primljen u režim. Testovi sada izričito biraju po jednog sintetičkog canary aktora pre tih proba. Nema prihvatanja tuđeg ZIP-a ili ublažavanja očekivanja. Ciljana ponovna provera daje 49 PASS / 1 FAIL.

Preostali FAIL je neizmenjeni obavezni tests/output10_invoice_boundary_probe.py::test_invoice_lost_insert_ack_requires_atomic_recovery. Običan zahtev bez output10 mora ostati na postojećem writer-u. Pri simuliranom gubitku potvrde odmah nakon INSERT-a on ostavlja 1 fakturu / 0 povezanih stavki. To je dokaz sa ASGI/DB dvojnikom, ne produkcioni incident ili dokaz da je stvarni PG pretrpeo taj prekid. Raniji globalni output10 dispatch zaustavljao je ovu probu pre INSERT-a i vraćao 0/0: raniji zeleni ishod nije dokaz oporavka obične rute. Ne menjamo test, ne uklanjamo ga iz check.py i ne proglašavamo običan writer bezbednim na osnovu njegovog normalnog 1200.50 RSD prolaza.

Sanacija celog običnog writer-a zahteva zasebno pregledanu transakcionu/oporavnu deltu kanonskog writer-a i dokaz nepoznatog ishoda; adapter za Gmail nije razlog za preusmeravanje običnih faktura u #10 odobrenje ili skrivenu promenu finansijskog ugovora. Ta granica je sada eksplicitna blokada release paketa. Novi Gmail i jedno-korisničke kapije imaju svoje pozitivne/negativne lokalne dokaze, ali puna GATE1 ostaje FAIL dok obavezni finansijski čvor ne prođe bez promene kriterijuma. Prethodni FAIL manifest, sačuvani observed 1/0 i originalni assertion ostaju netaknuti.

## Završni zamrznuti dokaz

Program e0d630c9b0040808aa097f1a331516be00428aab / tree d046bd7d0a9f31e8bbb20d1a4ae10200c534fa89, čisto radno stablo pre i posle svake probe. Ponovljena puna kapija: 771 PASS / 1 isti FAIL, 0 SKIP/XFAIL, 25 upozorenja, exit 1. Manifest full-gate1/d89ca25648b64833890944f13edac7c7/manifest.json. Whole-case čvor je stvarno izvršen i prošao; ukupni GATE1 nije PASS. Statičko poređenje izvornog ordinary invoice segmenta sa main-om 139d5e22 daje tačnu jednakost (privatni FROZEN_EVIDENCE_SUMMARY.json); nije izvršenje main-a ili tvrdnja o produkcionom incidentu.

Na istom čistom programu: tri nova Chromium scenarija PASS (browser-confirmed-bb6d0416dd, browser-unknown-d9b68e5cc5, browser-readback-d7ee1c7d41); native SQL177/178 15 PASS (frozen-pg177178/adbf6a5163b140298232c306c8f6de29); pun kanonski katalog i 20 postuslova PASS (frozen-schema178/df74508ade7e4c128c67ab6d796bb33c); finansijskih 14 faza PASS (frozen-finance/1f183cb86d694fa198439f767251c728). Svi manifesti potvrđuju isti SHA/tree, nepromenjen source i cleanup. SQL177/178 finalni raw Git bajtovi su baš oni iz novog manifesta, sa očuvanim prethodnim 174–176 hash-evima. Browser/Auth/DB/Storage/Google dvojnici i PG/Auth/SQL-transport granice ostaju izričite. Pinned 3.13, Docker i puna GoTrue/PostgREST kvalifikacija novog koda NOT_RUN.

Ponovljive komande iz korena repo-a, uz već postojeće lokalne biblioteke/PG17 i tokenizer cache (bez instaliranja ili usvajanja postojeće baze):

```text
python -m scripts.output10_lab.check --output <sopstveni-evidence-van-source> --tokenizer-cache <postojeci-odobreni-cache>
python -m scripts.output10_lab.gmail_claim --output <sopstveni-evidence-van-source>
python -m scripts.output10_lab.service_schema_pg --output <sopstveni-evidence-van-source>
python -m scripts.output10_lab.invoice --output <sopstveni-evidence-van-source>
```

Prva komanda je sada očekivano FAIL na neizmenjenom financial assertion-u; to nije prihvaćen neuspeh. Privatni frozen_check.py potvrđuje čist tačan source pre nje. Browser matrix komanda je python ../output10-evidence/gmail-adapter-20261222/browser_matrix.py uz postojeći Playwright/Chromium; koristi samo lokalni fixture i sopstveni TEMP/TMP. Stvarni Ubuntu servisni workflow je pripremljen, nije pokrenut. Jedini ažurirani [release paket](NIGHT01_OUTPUT10_RELEASE_PACKAGE.md) i privatni PRODUCTION-APPROVAL-PACKAGE.json imaju NO_GO, ne traže produkcionu promenu dok kapije nisu zatvorene. Nema push-a, CI-ja, produkcionog SQL-a/config-a, stvarnih Gmail/model/send poziva, aktivacije ili dodatnog troška.

Fokusirani statički pregled: postojeći Bandit1.9.4/Python3.13.12 izvršen nad shared/matter_gmail_transport.py, shared/matter_gmail_drafts.py i routers/drafting.py, sve severity vrednosti, JSON izlaz. Exit1: jedan LOW/MEDIUM-confidence B105 na javnoj konstanti zvaničnog OAuth token URL-a (linija29); to nije kredencijal. Grešaka/skipped testova/nosec nema, HIGH/MEDIUM severity nalaza0. Nalaz je sačuvan i pregledan, bez rename-a, ignore-a, izuzetka ili promene skenera/threshold-a. To nije puni SAST ili CI PASS. Dokaz BANDIT-GMAIL.json/log; budući obavezni skeneri ostaju nepromenjeni. Završni desktop/mobile snimci sa zamrznutog programa pregledani su u ovoj sesiji.
