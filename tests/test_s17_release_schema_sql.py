"""R2/R4/R6 source contracts; actual SQL behavior needs native DB acceptance."""
from pathlib import Path
import hashlib
import re


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'migrations/152_n06_pending_publication.sql'
LEGACY = ROOT / 'docs/implementation/n07/proposed_n07_atomic_source_decisions.sql'
EXTRACTED_FUNCTIONS = {
    'n06_increment_source_revision',
    'n06_predmeti_source_revision_before_update',
    'n06_bump_relevant_source_rows',
    'n06_publish_client_reply_if_current',
}
FUNCTIONS = EXTRACTED_FUNCTIONS | {'n06_guard_pending_workpack_row'}
TRIGGERS = {
    'n06_predmeti_source_revision_before_update',
    'n06_predmet_dokumenti_revision',
    'n06_extracted_entities_revision',
    'n06_intake_jobs_revision',
    'n06_intake_documents_revision',
    'n06_intake_job_segments_revision',
    'n06_pending_workpack_row',
}


def sql():
    return SOURCE.read_text(encoding='utf-8')


def function_bodies(text):
    return dict(re.findall(
        r'CREATE (?:OR REPLACE )?FUNCTION public\.([a-z0-9_]+)\('
        r'.*?\bAS \$\$(.*?)\$\$;', text, re.S))


def test_publication_only_inventory_and_legacy_source_preserved():
    assert hashlib.sha256(LEGACY.read_bytes()).hexdigest() == (
        '23a7831f8ceb09428868afb7242af4253e156cc77a5f3c6d2a809631f1bbef00')
    text = sql()
    assert set(function_bodies(text)) == FUNCTIONS
    assert set(re.findall(r'^CREATE TRIGGER ([a-z0-9_]+)', text, re.M)) == TRIGGERS
    assert 'n06_approve_client_reply_if_current' not in text


def test_existing_helper_and_publication_bodies_are_exact_r2_extraction():
    current, original = function_bodies(sql()), function_bodies(LEGACY.read_text(encoding='utf-8'))
    # R4 native RED proved the old bump body invalidated a matter for a
    # foreign-owned row. Only that extracted body changes. R6 adds a separate
    # guard after actual old-app RED; the three original contracts and the
    # immutable historical SQL keep their original assertions.
    changed = 'n06_bump_relevant_source_rows'
    assert all(current[name] == original[name] for name in EXTRACTED_FUNCTIONS - {changed})
    assert current[changed] != original[changed]


def test_r4_source_influence_uses_owned_exact_old_new_graph():
    body = function_bodies(sql())['n06_bump_relevant_source_rows']
    for required in (
        "m.user_id = NULLIF(payload->>'user_id', '')::uuid",
        'm.user_id = pd.user_id',
        'j.uploaded_by = m.user_id::text',
        's.intake_job_id = j.id',
        'd.intake_job_id = j.id',
        's.document_id = d.id',
        'fallback.intake_job_id = j.id) = 1',
        'FOR v_side IN 0..1 LOOP',
        'v_side_row := CASE WHEN v_side = 0 THEN v_old ELSE v_new END',
        'j.id = ANY(v_job_ids)',
        'd.intake_job_id = ANY(v_job_ids)',
        's.intake_job_id = ANY(v_job_ids)',
        'd.id = ANY(v_document_ids)',
        'pd.source_intake_job_segment_id = ANY(v_segment_ids)',
        'SELECT DISTINCT x FROM unnest(v_ids)',
    ):
        assert required in body
    assert body.count('PERFORM public.n06_increment_source_revision(v_matter_id)') == 1
    assert 'pd.source_intake_job_id = v_job_id OR s.intake_job_id = v_job_id' not in body


def test_required_baseline_column_types_are_explicit():
    expected = {
        'predmeti': {'id': 'uuid', 'user_id': 'uuid', 'naziv': 'text', 'tip': 'text',
                    'status': 'text', 'tuzilac': 'text', 'tuzeni': 'text', 'opis': 'text'},
        'predmet_dokumenti': {'id': 'uuid', 'predmet_id': 'uuid', 'user_id': 'uuid',
                    'naziv_fajla': 'text', 'redni_broj': 'int4', 'velicina_kb': 'int4',
                    'tekst_sadrzaj': 'text', 'source_intake_job_id': 'uuid',
                    'source_intake_job_segment_id': 'uuid'},
        'intake_jobs': {'id': 'uuid', 'uploaded_by': 'text'},
        'intake_documents': {'id': 'uuid', 'intake_job_id': 'uuid'},
        'intake_job_segments': {'id': 'uuid', 'intake_job_id': 'uuid', 'document_id': 'uuid'},
        'extracted_entities': {'id': 'uuid', 'document_id': 'uuid', 'entity_type': 'text',
                    'value': 'text', 'corrected_value': 'text', 'reviewed': 'bool'},
        'staging_memory': {'id': 'uuid', 'user_id': 'text', 'kancelarija_id': 'uuid',
                    'predmet_id': 'text', 'tip': 'text', 'naziv': 'text', 'tekst': 'text',
                    'status': 'text', 'confidence_score': 'numeric', 'quality_detail': 'jsonb',
                    'is_lawyer_approved': 'bool', 'approved_by': 'text',
                    'approved_at': 'timestamptz', 'pinecone_indexed': 'bool',
                    'pinecone_namespace': 'text'},
    }
    text = sql()
    declared = re.findall(r"^\s+\('([a-z_]+)', '([a-z_]+)', '([a-z0-9_]+)'\)[,]?$", text, re.M)
    assert {(table, column, kind) for table, column, kind in declared} == {
        (table, column, kind) for table, columns in expected.items() for column, kind in columns.items()}
    assert 'a.atttypid = pg_catalog.to_regtype' in text
    assert 'NOT a.attisdropped' in text
    assert "relation_kind IS DISTINCT FROM 'r'" in text


