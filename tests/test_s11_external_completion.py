"""Existing task status/comment records outside work and resolves the same action."""
import json

from tests import ns006_fake as fake
from tests.test_s11_canonical_restart import start, create, resume, save_proof
from tests.test_s11_expected_supplement import tick, PA
from tests.beni_night.s11_state_adapter import snapshot


def test_outside_work_closes_same_obligation_and_restart_does_not_reopen(monkeypatch, tmp_path):
    path = tmp_path / 'outside-work.sqlite'
    client, _ = start(monkeypatch, path)
    try:
        task = create(client, 'SYNTHETIC supplement obtained outside Vindex')
        monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_ENABLED', '1')
        monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_SYNTHETIC_TASK_IDS', json.dumps([task['id']]))
        tick(monkeypatch, '2030-03-16')
        before = snapshot(path)
        assert len(before['case_actions']) == 1
        action = before['case_actions'][0]
        assert action['status'] == 'open'
        task_before = next(t for t in before['zadaci'] if t['id'] == task['id'])
        note = 'SYNTHETIC: Prilog B pribavljen van aplikacije; advokat evidentirao obavljen rad.'
        denied = client.patch('/api/zadaci/' + task['id'] + '/status',
            headers=fake.zaglavlje('B'), json={'status': 'zavrseno', 'komentar': note})
        assert denied.status_code == 404 and snapshot(path) == before
        response = client.patch('/api/zadaci/' + task['id'] + '/status',
            headers=fake.zaglavlje('A'), json={'status': 'zavrseno', 'komentar': note,
                'if_updated_at': task_before['updated_at']})
        assert response.status_code == 200, response.text
        recorded = snapshot(path)
        assert len(recorded['zadaci']) == 1
        completed = recorded['zadaci'][0]
        assert completed['id'] == task['id'] and completed['predmet_id'] == PA
        assert completed['status'] == 'zavrseno' and completed['komentar'] == note
        assert completed['zavrseno_u']
        assert recorded['predmeti'] == before['predmeti']
        stale = client.patch('/api/zadaci/' + task['id'] + '/status',
            headers=fake.zaglavlje('A'), json={'status': 'zavrseno', 'komentar': 'STALE',
                'if_updated_at': task_before['updated_at']})
        assert stale.status_code == 409
        assert snapshot(path) == recorded
        tick(monkeypatch, '2030-03-16')
        after = snapshot(path)
        assert len(after['case_actions']) == 1
        closed = after['case_actions'][0]
        assert closed['id'] == action['id'] and closed['predmet_id'] == PA
        assert closed['status'] == 'closed' and closed['closed_at']
        assert closed['dokaz']['task_id'] == task['id']
        assert closed['dokaz']['zatvaranje']['event_type'] == 'InternalExpectationCheck'
        assert len(after['zadaci']) == 1 and after['zadaci'][0] == completed
        view = client.get('/api/case-actions/predmeti/' + PA, headers=fake.zaglavlje('A'))
        assert view.status_code == 200 and view.json()['akcije'] == []
        saved_task = client.get('/api/zadaci/moji?status_filter=zavrseno', headers=fake.zaglavlje('A'))
        assert saved_task.status_code == 200, saved_task.text
        assert [(t['id'], t['komentar']) for t in saved_task.json()['zadaci']] == [(task['id'], note)]
        assert not after['proactive_alerts']
    finally:
        client.close()
        fake.ocisti()
    results = [resume(path, day, [task['id']]) for day in ('2030-03-16', '2030-03-17')]
    for result in results:
        assert result['state']['case_actions'] == after['case_actions']
        assert len(result['state']['zadaci']) == 1
        assert result['state']['zadaci'][0] == completed
        assert result['view']['akcije'] == []
        assert result['state']['predmeti'] == before['predmeti']
        assert result['network']['unexpected_outbound_attempts'] == 0
        assert result['network']['external_connections_permitted'] == 0
    save_proof('k3-outside-work', {'before': before, 'recorded': recorded,
        'after': after, 'restarted': results,
        'completed_task_view': saved_task.json(), 'remaining_open_actions': [],
        'scope': 'Existing task status/comment API and sole Case Actions writer; persisted synthetic DB adapter, not real Auth/PG/RLS.'})
