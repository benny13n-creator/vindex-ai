-- S06 LAB proposal only. Never loaded at startup or applied to production.
-- Privileged bridge to the EXISTING N06 publisher; callers receive no table grants.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $$ BEGIN
 -- Existing schema operator, not an application LOGIN. No SUPERUSER or
 -- BYPASSRLS prerequisite: the exact metadata/insert rights are below.
 IF current_user<>'postgres'
 OR EXISTS(SELECT FROM pg_auth_members m WHERE roleid='beni_office_store'::regrole AND member=current_user::regrole
   AND (m.admin_option AND m.grantor<>current_user::regrole AND to_jsonb(m)->>'inherit_option'='false' AND to_jsonb(m)->>'set_option'='false') IS NOT TRUE)
 OR to_regclass('public.beni_office_replies') IS NOT NULL
 OR to_regprocedure('public.n06_publish_client_reply_if_current(uuid,uuid,bigint,jsonb)') IS NULL
 OR to_regprocedure('public.beni_office_operation(jsonb)') IS NULL
 OR NOT EXISTS(SELECT FROM pg_attribute WHERE attrelid='public.predmeti'::regclass AND attname='n06_source_revision' AND NOT attisdropped)
 OR NOT EXISTS(SELECT FROM pg_attribute WHERE attrelid='public.kancelarije'::regclass AND attname='settings' AND NOT attisdropped)
 THEN RAISE EXCEPTION 'S06_REPLY_PREREQUISITE_REVIEW_REQUIRED'; END IF;
 IF EXISTS(SELECT FROM pg_default_acl d CROSS JOIN LATERAL aclexplode(d.defaclacl) a
   WHERE d.defaclrole=current_user::regrole AND d.defaclnamespace IN (0,'public'::regnamespace)
   AND d.defaclobjtype IN ('r','f') AND a.grantee NOT IN (0,current_user::regrole,'anon'::regrole,'authenticated'::regrole,'service_role'::regrole))
 THEN RAISE EXCEPTION 'S06_REPLY_DEFAULT_ACL_REVIEW_REQUIRED'; END IF;
END $$;
-- Temporary ownership-transfer membership follows the156-165 convention.
-- It is revoked before COMMIT, never assigned to a control/worker LOGIN.
GRANT beni_office_store TO postgres GRANTED BY postgres;
GRANT SELECT ON public.beni_processing_sources,public.beni_processing_mandates,
 public.beni_office_credentials,public.beni_office_instances,public.intake_jobs,
 public.intake_review_queue,public.predmeti,public.kancelarije,public.kancelarija_clanovi TO postgres;
GRANT UPDATE(id) ON public.beni_processing_sources,public.beni_processing_mandates TO postgres;
GRANT SELECT,INSERT ON public.staging_memory TO postgres;
GRANT EXECUTE ON FUNCTION public.beni_office_caller(),public.beni_office_instance(),
 public.beni_office_actor(uuid,uuid),public.beni_office_operation(jsonb),public.beni_office_queue(text,jsonb),
 public.n06_publish_client_reply_if_current(uuid,uuid,bigint,jsonb) TO postgres;
