"""Recorded absence + existing delegation, without inventing device delivery."""
import json

from tests import ns006_fake as fake
from tests.test_s11_canonical_restart import start, create, save_proof
from tests.test_s11_expected_supplement import tick, PA
from tests.test_s11_substitution import record_absence, delegate
from tests.beni_night.s11_state_adapter import snapshot


def test_persisted_absence_and_unregistered_device_preserve_responsible_action(monkeypatch, tmp_path):
    path = tmp_path / 'responsibility.sqlite'
    client, database = start(monkeypatch, path)
    try:
        task = create(client, 'SYNTHETIC supplement during absence')
        monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_ENABLED', '1')
        monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_SYNTHETIC_TASK_IDS', json.dumps([task['id']]))
        # No subscription exists: no registered physical delivery destination.
        assert not database.tabele.get('push_subscriptions')
        tick(monkeypatch, '2030-03-16')
        before = snapshot(path)
        action = before['case_actions'][0]
        owner_before = client.get('/api/case-actions/predmeti/' + PA, headers=fake.zaglavlje('A'))
        assert owner_before.status_code == 200
        assert [a['id'] for a in owner_before.json()['akcije']] == [action['id']]
        assert client.get('/api/case-actions/predmeti/' + PA, headers=fake.zaglavlje('B')).status_code == 404

        record_absence(database)  # explicitly pre-recorded synthetic source, not an absence UI writer
        database.persist()
        assert client.get('/api/case-actions/predmeti/' + PA, headers=fake.zaglavlje('B')).status_code == 404
        assert client.get('/api/case-actions/worklist', headers=fake.zaglavlje('B')).json()['ukupno_otvorenih_akcija'] == 0
        delegate(client)  # normal authenticated enterprise grant route
        after = snapshot(path)
        substitute = client.get('/api/case-actions/predmeti/' + PA, headers=fake.zaglavlje('B'))
        assert substitute.status_code == 200, substitute.text
        projected = substitute.json()['akcije']
        assert len(projected) == 1 and projected[0]['id'] == action['id']
        assert projected[0]['status'] == 'open'
        assert projected[0]['responsibility'] == {
            'mode': 'authorized_substitute', 'owner_absent': True,
            'accountable_owner_id': 'uid-A', 'acting_user_id': 'uid-B',
            'notification_delivery': 'NOT_REQUESTED'}
        assert projected[0]['dokaz']['notification_delivery'] == 'NOT_REQUESTED'
        listed = client.get('/api/case-actions/worklist', headers=fake.zaglavlje('B'))
        assert listed.status_code == 200 and listed.json()['ukupno_otvorenih_akcija'] == 1
        assert before['case_actions'] == after['case_actions']  # delegation doesn't copy or close business work
        assert after['zadaci'][0]['dodeljen_uid'] == before['zadaci'][0]['dodeljen_uid'] == 'uid-A'
        assert next(p for p in after['predmeti'] if p['id'] == PA)['user_id'] == 'uid-A'
        assert [(g['od_user_id'], g['na_user_id'], g['predmet_id']) for g in after['predmet_delegiranja']] == [('uid-A', 'uid-B', PA)]
        assert not database.tabele.get('notifications') and not database.tabele.get('proactive_alerts')
        assert not database.tabele.get('beni_office_notice_deliveries')
        owner_after = client.get('/api/case-actions/predmeti/' + PA, headers=fake.zaglavlje('A'))
        assert [a['id'] for a in owner_after.json()['akcije']] == [action['id']]
        database.table('predmet_delegiranja').update({'status': 'otkazano'}).eq('predmet_id', PA).execute()
        assert client.get('/api/case-actions/predmeti/' + PA, headers=fake.zaglavlje('B')).status_code == 404
        assert client.get('/api/case-actions/worklist', headers=fake.zaglavlje('B')).json()['ukupno_otvorenih_akcija'] == 0
        assert snapshot(path)['case_actions'] == before['case_actions']
        save_proof('k2-responsibility', {'before': before, 'after_delegation': after,
            'owner_before': owner_before.json(), 'owner_after': owner_after.json(),
            'substitute_view': substitute.json(), 'after_revocation': snapshot(path),
            'device_state': 'NO_REGISTERED_DEVICE', 'delivery': 'NOT_REQUESTED',
            'physical_device_test': 'NOT_RUN',
            'scope': 'Canonical ASGI/grant/readback; synthetic Auth and SQLite-backed DB double; pre-recorded absence.'})
    finally:
        client.close()
        fake.ocisti()
