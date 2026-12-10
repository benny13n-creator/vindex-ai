"""Normal ASGI routes + actual dispatch, persisted double and independent readers."""
import json
import os
import subprocess
import sys

from tests.beni_night.paths import session_root
from tests.beni_night.s11_state_adapter import install, snapshot
from tests import ns006_fake as fake
from tests.test_ns006_t8_case_actions import _tabele, PA
from tests.test_s11_expected_supplement import tick


def save_proof(name, proof):
    path = session_root() / 'evidence' / 'canonical-s11'
    path.mkdir(parents=True, exist_ok=True)
    (path / (name + '.json')).write_text(json.dumps(proof, indent=2), encoding='utf-8')


def start(monkeypatch, path):
    install(monkeypatch, path)
    tables = _tabele(dokazi=[])
    tables['predmeti'][0]['tip'] = 'ostalo'
    return fake.pripremi(monkeypatch, tables)


def create(client, title):
    response = client.post('/api/zadaci/kreiraj', headers=fake.zaglavlje('A'), json={
        'naziv': title, 'opis': 'SYNTHETIC expected supplement; not a legal deadline.',
        'predmet_id': PA, 'dodeljen_uid': 'uid-A', 'rok_datum': '2030-03-15'})
    assert response.status_code == 200, response.text
    task = response.json()['zadatak']
    assert client.patch('/api/zadaci/' + task['id'] + '/status',
        headers=fake.zaglavlje('A'), json={'status': 'ceka'}).status_code == 200
    return task


def resume(path, day, task_ids):
    return json.loads(subprocess.check_output([sys.executable, '-X', 'utf8', '-m',
        'tests.beni_night.s11_canonical_worker', str(path), day, *task_ids],
        text=True, encoding='utf-8', timeout=40))


def test_canonical_expectation_survives_fresh_process_without_duplicate(monkeypatch, tmp_path):
    path = tmp_path / 'canonical.sqlite'
    client, _ = start(monkeypatch, path)
    try:
        late = create(client, 'SYNTHETIC late supplement')
        timely = create(client, 'SYNTHETIC on-time supplement')
        ids = [late['id'], timely['id']]
        monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_ENABLED', '1')
        monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_SYNTHETIC_TASK_IDS', json.dumps(ids))
        tick(monkeypatch, '2030-03-14')
        before = snapshot(path)
        assert before['case_actions'] == []
        response = client.patch('/api/zadaci/' + timely['id'] + '/status',
            headers=fake.zaglavlje('A'), json={'status': 'zavrseno',
                'komentar': 'SYNTHETIC supplement recorded on time.'})
        assert response.status_code == 200, response.text
        tick(monkeypatch, '2030-03-15')
        assert snapshot(path)['case_actions'] == []
        tick(monkeypatch, '2030-03-16')
        committed = snapshot(path)  # independent SQLite connection, after actual writer
        assert len(committed['case_actions']) == 1
        action = committed['case_actions'][0]
        assert action['predmet_id'] == PA and action['status'] == 'open'
        assert action['dokaz']['task_id'] == late['id'] and action['rok'] is None
        assert action['dokaz']['legal_deadline'] is False
        assert next(t for t in committed['zadaci'] if t['id'] == timely['id'])['status'] == 'zavrseno'
    finally:
        client.close()
        fake.ocisti()
    restarted = resume(path, '2030-03-16', ids)
    repeated = resume(path, '2030-03-17', ids)
    for result in (restarted, repeated):
        assert result['pid'] != os.getpid()
        actions = result['state']['case_actions']
        assert len(actions) == 1 and actions[0]['id'] == action['id']
        assert actions[0]['predmet_id'] == PA and actions[0]['dokaz']['task_id'] == late['id']
        assert [a['id'] for a in result['view']['akcije']] == [action['id']]
        assert result['network']['unexpected_outbound_attempts'] == 0
        assert result['network']['external_connections_permitted'] == 0
    save_proof('k1-restart', {'before': before, 'committed': committed,
        'restarted': restarted, 'repeated': repeated,
        'scope': 'Canonical API/dispatch/writer; synthetic Auth and SQLite-backed NS006 double, not PostgreSQL/RLS.'})
