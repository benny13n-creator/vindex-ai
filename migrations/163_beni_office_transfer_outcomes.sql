-- S02 transfer uncertainty: metadata only, not a second queue/provider engine.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $$ BEGIN
 IF to_regprocedure('public.beni_office_attempt(text,jsonb)') IS NOT NULL
 OR (SELECT md5(prosrc) FROM pg_proc WHERE oid='public.beni_office_allowed(uuid,text,text)'::regprocedure)<>'fcef49498fdd4603156064e5ceef45f2'
 OR (SELECT md5(prosrc) FROM pg_proc WHERE oid='public.beni_office_operation(jsonb)'::regprocedure)<>'2ce511a743bf7ce0c8aded95169977ea'
 THEN RAISE EXCEPTION 'OFFICE_ATTEMPT_SCHEMA_REQUIRES_MANIFEST_REVIEW'; END IF;
 IF EXISTS(SELECT FROM public.beni_processing_sources WHERE admitted_mandate_id IS NOT NULL) THEN
  RAISE EXCEPTION 'OFFICE_ATTEMPT_EXISTING_ADMISSION_REQUIRES_REVIEW';
 END IF;
 EXECUTE format('GRANT beni_office_store TO %I',current_user);
END $$;
GRANT CREATE ON SCHEMA public TO beni_office_store;
ALTER TABLE public.beni_processing_sources ADD COLUMN provider_state text NOT NULL DEFAULT 'IDLE'
 CHECK(provider_state IN ('IDLE','IN_FLIGHT','KNOWN','UNKNOWN','NOT_SENT','REJECTED')),
 ADD COLUMN provider_attempt_id uuid,ADD COLUMN provider_attempts integer NOT NULL DEFAULT 0 CHECK(provider_attempts>=0);
CREATE OR REPLACE FUNCTION public.beni_office_allowed(source uuid,op text,target text DEFAULT NULL) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT EXISTS(SELECT FROM public.beni_processing_sources s JOIN public.beni_processing_mandates m
  ON m.source_id=s.id AND m.actor_id=s.actor_id AND m.matter_id=s.matter_id AND m.instance_id=s.instance_id
  WHERE s.id=source AND s.instance_id=public.beni_office_instance()
   AND s.provider_state NOT IN ('IN_FLIGHT','UNKNOWN') AND s.classification='SYNTHETIC' AND s.purpose='document_preparation'
   AND m.classification=s.classification AND m.purpose=s.purpose AND m.active AND m.expires_at>clock_timestamp()
   AND (s.admitted_mandate_id IS NULL OR (s.admitted_mandate_id=m.id AND s.admitted_revision=m.revision))
   AND op=ANY(m.operations) AND (target IS NULL OR m.destinations->>op=target)
   AND public.beni_office_actor(s.actor_id,s.matter_id))
