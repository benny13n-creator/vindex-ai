-- S17 pending preparation/publication source only. No approval objects.
-- Execute only through the exact release bundle, which owns BEGIN/COMMIT,
-- lock_timeout and statement_timeout. No application startup migration.
-- Extracted from the immutable N07 proposal, SHA-256:
-- 23a7831f8ceb09428868afb7242af4253e156cc77a5f3c6d2a809631f1bbef00
-- R4: native RED showed a foreign-owned document could invalidate another
-- matter. Source influence now follows the same owned, exact lineage read by
-- the application, including valid OLD links lost by a change. This source
-- alone is not a database verification; the immutable historical source stays.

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
            ('staging_memory', 'quality_detail', 'jsonb'),
            ('staging_memory', 'is_lawyer_approved', 'bool'),
            ('staging_memory', 'approved_by', 'text'),
            ('staging_memory', 'approved_at', 'timestamptz'),
            ('staging_memory', 'pinecone_indexed', 'bool'),
            ('staging_memory', 'pinecone_namespace', 'text')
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

    -- Core PostgreSQL hash functions only; no extension installation or
    -- content-bearing lookup is a prerequisite for the record invariant.
    IF pg_catalog.to_regprocedure('pg_catalog.sha256(bytea)') IS NULL
       OR pg_catalog.to_regprocedure('pg_catalog.convert_to(text,name)') IS NULL
       OR pg_catalog.to_regprocedure('pg_catalog.encode(bytea,text)') IS NULL THEN
        RAISE EXCEPTION '152 requires native PostgreSQL UTF-8 SHA-256 functions'
            USING ERRCODE = '55000';
    END IF;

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
        'n06_bump_relevant_source_rows', 'n06_publish_client_reply_if_current',
        'n06_guard_pending_workpack_row');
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
        'n06_intake_documents_revision', 'n06_intake_job_segments_revision',
        'n06_pending_workpack_row');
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
    v_old_id uuid;
    v_new_id uuid;
    v_matter_id uuid;
    v_job_ids uuid[] := ARRAY[]::uuid[];
    v_document_ids uuid[] := ARRAY[]::uuid[];
    v_segment_ids uuid[] := ARRAY[]::uuid[];
    v_ids uuid[] := ARRAY[]::uuid[];
    v_side_ids uuid[];
    v_side integer;
    v_side_row jsonb;
    v_changed boolean := true;
