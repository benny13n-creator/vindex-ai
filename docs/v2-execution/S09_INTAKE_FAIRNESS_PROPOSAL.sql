-- S09 LAB-ONLY proposal. No production/startup migration or activation.
-- Reuses intake_jobs and its service-only atomic claim. No new queue/rows/grants.
-- Least recently served authoritative office (solo fallback: uploader), FIFO inside it.
-- No promise of weighted priority/SLA; full history scan is measured on the bounded LAB.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $pre$
DECLARE f pg_proc;
BEGIN
 SELECT * INTO f FROM pg_proc WHERE oid=to_regprocedure('public.claim_intake_job(text,text)');
 IF f.oid IS NULL OR md5(f.prosrc)<>'e9d61443efe93ec636e2e076ac83a4fa' OR pg_get_userbyid(f.proowner)<>current_user
  OR NOT f.prosecdef OR f.proconfig IS DISTINCT FROM ARRAY['search_path=""']::text[]
  OR f.prorettype<>'public.intake_jobs'::regtype OR NOT f.proretset
  OR f.proleakproof OR f.provolatile<>'v' OR f.proparallel<>'u'
  OR current_setting('server_version_num')::int<120000
 THEN RAISE EXCEPTION 'S09_CLAIM_PREDECESSOR_REVIEW'; END IF;
 IF (SELECT count(*) FROM aclexplode(coalesce(f.proacl,acldefault('f',f.proowner))))<>2
  OR EXISTS(SELECT FROM aclexplode(coalesce(f.proacl,acldefault('f',f.proowner))) a
   WHERE a.grantor<>f.proowner OR a.grantee NOT IN(f.proowner,'service_role'::regrole)
    OR a.privilege_type<>'EXECUTE' OR a.is_grantable)
 THEN RAISE EXCEPTION 'S09_CLAIM_AUTH_REVIEW'; END IF;
END $pre$;
CREATE OR REPLACE FUNCTION public.claim_intake_job(p_from_status text,p_to_status text)
RETURNS SETOF public.intake_jobs LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
BEGIN
 RETURN QUERY
 WITH served AS MATERIALIZED (
  SELECT CASE WHEN nullif(h.kancelarija_id,'') IS NOT NULL THEN 'office:'||h.kancelarija_id ELSE 'actor:'||h.uploaded_by END AS tenant,
         max(h.claimed_at) AS last_claim
  FROM public.intake_jobs h
  WHERE h.claimed_at IS NOT NULL AND h.beni_office_instance_id IS NULL
   AND h.storage_path NOT LIKE 'beni-office/%' AND coalesce(h.idempotency_key,'') NOT LIKE 'office:%'
   AND NOT EXISTS(SELECT FROM public.beni_processing_sources x WHERE x.id=h.id)
  GROUP BY 1
 )
 UPDATE public.intake_jobs SET status=p_to_status,claimed_at=now()
 WHERE id=(
  SELECT j.id FROM public.intake_jobs j LEFT JOIN served s
   ON s.tenant=CASE WHEN nullif(j.kancelarija_id,'') IS NOT NULL THEN 'office:'||j.kancelarija_id ELSE 'actor:'||j.uploaded_by END
  WHERE j.status=p_from_status AND(j.next_retry_at IS NULL OR j.next_retry_at<=now())
   AND j.beni_office_instance_id IS NULL AND j.storage_path NOT LIKE 'beni-office/%'
   AND coalesce(j.idempotency_key,'') NOT LIKE 'office:%'
   AND NOT EXISTS(SELECT FROM public.beni_processing_sources x WHERE x.id=j.id)
  ORDER BY s.last_claim ASC NULLS FIRST,j.created_at,j.id
  FOR UPDATE OF j SKIP LOCKED LIMIT 1
 ) RETURNING *;
END $$;
DO $post$ BEGIN
 IF (SELECT md5(prosrc) FROM pg_proc WHERE oid='public.claim_intake_job(text,text)'::regprocedure)<>'849bf89bb8af131c56badf9892ac2013'
 THEN RAISE EXCEPTION 'S09_CLAIM_POSTCONDITION'; END IF;
END $post$;
COMMIT;
