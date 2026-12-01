-- S17 pending preparation/publication source only. No approval objects.
-- Execute only through the exact release bundle, which owns BEGIN/COMMIT,
-- lock_timeout and statement_timeout. No application startup migration.
-- Extracted from the immutable N07 proposal, SHA-256:
-- 23a7831f8ceb09428868afb7242af4253e156cc77a5f3c6d2a809631f1bbef00
-- The existing source trigger semantics are retained for the later scoped
-- ownership/race gates; this source alone is not their verification.

DO $n06_pending_preflight$
DECLARE
    requirement record;
    privilege_requirement record;
    relation_oid oid;
    relation_kind text;
    relation_owner_oid oid;
    relation_rls boolean;
    existing_names text;
BEGIN
    -- Validate the real baseline, not a successful bootstrap assumption.
    FOR requirement IN
        SELECT * FROM (VALUES
            ('predmeti', 'id', 'uuid'),
            ('predmeti', 'user_id', 'uuid'),
            ('predmeti', 'naziv', 'text'),
            ('predmeti', 'tip', 'text'),
            ('predmeti', 'status', 'text'),
            ('predmeti', 'tuzilac', 'text'),
            ('predmeti', 'tuzeni', 'text'),
            ('predmeti', 'opis', 'text'),
            ('predmet_dokumenti', 'id', 'uuid'),
            ('predmet_dokumenti', 'predmet_id', 'uuid'),
            ('predmet_dokumenti', 'user_id', 'uuid'),
            ('predmet_dokumenti', 'naziv_fajla', 'text'),
            ('predmet_dokumenti', 'redni_broj', 'int4'),
            ('predmet_dokumenti', 'velicina_kb', 'int4'),
            ('predmet_dokumenti', 'tekst_sadrzaj', 'text'),
            ('predmet_dokumenti', 'source_intake_job_id', 'uuid'),
            ('predmet_dokumenti', 'source_intake_job_segment_id', 'uuid'),
            ('intake_jobs', 'id', 'uuid'),
            ('intake_jobs', 'uploaded_by', 'text'),
            ('intake_documents', 'id', 'uuid'),
            ('intake_documents', 'intake_job_id', 'uuid'),
            ('intake_job_segments', 'id', 'uuid'),
            ('intake_job_segments', 'intake_job_id', 'uuid'),
            ('intake_job_segments', 'document_id', 'uuid'),
            ('extracted_entities', 'id', 'uuid'),
            ('extracted_entities', 'document_id', 'uuid'),
            ('extracted_entities', 'entity_type', 'text'),
            ('extracted_entities', 'value', 'text'),
            ('extracted_entities', 'corrected_value', 'text'),
            ('extracted_entities', 'reviewed', 'bool'),
            ('staging_memory', 'id', 'uuid'),
            ('staging_memory', 'user_id', 'text'),
            ('staging_memory', 'kancelarija_id', 'uuid'),
            ('staging_memory', 'predmet_id', 'text'),
            ('staging_memory', 'tip', 'text'),
            ('staging_memory', 'naziv', 'text'),
            ('staging_memory', 'tekst', 'text'),
            ('staging_memory', 'status', 'text'),
            ('staging_memory', 'confidence_score', 'numeric'),
            ('staging_memory', 'quality_detail', 'jsonb')
        ) AS required(table_name, column_name, type_name)
    LOOP
        relation_oid := pg_catalog.to_regclass('public.' || requirement.table_name);
        SELECT c.relkind::text, c.relowner, c.relrowsecurity
          INTO relation_kind, relation_owner_oid, relation_rls
          FROM pg_catalog.pg_class AS c WHERE c.oid = relation_oid;
        IF relation_oid IS NULL OR relation_kind IS DISTINCT FROM 'r' THEN
            RAISE EXCEPTION '152 prerequisite relation is missing or not a table: public.%', requirement.table_name
                USING ERRCODE = '55000';
        END IF;
        IF relation_owner_oid IS DISTINCT FROM pg_catalog.to_regrole('postgres')::oid
           OR relation_rls IS DISTINCT FROM true THEN
            RAISE EXCEPTION '152 prerequisite owner/RLS mismatch: public.%', requirement.table_name
                USING ERRCODE = '55000';
        END IF;
        IF NOT EXISTS (
            SELECT 1 FROM pg_catalog.pg_attribute AS a
             WHERE a.attrelid = relation_oid AND a.attnum > 0 AND NOT a.attisdropped
               AND a.attname = requirement.column_name
               AND a.atttypid = pg_catalog.to_regtype('pg_catalog.' || requirement.type_name)::oid
        ) THEN
            RAISE EXCEPTION '152 prerequisite column missing or wrong type: public.%.% (expected %)',
                requirement.table_name, requirement.column_name, requirement.type_name
                USING ERRCODE = '55000';
        END IF;
    END LOOP;

    -- Existing server-side operations only. This check grants nothing and
    -- never asks for broad DELETE/TRUNCATE or client-table access.
    IF pg_catalog.to_regrole('service_role') IS NULL THEN
        RAISE EXCEPTION '152 prerequisite service_role is missing'
            USING ERRCODE = '55000';
    END IF;
    FOR privilege_requirement IN
        SELECT * FROM (VALUES
            ('predmeti', 'SELECT'),
            ('predmeti', 'UPDATE'),
            ('predmet_dokumenti', 'SELECT'),
            ('intake_jobs', 'SELECT'),
            ('intake_documents', 'SELECT'),
            ('intake_job_segments', 'SELECT'),
            ('extracted_entities', 'SELECT'),
            ('staging_memory', 'SELECT'),
            ('staging_memory', 'INSERT'),
            ('staging_memory', 'UPDATE')
        ) AS required_privileges(table_name, operation)
    LOOP
        IF pg_catalog.has_table_privilege(
            'service_role', pg_catalog.to_regclass('public.' || privilege_requirement.table_name),
            privilege_requirement.operation
        ) IS DISTINCT FROM true THEN
            RAISE EXCEPTION '152 prerequisite service_role privilege missing: public.% %',
                privilege_requirement.table_name, privilege_requirement.operation
                USING ERRCODE = '55000';
        END IF;
    END LOOP;

    -- Fresh-object contract: reject partial, unknown or already-applied state.
    -- Plain CREATE/ADD below also fails on a concurrent conflicting creation;
    -- no existing function, trigger, constraint or column is overwritten.
    IF EXISTS (
        SELECT 1 FROM pg_catalog.pg_attribute AS a
         WHERE a.attrelid = 'public.predmeti'::regclass
           AND a.attname = 'n06_source_revision' AND a.attnum > 0 AND NOT a.attisdropped
    ) THEN
        RAISE EXCEPTION '152 requires n06_source_revision to be absent before application'
            USING ERRCODE = '55000';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_catalog.pg_constraint AS c
         WHERE c.conrelid = 'public.predmeti'::regclass
           AND c.conname = 'predmeti_n06_source_revision_nonnegative'
    ) THEN
        RAISE EXCEPTION '152 requires its source-revision constraint to be absent before application'
            USING ERRCODE = '55000';
    END IF;
    SELECT string_agg(p.proname, ', ' ORDER BY p.proname) INTO existing_names
      FROM pg_catalog.pg_proc AS p
      JOIN pg_catalog.pg_namespace AS n ON n.oid = p.pronamespace
     WHERE n.nspname = 'public' AND p.proname IN (
        'n06_increment_source_revision', 'n06_predmeti_source_revision_before_update',
        'n06_bump_relevant_source_rows', 'n06_publish_client_reply_if_current');
    IF existing_names IS NOT NULL THEN
        RAISE EXCEPTION '152 requires new function names to be absent: %', existing_names
            USING ERRCODE = '55000';
    END IF;
    SELECT string_agg(t.tgname, ', ' ORDER BY t.tgname) INTO existing_names
      FROM pg_catalog.pg_trigger AS t
      JOIN pg_catalog.pg_class AS c ON c.oid = t.tgrelid
      JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public' AND NOT t.tgisinternal AND t.tgname IN (
        'n06_predmeti_source_revision_before_update', 'n06_predmet_dokumenti_revision',
        'n06_extracted_entities_revision', 'n06_intake_jobs_revision',
        'n06_intake_documents_revision', 'n06_intake_job_segments_revision');
    IF existing_names IS NOT NULL THEN
        RAISE EXCEPTION '152 requires new trigger names to be absent: %', existing_names
            USING ERRCODE = '55000';
    END IF;
