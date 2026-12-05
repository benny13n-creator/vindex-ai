-- S02-08 exact worker lease + result-read boundary. LAB candidate only.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $$ BEGIN
 IF to_regprocedure('public.beni_office_result_read(uuid)') IS NOT NULL
  OR (SELECT md5(prosrc) FROM pg_proc WHERE oid='public.beni_office_operation(jsonb)'::regprocedure)<>'f0d1dfb2b9d42ae3f6da32bf950585da'
  OR (SELECT pg_get_userbyid(proowner) FROM pg_proc WHERE oid='public.beni_office_operation(jsonb)'::regprocedure)<>'beni_office_store'
  OR EXISTS(SELECT FROM pg_class WHERE oid IN ('public.intake_documents'::regclass,'public.extracted_entities'::regclass,
   'public.intake_review_queue'::regclass,'public.intake_processing_outcomes'::regclass,'public.intake_job_segments'::regclass) AND NOT relrowsecurity)
 THEN RAISE EXCEPTION 'OFFICE_WORKER_SCHEMA_REQUIRES_MANIFEST_REVIEW'; END IF;
 EXECUTE format('GRANT beni_office_store TO %I',current_user);
END $$;
GRANT CREATE ON SCHEMA public TO beni_office_store;
CREATE OR REPLACE FUNCTION public.beni_office_operation(a jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path='' AS $$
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
REVOKE ALL ON FUNCTION public.beni_office_operation(jsonb) FROM PUBLIC,anon,authenticated,service_role,beni_office_control;
GRANT EXECUTE ON FUNCTION public.beni_office_operation(jsonb) TO beni_office_worker;
CREATE FUNCTION public.beni_office_result_read(job uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT EXISTS(SELECT FROM public.beni_processing_sources s
  WHERE s.id=job AND s.instance_id=public.beni_office_instance() AND s.admitted_mandate_id IS NOT NULL
   AND s.lease_role=public.beni_office_caller() AND s.lease_until>clock_timestamp()
   AND public.beni_office_allowed(s.id,'result_read'))
$$;
ALTER FUNCTION public.beni_office_result_read(uuid) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_result_read(uuid) FROM PUBLIC,anon,authenticated,service_role,beni_office_control;
GRANT EXECUTE ON FUNCTION public.beni_office_result_read(uuid) TO beni_office_worker;
GRANT SELECT ON public.intake_documents,public.extracted_entities,public.intake_review_queue,public.intake_processing_outcomes,public.intake_job_segments TO beni_office_worker;
CREATE POLICY beni_office_read_allow ON public.intake_documents AS PERMISSIVE FOR SELECT TO beni_office_worker USING(public.beni_office_result_read(intake_job_id));
CREATE POLICY beni_office_read_bound ON public.intake_documents AS RESTRICTIVE FOR SELECT TO beni_office_worker USING(public.beni_office_result_read(intake_job_id));
CREATE POLICY beni_office_read_allow ON public.intake_review_queue AS PERMISSIVE FOR SELECT TO beni_office_worker USING(public.beni_office_result_read(intake_job_id));
CREATE POLICY beni_office_read_bound ON public.intake_review_queue AS RESTRICTIVE FOR SELECT TO beni_office_worker USING(public.beni_office_result_read(intake_job_id));
CREATE POLICY beni_office_read_allow ON public.intake_processing_outcomes AS PERMISSIVE FOR SELECT TO beni_office_worker USING(public.beni_office_result_read(intake_job_id));
CREATE POLICY beni_office_read_bound ON public.intake_processing_outcomes AS RESTRICTIVE FOR SELECT TO beni_office_worker USING(public.beni_office_result_read(intake_job_id));
CREATE POLICY beni_office_read_allow ON public.intake_job_segments AS PERMISSIVE FOR SELECT TO beni_office_worker USING(public.beni_office_result_read(intake_job_id));
CREATE POLICY beni_office_read_bound ON public.intake_job_segments AS RESTRICTIVE FOR SELECT TO beni_office_worker USING(public.beni_office_result_read(intake_job_id));
CREATE POLICY beni_office_read_allow ON public.extracted_entities AS PERMISSIVE FOR SELECT TO beni_office_worker USING(EXISTS(SELECT FROM public.intake_documents d WHERE d.id=document_id AND public.beni_office_result_read(d.intake_job_id)));
CREATE POLICY beni_office_read_bound ON public.extracted_entities AS RESTRICTIVE FOR SELECT TO beni_office_worker USING(EXISTS(SELECT FROM public.intake_documents d WHERE d.id=document_id AND public.beni_office_result_read(d.intake_job_id)));
REVOKE CREATE ON SCHEMA public FROM beni_office_store;
DO $$ BEGIN EXECUTE format('REVOKE beni_office_store FROM %I',current_user); END $$;
COMMIT;
