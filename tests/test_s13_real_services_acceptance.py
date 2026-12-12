"""Offline harness checks, NOT the S13 browser/GoTrue/PostgREST acceptance."""
import ast
from contextlib import redirect_stdout
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.r13_ci_lab import s13_acceptance as a, s13_app as app, s13_browser as browser


class Admission(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='s13-admission-', dir=os.environ.get('RUNNER_TEMP'))
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        def command(args, **kw):
            return subprocess.run(args, cwd=self.root, capture_output=True, text=True, check=True, timeout=10, **kw)
        self.r = SimpleNamespace(ROOT=self.root, run=command)
        def git(*args):
            return command(['git', '-c', 'user.name=Synthetic', '-c', 'user.email=test@example.invalid', *args]).stdout.strip()
        self.git = git
        git('init', '-b', 'main')
        (self.root / 'input.txt').write_text('SYNTHETIC base')
        git('add', '.'); git('commit', '-m', 'base')
        base = git('rev-parse', 'HEAD')
        git('checkout', '-b', a.BRANCH)
        (self.root / 'change.txt').write_text('SYNTHETIC change')
        git('add', '.'); git('commit', '-m', 'head')
        head = git('rev-parse', 'HEAD')
        git('checkout', 'main'); git('merge', '--no-ff', a.BRANCH, '-m', 'merge')
        merge = git('rev-parse', 'HEAD')
        git('update-ref', 'refs/remotes/pull/1/merge', merge)
        self.event = {'number': 1, 'repository': {'full_name': a.REPO, 'private': False},
                      'pull_request': {'number': 1, 'merge_commit_sha': None,
                          'head': {'repo': {'full_name': a.REPO}, 'ref': a.BRANCH, 'sha': head},
                          'base': {'repo': {'full_name': a.REPO}, 'ref': 'main', 'sha': base}}}
        # Outside checkout: an event file inside the source would correctly fail dirty check.
        self.event_file = self.root.parent / (self.root.name + '-event.json')
        self.addCleanup(self.event_file.unlink, missing_ok=True)
        self.env = {'GITHUB_ACTIONS': 'true', 'GITHUB_EVENT_NAME': 'pull_request', 'GITHUB_REPOSITORY': a.REPO,
                    'GITHUB_HEAD_REF': a.BRANCH, 'GITHUB_BASE_REF': 'main', 'GITHUB_REF': 'refs/pull/1/merge',
                    'GITHUB_SHA': merge, 'GITHUB_EVENT_PATH': str(self.event_file)}

    def identity(self):
        self.event_file.write_text(json.dumps(self.event))
        return a.identity(self.r, self.env)

    def test_real_git_merge_identity_includes_actual_tree(self):
        proof = self.identity()
        self.assertEqual(proof['tree'], self.git('rev-parse', 'HEAD^{tree}'))
        self.assertEqual(proof['execution_sha'], self.env['GITHUB_SHA'])

    def test_wrong_source_branch_or_private_repo_refused(self):
        for mutation in ('fork', 'destination', 'branch', 'base', 'private', 'missing'):
            with self.subTest(mutation=mutation):
                original = copy.deepcopy(self.event)
                if mutation == 'fork': self.event['pull_request']['head']['repo']['full_name'] = 'foreign/repo'
                elif mutation == 'destination': self.event['repository']['full_name'] = 'foreign/repo'
                elif mutation == 'branch': self.event['pull_request']['head']['ref'] = 'main'
                elif mutation == 'base': self.event['pull_request']['base']['repo']['full_name'] = 'foreign/repo'
                elif mutation == 'private': self.event['repository']['private'] = True
                else: del self.event['repository']['private']
                with self.assertRaises(ValueError): self.identity()
                self.event = original

    def test_parent_order_or_claimed_sha_refused(self):
        self.event['pull_request']['head']['sha'], self.event['pull_request']['base']['sha'] = (
            self.event['pull_request']['base']['sha'], self.event['pull_request']['head']['sha'])
        with self.assertRaisesRegex(ValueError, 'ACTUAL_CHECKOUT'): self.identity()

    def test_missing_ref_or_git_object_fails(self):
        self.git('update-ref', '-d', 'refs/remotes/pull/1/merge')
        with self.assertRaises(subprocess.CalledProcessError): self.identity()

    def test_wrong_checkout_sha_refused(self):
        self.env['GITHUB_SHA'] = 'f' * 40
        with self.assertRaises(ValueError): self.identity()

    def test_dirty_source_refused(self):
        (self.root / 'unexpected.txt').write_text('changed')
        with self.assertRaisesRegex(ValueError, 'DIRTY'): self.identity()


