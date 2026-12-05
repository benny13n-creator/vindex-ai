-- Metadata-only authenticated control prerequisite; LAB candidate, not applied
-- at startup or in production. Requires exact156/157 and their operator.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $$ BEGIN
 IF to_regprocedure('public.beni_office_source_control(jsonb)') IS NOT NULL THEN
  RAISE EXCEPTION 'OFFICE_CONTROL_EXISTING_SCHEMA_REQUIRES_REVIEW';
 END IF;
 EXECUTE format('GRANT beni_office_store TO %I',current_user);
END $$;
GRANT CREATE ON SCHEMA public TO beni_office_store;
CREATE FUNCTION public.beni_office_source_control(a jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path='' AS $$
DECLARE row public.beni_processing_sources;
BEGIN
 IF a-ARRAY['id','actor_id','matter_id']<>'{}'::jsonb OR NOT EXISTS(
   SELECT FROM public.beni_office_credentials WHERE role_name=public.beni_office_caller() AND kind='control')
   THEN RAISE EXCEPTION 'OFFICE_SOURCE_UNAVAILABLE' USING ERRCODE='42501'; END IF;
 SELECT * INTO row FROM public.beni_processing_sources WHERE id=(a->>'id')::uuid
  AND instance_id=public.beni_office_instance() AND actor_id=(a->>'actor_id')::uuid AND matter_id=(a->>'matter_id')::uuid;
 IF row.id IS NULL OR NOT public.beni_office_actor(row.actor_id,row.matter_id) THEN RETURN NULL; END IF;
 RETURN jsonb_build_object('id',row.id,'matter_id',row.matter_id,'actor_id',row.actor_id,
  'purpose',row.purpose,'classification',row.classification);
END $$;
ALTER FUNCTION public.beni_office_source_control(jsonb) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_source_control(jsonb) FROM PUBLIC,anon,authenticated,service_role,beni_office_worker;
GRANT EXECUTE ON FUNCTION public.beni_office_source_control(jsonb) TO beni_office_control;
REVOKE CREATE ON SCHEMA public FROM beni_office_store;
DO $$ BEGIN EXECUTE format('REVOKE beni_office_store FROM %I',current_user); END $$;
COMMIT;
