"""S13 acceptance orchestration only. Reuse owned official-service launcher.

No hosted URL, database adoption, business writer, Auth replacement or alternate
DB client. Build/download first, then internal-network runtime; finally cleanup.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
REPO = 'benny13n-creator/vindex-ai'
BRANCH = 'codex/s13-real-services-acceptance-local'
FILES = ('supabase_setup.sql', 'migrations/002_klijenti_crm.sql',
         'migrations/003_billing.sql', 'migrations/014_security_fixes.sql',
         'migrations/015_predmeti_extra_fields.sql', 'migrations/016_evidence_vault.sql',
         'migrations/018_kancelarija.sql', 'migrations/042_mesecna_upotreba_db.sql',
         'migrations/045_firm_intelligence.sql', 'migrations/088_staging_memory.sql',
         'migrations/134_v2_mutation_idempotency.sql')


def schema():
    for name in FILES:
        raw = (ROOT / name).read_bytes()
        text = raw.decode('utf-8-sig')
        selection = 'complete canonical file'
        if name.startswith('migrations/014_'):
            # Same exact Fix2 dependency as existing launcher; no old RLS fix.
            text = text[text.index('ALTER TABLE public.predmet_klijenti', text.index('-- Fix 2:')):]
            assert text.count('ALTER TABLE') == 1 and text.rstrip().endswith('now();')
            selection = 'verbatim Fix2 client-link columns'
        yield {'path': name, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
               'executed_sha256': hashlib.sha256(text.encode()).hexdigest(), 'selection': selection}, text


def identity(r, env):
    from scripts.beni_office_lab.ci_identity import _event, _field, _oid
    event = _event(env)
    pr = event.get('pull_request', {})
    if (env.get('GITHUB_ACTIONS') != 'true' or env.get('GITHUB_EVENT_NAME') != 'pull_request'
        or env.get('GITHUB_REPOSITORY') != REPO or _field(event, 'repository', 'full_name') != REPO
        or _field(event, 'repository', 'private') is not False
        or _field(pr, 'head', 'repo', 'full_name') != REPO
        or _field(pr, 'base', 'repo', 'full_name') != REPO
        or _field(pr, 'head', 'ref') != BRANCH or env.get('GITHUB_HEAD_REF') != BRANCH
        or _field(pr, 'base', 'ref') != 'main' or env.get('GITHUB_BASE_REF') != 'main'):
        raise ValueError('S13_UNAPPROVED_SOURCE')
    n = event.get('number')
    base, head = _field(pr, 'base', 'sha'), _field(pr, 'head', 'sha')
    if (type(n) is not int or n <= 0 or pr.get('number') != n
        or not all(_oid(v) for v in (base, head, env.get('GITHUB_SHA')))
        or env.get('GITHUB_REF') != f'refs/pull/{n}/merge'):
        raise ValueError('S13_EVENT_IDENTITY_INVALID')
    def git(*args):
        return r.run(['git', *args]).stdout.strip()
    if Path(git('rev-parse', '--show-toplevel')).resolve() != r.ROOT.resolve():
        raise ValueError('S13_CHECKOUT_ROOT_MISMATCH')
    actual = git('rev-parse', '--verify', 'HEAD')
    ref = git('rev-parse', '--verify', f'refs/remotes/pull/{n}/merge')
    parents = git('show', '-s', '--format=%P', actual).split()
    tree = git('rev-parse', '--verify', 'HEAD^{tree}')
    if actual != env['GITHUB_SHA'] or ref != actual or parents != [base, head] or not _oid(tree):
        raise ValueError('S13_ACTUAL_CHECKOUT_MISMATCH')
    for obj, kind in ((actual, 'commit'), (head, 'commit'), (base, 'commit'), (tree, 'tree')):
        if git('cat-file', '-t', obj) != kind:
            raise ValueError('S13_GIT_OBJECT_REQUIRED')
    if git('status', '--porcelain'):
        raise ValueError('S13_DIRTY_CHECKOUT')
    return {'execution_sha': actual, 'tree': tree, 'head_sha': head, 'base_sha': base,
            'parents': parents, 'repository': REPO, 'branch': BRANCH}


def preflight(r):
    # Fail before Docker/build/up/schema on wrong host, source, or ambient secret.
    if sys.platform != 'linux' or sys.version_info[:2] != (3, 11) or os.geteuid() == 0:
        raise ValueError('S13_UBUNTU_NONROOT_PY311_REQUIRED')
    if (os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted'
        or os.environ.get('RUNNER_OS') != 'Linux'
        or not Path('/etc/os-release').is_file()
        or 'VERSION_ID="24.04"' not in Path('/etc/os-release').read_text(encoding='utf-8')):
        raise ValueError('S13_STANDARD_UBUNTU24_REQUIRED')
    if any(ROOT.glob('.env*')):
        # Tracked templates are harmless; private runtime files are not.
        for path in ROOT.glob('.env*'):
            if path.name not in ('.env.example', '.env.template'):
                raise ValueError('S13_ENV_FILE_REFUSED')
    if any(os.environ.get(k) for k in ('SUPABASE_URL', 'SUPABASE_SERVICE_KEY', 'DATABASE_URL',
                                       'PGPASSWORD', 'OPENAI_API_KEY', 'PINECONE_API_KEY')):
        raise ValueError('S13_AMBIENT_CREDENTIAL_REFUSED')
    for key in ('GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT'):
        if not re.fullmatch('[1-9][0-9]*', os.environ.get(key, '')):
            raise ValueError('S13_RUN_ID_REQUIRED')
    if not Path(os.environ.get('RUNNER_TEMP', '')).is_absolute():
        raise ValueError('S13_RUNNER_TEMP_REQUIRED')
    source = identity(r, os.environ)
    r.run(['docker', 'version']); r.run(['docker', 'compose', 'version'])
    return source


def observe(r, s):
    # Independent real PG observer, read-only, never a business write adapter.
    r.verify(s)
    query = """BEGIN READ ONLY;
