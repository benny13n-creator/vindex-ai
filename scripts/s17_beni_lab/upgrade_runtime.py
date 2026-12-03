"""A/B/D and separately identified R9 recovery probes in the owned lab."""
from pathlib import Path, PurePosixPath
import copy
import hashlib
import json
import os
import re
import tarfile


HISTORICAL_UPGRADE_BASE_SHA = '779d913d1f1058b1713b4eeefc6eb9dfdc5f9d73'


RECOVERY_BASELINE_SHA = 'f28344ee13f0df90c2ae6c07300fe3075102e963'
RECOVERY_BASELINE_TREE = '1c5302abb75eecacbfac32dc63924c651c7414e4'
RECOVERY_BASELINE_FILES = {
    'api.py': 'de974985f7166f0de4820dfee15b3903467e3d3bc93af98aef582197f4c0ee12',
    'routers/drafting.py': 'b59c36ebff9d66d3fd064647dbfbb1432a203d3a32c77eb65a2c41e59742fcdc',
}
RECOVERY_SHA = '21b659606c0f08ebdb371ad495e8c2e33992a3d5'
RECOVERY_TREE = '450763d5249523cd782f1fad9d091b4fdbeced2e'
RECOVERY_FILES = dict(RECOVERY_BASELINE_FILES, **{
    'routers/multi_agent.py': '479798d6eb6497797bc05faa02f20bc88bae1b344250a808ea56da8830f47782'})


def prepare_recovery(r, s, baseline=False):
    """Archive one reviewed immutable rescue commit, never a moving branch."""
    assert os.environ.get('R13_LAB_SUITE') == 'beni'
    assert os.environ.get('GITHUB_ACTIONS') == 'true'
    r.verify(s)
    sha = RECOVERY_BASELINE_SHA if baseline else RECOVERY_SHA
    expected_tree = RECOVERY_BASELINE_TREE if baseline else RECOVERY_TREE
    expected_files = RECOVERY_BASELINE_FILES if baseline else RECOVERY_FILES
    assert re.fullmatch('[a-f0-9]{40}', sha), 'Reviewed recovery SHA is not configured'
    label = 'recovery-baseline' if baseline else 'recovery'
    assert s['upgrade_base'] == '779d913d1f1058b1713b4eeefc6eb9dfdc5f9d73'
    tree = r.run(['git', 'show', '-s', '--format=%T', sha]).stdout.strip()
    assert tree == expected_tree, 'Recovery tree is not the reviewed immutable tree'
    changed = r.run(['git', 'diff', '--name-only', s['upgrade_base'], sha]).stdout.splitlines()
    assert sorted(changed) == sorted(expected_files), 'Recovery snapshot exceeds its exact reviewed files'
    for source in ('requirements.txt', 'Dockerfile'):
        assert r.run(['git', 'show', sha + ':' + source]).stdout == (r.ROOT / source).read_text()
    folder = Path(s['folder']).resolve()
    recovery = folder / (label + '-app'); recovery.mkdir()
    archive = folder / (label + '-app.tar')
    r.run(['git', 'archive', '--format=tar', '--output=' + str(archive), sha])
    with tarfile.open(archive) as content:
        for item in content.getmembers():
            name = PurePosixPath(item.name)
            assert not name.is_absolute() and '..' not in name.parts
            assert item.isfile() or item.isdir(), 'No recovery links/special entries'
        content.extractall(recovery, filter='data')
    expected = {}
    for source in ('api.py', 'routers/drafting.py', 'routers/multi_agent.py'):
        expected[source] = hashlib.sha256((recovery / source).read_bytes()).hexdigest()
        if source in expected_files:
            assert expected[source] == expected_files[source], 'Recovery source differs: ' + source
    if baseline:
        assert (recovery / 'routers/multi_agent.py').read_bytes() == (Path(s['upgrade_old_path']) / 'routers/multi_agent.py').read_bytes()
    key = 'upgrade_recovery_baseline' if baseline else 'upgrade_recovery'
    s[key + '_path'] = str(recovery)
    s[key + '_files'] = expected
    r.save(f"upgrade-{label}-source-c{s['cycle']}.json", {
        'class': 'UNQUALIFIED_BASELINE_DIAGNOSTIC_NOT_ACCEPTANCE' if baseline else 'REVIEWED_RESCUE_SNAPSHOT_NOT_OLD_MAIN_SECURITY_EQUIVALENCE',
        'commit': sha, 'tree': tree, 'base': s['upgrade_base'],
        'changed_paths': changed, 'files': expected,
        'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
        'beni_enabled': False, 'mount': '/lab/' + label + '-app',
        'SQL': 'exact retained release schema; no DDL or privilege mutation'})


