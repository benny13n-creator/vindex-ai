"""A/B/D app switching inside the existing owned lab; no deployment tooling."""
from pathlib import Path, PurePosixPath
import copy
import hashlib
import json
import os
import re
import tarfile


def prepare(r, s):
    assert os.environ.get('R13_LAB_SUITE') == 'beni'
    assert os.environ.get('GITHUB_ACTIONS') == 'true'
    r.verify(s)
    base = os.environ['R13_BASE_SHA']
    assert re.fullmatch('[a-f0-9]{40}', base)
    # The same image is valid for old code only with identical production deps.
    for source in ('requirements.txt', 'Dockerfile'):
        previous = r.run(['git', 'show', base + ':' + source]).stdout
        assert previous == (r.ROOT / source).read_text(), 'Old app runtime dependency drift: ' + source
    folder = Path(s['folder']).resolve()
    old = folder / 'old-app'; old.mkdir()
    archive = folder / 'old-app.tar'
    r.run(['git', 'archive', '--format=tar', '--output=' + str(archive), base])
    with tarfile.open(archive) as content:
        for item in content.getmembers():
            name = PurePosixPath(item.name)
            assert not name.is_absolute() and '..' not in name.parts
            assert item.isfile() or item.isdir(), 'No links/special entries in old app code'
        content.extractall(old, filter='data')
    original = json.loads(Path(s['compose']).read_text())['services']['app']
    s['upgrade_current_app'] = copy.deepcopy(original)
    s['upgrade_old_path'] = str(old)
    s['upgrade_base'] = base
    control = folder / 'control'
    (control / 'compat-entry.py').write_bytes((r.HERE / 'app_entry.py').read_bytes())
    expected = {}
    for source in ('api.py', 'routers/drafting.py', 'routers/multi_agent.py'):
        blob = (old / source).read_bytes()
        expected[source] = hashlib.sha256(blob).hexdigest()
    r.save(f"upgrade-source-c{s['cycle']}.json", {
        'old_commit': base, 'old_tree': r.run(['git', 'show', '-s', '--format=%T', base]).stdout.strip(),
        'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
        'old_files': expected, 'old_mount': '/lab/old-app',
        'runtime': 'same production image/deps; old tracked code mounted read-only; own container tmp working directory',
        'new_release_SQL': 'not applied by code archive preparation'})


def switch(r, s, old):
    """Replace only this manifest-owned app container, retaining real DB/Auth."""
    r.verify(s)
    path = Path(s['compose'])
    conf = json.loads(path.read_text())
    app = copy.deepcopy(s['upgrade_current_app'])
    if old:
        app['environment'].update(PYTHONPATH='/lab/old-app', GIT_SHA=s['upgrade_base'],
            VINDEX_BENI_ENABLED='0', TEMP='/tmp/s17-old-app-runtime',
            TMP='/tmp/s17-old-app-runtime', TMPDIR='/tmp/s17-old-app-runtime')
        app['working_dir'] = '/tmp/s17-old-app-runtime'
        app['volumes'].append(s['upgrade_old_path'] + ':/lab/old-app:ro')
        app['command'] = ['python', '/lab/control/compat-entry.py']
    conf['services']['app'] = app
    path.write_text(json.dumps(conf))
    r.compose(s, 'up', '-d', '--no-deps', '--force-recreate', 'app', timeout=90)
    r.verify(s)
    assert r.service_ready(s, 'app'), 'Owned app switch did not become ready'
    # Identity is read from the actual imported source, not only /api/version.
    boundary = Path(s['folder']) / 'control' / 'boundary.jsonl'
    entries = [json.loads(line) for line in boundary.read_text().splitlines()]
    identity = next(x for x in reversed(entries) if x.get('kind') == 'APP_CODE_IDENTITY')
    expected_root = '/lab/old-app' if old else '/app'
    assert identity['api_path'] == expected_root + '/api.py'
    expected_sources = json.loads((r.RESULTS / f"upgrade-source-c{s['cycle']}.json").read_text())['old_files']
    for source, key in [('api.py', 'api_sha256'), ('routers/drafting.py', 'drafting_sha256'), ('routers/multi_agent.py', 'context_sha256')]:
        expected = expected_sources[source] if old else hashlib.sha256((r.ROOT / source).read_bytes()).hexdigest()
        assert identity[key] == expected, 'Actual imported app source differs: ' + source
    r.save(f"upgrade-app-identity-{'old' if old else 'candidate'}-c{s['cycle']}.json", identity)


def phase(r, s, name):
    assert name in ('A', 'B', 'D')
    r.verify(s)
    uid, gid = os.getuid(), os.getgid()
    result = r.compose(s, 'run', '--rm', '--no-deps', '--user', f'{uid}:{gid}',
        '--workdir', '/app', '-e', 'PYTHONPATH=/app', 'app', 'python',
        '/app/scripts/s17_beni_lab/upgrade_app.py', '--phase', name, check=False, timeout=300)
    # No private session or environment dump. The driver emits sanitized proof.
    print(r.sanitized(result.stdout + result.stderr)[-6000:], flush=True)
    source = Path(s['folder']) / 'control' / ('upgrade-' + name + '.json')
    if source.is_file():
        proof = json.loads(source.read_text())
        r.save(f'upgrade-{name}-c{s["cycle"]}.json', proof)
    else:
        raise RuntimeError('Upgrade phase did not preserve its required proof: ' + name)
    if result.returncode or proof.get('status') != 'PASS':
        raise RuntimeError('R6 upgrade phase ' + name + ' failed; exact proof preserved')