$$;
CREATE OR REPLACE FUNCTION public.beni_office_operation(a jsonb) RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path='' AS $$
DECLARE source public.beni_processing_sources; mandate public.beni_processing_mandates; result jsonb;
BEGIN
 IF a-ARRAY['source_id','mandate_id','revision','operation','destination','lease_revision']<>'{}'::jsonb OR NOT EXISTS(
   SELECT FROM public.beni_office_credentials WHERE role_name=public.beni_office_caller() AND kind='worker')
  THEN RAISE EXCEPTION 'OFFICE_CONTENT_DENIED' USING ERRCODE='42501'; END IF;
 SELECT * INTO mandate FROM public.beni_processing_mandates WHERE id=(a->>'mandate_id')::uuid
  AND instance_id=public.beni_office_instance() AND source_id=(a->>'source_id')::uuid
  AND revision=(a->>'revision')::bigint AND active AND expires_at>clock_timestamp()
  AND (a->>'operation')=ANY(operations) AND destinations->>(a->>'operation')=a->>'destination';
 IF mandate.id IS NULL THEN RAISE EXCEPTION 'OFFICE_CONTENT_DENIED' USING ERRCODE='42501'; END IF;
 SELECT * INTO source FROM public.beni_processing_sources WHERE id=mandate.source_id
  AND instance_id=mandate.instance_id AND actor_id=mandate.actor_id AND matter_id=mandate.matter_id
  AND classification='SYNTHETIC' AND classification=mandate.classification
  AND purpose='document_preparation' AND purpose=mandate.purpose;
 IF source.provider_state='UNKNOWN' OR (source.provider_state='IN_FLIGHT' AND a->>'operation'<>'model') THEN
  RAISE EXCEPTION 'OFFICE_PROVIDER_OUTCOME_UNCONFIRMED' USING ERRCODE='42501'; END IF;
 IF source.admitted_mandate_id IS NOT NULL AND (
   source.admitted_mandate_id IS DISTINCT FROM mandate.id OR source.admitted_revision IS DISTINCT FROM mandate.revision
   OR source.lease_revision IS DISTINCT FROM (a->>'lease_revision')::bigint
   OR source.lease_role IS DISTINCT FROM public.beni_office_caller()
   OR source.lease_until IS NULL OR source.lease_until<=clock_timestamp())
  THEN RAISE EXCEPTION 'OFFICE_CONTENT_LEASE_UNCONFIRMED' USING ERRCODE='42501'; END IF;
 IF source.id IS NULL OR NOT public.beni_office_actor(source.actor_id,source.matter_id)
  THEN RAISE EXCEPTION 'OFFICE_CONTENT_DENIED' USING ERRCODE='42501'; END IF;
 result=jsonb_build_object('id',source.id,'instance_id',source.instance_id,'actor_id',source.actor_id,
  'matter_id',source.matter_id,'storage_path',source.storage_path,'content_sha256',source.content_sha256,
  'mandate_id',mandate.id,'revision',mandate.revision);
 -- File names are content. Select/return them only after the exact decision
 -- above, in the same DB statement snapshot, never in a preliminary lookup.
 IF a->>'operation'='source_metadata' THEN
  SELECT result||jsonb_build_object('original_filename',original_filename,'mime_type',mime_type)
   INTO result FROM public.intake_jobs WHERE id=source.id;
 END IF;
 IF result IS NULL THEN RAISE EXCEPTION 'OFFICE_CONTENT_DENIED' USING ERRCODE='42501'; END IF;
 RETURN result;
END $$;
REVOKE ALL ON FUNCTION public.beni_office_allowed(uuid,text,text) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION public.beni_office_allowed(uuid,text,text) TO beni_office_control,beni_office_worker;
REVOKE ALL ON FUNCTION public.beni_office_operation(jsonb) FROM PUBLIC,anon,authenticated,service_role,beni_office_control;
GRANT EXECUTE ON FUNCTION public.beni_office_operation(jsonb) TO beni_office_worker;
-- The ordinary reaper still owns scheduling. If it observes a dead execution
-- with an unconfirmed transfer, preserve data and expose a stopped job rather
-- than schedule a second provider request. No source trigger is disabled.
CREATE FUNCTION public.beni_office_unknown_recovery() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
BEGIN
 IF OLD.status IN ('preprocessing','classifying','extracting','matching','dedup_check') AND NEW.status IN ('received','failed')
 AND EXISTS(SELECT FROM public.beni_processing_sources WHERE id=OLD.id AND instance_id=(SELECT instance_id FROM public.beni_office_credentials WHERE role_name=public.beni_office_caller()) AND provider_state IN ('IN_FLIGHT','UNKNOWN')) THEN
  NEW.status='failed';NEW.last_error='OFFICE_PROVIDER_OUTCOME_UNKNOWN';NEW.next_retry_at=NULL;
 END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.beni_office_unknown_recovery() FROM PUBLIC,anon,authenticated,service_role;
CREATE TRIGGER beni_office_unknown_recovery BEFORE UPDATE OF status ON public.intake_jobs FOR EACH ROW EXECUTE FUNCTION public.beni_office_unknown_recovery();
CREATE FUNCTION public.beni_office_unknown_record() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
BEGIN
 IF NEW.status='failed' AND NEW.last_error='OFFICE_PROVIDER_OUTCOME_UNKNOWN' THEN
  UPDATE public.beni_processing_sources SET provider_state='UNKNOWN' WHERE id=NEW.id
   AND instance_id=public.beni_office_instance() AND provider_state='IN_FLIGHT';
  IF FOUND THEN INSERT INTO public.intake_audit_log(intake_job_id,event_type,actor,after)
   VALUES(NEW.id,'office_model_recovery','system',jsonb_build_object('state','UNKNOWN')); END IF;
 END IF;
 RETURN NEW;
