# S06 — isti nacrt, instrukcija i proverljiva revizija

## Dopuna: ograničen produkcioni pregled revizija, 7. decembar

Osnivač je odobrio najpre kvalifikaciju poređenja sačuvanih revizija i S07 zaštite izvora na jednom sintetičkom predmetu, bez dodatnog troška, pa nastavak S08. `VINDEX_BENI_DRAFT_REVISIONS_ENABLED=1` sada zahteva i eksplicitan serverski `VINDEX_BENI_DRAFT_REVISIONS_MATTERS`, JSON niz od 1 do 50 kanonskih UUID predmeta. Prazan, odsutan ili neispravan spisak odbija capability i diff; spisak ne daje pravo čitanja. Vlasništvo i aktuelni pristup predmetu ostaju obavezni. Običan read/edit ne zavisi od ovog spiska. Provera se ponavlja na konačnom pročitanom nacrtu pre odgovora.

Ovo nije uključivanje instrukcija, prvog Office nacrta, modela, push-a ili mailbox-a. S07 zadržava zaseban postojeći `VINDEX_BENI_SOURCE_APPROVAL_MATTERS`; za ograničenu probu oba spiska moraju referencirati isti privatno odobren sintetički predmet. Bez potvrđenog testnog izvora/nacrta i obične korisničke sesije aktivacija ostaje NOT_RUN. Nema novog SQL-a ili infrastrukturnog resursa.

Povratak: najpre ugasiti samo capability poređenja (`VINDEX_BENI_DRAFT_REVISIONS_ENABLED=0`) pre povratka na build koji ne poznaje ovaj spisak. S07 zaštita ne isključuje se kao zamena za safe-stop, jer bi stari odobreni snapshot mogao ponovo postati izvršiv. Istorija, nacrti i izvorni dokumenti se ne brišu.

CI prvog kandidata `8c448bc5`: oba S06 ciljna posla SUCCESS, uključujući stvarni servisni tok. S07 native/HTTP/JS provere SUCCESS, ali njegov završni browser launcher odbio je novu izvornu granu zbog zasebnog starog exact-branch guard-a (`47724792594`, job `146320429133`). Sačuvan RED; dozvoljena je samo ista nova grana i u tom launcher-u, uz očuvanu repository proveru i sve assertions. Lokalni stvarni browser tok sa tim branch kontekstom ponovo PASS; to nije zamena za obnovljen Actions rezultat novog HEAD-a.

Odluka osnivača od 6. decembra dozvoljava razvoj i izolovane testove S06/S07 pre aktivacije S05. Nema novih troškova. S05 nije produkciono zatvoren, fizički iPhone prijem ostaje NOT_RUN. Osnovica ovog odvojenog worktree-a je S05 `b02c4c32c7d328aef55c7c77b5449a0ca7392f1f`, nad main `ae28c6577164eb5fbfc9ae421f7a1ece7d2511a2`. Stari S05 rezultati se ne prepisuju.

## Zatečeni ugovor i stvarna praznina

Office prijem preko SQL164 i IntakeWorker čuva dokument, entitete i rezultat za pregled. To nije gotov N06 klijentski odgovor. N06/C/E/K staging writer-i čuvaju nacrt, izvore i istoriju; ručni PATCH tekst nije instrukcijska izmena. `preparation_rules` i `task_continuation` imaju postojeće potvrđene svrhe, ali se njihov BackgroundTasks callback ne predstavlja kao dokazan Office-scoped trajni nastavak. NS007 je drugi postojeći lifecycle i ne aktivira se iz ovog paketa.

Ova prva S06 razlika dodaje instrukciju nad postojećim sintetičkim N06 nacrtom, bez drugog writer-a ili workflow engine-a. **Ne zatvara ceo S06 tok od Office/Gmail prijema do prvog nacrta.** Ta veza i stvarno kvalifikovan model ostaju imenovani nedostaci, ne prećutno ručno prepisivanje ili zamena modelskim dublom.

## Nastavak S06 — prvi nacrt bez ručnog mosta

Prethodni opis i dokazi pripadaju prvom kandidatu `9078b67` i ostaju očuvani. Ova dopuna zatvara nedostajuću razvojnu vezu sa Office prijemom; ne aktivira produkciju, Gmail, push ili stvarni model.