BEGIN
    IF TG_OP <> 'INSERT' THEN v_old := to_jsonb(OLD); END IF;
    IF TG_OP <> 'DELETE' THEN v_new := to_jsonb(NEW); END IF;
    v_old_id := NULLIF(v_old->>'id', '')::uuid;
    v_new_id := NULLIF(v_new->>'id', '')::uuid;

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
            -- An owned case document is itself a source even without N05
            -- lineage. Preserve both a legitimate removal and a new source;
            -- a foreign user cannot influence a matter by claiming its ID.
            SELECT ARRAY(
                SELECT DISTINCT m.id
                  FROM (VALUES (v_old), (v_new)) AS source_rows(payload)
                  JOIN public.predmeti AS m
                    ON m.id = NULLIF(payload->>'predmet_id', '')::uuid
                   AND m.user_id = NULLIF(payload->>'user_id', '')::uuid
                 WHERE payload IS NOT NULL ORDER BY m.id
            ) INTO v_ids;
        END IF;
    ELSIF TG_TABLE_NAME = 'predmeti' THEN
        -- Matter fields are incremented in the BEFORE trigger above.
        IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
        RETURN NEW;
    ELSIF TG_TABLE_NAME IN ('extracted_entities', 'intake_jobs', 'intake_documents', 'intake_job_segments') THEN
        IF TG_OP = 'UPDATE' AND TG_TABLE_NAME = 'extracted_entities' THEN
            v_changed := ROW(v_old->>'id', v_old->>'document_id', v_old->>'entity_type',
                             v_old->>'value', v_old->>'corrected_value', v_old->>'reviewed')
                          IS DISTINCT FROM
                          ROW(v_new->>'id', v_new->>'document_id', v_new->>'entity_type',
                             v_new->>'value', v_new->>'corrected_value', v_new->>'reviewed');
        ELSIF TG_OP = 'UPDATE' AND TG_TABLE_NAME = 'intake_jobs' THEN
            v_changed := ROW(v_old->>'id', v_old->>'uploaded_by') IS DISTINCT FROM
                         ROW(v_new->>'id', v_new->>'uploaded_by');
        ELSIF TG_OP = 'UPDATE' AND TG_TABLE_NAME = 'intake_documents' THEN
            v_changed := ROW(v_old->>'id', v_old->>'intake_job_id') IS DISTINCT FROM
                         ROW(v_new->>'id', v_new->>'intake_job_id');
        ELSIF TG_OP = 'UPDATE' THEN
            v_changed := ROW(v_old->>'id', v_old->>'intake_job_id', v_old->>'document_id') IS DISTINCT FROM
                         ROW(v_new->>'id', v_new->>'intake_job_id', v_new->>'document_id');
        END IF;
        IF v_changed THEN
            v_document_ids := ARRAY(
                SELECT DISTINCT id FROM unnest(ARRAY[
                    CASE WHEN TG_TABLE_NAME = 'intake_documents' THEN v_old_id ELSE NULLIF(v_old->>'document_id', '')::uuid END,
                    CASE WHEN TG_TABLE_NAME = 'intake_documents' THEN v_new_id ELSE NULLIF(v_new->>'document_id', '')::uuid END
                ]) AS changed_documents(id) WHERE id IS NOT NULL ORDER BY id);
            IF TG_TABLE_NAME = 'intake_jobs' THEN
                v_job_ids := ARRAY(
                    SELECT DISTINCT id FROM unnest(ARRAY[v_old_id, v_new_id]) AS changed_jobs(id)
                     WHERE id IS NOT NULL ORDER BY id);
            ELSIF TG_TABLE_NAME IN ('intake_documents', 'intake_job_segments') THEN
                v_job_ids := ARRAY(
                    SELECT DISTINCT id FROM unnest(ARRAY[
                        NULLIF(v_old->>'intake_job_id', '')::uuid,
                        NULLIF(v_new->>'intake_job_id', '')::uuid
                    ]) AS changed_jobs(id) WHERE id IS NOT NULL ORDER BY id);
            ELSE
                SELECT ARRAY(
                    SELECT DISTINCT d.intake_job_id FROM public.intake_documents AS d
                     WHERE d.id = ANY(v_document_ids) ORDER BY d.intake_job_id
                ) INTO v_job_ids;
            END IF;
            IF TG_TABLE_NAME = 'intake_job_segments' THEN
                v_segment_ids := ARRAY(
                    SELECT DISTINCT id FROM unnest(ARRAY[v_old_id, v_new_id]) AS changed_segments(id)
                     WHERE id IS NOT NULL ORDER BY id);
            END IF;

            -- Bound each graph view to the affected jobs. Overlay the changed
            -- row to reconstruct both sides after an owner/link move or a
            -- deletion. The missing side of INSERT/DELETE is intentionally
            -- evaluated too: fallback one-to-two/two-to-one changes validity.
            FOR v_side IN 0..1 LOOP
                v_side_row := CASE WHEN v_side = 0 THEN v_old ELSE v_new END;
                WITH job_graph AS (
                    SELECT j.id, j.uploaded_by FROM public.intake_jobs AS j
                     WHERE j.id = ANY(v_job_ids)
                       AND (TG_TABLE_NAME <> 'intake_jobs'
                            OR (j.id IS DISTINCT FROM v_old_id AND j.id IS DISTINCT FROM v_new_id))
                    UNION ALL
                    SELECT NULLIF(v_side_row->>'id', '')::uuid, v_side_row->>'uploaded_by'
                     WHERE TG_TABLE_NAME = 'intake_jobs' AND v_side_row IS NOT NULL
                ), document_graph AS (
                    SELECT d.id, d.intake_job_id FROM public.intake_documents AS d
                     WHERE d.intake_job_id = ANY(v_job_ids)
                       AND (TG_TABLE_NAME <> 'intake_documents'
                            OR (d.id IS DISTINCT FROM v_old_id AND d.id IS DISTINCT FROM v_new_id))
                    UNION ALL
                    SELECT NULLIF(v_side_row->>'id', '')::uuid, NULLIF(v_side_row->>'intake_job_id', '')::uuid
                     WHERE TG_TABLE_NAME = 'intake_documents' AND v_side_row IS NOT NULL
                ), segment_graph AS (
                    SELECT s.id, s.intake_job_id, s.document_id FROM public.intake_job_segments AS s
                     WHERE s.intake_job_id = ANY(v_job_ids)
                       AND (TG_TABLE_NAME <> 'intake_job_segments'
                            OR (s.id IS DISTINCT FROM v_old_id AND s.id IS DISTINCT FROM v_new_id))
                    UNION ALL
                    SELECT NULLIF(v_side_row->>'id', '')::uuid, NULLIF(v_side_row->>'intake_job_id', '')::uuid,
                           NULLIF(v_side_row->>'document_id', '')::uuid
                     WHERE TG_TABLE_NAME = 'intake_job_segments' AND v_side_row IS NOT NULL
                )
                SELECT COALESCE(array_agg(DISTINCT m.id ORDER BY m.id), ARRAY[]::uuid[])
                  INTO v_side_ids
                  FROM public.predmet_dokumenti AS pd
                  JOIN public.predmeti AS m ON m.id = pd.predmet_id AND m.user_id = pd.user_id
                  JOIN job_graph AS j ON j.id = pd.source_intake_job_id AND j.uploaded_by = m.user_id::text
                  LEFT JOIN segment_graph AS s
                    ON s.id = pd.source_intake_job_segment_id AND s.intake_job_id = j.id
                  JOIN document_graph AS d ON d.intake_job_id = j.id AND (
                       (pd.source_intake_job_segment_id IS NOT NULL AND s.document_id = d.id)
                       OR (pd.source_intake_job_segment_id IS NULL AND
                           (SELECT count(*) FROM document_graph AS fallback WHERE fallback.intake_job_id = j.id) = 1))
                 WHERE pd.source_intake_job_id = ANY(v_job_ids) AND (
                       TG_TABLE_NAME = 'intake_jobs'
                       OR (TG_TABLE_NAME = 'intake_documents' AND
                           (pd.source_intake_job_segment_id IS NULL OR d.id = ANY(v_document_ids)))
                       OR (TG_TABLE_NAME = 'intake_job_segments' AND pd.source_intake_job_segment_id = ANY(v_segment_ids))
                       OR (TG_TABLE_NAME = 'extracted_entities' AND d.id = ANY(v_document_ids)));
                v_ids := v_ids || v_side_ids;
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

