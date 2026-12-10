"""OFF durable backlog, restart and unchanged ordinary dispatch. No real DB claim."""
import asyncio
import copy
from datetime import timedelta
import json
import os
import subprocess
import sys
from uuid import uuid4

import pytest
from tests import ns006_fake as fake
from tests.beni_night.paths import session_root
from tests.beni_night.s11_state_adapter import install_clock, snapshot
from tests.test_s11_canonical_restart import start, create
from tests.test_s11_expected_supplement import tick, PA


def proof(name, value):
    folder = session_root() / 'evidence' / os.environ.get('BENI_NIGHT_PROOF_LABEL', 's11-off')
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (name + '.json')).write_text(json.dumps(value, indent=2), encoding='utf-8')


def event(state, identity):
    return next(e for e in state['events'] if e['id'] == identity)


def source_reads(journal):
    return [entry for entry in journal if entry.get('radnja') == 'select'
            and entry.get('tabela') in ('zadaci', 'predmeti', 'case_actions')]


def restart(path, task, clock, disabled=False):
    command = [sys.executable, '-X', 'utf8', '-m', 'tests.beni_night.s11_canonical_worker',
               str(path), '2030-03-16', task['id'], '--clock-utc', clock.isoformat()]
    if disabled:
        command.append('--disabled')
    return json.loads(subprocess.check_output(command, text=True, encoding='utf-8', timeout=40))


@pytest.fixture
def saved(monkeypatch, tmp_path):
    path = tmp_path / 'off-recovery.sqlite'
    client, database = start(monkeypatch, path)
    clock = install_clock(monkeypatch, '2030-03-16T12:00:00+00:00')
    task = create(client, 'SYNTHETIC saved expectation before pause')
    monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_ENABLED', '1')
    monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_SYNTHETIC_TASK_IDS', json.dumps([task['id']]))
    from services.event_bus import emit_durable, EventType
    identity = str(uuid4())
    asyncio.run(emit_durable(EventType.INTERNAL_EXPECTATION_CHECK, 'uid-A', PA,
        {'task_id': task['id']}, supa=database, event_id=identity))
    try:
        yield client, database, path, task, identity, clock
    finally:
        client.close()
        fake.ocisti()


def test_off_restart_preserves_pending_then_on_runs_once(saved, monkeypatch):
    _, database, path, task, identity, clock = saved
    before = snapshot(path)
    monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_ENABLED', '0')
    start_io = len(database.dnevnik)
    tick(monkeypatch, '2030-03-16')
    paused = snapshot(path)
    reads = source_reads(database.dnevnik[start_io:])
    proof('first-off', {'before': before, 'after': paused, 'source_reads': reads})
    assert not paused['case_evolution_consequences'] and not paused['case_actions']
    assert not reads
    pending = event(paused, identity)
    assert pending['dispatched_at'] is None and pending['dispatch_attempts'] == 0
    for field in ('payload', 'user_id', 'predmet_id', 'last_error'):
        assert pending[field] == event(before, identity)[field]
    # Keep the existing 120s outbox lease. Pause is not a failed attempt or success.
    clock[0] += timedelta(seconds=121)
    after_off_restart = restart(path, task, clock[0], disabled=True)
    assert event(after_off_restart['state'], identity)['dispatched_at'] is None
    assert event(after_off_restart['state'], identity)['dispatch_attempts'] == 0
    assert not after_off_restart['state']['case_evolution_consequences']
    assert not source_reads(after_off_restart['dispatch_io'])
    assert not after_off_restart['state']['case_actions']
    clock[0] += timedelta(seconds=121)
    resumed = restart(path, task, clock[0])
    repeated = restart(path, task, clock[0])
    assert resumed['pid'] != after_off_restart['pid']
    own_effects = [e for e in resumed['state']['case_evolution_consequences'] if e['event_id'] == identity]
    assert len(own_effects) == 1 and own_effects[0]['status'] == 'completed'
    assert event(resumed['state'], identity)['dispatched_at']
    assert len(resumed['state']['case_actions']) == 1
    action = resumed['state']['case_actions'][0]
    assert action['predmet_id'] == PA and action['dokaz']['task_id'] == task['id']
    assert repeated['state']['case_actions'] == resumed['state']['case_actions']
    assert repeated['state']['case_evolution_consequences'] == resumed['state']['case_evolution_consequences']
    assert [a['id'] for a in repeated['view']['akcije']] == [action['id']]
    for result in (after_off_restart, resumed, repeated):
        assert result['network']['unexpected_outbound_attempts'] == 0
        assert result['network']['external_connections_permitted'] == 0
    proof('off-restart-on-replay', {'before': before, 'paused': paused,
        'off_restart': after_off_restart, 'resumed': resumed, 'repeated': repeated,
        'clock_scope': 'Existing lease clocks in SQLite-backed DB double, not PostgreSQL time'})