- Isti `IntakeWorker._tick_office` i isti red/lease završavaju postojeću intake obradu, pa nastavljaju N06 pripremu pre `queue.finish`. Nema drugog izvršioca ili callback-a u memoriji.
- Samo serverom registrovan sintetički dokument sa eksplicitnom ulogom poruke klijenta, aktuelnim mandatom i potvrđenim kancelarijskim pravilom ulazi u ovaj tok. Generički prilog ne postaje poruka klijenta. Jednokratni postojeći `prepare` je granica dozvole; oporavak je automatski.
- `VINDEX_BENI_OFFICE_REPLY_ENABLED` je default OFF. `VINDEX_BENI_OFFICE_REPLY_RECIPES` je serverska mapa source UUID → source_role/rule_id/rule_version/rule_sha256, najviše 50 stavki. Klijent šalje samo reference. Nema nove javne putanje za proizvoljan tekst/endpoint.
- Prijem pripreme i metadata link su atomski sa postojećim enqueue. N06 publikacija poziva postojeći SQL152 publisher i u istoj transakciji čuva vezu sa sačuvanim staging rezultatom. Novi SQL je **neprimenjen, nenumerisan LAB predlog** `S06_OFFICE_REPLY_PROPOSAL.sql`; stara istorija 151–166 se ne prepisuje.
- Bridge funkcije imaju zatvoren EXECUTE ACL i tačnu proveru vrste/instance/aktera/mandata/revizije/zakupa/pravila. Vlasnik je postojeći `postgres`, sa eksplicitnim metadata grantovima i RLS politikama, bez zahteva za SUPERUSER/BYPASSRLS. Privremeni self-grant DDL članstva u beni_office_store uklanja se u istoj transakciji; postojeći PostgreSQL16+ ADMIN-only creator zapis ostaje identičan (SET=false, INHERIT=false). Njegova lozinka/membership ne ulazi u radnika. Native proverava vlasnika bez obe privilegije; raspoloživost i tačan ACL produkcionog operatora ostaju release preduslov. Worker nema service_role, opšti INSERT/UPDATE staging-a ili novi engine.
- Pravilo se zamrzava sa celim instruction sadržajem; ista verzija/hash sa promenjenim sadržajem se odbija. Izvori, task i pravilo ostaju u postojećem N06 metadata/history ugovoru. UI pošteno prikazuje registrovan dokument i ne tvrdi ručni ili verifikovani email prijem.
- Pre naredne revizije DB trigger zaključava relevantni izvor, mandat, predmet i pravilo. Promena potvrđena tokom modelskog/quality koraka sprečava sam UPDATE. Ova atomskost važi za nove povezane Office N06 redove; ne kvalifikuje sve legacy C/E/K ili S07 granice.
- Normalni postojeći web čita nacrt i poziva jedini postojeći revision writer; worker/kontroler ostaju odvojene scoped uloge. `VINDEX_BENI_DRAFT_INSTRUCTION_OFFICE_SOURCE_IDS` dozvoljava tačno popisane sintetičke izvore, bez ručnog dodavanja nasumičnog staging ID-a posle svakog prvog nacrta.
- Rezervacija pre modela, poznat odgovor bez sačuvanog rezultata i izgubljena DB potvrda imaju različite ishode. DONE se čita bez novog generisanja; nepoznat prihvaćen zahtev se ne šalje automatski ponovo. Tehnički IN_FLIGHT se ne predstavlja kao dokaz živog procesa.

### Ponovljive provere ove dopune

`python -m pytest -q tests/test_office_reply.py tests/test_s06_instruction.py tests/test_s06_revision_route.py tests/test_draft_revision_diff.py tests/test_n06_client_reply.py tests/test_office_worker.py tests/test_office_attempt.py tests/test_intake_e2e_restart.py`: 55 PASS na lokalnom Python 3.13. `node tests/beni-s06-instruction.mjs`: 8 PASS. Rezultat dodatnih native/CI proba i tačan SHA upisuju se u isti registar.

`python -m tests.s06_reply_native --runtime <owned> --evidence <owned>` izvršava tačan izvorni `_tick_office` iz `9078b67` (sa eksplicitnim intake transport dublom), čuva kriterijumski RED: intake completed / 0 N06 rezultata. Novi kod zatim dokazuje nezavisan N06+link commit, nasilni prekid pre odgovora, novi proces, postojeći lease/backoff i isti rezultat bez ponovnog modela. HTTP čitanje/ručni tekst/instrukcija/diff koriste stvarne rute i DB; Auth u ovoj native probi je eksplicitan double. Poseban service CI dokazuje stvarni GoTrue/Vindex/PostgREST/Storage tok i postojeći `workers.office_intake` entrypoint, sa lokalnim modelskim dublom. Nisu ista dva nivoa dokaza.

