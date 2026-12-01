"""Offline launcher/publication checks, explicitly NOT real-service evidence."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import unittest
import yaml
import runner
from schema import ROOT, manifest, sources, statement_text


class StaticChecks(unittest.TestCase):
    def recovery_fixture(self, root, extra_path=False):
        """Small archive/CLI protocol fixture, never native backend evidence."""
        import io
        import tarfile
        from types import SimpleNamespace
        from scripts.s17_beni_lab import upgrade_runtime as recovery
        repo = root / 'repo'; repo.mkdir()
        folder = root / 'owned-session'; folder.mkdir()
        old = root / 'old-app'; (old / 'routers').mkdir(parents=True)
        files = {'api.py': b'owner_filtered_api\n', 'routers/drafting.py': b'early_new_c_hold\n',
                 'routers/multi_agent.py': b'unchanged_context\n'}
        for path in ('requirements.txt', 'Dockerfile'):
            (repo / path).write_text('same-runtime\n', encoding='utf-8')
        (old / 'routers/multi_agent.py').write_bytes(files['routers/multi_agent.py'])
        calls, saved = [], {}
        def command(args):
            calls.append(args)
            if args[1:4] == ['show', '-s', '--format=%T']:
                return SimpleNamespace(stdout=recovery.RECOVERY_TREE + '\n')
            if args[1:3] == ['diff', '--name-only']:
                return SimpleNamespace(stdout='\n'.join(sorted(recovery.RECOVERY_FILES)) + '\n' + ('unrelated.py\n' if extra_path else ''))
            if args[1] == 'show':
                return SimpleNamespace(stdout=(repo / args[2].split(':', 1)[1]).read_text(encoding='utf-8'))
            self.assertEqual(args[1:3], ['archive', '--format=tar'])
            output = Path(args[3].removeprefix('--output='))
            with tarfile.open(output, 'w') as archive:
                for path, raw in files.items():
                    member = tarfile.TarInfo(path); member.size = len(raw)
                    archive.addfile(member, io.BytesIO(raw))
            return SimpleNamespace(stdout='')
        state = {'folder': str(folder), 'upgrade_base': '779d913d1f1058b1713b4eeefc6eb9dfdc5f9d73',
                 'upgrade_old_path': str(old), 'cycle': 1}
        protocol = SimpleNamespace(ROOT=repo, run=command, verify=lambda s: self.assertIs(s, state),
            save=lambda name, data: saved.update({name: data}))
        expected = {path: hashlib.sha256(files[path]).hexdigest() for path in recovery.RECOVERY_FILES}
        return recovery, protocol, state, expected, calls, saved

    def test_recovery_archive_verifies_immutable_identity_and_exact_reviewed_delta(self):
        import tempfile
        from unittest.mock import patch
        temp_root = os.environ.get('RUNNER_TEMP') or os.environ.get('TMPDIR')
        self.assertTrue(temp_root, 'Launcher unit runtime must have an explicit owned/runner temp root')
        with tempfile.TemporaryDirectory(prefix='s17-recovery-protocol-', dir=temp_root) as path:
            recovery, protocol, state, expected, calls, saved = self.recovery_fixture(Path(path))
            self.assertEqual(recovery.RECOVERY_SHA, '21b659606c0f08ebdb371ad495e8c2e33992a3d5')
            self.assertEqual(recovery.RECOVERY_TREE, '450763d5249523cd782f1fad9d091b4fdbeced2e')
            self.assertEqual(recovery.RECOVERY_FILES['api.py'], 'de974985f7166f0de4820dfee15b3903467e3d3bc93af98aef582197f4c0ee12')
            self.assertEqual(recovery.RECOVERY_FILES['routers/drafting.py'], 'b59c36ebff9d66d3fd064647dbfbb1432a203d3a32c77eb65a2c41e59742fcdc')
            self.assertEqual(recovery.RECOVERY_FILES['routers/multi_agent.py'], '479798d6eb6497797bc05faa02f20bc88bae1b344250a808ea56da8830f47782')
            with patch.dict(os.environ, {'R13_LAB_SUITE': 'beni', 'GITHUB_ACTIONS': 'true'}), patch.object(recovery, 'RECOVERY_FILES', expected):
                recovery.prepare_recovery(protocol, state)
            proof = saved['upgrade-recovery-source-c1.json']
            self.assertEqual(proof['changed_paths'], ['api.py', 'routers/drafting.py', 'routers/multi_agent.py'])
            self.assertEqual(proof['commit'], recovery.RECOVERY_SHA)
            self.assertFalse(proof['beni_enabled'])
            self.assertEqual({p: proof['files'][p] for p in expected}, expected)
            self.assertTrue((Path(state['upgrade_recovery_path']) / 'api.py').is_file())
            self.assertTrue(any(args[1] == 'archive' and args[-1] == recovery.RECOVERY_SHA for args in calls))
        self.assertFalse(Path(path).exists())

    def test_recovery_archive_rejects_extra_path_before_archive_or_switch(self):
        import tempfile
        from unittest.mock import patch
        temp_root = os.environ.get('RUNNER_TEMP') or os.environ.get('TMPDIR')
        self.assertTrue(temp_root, 'Launcher unit runtime must have an explicit owned/runner temp root')
        with tempfile.TemporaryDirectory(prefix='s17-recovery-protocol-', dir=temp_root) as path:
            recovery, protocol, state, expected, calls, saved = self.recovery_fixture(Path(path), extra_path=True)
            with patch.dict(os.environ, {'R13_LAB_SUITE': 'beni', 'GITHUB_ACTIONS': 'true'}), patch.object(recovery, 'RECOVERY_FILES', expected):
                with self.assertRaisesRegex(AssertionError, 'exceeds its exact reviewed files'):
                    recovery.prepare_recovery(protocol, state)
            self.assertFalse(any(args[1] == 'archive' for args in calls))
            self.assertNotIn('upgrade_recovery_path', state)
            self.assertEqual(saved, {})
        self.assertFalse(Path(path).exists())

    def test_recovery_baseline_is_immutable_and_never_qualified_acceptance(self):
        from scripts.s17_beni_lab import upgrade_runtime as recovery
        self.assertEqual(recovery.RECOVERY_BASELINE_SHA, 'f28344ee13f0df90c2ae6c07300fe3075102e963')
        self.assertEqual(recovery.RECOVERY_BASELINE_TREE, '1c5302abb75eecacbfac32dc63924c651c7414e4')
        self.assertEqual(sorted(recovery.RECOVERY_BASELINE_FILES), ['api.py', 'routers/drafting.py'])
        self.assertNotEqual(recovery.RECOVERY_SHA, recovery.RECOVERY_BASELINE_SHA)
        tree = ast.parse((ROOT / 'scripts/s17_beni_lab/upgrade_app.py').read_text())
        diagnostic = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == 'phase_r9_baseline')
        text = ast.get_source_segment((ROOT / 'scripts/s17_beni_lab/upgrade_app.py').read_text(), diagnostic)
        self.assertIn("'UNQUALIFIED_BASELINE_DIAGNOSTIC_NOT_ACCEPTANCE'", text)
        self.assertIn("'OBSERVATION_COMPLETE'", text)
        self.assertIn("'RED'", text)
        self.assertNotIn("'PASS'", text)

    def test_docx_observer_forwards_original_messages(self):
        import asyncio
        tree = ast.parse((runner.HERE / 'app_entry.py').read_text())
        observer = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef)
                        and n.name == 'observe_docx_app')
        payload = b'PK\x03\x04synthetic-original-response'
        messages = [{'type': 'http.response.start', 'status': 200,
                     'headers': [(b'content-type', b'application/vnd.openxmlformats-officedocument.wordprocessingml.document')]},
                    {'type': 'http.response.body', 'body': payload[:2], 'more_body': True},
                    {'type': 'http.response.body', 'body': payload[2:], 'more_body': False}]
        forwarded, events = [], []
        scope = {'path_params': {'staging_id': 'synthetic-id'}}
        receive = object()
        async def original(s, r, send):
            self.assertIs(s, scope); self.assertIs(r, receive)
            for message in messages:
                await send(message)
        async def send(message):
            self.assertEqual(events, [])  # completion witness follows send
            forwarded.append(message)
        namespace = {'hashlib': hashlib, 'original_docx_app': original,
                     'record': lambda kind, **data: events.append({'kind': kind, **data})}
        exec(compile(ast.Module(body=[observer], type_ignores=[]), 'actual-docx-observer', 'exec'), namespace)
        asyncio.run(namespace['observe_docx_app'](scope, receive, send))
        self.assertEqual(len(events), 1)
        self.assertEqual(len(forwarded), len(messages))
        self.assertTrue(all(a is b for a, b in zip(messages, forwarded)))
        self.assertEqual(events[0]['staging_id'], 'synthetic-id')
        self.assertEqual(events[0]['bytes'], len(payload))
        self.assertEqual(events[0]['sha256'], hashlib.sha256(payload).hexdigest())
        events.clear()
        async def failed_send(message):
            if message['type'] == 'http.response.body' and not message.get('more_body', False):
                raise RuntimeError('synthetic send failed')
        with self.assertRaisesRegex(RuntimeError, 'synthetic send failed'):
            asyncio.run(namespace['observe_docx_app'](scope, receive, failed_send))
        self.assertEqual(events, [])  # no success witness for failed forwarding

    def test_beni_download_compares_exact_entity_bytes(self):
        import gzip
        from scripts.s17_beni_lab.browser import docx_entity_body
        entity = b'PK\x03\x04synthetic-transport-probe'
        self.assertEqual(docx_entity_body(entity, ''), (entity, 'ZIP_ENTITY'))
        self.assertEqual(docx_entity_body(entity, 'gzip'), (entity, 'ZIP_ENTITY'))
        self.assertEqual(docx_entity_body(gzip.compress(entity), 'gzip'),
                         (entity, 'GZIP_CONTENT_CODING'))
        for body, encoding in [(gzip.compress(entity), ''),
                               (b'not a ZIP', 'gzip'),
                               (gzip.compress(b'not a ZIP'), 'gzip')]:
            with self.subTest(encoding=encoding, prefix=body[:2].hex()):
                with self.assertRaises((AssertionError, OSError)):
                    docx_entity_body(body, encoding)

    def test_transport_regression_keeps_production_guard_enabled(self):
        tree = ast.parse((runner.HERE / 'runner.py').read_text())
        settings = next(ast.literal_eval(n.value) for n in ast.walk(tree)
                        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'unit_env' for t in n.targets))
        guard = runpy.run_path(str(ROOT / 'tests/prod_db_guard.py'))['proveri_konfiguraciju']
        self.assertEqual(guard(settings), [])
        self.assertEqual(settings['VINDEX_TEST_ALLOW_PROD_DB'], '0')
        self.assertEqual(settings['VINDEX_TEST_ALLOW_NETWORK'], '0')
        self.assertTrue(guard({'SUPABASE_URL': 'http://api-gw:8000'}))
        text = (runner.HERE / 'runner.py').read_text()
        self.assertIn("'tests.n09_no_external_network'", text)
        self.assertIn("'--basetemp=/lab/control/transport-runtime/pytest'", text)
        self.assertNotIn('os.environ.update(unit_env)', text)

    def test_authoritative_sql_sources_exist_and_hash(self):
        self.assertGreater(len(sources()), 15)
        for item in manifest():
            if item.get('class') == 'S17_EXACT_PUBLICATION_ONLY_RELEASE_SQL':
                from scripts.s17_beni_lab.release_schema import package_bytes
                self.assertEqual(hashlib.sha256(package_bytes()).hexdigest(), item['package_sha256'])
                for file in item['files']:
                    self.assertEqual(hashlib.sha256((ROOT / file['path']).read_bytes()).hexdigest(), file['sha256'])
                continue
            self.assertEqual(hashlib.sha256((ROOT / item['path']).read_bytes()).hexdigest(), item['sha256'])
        names = [p.name for p in sources()]
        if os.environ.get('R13_LAB_SUITE') == 'beni':
            # Actual browser mutations carry the existing Idempotency-Key.
            # Preserve that server-side boundary with its authoritative store.
            self.assertIn('134_v2_mutation_idempotency.sql', names)
            durable = next(p for p in sources() if p.name.startswith('134_'))
            self.assertEqual(statement_text(durable), durable.read_text(encoding='utf-8-sig'))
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

    def test_beni_target_is_explicit_not_legacy_relabel(self):
        text = (runner.HERE / 'runner.py').read_text()
        self.assertIn("'R13_LAB_SUITE', 'legacy'", text)
        self.assertIn("'scripts/s17_beni_lab/acceptance.py'", text)
        self.assertIn("['run', '--rm', '--no-deps', '--user'", text)
        self.assertIn("uid, gid = os.getuid(), os.getgid()", text)
        self.assertIn("owner.st_uid == uid", text)
        self.assertIn("'override_scope': 'next owned one-shot acceptance producer only'", text)
        native = (ROOT / 'scripts/s17_beni_lab/acceptance.py').read_text()
        self.assertIn("(CONTROL / 'browser-session.json').chmod(0o600)", native)
        self.assertNotIn("browser-session.json').chmod(0o644)", native)
        self.assertIn("'gate13_4': 'NOT_CLAIMED'", text)
        self.assertIn("VINDEX_BENI_ENABLED='1'", text)
        self.assertIn('python -m venv /opt/vindex-s17-browser', text)
        self.assertIn("'app', '/opt/vindex-s17-browser/bin/python'", text)
        self.assertIn("'--control', '/lab/control', '--base', 'http://127.0.0.1:8000'", text)
        self.assertNotIn('58017', text)
        workflow = (ROOT / '.github/workflows/r13-auth-db-storage-lab.yml').read_text()
        self.assertNotIn('requirements-browser.txt', workflow)
        self.assertNotIn('prepare-browser', workflow)
        self.assertNotIn('playwright install', workflow)
        self.assertIn("os.environ.get('R13_CI_LAB')", (ROOT / 'scripts/s17_beni_lab/browser.py').read_text())
        self.assertIn("'codex/s17-beni-target-backend'", (ROOT / '.github/workflows/r13-auth-db-storage-lab.yml').read_text())

    def test_beni_control_protocol_is_scoped(self):
        text = (runner.HERE / 'runner.py').read_text()
        for required in ["'fault-on'", "'fault-off'", "'cap2'", "'cap1000'", "'started_at'", "'host_pid'", "'lab_only': True"]:
            self.assertIn(required, text)
        self.assertIn('REVOKE INSERT ON public.beni_projection FROM service_role;', text)
        self.assertIn('GRANT INSERT ON public.beni_projection TO service_role;', text)
        self.assertNotIn('GRANT ALL', text)
        self.assertIn("'rest_original_max_rows_present'", text)
        self.assertIn("'action': 'single_owned_auth_restart'", text)
        self.assertIn("'health_and_native_db_read_ready': auth_ready", text)
        self.assertIn("SUITE == 'beni' and service == 'db'", text)
        self.assertIn('/auth/v1/admin/users?page=1&per_page=1', text)

    def test_no_private_control_export(self):
        text = (runner.HERE / 'runner.py').read_text()
        self.assertIn("('application-desktop.png', 'application-working-back.png', 'application-390.png', 'application-review-no-approval.png', 'application-failure.png')", text)
        self.assertIn('i:i+24000', text)
        self.assertNotIn("RESULTS.rglob('*')", text)
        self.assertIn("for p in sorted(RESULTS.glob('*.json'))", text)
        self.assertNotIn("print((CONTROL / 'browser-session.json')", text)

    def test_legacy_runtime_nodes_remain_exact_source(self):
        source = (runner.HERE / 'acceptance.py').read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(), '2031f456969a69401cdf674a817dc62c2db10c39d65c49ebedc42960b717fc60')

    def test_historical_n07_preserved_but_not_release_bootstrap(self):
        proposal = ROOT / 'docs/implementation/n07/proposed_n07_atomic_source_decisions.sql'
        self.assertEqual(hashlib.sha256(proposal.read_bytes()).hexdigest(), '23a7831f8ceb09428868afb7242af4253e156cc77a5f3c6d2a809631f1bbef00')
        if runner.SUITE == 'beni':
            names = [p.name for p in sources()]
            for prefix in ('014_', '015_', '016_', '045_', '088_', '090_', '141_'):
                self.assertTrue(any(n.startswith(prefix) for n in names), prefix)
            self.assertNotIn(proposal.name, names)
            self.assertFalse(any(n.startswith('151_') for n in names), '151 must be inside exact atomic release bundle')
            from scripts.s17_beni_lab.release_schema import FILES, package_bytes
            self.assertEqual(FILES, ('migrations/151_beni_operational_projection.sql', 'migrations/152_n06_pending_publication.sql'))
            release = package_bytes().decode('utf-8')
            self.assertNotRegex(release, r'(?is)CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+public\.n06_approve_')
            self.assertIn('n06_publish_client_reply_if_current', release)
            link = next(p for p in sources() if p.name.startswith('014_'))
            columns = statement_text(link)
            self.assertIn(columns, link.read_text(encoding='utf-8-sig'))
            self.assertEqual(columns.count('ALTER TABLE'), 1)
            for name in ('uloga_klijenta', 'napomena', 'kreirano'):
                self.assertIn('ADD COLUMN IF NOT EXISTS ' + name, columns)
            for excluded in ('POLICY', 'ROW LEVEL SECURITY', 'GRANT '):
                self.assertNotIn(excluded, columns)
            firm = next(p for p in sources() if p.name.startswith('045_'))
            selected = statement_text(firm)
            self.assertIn(selected, firm.read_text(encoding='utf-8-sig'))
            self.assertNotIn('CREATE TABLE', selected)
            self.assertIn('ADD COLUMN IF NOT EXISTS settings', selected)
            ledger = next(p for p in sources() if p.name.startswith('090_'))
            events = statement_text(ledger)
            self.assertEqual(events.count('ALTER TABLE'), 1)
            self.assertIn('ALTER TABLE public.events', events)
            self.assertNotIn('ALTER TABLE public.audit_immutable', events)
            self.assertNotIn('GRANT ', events)

    def test_platform_role_dependency_is_not_omitted(self):
        lock = json.loads((runner.HERE / 'sources.json').read_text())
        self.assertIn('docker/volumes/db/webhooks.sql', lock['files'])
        self.assertIn('/docker-entrypoint-initdb.d/init-scripts/98-webhooks.sql', (runner.HERE / 'runner.py').read_text())


if __name__ == '__main__': unittest.main(verbosity=2)
