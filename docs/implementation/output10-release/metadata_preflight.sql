-- REVIEW ONLY: not run on production. Metadata only; no business rows.
-- Target binding/operator/backup approval must precede an operator execution.
BEGIN TRANSACTION READ ONLY;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='60s';
SELECT current_user AS effective_role,session_user AS login_role,
       current_setting('server_version') AS server_version,
       current_setting('transaction_read_only') AS read_only;

WITH requested(name) AS (SELECT unnest(ARRAY['agent_recommendations','ai_corrections','audit_immutable','autonomy_work_items','beni_projection','billing_entries','case_actions','case_intelligence_summaries','client_portal_tokens','client_portal_uploads','commander_analize','confidence_audit_log','counterfactual_log','decision_log','email_log','email_notif_log','email_podsetnik_dogadjaj','events','evidence_grafovi','extracted_entities','fakture','hearing_briefovi','intake_audit_log','intake_documents','intake_field_applications','intake_job_segments','intake_jobs','intake_processing_outcomes','intake_review_queue','kancelarija_clanovi','kancelarije','klijent_dokumenti','klijenti','lessons_learned','memory_entries','memory_graph_edges','notifications','outcome_log','portal_status_log','praceni_predmeti','predictor_analize','predmet_beleske','predmet_contradiction_claims','predmet_contradictions','predmet_delegiranja','predmet_dokazi','predmet_dokumenti','predmet_genome_history','predmet_health_log','predmet_hronologija','predmet_issue_labels','predmet_issues','predmet_istorija','predmet_klijenti','predmet_komentari','predmet_saradnici','predmeti','privremeni_pristup','proactive_alerts','reasoning_confidence','reasoning_edges','reasoning_evidence','reasoning_graph','reasoning_nodes','reasoning_sources','recommendation_log','recurring_templates','rocista','saradnja_audit','sef_log','sef_podesavanja','simulator_partije','staging_memory','style_analize','timer_sessions','twin_simulacije','uploaded_documents','usage_events','user_knowledge','vindex_memory','workflow_instances','workflow_steps','zadaci']::text[]))
SELECT r.name,c.oid IS NOT NULL AS present,
       pg_get_userbyid(c.relowner) AS owner,c.relrowsecurity AS rls,
       c.relforcerowsecurity AS force_rls,
       (SELECT jsonb_agg(jsonb_build_object('name',a.attname,
          'type',format_type(a.atttypid,a.atttypmod),'notnull',a.attnotnull,
          'default_sha256',encode(sha256(convert_to(coalesce(pg_get_expr(d.adbin,d.adrelid),''),'UTF8')),'hex'))
          ORDER BY a.attnum)
        FROM pg_attribute a LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
        WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped) AS columns
FROM requested r LEFT JOIN pg_class c ON c.oid=to_regclass('public.'||r.name)
ORDER BY r.name;

-- Only additional case-relevant relation names, not their rows.
SELECT c.relname AS unlisted_case_relation
FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relkind IN ('r','p')
AND EXISTS(SELECT FROM pg_attribute a WHERE a.attrelid=c.oid
 AND a.attnum>0 AND NOT a.attisdropped AND a.attname IN ('predmet_id','case_id'))
AND NOT c.relname=ANY(ARRAY['agent_recommendations','ai_corrections','audit_immutable','autonomy_work_items','beni_projection','billing_entries','case_actions','case_intelligence_summaries','client_portal_tokens','client_portal_uploads','commander_analize','confidence_audit_log','counterfactual_log','decision_log','email_log','email_notif_log','email_podsetnik_dogadjaj','events','evidence_grafovi','extracted_entities','fakture','hearing_briefovi','intake_audit_log','intake_documents','intake_field_applications','intake_job_segments','intake_jobs','intake_processing_outcomes','intake_review_queue','kancelarija_clanovi','kancelarije','klijent_dokumenti','klijenti','lessons_learned','memory_entries','memory_graph_edges','notifications','outcome_log','portal_status_log','praceni_predmeti','predictor_analize','predmet_beleske','predmet_contradiction_claims','predmet_contradictions','predmet_delegiranja','predmet_dokazi','predmet_dokumenti','predmet_genome_history','predmet_health_log','predmet_hronologija','predmet_issue_labels','predmet_issues','predmet_istorija','predmet_klijenti','predmet_komentari','predmet_saradnici','predmeti','privremeni_pristup','proactive_alerts','reasoning_confidence','reasoning_edges','reasoning_evidence','reasoning_graph','reasoning_nodes','reasoning_sources','recommendation_log','recurring_templates','rocista','saradnja_audit','sef_log','sef_podesavanja','simulator_partije','staging_memory','style_analize','timer_sessions','twin_simulacije','uploaded_documents','usage_events','user_knowledge','vindex_memory','workflow_instances','workflow_steps','zadaci']::text[]) ORDER BY c.relname;

