-- Disposable LAB only. Process activity is NOT successful Gmail freshness.
BEGIN;
SET LOCAL lock_timeout='5s'; SET LOCAL statement_timeout='60s';
DO $$ BEGIN
 IF to_regclass('public.beni_office_notices') IS NULL OR to_regclass('public.beni_office_notice_pulses') IS NOT NULL
 THEN RAISE EXCEPTION 'OFFICE_WATCHDOG_SCHEMA_REQUIRES_REVIEW'; END IF;
 EXECUTE format('GRANT beni_office_store TO %I',current_user);
END $$;
GRANT CREATE ON SCHEMA public TO beni_office_store;
CREATE TABLE public.beni_office_notice_pulses(
 instance_id uuid NOT NULL REFERENCES public.beni_office_instances(id),
 component text NOT NULL CHECK(component IN ('intake','mailbox')),
 last_cycle_at timestamptz NOT NULL, PRIMARY KEY(instance_id,component)
);
ALTER TABLE public.beni_office_notice_pulses OWNER TO beni_office_store;
ALTER TABLE public.beni_office_notice_pulses ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.beni_office_notice_pulses FORCE ROW LEVEL SECURITY;
CREATE POLICY own_pulse ON public.beni_office_notice_pulses TO beni_office_store
 USING(instance_id=public.beni_office_instance()) WITH CHECK(instance_id=public.beni_office_instance());
REVOKE ALL ON public.beni_office_notice_pulses FROM PUBLIC,anon,authenticated,service_role,beni_office_control,beni_office_worker;
CREATE FUNCTION public.beni_office_notice_watch(action text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE inst uuid; kind text; chosen_component text; observed jsonb;
BEGIN
 SELECT instance_id,c.kind INTO inst,kind FROM public.beni_office_credentials c WHERE role_name=public.beni_office_caller();
 IF inst IS NULL THEN RAISE EXCEPTION 'OFFICE_WATCH_IDENTITY_DENIED' USING ERRCODE='42501'; END IF;
 chosen_component=CASE WHEN kind='worker' THEN 'intake' ELSE 'mailbox' END;
 IF action='pulse' THEN
  INSERT INTO public.beni_office_notice_pulses VALUES(inst,chosen_component,clock_timestamp())
   ON CONFLICT(instance_id,component) DO UPDATE SET last_cycle_at=EXCLUDED.last_cycle_at;
 ELSIF action<>'status' THEN RAISE EXCEPTION 'OFFICE_WATCH_ACTION_INVALID'; END IF;
 SELECT jsonb_object_agg(names.component,jsonb_build_object('state',CASE
   WHEN p.last_cycle_at IS NULL THEN 'unknown' WHEN p.last_cycle_at<clock_timestamp()-interval '300 seconds' THEN 'stale' ELSE 'recent' END,
   'last_cycle_at',p.last_cycle_at)) INTO observed
 FROM (VALUES('intake'),('mailbox')) names(component)
 LEFT JOIN public.beni_office_notice_pulses p ON p.instance_id=inst AND p.component=names.component;
 RETURN observed;
END $$;
ALTER FUNCTION public.beni_office_notice_watch(text) OWNER TO beni_office_store;
REVOKE ALL ON FUNCTION public.beni_office_notice_watch(text) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION public.beni_office_notice_watch(text) TO beni_office_control,beni_office_worker;
REVOKE CREATE ON SCHEMA public FROM beni_office_store;
DO $$ BEGIN EXECUTE format('REVOKE beni_office_store FROM %I',current_user); END $$;
COMMIT;
