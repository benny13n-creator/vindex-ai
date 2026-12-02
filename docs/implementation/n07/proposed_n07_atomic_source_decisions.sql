-- PROPOSED ONLY — N07 source/decision linearization.
-- Do not place in the automatic migration directory or apply to any remote DB.
-- Prerequisites: existing public.predmeti, predmet_dokumenti, staging_memory,
-- intake_jobs, intake_documents, extracted_entities and intake_job_segments.
-- The app candidate expects this SQL to be separately reviewed/applied before
-- N06 client-reply publication or approval can succeed; missing RPC/column fails closed.

BEGIN;

ALTER TABLE public.predmeti
    ADD COLUMN IF NOT EXISTS n06_source_revision bigint NOT NULL DEFAULT 0;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.predmeti'::regclass
          AND conname = 'predmeti_n06_source_revision_nonnegative'
    ) THEN
        ALTER TABLE public.predmeti
            ADD CONSTRAINT predmeti_n06_source_revision_nonnegative
            CHECK (n06_source_revision >= 0) NOT VALID;
    END IF;
END;
$$;

ALTER TABLE public.predmeti
    VALIDATE CONSTRAINT predmeti_n06_source_revision_nonnegative;

-- This is intentionally a tiny privileged helper: it can only increment the
-- revision for an existing matter. Fixed search_path, no dynamic SQL, and no
-- client EXECUTE grant. It is called by the source-table trigger below.
CREATE OR REPLACE FUNCTION public.n06_increment_source_revision(p_matter_id uuid)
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
CREATE OR REPLACE FUNCTION public.n06_predmeti_source_revision_before_update()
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

DROP TRIGGER IF EXISTS n06_predmeti_source_revision_before_update ON public.predmeti;
CREATE TRIGGER n06_predmeti_source_revision_before_update
BEFORE UPDATE ON public.predmeti
FOR EACH ROW EXECUTE FUNCTION public.n06_predmeti_source_revision_before_update();

-- Tracks only the rows/columns consumed by routers.multi_agent._kontekst_predmeta
-- in n06_snimak mode: matter identity/context, case-document identity/metadata/
-- text/lineage, and the linked intake correction chain. Irrelevant status or
-- office-wide changes do not invalidate every N06 draft.
CREATE OR REPLACE FUNCTION public.n06_bump_relevant_source_rows()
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

DROP TRIGGER IF EXISTS n06_predmet_dokumenti_revision ON public.predmet_dokumenti;
CREATE TRIGGER n06_predmet_dokumenti_revision AFTER INSERT OR UPDATE OR DELETE ON public.predmet_dokumenti
FOR EACH ROW EXECUTE FUNCTION public.n06_bump_relevant_source_rows();
DROP TRIGGER IF EXISTS n06_extracted_entities_revision ON public.extracted_entities;
CREATE TRIGGER n06_extracted_entities_revision AFTER INSERT OR UPDATE OR DELETE ON public.extracted_entities
FOR EACH ROW EXECUTE FUNCTION public.n06_bump_relevant_source_rows();
DROP TRIGGER IF EXISTS n06_intake_jobs_revision ON public.intake_jobs;
CREATE TRIGGER n06_intake_jobs_revision AFTER INSERT OR UPDATE OR DELETE ON public.intake_jobs
FOR EACH ROW EXECUTE FUNCTION public.n06_bump_relevant_source_rows();
DROP TRIGGER IF EXISTS n06_intake_documents_revision ON public.intake_documents;
CREATE TRIGGER n06_intake_documents_revision AFTER INSERT OR UPDATE OR DELETE ON public.intake_documents
FOR EACH ROW EXECUTE FUNCTION public.n06_bump_relevant_source_rows();
DROP TRIGGER IF EXISTS n06_intake_job_segments_revision ON public.intake_job_segments;
CREATE TRIGGER n06_intake_job_segments_revision AFTER INSERT OR UPDATE OR DELETE ON public.intake_job_segments
FOR EACH ROW EXECUTE FUNCTION public.n06_bump_relevant_source_rows();

