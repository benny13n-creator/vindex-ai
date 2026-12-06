# S06 — isti nacrt, instrukcija i proverljiva revizija

Odluka osnivača od 6. decembra dozvoljava razvoj i izolovane testove S06/S07 pre aktivacije S05. Nema novih troškova. S05 nije produkciono zatvoren, fizički iPhone prijem ostaje NOT_RUN. Osnovica ovog odvojenog worktree-a je S05 `b02c4c32c7d328aef55c7c77b5449a0ca7392f1f`, nad main `ae28c6577164eb5fbfc9ae421f7a1ece7d2511a2`. Stari S05 rezultati se ne prepisuju.

## Zatečeni ugovor i stvarna praznina

Office prijem preko SQL164 i IntakeWorker čuva dokument, entitete i rezultat za pregled. To nije gotov N06 klijentski odgovor. N06/C/E/K staging writer-i čuvaju nacrt, izvore i istoriju; ručni PATCH tekst nije instrukcijska izmena. `preparation_rules` i `task_continuation` imaju postojeće potvrđene svrhe, ali se njihov BackgroundTasks callback ne predstavlja kao dokazan Office-scoped trajni nastavak. NS007 je drugi postojeći lifecycle i ne aktivira se iz ovog paketa.

Ova prva S06 razlika dodaje instrukciju nad postojećim sintetičkim N06 nacrtom, bez drugog writer-a ili workflow engine-a. **Ne zatvara ceo S06 tok od Office/Gmail prijema do prvog nacrta.** Ta veza i stvarno kvalifikovan model ostaju imenovani nedostaci, ne prećutno ručno prepisivanje ili zamena modelskim dublom.

## Implementiran ugovor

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