class Boundaries(unittest.TestCase):
    def test_runtime_refuses_missing_corrupt_or_relative_tokenizer_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'scripts/r13_ci_lab').mkdir(parents=True)
            spec = {'url': 'https://synthetic.invalid/tokenizer', 'sha256': hashlib.sha256(b'fixture').hexdigest()}
            (root / 'scripts/r13_ci_lab/sources.json').write_text(json.dumps({'tokenizer': spec}))
            cache = root / 'cache'; cache.mkdir()
            path = cache / hashlib.sha1(spec['url'].encode()).hexdigest()
            with patch.object(app, 'ROOT', root), patch.dict(os.environ, {'TIKTOKEN_CACHE_DIR': str(cache)}):
                with self.assertRaisesRegex(ValueError, 'CACHE_MISSING'): app.verify_tokenizer_cache()
                path.write_bytes(b'corrupt')
                with self.assertRaisesRegex(ValueError, 'CACHE_INVALID'): app.verify_tokenizer_cache()
                path.write_bytes(b'fixture'); app.verify_tokenizer_cache()
                with patch.dict(os.environ, {'TIKTOKEN_CACHE_DIR': 'relative'}):
                    with self.assertRaisesRegex(ValueError, 'CACHE_MISSING'): app.verify_tokenizer_cache()

    def test_build_prepares_hash_locked_tokenizer_before_isolated_runtime(self):
        with tempfile.TemporaryDirectory() as folder:
            def command(args, **kwargs):
                if args[:3] == ['docker', 'image', 'inspect']:
                    return SimpleNamespace(stdout=json.dumps([{'Id': 'synthetic-image', 'RepoDigests': ['python@sha256:' + 'a'*64]}]))
                return SimpleNamespace(stdout='')
            r = SimpleNamespace(BASE=Path(folder), run=command, app_tag=lambda: 'owned-synthetic', save=lambda *args: None)
            with patch.dict(os.environ, {'GITHUB_RUN_ID': '1', 'GITHUB_RUN_ATTEMPT': '1', 'GITHUB_SHA': 'a'*40}):
                a.build(r)
            source = (Path(folder) / 'Dockerfile.s13').read_text()
            self.assertIn('ENV TIKTOKEN_CACHE_DIR=/opt/vindex-r13-tokenizer', source)
            self.assertIn("read_file_cached(s['url'],s['sha256'])", source)
            self.assertIn("tiktoken.get_encoding(s['name'])", source)

    def test_schema_exact_files_exclude_auth_standin(self):
        sources = list(a.schema())
        self.assertEqual(len(sources), 11)
        self.assertEqual(sources[2][0]['path'], 'migrations/003_billing.sql')
        for info, sql in sources:
            self.assertEqual(info['bytes'], len((a.ROOT / info['path']).read_bytes()))
            self.assertNotIn('CREATE SCHEMA auth', sql)
            self.assertNotIn('CREATE FUNCTION auth.uid()', sql)
            self.assertNotIn('bootstrap.sql', info['path'])

    def test_configure_uses_actual_gateway_and_disables_features_without_ports(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'compose.json'
            path.write_text(json.dumps({'services': {'app': {'environment': {}},
                'auth': {'environment': {}}, 'db': {'ports': ['127.0.0.1:1:5432']}}}))
            a.configure(None, {'compose': str(path)})
            config = json.loads(path.read_text(encoding='utf-8'))
            self.assertFalse(any('ports' in s for s in config['services'].values()))
            env = config['services']['app']['environment']
            self.assertEqual(env['VINDEX_BENI_OFFICE_ENABLED'], '0')
            self.assertEqual(env['VINDEX_MAILBOX_ENABLED'], '0')
            self.assertEqual(config['services']['app']['command'][-1], 'scripts/r13_ci_lab/s13_app.py')

    def test_network_destination_is_exact_not_generic_loopback_or_https(self):
        self.assertTrue(app.allowed_destination('api-gw', 8000))
        self.assertFalse(app.allowed_destination('api-gw.example.invalid', 8000))
        self.assertFalse(app.allowed_destination('127.0.0.1', 5432))
        self.assertFalse(app.allowed_destination('example.invalid', 443))

    def test_gateway_normalization_keeps_exact_host_port_boundary(self):
        for host, port in ((b'api-gw', 8000), ('api-gw', '8000'), ('api-gw', 8000)):
            self.assertTrue(app.allowed_destination(host, port))
        for host, port in ((b'api-gw.invalid', 8000), ('api-gw', 443), (b'\xff', 8000),
                           ('api-gw', True), ('api-gw', '8000.0'), ('api-gw', '8000/'),
                           ('api-gw', '0'), ('api-gw', '65536')):
            self.assertFalse(app.allowed_destination(host, port))

    def test_actual_guard_accepts_byte_host_and_text_port_without_denial(self):
        import socket
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(app, 'CONTROL', Path(folder)), \
             patch.object(socket, 'getaddrinfo', return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('172.20.0.2', 8000))]) as real_dns, \
             patch.object(socket.socket, 'connect'), patch.object(socket.socket, 'connect_ex'):
            app.install_network_guard()
            for host, port in ((b'api-gw', 8000), ('api-gw', '8000'), ('api-gw', 8000)):
                socket.getaddrinfo(host, port)
            real_dns.assert_called_with('api-gw', 8000)
            events = [json.loads(x) for x in (Path(folder) / 's13-egress.jsonl').read_text().splitlines()]
            self.assertFalse(any(x['kind'] == 'DENIED' for x in events))
            self.assertEqual(sum(x['kind'] == 'LOCAL_DNS' for x in events), 3)

    def test_terminal_audit_records_observed_denial_before_rejecting_it(self):
        proof = {'external_requests': []}
        events = [{'kind': 'CANARY'}, {'kind': 'LOCAL_CONNECT'}, {'kind': 'DENIED', 'operation': 'connect'}]
        with self.assertRaisesRegex(AssertionError, 'S13_APP_OUTBOUND_DENIED'):
            browser.network_audit(proof, events)
        self.assertEqual(proof['app_network_counts']['DENIED'], 1)
        self.assertEqual(proof['app_denials'], [events[-1]])
        self.assertNotIn('status', proof)

    def test_terminal_audit_positive_and_missing_or_external_evidence(self):
        proof = {'external_requests': []}
        browser.network_audit(proof, [{'kind': 'CANARY'}, {'kind': 'LOCAL_CONNECT'}])
        self.assertEqual(proof['app_network_counts']['DENIED'], 0)
        for events, external, code in (([], [], 'EVIDENCE_MISSING'),
                                       ([{'kind': 'LOCAL_CONNECT'}], ['blocked'], 'EXTERNAL_REQUEST'),
                                       ([{'kind': 'CANARY'}], [], 'CONNECT_NOT_OBSERVED')):
            with self.assertRaisesRegex(AssertionError, code):
                browser.network_audit({'external_requests': external}, events)

    def test_replay_requires_cached_same_result_and_one_unchanged_entry(self):
        entry = {'id': 'entry', 'matter': 'matter', 'owner': 'owner', 'amount': '1200.50',
                 'billed': False, 'invoice': None, 'description': 'SYNTHETIC'}
        state = {'entries': [entry], 'invoices': 0}
        response = {'status': 200, 'replayed': 'true', 'entry': 'entry'}
        proof = {'steps': {}}
        browser.replay_result(proof, 'repeat', response, state, 'matter', 'owner', entry, 'hash')
        self.assertEqual(proof['steps']['repeat']['status'], 'PASS')
        for changed in ({**response, 'replayed': None}, {**response, 'entry': 'other'}, {**response, 'status': 409}):
            with self.assertRaises(AssertionError):
                browser.replay_result({'steps': {}}, 'repeat', changed, state, 'matter', 'owner', entry, 'hash')
        with self.assertRaises(AssertionError):
            browser.replay_result({'steps': {}}, 'repeat', response, {'entries': [entry, entry], 'invoices': 0}, 'matter', 'owner', entry, 'hash')

    def test_outside_actions_is_blocked_before_docker(self):
        r = SimpleNamespace(run=lambda *args: self.fail('Docker called before host admission'))
        with patch.object(a.sys, 'platform', 'win32'):
            with self.assertRaisesRegex(ValueError, 'NONROOT_PY311'): a.preflight(r)

    def test_business_writes_are_limited_to_work_and_explicit_fee(self):
        self.assertTrue(app.allowed_request('POST', '/billing/entries'))
        for path in ('/billing/faktura', '/billing/send', '/api/agents/run', '/api/mailboxes/gmail/connect', '/api/push/send'):
            self.assertFalse(app.allowed_request('POST', path), path)
        self.assertFalse(app.allowed_request('DELETE', '/billing/entries'))

    def test_real_installed_network_guard_blocks_lookup_and_connect_without_egress(self):
        import socket
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(app, 'CONTROL', Path(folder)), \
             patch.object(socket, 'getaddrinfo', return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('172.20.0.2', 8000))]), \
             patch.object(socket.socket, 'connect', return_value=None) as actual_connect, \
             patch.object(socket.socket, 'connect_ex', return_value=0):
            app.install_network_guard()
            fake_socket = SimpleNamespace(family=socket.AF_INET)
            socket.socket.connect(fake_socket, ('172.20.0.2', 8000))
            actual_connect.assert_called_once_with(fake_socket, ('172.20.0.2', 8000))
            for action in (lambda: socket.getaddrinfo('outside.invalid', 443),
                           lambda: socket.socket.connect(fake_socket, ('192.0.2.1', 443)),
                           lambda: socket.socket.connect_ex(fake_socket, ('192.0.2.1', 443))):
                with self.assertRaisesRegex(RuntimeError, 'S13_OUTBOUND_DENIED'): action()
            events = [json.loads(x) for x in (Path(folder) / 's13-egress.jsonl').read_text().splitlines()]
            self.assertEqual(sum(x['kind'] == 'CANARY_DENIED' for x in events), 1)
            self.assertEqual(sum(x['kind'] == 'DENIED' for x in events), 3)
            self.assertEqual(sum(x['kind'] == 'LOCAL_CONNECT' for x in events), 1)

    def test_no_auth_transport_or_handler_overrides_in_entrypoint(self):
        source = Path(app.__file__).read_text(encoding='utf-8')
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Attribute):
                        self.assertNotIn(target.attr, ('_verify_token', '_get_supa', 'dependency_overrides'))
        self.assertIn("app.mount('/', api.app)", source)
        self.assertNotIn('pg_transport', source)

    def test_readback_rejects_duplicate_wrong_amount_owner_case_and_paid(self):
        row = {'id': 'entry', 'matter': 'matter', 'owner': 'owner', 'amount': '1200.50',
               'billed': False, 'invoice': None, 'description': 'SYNTHETIC'}
        state = {'entries': [row], 'invoices': 0}
        self.assertEqual(browser.assert_entry(state, 'matter', 'owner'), row)
        for field, value in (('amount', '1200.51'), ('matter', 'foreign'), ('owner', 'foreign'),
                             ('billed', True), ('invoice', 'invoice')):
            with self.subTest(field=field):
                changed = copy.deepcopy(state); changed['entries'][0][field] = value
                with self.assertRaises(AssertionError): browser.assert_entry(changed, 'matter', 'owner')
        for entries in ([], [row, row]):
            with self.assertRaises(AssertionError): browser.assert_entry({'entries': entries}, 'matter', 'owner')

    def test_restart_never_touches_db_and_requires_real_changed_app_identity(self):
        saved, calls = {}, []
        generations = {'app': 1, 'db': 1, 'auth': 1, 'rest': 1}
        def compose(state, *args):
            calls.append(args); generations['app'] += 1
        r = SimpleNamespace(verify=lambda _: None, service_identity=lambda _, name: {'generation': generations[name]},
            compose=compose, service_ready=lambda *_: True, save=lambda name, data: saved.update({name: data}))
        with patch.object(a, 'observe', return_value={'entries': []}):
            reply = a.control_once(r, {}, {'action': 'restart-app', 'nonce': 'a' * 32})
        self.assertEqual(calls, [('restart', 'app')])
        self.assertFalse(reply['database_reset'])
        self.assertEqual(reply['before']['db'], reply['after']['db'])

    def test_control_rejects_arbitrary_sql_or_db_restart(self):
        for request in ({'action': 'restart-db', 'nonce': 'a' * 32},
                        {'action': 'snapshot', 'nonce': 'a' * 32, 'sql': 'DELETE'},
                        {'action': 'snapshot', 'nonce': '../bad'}):
            with self.assertRaises(ValueError): a.control_once(None, {}, request)

    def test_restart_rejects_database_restart_and_unchanged_app(self):
        for change in ('db', 'none'):
            with self.subTest(change=change):
                gen = {'app': 1, 'db': 1, 'auth': 1, 'rest': 1}
                def compose(*_):
                    if change != 'none': gen[change] += 1
                r = SimpleNamespace(verify=lambda _: None, service_identity=lambda _, name: dict(generation=gen[name]),
                                    compose=compose, service_ready=lambda *_: True)
                with self.assertRaisesRegex(ValueError, 'RESTART_IDENTITY'):
                    a.control_once(r, {}, {'action': 'restart-app', 'nonce': 'a' * 32})

    def test_pg_observer_uses_read_only_transaction_after_ownership_verification(self):
        calls = []
        def compose(_, *args, **kw):
            self.assertEqual(calls, ['verified'])
            self.assertIn('-qAt', args)
            self.assertTrue(kw['data'].startswith('BEGIN READ ONLY;'))
            self.assertNotIn('INSERT', kw['data'])
            return SimpleNamespace(stdout='{"entries":[],"invoices":0,"work":[]}')
        r = SimpleNamespace(verify=lambda _: calls.append('verified'), compose=compose)
        self.assertEqual(a.observe(r, {})['entries'], [])

    def test_cleanup_checks_exact_owned_path_before_delete(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            (base / 'active.json').write_text(json.dumps({'project': 's13accept-1-1-lab-c1',
                                                        'folder': '/foreign', 'compose': '/foreign/compose.json'}))
            r = SimpleNamespace(BASE=base, cleanup=lambda _: self.fail('unsafe delete'))
            with patch.dict(os.environ, {'GITHUB_RUN_ID': '1', 'GITHUB_RUN_ATTEMPT': '1'}):
                with self.assertRaises(AssertionError): a.cleanup(r)

    def test_failed_execution_still_cleans_and_keeps_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            saved, calls = {}, []
            r = SimpleNamespace(save=lambda name, value: saved.update({name: value}))
            with patch.dict(os.environ, {'RUNNER_TEMP': folder, 'GITHUB_RUN_ID': '1', 'GITHUB_RUN_ATTEMPT': '1'}), \
                 patch.object(a, 'preflight', return_value={}), \
                 patch.object(a, 'execute', side_effect=RuntimeError('S13_BROWSER_ACCEPTANCE_FAILED')), \
                 patch.object(a, 'cleanup', side_effect=lambda _: calls.append('cleanup') or True), \
                 patch.object(a, 'export'):
                self.assertEqual(a.main(r), 2)
            self.assertEqual(calls, ['cleanup'])
            self.assertEqual(saved['s13-result.json']['acceptance'], 'NOT_PASSED')

    def test_unadmitted_host_never_cleans_other_docker_resources(self):
        with tempfile.TemporaryDirectory() as folder:
            r = SimpleNamespace(save=lambda *_: None)
            with patch.dict(os.environ, {'RUNNER_TEMP': folder, 'GITHUB_RUN_ID': '1', 'GITHUB_RUN_ATTEMPT': '1'}), \
                 patch.object(a, 'preflight', side_effect=ValueError('S13_UNAPPROVED_SOURCE')), \
                 patch.object(a, 'cleanup', side_effect=AssertionError('cleanup called')), patch.object(a, 'export'):
                self.assertEqual(a.main(r), 2)

    def test_cleanup_only_preserves_first_acceptance_manifest(self):
        with tempfile.TemporaryDirectory() as folder:
            saved = {'s13-result.json': {'acceptance': 'PASS'}}
            r = SimpleNamespace(save=lambda name, value: saved.update({name: value}))
            with patch.dict(os.environ, {'RUNNER_TEMP': folder, 'GITHUB_RUN_ID': '1', 'GITHUB_RUN_ATTEMPT': '1'}), \
                 patch.object(a, 'preflight', return_value={}), patch.object(a, 'cleanup', return_value=True), \
                 patch.object(a, 'export'):
                self.assertEqual(a.main(r, cleanup_only=True), 0)
            self.assertEqual(saved['s13-result.json']['acceptance'], 'PASS')
            self.assertEqual(saved['s13-cleanup-result.json']['exit'], 0)

    def test_export_only_synthetic_allowlist_never_private_session(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 's13-result.json').write_text('{"exit":2}')
            (root / 's13-private.json').write_text('PRIVATE_TEST_CANARY')
            output = io.StringIO()
            with redirect_stdout(output): a.export(root)
            self.assertNotIn('PRIVATE_TEST_CANARY', output.getvalue())
            self.assertNotIn('s13-private.json', output.getvalue())
            self.assertIn('s13-result.json', output.getvalue())

    def test_workflow_standard_runner_no_artifact_cache_or_write_permissions(self):
        import yaml
        workflow = yaml.safe_load((a.ROOT / '.github/workflows/s13-acceptance.yml').read_text(encoding='utf-8'))
        job = workflow['jobs']['s13-real-services']
        self.assertEqual(job['runs-on'], 'ubuntu-24.04')
        self.assertEqual(workflow['permissions'], {'contents': 'read'})
        self.assertIn(a.BRANCH, job['if'])
        source = (a.ROOT / '.github/workflows/s13-acceptance.yml').read_text(encoding='utf-8')
        self.assertNotIn('upload-artifact@', source)
        self.assertNotIn('actions/cache@', source)
        cleanup = job['steps'][-1]
        self.assertEqual(cleanup['if'], 'always()')
        self.assertIn('s13-cleanup', cleanup['run'])


if __name__ == '__main__':
    unittest.main()
