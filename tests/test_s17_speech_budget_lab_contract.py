"""Offline lab collection/source wiring only; never a PostgreSQL runtime PASS."""
import ast
import hashlib
from pathlib import Path

import pytest

from scripts.r13_ci_lab import schema
from scripts.s17_beni_lab.release_schema import package_bytes

ROOT = Path(__file__).resolve().parents[1]
OLD_NODES = {
    'test_01_actual_tasks_project_without_beni_get', 'test_02_confirmed_rule_and_real_manual_intake',
    'test_03_native_ce_k_supplements_revisions_and_docx', 'test_04_personal_api_read_and_native_cross_denial',
    'test_05_revoke_same_jwt_and_source_change_preserves_r3', 'test_06_current_store_failure_is_not_empty_success',
    'test_07_real_schema_service_crud_constraints_and_user_denial', 'test_08_native_cas_and_mark_read_barriers',
    'test_09_persistent_event_replay_and_conflicting_identity', 'test_10_restart_reads_disk_before_any_replay',
    'test_11_projection_insert_failure_preserves_primary_and_reconciles', 'test_12_exact_caps_and_historical_forged_parent_containment',
    'test_13_release_blocks_new_approval_even_with_historical_rpc',
    'test_14_foreign_document_has_no_matter_revision_or_publication_effect',
    'test_15_owned_source_old_new_links_and_delegate_read_controls',
    'test_16_native_source_publication_ordering_rollback_and_timeouts',
    'test_17_pending_reject_preserves_terminal_review_history',
    'test_18_reference_speech_real_auth_source_and_revoke',
}
NEW_NODE = 'test_19_monthly_speech_budget_native_roles_concurrency_and_restart'


def test_native_collection_preserves_all18_and_explicitly_adds_budget_node():
    tree = ast.parse((ROOT / 'scripts/s17_beni_lab/acceptance.py').read_text(encoding='utf-8'))
    expected = next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == 'EXPECTED' for target in node.targets))
    case = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'Acceptance')
    methods = {node.name for node in case.body if isinstance(node, ast.FunctionDef) and node.name.startswith('test_')}
    assert expected == methods == OLD_NODES | {NEW_NODE}
    new = next(node for node in case.body if isinstance(node, ast.FunctionDef) and node.name == NEW_NODE)
    assert any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'verify_budget'
               for node in ast.walk(new))


def test_151152_package_is_unchanged_and153_is_separate_exact_last_source(monkeypatch):
    monkeypatch.setenv('R13_LAB_SUITE', 'beni')
    legacy = package_bytes()
    assert len(legacy) == 41949
    assert hashlib.sha256(legacy).hexdigest() == '5b596175f6760c7daff0fd8289f5d7c1e18684bf86b86cf56b803a0eadb155c8'
    chunks = list(schema.statements())
    assert chunks[-2] == ('S17_EXACT_RELEASE_PACKAGE', legacy.decode('utf-8'))
    assert chunks[-1] == (schema.SPEECH_BUDGET_SOURCE, schema.speech_budget_bytes().decode('utf-8'))
    assert sum('153_' in label for label, _ in chunks) == 1
    manifests = [item for item in schema.manifest() if item.get('class') == 'S17_ADDITIVE_SPEECH_BUDGET_SQL']
    assert len(manifests) == 1 and manifests[0] == schema.speech_budget_manifest()


@pytest.mark.parametrize('bad', [b'\xef\xbb\xbfSELECT 1;\n', b'SELECT 1;\r\n', b'SELECT 1;', b'\xff\n'])
def test_budget_manifest_refuses_noncanonical_sql_bytes(tmp_path, monkeypatch, bad):
    monkeypatch.setattr(schema, 'ROOT', tmp_path)
    path = tmp_path / schema.SPEECH_BUDGET_SOURCE
    path.parent.mkdir()
    path.write_bytes(bad)
    with pytest.raises((ValueError, UnicodeError)):
        schema.speech_budget_bytes()


def test_ci_explicitly_collects_budget_ui_and_lab_schema_changes():
    ui = (ROOT / '.github/workflows/s17-beni-ui.yml').read_text(encoding='utf-8')
    run = next(line for line in ui.splitlines() if 'run: node --test ' in line)
    assert 'frontend-v2-ng/tests/beni-audio-api-budget.test.mjs' in run
    lab = (ROOT / '.github/workflows/r13-auth-db-storage-lab.yml').read_text(encoding='utf-8')
    assert "- 'migrations/153_beni_speech_monthly_budget.sql'" in lab
    runner = (ROOT / 'scripts/r13_ci_lab/runner.py').read_text(encoding='utf-8')
    assert runner.index("sql(s, release.decode('utf-8'))") < runner.index("sql(s, budget_sql.decode('utf-8'))")
    assert "speech_budget_manifest())" in runner