def test_catalog_preflight_and_plain_ddl_do_not_overwrite_unknown_state():
    text = sql()
    preflight = text.split('ALTER TABLE public.predmeti', 1)[0]
    for catalog in ('pg_attribute', 'pg_constraint', 'pg_proc', 'pg_trigger'):
        assert 'pg_catalog.' + catalog in preflight
    for name in FUNCTIONS | TRIGGERS | {'n06_source_revision', 'predmeti_n06_source_revision_nonnegative'}:
        assert "'" + name + "'" in preflight
    assert "USING ERRCODE = '55000'" in preflight
    assert 'CREATE OR REPLACE' not in text
    assert not re.search(r'^(?:DROP|CREATE ROLE|ALTER ROLE|CREATE POLICY|ALTER POLICY)\b', text, re.M)
    assert 'ADD COLUMN IF NOT EXISTS' not in text
    assert 'ADD CONSTRAINT predmeti_n06_source_revision_nonnegative' in text


def test_existing_owner_rls_and_only_needed_service_operations_are_checked():
    preflight = sql().split('ALTER TABLE public.predmeti', 1)[0]
    assert "relation_owner_oid IS DISTINCT FROM pg_catalog.to_regrole('postgres')::oid" in preflight
    assert 'relation_rls IS DISTINCT FROM true' in preflight
    assert "pg_catalog.to_regrole('service_role') IS NULL" in preflight
    assert 'pg_catalog.has_table_privilege' in preflight
    operations = set(re.findall(r"^\s+\('([a-z_]+)', '(SELECT|INSERT|UPDATE|DELETE|TRUNCATE)'\)[,]?$", preflight, re.M))
    assert operations == {
        ('predmeti', 'SELECT'), ('predmeti', 'UPDATE'),
        ('predmet_dokumenti', 'SELECT'), ('intake_jobs', 'SELECT'),
        ('intake_documents', 'SELECT'), ('intake_job_segments', 'SELECT'),
        ('extracted_entities', 'SELECT'), ('staging_memory', 'SELECT'),
        ('staging_memory', 'INSERT'), ('staging_memory', 'UPDATE'),
    }
    assert not re.search(r'^\s*(?:GRANT|REVOKE|ALTER TABLE)\b', preflight, re.M)


def test_pending_publication_rpc_retains_owner_revision_and_pending_guards():
    body = function_bodies(sql())['n06_publish_client_reply_if_current']
    for required in ('FOR UPDATE', 'v_owner IS DISTINCT FROM p_actor_id',
                     'v_revision IS DISTINCT FROM p_expected_source_revision',
                     "IS DISTINCT FROM 'pending'", 'INSERT INTO public.staging_memory',
                     "'odgovor_klijentu'", "'published'::text"):
        assert required in body
    assert 'is_lawyer_approved' not in body


def test_only_publication_execute_is_granted_and_helpers_are_internal():
    text = sql()
    grants = re.findall(r'^GRANT .*?;', text, re.M | re.S)
    assert grants == [
        'GRANT EXECUTE ON FUNCTION public.n06_publish_client_reply_if_current(uuid, uuid, bigint, jsonb) TO service_role;']
    for signature in ('n06_increment_source_revision(uuid)',
                      'n06_predmeti_source_revision_before_update()',
                      'n06_bump_relevant_source_rows()',
                      'n06_guard_pending_workpack_row()'):
        assert 'REVOKE ALL ON FUNCTION public.' + signature + ' FROM anon, authenticated, service_role;' in text


