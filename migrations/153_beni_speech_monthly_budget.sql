-- S17 Beni speech character budget: additive SOURCE / LAB qualification only.
-- Production application of this NEW DDL is NOT approved by source publication.
-- This exact file owns its one transaction, explicit timeouts and postconditions.
-- No startup auto-migration, generic db push, changes to151/152, billing, or old policies.
-- One application-global aggregate per CALENDAR month in Europe/Berlin.
-- No user identity, text, document reference, audio, or provider key is stored.

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

DO $beni_speech_budget_preflight$
DECLARE role_name text;
BEGIN
    IF current_user <> 'postgres' THEN
        RAISE EXCEPTION '153_PREFLIGHT: reviewed postgres migration operator required'
            USING ERRCODE = '55000';
    END IF;
    FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF pg_catalog.to_regrole(role_name) IS NULL THEN
            RAISE EXCEPTION '153_PREFLIGHT: required role missing: %', role_name
                USING ERRCODE = '55000';
        END IF;
    END LOOP;
    IF NOT pg_catalog.has_schema_privilege('service_role', 'public', 'USAGE') THEN
        RAISE EXCEPTION '153_PREFLIGHT: existing server schema access is unavailable'
            USING ERRCODE = '55000';
    END IF;
    IF pg_catalog.to_regclass('public.beni_speech_monthly_budget') IS NOT NULL
       OR pg_catalog.to_regclass('public.beni_speech_monthly_budget_pkey') IS NOT NULL
       OR EXISTS (
            SELECT 1 FROM pg_catalog.pg_proc AS p
            JOIN pg_catalog.pg_namespace AS n ON n.oid = p.pronamespace
            WHERE n.nspname = 'public' AND p.proname = 'beni_reserve_speech_characters'
       ) THEN
        RAISE EXCEPTION '153_PREFLIGHT: budget objects are not the reviewed absent state'
            USING ERRCODE = '55000';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_timezone_names WHERE name = 'Europe/Berlin') THEN
        RAISE EXCEPTION '153_PREFLIGHT: required calendar timezone is unavailable'
            USING ERRCODE = '55000';
    END IF;
END
$beni_speech_budget_preflight$;

CREATE TABLE public.beni_speech_monthly_budget (
    period date PRIMARY KEY CHECK (
        pg_catalog.isfinite(period)
        AND pg_catalog.date_part('day', period::timestamp without time zone) = 1
    ),
    used_characters integer NOT NULL DEFAULT 0 CHECK (used_characters BETWEEN 0 AND 300000)
);
ALTER TABLE public.beni_speech_monthly_budget OWNER TO postgres;
ALTER TABLE public.beni_speech_monthly_budget ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.beni_speech_monthly_budget FROM PUBLIC, anon, authenticated, service_role;
COMMENT ON TABLE public.beni_speech_monthly_budget IS
 'Global reserved Beni source Unicode code points including spaces/newlines, by database-derived Europe/Berlin calendar month. Conservative reservations survive uncertain outcomes; no refunds, content, identities, billing or direct application table access.';

CREATE FUNCTION public.beni_reserve_speech_characters(p_characters integer)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
SET lock_timeout = '3s'
AS $$
DECLARE
    v_period date;
    v_used integer;
BEGIN
    -- PostgREST establishes the caller with SET LOCAL ROLE. SECURITY DEFINER
    -- changes current_user, so check the actual session role setting instead.
    -- No auth.uid() is expected for the existing server service-key contract.
    IF pg_catalog.current_setting('role', true) IS DISTINCT FROM 'service_role' THEN
        RAISE EXCEPTION 'BENI_SPEECH_BUDGET: server role required'
            USING ERRCODE = '42501';
    END IF;
    IF p_characters IS NULL OR p_characters < 1 OR p_characters > 400 THEN
        RAISE EXCEPTION 'BENI_SPEECH_BUDGET: reservation must be 1..400 characters'
            USING ERRCODE = '22023';
    END IF;
    -- Fixed once at this reservation decision. No client-supplied month,
    -- limit, user or clock; no destructive reset or scheduler is required.
    v_period := pg_catalog.date_trunc('month',
        pg_catalog.clock_timestamp() AT TIME ZONE 'Europe/Berlin')::date;

    INSERT INTO public.beni_speech_monthly_budget AS budget (period, used_characters)
    VALUES (v_period, p_characters)
    ON CONFLICT (period) DO UPDATE
       SET used_characters = budget.used_characters + EXCLUDED.used_characters
     WHERE budget.used_characters <= 300000 - EXCLUDED.used_characters
    RETURNING used_characters INTO v_used;

    IF NOT FOUND THEN
        -- The conflict path locked the current monthly row before deciding.
        -- Rejected reservations do not mutate it. Only this function may write
        -- for the application, and its successful updates only increase usage.
        SELECT used_characters INTO STRICT v_used
        FROM public.beni_speech_monthly_budget WHERE period = v_period;
        RETURN pg_catalog.jsonb_build_object(
            'allowed', false, 'period', pg_catalog.to_char(v_period, 'YYYY-MM'),
            'used_characters', v_used, 'reserved_characters', 0,
            'limit', 300000, 'remaining', 300000 - v_used);
    END IF;
    RETURN pg_catalog.jsonb_build_object(
        'allowed', true, 'period', pg_catalog.to_char(v_period, 'YYYY-MM'),
        'used_characters', v_used, 'reserved_characters', p_characters,
        'limit', 300000, 'remaining', 300000 - v_used);
