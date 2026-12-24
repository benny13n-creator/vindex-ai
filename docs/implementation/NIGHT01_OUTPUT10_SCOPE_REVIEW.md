> Aktuelno: [NIGHT03 predaja](NIGHT03_CI_HANDOFF.md). Matrica reader-a ispod ostaje istorijski obuhvat; nijedan istorijski GATE2/CI/PASS se ne prenosi na novi tree. Poslednji odobreni CI bd7a144b je 10 SUCCESS / 2 FAIL; novi stvarni ciklusi NOT_RUN, SECURITY_BLOCKED, NO_GO_RELEASE.

## Arhivirani statusi uz sačuvanu matricu

Svaka reč „aktuelno” ili „aktuelni kandidat” ispod označava tadašnji istorijski presek, ne NIGHT03 izvršavanje. Reader ugovori se prenose samo uz eksplicitno proverenu jednakost; stari GATE2/CI ishodi ne prenose se.

> Aktuelno: [CI oporavak / revizija 7](NIGHT01_OUTPUT10_CI_RECOVERY.md). Odobreni 10494951 ima 9/12 SUCCESS; novi lokalni program 13dea7e0 ima zasebne dokaze i nije pushovan. Puni novi servisni ciklusi i CI NOT_RUN; NO_GO_RELEASE. Prethodna evidencija ispod je istorijska.

# #10 — izvršni obuhvat i kvalifikacija

**Aktuelni lokalni kandidat: e0d630c9b0040808aa097f1a331516be00428aab / tree d046bd7d0a9f31e8bbb20d1a4ae10200c534fa89. Puna GATE1 FAIL: 771 PASS / 1 obavezni ordinary invoice lost-ack FAIL, 0 SKIP/XFAIL. Novi Gmail transport i serverski canary implementirani; 3 lokalna UI scenarija, 15 PG kontrola, 20 schema postuslova i 14 finansijskih faza PASS u svojim deklarisanim granicama. Novi GATE2 i CI NOT_RUN; release NO_GO. [Ažurirani jedini paket](NIGHT01_OUTPUT10_RELEASE_PACKAGE.md).**

Istorijski presek: PR135 b7ff7722 / merge c7e2627d imao je 691 čistih lokalnih provera, šest browser scenarija, dva stvarna servisna ciklusa i 11/12 CI (dependency FAIL). [Tadašnji review](NIGHT01_OUTPUT10_FINAL_REVIEW.md) ostaje dokaz samo svog izvora. Novi adapter/canary ne kvalifikuje taj stari CI. Pravi Google/grant issuer, Pillow sanacija, ordinary oporavak, produkciona šema/oporavak i nulta buduća potrošnja ostaju konkretne kapije iz paketa. Sledeća matrica i broj 649 su istorijski reader checkpoint, ne aktuelan release PASS.

Dokaz: gzipq/f2b5012fa0904c80a414f7539697153b/manifest.json, gzipclean-browser-<mode>/archive-browser.json. Novi header za dužinu dekodiranog ZIP-a čuva obaveznu SHA-256 proveru i radi kroz stvarni GZip middleware. SQL176 ostaje isključivo LAB. Sledeći tekst i broj 649 su istorijski checkpoint reader-a; puna matrica ostaje ista.

Program `ff7636a7f3d056b3022c7bb0ef5b271778dbf6ee`, tree `5f42b35a76156658261b63043050b300d8909ba9`, osnovica `139d5e22003c68c4dc7c7c23b29dc5b20ec605d0`.

Svi preostali reader-i su povezani sa redovnim scan/build. Početni skup ostaje 62; šest dodatnih parent/entity istorija nije sakriveno u tom broju. Zajednički oracle proverava 73 JSON kategorije, 95 identiteta/zapisa i četiri originala. Neprazan uploaded_documents bez kanonske veze sa originalom obara izvoz; nije opciono izostavljen. To ne potvrđuje oporavak nedostajućih istorijskih originala.

649 lokalnih provera PASS, 0 SKIP/XFAIL, 25 postojećih upozorenja. Četiri stvarna V2/Chromium scenarija sa HTTP/Auth/DB/Storage dvojnicima PASS; snimci desktop/mobile pregledani. SQL176: 12 stvarnih PG17/catalog/ACL provera PASS. Kanonski kompletan schema bootstrap i zatvaranje svih FK/entity kolona PASS na novom PG17 klasteru. Finansijskih 12 faza PASS, uključujući commit pre izgubljenog odgovora, restart i konkurentni replay. Svi ti PG dokazi izričito koriste Auth/SQL ili metadata dvojnike; nisu GoTrue/PostgREST/Storage prihvat.

