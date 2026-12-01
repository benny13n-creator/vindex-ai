"""R2 exact release-byte and fail-closed package contracts, not DB evidence."""
import hashlib
import re
import pytest
from scripts.s17_beni_lab import release_schema as release
from scripts.r13_ci_lab import schema


def test_lab_consumes_the_exact_complete_release_bytes(monkeypatch):
    monkeypatch.setenv('R13_LAB_SUITE', 'beni')
    chunks = list(schema.statements())
    label, text = chunks[-1]
    assert label == 'S17_EXACT_RELEASE_PACKAGE'
    assert text.encode('utf-8') == release.package_bytes()
    assert not any('proposed_n07_atomic_source_decisions' in label for label, _ in chunks)
    assert not any('151_' in label or '152_' in label for label, _ in chunks[:-1])
    labels = [label for label, _ in chunks[:-1]]
    assert schema.PROJECTION_LABEL in labels  # baseline, not hidden release delta
    from scripts.s17_beni_lab.upgrade_schema import baseline_fragments
    fragments = baseline_fragments()
    assert [label for label in labels if label.startswith('LAB_BASELINE_R6_')] == [x['label'] for x in fragments]
    for item in fragments:
        assert (item['label'], item['sql']) in chunks[:-1]
    manifest = release.manifest()
    assert hashlib.sha256(text.encode()).hexdigest() == manifest['package_sha256']
    assert [x['path'] for x in manifest['files']] == list(release.FILES)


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


@pytest.mark.parametrize('invalid', [b'SELECT 1;\r\n', b'\xef\xbb\xbfSELECT 1;\n', b'SELECT 1;'])
def test_noncanonical_operator_bytes_are_rejected(tmp_path, monkeypatch, invalid):
    monkeypatch.setattr(release, 'ROOT', tmp_path)
    (tmp_path/'source.sql').write_bytes(invalid)
    with pytest.raises(ValueError):
        release.file_bytes('source.sql')