@pytest.mark.parametrize('missing_claim_rpc', [False, True])
def test_full_off_batch_does_not_starve_unrelated_event(saved, monkeypatch, missing_claim_rpc):
    _, database, path, _, identity, _ = saved
    from services import event_bus
    for _ in range(2):
        asyncio.run(event_bus.emit_durable(event_bus.EventType.INTERNAL_EXPECTATION_CHECK,
            'uid-A', PA, {}, supa=database, event_id=str(uuid4())))
    ordinary = str(uuid4())
    asyncio.run(event_bus.emit_durable(event_bus.EventType.GENOME_UPDATED, 'uid-A', PA,
        {'verzija': 1, 'trigger': 'SYNTHETIC ordinary event'}, supa=database, event_id=ordinary))
    audit = []
    async def observe_audit(action, **kwargs):
        audit.append({'action': action, 'resource_id': kwargs.get('resource_id')})
    import shared.audit_immutable
    monkeypatch.setattr(shared.audit_immutable, 'log_action', observe_audit)
    monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_ENABLED', '0')
    if missing_claim_rpc:
        original_rpc = database.rpc
        def missing_rpc(name, *args, **kwargs):
            if name == 'claim_pending_events':
                raise RuntimeError('PGRST202: Could not find the function public.claim_pending_events')
            return original_rpc(name, *args, **kwargs)
        monkeypatch.setattr(database, 'rpc', missing_rpc)
    start_io = len(database.dnevnik)
    first = asyncio.run(event_bus.dispatch_pending_events(batch_size=2))
    second = asyncio.run(event_bus.dispatch_pending_events(batch_size=2))
    state = snapshot(path)
    assert [first['dispecovano'], second['dispecovano']] == ([1, 0] if missing_claim_rpc else [0, 1])
    assert first['greske'] == second['greske'] == 0
    assert audit == [{'action': 'genome_refresh', 'resource_id': PA}]
    assert event(state, ordinary)['dispatched_at']
    assert len([e for e in state['events'] if e['dispatched_at'] is None]) == 3
    assert not state['case_evolution_consequences'] and not state['case_actions']
    assert not source_reads(database.dnevnik[start_io:])
    proof('ordinary-progress-' + ('fallback' if missing_claim_rpc else 'claim'),
          {'first_tick': first, 'second_tick': second, 'state': state, 'audit': audit})


@pytest.mark.parametrize('entrypoint', ['handler', 'executor', 'bus'])
@pytest.mark.parametrize('flag', [None, '0'])
def test_direct_entrypoints_refuse_off_before_source_or_consequence(saved, monkeypatch, entrypoint, flag):
    _, database, path, _, identity, _ = saved
    from shared.beni_followup import FollowupPaused
    from services import event_bus, case_evolution
    if flag is None:
        monkeypatch.delenv('VINDEX_BENI_FOLLOWUP_ENABLED')
    else:
        monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_ENABLED', flag)
    value = event_bus.Event(type=event_bus.EventType.INTERNAL_EXPECTATION_CHECK,
        user_id='uid-A', predmet_id=PA, payload={}, event_id=identity)
    call = {'handler': case_evolution.handle_case_changed,
            'executor': case_evolution._consequence_refresh_case_actions,
            'bus': event_bus.bus.publish_async}[entrypoint]
    before = snapshot(path)
    start_io = len(database.dnevnik)
    with pytest.raises(FollowupPaused):
        asyncio.run(call(value))
    assert snapshot(path) == before
    assert not database.dnevnik[start_io:]


@pytest.mark.parametrize('prior_attempts', [0, 4])
def test_off_observed_after_consequence_claim_is_not_failure_or_completion(saved, monkeypatch, prior_attempts):
    _, database, path, task, identity, clock = saved
    database.table('events').update({'dispatch_attempts': prior_attempts}).eq('id', identity).execute()
    from services import case_evolution
    original = case_evolution._try_claim_consequence
    after_disable = []
    async def disable_after_claim(*args):
        won = await original(*args)
        monkeypatch.setenv('VINDEX_BENI_FOLLOWUP_ENABLED', '0')
        after_disable.append(len(database.dnevnik))
        return won
    monkeypatch.setattr(case_evolution, '_try_claim_consequence', disable_after_claim)
    tick(monkeypatch, '2030-03-16')
    paused = snapshot(path)
    assert event(paused, identity)['dispatched_at'] is None
    assert event(paused, identity)['dispatch_attempts'] == prior_attempts
    effects = [e for e in paused['case_evolution_consequences'] if e['event_id'] == identity]
    assert len(effects) == 1 and effects[0]['status'] == 'pending'
    assert not paused['case_actions'] and not source_reads(database.dnevnik[after_disable[-1]:])
    # Automatic ON polling can occur before the inner 300s lease expires.
    # Waiting must not exhaust an already-used retry budget or ACK the event.
    clock[0] += timedelta(seconds=121)
    waiting = restart(path, task, clock[0])
    proof('waiting-lease-' + str(prior_attempts), waiting)
    assert event(waiting['state'], identity)['dispatched_at'] is None
    assert event(waiting['state'], identity)['dispatch_attempts'] == prior_attempts
    # Reuse the existing 300s consequence lease; no guessed or weakened timeout.
    clock[0] += timedelta(seconds=180)
    resumed = restart(path, task, clock[0])
    replay = restart(path, task, clock[0])
    assert event(resumed['state'], identity)['dispatched_at']
    assert len(resumed['state']['case_actions']) == 1
    assert replay['state']['case_actions'] == resumed['state']['case_actions']
    assert [e['status'] for e in resumed['state']['case_evolution_consequences'] if e['event_id'] == identity] == ['completed']
    proof('pause-after-claim-' + str(prior_attempts),
          {'paused': paused, 'waiting': waiting, 'resumed': resumed, 'replay': replay})