END;
$n06_pending_preflight$;

ALTER TABLE public.predmeti
    ADD COLUMN n06_source_revision bigint NOT NULL DEFAULT 0;

ALTER TABLE public.predmeti
    ADD CONSTRAINT predmeti_n06_source_revision_nonnegative
    CHECK (n06_source_revision >= 0) NOT VALID;

ALTER TABLE public.predmeti
    VALIDATE CONSTRAINT predmeti_n06_source_revision_nonnegative;

-- This is intentionally a tiny privileged helper: it can only increment the
-- revision for an existing matter. Fixed search_path, no dynamic SQL, and no
-- client EXECUTE grant. It is called by the source-table trigger below.
CREATE FUNCTION public.n06_increment_source_revision(p_matter_id uuid)
RETURNS void
LANGUAGE sql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    UPDATE public.predmeti
       SET n06_source_revision = n06_source_revision + 1
     WHERE id = p_matter_id
$$;

REVOKE ALL ON FUNCTION public.n06_increment_source_revision(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.n06_increment_source_revision(uuid) FROM anon, authenticated, service_role;

-- N06 reads these matter fields into its server-side snapshot. Preserve any
-- direct caller-supplied value for the revision column only on the nested
-- helper UPDATE; direct writes cannot forge/reset the monotonic counter.
CREATE FUNCTION public.n06_predmeti_source_revision_before_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
    IF pg_trigger_depth() > 1 THEN
        RETURN NEW;
    END IF;

    IF ROW(NEW.user_id, NEW.naziv, NEW.tip, NEW.status, NEW.tuzilac, NEW.tuzeni, NEW.opis)
       IS DISTINCT FROM
       ROW(OLD.user_id, OLD.naziv, OLD.tip, OLD.status, OLD.tuzilac, OLD.tuzeni, OLD.opis) THEN
        NEW.n06_source_revision := OLD.n06_source_revision + 1;
    ELSE
        NEW.n06_source_revision := OLD.n06_source_revision;
    END IF;
    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION public.n06_predmeti_source_revision_before_update() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.n06_predmeti_source_revision_before_update() FROM anon, authenticated, service_role;

CREATE TRIGGER n06_predmeti_source_revision_before_update
BEFORE UPDATE ON public.predmeti
FOR EACH ROW EXECUTE FUNCTION public.n06_predmeti_source_revision_before_update();

-- Tracks only the rows/columns consumed by routers.multi_agent._kontekst_predmeta
-- in n06_snimak mode: matter identity/context, case-document identity/metadata/
-- text/lineage, and the linked intake correction chain. Irrelevant status or
-- office-wide changes do not invalidate every N06 draft.
CREATE FUNCTION public.n06_bump_relevant_source_rows()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
    v_old jsonb;
    v_new jsonb;
    v_matter_id uuid;
    v_job_id uuid;
    v_document_id uuid;
    v_segment_id uuid;
    v_ids uuid[] := ARRAY[]::uuid[];
    v_changed boolean := true;
BEGIN
    IF TG_OP <> 'INSERT' THEN v_old := to_jsonb(OLD); END IF;
    IF TG_OP <> 'DELETE' THEN v_new := to_jsonb(NEW); END IF;

    IF TG_TABLE_NAME = 'predmet_dokumenti' THEN
        IF TG_OP = 'UPDATE' THEN
            v_changed := ROW(v_old->>'id', v_old->>'predmet_id', v_old->>'user_id',
                             v_old->>'naziv_fajla', v_old->>'redni_broj', v_old->>'velicina_kb',
                             v_old->>'tekst_sadrzaj', v_old->>'source_intake_job_id',
                             v_old->>'source_intake_job_segment_id')
                          IS DISTINCT FROM
                          ROW(v_new->>'id', v_new->>'predmet_id', v_new->>'user_id',
                             v_new->>'naziv_fajla', v_new->>'redni_broj', v_new->>'velicina_kb',
                             v_new->>'tekst_sadrzaj', v_new->>'source_intake_job_id',
                             v_new->>'source_intake_job_segment_id');
        END IF;
        IF v_changed THEN
            IF v_old IS NOT NULL THEN v_ids := array_append(v_ids, NULLIF(v_old->>'predmet_id', '')::uuid); END IF;
            IF v_new IS NOT NULL THEN v_ids := array_append(v_ids, NULLIF(v_new->>'predmet_id', '')::uuid); END IF;
        END IF;
    ELSIF TG_TABLE_NAME = 'predmeti' THEN
        -- Matter fields are incremented in the BEFORE trigger above.
        IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
        RETURN NEW;
    ELSIF TG_TABLE_NAME = 'extracted_entities' THEN
        IF TG_OP = 'UPDATE' THEN
            v_changed := ROW(v_old->>'id', v_old->>'document_id', v_old->>'entity_type',
                             v_old->>'value', v_old->>'corrected_value', v_old->>'reviewed')
                          IS DISTINCT FROM
                          ROW(v_new->>'id', v_new->>'document_id', v_new->>'entity_type',
                             v_new->>'value', v_new->>'corrected_value', v_new->>'reviewed');
        END IF;
        IF v_changed THEN
            FOR v_document_id IN
                SELECT DISTINCT document_id FROM unnest(ARRAY[
                    CASE WHEN v_old IS NOT NULL THEN NULLIF(v_old->>'document_id', '')::uuid END,
                    CASE WHEN v_new IS NOT NULL THEN NULLIF(v_new->>'document_id', '')::uuid END
                ]) AS entity_documents(document_id) WHERE document_id IS NOT NULL
            LOOP
                SELECT d.intake_job_id INTO v_job_id
                  FROM public.intake_documents AS d WHERE d.id = v_document_id;
                FOR v_matter_id IN
                    SELECT DISTINCT pd.predmet_id
                      FROM public.predmet_dokumenti AS pd
                      LEFT JOIN public.intake_job_segments AS s
                        ON s.id = pd.source_intake_job_segment_id
                     WHERE (v_job_id IS NOT NULL AND (pd.source_intake_job_id = v_job_id OR s.intake_job_id = v_job_id))
                        OR s.document_id = v_document_id
                     ORDER BY pd.predmet_id
                LOOP
                    PERFORM public.n06_increment_source_revision(v_matter_id);
                END LOOP;
            END LOOP;
        END IF;
    ELSIF TG_TABLE_NAME IN ('intake_jobs', 'intake_documents', 'intake_job_segments') THEN
        IF TG_OP = 'UPDATE' THEN
            IF TG_TABLE_NAME = 'intake_jobs' THEN
                v_changed := ROW(v_old->>'id', v_old->>'uploaded_by') IS DISTINCT FROM
                             ROW(v_new->>'id', v_new->>'uploaded_by');
            ELSIF TG_TABLE_NAME = 'intake_documents' THEN
                v_changed := ROW(v_old->>'id', v_old->>'intake_job_id') IS DISTINCT FROM
                             ROW(v_new->>'id', v_new->>'intake_job_id');
            ELSE
                v_changed := ROW(v_old->>'id', v_old->>'intake_job_id', v_old->>'document_id') IS DISTINCT FROM
                             ROW(v_new->>'id', v_new->>'intake_job_id', v_new->>'document_id');
            END IF;
        END IF;
        IF v_changed THEN
            FOR v_new IN
                SELECT x FROM (VALUES (v_old), (v_new)) AS source_rows(x) WHERE x IS NOT NULL
            LOOP
                v_job_id := CASE WHEN TG_TABLE_NAME = 'intake_jobs' THEN NULLIF(v_new->>'id', '')::uuid
                                 ELSE NULLIF(v_new->>'intake_job_id', '')::uuid END;
                v_document_id := CASE WHEN TG_TABLE_NAME = 'intake_documents'
                                      THEN NULLIF(v_new->>'id', '')::uuid
                                      WHEN TG_TABLE_NAME = 'intake_job_segments'
                                      THEN NULLIF(v_new->>'document_id', '')::uuid
                                      ELSE NULL END;
                v_segment_id := CASE WHEN TG_TABLE_NAME = 'intake_job_segments'
                                     THEN NULLIF(v_new->>'id', '')::uuid ELSE NULL END;
                FOR v_matter_id IN
                    SELECT DISTINCT pd.predmet_id
                      FROM public.predmet_dokumenti AS pd
                      LEFT JOIN public.intake_job_segments AS s
                        ON s.id = pd.source_intake_job_segment_id
                     WHERE (v_job_id IS NOT NULL AND (pd.source_intake_job_id = v_job_id OR s.intake_job_id = v_job_id))
                        OR (v_document_id IS NOT NULL AND s.document_id = v_document_id)
                        OR (v_segment_id IS NOT NULL AND pd.source_intake_job_segment_id = v_segment_id)
                     ORDER BY pd.predmet_id
                LOOP
                    PERFORM public.n06_increment_source_revision(v_matter_id);
                END LOOP;
            END LOOP;
        END IF;
    END IF;

    FOR v_matter_id IN
        SELECT DISTINCT x FROM unnest(v_ids) AS matter_ids(x)
         WHERE x IS NOT NULL ORDER BY x
    LOOP
        PERFORM public.n06_increment_source_revision(v_matter_id);
    END LOOP;

    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION public.n06_bump_relevant_source_rows() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.n06_bump_relevant_source_rows() FROM anon, authenticated, service_role;

CREATE TRIGGER n06_predmet_dokumenti_revision AFTER INSERT OR UPDATE OR DELETE ON public.predmet_dokumenti
FOR EACH ROW EXECUTE FUNCTION public.n06_bump_relevant_source_rows();
CREATE TRIGGER n06_extracted_entities_revision AFTER INSERT OR UPDATE OR DELETE ON public.extracted_entities
FOR EACH ROW EXECUTE FUNCTION public.n06_bump_relevant_source_rows();
CREATE TRIGGER n06_intake_jobs_revision AFTER INSERT OR UPDATE OR DELETE ON public.intake_jobs
FOR EACH ROW EXECUTE FUNCTION public.n06_bump_relevant_source_rows();
CREATE TRIGGER n06_intake_documents_revision AFTER INSERT OR UPDATE OR DELETE ON public.intake_documents
FOR EACH ROW EXECUTE FUNCTION public.n06_bump_relevant_source_rows();
CREATE TRIGGER n06_intake_job_segments_revision AFTER INSERT OR UPDATE OR DELETE ON public.intake_job_segments
FOR EACH ROW EXECUTE FUNCTION public.n06_bump_relevant_source_rows();

-- Short, source-ordered publication transaction. The parent row lock is the
-- linearization point: source triggers serialize on the same matter row.
CREATE FUNCTION public.n06_publish_client_reply_if_current(
    p_actor_id uuid,
    p_predmet_id uuid,
    p_expected_source_revision bigint,
    p_staging_row jsonb
)
RETURNS TABLE(outcome text, staging_id uuid)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public
AS $$
DECLARE
    v_owner uuid;
    v_revision bigint;
    v_id uuid;
BEGIN
    SELECT p.user_id, p.n06_source_revision INTO v_owner, v_revision
      FROM public.predmeti AS p WHERE p.id = p_predmet_id FOR UPDATE;
    IF NOT FOUND OR v_owner IS DISTINCT FROM p_actor_id THEN
        RETURN QUERY SELECT 'not_authorized'::text, NULL::uuid; RETURN;
    END IF;
    IF v_revision IS DISTINCT FROM p_expected_source_revision
       OR (p_staging_row #>> '{quality_detail,n06_client_reply,izvori,source_revision}')
          IS DISTINCT FROM p_expected_source_revision::text
       OR (p_staging_row #>> '{quality_detail,n06_client_reply,izvori,predmet_id}')
          IS DISTINCT FROM p_predmet_id::text
       OR (p_staging_row->>'user_id') IS DISTINCT FROM p_actor_id::text
       OR (p_staging_row->>'predmet_id') IS DISTINCT FROM p_predmet_id::text
       OR (p_staging_row->>'tip') IS DISTINCT FROM 'odgovor_klijentu'
       OR (p_staging_row->>'status') IS DISTINCT FROM 'pending'
       OR jsonb_typeof(p_staging_row->'quality_detail') IS DISTINCT FROM 'object' THEN
        RETURN QUERY SELECT 'source_changed'::text, NULL::uuid; RETURN;
    END IF;

    INSERT INTO public.staging_memory
        (user_id, kancelarija_id, predmet_id, tip, naziv, tekst, status, confidence_score, quality_detail)
    VALUES
        (p_actor_id::text,
         NULLIF(p_staging_row->>'kancelarija_id', '')::uuid,
         p_predmet_id::text,
         'odgovor_klijentu',
         COALESCE(p_staging_row->>'naziv', ''),
         COALESCE(p_staging_row->>'tekst', ''),
         'pending',
         COALESCE(NULLIF(p_staging_row->>'confidence_score', '')::numeric, 0),
         p_staging_row->'quality_detail')
    RETURNING id INTO v_id;

    RETURN QUERY SELECT 'published'::text, v_id;
END;
$$;

REVOKE ALL ON FUNCTION public.n06_publish_client_reply_if_current(uuid, uuid, bigint, jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.n06_publish_client_reply_if_current(uuid, uuid, bigint, jsonb) TO service_role;