def test_r6_record_guard_scopes_old_and_new_workpacks_without_changing_generic_rows():
    text = sql()
    body = function_bodies(text)['n06_guard_pending_workpack_row']
    header = text.split('CREATE FUNCTION public.n06_guard_pending_workpack_row()', 1)[1].split('AS $$', 1)[0]
    assert 'SECURITY INVOKER' in header and 'SECURITY DEFINER' not in header
    assert 'SET search_path = pg_catalog, public' in header
    families = {'odgovor_klijentu', 'pregled_nalaza', 'pregled_sudskog_poziva'}
    for pattern in (r'v_old_protected := OLD\.tip IN\s*\((.*?)\);',
                    r'IF NOT v_old_protected AND NEW\.tip NOT IN\s*\((.*?)\) THEN\s*RETURN NEW;'):
        scope = re.search(pattern, body, re.S)
        assert scope and set(re.findall(r"'([a-z_]+)'", scope.group(1))) == families
    for field in ('id', 'user_id', 'kancelarija_id', 'predmet_id', 'tip'):
        assert 'NEW.' + field + ' IS DISTINCT FROM OLD.' + field in body
    assert 'CREATE TRIGGER n06_pending_workpack_row BEFORE INSERT OR UPDATE ON public.staging_memory' in text
    assert 'FOR EACH ROW EXECUTE FUNCTION public.n06_guard_pending_workpack_row();' in text
    # This validates/returns an existing row; it does not repair its content,
    # choose an actor, run a workflow or invoke a new approval capability.
    assert not re.search(r'NEW\.[a-z_]+\s*:=', body)
    assert not re.search(r'\b(?:INSERT INTO|UPDATE public\.|DELETE FROM|PERFORM public\.)', body)
    assert 'current_setting' not in body


def test_r6_guard_preserves_professional_review_and_historical_terminal_rows():
    body = function_bodies(sql())['n06_guard_pending_workpack_row']
    for required in (
        "TG_OP = 'INSERT' AND NEW.status IS DISTINCT FROM 'pending'",
        "NEW.status NOT IN ('pending', 'rejected')",
        'NEW.is_lawyer_approved IS DISTINCT FROM false',
        'NEW.approved_by IS NOT NULL OR NEW.approved_at IS NOT NULL',
        'NEW.pinecone_indexed IS DISTINCT FROM false', 'NEW.pinecone_namespace IS NOT NULL',
        "v_meta->'odobrenje' IS DISTINCT FROM 'null'::jsonb",
        "v_meta->>'legal_review' IS DISTINCT FROM 'REQUIRED'",
        "IF OLD.status IS DISTINCT FROM 'pending' THEN",
        'pg_catalog.to_jsonb(NEW) IS DISTINCT FROM pg_catalog.to_jsonb(OLD)',
    ):
        assert required in body
    assert set(re.findall(r"USING ERRCODE = '([0-9A-Z]+)'", body)) == {'23514'}
    assert 'n06_approve_client_reply_if_current' not in body
    assert 'GRANT' not in body and 'REVOKE' not in body


def test_r6_guard_requires_real_text_hashes_and_preserves_sources_and_ordered_history():
    text = sql()
    body = function_bodies(text)['n06_guard_pending_workpack_row']
    preflight = text.split('ALTER TABLE public.predmeti', 1)[0]
    for signature in ('pg_catalog.sha256(bytea)', 'pg_catalog.convert_to(text,name)', 'pg_catalog.encode(bytea,text)'):
        assert "pg_catalog.to_regprocedure('" + signature + "') IS NULL" in preflight
    for required in (
        "v_meta->'rev' IS DISTINCT FROM v_qd->v_rev_key",
        'v_meta->>v_nested_sha_key IS DISTINCT FROM v_sha',
        "pg_catalog.sha256(pg_catalog.convert_to(NEW.tekst, 'UTF8'))",
        "pg_catalog.sha256(pg_catalog.convert_to(OLD.tekst, 'UTF8'))",
        "pg_catalog.sha256(pg_catalog.convert_to(v_entry->>'tekst', 'UTF8'))",
        'v_entry_rev <= v_previous_history_rev OR v_entry_rev >= v_rev',
        '(v_meta - v_mutable_meta_keys) IS DISTINCT FROM (v_old_meta - v_mutable_meta_keys)',
        "v_qd->'preparation_rule' IS DISTINCT FROM v_old_qd->'preparation_rule'",
        'v_rev <> v_old_rev + 1',
        'v_history IS NOT DISTINCT FROM v_old_history',
    ):
        assert required in body
    compact = re.sub(r'\s+', ' ', body)
    assert "v_history IS DISTINCT FROM (v_old_history || pg_catalog.jsonb_build_array( pg_catalog.jsonb_build_object('rev', v_old_rev, 'sha256', v_old_sha, 'tekst', OLD.tekst)))" in compact
    assert "ARRAY['rev', 'tekst_sha256', 'odobrenje']" in body
    assert "ARRAY['rev', 'sha256']" in body
    # R5 publishes an actual coherent r3 in a new pending row. Source-only
    # checks retain that existing positive while native R5 proves behavior.
    assert body.index('FOR v_entry IN') < body.index("IF TG_OP = 'INSERT' THEN RETURN NEW; END IF;")
    assert not re.search(r'v_rev\s*(?:<>|!=|IS DISTINCT FROM)\s*1\b', body)


def test_source_is_lf_utf8_and_bundle_owns_transaction():
    raw = SOURCE.read_bytes()
    assert not raw.startswith(b'\xef\xbb\xbf') and b'\r' not in raw and raw.endswith(b'\n')
    text = raw.decode('utf-8')
    assert 'exact release bundle' in text
    assert not re.search(r'^\s*(?:BEGIN|COMMIT|ROLLBACK)\s*;', text, re.M)
