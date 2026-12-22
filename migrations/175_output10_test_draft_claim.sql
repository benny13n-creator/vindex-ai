-- LOCAL LAB / REVIEW ONLY. No provider, OAuth or startup change.
-- The existing canonical append-only audit remains the only writer.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='60s';
CREATE UNIQUE INDEX audit_output10_test_draft_once
 ON public.audit_immutable(user_id,action,resource_id)
 WHERE resource_type='matter_test_draft'
   AND action IN ('matter_test_draft_attempt','matter_test_draft_result');
-- Absence in PostgREST/OpenAPI can mean denied access, not missing storage.
-- This backend-only metadata read proves which case modules actually exist.
CREATE FUNCTION public.matter_archive_catalog(p_actor uuid,p_matter uuid)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public AS $$
BEGIN
 IF current_user<>'service_role' OR NOT EXISTS(SELECT 1 FROM public.predmeti
   WHERE id=p_matter AND user_id=p_actor AND brisanje_zapoceto IS NULL) THEN
  RAISE EXCEPTION 'OUTPUT10_CATALOG_DENIED' USING ERRCODE='42501';
 END IF;
 RETURN coalesce((SELECT jsonb_agg(jsonb_build_object('table',c.relname,
    'columns',(SELECT jsonb_agg(a.attname ORDER BY a.attnum) FROM pg_attribute a
       WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped),'rls',c.relrowsecurity) ORDER BY c.relname)
   FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
   WHERE n.nspname='public' AND c.relkind IN ('r','p') AND EXISTS(
     SELECT 1 FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
       AND a.attname IN ('predmet_id','case_id'))),'[]'::jsonb);
END $$;
REVOKE ALL ON FUNCTION public.matter_archive_catalog(uuid,uuid) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.matter_archive_catalog(uuid,uuid) TO service_role;
COMMIT;