SELECT json_build_object('entries',coalesce((SELECT json_agg(json_build_object(
 'id',id,'owner',user_id,'matter',predmet_id,'amount',iznos_rsd::text,
 'billed',obracunato,'invoice',faktura_id,'description',opis)) FROM billing_entries),'[]'::json),
 'invoices',(SELECT count(*) FROM fakture),
 'work',coalesce((SELECT json_agg(json_build_object('id',id,'matter',predmet_id,'status',status)) FROM zadaci),'[]'::json))::text;
COMMIT;"""
    result = r.compose(s, 'exec', '-T', 'db', 'psql', '-U', 'postgres', '-d', 'postgres',
                       '-v', 'ON_ERROR_STOP=1', '-qAt', data=query)
    return json.loads(result.stdout.strip())


def control_once(r, s, request):
    action = request.get('action')
    if set(request) != {'action', 'nonce'} or not re.fullmatch('[a-f0-9]{32}', request['nonce']):
        raise ValueError('S13_CONTROL_INVALID')
    if action == 'snapshot':
        return {'ok': True, 'nonce': request['nonce'], 'state': observe(r, s)}
    if action != 'restart-app':
        raise ValueError('S13_CONTROL_ACTION_REFUSED')
    r.verify(s)
    before = {k: r.service_identity(s, k) for k in ('app', 'db', 'auth', 'rest')}
    r.compose(s, 'restart', 'app')
    if not r.service_ready(s, 'app'):
        raise ValueError('S13_RESTART_NOT_READY')
    after = {k: r.service_identity(s, k) for k in before}
    if before['app'] == after['app'] or any(before[k] != after[k] for k in ('db', 'auth', 'rest')):
        raise ValueError('S13_RESTART_IDENTITY_MISMATCH')
    proof = {'ok': True, 'nonce': request['nonce'], 'before': before, 'after': after,
             'state': observe(r, s), 'database_reset': False}
    r.save('s13-restart.json', proof)
    return proof


def controller(r, s, stop):
    folder = Path(s['folder']) / 'control'
    while not stop.wait(.05):
        path = folder / 's13-request.json'
        if not path.exists():
            continue
        try:
            request = json.loads(path.read_text(encoding='utf-8')); path.unlink()
            response = control_once(r, s, request)
        except Exception as exc:
            response = {'ok': False, 'error_type': type(exc).__name__}
        pending = folder / 's13-response.pending'
        pending.write_text(json.dumps(response)); pending.replace(folder / 's13-response.json')


def configure(r, s):
    path = Path(s['compose']); config = json.loads(path.read_text(encoding='utf-8'))
    env = config['services']['app']['environment']
    env.update(R13_S13_ACCEPTANCE='1', VINDEX_V2_NG_PRIMARY_ENABLED='1',
               VINDEX_BENI_ENABLED='0', VINDEX_BENI_OFFICE_ENABLED='0',
               VINDEX_MAILBOX_ENABLED='0', VINDEX_MAILBOX_POLL_ENABLED='0')
    config['services']['auth']['environment']['GOTRUE_JWT_EXP'] = '3600'
    config['services']['app']['environment']['HOME'] = '/tmp'
    config['services']['app']['command'] = ['python', 'scripts/r13_ci_lab/s13_app.py']
    # No host ports needed: browser and its GoTrue requests run in owned network.
    for service in config['services'].values():
        service.pop('ports', None)
    path.write_text(json.dumps(config)); path.chmod(0o600)


def build(r):
    # Public dependency downloads in build phase only, using existing lockfiles.
    r.run(['docker', 'pull', 'python:3.11-slim'], timeout=240)
    image = json.loads(r.run(['docker', 'image', 'inspect', 'python:3.11-slim']).stdout)[0]
    original = (ROOT / 'Dockerfile').read_text(encoding='utf-8')
    assert original.startswith('FROM python:3.11-slim\n')
    text = original.replace('FROM python:3.11-slim\n', 'FROM ' + image['RepoDigests'][0] + '\n', 1)
    text += ('\nRUN python -m venv /opt/s13-browser && /opt/s13-browser/bin/pip install --no-cache-dir '
             '-r /app/requirements-browser.txt && PLAYWRIGHT_BROWSERS_PATH=/opt/s13-browser-binaries '
             '/opt/s13-browser/bin/python -m playwright install --with-deps chromium\n')
    # Same existing locked tokenizer preparation as runner.execute(): downloads
    # belong to image build, never the isolated application/runtime phase.
    text += ('ENV TIKTOKEN_CACHE_DIR=/opt/vindex-r13-tokenizer\n'
             'RUN python -c "import json,tiktoken; from tiktoken.load import read_file_cached; '
             "s=json.load(open('scripts/r13_ci_lab/sources.json'))['tokenizer']; "
             "read_file_cached(s['url'],s['sha256']); tiktoken.get_encoding(s['name'])" + '"\n')
    path = r.BASE / 'Dockerfile.s13'; path.write_text(text)
    r.run(['docker', 'build', '-f', str(path), '-t', r.app_tag(),
           '--label', 'vindex.r13.run=' + os.environ['GITHUB_RUN_ID'] + '-' + os.environ['GITHUB_RUN_ATTEMPT'],
           '--build-arg', 'GIT_SHA=' + os.environ['GITHUB_SHA'], '.'], timeout=1200)
    r.save('s13-build.json', {'python_image': image['Id'], 'resolved': image['RepoDigests'],
           'dockerfile_sha256': hashlib.sha256(text.encode()).hexdigest(),
           'tokenizer': json.loads((ROOT / 'scripts/r13_ci_lab/sources.json').read_text())['tokenizer'],
           'browser_requirements_sha256': hashlib.sha256((ROOT / 'requirements-browser.txt').read_bytes()).hexdigest()})


def cleanup(r):
    active = r.BASE / 'active.json'
    ok = True
    if active.exists():
        state = json.loads(active.read_text(encoding='utf-8'))
        expected = f"s13accept-{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}-lab-c1"
        assert state['project'] == expected
        assert Path(state['folder']).resolve() == (r.BASE / expected).resolve()
        assert Path(state['compose']).resolve() == (r.BASE / expected / 'compose.json').resolve()
        ok = r.cleanup(state)
        if ok:
            active.unlink()
    image = r.run(['docker', 'image', 'inspect', r.app_tag()], check=False)
    if image.returncode == 0:
        expected = os.environ['GITHUB_RUN_ID'] + '-' + os.environ['GITHUB_RUN_ATTEMPT']
        assert json.loads(image.stdout)[0]['Config']['Labels'].get('vindex.r13.run') == expected
        ok = r.run(['docker', 'image', 'rm', r.app_tag()], check=False).returncode == 0 and ok
    r.save('s13-cleanup.json', {'ok': ok, 'scope': 'exact owned project, volumes, image and private control only'})
    return ok


def execute(r):
    source = preflight(r)
    r.save('source.json', {**source, 'schema': [m for m, _ in schema()], 'source_lock': r.LOCK,
           'auth': 'REAL_GOTRUE', 'application_transport': 'REAL_POSTGREST',
           'RLS': 'actual authenticated role read probes', 'acceptance': 'NOT_RUN',
           'runner': 'ubuntu-24.04 standard', 'additional_billing_design_usd': 0,
           'billing_basis': 'public repo; standard runner; log export only; no cache/artifact upload',
           'account_budget_current_readback': 'UNKNOWN_NOT_CHANGED'})
    upstream = r.download(); build(r)
    s = r.prepare(1, upstream, namespace='s13accept'); configure(r, s)
    (Path(s['folder']) / 'control' / 's13-source.json').write_text(json.dumps(source))
    stop = threading.Event(); thread = None
    try:
        r.compose(s, 'pull', '--quiet', 'db', 'auth', 'rest', 'storage', 'api-gw', timeout=600)
        config = json.loads(Path(s['compose']).read_text(encoding='utf-8')); images = []
        for name, service in config['services'].items():
            image = json.loads(r.run(['docker', 'image', 'inspect', service['image']]).stdout)[0]
            images.append({'service': name, 'declared': service['image'], 'image_id': image['Id'], 'digests': image.get('RepoDigests', [])})
            service['image'] = image['Id']
        Path(s['compose']).write_text(json.dumps(config))
        r.save('s13-services.json', {'images': images, 'official_compose_commit': r.LOCK['upstream_commit']})
        r.compose(s, 'up', '-d', '--pull', 'never', 'db', 'auth', 'rest', 'storage', 'api-gw')
        r.verify(s); r.ready(s)
        # Actual GoTrue schema/roles already installed. No stand-in auth bootstrap.
        r.sql(s, 'BEGIN;\n' + '\n'.join(text for _, text in schema()) + '\nCOMMIT;')
        catalog = r.compose(s, 'exec', '-T', 'db', 'psql', '-U', 'postgres', '-d', 'postgres', '-qAt',
            '-v', 'ON_ERROR_STOP=1', data="""BEGIN READ ONLY;