-- Operator metadata privilege is explicit, not hidden in RLS bypass. Public
-- functions still enforce exact instance/actor/source/mandate/lease contracts.
CREATE POLICY s06_reply_operator ON public.beni_processing_sources FOR SELECT TO postgres USING(true);
CREATE POLICY s06_reply_lock ON public.beni_processing_sources FOR UPDATE TO postgres USING(true) WITH CHECK(true);
CREATE POLICY s06_reply_operator ON public.beni_processing_mandates FOR SELECT TO postgres USING(true);
CREATE POLICY s06_reply_lock ON public.beni_processing_mandates FOR UPDATE TO postgres USING(true) WITH CHECK(true);
CREATE POLICY s06_reply_operator ON public.beni_office_credentials FOR SELECT TO postgres USING(true);
CREATE POLICY s06_reply_operator ON public.beni_office_instances FOR SELECT TO postgres USING(true);
CREATE TABLE public.beni_office_replies(
 source_id uuid PRIMARY KEY REFERENCES public.beni_processing_sources(id),
 instance_id uuid NOT NULL REFERENCES public.beni_office_instances(id),
 actor_id uuid NOT NULL,matter_id uuid NOT NULL,mandate_id uuid NOT NULL,
 mandate_revision bigint NOT NULL,source_sha256 text NOT NULL,
 rule_ref jsonb NOT NULL CHECK(jsonb_typeof(rule_ref)='object'),
 rule_instruction jsonb NOT NULL CHECK(jsonb_typeof(rule_instruction)='object'),
 state text NOT NULL DEFAULT 'REQUESTED' CHECK(state IN ('REQUESTED','WAITING_INPUT','IN_FLIGHT','UNKNOWN','FAILED','DONE')),
 reason text,lease_revision bigint,baseline_attempt uuid,case_revision bigint,
 staging_id uuid UNIQUE REFERENCES public.staging_memory(id),output_sha256 text,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 CHECK((state='DONE')=(staging_id IS NOT NULL))
);
ALTER TABLE public.beni_office_replies ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.beni_office_replies FORCE ROW LEVEL SECURITY;
CREATE POLICY s06_reply_owner ON public.beni_office_replies TO postgres USING(true) WITH CHECK(true);
REVOKE ALL ON public.beni_office_replies FROM PUBLIC,anon,authenticated,service_role,beni_office_control,beni_office_worker;
CREATE POLICY s06_reply_publication ON public.staging_memory FOR INSERT TO postgres WITH CHECK(
 tip='odgovor_klijentu' AND EXISTS(SELECT FROM public.beni_office_replies r WHERE r.instance_id=public.beni_office_instance()
 AND r.actor_id::text=user_id AND r.matter_id::text=predmet_id AND r.state='IN_FLIGHT'));
CREATE POLICY s06_reply_publication_read ON public.staging_memory FOR SELECT TO postgres USING(
 tip='odgovor_klijentu' AND EXISTS(SELECT FROM public.beni_office_replies r WHERE r.instance_id=public.beni_office_instance()
 AND r.actor_id::text=user_id AND r.matter_id::text=predmet_id AND (r.state='IN_FLIGHT' OR r.staging_id=staging_memory.id)));

