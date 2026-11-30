"""Owned, CI-only official Supabase containers. No hosted Supabase connection.

Downloading/building is separated from the internal-network execution phase.
No raw Docker inspect/env, tokens, DB rows or service logs are printed.
"""
from pathlib import Path
import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import threading
import socket
import xml.etree.ElementTree as ET
import urllib.request
import yaml
from schema import ROOT, manifest, sources, statement_text

HERE = Path(__file__).resolve().parent
LOCK = json.loads((HERE / 'sources.json').read_text())
BASE = Path(os.environ.get('RUNNER_TEMP', '/tmp')) / 'vindex-r13-ci'
RESULTS = BASE / 'results'
RESULTS.mkdir(parents=True, exist_ok=True)
CHILDREN = []
REDACT = set()


def app_tag():
    return 'vindex-r134-app:' + os.environ['GITHUB_RUN_ID'] + '-' + os.environ['GITHUB_RUN_ATTEMPT']


def run(args, *, data=None, check=True, timeout=300, env=None):
    p = subprocess.run(args, input=data, capture_output=True, text=True,
                       timeout=timeout, env=env)
    if check and p.returncode:
        # Never dump a command/env/response which may contain generated keys.
        tail = (p.stderr + p.stdout)[-2400:]
        tail = re.sub(r'(postgres(?:ql)?://[^: /]+:)[^@ ]+', r'\1[REDACTED]', tail)
        tail = re.sub(r'eyJ[A-Za-z0-9_.-]+', '[REDACTED_JWT]', tail)
        save('command-failure.json', {'program': args[0], 'exit': p.returncode, 'sanitized_tail': tail})
        raise RuntimeError('Command failed: ' + args[0] + ' exit=' + str(p.returncode))
    return p


def save(name, value):
    (RESULTS / name).write_text(json.dumps(value, indent=2) + '\n')


def preflight():
    assert sys.platform == 'linux' and sys.version_info[:2] == (3, 11)
    assert os.environ.get('GITHUB_ACTIONS') == 'true'
    assert os.environ.get('GITHUB_REPOSITORY') == 'benny13n-creator/vindex-ai'
    assert not (ROOT / '.env').exists(), 'No .env may enter the lab checkout'
    run(['docker', 'compose', '--help'])
    run(['docker', 'version'])
    save('source.json', {'execution_sha': os.environ['GITHUB_SHA'],
         'head_sha': os.environ['R13_HEAD_SHA'], 'base_sha': os.environ['R13_BASE_SHA'],
         'tree': run(['git', 'show', '-s', '--format=%T', 'HEAD']).stdout.strip(),
         'python': sys.version.split()[0], 'sql': manifest(), 'source_lock': LOCK,
         'runner': 'ubuntu-24.04 GitHub-hosted standard', 'new_spend': 0})


def download():
    upstream = BASE / 'upstream'
    for path, expected in LOCK['files'].items():
        dest = upstream / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        blob = urllib.request.urlopen(LOCK['source_base'] + path, timeout=40).read()
        assert hashlib.sha256(blob).hexdigest() == expected, 'Upstream source checksum mismatch'
        dest.write_bytes(blob)
    return upstream


def jwt_key(secret, role):
    # Setup API keys only. All positive user JWTs come from actual GoTrue login.
    enc = lambda x: base64.urlsafe_b64encode(json.dumps(x, separators=(',', ':')).encode()).rstrip(b'=')
    raw = enc({'alg': 'HS256', 'typ': 'JWT'}) + b'.' + enc({'role': role, 'iss': 'supabase', 'exp': int(time.time()) + 7200})
    return (raw + b'.' + base64.urlsafe_b64encode(hmac.new(secret.encode(), raw, hashlib.sha256).digest()).rstrip(b'=')).decode()


def mask(value):
    REDACT.add(value)
    print('::add-mask::' + value, flush=True)


def sanitized(text):
    for value in REDACT:
        text = text.replace(value, '[LAB_SECRET_REDACTED]')
    text = re.sub(r'(postgres(?:ql)?://[^: /]+:)[^@ ]+', r'\1[REDACTED]', text)
    return re.sub(r'eyJ[A-Za-z0-9_.-]{8,}', '[JWT_REDACTED]', text)