SELECT json_build_object('postgres_version',current_setting('server_version'),
'roles',(SELECT json_agg(json_build_object('role',rolname,'bypassrls',rolbypassrls,'superuser',rolsuper))
FROM pg_roles WHERE rolname IN ('authenticated','anon','service_role','authenticator')),
'RLS',(SELECT json_agg(json_build_object('table',relname,'enabled',relrowsecurity)) FROM pg_class
WHERE oid IN ('public.predmeti'::regclass,'public.billing_entries'::regclass,'public.zadaci'::regclass)),
'policies',(SELECT json_agg(row_to_json(p)) FROM pg_policies p WHERE schemaname='public'
AND tablename IN ('predmeti','billing_entries','zadaci')))::text;
COMMIT;""")
        catalog = json.loads(catalog.stdout.strip())
        assert len(catalog['RLS']) == 3 and all(x['enabled'] for x in catalog['RLS'])
        assert not next(x for x in catalog['roles'] if x['role'] == 'authenticated')['bypassrls']
        r.save('s13-roles-RLS.json', catalog)
        r.sql(s, "NOTIFY pgrst, 'reload schema';")
        assert r.service_ready(s, 's13-rest'), 'S13_POSTGREST_SCHEMA_NOT_READY'
        user = f'{os.getuid()}:{os.getgid()}'
        setup = r.compose(s, 'run', '--rm', '--no-deps', '--user', user, 'app', 'python',
                          'scripts/r13_ci_lab/s13_fixture.py', check=False, timeout=90)
        if setup.returncode:
            raise RuntimeError('S13_REAL_SERVICE_FIXTURE_FAILED')
        r.compose(s, 'up', '-d', '--pull', 'never', 'app')
        assert r.service_ready(s, 'app'), 'S13_APP_NOT_READY'
        versions = r.compose(s, 'exec', '-T', 'app', 'python', '-m', 'pip', 'freeze', '--all').stdout.splitlines()
        r.save('s13-packages.json', {'application': versions,
            'browser': r.compose(s, 'run', '--rm', '--no-deps', '--user', user, 'app',
                '/opt/s13-browser/bin/python', '-m', 'playwright', '--version').stdout.strip()})
        thread = threading.Thread(target=controller, args=(r, s, stop), daemon=True); thread.start()
        result = r.compose(s, 'run', '--rm', '--no-deps', '--user', user, '-e',
                           'PLAYWRIGHT_BROWSERS_PATH=/opt/s13-browser-binaries', 'app',
                           '/opt/s13-browser/bin/python', 'scripts/r13_ci_lab/s13_browser.py',
                           check=False, timeout=240)
        if result.returncode:
            raise RuntimeError('S13_BROWSER_ACCEPTANCE_FAILED')
        proof = json.loads((Path(s['folder']) / 'control' / 's13-evidence' / 'browser.json').read_text(encoding='utf-8'))
        assert proof['status'] == 'PASS'
        r.save('s13-final-readback.json', observe(r, s))
        assert identity(r, os.environ) == source, 'S13_SOURCE_DRIFT'
        return 0
    finally:
        stop.set()
        if thread:
            thread.join(55)
            if thread.is_alive():
                raise RuntimeError('S13_CONTROL_THREAD_NOT_STOPPED')
        # Only public synthetic evidence, never config/password/session/raw log.
        evidence = Path(s['folder']) / 'control' / 's13-evidence'
        if evidence.exists():
            import shutil
            output = r.RESULTS / 's13-browser'; output.mkdir(exist_ok=True)
            for name in ('browser.json', 'app-network.json', 'before-approval.png', 'approved.png', 'restarted.png', 'failure.png', 'report.csv'):
                if (evidence / name).is_file():
                    shutil.copyfile(evidence / name, output / name)
        fixture = Path(s['folder']) / 'control' / 's13-fixture-proof.json'
        if fixture.is_file():
            r.save('s13-fixture.json', json.loads(fixture.read_text(encoding='utf-8')))


def main(r, cleanup_only=False):
    # Own evidence namespace even within a job that runs other lab commands.
    temp = os.environ.get('RUNNER_TEMP')
    if not temp or not Path(temp).is_absolute():
        print('S13_RUNNER_TEMP_REQUIRED'); return 2
    run_id, attempt = os.environ.get('GITHUB_RUN_ID', ''), os.environ.get('GITHUB_RUN_ATTEMPT', '')
    if not all(re.fullmatch('[1-9][0-9]*', value) for value in (run_id, attempt)):
        print('S13_RUN_ID_REQUIRED'); return 2
    r.BASE = Path(temp) / ('vindex-s13-acceptance-' + run_id + '-' + attempt)
    r.RESULTS = r.BASE / 'results'; r.RESULTS.mkdir(parents=True, exist_ok=True)
    old = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(SystemExit(143)))
    code = 2
    admitted = False
    try:
        if cleanup_only:
            preflight(r); admitted = True; code = 0
        else:
            preflight(r)
            if (r.BASE / 'active.json').exists():
                raise ValueError('S13_EXISTING_RUN_REFUSED_USE_CLEANUP')
            admitted = True; code = execute(r)
    except Exception as exc:
        r.save('s13-failure.json', {'status': 'FAIL', 'type': type(exc).__name__,
                                  'code': str(exc) if re.fullmatch('[A-Z0-9_]+', str(exc)) else 'S13_EXECUTION_FAILED'})
    finally:
        # Never inspect/delete Docker resources if source/host preflight failed.
        try:
            clean = cleanup(r) if admitted else True
        except Exception as exc:
            clean = False
            r.save('s13-cleanup-failure.json', {'type': type(exc).__name__})
        signal.signal(signal.SIGTERM, old)
        if not clean: code = 4
        result_name = 's13-cleanup-result.json' if cleanup_only else 's13-result.json'
        r.save(result_name, {'exit': code, 'cleanup_ok': clean,
               'acceptance': 'PASS' if code == 0 and not cleanup_only else 'NOT_PASSED',
               'historical_PASS_LOCAL': 'UNCHANGED', 'production': 'NOT_RUN'})
        try:
            export(r.RESULTS)
        except Exception as exc:
            code = 5
            r.save(result_name, {'exit': code, 'cleanup_ok': clean, 'acceptance': 'NOT_PASSED',
                                'export_failure_type': type(exc).__name__})
            print('S13_EVIDENCE_EXPORT_FAILED')
    return code


def export(folder):
    """Only allowlisted synthetic evidence in job logs. No paid artifact/cache."""
    import base64
    names = ('source.json', 's13-build.json', 's13-services.json', 's13-roles-RLS.json',
             's13-fixture.json', 's13-packages.json', 's13-final-readback.json', 's13-restart.json',
             'target-c1.json', 'readiness-c1.json', 'cleanup-c1.json', 'schema-error-c1.json',
             's13-failure.json', 's13-cleanup.json', 's13-cleanup-failure.json', 's13-result.json', 's13-cleanup-result.json',
             's13-browser/browser.json', 's13-browser/app-network.json', 's13-browser/report.csv',
             's13-browser/before-approval.png', 's13-browser/approved.png',
             's13-browser/restarted.png', 's13-browser/failure.png')
    for name in names:
        path = folder / name
        if not path.is_file():
            continue
        raw = path.read_bytes()
        assert len(raw) <= 3_000_000, 'S13_EVIDENCE_TOO_LARGE'
        encoded = base64.b64encode(raw).decode()
        chunks = [encoded[i:i + 24000] for i in range(0, len(encoded), 24000)] or ['']
        for index, data in enumerate(chunks):
            print('S13_EVIDENCE ' + json.dumps({'file': name, 'sha256': hashlib.sha256(raw).hexdigest(),
                  'index': index, 'total': len(chunks), 'base64': data}), flush=True)
