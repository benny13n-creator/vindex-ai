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
                       'document_id','workflow_id','graph_id','node_id','faktura_id'))
    OR c.relname='audit_immutable'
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
 -- A case/client link grants the reviewed party projection, not the entire
 -- global client dossier or every client-scoped child. Add its schema after
 -- case/FK closure, without turning it into a recursive case-content root.
 FROM (SELECT oid FROM related UNION SELECT to_regclass('public.klijenti')::oid) r
 JOIN pg_class c ON c.oid=r.oid),'[]'::jsonb);
END $$;
-- CREATE OR REPLACE retains the reviewed owner and effective ACL from 175.

-- Canonical audit metadata can be an object OR a JSONB string containing an
-- object. Decode inside the trusted DB boundary before selecting a case;
-- never download another case's audit body into the application to guess.
CREATE FUNCTION public.output10_audit_metadata(v jsonb) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE STRICT SECURITY INVOKER SET search_path=pg_catalog AS $$
DECLARE decoded jsonb;
BEGIN
 IF jsonb_typeof(v)='object' THEN RETURN v; END IF;
 IF jsonb_typeof(v)='string' THEN
  BEGIN decoded := (v #>> '{}')::jsonb;
  EXCEPTION WHEN invalid_text_representation THEN
   RAISE EXCEPTION 'OUTPUT10_AUDIT_METADATA_UNREADABLE' USING ERRCODE='22023';
  END;
  IF jsonb_typeof(decoded)='object' THEN RETURN decoded; END IF;
 END IF;
 RAISE EXCEPTION 'OUTPUT10_AUDIT_METADATA_UNREADABLE' USING ERRCODE='22023';
END $$;
REVOKE ALL ON FUNCTION public.output10_audit_metadata(jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.output10_audit_metadata(jsonb) TO service_role;

CREATE FUNCTION public.matter_archive_decisions(p_actor uuid,p_matter uuid,p_refs jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public AS $$
DECLARE r record; result jsonb;
BEGIN
 IF current_user<>'service_role' OR NOT EXISTS(SELECT 1 FROM public.predmeti
   WHERE id=p_matter AND user_id=p_actor AND brisanje_zapoceto IS NULL) THEN
  RAISE EXCEPTION 'OUTPUT10_AUDIT_SCOPE_DENIED' USING ERRCODE='42501';
 END IF;
 -- These are server-generated references from already authorized case readers,
 -- never input fields from a browser or an arbitrary resource/table query.
 IF jsonb_typeof(p_refs)<>'object' OR octet_length(p_refs::text)>1000000 THEN
  RAISE EXCEPTION 'OUTPUT10_AUDIT_REFS_INVALID' USING ERRCODE='22023';
 END IF;
 FOR r IN SELECT * FROM jsonb_each(p_refs) LOOP
  IF r.key NOT IN ('predmet','rok','hronologija','rociste','staging','staging_memory','nacrt','draft',
    'dokument','predmet_dokument','intake_job','intake_document','extracted_entity','intake_review',
    'faktura','billing_entry','zadatak','autonomy_work_item','obaveza','matter_output','matter_test_draft')
    OR jsonb_typeof(r.value)<>'array' OR jsonb_array_length(r.value)>1000 THEN
   RAISE EXCEPTION 'OUTPUT10_AUDIT_REFS_INVALID' USING ERRCODE='22023';
  END IF;
 END LOOP;
 WITH decoded AS MATERIALIZED (
  SELECT a.id,a.seq,a.user_id,a.action,a.resource_type,a.resource_id,a.created_at,
    public.output10_audit_metadata(coalesce(a.metadata,'{}'::jsonb)) AS metadata
  FROM public.audit_immutable a WHERE a.user_id=p_actor AND a.action NOT IN
   ('data_export','data_export_failed','predmet_view','dokument_view','dokument_download',
    'login_success','login_failed','logout','password_change','2fa_enable','2fa_disable',
    'admin_access','api_key_rotation','user_role_change','firm_settings_change','account_delete','gdpr_erasure')
 ), scoped AS MATERIALIZED (
  SELECT * FROM decoded d WHERE
   (d.resource_type='predmet' AND d.resource_id=p_matter::text)
   OR d.resource_id LIKE p_matter::text||'/%' OR d.resource_id LIKE p_matter::text||'|%'
   OR (p_refs->d.resource_type) ? d.resource_id
   OR d.metadata->>'predmet_id'=p_matter::text OR d.metadata->>'matter_id'=p_matter::text
   OR d.metadata#>>'{source_binding_v1,row,predmet_id}'=p_matter::text
   OR d.metadata#>>'{hearing_source_binding_v1,predmet_id}'=p_matter::text
 ) SELECT jsonb_build_object('projection_version',1,'count',(SELECT count(*) FROM scoped),
    'rows',coalesce((SELECT jsonb_agg(to_jsonb(x) ORDER BY x.seq) FROM
      (SELECT * FROM scoped ORDER BY seq LIMIT 201) x),'[]'::jsonb)) INTO result;
 RETURN result;
END $$;
REVOKE ALL ON FUNCTION public.matter_archive_decisions(uuid,uuid,jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.matter_archive_decisions(uuid,uuid,jsonb) TO service_role;
COMMIT;