def startup_diagnostics(s):
    ids = compose(s, 'ps', '-aq', check=False).stdout.split()
    result = []
    for cid in ids:
        inspected = run(['docker', 'inspect', cid], check=False)
        if inspected.returncode: continue
        item = json.loads(inspected.stdout)[0]
        if item['Config']['Labels'].get('vindex.r13.owner') != s['project']: continue
        logs = run(['docker', 'logs', '--tail', '60', cid], check=False)
        result.append({'service': item['Config']['Labels']['com.docker.compose.service'],
                       'state': item['State']['Status'], 'exit': item['State'].get('ExitCode'),
                       'startup_tail': sanitized((logs.stdout + logs.stderr)[-5000:])})
    save(f"startup-diagnostics-c{s['cycle']}.json", result)


def expand(value, env):
    if isinstance(value, dict): return {k: expand(v, env) for k, v in value.items()}
    if isinstance(value, list): return [expand(v, env) for v in value]
    if not isinstance(value, str): return value
    for _ in range(4):
        value = re.sub(r'\$\{([A-Z_0-9]+)(?::-([^{}]*))?\}', lambda m: str(env.get(m[1], m[2] or '')), value)
    assert '${' not in value, 'Unresolved official compose variable'
    return value


def prepare(cycle, upstream):
    project = f"r134-{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}-lab-c{cycle}"
    assert re.fullmatch(r'r134-[0-9]+-[0-9]+-lab-c[12]', project)
    folder = BASE / project
    folder.mkdir(parents=True, exist_ok=False)
    control = folder / 'control'; control.mkdir(); control.chmod(0o777)
    secret, password = secrets.token_hex(32), secrets.token_hex(24)
    anon, service = jwt_key(secret, 'anon'), jwt_key(secret, 'service_role')
    key = secrets.token_hex(32)
    for x in [secret, password, anon, service, key]: mask(x)
    values = {'POSTGRES_HOST': 'db', 'POSTGRES_PORT': '5432', 'POSTGRES_DB': 'postgres',
              'POSTGRES_PASSWORD': password, 'JWT_SECRET': secret, 'JWT_EXPIRY': '60',
              'ANON_KEY': anon, 'SERVICE_ROLE_KEY': service, 'API_EXTERNAL_URL': 'http://api-gw:8000/auth/v1',
              'SITE_URL': 'http://127.0.0.1:8000', 'SUPABASE_PUBLIC_URL': 'http://api-gw:8000',
              'DISABLE_SIGNUP': 'false', 'ENABLE_EMAIL_SIGNUP': 'true', 'ENABLE_EMAIL_AUTOCONFIRM': 'true',
              'ENABLE_ANONYMOUS_USERS': 'false', 'ENABLE_PHONE_SIGNUP': 'false',
              'ENABLE_PHONE_AUTOCONFIRM': 'false',
              'SMTP_HOST': '127.0.0.1', 'SMTP_PORT': '1025', 'SMTP_ADMIN_EMAIL': 'synthetic@example.invalid',
              'PGRST_DB_SCHEMAS': 'public,storage', 'GLOBAL_S3_BUCKET': 'stub', 'STORAGE_TENANT_ID': project,
              'S3_PROTOCOL_ACCESS_KEY_ID': 'ci-local-only', 'S3_PROTOCOL_ACCESS_KEY_SECRET': password,
              'REGION': 'ci-local-only', 'DASHBOARD_USERNAME': 'disabled', 'DASHBOARD_PASSWORD': password}
    official = yaml.safe_load((upstream / 'docker/docker-compose.yml').read_text())
    selected = ['db', 'auth', 'rest', 'storage', 'api-gw']
    services = {k: expand(official['services'][k], values) for k in selected}
    for name, config in services.items():
        config.pop('container_name', None); config.pop('networks', None)
        config['restart'] = 'no'; config['labels'] = {'vindex.r13.owner': project}
        config['depends_on'] = {k: v for k, v in config.get('depends_on', {}).items() if k in services}
        config.pop('ports', None)
        config.pop('volumes', None)
        config['dns'] = ['127.0.0.1']  # Docker resolves service names; external DNS is not a fallback.
    db = services['db']
    db['volumes'] = ['db-data:/var/lib/postgresql/data', 'db-config:/etc/postgresql-custom'] + [
        str(upstream / 'docker/volumes/db' / file) + ':' + target + ':ro'
        for file, target in [('webhooks.sql', '/docker-entrypoint-initdb.d/init-scripts/98-webhooks.sql'),
                             ('roles.sql', '/docker-entrypoint-initdb.d/init-scripts/99-roles.sql'),
                             ('jwt.sql', '/docker-entrypoint-initdb.d/init-scripts/99-jwt.sql'),
                             ('_supabase.sql', '/docker-entrypoint-initdb.d/migrations/97-_supabase.sql')]]
    db['ports'] = ['127.0.0.1:55434:5432']
    services['storage']['volumes'] = ['storage-data:/var/lib/storage']
    services['storage']['environment']['ENABLE_IMAGE_TRANSFORMATION'] = 'false'
    gateway = services['api-gw']
    gateway['ports'] = ['127.0.0.1:54321:8000']
    gateway['volumes'] = [str(upstream / 'docker/volumes/api/envoy' / f) + ':' + target + ':ro'
        for f, target in [('envoy.yaml', '/etc/envoy/envoy.yaml'), ('cds.yaml', '/etc/envoy/cds.yaml'),
                         ('lds.template.yaml', '/etc/envoy/lds.template.yaml'), ('docker-entrypoint.sh', '/docker-entrypoint.sh')]]
    env = {'R13_CI_LAB': '1', 'SUPABASE_URL': 'http://api-gw:8000', 'SUPABASE_SERVICE_KEY': service,
           'SUPABASE_ANON_KEY': anon, 'SUPABASE_JWT_SECRET': secret, 'FIELD_ENCRYPTION_KEY': key,
           'FOUNDER_EMAILS': 'not-a-test-user@example.invalid', 'OPENAI_API_KEY': 'ci-disabled',
           'PINECONE_API_KEY': 'ci-disabled', 'PINECONE_HOST': 'http://127.0.0.1:9',
           'PYTHONPATH': '/app', 'R13_PROJECT': project, 'PYTHONUNBUFFERED': '1'}
    app = {'image': app_tag(), 'restart': 'no',
           'environment': env, 'command': ['python', 'scripts/r13_ci_lab/app_entry.py'],
           'volumes': [str(control) + ':/lab/control'], 'labels': {'vindex.r13.owner': project},
           'dns': ['127.0.0.1']}
    services['app'] = app
    config = {'services': services, 'networks': {'default': {'internal': True, 'labels': {'vindex.r13.owner': project}}},
              'volumes': {k: {'labels': {'vindex.r13.owner': project}} for k in ['db-data', 'db-config', 'storage-data']}}
    path = folder / 'compose.json'; path.write_text(json.dumps(config)); path.chmod(0o600)
    state = {'project': project, 'folder': str(folder), 'compose': str(path), 'cycle': cycle}
    (BASE / 'active.json').write_text(json.dumps(state))
    return state