-- Short, source-ordered publication transaction. The parent row lock is the
-- linearization point: source triggers serialize on the same matter row.
CREATE OR REPLACE FUNCTION public.n06_publish_client_reply_if_current(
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

-- Approval locks the same matter revision and the exact staging row. The
-- already-approved branch preserves historical idempotency after later source
-- changes; it never transfers approval to another text/revision/actor.
CREATE OR REPLACE FUNCTION public.n06_approve_client_reply_if_current(
    p_actor_id uuid,
    p_staging_id uuid,
    p_expected_source_revision bigint,
    p_expected_draft_revision integer,
    p_expected_sha256 text,
    p_expected_text text,
    p_approved_at timestamptz
)
RETURNS TABLE(outcome text, approval jsonb, idempotent boolean)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public
AS $$
DECLARE
    v_matter_id uuid;
    v_owner uuid;
    v_source_revision bigint;
    v_stage public.staging_memory%ROWTYPE;
    v_n06 jsonb;
    v_existing jsonb;
    v_approval jsonb;
BEGIN
    SELECT s.predmet_id::uuid INTO v_matter_id
      FROM public.staging_memory AS s
     WHERE s.id = p_staging_id AND s.user_id = p_actor_id::text AND s.tip = 'odgovor_klijentu';
    IF NOT FOUND THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::jsonb, false; RETURN;
    END IF;

    SELECT p.user_id, p.n06_source_revision INTO v_owner, v_source_revision
      FROM public.predmeti AS p WHERE p.id = v_matter_id FOR UPDATE;
    IF NOT FOUND OR v_owner IS DISTINCT FROM p_actor_id THEN
        RETURN QUERY SELECT 'not_authorized'::text, NULL::jsonb, false; RETURN;
    END IF;

    SELECT s.* INTO v_stage FROM public.staging_memory AS s
     WHERE s.id = p_staging_id AND s.user_id = p_actor_id::text
       AND s.tip = 'odgovor_klijentu' FOR UPDATE;
    IF NOT FOUND OR v_stage.predmet_id::uuid IS DISTINCT FROM v_matter_id THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::jsonb, false; RETURN;
    END IF;

    v_n06 := v_stage.quality_detail->'n06_client_reply';
    v_existing := v_n06->'odobrenje';
    IF v_stage.status = 'approved' THEN
        IF jsonb_typeof(v_existing) = 'object'
           AND v_existing->>'sha256' = p_expected_sha256
           AND (v_existing->>'rev')::integer = p_expected_draft_revision
           AND v_existing->>'by' = p_actor_id::text THEN
            RETURN QUERY SELECT 'approved'::text, v_existing, true; RETURN;
        END IF;
        RETURN QUERY SELECT 'version_changed'::text, NULL::jsonb, false; RETURN;
    END IF;
    IF v_stage.status IS DISTINCT FROM 'pending'
       OR v_stage.tekst IS DISTINCT FROM p_expected_text
       OR (v_stage.quality_detail->>'n06_rev')::integer IS DISTINCT FROM p_expected_draft_revision
       OR v_stage.quality_detail->>'n06_text_sha256' IS DISTINCT FROM p_expected_sha256
       OR (v_n06->>'rev')::integer IS DISTINCT FROM p_expected_draft_revision
       OR v_n06->>'tekst_sha256' IS DISTINCT FROM p_expected_sha256 THEN
        RETURN QUERY SELECT 'version_changed'::text, NULL::jsonb, false; RETURN;
    END IF;
    IF v_source_revision IS DISTINCT FROM p_expected_source_revision
       OR (v_n06 #>> '{izvori,source_revision}') IS DISTINCT FROM p_expected_source_revision::text THEN
        RETURN QUERY SELECT 'source_changed'::text, NULL::jsonb, false; RETURN;
    END IF;

    v_approval := jsonb_build_object(
        'sha256', p_expected_sha256,
        'rev', p_expected_draft_revision,
        'by', p_actor_id::text,
        'at', p_approved_at,
        'izvori_sha256', v_n06->>'izvori_sha256'
    );
    UPDATE public.staging_memory AS s
       SET status = 'approved', is_lawyer_approved = true,
           approved_by = p_actor_id::text, approved_at = p_approved_at,
           quality_detail = jsonb_set(s.quality_detail, '{n06_client_reply,odobrenje}', v_approval, true)
     WHERE s.id = p_staging_id AND s.user_id = p_actor_id::text
       AND s.predmet_id::uuid = v_matter_id AND s.tip = 'odgovor_klijentu'
       AND s.status = 'pending' AND s.tekst = p_expected_text
       AND s.quality_detail->>'n06_rev' = p_expected_draft_revision::text
       AND s.quality_detail->>'n06_text_sha256' = p_expected_sha256;
    IF NOT FOUND THEN
        RETURN QUERY SELECT 'version_changed'::text, NULL::jsonb, false; RETURN;
    END IF;
    RETURN QUERY SELECT 'approved'::text, v_approval, false;
END;
$$;

REVOKE ALL ON FUNCTION public.n06_approve_client_reply_if_current(uuid, uuid, bigint, integer, text, text, timestamptz)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.n06_approve_client_reply_if_current(uuid, uuid, bigint, integer, text, text, timestamptz)
    TO service_role;

COMMIT;
