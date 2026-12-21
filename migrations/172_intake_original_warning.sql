-- Local additive read-only proposal. Boolean only, no foreign identity.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
CREATE FUNCTION public.intake_original_seen(p_actor uuid,p_hash text) RETURNS boolean
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public AS $$
 SELECT p_hash ~ '^[0-9a-f]{64}$' AND EXISTS(SELECT FROM public.intake_jobs j
 WHERE j.uploaded_by=p_actor::text AND j.content_sha256=p_hash
 AND (j.predmet_id IS NULL OR EXISTS(SELECT FROM public.predmeti p WHERE
    p.id::text=j.predmet_id AND p.user_id=p_actor AND p.brisanje_zapoceto IS NULL)));
$$;
REVOKE ALL ON FUNCTION public.intake_original_seen(uuid,text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.intake_original_seen(uuid,text) TO service_role;
COMMIT;