def compose(s, *args, **kw):
    return run(['docker', 'compose', '-p', s['project'], '-f', s['compose'], *args], **kw)


def containers(s):
    ids = compose(s, 'ps', '-aq').stdout.split()
    assert ids, 'No owned containers'
    return json.loads(run(['docker', 'inspect', *ids]).stdout)


def verify(s):
    items = containers(s)
    networks = json.loads(run(['docker', 'network', 'inspect', s['project'] + '_default']).stdout)
    assert networks[0]['Internal'] is True
    assert networks[0]['Labels']['vindex.r13.owner'] == s['project']
    for item in items:
        assert item['Config']['Labels']['vindex.r13.owner'] == s['project']
        assert set(item['NetworkSettings']['Networks']) == {s['project'] + '_default'}
        for bindings in item['HostConfig'].get('PortBindings', {}).values():
            assert all(b['HostIp'] == '127.0.0.1' for b in bindings)
    save(f"target-c{s['cycle']}.json", {'project': s['project'], 'network_internal': True,
         'containers': [{'id': x['Id'], 'image_id': x['Image'],
                         'service': x['Config']['Labels']['com.docker.compose.service'],
                         'ports': x['HostConfig'].get('PortBindings', {})} for x in items]})


def sql(s, text):
    verify(s)  # No SQL before ownership, internal network and bind verification.
    p = compose(s, 'exec', '-T', 'db', 'psql', '-U', 'postgres', '-d', 'postgres',
                '-v', 'ON_ERROR_STOP=1', '-q', data=text, check=False)
    if p.returncode:
        errors = re.findall(r'ERROR:[^\n]+', p.stderr)
        save(f"schema-error-c{s['cycle']}.json", {'errors': errors[:3]})
        raise RuntimeError('Authoritative schema bootstrap failed; sanitized SQL error saved')
    return p.stdout