END;
$$;
ALTER FUNCTION public.beni_reserve_speech_characters(integer) OWNER TO postgres;
REVOKE ALL ON FUNCTION public.beni_reserve_speech_characters(integer) FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION public.beni_reserve_speech_characters(integer) TO service_role;
COMMENT ON FUNCTION public.beni_reserve_speech_characters(integer) IS
 'Server-only atomic weighted pre-provider reservation, fixed global300000 Unicode source code points per Europe/Berlin calendar month. An unknown result is retained, never retried or refunded automatically.';

DO $beni_speech_budget_postconditions$
DECLARE
    v_table oid := 'public.beni_speech_monthly_budget'::regclass;
    v_function oid := 'public.beni_reserve_speech_characters(integer)'::regprocedure;
    v_service oid := 'service_role'::regrole;
    privilege_name text;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_class
                   WHERE oid = v_table AND relkind = 'r' AND relrowsecurity
                     AND relowner = 'postgres'::regrole) THEN
        RAISE EXCEPTION '153_POSTCONDITION: budget owner/RLS mismatch';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_policy WHERE polrelid = v_table)
       OR EXISTS (
            SELECT 1 FROM pg_catalog.pg_class AS c,
            LATERAL pg_catalog.aclexplode(COALESCE(c.relacl, pg_catalog.acldefault('r', c.relowner))) AS a
            WHERE c.oid = v_table AND a.grantee <> c.relowner
       ) THEN
        RAISE EXCEPTION '153_POSTCONDITION: unexpected budget table policy/default grant';
    END IF;
    FOREACH privilege_name IN ARRAY ARRAY['SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER'] LOOP
        IF pg_catalog.has_table_privilege('service_role', v_table, privilege_name)
           OR pg_catalog.has_table_privilege('anon', v_table, privilege_name)
           OR pg_catalog.has_table_privilege('authenticated', v_table, privilege_name) THEN
            RAISE EXCEPTION '153_POSTCONDITION: direct budget table access is not allowed';
        END IF;
    END LOOP;
    IF NOT EXISTS (
        SELECT 1 FROM pg_catalog.pg_proc
        WHERE oid = v_function AND proowner = 'postgres'::regrole AND prosecdef
          AND proconfig = ARRAY['search_path=pg_catalog, public','lock_timeout=3s']::text[]
    ) OR EXISTS (
        SELECT 1 FROM pg_catalog.pg_proc AS p,
        LATERAL pg_catalog.aclexplode(COALESCE(p.proacl, pg_catalog.acldefault('f', p.proowner))) AS a
        WHERE p.oid = v_function
          AND (a.grantee NOT IN (p.proowner, v_service) OR a.privilege_type <> 'EXECUTE' OR a.is_grantable)
    ) OR NOT pg_catalog.has_function_privilege('service_role', v_function, 'EXECUTE')
      OR pg_catalog.has_function_privilege('anon', v_function, 'EXECUTE')
      OR pg_catalog.has_function_privilege('authenticated', v_function, 'EXECUTE') THEN
        RAISE EXCEPTION '153_POSTCONDITION: budget function owner/config/privilege mismatch';
    END IF;
END
$beni_speech_budget_postconditions$;
NOTIFY pgrst, 'reload schema';
COMMIT;