| Kategorija | Kanonska klasa | Izvršni reader / ograničenje | Kanonski ugovor |
|---|---|---|---|
| `predmet_dokumenti` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `routers/smart_intake.py`; `supabase_setup.sql:355` |
| `predmet_hronologija` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `routers/rok_odluka.py`; `supabase_setup.sql:406` |
| `predmet_beleske` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `routers/copilot.py`; `supabase_setup.sql:453` |
| `predmet_istorija` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `routers/case_pipeline.py`; `supabase_setup.sql:506` |
| `predmet_komentari` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `routers/saradnja.py`; `supabase_setup.sql:553` |
| `predmet_klijenti` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `klijenti/router.py`; `supabase_setup.sql:629` |
| `klijent_dokumenti` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `klijenti/router.py`; `migrations/002_klijenti_crm.sql:143` |
| `fakture` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `shared/matter_invoice.py`; `migrations/003_billing.sql:7` |
| `billing_entries` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `routers/billing.py`; `migrations/003_billing.sql:28` |
| `timer_sessions` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `routers/billing.py`; `migrations/003_billing.sql:49` |
| `rocista` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `routers/rocista.py`; `migrations/005_rocista.sql:7` |
| `recurring_templates` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/recurring.py`; `migrations/008_sef_recurring.sql:41` |
| `notifications` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/notifications.py`; `migrations/009_notifications_analytics.sql:50` |
| `client_portal_uploads` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `routers/client_portal.py`; `migrations/013_client_portal_uploads.sql:9` |
| `predmet_dokazi` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `routers/evidence.py`; `migrations/016_evidence_vault.sql:23` |
| `email_notif_log` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/email_notif.py`; `migrations/021_email_notif.sql:24` |
| `predmet_health_log` | Sačuvan izvedeni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/matter_intel.py`; `migrations/026_predmet_health_log.sql:4` |
| `decision_log` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/decision_replay.py`; `migrations/036_decision_log.sql:8` |
| `proactive_alerts` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `shared/proactive_alerts.py`; `migrations/036_decision_log.sql:40` |
| `outcome_log` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/learning.py`; `migrations/037_learning_loop.sql:5` |
| `recommendation_log` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/confidence_audit.py`; `migrations/037_learning_loop.sql:42` |
| `lessons_learned` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/knowledge_hygiene.py`; `migrations/038_deep_learning.sql:19` |
| `counterfactual_log` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/learning.py`; `migrations/038_deep_learning.sql:55` |
| `style_analize` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/style_checker.py`; `migrations/040_faza5_org_intelligence.sql:24` |
| `ai_corrections` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/corrections.py`; `migrations/045_firm_intelligence.sql:34` |
| `zadaci` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `routers/workspace.py`; `migrations/045_firm_intelligence.sql:112` |
| `memory_graph_edges` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `shared/memorija_vidljivost.py`; `migrations/047_trust_graph_workflow.sql:34` |
| `workflow_instances` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/workflow.py`; `migrations/047_trust_graph_workflow.sql:105` |
| `twin_simulacije` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/digital_twin.py`; `migrations/052_twin_simulacije.sql:13` |
| `user_knowledge` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/knowledge_base.py`; `migrations/053_orphaned_inline_schemas.sql:45` |
| `simulator_partije` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/strategy_simulator.py`; `migrations/053_orphaned_inline_schemas.sql:63` |
| `commander_analize` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/case_commander.py`; `migrations/057_active_orphaned_tables.sql:57` |
| `evidence_grafovi` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/evidence_graph.py`; `migrations/057_active_orphaned_tables.sql:75` |
| `predmet_genome_history` | Sačuvan izvedeni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/case_dna.py`; `migrations/057_active_orphaned_tables.sql:90` |
| `predictor_analize` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/court_predictor.py`; `migrations/057_active_orphaned_tables.sql:110` |
| `hearing_briefovi` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/court_predictor.py`; `migrations/057_active_orphaned_tables.sql:130` |
| `uploaded_documents` | Istorijska granica porekla | Neprazan zapis bez originala: obavezni 409 LEGACY_ORIGINAL_UNAVAILABLE; `shared/matter_archive_readers.py` | `migrations/057_active_orphaned_tables.sql`; `migrations/057_active_orphaned_tables.sql:160` |
| `saradnja_audit` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/saradnja.py`; `migrations/058_briefing_saradnja_memory_webhooks.sql:86` |
| `vindex_memory` | Istorijska granica porekla | scan/build, fiksna polja i trenutna prava; istorijski tekst se čuva; `shared/matter_archive_readers.py` | `migrations/075_remove_vindex_memory.sql`; `migrations/058_briefing_saradnja_memory_webhooks.sql:119` |
| `events` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `services/event_bus.py`; `migrations/073_intake_foundations.sql:43` |
| `intake_audit_log` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `shared/intake_queue.py`; `migrations/073_intake_foundations.sql:117` |
| `intake_documents` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `shared/intake_documents.py`; `migrations/074_intake_phase1a.sql:41` |
| `extracted_entities` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `shared/intake_documents.py`; `migrations/074_intake_phase1a.sql:68` |
| `intake_review_queue` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `shared/intake_documents.py`; `migrations/074_intake_phase1a.sql:95` |
| `intake_processing_outcomes` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `shared/intake_accuracy.py`; `migrations/074_intake_phase1a.sql:119` |
| `reasoning_graph` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/legal_reasoning.py`; `migrations/076_legal_reasoning_engine.sql:24` |
| `reasoning_nodes` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `services/legal_reasoning_engine.py`; `migrations/076_legal_reasoning_engine.sql:49` |
| `reasoning_edges` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `services/legal_reasoning_engine.py`; `migrations/076_legal_reasoning_engine.sql:72` |
| `reasoning_evidence` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `services/legal_reasoning_engine.py`; `migrations/076_legal_reasoning_engine.sql:97` |
| `reasoning_sources` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `services/legal_reasoning_engine.py`; `migrations/076_legal_reasoning_engine.sql:120` |
| `reasoning_confidence` | Sačuvan izvedeni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/legal_reasoning.py`; `migrations/076_legal_reasoning_engine.sql:143` |
| `agent_recommendations` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/agent_notifications.py`; `migrations/082_agent_recommendations.sql:12` |
| `praceni_predmeti` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/portal_monitoring.py`; `migrations/086_portal_monitoring.sql:15` |
| `staging_memory` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `routers/drafting.py`; `migrations/088_staging_memory.sql:17` |
| `intake_job_segments` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `shared/intake_segments.py`; `migrations/093_intake_job_segments.sql:32` |
| `case_intelligence_summaries` | Sačuvan izvedeni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `services/case_evolution.py`; `migrations/098_case_intelligence_summaries.sql:16` |
| `case_actions` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive.py` | `routers/case_actions.py`; `migrations/099_case_actions.sql:14` |
| `predmet_issues` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/sporna_tacka.py`; `migrations/119_contradiction_v2.sql:26` |
| `autonomy_work_items` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/autonomy.py`; `migrations/136_autonomy_work_items.sql:94` |
| `email_podsetnik_dogadjaj` | Zaštićena poslovna projekcija | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `routers/email_notif.py`; `migrations/142_email_podsetnik_dogadjaj.sql:26` |
| `beni_projection` | Sačuvan izvedeni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `shared/beni.py`; `migrations/151_beni_operational_projection.sql:4` |
| `intake_field_applications` | Obavezni sadržaj | scan/build, fiksna polja, kanonska prava i readback; `shared/matter_archive_readers.py` | `migrations/167_intake_confirmed_fields.sql`; `migrations/167_intake_confirmed_fields.sql:5` |