def ready(s):
    deadline = time.monotonic() + 180
    while True:
        items = containers(s)
        if all(x['State'].get('Health', {}).get('Status') == 'healthy' for x in items): break
        if time.monotonic() > deadline:
            save('readiness-failure.json', {'services': [{
                'name': x['Config']['Labels']['com.docker.compose.service'],
                'status': x['State'].get('Status'), 'health': x['State'].get('Health', {}).get('Status')}
                for x in items]})
            raise TimeoutError('Actual service health did not converge')
        time.sleep(2)
    # The tested app and gateway communicate on the owned internal network.
    # A published host port is not its readiness oracle (internal Docker bridges
    # can reject host forwarding). Keep the host result as diagnostic evidence.
    conf = json.loads(Path(s['compose']).read_text())
    anon = conf['services']['app']['environment']['SUPABASE_ANON_KEY']
    host = {}
    try:
        request = urllib.request.Request('http://127.0.0.1:54321/auth/v1/health', headers={'apikey': anon})
        host['status'] = urllib.request.urlopen(request, timeout=3).status
    except Exception as exc:
        host = {'error_type': type(exc).__name__, 'status': getattr(exc, 'code', None)}
    probe = '''import json,os,time,urllib.request
end=time.monotonic()+90
while True:
    try:
        req=urllib.request.Request(os.environ['SUPABASE_URL']+'/auth/v1/health',headers={'apikey':os.environ['SUPABASE_ANON_KEY']})
        status=urllib.request.urlopen(req,timeout=3).status
        if status==200:
            print(json.dumps({'status':status,'path':'owned_internal_network'})); break
    except Exception as exc:
        error={'error_type':type(exc).__name__,'status':getattr(exc,'code',None)}
    if time.monotonic()>end:
        print(json.dumps(error)); raise SystemExit(2)
    time.sleep(2)
'''
    p = compose(s, 'run', '--rm', '--no-deps', 'app', 'python', '-c', probe, check=False, timeout=110)
    internal = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {'exit': p.returncode}
    save(f"readiness-c{s['cycle']}.json", {'host_diagnostic': host, 'internal_auth': internal})
    if p.returncode or internal.get('status') != 200:
        raise RuntimeError('Actual Auth gateway not ready on owned application network')


