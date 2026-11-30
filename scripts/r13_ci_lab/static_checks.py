"""Offline launcher/publication checks, explicitly NOT real-service evidence."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import unittest
import yaml
import runner
from schema import ROOT, manifest, sources, statement_text


class StaticChecks(unittest.TestCase):
    def test_authoritative_sql_sources_exist_and_hash(self):
        self.assertGreater(len(sources()), 15)
        for item in manifest():
            self.assertEqual(hashlib.sha256((ROOT / item['path']).read_bytes()).hexdigest(), item['sha256'])
        names = [p.name for p in sources()]
        rollout = next(i for i, p in enumerate(names) if p.startswith('128_'))
        for prefix in ['069_', '070_', '071_']:
            self.assertLess(next(i for i, p in enumerate(names) if p.startswith(prefix)), rollout)
        lockdown = next(p for p in sources() if p.name.startswith('147_'))
        exact = statement_text(lockdown)
        self.assertIn(exact, lockdown.read_text(encoding='utf-8-sig'))
        self.assertEqual(exact.count('REVOKE ALL ON FUNCTION'), 6)
        self.assertNotIn('CREATE OR REPLACE', exact)

    def test_no_auth_or_database_test_double(self):
        source = (runner.HERE / 'app_entry.py').read_text()
        for forbidden in ['dependency_overrides[', 'PermissionService.require =', '_verify_token =', '_get_supa =', '_encrypt =']:
            self.assertNotIn(forbidden, source)
        self.assertIn('return original(self, *a, **kw)', source)
        self.assertIn('return await download(self, path)', source)

    def test_ci_is_readonly_standard_public_runner(self):
        p = ROOT / '.github/workflows/r13-auth-db-storage-lab.yml'
        d = yaml.safe_load(p.read_text())
        self.assertEqual(d['permissions'], {'contents': 'read'})
        self.assertEqual(d['jobs']['lab']['runs-on'], 'ubuntu-24.04')
        text = p.read_text()
        for forbidden in ['secrets.', 'pull_request_target', 'self-hosted', 'upload-artifact', 'actions/cache', 'cache:']:
            self.assertNotIn(forbidden, text)
        self.assertIn('persist-credentials: false', text)
        self.assertIn('head.repo.full_name == github.repository', text)
        self.assertIn('if: always()', text)

    def test_actions_and_upstream_are_immutable_refs(self):
        d = json.loads((runner.HERE / 'sources.json').read_text())
        self.assertRegex(d['upstream_commit'], r'^[a-f0-9]{40}$')
        for key in ['checkout_action', 'setup_python_action']:
            self.assertRegex(d[key], r'^[a-f0-9]{40}$')
        for sha in d['files'].values(): self.assertRegex(sha, r'^[a-f0-9]{64}$')

    def test_nested_official_variables(self):
        self.assertEqual(runner.expand('${A:-${B}}', {'B': 'value'}), 'value')
        self.assertEqual(runner.expand('${A:-${B}}', {'A': 'override', 'B': 'value'}), 'override')

    def test_preserves_primary_failure_after_cleanup(self):
        tree = ast.parse((runner.HERE / 'runner.py').read_text())
        text = ast.unparse(tree)
        self.assertIn('if not clean and original == 0:', text)
        self.assertIn('if original:', text)
        self.assertNotIn('system prune', text)

    def test_source_model_boundary_is_explicit(self):
        text = (runner.HERE / 'app_entry.py').read_text()
        self.assertIn('MODEL_DOUBLE', text)
        self.assertIn('VECTOR_DOUBLE', text)
        self.assertIn("os.environ['SUPABASE_URL'] == 'http://api-gw:8000'", text)

    def test_acceptance_has_explicit_nonempty_expected_nodes(self):
        source = (runner.HERE / 'acceptance.py').read_text()
        tree = ast.parse(source)
        actual = {n.name for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'Acceptance'
                  for n in node.body if isinstance(n, ast.FunctionDef) and n.name.startswith('test_')}
        expected = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                        and any(isinstance(t, ast.Name) and t.id == 'EXPECTED' for t in n.targets))
        self.assertEqual(actual, expected)
        self.assertEqual(len(actual), 17)
        self.assertNotIn('@unittest.skip', source)
        self.assertNotIn('expectedFailure', source)

    def test_loopback_and_internal_network_declared(self):
        text = (runner.HERE / 'runner.py').read_text()
        self.assertIn("'internal': True", text)
        self.assertIn("'127.0.0.1:54321:8000'", text)
        self.assertIn("b['HostIp'] == '127.0.0.1'", text)
        self.assertIn("'OWNERSHIP_MISMATCH_NO_DELETE'", text)

    def test_runtime_phase_fail_prevents_next_phase(self):
        text = (runner.HERE / 'acceptance.py').read_text()
        self.assertIn('if not result.wasSuccessful(): break', text)
        self.assertIn("'not_executed': sorted(EXPECTED", text)

    def test_platform_role_dependency_is_not_omitted(self):
        lock = json.loads((runner.HERE / 'sources.json').read_text())
        self.assertIn('docker/volumes/db/webhooks.sql', lock['files'])
        self.assertIn('/docker-entrypoint-initdb.d/init-scripts/98-webhooks.sql', (runner.HERE / 'runner.py').read_text())


if __name__ == '__main__': unittest.main(verbosity=2)
