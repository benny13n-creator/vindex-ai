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
from schema import ROOT, manifest, sources, statement_text, statements, baseline_statements, projection_manifest

HERE = Path(__file__).resolve().parent
LOCK = json.loads((HERE / 'sources.json').read_text())
BASE = Path(os.environ.get('RUNNER_TEMP', '/tmp')) / 'vindex-r13-ci'
RESULTS = BASE / 'results'
RESULTS.mkdir(parents=True, exist_ok=True)
CHILDREN = []
REDACT = set()
SUITE = os.environ.get('R13_LAB_SUITE', 'legacy')
assert SUITE in ('legacy', 'beni')
MAILBOX = os.environ.get('R13_MAILBOX_QUALIFICATION') == '1'
assert not MAILBOX or SUITE == 'beni'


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
         'runner': 'ubuntu-24.04 GitHub-hosted standard', 'new_spend': 0,
         'suite': SUITE, 'dependency_projection': projection_manifest(),
         'browser_client': ('existing owned app TEST container; separate pinned venv; loopback8000; no host fallback'
                            if SUITE == 'beni' else 'not used by legacy suite'),
         'historical_13_4': 'NOT_CLAIMED'})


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


def prepare(cycle, upstream, *, namespace='r134'):
    assert namespace in ('r134', 's13accept')
    project = f"{namespace}-{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}-lab-c{cycle}"
    assert re.fullmatch(r'(r134|s13accept)-[0-9]+-[0-9]+-lab-c[12]', project)
    folder = BASE / project
    folder.mkdir(parents=True, exist_ok=False)
    control = folder / 'control'; control.mkdir(); control.chmod(0o777)
    secret, password = secrets.token_hex(32), secrets.token_hex(24)
    anon, service = jwt_key(secret, 'anon'), jwt_key(secret, 'service_role')
    key = secrets.token_hex(32)
    for x in [secret, password, anon, service, key]: mask(x)
    values = {'POSTGRES_HOST': 'db', 'POSTGRES_PORT': '5432', 'POSTGRES_DB': 'postgres',
              'POSTGRES_PASSWORD': password, 'JWT_SECRET': secret, 'JWT_EXPIRY': '3600' if SUITE == 'beni' else '60',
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
    if SUITE == 'beni':
        env.update(VINDEX_BENI_ENABLED='1', VINDEX_V2_NG_PRIMARY_ENABLED='1',
                   R13_LAB_DB_PASSWORD=password, R13_LAB_SUITE='beni')
    if MAILBOX:
        from scripts.beni_mailbox_lab.prepare import environment
        env.update(environment())
    app = {'image': app_tag(), 'restart': 'no',
           'environment': env, 'command': ['python', 'scripts/r13_ci_lab/app_entry.py'],
           'volumes': [str(control) + ':/lab/control'], 'labels': {'vindex.r13.owner': project},
           'dns': ['127.0.0.1']}
    if MAILBOX: app['command'] = ['python', 'scripts/beni_mailbox_lab/app_entry.py']
    services['app'] = app
    config = {'services': services, 'networks': {'default': {'internal': True, 'labels': {'vindex.r13.owner': project}}},
              'volumes': {k: {'labels': {'vindex.r13.owner': project}} for k in ['db-data', 'db-config', 'storage-data']}}
    path = folder / 'compose.json'; path.write_text(json.dumps(config)); path.chmod(0o600)
    state = {'project': project, 'folder': str(folder), 'compose': str(path), 'cycle': cycle,
             'rest_original_max_rows': services['rest']['environment'].get('PGRST_DB_MAX_ROWS'),
             'rest_original_max_rows_present': 'PGRST_DB_MAX_ROWS' in services['rest']['environment']}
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


def service_identity(s, name):
    row = next(x for x in containers(s) if x['Config']['Labels']['com.docker.compose.service'] == name
               and not x['Config']['Labels'].get('com.docker.compose.oneoff', '').lower() == 'true')
    return {'started_at': row['State']['StartedAt'], 'host_pid': row['State']['Pid']}


def acceptance_command(s):
    if MAILBOX:
        return ['run', '--rm', '--no-deps', '--user', f'{os.getuid()}:{os.getgid()}',
                'app', 'python', 'scripts/beni_mailbox_lab/acceptance.py']
    if SUITE != 'beni':
        return ['exec', '-T', 'app', 'python', 'scripts/r13_ci_lab/acceptance.py']
    # The next disposable driver's private0600 session belongs to its intended
    # browser consumer from creation. Do not change an existing file/ACL
    # or the long-running API service identity to make a denied read succeed.
    control = Path(s['folder']) / 'control'
    assert control.is_dir() and not control.is_symlink()
    owner = control.stat(); uid, gid = os.getuid(), os.getgid()
    assert owner.st_uid == uid, 'Private control directory must belong to this runner'
    save(f"acceptance-producer-c{s['cycle']}.json", {
        'producer_numeric_uid': uid, 'producer_numeric_gid': gid,
        'control_owner_uid': owner.st_uid, 'control_owner_gid': owner.st_gid,
        'override_scope': 'next owned one-shot acceptance producer only',
        'app_service_user_configuration_changed': False, 'database_role_changed': False,
        'private_session_mode': '0600; unchanged', 'old_denied_file_read_or_changed': False})
    return ['run', '--rm', '--no-deps', '--user', f'{uid}:{gid}',
            'app', 'python', 'scripts/s17_beni_lab/acceptance.py']


def service_ready(s, name):
    """Bounded service-readiness probe; never acceptance retries."""
    code = '''import os,time,urllib.request
service=os.environ['R13_PROBE_SERVICE']
urls={'app':['http://app:8000/api/version'],
      'rest':['http://api-gw:8000/rest/v1/beni_projection?select=id,user_id,predmet_id,task_id,record_type,scope,version,payload,read_version&limit=1'],
      'rest-baseline':['http://api-gw:8000/rest/v1/predmeti?select=id,observation_version&limit=1',
                       'http://api-gw:8000/rest/v1/predmet_dokumenti?select=id,tekst_sadrzaj&limit=1'],
      's13-rest':['http://api-gw:8000/rest/v1/billing_entries?select=id,iznos_rsd&limit=1',
                  'http://api-gw:8000/rest/v1/zadaci?select=id,status,updated_at&limit=1'],
      'auth':['http://api-gw:8000/auth/v1/health','http://api-gw:8000/auth/v1/admin/users?page=1&per_page=1']}[service]
headers={'apikey':os.environ['SUPABASE_SERVICE_KEY'],'Authorization':'Bearer '+os.environ['SUPABASE_SERVICE_KEY']}
end=time.monotonic()+40
while True:
    try:
        if all(urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=3).status==200 for url in urls): break
    except Exception: pass
    if time.monotonic()>end: raise SystemExit(2)
    time.sleep(.2)
'''
    return compose(s, 'run', '--rm', '--no-deps', '-e', 'R13_PROBE_SERVICE=' + name,
                   'app', 'python', '-c', code, check=False, timeout=50).returncode == 0


def controlled_request(s, data):
    """Finite control protocol over only this verified disposable project."""
    service, action = data.get('service'), data.get('action')
    response = {'ok': False, 'request': {'service': service, 'action': action}, 'lab_only': True}
    allowed = {'storage': {'stop', 'start', 'restart'}, 'db': {'stop', 'start', 'restart'}}
    if SUITE == 'beni':
        allowed.update(app={'restart'}, rest={'stop', 'start', 'restart', 'cap2', 'cap1000'},
                       projection={'fault-on', 'fault-off'})
    if service not in allowed or action not in allowed[service]: return response
    verify(s)
    if service == 'projection':
        # Fault injection only on the NEW S17 server-only object. Other grants
        # and all authorization functions remain exactly their source contract.
        command = 'REVOKE INSERT ON public.beni_projection FROM service_role;' if action == 'fault-on' else 'GRANT INSERT ON public.beni_projection TO service_role;'
        sql(s, command)
        response.update(ok=True, object='public.beni_projection', privilege='INSERT', granted=action == 'fault-off')
        return response
    response['before'] = service_identity(s, service)
    if action in ('cap2', 'cap1000'):
        path = Path(s['compose']); config = json.loads(path.read_text())
        env = config['services']['rest']['environment']
        if action == 'cap2': env['PGRST_DB_MAX_ROWS'] = '2'
        elif s['rest_original_max_rows_present']: env['PGRST_DB_MAX_ROWS'] = s['rest_original_max_rows']
        else: env.pop('PGRST_DB_MAX_ROWS', None)
        path.write_text(json.dumps(config)); path.chmod(0o600)
        p = compose(s, 'up', '-d', '--no-deps', '--force-recreate', '--pull', 'never', 'rest', check=False)
        response.update(original_max_rows=s['rest_original_max_rows'], restored=action == 'cap1000')
    else:
        p = compose(s, action, service, check=False)
    response['ok'] = p.returncode == 0
    if response['ok'] and action != 'stop':
        if service in ('app', 'rest'):
            response['ok'] = service_ready(s, service)
        else:
            end = time.monotonic() + 45
            while time.monotonic() < end:
                target = next(x for x in containers(s) if x['Config']['Labels']['com.docker.compose.service'] == service)
                if target['State'].get('Health', {}).get('Status') == 'healthy': break
                time.sleep(.2)
            else: response['ok'] = False
            if response['ok'] and SUITE == 'beni' and service == 'db':
                # The native57P01 evidence showed an old GoTrue DB-pool
                # connection surviving this controlled DB restart. Recover the
                # one existing owned Auth container once, never retry login.
                auth_before = service_identity(s, 'auth')
                auth_restart = compose(s, 'restart', 'auth', check=False)
                auth_ready = auth_restart.returncode == 0 and service_ready(s, 'auth')
                response['auth_recovery'] = {'trigger': 'owned_db_' + action,
                    'action': 'single_owned_auth_restart', 'before': auth_before,
                    'after': service_identity(s, 'auth'), 'health_and_native_db_read_ready': auth_ready,
                    'scope': 'controlled lab recovery; not production Auth/HA guarantee'}
                response['ok'] = auth_ready
            if response['ok'] and SUITE == 'beni' and service == 'db':
                # DB health alone does not establish that PostgREST has
                # reconnected. Require its real permitted read before ack.
                response['ok'] = service_ready(s, 'rest')
                response['postgrest_read_ready'] = response['ok']
    response['after'] = service_identity(s, service)
    return response


def controller(s, stopped):
    control = Path(s['folder']) / 'control'
    while not stopped.wait(.05):
        request = control / 'service-request.json'
        if request.exists():
            data = json.loads(request.read_text()); request.unlink()
            try: response = controlled_request(s, data)
            except Exception as exc: response = {'ok': False, 'lab_only': True, 'error_type': type(exc).__name__}
            response_tmp = control / 'service-response.pending'
            response_tmp.write_text(json.dumps(response))
            response_tmp.replace(control / 'service-response.json')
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
    lab_pins = [dev_pin]
    if SUITE == 'beni':
        lab_pins.append(next(x for x in (ROOT / 'requirements-dev.txt').read_text().splitlines() if x.startswith('psycopg[binary]==')))
    dockerfile.write_text(original_dockerfile.replace('FROM python:3.11-slim\n', 'FROM ' + base_ref + '\n', 1) +
                          '\nRUN pip install --no-cache-dir ' + ' '.join("'" + p + "'" for p in lab_pins) + '\n' +
                          'ENV TIKTOKEN_CACHE_DIR=/opt/vindex-r13-tokenizer\n' +
                          'RUN python -c "import json,tiktoken; from tiktoken.load import read_file_cached; '
                          "s=json.load(open('scripts/r13_ci_lab/sources.json'))['tokenizer']; "
                          "read_file_cached(s['url'],s['sha256']); tiktoken.get_encoding(s['name'])" + '"\n')
    if SUITE == 'beni' and not MAILBOX:
        # Same existing pinned browser, moved from host to a separate venv in
        # this generated TEST image. Production Dockerfile/dependencies stay
        # untouched. All downloads occur before the internal-network phase.
        with dockerfile.open('a') as file:
            file.write('\nRUN python -m venv /opt/vindex-s17-browser && '
                       '/opt/vindex-s17-browser/bin/python -m pip install --no-cache-dir -r /app/requirements-browser.txt && '
                       'PLAYWRIGHT_BROWSERS_PATH=/opt/vindex-s17-browser-binaries '
                       '/opt/vindex-s17-browser/bin/python -m playwright install --with-deps chromium\n')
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
            for label, text in (baseline_statements() if SUITE == 'beni' else statements()):
                try:
                    sql(s, text)
                except Exception:
                    save(f'schema-source-c{cycle}.json', {'failed_source': label})
                    raise
            identities = sql(s, "SELECT json_build_object('setup',current_user,'roles', "
                "(SELECT json_agg(json_build_object('name',rolname,'bypassrls',rolbypassrls,'superuser',rolsuper)) FROM pg_roles "
                "WHERE rolname IN ('postgres','authenticator','authenticated','anon','service_role')), "
                "'rpc',(SELECT json_agg(json_build_object('name',proname,'security_definer',prosecdef,'config',proconfig,'acl',proacl::text)) "
                "FROM pg_proc WHERE proname IN ('deduct_credit','claim_intake_job','enqueue_intake_job')))::text;")
            save(f'roles-c{cycle}.json', {'actual_sql': identities.strip(),
                 'app_and_worker': 'service_role via real Supabase client; not separate invented DB roles'})
            sql(s, "NOTIFY pgrst, 'reload schema';")
            if MAILBOX:
                from scripts.beni_mailbox_lab.prepare import prepare as prepare_mailbox
                prepare_mailbox(sys.modules[__name__], s)
            elif SUITE == 'beni':
                from scripts.s17_beni_lab import upgrade_runtime
                from scripts.s17_beni_lab.upgrade_schema import SQLResult, LabContext, run_negative_preflights
                from scripts.s17_beni_lab.release_schema import package_bytes
                def execute_upgrade_sql(text):
                    verify(s)
                    result = compose(s, 'exec', '-T', 'db', 'psql', '-U', 'postgres', '-d', 'postgres',
                        '-v', 'ON_ERROR_STOP=1', '-q', data=text, check=False)
                    return SQLResult(result.returncode, result.stdout, result.stderr)
                release = package_bytes()
                negative = run_negative_preflights(execute_upgrade_sql,
                    LabContext(s['project'], ownership_verified=True, internal_network=True),
                    release, hashlib.sha256(release).hexdigest())
                save(f'upgrade-preflight-c{cycle}.json', negative)
                sql(s, "NOTIFY pgrst, 'reload schema';")
                assert service_ready(s, 'rest-baseline'), 'Baseline REST schema not visible'
                upgrade_runtime.prepare(sys.modules[__name__], s)
                upgrade_runtime.switch(sys.modules[__name__], s, old=True)
                upgrade_runtime.phase(sys.modules[__name__], s, 'A')
                sql(s, release.decode('utf-8'))
                # Separate, exact additive migration; never modify/rebuild the
                # already released151/152 bytes or hide a lab-only budget RPC.
                from scripts.r13_ci_lab.schema import speech_budget_bytes, speech_budget_manifest
                budget_sql = speech_budget_bytes()
                save(f'speech-budget-schema-c{cycle}.json', speech_budget_manifest())
                sql(s, budget_sql.decode('utf-8'))
                assert service_ready(s, 'rest'), 'Exact release schema not visible through REST'
                upgrade_runtime.phase(sys.modules[__name__], s, 'B')
                upgrade_runtime.switch(sys.modules[__name__], s, old=False)
            else:
                compose(s, 'up', '-d', 'app', timeout=90)
            verify(s)
            freeze = compose(s, 'exec', '-T', 'app', 'python', '-m', 'pip', 'freeze', '--all').stdout.splitlines()
            save(f'python-packages-c{cycle}.json', {'packages': freeze, 'dev_tooling': lab_pins})
            stopped = threading.Event()
            control_thread = threading.Thread(target=controller, args=(s, stopped), daemon=True)
            control_thread.start()
            try:
                test = compose(s, *acceptance_command(s),
                               check=False, timeout=900 if SUITE == 'beni' else 600)
            finally:
                stopped.set(); control_thread.join(5)
            # acceptance.py emits only its sanitized per-node result, never requests/tokens.
            print(test.stdout, end='', flush=True)
            original = test.returncode
            if original: startup_diagnostics(s)
            cp = compose(s, 'cp', 'app:/lab/control/acceptance.json', str(RESULTS / f'acceptance-c{cycle}.json'), check=False)
            if cp.returncode and original == 0: original = 3
            compose(s, 'cp', 'app:/lab/control/acceptance.xml', str(RESULTS / f'acceptance-c{cycle}.xml'), check=False)
            if SUITE == 'beni' and not MAILBOX:
                docx_dir = RESULTS / f'docx-c{cycle}'; docx_dir.mkdir()
                for name in ('s17-odgovor_klijentu.docx', 's17-pregled_nalaza.docx', 's17-pregled_sudskog_poziva.docx'):
                    source = Path(s['folder']) / 'control' / name
                    if source.is_file(): shutil.copyfile(source, docx_dir / name)
                    elif original == 0: raise RuntimeError('Mandatory synthetic DOCX export missing: ' + name)
            if original == 0 and SUITE == 'beni' and not MAILBOX:
                # C is the actual candidate acceptance above. D returns to
                # exact old main with retained SQL; unsafe writes must fail.
                upgrade_runtime.switch(sys.modules[__name__], s, old=True)
                upgrade_runtime.phase(sys.modules[__name__], s, 'D')
                upgrade_runtime.switch(sys.modules[__name__], s, old=False)
                # Real login/session is shared only through the owned private
                # control directory. It is never an exported evidence file.
                browser_output = RESULTS / f'browser-c{cycle}'; browser_output.mkdir()
                # One explicit client path: inside the existing owned app
                # TEST container to its own loopback, under the producer UID.
                # No host-network fallback, new bridge, proxy or tunnel.
                uid, gid = os.getuid(), os.getgid()
                browser = compose(s, 'exec', '-T', '--user', f'{uid}:{gid}',
                    '-e', 'PLAYWRIGHT_BROWSERS_PATH=/opt/vindex-s17-browser-binaries',
                    'app', '/opt/vindex-s17-browser/bin/python', 'scripts/s17_beni_lab/browser.py',
                    '--control', '/lab/control', '--base', 'http://127.0.0.1:8000',
                    '--output', f'/lab/control/browser-c{cycle}', check=False, timeout=180)
                print(sanitized(browser.stdout + browser.stderr)[-4000:], flush=True)
                original = browser.returncode
                for name in ('application-desktop.png', 'application-working-back.png', 'application-390.png', 'application-review-no-approval.png', 'application-failure.png', 'browser-proof.json') + ('application-connected-question.png', 'application-connected-r3.png', 'ui-client-reply-r3.docx', 'ui-http-body-r3.bin'):
                    copied = compose(s, 'cp', f'app:/lab/control/browser-c{cycle}/' + name,
                                     str(browser_output / name), check=False)
                    # A failure screenshot exists only when browser assertions
                    # fail. Its absence after PASS is expected; the three
                    # successful renders and proof remain mandatory.
                    if copied.returncode and name != 'application-failure.png' and original == 0: original = 3
                if browser.returncode:
                    # Reuse bounded sanitized existing diagnostics for the
                    # actual failed browser/API attempt before owned cleanup.
                    startup_diagnostics(s)
                if original == 0:
                    # R9 is a separate immutable rescue snapshot proof after
                    # the complete current browser journey. Retain the same
                    # real DB/Auth/Storage and exact release SQL/data/guard.
                    # The original old779 A/B/D evidence remains unchanged.
                    try:
                        # The first immutable two-file snapshot is retained as
                        # an explicitly unqualified raw-intent observation,
                        # never a passing recovery acceptance or an XFAIL.
                        upgrade_runtime.prepare_recovery(sys.modules[__name__], s, baseline=True)
                        upgrade_runtime.switch(sys.modules[__name__], s, old=False, baseline_recovery=True)
                        upgrade_runtime.phase(sys.modules[__name__], s, 'R9_BASELINE')
                        upgrade_runtime.prepare_recovery(sys.modules[__name__], s)
                        upgrade_runtime.switch(sys.modules[__name__], s, old=False, recovery=True)
                        upgrade_runtime.phase(sys.modules[__name__], s, 'R9')
                    finally:
                        upgrade_runtime.switch(sys.modules[__name__], s, old=False)
            if original == 0:
                # These are MockTransport unit regressions, not native DB
                # acceptance. Give only this child inert test configuration;
                # the running API keeps its real lab identity. Keep the
                # production-DB guard enabled rather than bypassing it.
                transport_root = Path(s['folder']) / 'control' / 'transport-runtime'
                transport_root.mkdir()
                unit_env = {
                    'SUPABASE_URL': 'https://fake.supabase.co',
                    'SUPABASE_SERVICE_KEY': 's17-synthetic-disabled',
                    'SUPABASE_ANON_KEY': 's17-synthetic-disabled',
                    'SUPABASE_KEY': 's17-synthetic-disabled',
                    'SUPABASE_JWT_SECRET': 's17-synthetic-disabled',
                    'SUPABASE_DB_URL': '', 'DATABASE_URL': '',
                    'OPENAI_API_KEY': 'sk-s17-synthetic-disabled',
                    'PINECONE_API_KEY': 's17-synthetic-disabled',
                    'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1', 'PYTHON_DOTENV_DISABLED': '1',
                    'VINDEX_TEST_ALLOW_PROD_DB': '0', 'VINDEX_TEST_ALLOW_NETWORK': '0',
                    'TEMP': '/lab/control/transport-runtime',
                    'TMP': '/lab/control/transport-runtime', 'TMPDIR': '/lab/control/transport-runtime',
                }
                env_args = [arg for key, value in unit_env.items() for arg in ('-e', key + '=' + value)]
                regression = compose(s, 'exec', '-T', '--user', f'{os.getuid()}:{os.getgid()}',
                    *env_args, 'app', 'python', '-m', 'pytest',
                    'tests/test_release_storage_sdk_semantics.py', 'tests/test_intake_original_file_storage.py',
                    '-q', '-p', 'anyio', '-p', 'tests.n09_no_external_network',
                    '--basetemp=/lab/control/transport-runtime/pytest',
                    '-o', 'cache_dir=/lab/control/transport-runtime/cache',
                    '--junitxml=/lab/control/regression.xml',
                    check=False, timeout=180)
                # These unchanged tests use synthetic transport and are never
                # reclassified as live Storage/Auth evidence.
                print(sanitized(regression.stdout + regression.stderr)[-4000:], flush=True)
                original = regression.returncode
                save(f'transport-regression-c{cycle}.json', {
                    'class': 'SYNTHETIC_MOCKTRANSPORT_NOT_NATIVE_BACKEND',
                    'native_api_environment_changed': False, 'production_guard_bypassed': False,
                    'network_guard': 'existing N09 loopback-only plugin', 'exit': original})
                copied = compose(s, 'cp', 'app:/lab/control/regression.xml', str(RESULTS / f'regression-c{cycle}.xml'), check=False)
                if copied.returncode:
                    if original == 0: original = 3
                    raise RuntimeError('Transport regression did not produce mandatory JUnit; child exit=' + str(regression.returncode))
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
    save('result.json', {'exit': code, 'cycles_completed': cycle, 'suite': SUITE, 'gate13_4': 'NOT_CLAIMED',
         'configuration_parity': 'UNKNOWN_UNTIL_SEPARATE_REVIEW'})
    return code


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('operation', choices=['run', 'cleanup', 's13-acceptance', 's13-cleanup'])
    args = parser.parse_args()
    if args.operation.startswith('s13-'):
        from scripts.r13_ci_lab.s13_acceptance import main as s13_main
        raise SystemExit(s13_main(sys.modules[__name__], cleanup_only=args.operation == 's13-cleanup'))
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
            # Synthetic application images only, explicitly named by the UI
            # contract. Never export control/session JSON, raw env or secrets.
            for folder in sorted(RESULTS.glob('browser-c[12]')):
                proof = folder / 'browser-proof.json'
                if proof.is_file():
                    print('S17_BROWSER ' + json.dumps({'file': proof.relative_to(RESULTS).as_posix(),
                        'sha256': hashlib.sha256(proof.read_bytes()).hexdigest(), 'data': json.loads(proof.read_text())}), flush=True)
                for name in ('application-desktop.png', 'application-working-back.png', 'application-390.png', 'application-review-no-approval.png', 'application-failure.png') + ('application-connected-question.png', 'application-connected-r3.png'):
                    p = folder / name
                    if not p.is_file(): continue
                    blob = p.read_bytes(); encoded = base64.b64encode(blob).decode()
                    parts = [encoded[i:i+24000] for i in range(0, len(encoded), 24000)]
                    for i, part in enumerate(parts):
                        print('S17_IMAGE ' + json.dumps({'file': p.relative_to(RESULTS).as_posix(),
                            'sha256': hashlib.sha256(blob).hexdigest(), 'part': i + 1, 'index': i,
                            'total': len(parts), 'data': part}), flush=True)
                # Exact synthetic UI download plus its same-response binary
                # capture, explicitly marked as diagnostic rather than Word.
                # No other browser/private runtime/session files are exported.
                for name in ('ui-client-reply-r3.docx','ui-http-body-r3.bin'):
                    p = folder / name
                    if not p.is_file(): continue
                    blob = p.read_bytes(); encoded = base64.b64encode(blob).decode()
                    parts = [encoded[i:i+24000] for i in range(0, len(encoded), 24000)] or ['']
                    for i, part in enumerate(parts):
                        print('S17_DOCX ' + json.dumps({'file': p.relative_to(RESULTS).as_posix(),
                            'sha256': hashlib.sha256(blob).hexdigest(), 'part': i + 1, 'index': i,
                            'total': len(parts), 'data': part,
                            'kind': ('HTTP_BODY_DIAGNOSTIC' if name.endswith('.bin') else 'UI_DOCX')}), flush=True)
            for folder in sorted(RESULTS.glob('docx-c[12]')):
                for name in ('s17-odgovor_klijentu.docx', 's17-pregled_nalaza.docx', 's17-pregled_sudskog_poziva.docx'):
                    p = folder / name
                    if not p.is_file(): continue
                    blob = p.read_bytes(); encoded = base64.b64encode(blob).decode()
                    parts = [encoded[i:i+24000] for i in range(0, len(encoded), 24000)]
                    for i, part in enumerate(parts):
                        print('S17_DOCX ' + json.dumps({'file': p.relative_to(RESULTS).as_posix(),
                            'sha256': hashlib.sha256(blob).hexdigest(), 'part': i + 1, 'index': i,
                            'total': len(parts), 'data': part}), flush=True)
        raise SystemExit(code)
    active = BASE / 'active.json'
    clean = not active.exists() or cleanup(json.loads(active.read_text()))
    if clean:
        image = run(['docker', 'image', 'inspect', app_tag()], check=False)
        if image.returncode == 0:
            expected = os.environ['GITHUB_RUN_ID'] + '-' + os.environ['GITHUB_RUN_ATTEMPT']
            assert json.loads(image.stdout)[0]['Config']['Labels'].get('vindex.r13.run') == expected
            clean = run(['docker', 'image', 'rm', app_tag()], check=False).returncode == 0
    print('R13_FINAL_CLEANUP ' + json.dumps({'ok': clean, 'owned_image_tag': app_tag(),
          'browser_resources': 'profiles/output control removed with own project; venv/binaries removed with own TEST image',
          'forced_runner_loss_observation': 'NOT_CLAIMED'}))
    raise SystemExit(0 if clean else 4)