def cleanup(s):
    # Exact project and ownership labels only; never global Docker pruning.
    if not Path(s['compose']).exists():
        remaining = {kind: run(['docker', kind, 'ls', '-q', '--filter',
                     'label=vindex.r13.owner=' + s['project']]).stdout.split()
                     for kind in ['container', 'network', 'volume']}
        return not any(remaining.values())
    ids = compose(s, 'ps', '-aq').stdout.split()
    items = json.loads(run(['docker', 'inspect', *ids]).stdout) if ids else []
    if not all(x['Config']['Labels'].get('vindex.r13.owner') == s['project'] for x in items):
        save(f"cleanup-c{s['cycle']}.json", {'ok': False, 'reason': 'OWNERSHIP_MISMATCH_NO_DELETE'})
        return False
    for kind, names in [('network', [s['project'] + '_default']),
                        ('volume', [s['project'] + '_' + x for x in ['db-data', 'db-config', 'storage-data']])]:
        for name in names:
            obj = run(['docker', kind, 'inspect', name], check=False)
            if obj.returncode == 0:
                assert json.loads(obj.stdout)[0]['Labels'].get('vindex.r13.owner') == s['project'], 'Unowned resource: no deletion'
    p = compose(s, 'down', '--volumes', '--remove-orphans', check=False)
    remaining = {}
    for kind in ['container', 'network', 'volume']:
        remaining[kind] = run(['docker', kind, 'ls', '-q', '--filter', 'label=vindex.r13.owner=' + s['project']]).stdout.split()
    ok = p.returncode == 0 and not any(remaining.values())
    for child in CHILDREN:
        try: child.wait(timeout=5)
        except subprocess.TimeoutExpired: ok = False
    if ok:
        for port in [54321, 55434]:
            try:
                with socket.socket() as probe:
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    probe.bind(('127.0.0.1', port))
            except OSError: ok = False
    save(f"cleanup-c{s['cycle']}.json", {'project': s['project'], 'ok': ok, 'remaining': remaining})
    # Only our exact generated directory, after known owned Docker resources are gone.
    if ok:
        folder = Path(s['folder']).resolve()
        assert folder.parent == BASE.resolve() and folder.name == s['project']
        shutil.rmtree(folder)
    return ok


