-- S02 additive candidate. LAB qualification only; no startup/production apply.
-- Prerequisites: existing Supabase anon/authenticated/service_role roles.
-- Reapplication rejects an existing/partial installation without changing it.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='60s';
DO $$ BEGIN
  IF EXISTS(SELECT FROM pg_roles WHERE rolname IN ('beni_office_store','beni_office_control','beni_office_worker'))
    OR EXISTS(SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
              WHERE n.nspname='public' AND c.relname IN ('beni_office_instances','beni_office_credentials','beni_processing_mandates','beni_processing_events'))
    OR to_regprocedure('public.beni_office_mandate(text,jsonb)') IS NOT NULL THEN
    RAISE EXCEPTION 'BENI_OFFICE_EXISTING_SCHEMA_REQUIRES_MANIFEST_REVIEW';
  END IF;
END $$;
CREATE ROLE beni_office_store NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE beni_office_control NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE beni_office_worker NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
-- PostgreSQL requires SET ROLE membership and schema CREATE for ownership
-- transfer even for a CREATEROLE operator. Both setup powers are transaction
-- local in effect: revoke them before COMMIT; no application gets membership.
-- Explicitly quoted role names also avoid the pinned Supabase extension's
-- CURRENT_USER RoleSpec crash (supabase/postgres issue2348). No bypass/upgrade.
DO $$ BEGIN EXECUTE format('GRANT beni_office_store TO %I',current_user); END $$;
GRANT USAGE,CREATE ON SCHEMA public TO beni_office_store;
CREATE TABLE public.beni_office_instances(
  id uuid PRIMARY KEY, kancelarija_id uuid NOT NULL UNIQUE
);
CREATE TABLE public.beni_office_credentials(
  role_name name PRIMARY KEY, instance_id uuid NOT NULL REFERENCES public.beni_office_instances(id),
  kind text NOT NULL CHECK(kind IN ('control','worker'))
);
CREATE TABLE public.beni_processing_mandates(
  id uuid PRIMARY KEY, instance_id uuid NOT NULL REFERENCES public.beni_office_instances(id),
  actor_id uuid NOT NULL, matter_id uuid NOT NULL, source_id uuid NOT NULL,
  purpose text NOT NULL CHECK(purpose='document_preparation'),
  classification text NOT NULL CHECK(classification='SYNTHETIC'),
  operations text[] NOT NULL CHECK(cardinality(operations)>0 AND operations <@ ARRAY[
    'source_metadata','source_bytes','decrypt','ocr','model','embedding','vector_write','vector_read','result_write','result_read']::text[]),
  destinations jsonb NOT NULL CHECK(jsonb_typeof(destinations)='object'),
  expires_at timestamptz NOT NULL, revision bigint NOT NULL DEFAULT 1 CHECK(revision>0),
  active boolean NOT NULL DEFAULT true, initial_request jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(), updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE UNIQUE INDEX beni_processing_one_active ON public.beni_processing_mandates(instance_id,actor_id,matter_id,source_id,purpose) WHERE active;
CREATE TABLE public.beni_processing_events(
  mandate_id uuid NOT NULL REFERENCES public.beni_processing_mandates(id), instance_id uuid NOT NULL,
  revision bigint NOT NULL, actor_id uuid NOT NULL, operation text NOT NULL CHECK(operation IN ('issue','revise','revoke')),
  at timestamptz NOT NULL DEFAULT clock_timestamp(), PRIMARY KEY(mandate_id,revision)
);

-- PostgreSQL checks SET ROLE membership. An application cannot spoof this by
-- supplying a document/JSON field or arbitrary request.jwt.claims setting.
CREATE FUNCTION public.beni_office_caller() RETURNS name LANGUAGE sql STABLE SECURITY INVOKER SET search_path='' AS $$
  SELECT CASE WHEN current_setting('role',true) IS NULL OR current_setting('role',true)='none'
    THEN session_user ELSE current_setting('role')::name END
$$;
CREATE FUNCTION public.beni_office_instance() RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
  SELECT instance_id FROM public.beni_office_credentials WHERE role_name=public.beni_office_caller()
$$;
ALTER TABLE public.beni_office_credentials ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.beni_office_credentials FORCE ROW LEVEL SECURITY;
CREATE POLICY own_binding ON public.beni_office_credentials TO beni_office_store
 USING(role_name=public.beni_office_caller());
ALTER TABLE public.beni_office_instances ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.beni_office_instances FORCE ROW LEVEL SECURITY;
CREATE POLICY own_instance ON public.beni_office_instances TO beni_office_store USING(id=public.beni_office_instance());
ALTER TABLE public.beni_processing_mandates ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.beni_processing_mandates FORCE ROW LEVEL SECURITY;
CREATE POLICY own_mandates ON public.beni_processing_mandates TO beni_office_store
 USING(instance_id=public.beni_office_instance()) WITH CHECK(instance_id=public.beni_office_instance());
ALTER TABLE public.beni_processing_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.beni_processing_events FORCE ROW LEVEL SECURITY;
CREATE POLICY own_events ON public.beni_processing_events TO beni_office_store
 USING(instance_id=public.beni_office_instance()) WITH CHECK(instance_id=public.beni_office_instance());

CREATE FUNCTION public.beni_office_mandate(action text,a jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE inst uuid; binding text; row public.beni_processing_mandates; original jsonb;
BEGIN
  SELECT instance_id,kind INTO inst,binding FROM public.beni_office_credentials WHERE role_name=public.beni_office_caller();
  IF inst IS NULL THEN RAISE EXCEPTION 'OFFICE_IDENTITY_UNCONFIRMED' USING ERRCODE='42501'; END IF;
  IF jsonb_typeof(a) IS DISTINCT FROM 'object' OR a ?| ARRAY['text','content','token','office_id','instance_id','kancelarija_id'] THEN
    RAISE EXCEPTION 'MANDATE_INVALID_METADATA' USING ERRCODE='22023';
  END IF;
  IF action='status' THEN
    IF a - 'id' <> '{}'::jsonb THEN RAISE EXCEPTION 'MANDATE_INVALID_METADATA'; END IF;
    SELECT * INTO row FROM public.beni_processing_mandates WHERE id=(a->>'id')::uuid AND instance_id=inst;
    RETURN CASE WHEN row.id IS NULL THEN 'null'::jsonb ELSE to_jsonb(row)-'initial_request' END;
  END IF;
  IF binding<>'control' THEN RAISE EXCEPTION 'MANDATE_ISSUER_REQUIRED' USING ERRCODE='42501'; END IF;
  IF action='issue' THEN
    IF a - ARRAY['id','actor_id','matter_id','source_id','purpose','classification','operations','destinations','expires_at'] <> '{}'::jsonb
      OR (a->>'expires_at')::timestamptz<=clock_timestamp() THEN RAISE EXCEPTION 'MANDATE_INVALID_METADATA'; END IF;
    original=a;
    INSERT INTO public.beni_processing_mandates(id,instance_id,actor_id,matter_id,source_id,purpose,classification,operations,destinations,expires_at,initial_request)
      VALUES((a->>'id')::uuid,inst,(a->>'actor_id')::uuid,(a->>'matter_id')::uuid,(a->>'source_id')::uuid,
        a->>'purpose',a->>'classification',ARRAY(SELECT jsonb_array_elements_text(a->'operations')),a->'destinations',(a->>'expires_at')::timestamptz,original)
      ON CONFLICT(id) DO NOTHING RETURNING * INTO row;
    IF row.id IS NULL THEN
      SELECT * INTO row FROM public.beni_processing_mandates WHERE id=(a->>'id')::uuid AND instance_id=inst;
      IF row.id IS NULL OR row.initial_request<>original THEN RAISE EXCEPTION 'MANDATE_ISSUE_CONFLICT' USING ERRCODE='PT409'; END IF;
      RETURN to_jsonb(row)-'initial_request';
    END IF;
  ELSIF action IN ('revise','revoke') THEN
    IF (a - CASE WHEN action='revoke' THEN ARRAY['id','expected_revision'] ELSE ARRAY['id','expected_revision','operations','destinations','expires_at'] END) <> '{}'::jsonb
      OR (a->>'expected_revision')::bigint IS NULL THEN RAISE EXCEPTION 'MANDATE_INVALID_METADATA'; END IF;
    SELECT * INTO row FROM public.beni_processing_mandates WHERE id=(a->>'id')::uuid AND instance_id=inst FOR UPDATE;
    IF row.id IS NULL THEN RETURN 'null'::jsonb; END IF;
    IF action='revoke' AND NOT row.active THEN RETURN to_jsonb(row)-'initial_request'; END IF;
    IF NOT row.active OR row.revision<>(a->>'expected_revision')::bigint THEN RAISE EXCEPTION 'MANDATE_STALE_REVISION' USING ERRCODE='PT409'; END IF;
    IF action='revise' AND (a->>'expires_at')::timestamptz<=clock_timestamp() THEN RAISE EXCEPTION 'MANDATE_EXPIRED'; END IF;
    UPDATE public.beni_processing_mandates SET revision=revision+1,updated_at=clock_timestamp(),
      active=CASE WHEN action='revoke' THEN false ELSE active END,
      operations=CASE WHEN action='revise' THEN ARRAY(SELECT jsonb_array_elements_text(a->'operations')) ELSE operations END,
      destinations=CASE WHEN action='revise' THEN a->'destinations' ELSE destinations END,
      expires_at=CASE WHEN action='revise' THEN (a->>'expires_at')::timestamptz ELSE expires_at END
      WHERE id=row.id AND instance_id=inst AND revision=(a->>'expected_revision')::bigint RETURNING * INTO row;
    IF row.id IS NULL THEN RAISE EXCEPTION 'MANDATE_STALE_REVISION' USING ERRCODE='PT409'; END IF;
  ELSE RAISE EXCEPTION 'MANDATE_UNKNOWN_ACTION' USING ERRCODE='22023';
  END IF;
  INSERT INTO public.beni_processing_events(mandate_id,instance_id,revision,actor_id,operation)
    VALUES(row.id,inst,row.revision,row.actor_id,action);
  RETURN to_jsonb(row)-'initial_request';
END $$;

ALTER TABLE public.beni_office_instances OWNER TO beni_office_store;
ALTER TABLE public.beni_office_credentials OWNER TO beni_office_store;
ALTER TABLE public.beni_processing_mandates OWNER TO beni_office_store;
ALTER TABLE public.beni_processing_events OWNER TO beni_office_store;
ALTER FUNCTION public.beni_office_caller() OWNER TO beni_office_store;
ALTER FUNCTION public.beni_office_instance() OWNER TO beni_office_store;
ALTER FUNCTION public.beni_office_mandate(text,jsonb) OWNER TO beni_office_store;
REVOKE ALL ON TABLE public.beni_office_instances,public.beni_office_credentials,public.beni_processing_mandates,public.beni_processing_events FROM PUBLIC,anon,authenticated,service_role;
REVOKE ALL ON FUNCTION public.beni_office_caller() FROM PUBLIC,anon,authenticated,service_role;
REVOKE ALL ON FUNCTION public.beni_office_instance() FROM PUBLIC,anon,authenticated,service_role;
REVOKE ALL ON FUNCTION public.beni_office_mandate(text,jsonb) FROM PUBLIC,anon,authenticated,service_role;
GRANT USAGE ON SCHEMA public TO beni_office_store,beni_office_control,beni_office_worker;
GRANT EXECUTE ON FUNCTION public.beni_office_mandate(text,jsonb) TO beni_office_control,beni_office_worker;
-- Only the schema/configuration operator provisions immutable role bindings.
DO $$ BEGIN EXECUTE format('GRANT SELECT,INSERT,UPDATE ON public.beni_office_instances,public.beni_office_credentials TO %I',current_user); END $$;
REVOKE CREATE ON SCHEMA public FROM beni_office_store;
DO $$ BEGIN EXECUTE format('REVOKE beni_office_store FROM %I',current_user); END $$;
COMMIT;
