-- LOCAL review proposal. No historical backfill or startup DDL.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
ALTER TABLE public.predmeti
 ADD COLUMN postupak text CHECK (postupak IN ('parnica','krivicni','izvrsenje','vanparnicni','drugi')),
 ADD COLUMN IF NOT EXISTS oblast text,
 ADD COLUMN zahtev text CHECK (length(zahtev)<=160),
 ADD COLUMN faza text CHECK (length(faza)<=100),
 ADD COLUMN nasa_stranka_ime text CHECK (length(nasa_stranka_ime)<=300),
 ADD COLUMN nasa_stranka_uloga text,
 ADD CONSTRAINT predmet_process_party CHECK (
  (nasa_stranka_ime IS NULL AND nasa_stranka_uloga IS NULL) OR
  (nasa_stranka_ime IS NOT NULL AND btrim(nasa_stranka_ime)<>'' AND nasa_stranka_uloga IS NOT NULL AND
   CASE postupak
    WHEN 'parnica' THEN nasa_stranka_uloga IN ('tuzilac','tuzeni','umesac')
    WHEN 'krivicni' THEN nasa_stranka_uloga IN ('okrivljeni','osteceni','privatni_tuzilac')
    WHEN 'izvrsenje' THEN nasa_stranka_uloga IN ('izvrsni_poverilac','izvrsni_duznik')
    WHEN 'vanparnicni' THEN nasa_stranka_uloga IN ('predlagac','protivnik_predlagaca')
    WHEN 'drugi' THEN nasa_stranka_uloga='stranka'
    ELSE false END));

-- Keep 167's reviewed publication boundary, adding only a procedure guard.
-- Exact predecessor and effective ACL are checked before replacement. No
-- arbitrary function body, unknown grant, owner or configuration is rewritten.
DO $$ DECLARE f record; definition text; needle text := ' SELECT * INTO receipt FROM public.intake_field_applications WHERE job_id=p_job AND confirmed=snap;';
BEGIN
 SELECT * INTO f FROM pg_proc WHERE oid='public.apply_intake_fields(uuid,uuid,jsonb,jsonb,text[])'::regprocedure;
 IF md5(f.prosrc)<>'050e48d6deb920ef504c89a1908c29b3' OR f.prosecdef
   OR f.proowner<>(SELECT relowner FROM pg_class WHERE oid='public.predmeti'::regclass)
   OR f.proconfig IS DISTINCT FROM ARRAY['search_path=pg_catalog, public']
   OR EXISTS(SELECT FROM aclexplode(coalesce(f.proacl,acldefault('f',f.proowner))) a
      WHERE a.grantee NOT IN (f.proowner,'service_role'::regrole) OR a.is_grantable)
   OR NOT EXISTS(SELECT FROM aclexplode(coalesce(f.proacl,acldefault('f',f.proowner))) a
      WHERE a.grantee='service_role'::regrole AND a.privilege_type='EXECUTE' AND NOT a.is_grantable)
 THEN RAISE EXCEPTION 'INTAKE_FIELDS_PREDECESSOR_REQUIRES_REVIEW'; END IF;
 definition := pg_get_functiondef(f.oid);
 IF length(definition)-length(replace(definition,needle,''))<>length(needle)
 THEN RAISE EXCEPTION 'INTAKE_FIELDS_GUARD_TARGET_UNCONFIRMED'; END IF;
 EXECUTE replace(definition,needle,
 ' IF p.postupak IS NOT NULL AND p.postupak<>''parnica'' AND (changes?''tuzilac'' OR changes?''tuzeni'') THEN
    RAISE EXCEPTION USING ERRCODE=''PT422'', MESSAGE=''INTAKE_ROLE_REQUIRES_PROCEDURE_REVIEW'';
   END IF;
 '||needle);
END $$;
COMMIT;
