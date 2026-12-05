-- LAB compatibility proposal only, NOT a production migration/authorization.
-- Run before SQL160 only under an explicitly reviewed release package.
-- Exact observed preimage only; no permission, owner or behavior change.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
SET LOCAL search_path=pg_catalog;
DO $$
DECLARE f pg_catalog.pg_proc; after_f pg_catalog.pg_proc; before_attributes jsonb;
 normalized text; definition text;
BEGIN
 SELECT * INTO f FROM pg_catalog.pg_proc WHERE oid=to_regprocedure('public.claim_intake_job(text,text)');
 IF f.oid IS NULL OR current_user<>'postgres' OR f.proowner<>current_user::regrole
  OR NOT f.prosecdef OR f.proconfig IS DISTINCT FROM ARRAY['search_path=public']::text[]
  OR NOT f.proretset OR f.prorettype IS DISTINCT FROM (SELECT reltype FROM pg_class WHERE oid=to_regclass('public.intake_jobs'))
 THEN RAISE EXCEPTION 'OFFICE_CLAIM_COMPATIBILITY_IDENTITY_UNCONFIRMED'; END IF;
 IF (SELECT count(*) FROM aclexplode(coalesce(f.proacl,acldefault('f',f.proowner))))<>2
 OR EXISTS(SELECT FROM aclexplode(coalesce(f.proacl,acldefault('f',f.proowner))) a
  WHERE a.grantee NOT IN (f.proowner,'service_role'::regrole) OR a.grantor<>f.proowner
    OR a.privilege_type<>'EXECUTE' OR a.is_grantable)
 THEN RAISE EXCEPTION 'OFFICE_CLAIM_COMPATIBILITY_ACL_UNCONFIRMED'; END IF;
 normalized=replace(f.prosrc,E'\r\n',E'\n');
 IF encode(sha256(convert_to(normalized,'UTF8')),'hex')<>'3795e84b50f52a381b92efc2115b56d03b9f12b3c9806631ea6249f75497ee5c'
 THEN RAISE EXCEPTION 'OFFICE_CLAIM_COMPATIBILITY_BODY_UNCONFIRMED'; END IF;
 IF md5(f.prosrc)='d0911984218618ee4b35c00fa6c95887' THEN RETURN; END IF;
 IF md5(f.prosrc)<>'07c748cb40f1974e9d9dfe8859556022'
 THEN RAISE EXCEPTION 'OFFICE_CLAIM_COMPATIBILITY_PREIMAGE_UNCONFIRMED'; END IF;
 before_attributes=to_jsonb(f)-'prosrc';
 definition=replace(pg_get_functiondef(f.oid),E'\r\n',E'\n');
 EXECUTE definition;
 SELECT * INTO after_f FROM pg_catalog.pg_proc WHERE oid=f.oid;
 IF after_f.prosrc<>normalized OR (to_jsonb(after_f)-'prosrc') IS DISTINCT FROM before_attributes
 THEN RAISE EXCEPTION 'OFFICE_CLAIM_COMPATIBILITY_POSTCONDITION'; END IF;
END $$;
COMMIT;