END $$;
ALTER FUNCTION public.beni_office_unknown_record() OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_unknown_record() FROM PUBLIC,anon,authenticated,service_role;
CREATE TRIGGER beni_office_unknown_record AFTER UPDATE OF status ON public.intake_jobs FOR EACH ROW EXECUTE FUNCTION public.beni_office_unknown_record();
CREATE FUNCTION public.beni_office_attempt(action text,a jsonb) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE source public.beni_processing_sources; job public.intake_jobs; attempted uuid=(a->>'attempt_id')::uuid;
BEGIN
 IF NOT EXISTS(SELECT FROM public.beni_office_credentials WHERE role_name=public.beni_office_caller() AND kind='worker')
 OR a-ARRAY['source_id','mandate_id','revision','lease_revision','attempt_id','destination','outcome']<>'{}'::jsonb
 THEN RAISE EXCEPTION 'OFFICE_ATTEMPT_DENIED' USING ERRCODE='42501'; END IF;
 IF action='reserve' THEN
  PERFORM 1 FROM public.beni_processing_mandates WHERE id=(a->>'mandate_id')::uuid FOR SHARE;
 END IF;
 SELECT * INTO source FROM public.beni_processing_sources WHERE id=(a->>'source_id')::uuid AND instance_id=public.beni_office_instance() FOR UPDATE;
 IF source.id IS NULL THEN RAISE EXCEPTION 'OFFICE_ATTEMPT_DENIED' USING ERRCODE='42501'; END IF;
 IF action='status' THEN
  RETURN jsonb_build_object('attempt_id',source.provider_attempt_id,'state',source.provider_state,'attempts',source.provider_attempts);
 END IF;
 IF source.lease_role IS DISTINCT FROM public.beni_office_caller() OR source.lease_revision IS DISTINCT FROM (a->>'lease_revision')::bigint
  OR source.admitted_mandate_id IS DISTINCT FROM (a->>'mandate_id')::uuid OR source.admitted_revision IS DISTINCT FROM (a->>'revision')::bigint
  OR attempted IS NULL THEN RAISE EXCEPTION 'OFFICE_ATTEMPT_STALE' USING ERRCODE='PT409'; END IF;
 IF action='reserve' THEN
  IF source.provider_attempt_id=attempted THEN
   RETURN jsonb_build_object('attempt_id',source.provider_attempt_id,'state',source.provider_state,'attempts',source.provider_attempts);
  END IF;
  PERFORM public.beni_office_operation((a-'attempt_id'-'outcome')||jsonb_build_object('operation','model'));
  SELECT * INTO job FROM public.intake_jobs WHERE id=source.id FOR UPDATE;
  IF source.provider_state IN ('IN_FLIGHT','UNKNOWN') OR source.provider_attempts>=job.max_attempts
   THEN RAISE EXCEPTION 'OFFICE_ATTEMPT_UNCONFIRMED_OR_LIMIT' USING ERRCODE='PT409'; END IF;
  UPDATE public.beni_processing_sources SET provider_state='IN_FLIGHT',provider_attempt_id=attempted,provider_attempts=provider_attempts+1 WHERE id=source.id RETURNING * INTO source;
 ELSIF action='settle' THEN
  IF source.provider_attempt_id IS DISTINCT FROM attempted OR coalesce(a->>'outcome','') NOT IN ('KNOWN','UNKNOWN','NOT_SENT','REJECTED')
   OR source.provider_state NOT IN ('IN_FLIGHT',a->>'outcome') THEN RAISE EXCEPTION 'OFFICE_ATTEMPT_STALE' USING ERRCODE='PT409'; END IF;
  IF source.provider_state=a->>'outcome' THEN
   RETURN jsonb_build_object('attempt_id',attempted,'state',source.provider_state,'attempts',source.provider_attempts);
  END IF;
  UPDATE public.beni_processing_sources SET provider_state=a->>'outcome' WHERE id=source.id RETURNING * INTO source;
 ELSE RAISE EXCEPTION 'OFFICE_ATTEMPT_ACTION_DENIED' USING ERRCODE='42501'; END IF;
 INSERT INTO public.intake_audit_log(intake_job_id,event_type,actor,after) VALUES(source.id,'office_model_attempt','system',
  jsonb_build_object('attempt_id',attempted,'state',source.provider_state,'attempts',source.provider_attempts));
 RETURN jsonb_build_object('attempt_id',attempted,'state',source.provider_state,'attempts',source.provider_attempts);
END $$;
ALTER FUNCTION public.beni_office_attempt(text,jsonb) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_attempt(text,jsonb) FROM PUBLIC,anon,authenticated,service_role,beni_office_control;
GRANT EXECUTE ON FUNCTION public.beni_office_attempt(text,jsonb) TO beni_office_worker;
REVOKE CREATE ON SCHEMA public FROM beni_office_store;
DO $$ BEGIN EXECUTE format('REVOKE beni_office_store FROM %I',current_user); END $$;
COMMIT;