def controller(s, stopped):
    control = Path(s['folder']) / 'control'
    while not stopped.wait(.05):
        request = control / 'service-request.json'
        if request.exists():
            data = json.loads(request.read_text()); request.unlink()
            good = data['service'] in ['storage', 'db'] and data['action'] in ['stop', 'start', 'restart']
            if good:
                verify(s)
                p = compose(s, data['action'], data['service'], check=False)
                good = p.returncode == 0
                if good and data['action'] != 'stop':
                    # Real service health, bounded; not blanket acceptance retries.
                    end = time.monotonic() + 45
                    while time.monotonic() < end:
                        items = containers(s)
                        target = next(x for x in items if x['Config']['Labels']['com.docker.compose.service'] == data['service'])
                        if target['State'].get('Health', {}).get('Status') == 'healthy': break
                        time.sleep(.2)
                    else: good = False
            (control / 'service-response.json').write_text(json.dumps({'ok': good}))
        start = control / 'acl-start'
        if start.exists():
            start.unlink()
            # Own process, background while the test changes actual DB rights.
            CHILDREN.append(subprocess.Popen(['docker', 'compose', '-p', s['project'], '-f', s['compose'],
                              'exec', '-T', 'app', 'python', 'scripts/r13_ci_lab/worker_acl_probe.py'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))


def execute():
    preflight()
    upstream = download()
    # Production Dockerfile/dependencies, no new runtime framework or cache upload.
    run(['docker', 'pull', 'python:3.11-slim'], timeout=240)
    base_image = json.loads(run(['docker', 'image', 'inspect', 'python:3.11-slim']).stdout)[0]
    base_ref = base_image['RepoDigests'][0]
    save('python-base.json', {'declared': 'python:3.11-slim', 'resolved': base_ref, 'image_id': base_image['Id']})
    dockerfile = BASE / 'Dockerfile.lab'
    original_dockerfile = (ROOT / 'Dockerfile').read_text()
    assert original_dockerfile.startswith('FROM python:3.11-slim\n')
    dev_pin = next(x for x in (ROOT / 'requirements-dev.txt').read_text().splitlines() if x.startswith('pytest-asyncio=='))
    dockerfile.write_text(original_dockerfile.replace('FROM python:3.11-slim\n', 'FROM ' + base_ref + '\n', 1) +
                          '\nRUN pip install --no-cache-dir ' + dev_pin + '\n' +
                          'ENV TIKTOKEN_CACHE_DIR=/opt/vindex-r13-tokenizer\n' +
                          'RUN python -c "import json,tiktoken; from tiktoken.load import read_file_cached; '
                          "s=json.load(open('scripts/r13_ci_lab/sources.json'))['tokenizer']; "
                          "read_file_cached(s['url'],s['sha256']); tiktoken.get_encoding(s['name'])" + '"\n')
    run(['docker', 'build', '-f', str(dockerfile), '-t', app_tag(),
         '--label', 'vindex.r13.run=' + os.environ['GITHUB_RUN_ID'] + '-' + os.environ['GITHUB_RUN_ATTEMPT'],
         '--build-arg', 'GIT_SHA=' + os.environ['GITHUB_SHA'], '.'], timeout=1200)
    sdk = run(['docker', 'run', '--rm', '--network', 'none', app_tag(), 'python', 'scripts/r13_ci_lab/sdk_probe.py'])
    save('offline-sdk-tokenizer.json', {'exit': sdk.returncode, 'stdout': sdk.stdout.strip(), 'network': 'none'})
    code = 0
    frozen = None
    for cycle in [1, 2]:
        s = prepare(cycle, upstream)
        original = 0
        try:
            if frozen is None:
                compose(s, 'pull', '--quiet', 'db', 'auth', 'rest', 'storage', 'api-gw', timeout=600)
            # Freeze all pulled tags to their actual immutable local image IDs.
            conf = json.loads(Path(s['compose']).read_text()); image_proof = []
            for name, svc in conf['services'].items():
                image = json.loads(run(['docker', 'image', 'inspect', frozen[name] if frozen else svc['image']]).stdout)[0]
                image_proof.append({'declared': svc['image'], 'image_id': image['Id'], 'repo_digests': image.get('RepoDigests', [])})
                svc['image'] = image['Id']
            frozen = {name: svc['image'] for name, svc in conf['services'].items()}
            Path(s['compose']).write_text(json.dumps(conf))
            save(f'runtime-c{cycle}.json', {'images': image_proof, 'source': LOCK['upstream_commit']})
            compose(s, 'up', '-d', '--pull', 'never', 'db', 'auth', 'rest', 'storage', 'api-gw', timeout=300)
            verify(s); ready(s)
            save(f'operational-c{cycle}.json', {'status': 'LAB_OPERATIONAL', 'project': s['project']})
            for source in sources():
                try:
                    sql(s, statement_text(source))
                except Exception:
                    save(f'schema-source-c{cycle}.json', {'failed_source': str(source.relative_to(ROOT))})
                    raise
            identities = sql(s, "SELECT json_build_object('setup',current_user,'roles', "
                "(SELECT json_agg(json_build_object('name',rolname,'bypassrls',rolbypassrls,'superuser',rolsuper)) FROM pg_roles "
                "WHERE rolname IN ('postgres','authenticator','authenticated','anon','service_role')), "
                "'rpc',(SELECT json_agg(json_build_object('name',proname,'security_definer',prosecdef,'config',proconfig,'acl',proacl::text)) "
                "FROM pg_proc WHERE proname IN ('deduct_credit','claim_intake_job','enqueue_intake_job')))::text;")
            save(f'roles-c{cycle}.json', {'actual_sql': identities.strip(),
                 'app_and_worker': 'service_role via real Supabase client; not separate invented DB roles'})
            sql(s, "NOTIFY pgrst, 'reload schema';")
            compose(s, 'up', '-d', 'app', timeout=90)
            verify(s)
            freeze = compose(s, 'exec', '-T', 'app', 'python', '-m', 'pip', 'freeze', '--all').stdout.splitlines()
            save(f'python-packages-c{cycle}.json', {'packages': freeze, 'dev_tooling': dev_pin})
            stopped = threading.Event()
            control_thread = threading.Thread(target=controller, args=(s, stopped), daemon=True)
            control_thread.start()
            try:
                test = compose(s, 'exec', '-T', 'app', 'python', 'scripts/r13_ci_lab/acceptance.py', check=False, timeout=600)
            finally:
                stopped.set(); control_thread.join(5)
            # acceptance.py emits only its sanitized per-node result, never requests/tokens.
            print(test.stdout, end='', flush=True)
            original = test.returncode
            if original: startup_diagnostics(s)
            cp = compose(s, 'cp', 'app:/lab/control/acceptance.json', str(RESULTS / f'acceptance-c{cycle}.json'), check=False)
            if cp.returncode and original == 0: original = 3
            compose(s, 'cp', 'app:/lab/control/acceptance.xml', str(RESULTS / f'acceptance-c{cycle}.xml'), check=False)
            if original == 0:
                regression = compose(s, 'exec', '-T', 'app', 'python', '-m', 'pytest',
                    'tests/test_release_storage_sdk_semantics.py', 'tests/test_intake_original_file_storage.py',
                    '-q', '-p', 'no:randomly', '--junitxml=/lab/control/regression.xml',
                    check=False, timeout=180)
                # These unchanged tests use synthetic transport and are never
                # reclassified as live Storage/Auth evidence.
                print(regression.stdout[-2000:], flush=True)
                original = regression.returncode
                compose(s, 'cp', 'app:/lab/control/regression.xml', str(RESULTS / f'regression-c{cycle}.xml'), check=False)
                junit = ET.parse(RESULTS / f'regression-c{cycle}.xml')
                cases = list(junit.iter('testcase'))
                if (len(cases) < 15 or any(c.find(t) is not None for c in cases for t in ['skipped', 'failure', 'error'])) and original == 0:
                    original = 5
                save(f'regression-nodes-c{cycle}.json', {'nodes': [c.attrib for c in cases], 'exit': original})
        except Exception as exc:
            original = 2
            save(f'failure-c{cycle}.json', {'type': type(exc).__name__, 'message': str(exc)})
            print(f'R13 cycle {cycle} FAIL: {type(exc).__name__}: {exc}', flush=True)
            startup_diagnostics(s)
        finally:
            test_exit = original
            try: clean = cleanup(s)
            except Exception as exc:
                clean = False
                save(f'cleanup-exception-c{cycle}.json', {'type': type(exc).__name__})
            if not clean and original == 0: original = 4
            save(f'result-c{cycle}.json', {'test_exit': test_exit, 'effective_exit': original, 'cleanup_ok': clean})
        if original:
            code = original
            break
    save('result.json', {'exit': code, 'cycles_completed': cycle, 'gate13_4': 'NOT_CLAIMED',
         'configuration_parity': 'UNKNOWN_UNTIL_SEPARATE_REVIEW'})
    return code


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('operation', choices=['run', 'cleanup'])
    args = parser.parse_args()
    if args.operation == 'run':
        try: code = execute()
        except Exception as exc:
            code = 2
            save('bootstrap-failure.json', {'type': type(exc).__name__, 'message': str(exc)[:500]})
        finally:
            # Export even a bootstrap failure. Preserve actual machine results,
            # without Actions artifact storage, service env or raw service logs.
            for p in sorted(RESULTS.glob('*.json')):
                print('R13_EVIDENCE ' + json.dumps({'file': p.name, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest(), 'data': json.loads(p.read_text())}), flush=True)
            for p in sorted(RESULTS.glob('*.xml')):
                print('R13_JUNIT ' + json.dumps({'file': p.name, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest(), 'xml': p.read_text()}), flush=True)
        raise SystemExit(code)
    active = BASE / 'active.json'
    clean = not active.exists() or cleanup(json.loads(active.read_text()))
    if clean:
        image = run(['docker', 'image', 'inspect', app_tag()], check=False)
        if image.returncode == 0:
            expected = os.environ['GITHUB_RUN_ID'] + '-' + os.environ['GITHUB_RUN_ATTEMPT']
            assert json.loads(image.stdout)[0]['Config']['Labels'].get('vindex.r13.run') == expected
            clean = run(['docker', 'image', 'rm', app_tag()], check=False).returncode == 0
    print('R13_FINAL_CLEANUP ' + json.dumps({'ok': clean, 'owned_image_tag': app_tag(), 'forced_runner_loss_observation': 'NOT_CLAIMED'}))
    raise SystemExit(0 if clean else 4)
