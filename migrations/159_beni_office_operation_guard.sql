-- S02 exact-revision content boundary. Disposable LAB candidate only.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $$ BEGIN
 IF to_regprocedure('public.beni_office_operation(jsonb)') IS NOT NULL THEN
  RAISE EXCEPTION 'OFFICE_OPERATION_EXISTING_SCHEMA_REQUIRES_REVIEW';
 END IF;
 EXECUTE format('GRANT beni_office_store TO %I',current_user);
END $$;
GRANT CREATE ON SCHEMA public TO beni_office_store;
CREATE FUNCTION public.beni_office_operation(a jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path='' AS $$
DECLARE source public.beni_processing_sources; mandate public.beni_processing_mandates; result jsonb;
BEGIN
 IF a-ARRAY['source_id','mandate_id','revision','operation','destination']<>'{}'::jsonb OR NOT EXISTS(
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
ALTER FUNCTION public.beni_office_operation(jsonb) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_operation(jsonb) FROM PUBLIC,anon,authenticated,service_role,beni_office_control;
GRANT EXECUTE ON FUNCTION public.beni_office_operation(jsonb) TO beni_office_worker;
REVOKE CREATE ON SCHEMA public FROM beni_office_store;
DO $$ BEGIN EXECUTE format('REVOKE beni_office_store FROM %I',current_user); END $$;
COMMIT;
