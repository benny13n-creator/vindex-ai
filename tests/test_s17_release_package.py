"""R2 exact release-byte and fail-closed package contracts, not DB evidence."""
import hashlib
import re
import pytest
from scripts.s17_beni_lab import release_schema as release
from scripts.r13_ci_lab import schema


def test_lab_consumes_the_exact_complete_release_bytes(monkeypatch):
    monkeypatch.setenv('R13_LAB_SUITE', 'beni')
    chunks = list(schema.statements())
    label, text = chunks[-2]
    assert label == 'S17_EXACT_RELEASE_PACKAGE'
    assert text.encode('utf-8') == release.package_bytes()
    assert not any('proposed_n07_atomic_source_decisions' in label for label, _ in chunks)
    assert not any('151_' in label or '152_' in label for label, _ in chunks[:-2])
    labels = [label for label, _ in chunks[:-2]]
    assert schema.PROJECTION_LABEL in labels  # baseline, not hidden release delta
    from scripts.s17_beni_lab.upgrade_schema import baseline_fragments
    fragments = baseline_fragments()
    assert [label for label in labels if label.startswith('LAB_BASELINE_R6_')] == [x['label'] for x in fragments]
    for item in fragments:
        assert (item['label'], item['sql']) in chunks[:-2]
    manifest = release.manifest()
    assert hashlib.sha256(text.encode()).hexdigest() == manifest['package_sha256']
    assert [x['path'] for x in manifest['files']] == list(release.FILES)
    budget_label, budget_text = chunks[-1]
    assert budget_label == schema.SPEECH_BUDGET_SOURCE
    assert budget_text.encode('utf-8') == schema.speech_budget_bytes()
    budget = schema.speech_budget_manifest()
    assert budget['sha256'] == hashlib.sha256(budget_text.encode('utf-8')).hexdigest()
    assert budget['bytes'] == len(budget_text.encode('utf-8'))


def test_one_atomic_transaction_preflights_and_no_approval_installation():
    text = release.package_bytes().decode()
    assert len(re.findall(r'^BEGIN;', text, re.M)) == 1
    assert len(re.findall(r'^COMMIT;', text, re.M)) == 1
    assert text.index('$s17_store_preflight$') < text.index('CREATE TABLE public.beni_projection')
    assert text.index('$n06_pending_preflight$') < text.index('ADD COLUMN n06_source_revision')
    assert text.index('$s17_postconditions$') > text.index('GRANT EXECUTE ON FUNCTION public.n06_publish_')
    assert not re.search(r'(?is)(?:CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION|GRANT\s+EXECUTE\s+ON\s+FUNCTION)\s+public\.n06_approve_', text)
    assert "SET LOCAL lock_timeout = '5s'" in text
    assert "SET LOCAL statement_timeout = '60s'" in text


def test_r6_workpack_guard_is_inside_exact_transaction_and_catalog_probe():
    """Source/catalog coverage only: old-app denial remains a native oracle."""
    from scripts.s17_beni_lab import upgrade_schema
    text = release.package_bytes().decode('utf-8')
    function = 'n06_guard_pending_workpack_row'
    trigger = 'n06_pending_workpack_row'
    assert text.count('CREATE FUNCTION public.' + function + '(') == 1
    assert text.count('CREATE TRIGGER ' + trigger) == 1
    assert text.index('$n06_pending_preflight$') < text.index('CREATE FUNCTION public.' + function)
    assert text.index('CREATE TRIGGER ' + trigger) < text.index('$s17_postconditions$') < text.index('COMMIT;')
    assert "'" + function + "'" in release.POSTCONDITIONS
    for required in ("t.tgrelid='public.staging_memory'::regclass", "t.tgname='" + trigger + "'",
                     "t.tgtype=23", "t.tgenabled='O'", 'NOT p.prosecdef',
                     "p.proconfig=ARRAY['search_path=pg_catalog, public']::text[]"):
        assert required in release.POSTCONDITIONS
    assert set(upgrade_schema.FUNCTIONS) == {
        'n06_increment_source_revision', 'n06_predmeti_source_revision_before_update',
        'n06_bump_relevant_source_rows', 'n06_publish_client_reply_if_current',
        function, 'n06_approve_client_reply_if_current',
    }
    assert set(upgrade_schema.TRIGGERS) == {
        'n06_predmeti_source_revision_before_update', 'n06_predmet_dokumenti_revision',
        'n06_extracted_entities_revision', 'n06_intake_jobs_revision',
        'n06_intake_documents_revision', 'n06_intake_job_segments_revision', trigger,
    }
    # The approval name is observed to prove absence; it is never release DDL.
    assert not re.search(r'CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+public\.n06_approve_', text)
    assert not re.search(r'(?:CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION|GRANT\s+EXECUTE\s+ON\s+FUNCTION|REVOKE\s+ALL\s+ON\s+FUNCTION)'
                         r'\s+public\.(?:preuzmi_ponovni_upis_nacrta|zavrsi_promociju_nacrta)\b', text)


@pytest.mark.parametrize('invalid', [b'SELECT 1;\r\n', b'\xef\xbb\xbfSELECT 1;\n', b'SELECT 1;'])
def test_noncanonical_operator_bytes_are_rejected(tmp_path, monkeypatch, invalid):
    monkeypatch.setattr(release, 'ROOT', tmp_path)
    (tmp_path/'source.sql').write_bytes(invalid)
    with pytest.raises(ValueError):
        release.file_bytes('source.sql')