Release ostaje zatvoren: S05 aktivacija/telefon, odložene šeme, target/operator, procesorska dozvola/kvalitet i javni Security nalaz imaju zasebne otvorene uslove. Nema novog troška, merge-a, deploy-a, produkcionog SQL-a ili zatvaranja N07/P/beta.

## Implementiran ugovor prvog kandidata

- Staging ID i tačna base rev/hash, UUID zahteva i konkretna instrukcija. Server učitava tekst; korisnik ne šalje proizvoljan SSML/provider URL/model. Dodatna polja su odbijena.
- Trajan CAS prijem instrukcije prethodi transportu. Jedan identitet ne sme opisivati drugu instrukciju. Konkurentna rezerva nad istom osnovicom ima jednog pobednika.
- Model predlaže do osam doslovno usidrenih nepreklapajućih zamena; server čuva sve ostale delove advokatskog teksta. Nepostojeće/dvosmislene sidrene tačke, odsečen ili neispravan izlaz se ne objavljuju.
- Objava koristi postojeći `staging_sacuvaj_tekst`, isti ID, CAS rev/hash/tekst/status, postojeći quality gate i revision_history. Interni ContextVar dodaje receipt u isti poslovni upis; ne prima se kao javno polje zahteva. Ranije izvore i advokatske izmene čuva postojeći writer.
- DONE receipt mora imati proverljivu tačnu reviziju/otisak u sačuvanoj istoriji. Izgubljena potvrda upisa prvo čita trajni receipt. Nepoznat provider ishod ne izaziva automatsko slanje ili novu instrukciju. IN_FLIGHT/UNKNOWN imaju vidljivo ograničenje, bez tvrdnje da proces i dalje radi.
- Aktuelno vlasništvo/predmet se proverava pre čitanja teksta i pre objave; postojeći source snapshot i potvrđeno pravilo proveravaju se pre i posle generisanja. To još nije dokaz da su svi izvorni upisi i staging CAS jedna transakcija — S07 granica ostaje otvorena.
- Default OFF: `VINDEX_BENI_DRAFT_INSTRUCTIONS_ENABLED`, zaseban `VINDEX_BENI_DRAFT_REVISIONS_ENABLED`, serverski `VINDEX_BENI_DRAFT_INSTRUCTION_SYNTHETIC_IDS`. Samo eksplicitan `http://127.0.0.1:<port>/v1` laboratorijski endpoint, bez proxy-ja, preusmeravanja ili cloud fallback-a. Stvarni konstruisani SDK endpoint mora odgovarati konfiguraciji. Poziv koristi postojeću kompozicionu/Prompt Guard granicu, store=false, bez SDK/application retry-a, 15 s timeout. Nema pravog ključa ili novog debita.
- Obrada je eksplicitno SYNTHETIC, vezana za lični N06 predmet/nacrt i aktuelnu reviziju. To nije Office worker identitet ili odobrenje automatske pripreme, cloud obrade ili klijentskih spisa. Provenance/log egress nije dozvoljen tom procesorskom politikom.
- Postojeći V2 editor dobija capability-gated instrukciju i serverski diff. Nesačuvan tekst blokira zahtev; nema automatskog slanja posle otvaranja/reload-a. Zastareo odgovor se odbacuje po nacrtu, generaciji i sesiji. UNKNOWN se ne ponavlja. N07 ostaje blokiran; nacrt je pending, bez slanja ili pravnog odobrenja.

## Dokazi i granice

`tests/test_draft_revision_diff.py` je prvo RED zbog nepostojećeg compare ugovora, zatim GREEN. `pytest -q tests/test_s06_instruction.py tests/test_s06_revision_route.py tests/test_draft_revision_diff.py tests/test_n06_client_reply.py`: 32 PASS. Stvarni SDK prema lokalnom HTTP witness-u: 200/500/302, tačno jedan fizički poziv bez retry/fallback-a; 0 stvarnih provider poziva. Native PG: dve LOGIN sesije, jedan CAS pobednik, nezavisan commit teksta+receipt pre izgubljenog odgovora, isti rezultat posle readback/replay-a i odbijen drugi korisnik kroz RLS. Minimalni fixture nije produkciona schema, GoTrue ili PostgREST dokaz; source freshness je eksplicitni double. Nema novog OS crash tvrdnje iz te probe.