def prepare(r, s):
    assert os.environ.get('R13_LAB_SUITE') == 'beni'
    assert os.environ.get('GITHUB_ACTIONS') == 'true'
    r.verify(s)
    # A/B/D/recovery retain their already qualified historical release profile.
    # The actual current PR base/head/tree remain in runner source.json and the
    # candidate phase C identity; they are never relabeled as this old baseline.
    base = HISTORICAL_UPGRADE_BASE_SHA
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
        'profile': 'HISTORICAL_779_S17_SCHEMA_AND_RECOVERY_COMPATIBILITY',
        'actual_pr_base': os.environ['R13_BASE_SHA'],
        'actual_candidate_execution_sha': os.environ['GITHUB_SHA'],
        'old_commit': base, 'old_tree': r.run(['git', 'show', '-s', '--format=%T', base]).stdout.strip(),
        'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
        'old_files': expected, 'old_mount': '/lab/old-app',
        'runtime': 'same production image/deps; old tracked code mounted read-only; own container tmp working directory',
        'new_release_SQL': 'not applied by code archive preparation'})


def switch(r, s, old, recovery=False, baseline_recovery=False):
    """Replace only this manifest-owned app container, retaining real DB/Auth."""
    r.verify(s)
    assert sum(bool(value) for value in (old, recovery, baseline_recovery)) <= 1, 'Old/baseline/rescue identities are distinct'
    path = Path(s['compose'])
    conf = json.loads(path.read_text())
    app = copy.deepcopy(s['upgrade_current_app'])
    if old or recovery or baseline_recovery:
        label = 'recovery-baseline' if baseline_recovery else ('recovery' if recovery else 'old')
        mount = '/lab/' + label + '-app'
        temp = '/tmp/s17-' + label + '-app-runtime'
        app['environment'].update(PYTHONPATH=mount,
            GIT_SHA=RECOVERY_BASELINE_SHA if baseline_recovery else (RECOVERY_SHA if recovery else s['upgrade_base']),
            VINDEX_BENI_ENABLED='0', TEMP=temp, TMP=temp, TMPDIR=temp)
        app['working_dir'] = temp
        key = 'upgrade_recovery_baseline_path' if baseline_recovery else ('upgrade_recovery_path' if recovery else 'upgrade_old_path')
        app['volumes'].append(s[key] + ':' + mount + ':ro')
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
    expected_root = '/lab/recovery-baseline-app' if baseline_recovery else ('/lab/recovery-app' if recovery else ('/lab/old-app' if old else '/app'))
    assert identity['api_path'] == expected_root + '/api.py'
    assert identity.get('git_sha') == (RECOVERY_BASELINE_SHA if baseline_recovery else (RECOVERY_SHA if recovery else (s['upgrade_base'] if old else os.environ['GITHUB_SHA'])))
    assert identity.get('beni_enabled') == ('0' if old or recovery or baseline_recovery else '1')
    expected_sources = json.loads((r.RESULTS / f"upgrade-source-c{s['cycle']}.json").read_text())['old_files']
    for source, key in [('api.py', 'api_sha256'), ('routers/drafting.py', 'drafting_sha256'), ('routers/multi_agent.py', 'context_sha256')]:
        expected = s['upgrade_recovery_baseline_files'][source] if baseline_recovery else (s['upgrade_recovery_files'][source] if recovery else (expected_sources[source] if old else hashlib.sha256((r.ROOT / source).read_bytes()).hexdigest()))
        assert identity[key] == expected, 'Actual imported app source differs: ' + source
    r.save(f"upgrade-app-identity-{'recovery-baseline' if baseline_recovery else ('recovery' if recovery else ('old' if old else 'candidate'))}-c{s['cycle']}.json", identity)


def phase(r, s, name):
    assert name in ('A', 'B', 'D', 'R9', 'R9_BASELINE')
    r.verify(s)
    uid, gid = os.getuid(), os.getgid()
    phase_env = ['-e', 'R9_BROWSER_FOLDER=browser-c' + str(s['cycle'])] if name in ('R9', 'R9_BASELINE') else []
    result = r.compose(s, 'run', '--rm', '--no-deps', '--user', f'{uid}:{gid}',
        '--workdir', '/app', '-e', 'PYTHONPATH=/app', *phase_env, 'app', 'python',
        '/app/scripts/s17_beni_lab/upgrade_app.py', '--phase', name, check=False, timeout=300)
    # No private session or environment dump. The driver emits sanitized proof.
    print(r.sanitized(result.stdout + result.stderr)[-6000:], flush=True)
    source = Path(s['folder']) / 'control' / ('upgrade-' + name + '.json')
    if source.is_file():
        proof = json.loads(source.read_text())
        r.save(f'upgrade-{name}-c{s["cycle"]}.json', proof)
    else:
        raise RuntimeError('Upgrade phase did not preserve its required proof: ' + name)
    expected_status = 'OBSERVATION_COMPLETE' if name == 'R9_BASELINE' else 'PASS'
    if result.returncode or proof.get('status') != expected_status:
        raise RuntimeError('Upgrade phase ' + name + ' failed; exact proof preserved')