Dodatne parent/entity putanje:
- `workflow_steps`: workflow_id -> workflow_instances.id -> predmet_id. Kanonski `migrations/047_trust_graph_workflow.sql` / `routers/workflow.py`.
- `memory_entries`: entity_type='predmet' and entity_id; client/linked endpoint visibility remains separate. Kanonski `migrations/046_firm_memory.sql` / `shared/memorija_vidljivost.py`.
- `portal_status_log`: praceni_predmet_id -> authorized praceni_predmeti; same owner. Kanonski `migrations/086_portal_monitoring.sql` / `routers/portal_monitoring.py`.
- `predmet_issue_labels`: issue_id -> authorized predmet_issues; preserve label history. Kanonski `migrations/119_contradiction_v2.sql` / `routers/sporna_tacka.py`.
- `predmet_contradictions`: issue_id -> authorized predmet_issues; preserve all states. Kanonski `migrations/119_contradiction_v2.sql` / `routers/sporna_tacka.py`.
- `predmet_contradiction_claims`: contradiction_id -> authorized contradiction/issue; dokaz_id must belong to authorized case evidence. Kanonski `migrations/119_contradiction_v2.sql` / `routers/sporna_tacka.py`.

Dodatne zaštićene projekcije: basic case_parties iz ovlašćenih klijent veza, case_decision_audit iz backend-only SQL176, sef_log/email_log samo preko faktura ovog predmeta. Nema slanja, SEF-a, promene pravila ili tvrdnje da je poruka primljena. Audit projekcija ne tvrdi verifikaciju celog kriptografskog lanca.