WITH rels AS (SELECT c.* FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
 WHERE n.nspname='public' AND c.relname=ANY(ARRAY['agent_recommendations','ai_corrections','audit_immutable','autonomy_work_items','beni_projection','billing_entries','case_actions','case_intelligence_summaries','client_portal_tokens','client_portal_uploads','commander_analize','confidence_audit_log','counterfactual_log','decision_log','email_log','email_notif_log','email_podsetnik_dogadjaj','events','evidence_grafovi','extracted_entities','fakture','hearing_briefovi','intake_audit_log','intake_documents','intake_field_applications','intake_job_segments','intake_jobs','intake_processing_outcomes','intake_review_queue','kancelarija_clanovi','kancelarije','klijent_dokumenti','klijenti','lessons_learned','memory_entries','memory_graph_edges','notifications','outcome_log','portal_status_log','praceni_predmeti','predictor_analize','predmet_beleske','predmet_contradiction_claims','predmet_contradictions','predmet_delegiranja','predmet_dokazi','predmet_dokumenti','predmet_genome_history','predmet_health_log','predmet_hronologija','predmet_issue_labels','predmet_issues','predmet_istorija','predmet_klijenti','predmet_komentari','predmet_saradnici','predmeti','privremeni_pristup','proactive_alerts','reasoning_confidence','reasoning_edges','reasoning_evidence','reasoning_graph','reasoning_nodes','reasoning_sources','recommendation_log','recurring_templates','rocista','saradnja_audit','sef_log','sef_podesavanja','simulator_partije','staging_memory','style_analize','timer_sessions','twin_simulacije','uploaded_documents','usage_events','user_knowledge','vindex_memory','workflow_instances','workflow_steps','zadaci']::text[]))
SELECT c.relname,coalesce(grantee.rolname,'PUBLIC') AS grantee,
 pg_get_userbyid(a.grantor) AS grantor,a.privilege_type,a.is_grantable
FROM rels c CROSS JOIN LATERAL aclexplode(coalesce(c.relacl,acldefault('r',c.relowner))) a
LEFT JOIN pg_roles grantee ON grantee.oid=a.grantee ORDER BY c.relname,grantee,a.privilege_type;

SELECT tablename,policyname,permissive,roles,cmd,
 encode(sha256(convert_to(coalesce(qual,'')||'|'||coalesce(with_check,''),'UTF8')),'hex') AS predicate_sha256
FROM pg_policies WHERE schemaname='public' AND tablename=ANY(ARRAY['agent_recommendations','ai_corrections','audit_immutable','autonomy_work_items','beni_projection','billing_entries','case_actions','case_intelligence_summaries','client_portal_tokens','client_portal_uploads','commander_analize','confidence_audit_log','counterfactual_log','decision_log','email_log','email_notif_log','email_podsetnik_dogadjaj','events','evidence_grafovi','extracted_entities','fakture','hearing_briefovi','intake_audit_log','intake_documents','intake_field_applications','intake_job_segments','intake_jobs','intake_processing_outcomes','intake_review_queue','kancelarija_clanovi','kancelarije','klijent_dokumenti','klijenti','lessons_learned','memory_entries','memory_graph_edges','notifications','outcome_log','portal_status_log','praceni_predmeti','predictor_analize','predmet_beleske','predmet_contradiction_claims','predmet_contradictions','predmet_delegiranja','predmet_dokazi','predmet_dokumenti','predmet_genome_history','predmet_health_log','predmet_hronologija','predmet_issue_labels','predmet_issues','predmet_istorija','predmet_klijenti','predmet_komentari','predmet_saradnici','predmeti','privremeni_pristup','proactive_alerts','reasoning_confidence','reasoning_edges','reasoning_evidence','reasoning_graph','reasoning_nodes','reasoning_sources','recommendation_log','recurring_templates','rocista','saradnja_audit','sef_log','sef_podesavanja','simulator_partije','staging_memory','style_analize','timer_sessions','twin_simulacije','uploaded_documents','usage_events','user_knowledge','vindex_memory','workflow_instances','workflow_steps','zadaci']::text[])
ORDER BY tablename,policyname;

SELECT c.relname,k.conname,k.contype,k.convalidated,
 encode(sha256(convert_to(pg_get_constraintdef(k.oid,true),'UTF8')),'hex') AS definition_sha256
FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relname=ANY(ARRAY['agent_recommendations','ai_corrections','audit_immutable','autonomy_work_items','beni_projection','billing_entries','case_actions','case_intelligence_summaries','client_portal_tokens','client_portal_uploads','commander_analize','confidence_audit_log','counterfactual_log','decision_log','email_log','email_notif_log','email_podsetnik_dogadjaj','events','evidence_grafovi','extracted_entities','fakture','hearing_briefovi','intake_audit_log','intake_documents','intake_field_applications','intake_job_segments','intake_jobs','intake_processing_outcomes','intake_review_queue','kancelarija_clanovi','kancelarije','klijent_dokumenti','klijenti','lessons_learned','memory_entries','memory_graph_edges','notifications','outcome_log','portal_status_log','praceni_predmeti','predictor_analize','predmet_beleske','predmet_contradiction_claims','predmet_contradictions','predmet_delegiranja','predmet_dokazi','predmet_dokumenti','predmet_genome_history','predmet_health_log','predmet_hronologija','predmet_issue_labels','predmet_issues','predmet_istorija','predmet_klijenti','predmet_komentari','predmet_saradnici','predmeti','privremeni_pristup','proactive_alerts','reasoning_confidence','reasoning_edges','reasoning_evidence','reasoning_graph','reasoning_nodes','reasoning_sources','recommendation_log','recurring_templates','rocista','saradnja_audit','sef_log','sef_podesavanja','simulator_partije','staging_memory','style_analize','timer_sessions','twin_simulacije','uploaded_documents','usage_events','user_knowledge','vindex_memory','workflow_instances','workflow_steps','zadaci']::text[])
ORDER BY c.relname,k.conname;

SELECT c.relname,pg_get_userbyid(c.relowner) AS owner,i.indisvalid,i.indisunique,
 obj_description(c.oid,'pg_class') AS definition_anchor,
 encode(sha256(convert_to(pg_get_indexdef(c.oid),'UTF8')),'hex') AS definition_sha256
FROM pg_class c JOIN pg_index i ON i.indexrelid=c.oid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relname=ANY(ARRAY[
 'fakture_user_broj_unique','fakture_output10_key','audit_output10_invoice_approval','audit_output10_test_draft_once','audit_output10_gmail_draft_once',
 'fakture_billing_request_once','audit_billing_invoice_once','fakture_recurring_period_once'])
ORDER BY c.relname;

WITH requested(signature) AS (VALUES
 ('public.matter_invoice_atomic(uuid,jsonb,boolean)'),
 ('public.matter_invoice_snapshot_guard()'),('public.matter_invoice_entry_guard()'),
 ('public.matter_archive_catalog(uuid,uuid)'),('public.output10_audit_metadata(jsonb)'),
 ('public.matter_archive_decisions(uuid,uuid,jsonb)'),
 ('public.matter_gmail_draft_ready(uuid,uuid)'),
 ('public.billing_invoice_atomic(uuid,uuid,jsonb,boolean)'),('public.billing_invoice_convert(uuid,uuid)'),
 ('public.billing_recurring_atomic(uuid,uuid,jsonb,boolean)'),('public.billing_atomic_guard()'))
SELECT r.signature,p.oid IS NOT NULL AS present,pg_get_userbyid(p.proowner) AS owner,
 p.prosecdef AS security_definer,p.proconfig,
 md5(p.prosrc) AS source_md5,
 CASE WHEN p.oid IS NOT NULL THEN encode(sha256(convert_to(pg_get_functiondef(p.oid),'UTF8')),'hex') END AS definition_sha256,
 (SELECT jsonb_agg(jsonb_build_object('grantee',coalesce(g.rolname,'PUBLIC'),
   'grantor',pg_get_userbyid(a.grantor),
   'privilege',a.privilege_type,'grantable',a.is_grantable) ORDER BY a.grantee,a.privilege_type)
  FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
  LEFT JOIN pg_roles g ON g.oid=a.grantee) AS effective_acl
FROM requested r LEFT JOIN pg_proc p ON p.oid=to_regprocedure(r.signature) ORDER BY r.signature;

SELECT c.relname,t.tgname,t.tgenabled,t.tgfoid::regprocedure::text AS function,
 encode(sha256(convert_to(pg_get_triggerdef(t.oid,true),'UTF8')),'hex') AS definition_sha256
FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relname IN
 ('predmeti','predmet_dokumenti','staging_memory','fakture','billing_entries','audit_immutable')
 AND NOT t.tgisinternal ORDER BY c.relname,t.tgname;
SELECT rolname,rolcanlogin,rolsuper,rolbypassrls FROM pg_roles
 WHERE rolname IN ('postgres','service_role','authenticated','anon','authenticator') ORDER BY rolname;
COMMIT;
