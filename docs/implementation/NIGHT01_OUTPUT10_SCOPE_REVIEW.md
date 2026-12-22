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