Nova nepokrivena relacija/FK ili poslovna kolona obara kompletan izvoz. Nepotpun count, duplirana stranica, promenjen snapshot, povučeno pravo, nestao original, pogrešan heš ili limit ne proizvode delimičan uspešan ZIP. Ograničenja kapaciteta ostaju 200 redova po kategoriji, 25 MiB po fajlu, 64 MiB ukupno; prekoračenje je izričit neuspeh, ne tvrdnja produkcionog SLA-a.

Jedina matrica je CASE_MATRIX.json. Polja status/review_proof čuvaju istorijski presek; execution_reader/sha256 opisuju novi izvršni kod. Statička klasifikacija ne dodeljuje izvršeni PASS. Hash ugovor za verzionisani tekst je kanonski Git LF; originalni binarni fajlovi se nikada ne normalizuju.

Sledeća obavezna kapija: dva čista stvarna GoTrue/PostgREST/PG17/RLS/Storage/API/V2 ciklusa preko `python -m scripts.output10_lab.services run --head <head> --base <base>` na odobrenom standardnom Ubuntu Actions LAB-u. SOURCE guard proverava stvarni merge ref, SHA/tree i roditelje, ne nullable merge_commit_sha hint. Launcher i workflow su implementirani; njihovo lokalno ugovorno testiranje nije servisni PASS.

LIVE_GMAIL_NOT_RUN; LAWYER_ACCEPTANCE_NOT_RUN. Aktivacija OFF. SQL174/175/176 samo izolovani LAB. Nema novog provajdera, tarife, produkcionog SQL-a/konfiguracije ili plaćenih poziva.

## Sačuvan istorijski presek e8466f15 (supersedovan samo novim izvršnim dokazom)

# #10 — pregled celog deklarisanog obuhvata

**Odluka: NO_GO. Ovo nije završen GATE1, servisni prihvat ili izdanje.**

Ovaj prikaz je izveden iz jedine matrice `NIGHT01_OUTPUT10_CASE_MATRIX.json`; ne daje automatsko ovlašćenje za čitanje tabele.
Programski dokaz: `e380d56e37564abf79f97d6aa180d3e510331d4c`, tree `9f05b33331f17086ec32bf826bf70938ee2c14f7`, osnovica `139d5e22003c68c4dc7c7c23b29dc5b20ec605d0`.

Svih 62 početnih kategorija je klasifikovano. Samo 16 ima postojeću parcijalnu putanju; 46 još nema kvalifikovan potpuni reader. Dodatne putanje `workflow_steps` i `memory_entries` moraju biti obuhvaćene. Izvedeni podaci nisu proglašeni opcionim. Ni ceo outbox nije izbačen kao sistemski podatak, jer nosi poslovne odluke.

