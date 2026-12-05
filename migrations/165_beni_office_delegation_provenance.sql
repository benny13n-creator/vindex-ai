-- S02 Office-only provenance correction, additive after156-164.
-- Preserve global delegation/RBAC and existing rows. No backfill or activation.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $$ BEGIN
 IF NOT EXISTS(SELECT FROM pg_proc WHERE oid=to_regprocedure('public.beni_office_actor(uuid,uuid)')
   AND proowner=current_user::regrole AND prosecdef AND provolatile='s'
   AND proconfig=ARRAY['search_path=""']::text[] AND md5(prosrc)='29097424449624358b464af692eb6ff6')
 OR (SELECT count(*) FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
     WHERE p.oid=to_regprocedure('public.beni_office_actor(uuid,uuid)'))<>2
 OR NOT has_function_privilege('beni_office_store','public.beni_office_actor(uuid,uuid)','EXECUTE')
 OR EXISTS(SELECT FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
   WHERE p.oid=to_regprocedure('public.beni_office_actor(uuid,uuid)')
   AND (a.grantee NOT IN(current_user::regrole,'beni_office_store'::regrole) OR a.privilege_type<>'EXECUTE'
     OR a.is_grantable OR a.grantor<>current_user::regrole)) THEN
   RAISE EXCEPTION 'OFFICE_DELEGATION_PREDECESSOR_REQUIRES_REVIEW';
 END IF;
END $$;
CREATE OR REPLACE FUNCTION public.beni_office_actor(actor uuid,matter uuid) RETURNS boolean
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path='' AS $$
DECLARE office uuid; owner_uid text;
BEGIN
 SELECT i.kancelarija_id INTO office FROM public.beni_office_credentials c JOIN public.beni_office_instances i ON i.id=c.instance_id
  WHERE c.role_name=public.beni_office_caller();
 IF office IS NULL THEN RETURN false; END IF;
 IF NOT (EXISTS(SELECT FROM public.kancelarije WHERE id=office AND admin_uid=actor::text)
   OR EXISTS(SELECT FROM public.kancelarija_clanovi WHERE kancelarija_id=office AND user_id=actor::text AND lower(status) IN ('active','aktivan'))) THEN RETURN false; END IF;
 SELECT user_id INTO owner_uid FROM public.predmeti WHERE id=matter AND brisanje_zapoceto IS NULL;
 IF owner_uid IS NULL THEN RETURN false; END IF;
 IF NOT (EXISTS(SELECT FROM public.kancelarije WHERE id=office AND admin_uid=owner_uid)
   OR EXISTS(SELECT FROM public.kancelarija_clanovi WHERE kancelarija_id=office AND user_id=owner_uid AND lower(status) IN ('active','aktivan'))) THEN RETURN false; END IF;
 RETURN owner_uid=actor::text OR EXISTS(SELECT FROM public.predmet_delegiranja WHERE predmet_id=matter AND na_user_id=actor AND od_user_id::text=owner_uid AND status='aktivno');
END $$;
-- Preserve the reviewed closed ACL and explicitly satisfy the migration guard.
REVOKE ALL ON FUNCTION public.beni_office_actor(uuid,uuid) FROM PUBLIC,anon,authenticated,service_role;
-- CREATE OR REPLACE retains the reviewed predecessor owner and ACL.
-- A current owner can still act directly; active owner-issued delegates remain.
-- A stale/unproven issuer stops only this Office path before content/provider.
COMMIT;
