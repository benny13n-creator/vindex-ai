"""One native speech node: actual GoTrue/PG/Storage/app, ElevenLabs transport only mocked.

Run only inside the existing manifest-owned S17 lab. Never create a projection,
draft, token or approval fixture; all spoken references come from actual work.
"""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import threading
import time


BUDGET_TABLE = 'beni_speech_monthly_budget'
BUDGET_RPC = 'beni_reserve_speech_characters'


def budget_rows(acceptance):
    """Independent LAB_SETUP read; service_role deliberately has no table access."""
    with acceptance.pg() as connection:
        return [(row[0].isoformat(), row[1]) for row in connection.execute(
            'SELECT period,used_characters FROM public.beni_speech_monthly_budget ORDER BY period').fetchall()]


def verify(case, proof):
    assert os.environ.get('R13_CI_LAB') == '1'
    assert os.environ['SUPABASE_URL'] == 'http://api-gw:8000'
    acceptance = sys.modules[type(case).__module__]
    control = acceptance.CONTROL
    sdk = acceptance.native()
    grant_file = control / 'speech-grants.json'
    pause = control / 'speech-provider-pause'
    entered = control / 'speech-provider-entered'
    release = control / 'speech-provider-release'
    own_files = [grant_file, pause, entered, release]
    assert control == Path('/lab/control') and not control.is_symlink()
    assert all(not path.exists() for path in own_files), 'Speech controls already exist'
    pool = None
    future = None
    matter = None
    inflight_matter = None
    grants_enabled = False
    proof.update(execution_class='REAL_AUTH_POSTGREST_POSTGRES_STORAGE_WITH_APP',
                 eleven='HTTPX_MOCKTRANSPORT_ONLY', real_provider_calls=0,
                 audible_serbian_quality='NOT_RUN', checkpoints={})

    def sha(text):
        return hashlib.sha256(text.encode('utf-8')).hexdigest()

    def mock_calls():
        return [row for row in acceptance.boundary() if row.get('kind') == 'ELEVEN_SPEECH_MOCK']

    def raw(table, **filters):
        query = sdk.table(table).select('*')
        for key, value in filters.items(): query = query.eq(key, value)
        return query.execute().data

    def unchanged_snapshot():
        # Independent SDK reads, not a projector/list/read-state operation.
        return {name: sorted(raw(name, user_id=case.a['id']),
                            key=lambda row: json.dumps(row, sort_keys=True))
                for name in ('staging_memory', 'beni_projection', 'feature_usage', 'user_credits')}

    def read_versions():
        return {row['id']: row['read_version'] for row in raw('beni_projection', user_id=case.a['id'])
                if row['record_type'] == 'item'}

    def current_credit_usage():
        return {name: sorted(raw(name, user_id=case.a['id']),
                            key=lambda row: json.dumps(row, sort_keys=True))
                for name in ('feature_usage', 'user_credits')}

    def check_no_store(response):
        assert response.headers.get('cache-control') == 'private, no-store', 'Speech response private cache policy missing'
        assert response.headers.get('pragma') == 'no-cache', 'Speech response pragma missing'
        assert 'authorization' in response.headers.get('vary', '').lower(), 'Speech Vary policy missing'

    def prepare(body, token=None):
        response = case.app('POST', '/api/beni/speech/prepare', json=body,
                            **({'token': token} if token else {}))
        check_no_store(response)
        return response

    def audio(body, plan, token=None):
        payload = {**body, 'expected_text_sha256': plan['text_sha256'],
                   'expected_source_fence_sha256': plan['source_fence_sha256'],
                   'expected_policy_revision': plan['policy_revision'], 'segment_index': 0}
        response = case.app('POST', '/api/beni/speech/audio', json=payload,
                            **({'token': token} if token else {}))
        check_no_store(response)
        return response

    def deny(response, codes):
        assert response.status_code in codes, 'Speech denial status is not fail-closed'
        assert response.headers.get('content-type', '').split(';')[0] != 'audio/wav', 'Denied audio leaked'

    def owner(uid, target=None):
        result = sdk.table('predmeti').update({'user_id': uid}).eq('id', target or matter).execute().data
        assert len(result) == 1 and result[0]['user_id'] == uid, 'Native owner control failed'

    try:
        # Earlier nodes share this app's process-local route counters. Start
        # this independent scenario in a fresh owned app process; real Auth,
        # PostgreSQL and Storage remain running with their existing records.
        proof['initial_app_restart'] = acceptance.service_request('app', 'restart')
        restarted = proof['initial_app_restart']
        case.assertNotEqual((restarted['before']['host_pid'], restarted['before']['started_at']),
                            (restarted['after']['host_pid'], restarted['after']['started_at']))
        # Same minimal real SDK owner-scope fixture used by R5; no outbox job.
        # Source upload/download, task, continuation, edits and projection are app calls.
        matter = sdk.table('predmeti').insert({'user_id': case.a['id'],
            'naziv': 'SYNTHETIC S17 speech reference case'}).execute().data[0]['id']
        document = case.upload(matter)
        made = case.task(matter=matter)
        state = case.answer(made['staging_id'], {'poruka_klijenta':
            'SYNTHETIC: neutralan pregled primljene dokumentacije, bez slanja.'})
        assert state['state'] == 'READY_FOR_REVIEW', 'Fresh speech work did not save a draft'
        row = acceptance.ok(case.app('GET', '/api/staging/' + state['result_id']), (200,)).json()
        for suffix in ('\nSPEECH ADVOKAT: prva izmena; tačno.', '\nSPEECH ADVOKAT: druga izmena — pitanje?'):
            text = row['tekst'] + suffix
            acceptance.ok(case.app('PATCH', '/api/staging/' + row['id'] + '/tekst',
                json={'tekst': text, 'rev': row['rev'], 'sha256': row['sha256']}), (200,))
            row = acceptance.ok(case.app('GET', '/api/staging/' + row['id']), (200,)).json()
            assert row['tekst'] == text, 'Fresh speech edit was not preserved'
        assert row['rev'] == 3 and len(row['revisions']) == 3, 'Speech draft is not actual r3'
        stored = acceptance.projection(case.a['id'], made['staging_id'])
        selected = [item for item in stored if item['payload']['kind'] == 'review' and item['payload']['active']]
        assert len(selected) == 1, 'Fresh speech decision was not projected by the app'
        item = acceptance.ok(case.app('GET', '/api/beni/items/' + selected[0]['id']), (200,)).json()
        assert item['state'] == 'READY_FOR_REVIEW' and item['predmet_id'] == matter
        blocks = [item['predmet_naziv'], item['what'], item['why']]
        item_text = '\n\n'.join(blocks)
        refs = [({'kind': 'item', 'reference_id': item['id'], 'expected_revision': item['version']}, item_text),
                ({'kind': 'draft', 'reference_id': row['id'], 'expected_revision': row['rev']}, row['tekst'])]
        # Ownership revoke/restore is a genuine source revision change. Keep an
        # independent current draft for the later inflight check, rather than
        # patching an old snapshot/hash or pretending restoration means fresh.
        inflight_matter = sdk.table('predmeti').insert({'user_id': case.a['id'],
            'naziv': 'SYNTHETIC S17 independent inflight speech case'}).execute().data[0]['id']
        inflight_source = case.upload(inflight_matter)
        inflight_task = case.task(matter=inflight_matter)
        inflight_state = case.answer(inflight_task['staging_id'], {'poruka_klijenta':
            'SYNTHETIC: nezavisan neutralan pregled, bez slanja.'})
        assert inflight_state['state'] == 'READY_FOR_REVIEW', 'Independent inflight draft is not current'
        inflight_row = acceptance.ok(case.app('GET', '/api/staging/' + inflight_state['result_id']), (200,)).json()
        inflight_ref = {'kind': 'draft', 'reference_id': inflight_row['id'], 'expected_revision': inflight_row['rev']}
        refs.append((inflight_ref, inflight_row['tekst']))
        proof['origin'] = {'matter_id': matter, 'source_document_id': document['id'],
            'task_id': made['staging_id'], 'item_id': item['id'], 'draft_id': row['id'],
            'draft_revision': 3, 'text_sha256': sha(row['tekst']),
            'source_storage_download_verified': True, 'projection_fixture_seeded': False}
        proof['inflight_origin'] = {'matter_id': inflight_matter, 'source_document_id': inflight_source['id'],
            'task_id': inflight_task['staging_id'], 'draft_id': inflight_row['id'],
            'revision': inflight_row['rev'], 'text_sha256': sha(inflight_row['tekst']),
            'origin': 'independent actual app preparation; not a refreshed fixture hash'}

        initial_calls = len(mock_calls())
        before_default_budget = budget_rows(acceptance)
        deny(prepare(refs[0][0]), (403,))
        assert len(mock_calls()) == initial_calls, 'Default deny reached ElevenLabs boundary'
        assert budget_rows(acceptance) == before_default_budget, 'Unapproved processing consumed budget'
        grants = [{'classification': 'SYNTHETIC', 'processor': 'elevenlabs', 'user_id': case.a['id'],
            'matter_id': inflight_matter if body is inflight_ref else matter,
            'kind': body['kind'], 'reference_id': body['reference_id'], 'revision': body['expected_revision'],
            'text_sha256': sha(text), 'locale': 'sr', 'policy_revision': 'native-synthetic-v1'}
            for body, text in refs]
        encoded = json.dumps(grants, ensure_ascii=False).encode('utf-8')
        fd = os.open(grant_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as out: out.write(encoded)
        assert stat.S_IMODE(grant_file.stat().st_mode) == 0o600
        assert grant_file.stat().st_uid == control.stat().st_uid
        grants_enabled = True
        acceptance.service_request('app', 'restart')
        proof['grant_configuration'] = {'file_mode': '0600', 'records': len(grants),
            'sha256': hashlib.sha256(encoded).hexdigest(), 'origin': 'exact actual app references; not seeded work'}
        before = unchanged_snapshot()
        reads = read_versions()
        credits = current_credit_usage()
        model_calls = acceptance.model_count()
        initial_budget = budget_rows(acceptance)
        # Actual DB privilege failure at the reservation boundary; no fake
        # repository/auth result and no provider call. This is a named LAB
        # fault injection, not part of migration153 or a production procedure.
        fault_plan = acceptance.ok(prepare(refs[0][0]), (200,)).json()
        fault_calls = len(mock_calls())
        try:
            with acceptance.pg() as connection:
                connection.execute('REVOKE EXECUTE ON FUNCTION '
                    'public.beni_reserve_speech_characters(integer) FROM service_role')
            deny(audio(refs[0][0], fault_plan), (503,))
            assert len(mock_calls()) == fault_calls, 'Budget failure reached provider'
            assert budget_rows(acceptance) == initial_budget, 'Failed reservation consumed budget'
            assert unchanged_snapshot() == before, 'Budget failure changed business records'
        finally:
            with acceptance.pg() as connection:
                connection.execute('GRANT EXECUTE ON FUNCTION '
                    'public.beni_reserve_speech_characters(integer) TO service_role')
        # Fresh actual app process restores existing route-counter allowance;
        # this is not a retry of a charged provider request (none was made).
        acceptance.service_request('app', 'restart')
        proof['checkpoints']['budget_db_failure'] = {
            'fault': 'LAB_ONLY_REVOKE_EXECUTE_RESTORED_IN_FINALLY',
            'status': 503, 'provider_calls': 0, 'budget_unchanged': True,
            'business_records_unchanged': True}
        plans = []
        for body, text in refs[:2]:
            response = prepare(body)
            plan = acceptance.ok(response, (200,)).json()
            assert plan['text'] == text and plan['text_sha256'] == sha(text), 'Prepared speech text differs from visible revision'
            assert ''.join(part['text'] for part in plan['segments']) == text
            assert plan['locale'] == 'sr' and plan['voice'] == '6WwXjDDEMyNmFG95zycZ'
            assert plan['provider'] == 'elevenlabs' and plan['region'] == 'standard'
            assert plan['endpoint'] == 'api.elevenlabs.io' and plan['model'] == 'eleven_v4'
            previous = len(mock_calls())
            budget_before = sum(used for _, used in budget_rows(acceptance))
            result = acceptance.ok(audio(body, plan), (200,))
            assert result.headers.get('content-type') == 'audio/wav' and result.content[:4] == b'RIFF'
            assert len(mock_calls()) == previous + 1
            assert mock_calls()[-1]['text_sha256'] == sha(plan['segments'][0]['text'])
            assert sum(used for _, used in budget_rows(acceptance)) == budget_before + len(plan['segments'][0]['text']), 'Actual speech did not reserve exact source characters'
            proof['checkpoints'][body['kind']] = {'reference_id': body['reference_id'],
                'revision': body['expected_revision'], 'text_sha256': plan['text_sha256'],
                'source_fence_sha256': plan['source_fence_sha256'], 'audio_sha256': hashlib.sha256(result.content).hexdigest(),
                'audio_bytes': len(result.content), 'transport': 'synthetic PCM MockTransport, not audible-quality proof'}
            plans.append(plan)
        assert unchanged_snapshot() == before, 'Positive speech requests changed native records'
        proof['checkpoints']['positive_no_writes'] = True

        body, plan = refs[1][0], plans[1]
        previous = len(mock_calls())
        denied_budget = budget_rows(acceptance)
        deny(prepare(body, case.tb), (403, 404))
        deny(audio(body, plan, case.tb), (403, 404))  # audio request 3; no provider effect.
        assert len(mock_calls()) == previous
        assert budget_rows(acceptance) == denied_budget, 'Cross-user denial consumed budget'
        assert unchanged_snapshot() == before, 'Cross-user speech changed native records'

        # Prove source invalidation while the old plan is otherwise current,
        # before ownership controls cause their own legitimate revision changes.
        old_source_revision = raw('predmeti', id=matter)[0]['n06_source_revision']
        sdk.table('predmet_dokumenti').update({'tekst_sadrzaj': document['tekst_sadrzaj'] +
            '\nSYNTHETIC SPEECH: novi relevantan izvor.'}).eq('id', document['id']).execute()
        source_revision = raw('predmeti', id=matter)[0]['n06_source_revision']
        assert source_revision > old_source_revision
        after_source_control = unchanged_snapshot()
        deny(prepare(body), (409,))
        deny(audio(body, plan), (409,))  # audio request 4; old source fence.
        assert len(mock_calls()) == previous
        assert budget_rows(acceptance) == denied_budget, 'Stale-source denial consumed budget'
        assert unchanged_snapshot() == after_source_control, 'Source-denied speech changed native records'
        proof['checkpoints']['source_fence'] = {'source_revision_before': old_source_revision,
            'source_revision_after': source_revision, 'denied_before_eleven': True}

        owner_revision = raw('predmeti', id=matter)[0]['n06_source_revision']
        owner(case.b['id'])
        try:
            after_owner_control = unchanged_snapshot()
            deny(prepare(body), (403, 404))
            deny(audio(body, plan), (403, 404))  # audio request 5; same A JWT.
            assert len(mock_calls()) == previous
            assert budget_rows(acceptance) == denied_budget, 'Revoked access consumed budget'
            assert unchanged_snapshot() == after_owner_control, 'Revoked speech changed native records'
        finally:
            owner(case.a['id'])
        restored_revision = raw('predmeti', id=matter)[0]['n06_source_revision']
        assert restored_revision == owner_revision + 2, 'Ownership source revisions did not advance'
        deny(prepare(body), (409,))  # Owner is restored; old saved source is not.
        proof['checkpoints']['same_jwt_cross_and_revoke'] = {'denied_before_eleven': True,
            'owner_restored': True, 'revision_before': owner_revision,
            'revision_after_restore': restored_revision, 'old_plan_still_stale': True}

        # Actual provider boundary is entered before the owner change, then held
        # by a bounded handshake; no sleep-based race or fake permission result.
        inflight_plan = acceptance.ok(prepare(inflight_ref), (200,)).json()
        assert inflight_plan['text_sha256'] == sha(inflight_row['tekst'])
        pause.write_text('pause')
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = pool.submit(audio, inflight_ref, inflight_plan)  # audio request 6.
        acceptance.base.wait_file('speech-provider-entered', 15)
        owner(case.b['id'], inflight_matter)
        after_inflight_control = unchanged_snapshot()
        release.write_text('release')
        response = future.result(timeout=30)
        deny(response, (403, 404))
        assert len(mock_calls()) == previous + 1, 'Inflight test did not cross exactly one ElevenLabs mock boundary'
        assert unchanged_snapshot() == after_inflight_control, 'Inflight denied speech changed native records'
        owner(case.a['id'], inflight_matter)
        proof['checkpoints']['inflight_revoke'] = {'entered_before_owner_change': True,
            'same_jwt': True, 'post_provider_denied': True, 'returned_audio_bytes': 0,
            'provider_boundary_calls': 1, 'owner_restored': True}

        final = raw('staging_memory', id=row['id'])[0]
        assert final['tekst'] == row['tekst'], 'Source-fenced speech replaced the saved r3 text'
        assert read_versions() == reads, 'Speech changed personal read-state'
        assert current_credit_usage() == credits, 'Speech debited credits or usage'
        assert acceptance.model_count() == model_calls, 'Speech started model work'
        assert {r['id'] for r in raw('staging_memory', user_id=case.a['id'])} == {r['id'] for r in before['staging_memory']}
        proof['checkpoints']['final_no_business_effects'] = {'saved_r3_text_sha256': sha(final['tekst']),
            'read_state_unchanged': True, 'credits_and_usage_unchanged': True,
            'new_business_jobs': 0, 'new_model_calls': 0}
        assert len(mock_calls()) - initial_calls == 3
        assert sum(used for _, used in budget_rows(acceptance)) - sum(used for _, used in initial_budget) == sum(
            len(value['segments'][0]['text']) for value in plans + [inflight_plan]), 'Failed post-provider revoke refunded an attempted segment'
        proof['checkpoints']['monthly_budget'] = {'unit': 'exact source Unicode characters per attempted segment',
            'before': initial_budget, 'after': budget_rows(acceptance), 'unauthorized_stale_no_reservation': True,
            'post_provider_revoke_reservation_retained': True, 'recovery_positive_actual_route': True}
        proof['status'] = 'REAL_AUTH_DB_SPEECH_CONTROLS_VERIFIED_ELEVEN_MOCK_ONLY'
    finally:
        failed = sys.exc_info()[0] is not None
        errors = []
        try:
            if future is not None and not future.done():
                release.write_text('release')
                future.result(timeout=40)
        except Exception as exc:
            errors.append(type(exc).__name__)
        if pool is not None: pool.shutdown(wait=True, cancel_futures=True)
        if matter is not None:
            try: owner(case.a['id'])
            except Exception as exc: errors.append(type(exc).__name__)
        if inflight_matter is not None:
            try: owner(case.a['id'], inflight_matter)
            except Exception as exc: errors.append(type(exc).__name__)
        for path in own_files:
            try: path.unlink(missing_ok=True)
            except Exception as exc: errors.append(type(exc).__name__)
        if grants_enabled:
            try: acceptance.service_request('app', 'restart')
            except Exception as exc: errors.append(type(exc).__name__)
        proof['cleanup'] = {'own_controls_absent': all(not path.exists() for path in own_files),
            'app_restarted_default_deny': grants_enabled and not errors, 'errors': errors}
        if errors and not failed:
            raise RuntimeError('Own speech controls did not cleanly restore')


def verify_budget(case, proof):
    """New153 on actual PG/REST; all setup counter writes are disposable LAB only.

    No provider, legal job, document, auth or repository double is used here.
    Postgres setup seeds the new counter's boundary conditions; the intended
    service role may reserve through the exact RPC but cannot reset its table.
    """
    assert os.environ.get('R13_CI_LAB') == '1'
    assert os.environ['SUPABASE_URL'] == 'http://api-gw:8000'
    acceptance = sys.modules[type(case).__module__]
    proof.update(scope='DISPOSABLE_NATIVE_LAB_ONLY', provider='NOT_CALLED',
                 setup_identity='postgres LAB_SETUP; never app identity',
                 application_identity='service_role via real PostgREST and SET LOCAL ROLE SQL',
                 checkpoints={})
    before_calls = len([r for r in acceptance.boundary() if r.get('kind') == 'ELEVEN_SPEECH_MOCK'])

    def rpc(n):
        return acceptance.native().rpc(BUDGET_RPC, {'p_characters': n}).execute().data

    def current_period(connection):
        return connection.execute("SELECT date_trunc('month',clock_timestamp() AT TIME ZONE 'Europe/Berlin')::date").fetchone()[0]

    def business():
        sdk = acceptance.native()
        return {name: sorted(sdk.table(name).select('*').execute().data,
                             key=lambda row: json.dumps(row, sort_keys=True))
                for name in ('staging_memory', 'beni_projection', 'user_credits', 'feature_usage')}

    records = business()
    with acceptance.pg() as setup:
        period = current_period(setup)
        previous = setup.execute("SELECT (%s::date - interval '1 month')::date", (period,)).fetchone()[0]
        # This is the explicit synthetic new-month starting fixture. We do not
        # change the DB clock or claim an actual wall-clock month transition.
        setup.execute('DELETE FROM public.beni_speech_monthly_budget WHERE period=%s', (period,))
        setup.execute('INSERT INTO public.beni_speech_monthly_budget(period,used_characters) VALUES(%s,300000) '
                      'ON CONFLICT(period) DO UPDATE SET used_characters=300000', (previous,))
    positive = rpc(1)
    assert positive == {'allowed': True, 'period': period.strftime('%Y-%m'), 'used_characters': 1,
                        'reserved_characters': 1, 'limit': 300000, 'remaining': 299999}, 'Service RPC did not create exact current DB-clock bucket'
    rows = dict(budget_rows(acceptance))
    assert rows[previous.isoformat()] == 300000 and rows[period.isoformat()] == 1
    proof['checkpoints']['month_bucket'] = {'previous_period': previous.isoformat(),
        'previous_used': 300000, 'current': positive,
        'clock': 'DB clock_timestamp Europe/Berlin; no caller-controlled period',
        'fixture': 'LAB_SETUP previous full/current absent; not a waited calendar transition'}

    # Direct public/ordinary-user table writes and RPC calls are forbidden.
    # Anonymous PostgREST privilege denial is401, authenticated denial403.
    denied = []
    before_denials = budget_rows(acceptance)
    for token in (None, case.ta, case.tb):
        response = acceptance.rest('POST', 'rpc/' + BUDGET_RPC,
            token=token, json={'p_characters': 1})
        assert response.status_code in (401, 403), 'Public/user budget RPC was available'
        denied.append({'boundary': 'rpc', 'status': response.status_code,
                       'role': 'anon' if token is None else 'authenticated'})
        for method, path, payload in (
            ('GET', BUDGET_TABLE + '?select=period,used_characters', None),
            ('POST', BUDGET_TABLE, {'period': period.isoformat(), 'used_characters': 0}),
            ('PATCH', BUDGET_TABLE + '?period=eq.' + period.isoformat(), {'used_characters': 0}),
            ('DELETE', BUDGET_TABLE + '?period=eq.' + period.isoformat(), None)):
            response = acceptance.rest(method, path, token=token,
                **({'json': payload} if payload is not None else {}))
            assert response.status_code in (401, 403), 'Public/user counter table exposed'
            denied.append({'boundary': method + ' table', 'status': response.status_code,
                           'role': 'anon' if token is None else 'authenticated'})
    for method, path, payload in (
        ('GET', BUDGET_TABLE + '?select=period,used_characters', None),
        ('POST', BUDGET_TABLE, {'period': period.isoformat(), 'used_characters': 0}),
        ('PATCH', BUDGET_TABLE + '?period=eq.' + period.isoformat(), {'used_characters': 0}),
        ('DELETE', BUDGET_TABLE + '?period=eq.' + period.isoformat(), None)):
        response = acceptance.rest(method, path, admin=True,
            **({'json': payload} if payload is not None else {}))
        assert response.status_code == 403, 'App service could reset budget directly'
        denied.append({'boundary': method + ' table', 'status': response.status_code, 'role': 'service_role'})
    assert budget_rows(acceptance) == before_denials
    with acceptance.pg() as setup:
        for role in ('anon', 'authenticated', 'service_role'):
            privileges = setup.execute("SELECT has_table_privilege(%s,'public.beni_speech_monthly_budget','SELECT'), "
                "has_table_privilege(%s,'public.beni_speech_monthly_budget','INSERT'), "
                "has_table_privilege(%s,'public.beni_speech_monthly_budget','UPDATE'), "
                "has_table_privilege(%s,'public.beni_speech_monthly_budget','DELETE'), "
                "has_function_privilege(%s,'public.beni_reserve_speech_characters(integer)','EXECUTE')",
                (role, role, role, role, role)).fetchone()
            assert privileges == (False, False, False, False, role == 'service_role'), 'Effective budget privileges differ'
    proof['checkpoints']['role_denials'] = {'http': denied, 'no_counter_change': True,
        'service_table_writes': 'FORBIDDEN; reservation RPC only'}

    rolled = acceptance.pg()
    try:
        rolled.execute('SET LOCAL ROLE service_role')
        reservation = rolled.execute('SELECT public.beni_reserve_speech_characters(400)').fetchone()[0]
        assert reservation['allowed'] and reservation['used_characters'] == 401
        rolled.rollback()
    finally:
        rolled.close()
    assert budget_rows(acceptance) == before_denials, 'Rolled-back reservation persisted'
    proof['checkpoints']['transaction_rollback'] = {'attempted_characters': 400, 'persisted': 0}

    # Hold the actual counter row while two actual service-role transactions
    # start together. Both must be observed waiting in PostgreSQL before we
    # release the setup lock; no sleep-based race or lucky repeated requests.
    with acceptance.pg() as setup:
        setup.execute('UPDATE public.beni_speech_monthly_budget SET used_characters=299600 WHERE period=%s', (period,))
    gate = threading.Barrier(3, timeout=10)
    workers = []
    lock = acceptance.pg()
    observer = acceptance.pg(); observer.autocommit = True
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=2)
    try:
        lock.execute('SELECT period FROM public.beni_speech_monthly_budget WHERE period=%s FOR UPDATE', (period,))
        blocker = lock.execute('SELECT pg_backend_pid()').fetchone()[0]
        def reserve_at_barrier():
            connection = acceptance.pg()
            state = {'pid': None}
            try:
                connection.execute('SET LOCAL ROLE service_role')
                state['pid'], actor = connection.execute('SELECT pg_backend_pid(),current_user').fetchone()
                assert actor == 'service_role'
                workers.append(state)
                gate.wait()
                value = connection.execute('SELECT public.beni_reserve_speech_characters(400)').fetchone()[0]
                connection.commit()
                return value
            finally:
                connection.close()
        futures = [pool.submit(reserve_at_barrier) for _ in range(2)]
        gate.wait()
        assert len(workers) == 2
        deadline = time.monotonic() + 2
        waits = []
        poll = threading.Event()
        while time.monotonic() < deadline:
            waits = observer.execute('SELECT pid,wait_event_type,pg_blocking_pids(pid) '
                'FROM pg_stat_activity WHERE pid=ANY(%s)', ([w['pid'] for w in workers],)).fetchall()
            if len(waits) == 2 and all(row[1] == 'Lock' and row[2] for row in waits): break
            if any(f.done() for f in futures): raise AssertionError('Reservation ended before observed DB lock barrier')
            poll.wait(.01)
        assert len(waits) == 2 and all(row[1] == 'Lock' and row[2] for row in waits), 'Both native reservations did not reach DB lock barrier'
        proof['checkpoints']['concurrent_lock_barrier'] = {'blocker_pid': blocker,
            'waits': [{'pid': r[0], 'wait_event_type': r[1], 'blocking_pids': r[2]} for r in waits]}
        lock.commit()
        outcomes = [future.result(timeout=10) for future in futures]
    finally:
        lock.rollback(); lock.close(); observer.close()
        pool.shutdown(wait=True, cancel_futures=True)
    assert sorted(row['allowed'] for row in outcomes) == [False, True]
    assert all(row['used_characters'] == 300000 and row['remaining'] == 0 and row['limit'] == 300000 for row in outcomes)
    assert sorted(row['reserved_characters'] for row in outcomes) == [0, 400]
    final = budget_rows(acceptance)
    assert dict(final)[period.isoformat()] == 300000 and dict(final)[previous.isoformat()] == 300000
    proof['checkpoints']['concurrency'] = {'initial': 299600, 'requests': [400, 400],
        'outcomes': outcomes, 'final': 300000, 'automatic_retry': False}

    restart = acceptance.service_request('db', 'restart')
    app_restart = acceptance.service_request('app', 'restart')
    for receipt in (restart, app_restart):
        assert (receipt['before']['host_pid'], receipt['before']['started_at']) != (
            receipt['after']['host_pid'], receipt['after']['started_at']), 'Controlled restart did not change process identity'
    # Read before any RPC/replay; no seed, fixture or process RAM reconstruction.
    persisted = budget_rows(acceptance)
    assert persisted == final, 'Budget lost at controlled DB/app restart'
    assert business() == records, 'Budget proofs changed business/read-state/credit records'
    assert len([r for r in acceptance.boundary() if r.get('kind') == 'ELEVEN_SPEECH_MOCK']) == before_calls
    proof['checkpoints']['restart_read_before_rpc'] = {'database': restart, 'application': app_restart,
        'before': final, 'after': persisted, 'reseed_or_rpc_before_readback': False}
    proof['status'] = 'REAL_POSTGRES_MONTHLY_BUDGET_VERIFIED_NO_PROVIDER_CALLS'