| Kategorija | Klasa | Izvršni dokaz obuhvata | Razlog / granica | Kanonska osnova |
|---|---|---|---|---|
| `predmet_dokumenti` | Obavezni sadržaj | Postojeća parcijalna putanja; nije GATE1 PASS | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `supabase_setup.sql:355`; `routers/smart_intake.py` |
| `predmet_hronologija` | Obavezni sadržaj | Postojeća parcijalna putanja; nije GATE1 PASS | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `supabase_setup.sql:406`; `routers/rok_odluka.py` |
| `predmet_beleske` | Obavezni sadržaj | Postojeća parcijalna putanja; nije GATE1 PASS | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `supabase_setup.sql:453`; `routers/copilot.py` |
| `predmet_istorija` | Obavezni sadržaj | Postojeća parcijalna putanja; nije GATE1 PASS | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `supabase_setup.sql:506`; `routers/case_pipeline.py` |
| `predmet_komentari` | Obavezni sadržaj | Postojeća parcijalna putanja; nije GATE1 PASS | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `supabase_setup.sql:553`; `routers/saradnja.py` |
| `predmet_klijenti` | Obavezna zaštićena projekcija | Postojeća parcijalna putanja; nije GATE1 PASS | Potrebna fiksna projekcija, kanonska modulска prava i veze sa izvorom; nema generičkog dump-a. | `supabase_setup.sql:629`; `klijenti/router.py` |
| `klijent_dokumenti` | Obavezna zaštićena projekcija | Postojeća parcijalna putanja; nije GATE1 PASS | Uloga za download, vlasnik klijenta, neobrisan dokument i strogi audit; čuvaju se originalni bajtovi. | `migrations/002_klijenti_crm.sql:143`; `klijenti/router.py` |
| `fakture` | Obavezna zaštićena projekcija | Postojeća parcijalna putanja; nije GATE1 PASS | Potrebna fiksna projekcija, kanonska modulска prava i veze sa izvorom; nema generičkog dump-a. | `migrations/003_billing.sql:7`; `shared/matter_invoice.py` |
| `billing_entries` | Obavezna zaštićena projekcija | Postojeća parcijalna putanja; nije GATE1 PASS | Potrebna fiksna projekcija, kanonska modulска prava i veze sa izvorom; nema generičkog dump-a. | `migrations/003_billing.sql:28`; `routers/billing.py` |
| `timer_sessions` | Obavezna zaštićena projekcija | Postojeća parcijalna putanja; nije GATE1 PASS | Potrebna fiksna projekcija, kanonska modulска prava i veze sa izvorom; nema generičkog dump-a. | `migrations/003_billing.sql:49`; `routers/billing.py` |
| `rocista` | Obavezni sadržaj | Postojeća parcijalna putanja; nije GATE1 PASS | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/005_rocista.sql:7`; `routers/rocista.py` |
| `recurring_templates` | Obavezna zaštićena projekcija | NOT_VERIFIED — potpuni reader nije završen | Potrebna fiksna projekcija, kanonska modulска prava i veze sa izvorom; nema generičkog dump-a. | `migrations/008_sef_recurring.sql:41`; `routers/recurring.py` |
| `notifications` | Obavezna zaštićena projekcija | NOT_VERIFIED — potpuni reader nije završen | Potrebna fiksna projekcija, kanonska modulска prava i veze sa izvorom; nema generičkog dump-a. | `migrations/009_notifications_analytics.sql:50`; `routers/notifications.py` |
| `client_portal_uploads` | Obavezna zaštićena projekcija | Postojeća parcijalna putanja; nije GATE1 PASS | Original, privatni storage i case/advokat provera; token_hash se ne izvozi. | `migrations/013_client_portal_uploads.sql:9`; `routers/client_portal.py` |
| `predmet_dokazi` | Obavezni sadržaj | Postojeća parcijalna putanja; nije GATE1 PASS | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/016_evidence_vault.sql:23`; `routers/evidence.py` |
| `email_notif_log` | Obavezna zaštićena projekcija | NOT_VERIFIED — potpuni reader nije završen | Potrebna fiksna projekcija, kanonska modulска prava i veze sa izvorom; nema generičkog dump-a. | `migrations/021_email_notif.sql:24`; `routers/email_notif.py` |
| `predmet_health_log` | Izvedeno; čuva se | NOT_VERIFIED — potpuni reader nije završen | Istorijski izvedeni rezultat se čuva uz izvor/verziju; nije zamenljiv trenutnim stanjem. | `migrations/026_predmet_health_log.sql:4`; `routers/matter_intel.py` |
| `decision_log` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/036_decision_log.sql:8`; `routers/decision_replay.py` |
| `proactive_alerts` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/036_decision_log.sql:40`; `shared/proactive_alerts.py` |
| `outcome_log` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/037_learning_loop.sql:5`; `routers/learning.py` |
| `recommendation_log` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/037_learning_loop.sql:42`; `routers/confidence_audit.py` |
| `lessons_learned` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/038_deep_learning.sql:19`; `routers/knowledge_hygiene.py` |
| `counterfactual_log` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/038_deep_learning.sql:55`; `routers/learning.py` |
| `style_analize` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/040_faza5_org_intelligence.sql:24`; `routers/style_checker.py` |
| `ai_corrections` | Obavezna zaštićena projekcija | NOT_VERIFIED — potpuni reader nije završen | Potrebna fiksna projekcija, kanonska modulска prava i veze sa izvorom; nema generičkog dump-a. | `migrations/045_firm_intelligence.sql:34`; `routers/corrections.py` |
| `zadaci` | Obavezni sadržaj | Postojeća parcijalna putanja; nije GATE1 PASS | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/045_firm_intelligence.sql:112`; `routers/workspace.py` |
| `memory_graph_edges` | Obavezna zaštićena projekcija | NOT_VERIFIED — potpuni reader nije završen | Neophodna prava za oba kraja grafa i klijenta/predmet, uz kancelariju; nije dovoljan samo predmet_id. | `migrations/047_trust_graph_workflow.sql:34`; `shared/memorija_vidljivost.py` |
| `workflow_instances` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Obuhvat uključuje sačuvane workflow_steps i kancelarijsku autorizaciju. | `migrations/047_trust_graph_workflow.sql:105`; `routers/workflow.py` |
| `twin_simulacije` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/052_twin_simulacije.sql:13`; `routers/digital_twin.py` |
| `user_knowledge` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/053_orphaned_inline_schemas.sql:45`; `routers/knowledge_base.py` |
| `simulator_partije` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/053_orphaned_inline_schemas.sql:63`; `routers/strategy_simulator.py` |
| `commander_analize` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/057_active_orphaned_tables.sql:57`; `routers/case_commander.py` |
| `evidence_grafovi` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/057_active_orphaned_tables.sql:75`; `routers/evidence_graph.py` |
| `predmet_genome_history` | Izvedeno; čuva se | NOT_VERIFIED — potpuni reader nije završen | Istorijski izvedeni rezultat se čuva uz izvor/verziju; nije zamenljiv trenutnim stanjem. | `migrations/057_active_orphaned_tables.sql:90`; `routers/case_dna.py` |
| `predictor_analize` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/057_active_orphaned_tables.sql:110`; `routers/court_predictor.py` |
| `hearing_briefovi` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/057_active_orphaned_tables.sql:130`; `routers/court_predictor.py` |
| `uploaded_documents` | Nerazjašnjeno; bez tihog izostavljanja | NOT_VERIFIED — potpuni reader nije završen | 057 nema vezu/checksum originala; tekst i naziv ne određuju izvorne bajtove. Neprazan red odbija kompletan izvoz. | `migrations/057_active_orphaned_tables.sql:160`; `migrations/057_active_orphaned_tables.sql` |
| `saradnja_audit` | Obavezna zaštićena projekcija | NOT_VERIFIED — potpuni reader nije završen | Potrebna fiksna projekcija, kanonska modulска prava i veze sa izvorom; nema generičkog dump-a. | `migrations/058_briefing_saradnja_memory_webhooks.sql:86`; `routers/saradnja.py` |
| `vindex_memory` | Nerazjašnjeno; bez tihog izostavljanja | NOT_VERIFIED — potpuni reader nije završen | 075 ukida paralelni modul. Preživeli neprazan sadržaj je drift koji zahteva razrešenje; nije dozvoljeno brisanje ili prećutno isključenje. | `migrations/058_briefing_saradnja_memory_webhooks.sql:119`; `migrations/075_remove_vindex_memory.sql` |
| `events` | Obavezna zaštićena projekcija | NOT_VERIFIED — potpuni reader nije završen | Payload može sadržati poslovnu odluku; ceo outbox nije isključiv kao sistemska evidencija. Intake vlasnik/predmet mogu dolaziti preko roditeljskog posla. | `migrations/073_intake_foundations.sql:43`; `services/event_bus.py` |
| `intake_audit_log` | Obavezna zaštićena projekcija | NOT_VERIFIED — potpuni reader nije završen | Pre/posle sadrži poslovne i tehničke promene; potreban pregledan skup polja i autorizovan roditelj. | `migrations/073_intake_foundations.sql:117`; `shared/intake_queue.py` |
| `intake_documents` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/074_intake_phase1a.sql:41`; `shared/intake_documents.py` |
| `extracted_entities` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/074_intake_phase1a.sql:68`; `shared/intake_documents.py` |
| `intake_review_queue` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/074_intake_phase1a.sql:95`; `shared/intake_documents.py` |
| `intake_processing_outcomes` | Obavezna zaštićena projekcija | NOT_VERIFIED — potpuni reader nije završen | Potrebna fiksna projekcija, kanonska modulска prava i veze sa izvorom; nema generičkog dump-a. | `migrations/074_intake_phase1a.sql:119`; `shared/intake_accuracy.py` |
| `reasoning_graph` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/076_legal_reasoning_engine.sql:24`; `routers/legal_reasoning.py` |
| `reasoning_nodes` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/076_legal_reasoning_engine.sql:49`; `services/legal_reasoning_engine.py` |
| `reasoning_edges` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/076_legal_reasoning_engine.sql:72`; `services/legal_reasoning_engine.py` |
| `reasoning_evidence` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/076_legal_reasoning_engine.sql:97`; `services/legal_reasoning_engine.py` |
| `reasoning_sources` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/076_legal_reasoning_engine.sql:120`; `services/legal_reasoning_engine.py` |
| `reasoning_confidence` | Izvedeno; čuva se | NOT_VERIFIED — potpuni reader nije završen | Istorijski izvedeni rezultat se čuva uz izvor/verziju; nije zamenljiv trenutnim stanjem. | `migrations/076_legal_reasoning_engine.sql:143`; `routers/legal_reasoning.py` |
| `agent_recommendations` | Obavezna zaštićena projekcija | NOT_VERIFIED — potpuni reader nije završen | Potrebna fiksna projekcija, kanonska modulска prava i veze sa izvorom; nema generičkog dump-a. | `migrations/082_agent_recommendations.sql:12`; `routers/agent_notifications.py` |
| `praceni_predmeti` | Obavezna zaštićena projekcija | NOT_VERIFIED — potpuni reader nije završen | Potrebna fiksna projekcija, kanonska modulска prava i veze sa izvorom; nema generičkog dump-a. | `migrations/086_portal_monitoring.sql:15`; `routers/portal_monitoring.py` |
| `staging_memory` | Obavezna zaštićena projekcija | Postojeća parcijalna putanja; nije GATE1 PASS | Pravni nacrt, ručna napomena, revizije i odluke obavezni; postojeća uska quality_detail projekcija nije ceo pravni istorijat. | `migrations/088_staging_memory.sql:17`; `routers/drafting.py` |
| `intake_job_segments` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/093_intake_job_segments.sql:32`; `shared/intake_segments.py` |
| `case_intelligence_summaries` | Izvedeno; čuva se | NOT_VERIFIED — potpuni reader nije završen | Istorijski izvedeni rezultat se čuva uz izvor/verziju; nije zamenljiv trenutnim stanjem. | `migrations/098_case_intelligence_summaries.sql:16`; `services/case_evolution.py` |
| `case_actions` | Obavezni sadržaj | Postojeća parcijalna putanja; nije GATE1 PASS | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/099_case_actions.sql:14`; `routers/case_actions.py` |
| `predmet_issues` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/119_contradiction_v2.sql:26`; `routers/sporna_tacka.py` |
| `autonomy_work_items` | Obavezna zaštićena projekcija | NOT_VERIFIED — potpuni reader nije završen | Vlasnički detalj i izvor moraju ostati vidljivi; lease, budžetski ključevi i interni attempts nisu korisnički sadržaj. | `migrations/136_autonomy_work_items.sql:94`; `routers/autonomy.py` |
| `email_podsetnik_dogadjaj` | Obavezna zaštićena projekcija | NOT_VERIFIED — potpuni reader nije završen | Potrebna fiksna projekcija, kanonska modulска prava i veze sa izvorom; nema generičkog dump-a. | `migrations/142_email_podsetnik_dogadjaj.sql:26`; `routers/email_notif.py` |
| `beni_projection` | Izvedeno; čuva se | NOT_VERIFIED — potpuni reader nije završen | Kartica je izvedena; važe primarni zadatak/rezultat i aktuelna vidljivost. Sačuvati relevantne read/version podatke bez lažne aktuelnosti. | `migrations/151_beni_operational_projection.sql:4`; `shared/beni.py` |
| `intake_field_applications` | Obavezni sadržaj | NOT_VERIFIED — potpuni reader nije završen | Sačuvan sadržaj, poslovna odluka ili poreklo spisa; nije dozvoljeno prećutno izostavljanje. | `migrations/167_intake_confirmed_fields.sql:5`; `migrations/167_intake_confirmed_fields.sql` |