-- R6 native RED: an old generic editor erased a new C result's source/history
-- metadata, and old generic approval marked another C result approved. This
-- record invariant covers only the three new workpacks, including OLD on an
-- UPDATE so removing the marker or changing type cannot evade it. It neither
-- chooses an actor nor authorizes a business action. Generic rows are unchanged.
CREATE FUNCTION public.n06_guard_pending_workpack_row()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public
AS $$
DECLARE
    v_old_protected boolean := false;
    v_meta_key text;
    v_rev_key text;
    v_sha_key text;
    v_nested_sha_key text;
    v_qd jsonb;
    v_meta jsonb;
    v_history jsonb;
    v_rev bigint;
    v_sha text;
    v_entry jsonb;
    v_entry_rev bigint;
    v_previous_history_rev bigint := 0;
    v_old_qd jsonb;
    v_old_meta jsonb;
    v_old_history jsonb;
    v_old_rev bigint;
    v_old_sha text;
    v_mutable_meta_keys text[];
BEGIN
    IF TG_OP = 'UPDATE' THEN
        v_old_protected := OLD.tip IN
            ('odgovor_klijentu', 'pregled_nalaza', 'pregled_sudskog_poziva');
    END IF;
    IF NOT v_old_protected AND NEW.tip NOT IN
        ('odgovor_klijentu', 'pregled_nalaza', 'pregled_sudskog_poziva') THEN
        RETURN NEW;
    END IF;

    IF TG_OP = 'UPDATE' THEN
        IF NEW.id IS DISTINCT FROM OLD.id
           OR NEW.user_id IS DISTINCT FROM OLD.user_id
           OR NEW.kancelarija_id IS DISTINCT FROM OLD.kancelarija_id
           OR NEW.predmet_id IS DISTINCT FROM OLD.predmet_id
           OR NEW.tip IS DISTINCT FROM OLD.tip THEN
            RAISE EXCEPTION 'S17_WORKPACK_INVARIANT: saved workpack identity cannot change'
                USING ERRCODE = '23514';
        END IF;
        -- A historical terminal record remains readable. A no-op is harmless;
        -- an old application cannot edit, approve again or demote that record.
        IF OLD.status IS DISTINCT FROM 'pending' THEN
            IF pg_catalog.to_jsonb(NEW) IS DISTINCT FROM pg_catalog.to_jsonb(OLD) THEN
                RAISE EXCEPTION 'S17_WORKPACK_INVARIANT: terminal workpack record is immutable'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END IF;
    END IF;

    IF (TG_OP = 'INSERT' AND NEW.status IS DISTINCT FROM 'pending')
       OR NEW.status NOT IN ('pending', 'rejected')
       OR NEW.is_lawyer_approved IS DISTINCT FROM false
       OR NEW.approved_by IS NOT NULL OR NEW.approved_at IS NOT NULL
       OR NEW.pinecone_indexed IS DISTINCT FROM false
       OR NEW.pinecone_namespace IS NOT NULL THEN
        RAISE EXCEPTION 'S17_WORKPACK_INVARIANT: new workpack approval and indexing are unavailable'
            USING ERRCODE = '23514';
    END IF;

    IF NEW.tip = 'odgovor_klijentu' THEN
        v_meta_key := 'n06_client_reply';
        v_rev_key := 'n06_rev';
        v_sha_key := 'n06_text_sha256';
        v_nested_sha_key := 'tekst_sha256';
        v_mutable_meta_keys := ARRAY['rev', 'tekst_sha256', 'odobrenje'];
    ELSIF NEW.tip = 'pregled_nalaza' THEN
        v_meta_key := 'expert_review';
        v_rev_key := 's05_rev';
        v_sha_key := 's05_sha256';
        v_nested_sha_key := 'sha256';
        v_mutable_meta_keys := ARRAY['rev', 'sha256'];
    ELSE
        v_meta_key := 'court_notice';
        v_rev_key := 's06_rev';
        v_sha_key := 's06_sha256';
        v_nested_sha_key := 'sha256';
        v_mutable_meta_keys := ARRAY['rev', 'sha256'];
    END IF;

    v_qd := NEW.quality_detail;
    v_meta := v_qd->v_meta_key;
    IF pg_catalog.jsonb_typeof(v_qd) IS DISTINCT FROM 'object'
       OR pg_catalog.jsonb_typeof(v_meta) IS DISTINCT FROM 'object'
       OR pg_catalog.jsonb_typeof(v_qd->v_rev_key) IS DISTINCT FROM 'number'
       OR COALESCE(v_qd->>v_rev_key, '') !~ '^[1-9][0-9]{0,9}$'
       OR v_meta->'rev' IS DISTINCT FROM v_qd->v_rev_key THEN
        RAISE EXCEPTION 'S17_WORKPACK_INVARIANT: coherent workpack metadata and revision are required'
            USING ERRCODE = '23514';
    END IF;
    v_rev := (v_qd->>v_rev_key)::bigint;
    v_sha := v_qd->>v_sha_key;
    IF v_rev > 2147483647
       OR pg_catalog.jsonb_typeof(v_qd->v_sha_key) IS DISTINCT FROM 'string'
       OR COALESCE(v_sha, '') !~ '^[0-9a-f]{64}$'
       OR v_meta->>v_nested_sha_key IS DISTINCT FROM v_sha
       OR v_sha IS DISTINCT FROM pg_catalog.encode(
            pg_catalog.sha256(pg_catalog.convert_to(NEW.tekst, 'UTF8')), 'hex') THEN
        RAISE EXCEPTION 'S17_WORKPACK_INVARIANT: saved text and revision hash must agree'
            USING ERRCODE = '23514';
    END IF;
    IF (NEW.tip = 'odgovor_klijentu'
            AND v_meta->'odobrenje' IS DISTINCT FROM 'null'::jsonb)
       OR (NEW.tip IN ('pregled_nalaza', 'pregled_sudskog_poziva')
            AND v_meta->>'legal_review' IS DISTINCT FROM 'REQUIRED') THEN
        RAISE EXCEPTION 'S17_WORKPACK_INVARIANT: workpack remains for professional review'
            USING ERRCODE = '23514';
    END IF;

    -- Existing publication can copy a coherent saved r3, not just generate r1.
    -- Validate any supplied history without inventing a new retention rule.
    v_history := COALESCE(v_qd->'revision_history', '[]'::jsonb);
    IF pg_catalog.jsonb_typeof(v_history) IS DISTINCT FROM 'array' THEN
        RAISE EXCEPTION 'S17_WORKPACK_INVARIANT: revision history must be an array'
            USING ERRCODE = '23514';
    END IF;
    FOR v_entry IN SELECT value FROM pg_catalog.jsonb_array_elements(v_history)
    LOOP
        IF pg_catalog.jsonb_typeof(v_entry) IS DISTINCT FROM 'object'
           OR pg_catalog.jsonb_typeof(v_entry->'rev') IS DISTINCT FROM 'number'
           OR COALESCE(v_entry->>'rev', '') !~ '^[1-9][0-9]{0,9}$'
           OR pg_catalog.jsonb_typeof(v_entry->'tekst') IS DISTINCT FROM 'string'
           OR pg_catalog.jsonb_typeof(v_entry->'sha256') IS DISTINCT FROM 'string'
           OR COALESCE(v_entry->>'sha256', '') !~ '^[0-9a-f]{64}$'
           OR v_entry->>'sha256' IS DISTINCT FROM pg_catalog.encode(
                pg_catalog.sha256(pg_catalog.convert_to(v_entry->>'tekst', 'UTF8')), 'hex') THEN
            RAISE EXCEPTION 'S17_WORKPACK_INVARIANT: history text and revision hash must agree'
                USING ERRCODE = '23514';
        END IF;
        v_entry_rev := (v_entry->>'rev')::bigint;
        IF v_entry_rev <= v_previous_history_rev OR v_entry_rev >= v_rev THEN
            RAISE EXCEPTION 'S17_WORKPACK_INVARIANT: history revision order is invalid'
                USING ERRCODE = '23514';
        END IF;
        v_previous_history_rev := v_entry_rev;
    END LOOP;
    IF TG_OP = 'INSERT' THEN RETURN NEW; END IF;

    v_old_qd := OLD.quality_detail;
    v_old_meta := v_old_qd->v_meta_key;
    v_old_history := COALESCE(v_old_qd->'revision_history', '[]'::jsonb);
    IF pg_catalog.jsonb_typeof(v_old_meta) IS DISTINCT FROM 'object'
       OR pg_catalog.jsonb_typeof(v_old_qd->v_rev_key) IS DISTINCT FROM 'number'
       OR COALESCE(v_old_qd->>v_rev_key, '') !~ '^[1-9][0-9]{0,9}$'
       OR v_old_meta->'rev' IS DISTINCT FROM v_old_qd->v_rev_key
       OR pg_catalog.jsonb_typeof(v_old_history) IS DISTINCT FROM 'array'
       OR (v_meta - v_mutable_meta_keys) IS DISTINCT FROM (v_old_meta - v_mutable_meta_keys)
       OR v_qd->'preparation_rule' IS DISTINCT FROM v_old_qd->'preparation_rule' THEN
        RAISE EXCEPTION 'S17_WORKPACK_INVARIANT: saved sources and preparation rule must be preserved'
            USING ERRCODE = '23514';
    END IF;
    v_old_rev := (v_old_qd->>v_rev_key)::bigint;
    v_old_sha := v_old_qd->>v_sha_key;
    IF v_old_rev > 2147483647
       OR pg_catalog.jsonb_typeof(v_old_qd->v_sha_key) IS DISTINCT FROM 'string'
       OR v_old_meta->>v_nested_sha_key IS DISTINCT FROM v_old_sha
       OR v_old_sha IS DISTINCT FROM pg_catalog.encode(
            pg_catalog.sha256(pg_catalog.convert_to(OLD.tekst, 'UTF8')), 'hex') THEN
        RAISE EXCEPTION 'S17_WORKPACK_INVARIANT: saved revision is not coherent'
            USING ERRCODE = '23514';
    END IF;

    -- No-op/metadata-only updates and existing rejection preserve the exact
    -- saved content. Reading or rejecting does not make a new text revision.
    IF NEW.tekst IS NOT DISTINCT FROM OLD.tekst
       AND v_rev = v_old_rev AND v_sha IS NOT DISTINCT FROM v_old_sha
       AND v_meta IS NOT DISTINCT FROM v_old_meta
       AND v_history IS NOT DISTINCT FROM v_old_history THEN
        RETURN NEW;
    END IF;

    -- Existing C/E/K editors use this exact CAS revision/history shape,
    -- including a same-text edit. OLD is the committed row under its lock.
    IF NEW.status IS DISTINCT FROM 'pending'
       OR v_rev <> v_old_rev + 1
       OR v_history IS DISTINCT FROM (v_old_history || pg_catalog.jsonb_build_array(
            pg_catalog.jsonb_build_object('rev', v_old_rev, 'sha256', v_old_sha, 'tekst', OLD.tekst))) THEN
        RAISE EXCEPTION 'S17_WORKPACK_INVARIANT: edit must preserve history and advance one saved revision'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION public.n06_guard_pending_workpack_row() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.n06_guard_pending_workpack_row() FROM anon, authenticated, service_role;

CREATE TRIGGER n06_pending_workpack_row BEFORE INSERT OR UPDATE ON public.staging_memory
FOR EACH ROW EXECUTE FUNCTION public.n06_guard_pending_workpack_row();