-- A closed server-to-server bridge is necessary: the worker must NOT acquire
-- service_role, N06 table UPDATE/INSERT, or arbitrary SQL privileges.
CREATE FUNCTION public.beni_office_reply_rule(src uuid,ref jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE s public.beni_processing_sources; r jsonb; office uuid;
BEGIN
 SELECT * INTO s FROM public.beni_processing_sources WHERE id=src;
 SELECT kancelarija_id INTO office FROM public.beni_office_instances WHERE id=s.instance_id;
 PERFORM 1 FROM public.kancelarije WHERE id=office FOR SHARE;
 SELECT item INTO r FROM public.kancelarije k,
   LATERAL jsonb_array_elements(coalesce(k.settings#>'{preparation_rules,items}','[]'::jsonb)) item
  WHERE k.id=office AND k.admin_uid=s.actor_id::text AND item->>'id'=ref->>'id';
 IF r IS NULL OR jsonb_typeof(ref) IS DISTINCT FROM 'object'
 OR ref-ARRAY['id','version','sha256'] IS DISTINCT FROM '{}'::jsonb
 OR NOT ref ?& ARRAY['id','version','sha256'] OR r->>'state' IS DISTINCT FROM 'ACTIVE'
 OR r->>'confirmed_by' IS DISTINCT FROM s.actor_id::text OR r->>'version' IS DISTINCT FROM ref->>'version'
 OR r->>'reviewer_id' IS DISTINCT FROM s.actor_id::text
 OR r->>'sha256' IS DISTINCT FROM ref->>'sha256'
 OR r#>>'{instruction,purpose}' IS DISTINCT FROM 'odgovor_klijentu'
 OR r#>>'{instruction,source_scope}' IS DISTINCT FROM 'CURRENT_MATTER_REVIEWED'
 OR r#>>'{instruction,stop}' IS DISTINCT FROM 'S14_MISSING_INPUT_OR_CHANGED_CONTEXT'
 OR r->>'confirmed_at' IS NULL
 OR NOT coalesce(r#>'{instruction,matter_ids}','[]'::jsonb) ? s.matter_id::text
 OR length(btrim(coalesce(r#>>'{instruction,task}','')))<3
 OR NOT coalesce(r#>'{instruction,triggers}','[]'::jsonb) ? (SELECT CASE WHEN source='email' THEN 'email' ELSE 'manual' END FROM public.intake_jobs WHERE id=src)
 OR (SELECT created_at FROM public.intake_jobs WHERE id=src)<(r->>'confirmed_at')::timestamptz
 OR NOT EXISTS(SELECT FROM public.predmeti WHERE id=s.matter_id AND user_id::text=s.actor_id::text AND brisanje_zapoceto IS NULL)
 THEN RAISE EXCEPTION 'S06_REPLY_RULE_OR_OWNER_UNCONFIRMED' USING ERRCODE='42501'; END IF;
 RETURN r;
END $$;
REVOKE ALL ON FUNCTION public.beni_office_reply_rule(uuid,jsonb) FROM PUBLIC,anon,authenticated,service_role,beni_office_control,beni_office_worker;

CREATE FUNCTION public.beni_office_reply(action text,a jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE s public.beni_processing_sources; p public.beni_office_replies; rule jsonb;
 kind text; result jsonb; binding jsonb; staged record; row_payload jsonb;
BEGIN
 IF jsonb_typeof(a) IS DISTINCT FROM 'object' OR a-ARRAY['source_id','mandate_id','revision','lease_revision','destination','actor_id','rule_ref','payload']<>'{}'::jsonb
 THEN RAISE EXCEPTION 'S06_REPLY_ARGUMENTS_DENIED' USING ERRCODE='42501'; END IF;
 SELECT c.kind INTO kind FROM public.beni_office_credentials c WHERE role_name=public.beni_office_caller();
 IF kind IS NULL OR (action IN ('admit','control_status') AND kind<>'control') OR (action NOT IN ('admit','control_status') AND kind<>'worker')
 THEN RAISE EXCEPTION 'S06_REPLY_CALLER_DENIED' USING ERRCODE='42501'; END IF;
 PERFORM 1 FROM public.beni_processing_mandates WHERE id=(a->>'mandate_id')::uuid FOR SHARE;
 SELECT * INTO s FROM public.beni_processing_sources WHERE id=(a->>'source_id')::uuid AND instance_id=public.beni_office_instance() FOR UPDATE;
 IF s.id IS NULL OR s.classification<>'SYNTHETIC' OR s.purpose<>'document_preparation'
 THEN RAISE EXCEPTION 'S06_REPLY_SOURCE_DENIED' USING ERRCODE='42501'; END IF;
 IF action='control_status' THEN
  IF s.actor_id::text IS DISTINCT FROM a->>'actor_id' OR NOT public.beni_office_actor(s.actor_id,s.matter_id)
  THEN RAISE EXCEPTION 'S06_REPLY_READER_DENIED' USING ERRCODE='42501'; END IF;
  SELECT * INTO p FROM public.beni_office_replies WHERE source_id=s.id;
  RETURN CASE WHEN p.source_id IS NULL THEN 'null'::jsonb ELSE jsonb_build_object('state',p.state,'reason',p.reason,'staging_id',p.staging_id) END;
 END IF;
 IF action='admit' THEN
  IF s.actor_id::text IS DISTINCT FROM a->>'actor_id' THEN RAISE EXCEPTION 'S06_REPLY_ACTOR_DENIED' USING ERRCODE='42501'; END IF;
  -- Source semantic role is selected only by the server's private synthetic
  -- manifest. The public request supplies no text or semantic approval flag.
  rule=public.beni_office_reply_rule(s.id,a->'rule_ref');
  INSERT INTO public.beni_office_replies(source_id,instance_id,actor_id,matter_id,mandate_id,mandate_revision,source_sha256,rule_ref,rule_instruction)
   VALUES(s.id,s.instance_id,s.actor_id,s.matter_id,(a->>'mandate_id')::uuid,(a->>'revision')::bigint,s.content_sha256,a->'rule_ref',rule->'instruction')
   ON CONFLICT(source_id) DO NOTHING;
  SELECT * INTO p FROM public.beni_office_replies WHERE source_id=s.id;
  IF (p.instance_id,p.actor_id,p.matter_id,p.mandate_id,p.mandate_revision,p.source_sha256,p.rule_ref)
    IS DISTINCT FROM (s.instance_id,s.actor_id,s.matter_id,(a->>'mandate_id')::uuid,(a->>'revision')::bigint,s.content_sha256,a->'rule_ref')
  THEN RAISE EXCEPTION 'S06_REPLY_ADMISSION_CONFLICT' USING ERRCODE='PT409'; END IF;
  IF p.rule_instruction IS DISTINCT FROM rule->'instruction' THEN RAISE EXCEPTION 'S06_REPLY_RULE_CHANGED' USING ERRCODE='PT409'; END IF;
  result=public.beni_office_queue('admit',jsonb_build_object('source_id',s.id,'mandate_id',p.mandate_id,'revision',p.mandate_revision,'actor_id',s.actor_id));
  RETURN result;
 END IF;
 SELECT * INTO p FROM public.beni_office_replies WHERE source_id=s.id;
 IF p.source_id IS NULL THEN RETURN jsonb_build_object('state','NOT_REQUESTED'); END IF;
 PERFORM public.beni_office_operation((a-'actor_id'-'rule_ref'-'payload'-'destination')||jsonb_build_object('operation','result_write','destination',a->>'destination'));
 IF (p.mandate_id,p.mandate_revision,p.source_sha256) IS DISTINCT FROM (s.admitted_mandate_id,s.admitted_revision,s.content_sha256)
 THEN RAISE EXCEPTION 'S06_REPLY_BASIS_CHANGED' USING ERRCODE='PT409'; END IF;
 rule=public.beni_office_reply_rule(s.id,p.rule_ref);
 IF p.rule_instruction IS DISTINCT FROM rule->'instruction' THEN RAISE EXCEPTION 'S06_REPLY_RULE_CHANGED' USING ERRCODE='PT409'; END IF;
 IF p.state='DONE' THEN RETURN jsonb_build_object('state','DONE','staging_id',p.staging_id,'sha256',p.output_sha256); END IF;
 IF action='status' THEN RETURN jsonb_build_object('state',p.state,'reason',p.reason); END IF;
 IF action='begin' THEN
  IF p.state IN ('UNKNOWN','FAILED','WAITING_INPUT') THEN RETURN jsonb_build_object('state',p.state,'reason',p.reason); END IF;
  IF s.result_outcome_id IS NULL OR EXISTS(SELECT FROM public.intake_review_queue WHERE intake_job_id=s.id AND resolved_at IS NULL) THEN
   UPDATE public.beni_office_replies SET state='WAITING_INPUT',reason='SOURCE_REVIEW_REQUIRED' WHERE source_id=s.id;
   RETURN jsonb_build_object('state','WAITING_INPUT','reason','SOURCE_REVIEW_REQUIRED');
  END IF;
  IF p.state='IN_FLIGHT' AND (p.lease_revision=s.lease_revision OR p.baseline_attempt IS DISTINCT FROM s.provider_attempt_id OR s.provider_state IN ('UNKNOWN','IN_FLIGHT')) THEN
   UPDATE public.beni_office_replies SET state='UNKNOWN',reason='DRAFT_OUTCOME_UNCONFIRMED' WHERE source_id=s.id;
   RETURN jsonb_build_object('state','UNKNOWN','reason','DRAFT_OUTCOME_UNCONFIRMED');
  END IF;
  UPDATE public.beni_office_replies SET state='IN_FLIGHT',lease_revision=s.lease_revision,baseline_attempt=s.provider_attempt_id,
   case_revision=(SELECT n06_source_revision FROM public.predmeti WHERE id=s.matter_id),updated_at=clock_timestamp() WHERE source_id=s.id RETURNING * INTO p;
 ELSIF action='complete' THEN
  IF p.state IS DISTINCT FROM 'IN_FLIGHT' OR p.lease_revision IS DISTINCT FROM s.lease_revision OR s.provider_state IS DISTINCT FROM 'KNOWN'
  THEN RAISE EXCEPTION 'S06_REPLY_PUBLICATION_UNCONFIRMED' USING ERRCODE='PT409'; END IF;
  row_payload=a->'payload';
  binding=jsonb_build_object('predmet_id',s.matter_id,'source_revision',p.case_revision,'office_source_id',s.id,'office_instance_id',s.instance_id,'office_content_sha256',p.source_sha256);
  IF jsonb_typeof(row_payload) IS DISTINCT FROM 'object' OR row_payload->>'tip' IS DISTINCT FROM 'odgovor_klijentu' OR row_payload->>'status' IS DISTINCT FROM 'pending'
   OR row_payload->>'user_id' IS DISTINCT FROM s.actor_id::text OR row_payload->>'predmet_id' IS DISTINCT FROM s.matter_id::text
   OR row_payload->>'kancelarija_id' IS DISTINCT FROM (SELECT kancelarija_id::text FROM public.beni_office_instances WHERE id=s.instance_id)
   OR row_payload#>'{quality_detail,n06_client_reply,izvori}' IS DISTINCT FROM binding
   OR row_payload#>>'{quality_detail,n06_client_reply,poruka_klijenta,poreklo}' IS DISTINCT FROM 'REGISTERED_SYNTHETIC_DOCUMENT'
   OR row_payload#>>'{quality_detail,n06_client_reply,zadatak_advokata,tekst}' IS DISTINCT FROM rule#>>'{instruction,task}'
   OR row_payload#>>'{quality_detail,n06_rev}' IS DISTINCT FROM '1'
   OR row_payload#>'{quality_detail,preparation_rule}' IS DISTINCT FROM (p.rule_ref||jsonb_build_object('reviewer_id',s.actor_id,'job_ids',jsonb_build_array(s.id)))
   OR row_payload#>>'{quality_detail,n06_text_sha256}' IS DISTINCT FROM encode(sha256(convert_to(row_payload->>'tekst','UTF8')),'hex')
   OR length(coalesce(row_payload->>'tekst','')) NOT BETWEEN 1 AND 100000
  THEN RAISE EXCEPTION 'S06_REPLY_PAYLOAD_DENIED' USING ERRCODE='42501'; END IF;
  SELECT * INTO staged FROM public.n06_publish_client_reply_if_current(s.actor_id,s.matter_id,p.case_revision,row_payload);
  IF staged.outcome IS DISTINCT FROM 'published' OR staged.staging_id IS NULL THEN RAISE EXCEPTION 'S06_REPLY_SOURCE_CHANGED' USING ERRCODE='PT409'; END IF;
  UPDATE public.beni_office_replies SET state='DONE',staging_id=staged.staging_id,output_sha256=row_payload#>>'{quality_detail,n06_text_sha256}',updated_at=clock_timestamp() WHERE source_id=s.id;
  RETURN jsonb_build_object('state','DONE','staging_id',staged.staging_id,'sha256',row_payload#>>'{quality_detail,n06_text_sha256}');
 ELSIF action='unknown' THEN
  IF p.state='IN_FLIGHT' AND p.lease_revision=s.lease_revision THEN UPDATE public.beni_office_replies SET state='UNKNOWN',reason='DRAFT_OUTCOME_UNCONFIRMED' WHERE source_id=s.id; END IF;
  RETURN jsonb_build_object('state','UNKNOWN');
 ELSE RAISE EXCEPTION 'S06_REPLY_ACTION_DENIED' USING ERRCODE='42501'; END IF;
 binding=jsonb_build_object('predmet_id',s.matter_id,'source_revision',p.case_revision,'office_source_id',s.id,'office_instance_id',s.instance_id,'office_content_sha256',p.source_sha256);
 RETURN jsonb_build_object('state',p.state,'actor_id',s.actor_id,'task',rule#>>'{instruction,task}','snapshot',binding,
   'rule_ref',p.rule_ref||jsonb_build_object('reviewer_id',s.actor_id,'job_ids',jsonb_build_array(s.id)));
END $$;
REVOKE ALL ON FUNCTION public.beni_office_reply(text,jsonb) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION public.beni_office_reply(text,jsonb) TO beni_office_control,beni_office_worker;

CREATE FUNCTION public.beni_office_reply_read(a jsonb) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE p public.beni_office_replies; s public.beni_processing_sources; rule jsonb; fresh boolean=false;
BEGIN
 IF public.beni_office_caller() IS DISTINCT FROM 'service_role' OR jsonb_typeof(a) IS DISTINCT FROM 'object' OR a-ARRAY['source_id','actor_id','matter_id','staging_id'] IS DISTINCT FROM '{}'::jsonb
 THEN RAISE EXCEPTION 'S06_REPLY_READER_DENIED' USING ERRCODE='42501'; END IF;
 SELECT * INTO p FROM public.beni_office_replies WHERE source_id=(a->>'source_id')::uuid AND actor_id=(a->>'actor_id')::uuid AND matter_id=(a->>'matter_id')::uuid;
 IF p.source_id IS NULL OR NOT EXISTS(SELECT FROM public.predmeti WHERE id=p.matter_id AND user_id::text=p.actor_id::text AND brisanje_zapoceto IS NULL)
 THEN RETURN 'null'::jsonb; END IF;
 IF a ? 'staging_id' AND p.staging_id IS DISTINCT FROM (a->>'staging_id')::uuid THEN RETURN 'null'::jsonb; END IF;
 SELECT * INTO s FROM public.beni_processing_sources WHERE id=p.source_id AND instance_id=p.instance_id;
 IF s.id IS NULL OR s.classification<>'SYNTHETIC' THEN RETURN 'null'::jsonb; END IF;
 BEGIN
  rule=public.beni_office_reply_rule(s.id,p.rule_ref);
  fresh=rule->'instruction'=p.rule_instruction AND s.content_sha256=p.source_sha256 AND (SELECT n06_source_revision FROM public.predmeti WHERE id=p.matter_id)=p.case_revision
   AND EXISTS(SELECT FROM public.beni_processing_mandates WHERE id=p.mandate_id AND revision=p.mandate_revision AND active AND expires_at>clock_timestamp()
     AND source_id=p.source_id AND actor_id=p.actor_id AND matter_id=p.matter_id AND instance_id=p.instance_id
     AND operations @> ARRAY['model','result_write']::text[])
   AND EXISTS(SELECT FROM public.beni_office_instances i JOIN public.kancelarije k ON k.id=i.kancelarija_id
     WHERE i.id=p.instance_id AND (k.admin_uid=p.actor_id::text OR EXISTS(SELECT FROM public.kancelarija_clanovi c
       WHERE c.kancelarija_id=k.id AND c.user_id=p.actor_id::text AND lower(c.status) IN ('active','aktivan'))));
 EXCEPTION WHEN insufficient_privilege THEN fresh=false; END;
 RETURN jsonb_build_object('state',p.state,'reason',p.reason,'staging_id',p.staging_id,'fresh',fresh,'source_id',p.source_id,
   'model_destination',(SELECT destinations->>'model' FROM public.beni_processing_mandates WHERE id=p.mandate_id));
END $$;
REVOKE ALL ON FUNCTION public.beni_office_reply_read(jsonb) FROM PUBLIC,anon,authenticated,beni_office_control,beni_office_worker;
GRANT EXECUTE ON FUNCTION public.beni_office_reply_read(jsonb) TO service_role;

-- Extend the existing single revision writer at the actual UPDATE boundary.
-- A source/mandate/rule change committed during model/quality work cannot race
-- a stale publication. Existing source-less N06 and C/E/K rows are unchanged.
CREATE FUNCTION public.beni_office_reply_revision_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE src uuid; p public.beni_office_replies; proof jsonb;
BEGIN
 IF OLD.tip IS DISTINCT FROM 'odgovor_klijentu'
 OR OLD.quality_detail#>>'{n06_client_reply,izvori,office_source_id}' IS NULL THEN RETURN NEW; END IF;
 IF NEW.tekst IS NOT DISTINCT FROM OLD.tekst AND NOT (
   NEW.quality_detail#>>'{draft_instruction,state}'='IN_FLIGHT'
   AND NEW.quality_detail->'instruction_request' IS DISTINCT FROM OLD.quality_detail->'instruction_request')
 THEN RETURN NEW; END IF;
 src=(OLD.quality_detail#>>'{n06_client_reply,izvori,office_source_id}')::uuid;
 SELECT * INTO p FROM public.beni_office_replies WHERE source_id=src AND staging_id=OLD.id;
 IF p.source_id IS NULL THEN RAISE EXCEPTION 'S06_REPLY_LINK_UNCONFIRMED' USING ERRCODE='PT409'; END IF;
 PERFORM 1 FROM public.beni_processing_mandates WHERE id=p.mandate_id FOR SHARE;
 PERFORM 1 FROM public.beni_processing_sources WHERE id=src FOR SHARE;
 PERFORM 1 FROM public.predmeti WHERE id=p.matter_id FOR SHARE;
 PERFORM 1 FROM public.kancelarije WHERE id=(SELECT kancelarija_id FROM public.beni_office_instances WHERE id=p.instance_id) FOR SHARE;
 proof=public.beni_office_reply_read(jsonb_build_object('source_id',src,'actor_id',OLD.user_id,'matter_id',OLD.predmet_id,'staging_id',OLD.id));
 IF proof->>'fresh' IS DISTINCT FROM 'true' THEN RAISE EXCEPTION 'S06_REPLY_REVISION_BASIS_CHANGED' USING ERRCODE='PT409'; END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.beni_office_reply_revision_guard() FROM PUBLIC,anon,authenticated,service_role,beni_office_control,beni_office_worker;
CREATE TRIGGER s06_office_reply_revision_guard BEFORE UPDATE ON public.staging_memory
FOR EACH ROW EXECUTE FUNCTION public.beni_office_reply_revision_guard();
-- An older worker cannot silently mark a newly admitted reply job complete
-- after running only its intake phase. Rollback is safe-stop, not that worker.
CREATE FUNCTION public.beni_office_reply_finish_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
BEGIN
 IF NEW.status='completed' AND OLD.status IS DISTINCT FROM 'completed'
 AND EXISTS(SELECT FROM public.beni_office_replies WHERE source_id=NEW.id AND state<>'DONE')
 THEN RAISE EXCEPTION 'S06_REPLY_NOT_COMPLETE' USING ERRCODE='PT409'; END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.beni_office_reply_finish_guard() FROM PUBLIC,anon,authenticated,service_role,beni_office_control,beni_office_worker;
CREATE TRIGGER s06_office_reply_finish_guard BEFORE UPDATE ON public.intake_jobs
FOR EACH ROW EXECUTE FUNCTION public.beni_office_reply_finish_guard();
REVOKE beni_office_store FROM postgres GRANTED BY postgres;
DO $$ BEGIN
 IF EXISTS(SELECT FROM pg_auth_members m WHERE roleid='beni_office_store'::regrole AND member=current_user::regrole
  AND (m.admin_option AND m.grantor<>current_user::regrole AND to_jsonb(m)->>'inherit_option'='false' AND to_jsonb(m)->>'set_option'='false') IS NOT TRUE)
 THEN RAISE EXCEPTION 'S06_REPLY_OPERATOR_MEMBERSHIP_NOT_RESTORED'; END IF;
END $$;
COMMIT;