`node tests/beni-s06-instruction.mjs`: 8 stvarnih DOM scenarija PASS sa HTTP/Auth/model dublovima, 0 spoljnog saobraćaja; desktop/390px snimci pregledani. RED: zatvoren details u fixture-u, zatim stvarni novi diff caller odbijen postojećom zabranom query-ja u API putanji. Ispravljen caller na `parametri`; URL zaštita nije oslabljena. Native prvi fixture je odbijen zbog nedostajućeg FOUNDER_EMAILS, dopunjen samo lažnim obaveznim inputom. Public tokenizer datoteka je hash-proverena u sopstvenom cache-u; nema sistemske instalacije ili modelskog poziva.

CI `.github/workflows/beni-s06.yml` izvršava te tačne čvorove i postojeći drafting DOM; opšti test/runtime/security workflow-i prihvataju stacked PR base S05. Preskočeni drugi sprintovi nisu PASS. Finalni SHA/tree i CI ishodi upisuju se u isti registar. S06 se ne proglašava završenim dok nema dokaza za prvi automatizovani nacrt i celovit autentifikovani tok.

Dopuna: 54/54 postojećih drafting DOM provera PASS. Sačuvana istorija instrukcija podržava i replay ranijeg zahteva posle sledeće revizije; DONE se proverava prema stvarnom tekstu/otisku istorije. Profil lokalnog Bandit pregleda ima jedan LOW B110 u best-effort readback-u, nakon kojeg sledi sanitizovani neuspeh bez ponavljanja, ne zero-findings.


### S06 CI — skener javnog fixture-a

Prvi S06 target47588800796 SUCCESS. Security47588800718 FAIL samo na secret-scan: generic-api-key, beni-s06.yml:29, commit dc5566c. Vrednost je isti javni ponovljeni sintetički FIELD_ENCRYPTION_KEY kao u postojećem Test Suite fixture-u; nije privatni ključ, servisni credential ili produkciona konfiguracija. Ne dodaje se .gitleaksignore: njegov ugovor zahteva ljudski pregled. Menja se samo novi dummy na postojeći a×64 obrazac lokalnog test servera, bez promene skenera, istorije, controls ili produkcionih ključeva. Istorijski RED ostaje; sledeći HEAD i CI moraju imati zaseban stvarni ishod. Ovo nije tvrdnja da je čovek pregledao ili prihvatio nalaz.


## Završni razvojni presek dopune

Programski kandidat `da6de7ba5b9010593cfb33cc573a9dcc7b8efbce`, tree `24975876f79c772f00e1bbbb107d471abb533724`: oba S06 CI posla 47642224053 SUCCESS. Stvarni GoTrue/PostgREST/Storage/Vindex/scoped worker/V2 lanac sa lokalnim modelskim dublom prošao je do istog N06 ID-a, revizije 3, sačuvane napomene, diff 200 i reload-a. Native nezavisni commit/kill/restart dokaz i novi ownership/tombstone list/read/DOCX/edit dokazi PASS. 58 ciljanih Python + 252 relevantne regresije PASS; 29 nasleđenih SKIPPED nisu PASS. DOM 9 + 54 PASS. Raw SQL 22.237 bajtova, SHA-256 08350134be0e062a69952c58085c7224950294ccae101ebc765af98d68dbb66f, neprimenjen LAB predlog. Pune komande, svih 12 kriterijuma i tačni CI ishodi vode se u istom BENI_REGISTAR_SPRINTOVA.md.

Provera izgleda koristi stvarne CI PNG snimke desktop 1440/390 i Chromium 148, ne fizički telefon. Izgubljena potvrda/izmena vlasnika RED rezultati ostaju sačuvani. Kriterijum stvarnog modela/stručnog kvaliteta ostaje NOT_RUN, release BLOCKED. Istorijski dummy-key nalaz zahteva ljudski pregled prema .gitleaksignore; agent ne potvrđuje tuđe prihvatanje. Nema novih troškova, produkcionog SQL-a/aktivacije, merge-a ili deploy-a.

Finalni CI programskog da6de7b: Test Suite 2/2 SUCCESS (3.13: 14.828 PASS/189 SKIP/2 XFAIL; 3.11: 14.824 PASS/193 SKIP/2 XFAIL), Production Runtime 3/3 SUCCESS (14.940 PASS/87 SKIP/2 XFAIL i 67 OCR PASS), S06 target 2/2 SUCCESS, Security 5/6 SUCCESS + istorijski dummy-key FAIL. Novih S06 SKIP/XFAIL nema. Završna predaja menja samo dva navedena Markdown dokumenta; programski/SQL sadržaj je identičan testiranom kandidatu.
