-- LOCAL LAB / REVIEW PROPOSAL ONLY. Never run at application startup.
-- 175 is preserved. Expand metadata discovery, not data access or privileges.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='60s';
DO $$
DECLARE p pg_proc; service_oid oid := (SELECT oid FROM pg_roles WHERE rolname='service_role');
BEGIN
 SELECT * INTO p FROM pg_proc WHERE oid=to_regprocedure('public.matter_archive_catalog(uuid,uuid)');
 IF NOT FOUND OR service_oid IS NULL OR p.proowner<>(SELECT oid FROM pg_roles WHERE rolname=current_user)
    OR p.prosecdef OR p.prorettype<>'jsonb'::regtype
    OR md5(p.prosrc)<>'ad8fdab18c806dcd642bf4ca50955439'
    OR p.proconfig IS DISTINCT FROM ARRAY['search_path=pg_catalog, public'] THEN
  RAISE EXCEPTION 'OUTPUT10_CATALOG_PREDECESSOR_DRIFT';
 END IF;
 -- Effective ACL includes default PUBLIC EXECUTE when proacl is NULL.
 IF EXISTS(SELECT 1 FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
    WHERE a.grantee NOT IN (p.proowner,service_oid) OR a.grantor<>p.proowner
       OR a.privilege_type<>'EXECUTE' OR a.is_grantable)
    OR NOT EXISTS(SELECT 1 FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
                  WHERE a.grantee=p.proowner AND a.privilege_type='EXECUTE')
    OR NOT EXISTS(SELECT 1 FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
                  WHERE a.grantee=service_oid AND a.privilege_type='EXECUTE') THEN
  RAISE EXCEPTION 'OUTPUT10_CATALOG_ACL_DRIFT';
 END IF;
END $$;

CREATE OR REPLACE FUNCTION public.matter_archive_catalog(p_actor uuid,p_matter uuid)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public AS $$
BEGIN
 IF current_user<>'service_role' OR NOT EXISTS(SELECT 1 FROM public.predmeti
   WHERE id=p_matter AND user_id=p_actor AND brisanje_zapoceto IS NULL) THEN
  RAISE EXCEPTION 'OUTPUT10_CATALOG_DENIED' USING ERRCODE='42501';
 END IF;
 RETURN coalesce((WITH RECURSIVE roots AS (
   SELECT c.oid FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
   WHERE n.nspname='public' AND c.relkind IN ('r','p') AND (
    EXISTS(SELECT 1 FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
      AND a.attname IN ('predmet_id','case_id','intake_job_id','source_intake_job_id',
                       'document_id','workflow_id','graph_id','node_id'))
    OR (EXISTS(SELECT 1 FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped AND a.attname='entity_type')
       AND EXISTS(SELECT 1 FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped AND a.attname='entity_id'))
   )
 ), related(oid) AS (
   SELECT oid FROM roots
   UNION
   SELECT fk.conrelid FROM pg_constraint fk JOIN related r ON r.oid=fk.confrelid
     JOIN pg_class c ON c.oid=fk.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace
     WHERE fk.contype='f' AND n.nspname='public' AND c.relkind IN ('r','p')
 )
 SELECT jsonb_agg(jsonb_build_object('table',c.relname,
    'columns',(SELECT jsonb_agg(a.attname ORDER BY a.attnum) FROM pg_attribute a
       WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped),
    'rls',c.relrowsecurity,'relation_closure_version',2) ORDER BY c.relname)
 FROM related r JOIN pg_class c ON c.oid=r.oid),'[]'::jsonb);
END $$;
-- CREATE OR REPLACE retains the reviewed owner and effective ACL from 175.
COMMIT;