## Dodatne veze i stroge granice

- `workflow_steps`: `workflow_id → workflow_instances.id → predmet_id`, uz istu kancelariju.
- `memory_entries`: `entity_type=predmet/entity_id`, uz postojeću kancelarijsku i predmetnu/klijentsku vidljivost.
- Šest postojećih posebnih isključenja (usage/access credentials/RBAC/model telemetry) ostaje odvojeno od 62 kategorije. Ne služe za izbacivanje poslovnog sadržaja.
- `predmeti` root, `case_dna` i potpuna pravna verzionost `quality_detail` još traže fiksnu projekciju. Jedan FK ili prazna tabela nisu dokaz kompletnosti.
- `projections.py` sadrži 43 kandidata za fiksne liste kolona i pet otvorenih projekcija; nije instaliran reader i nije PASS.

## Izvršeno na ovom programskom kandidatu

| Provera | Rezultat | Dokaz |
|---|---|---|
| Početni wildcard test | FAIL: nova neodobrena kolona ulazi u ZIP | `scope62-corrective/02-column-policy-RED.log` |
| Fiksna link projekcija i relevantne negativne/regresione probe | PASS; 132 ciljana čvora na konačnom programu su deo punog skupa | `final-regression/.../junit.xml` |
| Puni propisani lokalni komponentni skup | 516 PASS; 0 SKIP/XFAIL; 25 postojećih upozorenja | `scope62-corrective/final-regression/5472eb3c51964ec7bec37cfa5357ce37/manifest.json` |
| Stari 175 na stvarnom PG17 | Reprodukovano: ne vidi dve neprazne kategorije; nezavisan SQL vidi po jedan red | `final-catalog-pg/c69caef08ad54773b07cc966316bab81/manifest.json:red` |
| Novi lokalni SQL 176 | 7/7 PASS kataloga/ACL, nepunog servisnog toka | isti manifest, `checks` |
| Originalni GATE1 node | FAIL: GATE1_WHOLE_CASE_NOT_QUALIFIED; assertion neizmenjen | `scope62-corrective/06-GATE1.log` |
| GATE2, dva čista stvarna servisna ciklusa | NOT_RUN — zavisi od GATE1; kompletan #10 launcher/workflow nije kvalifikovan | nema prisvojenog PASS-a |
| Push/CI/merge/deploy/aktivacija | NOT_RUN / NOT_RUN / NOT_RUN / NOT_RUN / OFF | preflight samo čitanje |

PG17 katalog proba koristi stvarne PG objekte i ACL, uz izričite Auth funkcije i Storage bucket metadata dvojnike. Nije dokaz GoTrue/PostgREST/Storage/V2. Prvi infrastrukturni FAIL 42P01 i cleanup sačuvani su; nije prikazan kao pad proizvoda.

SQL 176 je samo lokalni aditivni predlog. 174/175 i svi raniji SQL fajlovi su nepromenjeni. Preflight odbija drugačiji izvor/owner/config/efektivni ACL; testirani su PUBLIC EXECUTE, grant option i NULL/default ACL. Greška ne menja funkciju. Nema produkcionog SQL-a.

Stari 427 PASS, sedam policy provera, 12 finansijskih faza i četiri originala ostaju sa svojim identitetima. U sadašnjem punom skupu ponovo su izvršeni relevantni komponentni čvorovi. Finansijski writer, Word i kanonski Trezor/portal reader-i i 174/175 imaju nultu Git razliku od ranijeg programskog dokaza; istorijski native/b browser dokazi nisu preimenovani u novi servisni prihvat.

Main i postojeći Render LIVE ostaju `139d5e22003c68c4dc7c7c23b29dc5b20ec605d0`, deployment `dep-dckphi5bedkc7382grcg`; auto-deploy i previews OFF. Nisu čitani produkcioni redovi ili tajne. Dodatni trošak 0; Actions nije pokretan i aktuelna kvota nije ponovo proglašena potvrđenom.

## Preostali razvojni posao

Implementirati i kvalifikovati jedinstveni closure reader za svih 46 preostalih početnih kategorija i dve dodatne parent/entity putanje, uključujući odobrene poslovne payload/revizijske projekcije i eksplicitno odbijanje nerazrešenih originala. To je nezavršen lokalni tehnički posao, a ne nedostatak opšteg Benjaminovog odobrenja ili Windows Docker-a. Zatim kvalifikovati jedan pokretljiv #10 servisni launcher, dva čista Ubuntu ciklusa i obavezni CI na istom integrisanom checkout-u. Nema uslova za merge/deploy dok ove kapije ne prođu.

LIVE_GMAIL_NOT_RUN i LAWYER_ACCEPTANCE_NOT_RUN ostaju zasebno. No-send testnog adaptera nije tvrdnja o Gmail OAuth opsegu. Sledeći sprint nije pokrenut.
