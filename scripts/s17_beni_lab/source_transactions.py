"""R5 source/publication transactions in the disposable native S17 lab only.

The caller supplies the already authenticated native acceptance case and a proof
dictionary. Checkpoints survive a later assertion failure. No rows representing
tasks, drafts or Beni items are seeded: two drafts come from the actual app.
"""
import hashlib
import json
import os
import sys
import threading
import time


def verify(case, proof):
    """Execute bounded real-PG controls; mutate ``proof`` after each checkpoint."""
    assert os.environ.get('R13_CI_LAB') == '1'
    assert os.environ['SUPABASE_URL'] == 'http://api-gw:8000'
    from psycopg.types.json import Jsonb

    # acceptance may be executed as __main__; reuse its actual loaded globals.
    acceptance = sys.modules[type(case).__module__]
    sdk = acceptance.native()
    owned, workers, connection_pids = [], [], {}
    proof.update(scope='DISPOSABLE_NATIVE_LAB_ONLY', connections=[], checkpoints={},
                 source_operations='real service_role SQL; postgres lock-metadata observer',
                 task_preparations=0, automatic_retry=False)

    def sha(text):
        return hashlib.sha256(text.encode('utf-8')).hexdigest()

    def digest(value):
        return sha(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')))

    def connect(label, lock_timeout='12s'):
        db = acceptance.pg()
        owned.append(db)
        db.execute('SET LOCAL ROLE service_role')
        db.execute("SELECT set_config('lock_timeout', %s, true), "
                   "set_config('statement_timeout', '20s', true)", (lock_timeout,))
        pid, current, session = db.execute(
            'SELECT pg_backend_pid(), current_user, session_user').fetchone()
        connection_pids[id(db)] = pid
        proof['connections'].append({'label': label, 'pid': pid,
                                     'current_user': current, 'session_user': session})
        case.assertEqual((current, session), ('service_role', 'postgres'))
        return db, pid

    def close(db):
        if not db.closed:
            try:
                db.rollback()
            finally:
                db.close()

    def revision(mid):
        rows = sdk.table('predmeti').select('id,user_id,n06_source_revision').eq('id', mid).execute().data
        case.assertEqual(len(rows), 1)
        return rows[0]['n06_source_revision']

    def source(did):
        rows = sdk.table('predmet_dokumenti').select('id,predmet_id,user_id,tekst_sadrzaj').eq('id', did).execute().data
        case.assertEqual(len(rows), 1)
        return rows[0]

    def source_update(db, did, text):
        result = db.execute('UPDATE public.predmet_dokumenti SET tekst_sadrzaj=%s '
                            'WHERE id=%s RETURNING id', (text, did)).fetchall()
        case.assertEqual(len(result), 1)

    def staging_ids():
        return {row['id'] for row in sdk.table('staging_memory').select('id').eq('predmet_id', ma).execute().data}

    def raw_draft(sid):
        rows = sdk.table('staging_memory').select('*').eq('id', sid).execute().data
        case.assertEqual(len(rows), 1)
        return rows[0]

    def app_detail(sid):
        return acceptance.ok(case.app('GET', '/api/staging/' + sid), (200,)).json()

    def publish(db, payload, expected):
        rows = db.execute('SELECT outcome, staging_id FROM public.n06_publish_client_reply_if_current('
                          '%s::uuid,%s::uuid,%s::bigint,%s::jsonb)',
                          (case.a['id'], ma, expected, Jsonb(payload))).fetchall()
        case.assertEqual(len(rows), 1)
        return rows[0][0], str(rows[0][1]) if rows[0][1] is not None else None

    def rpc(payload, expected):
        rows = sdk.rpc('n06_publish_client_reply_if_current', {
            'p_actor_id': case.a['id'], 'p_predmet_id': ma,
            'p_expected_source_revision': expected, 'p_staging_row': payload}).execute().data
        case.assertEqual(len(rows), 1)
        return rows[0]

    def prepare(label):
        made = case.task(matter=ma)
        proof['task_preparations'] += 1
        case.assertLessEqual(proof['task_preparations'], 2)
        state = case.answer(made['staging_id'], {
            'poruka_klijenta': 'SYNTHETIC R5: neutralan pregled dozvoljenih izvora; bez slanja.'})
        case.assertEqual(state['state'], 'READY_FOR_REVIEW')
        row = app_detail(state['result_id'])
        texts = [row['tekst']]
        for suffix in ('\nR5 ADVOKAT: prva izmena; tačno.', '\nR5 ADVOKAT: druga izmena — pitanje?'):
            text = row['tekst'] + suffix
            acceptance.ok(case.app('PATCH', '/api/staging/' + row['id'] + '/tekst', json={
                'tekst': text, 'rev': row['rev'], 'sha256': row['sha256']}), (200,))
            row = app_detail(row['id'])
            case.assertEqual(row['tekst'], text)
            texts.append(text)
        case.assertEqual(row['rev'], 3)
        case.assertEqual([entry['tekst'] for entry in row['revisions']], texts)
        case.assertEqual(row['client_reply']['stanje_izvora'], 'AKTUELNI_SNAPSHOT')
        raw = raw_draft(row['id'])
        expected = raw['quality_detail']['n06_client_reply']['izvori']['source_revision']
        case.assertEqual(expected, revision(ma))
        proof['checkpoints'][label] = {'task_id': made['staging_id'], 'draft_id': row['id'],
            'revision': 3, 'text_sha256': sha(row['tekst']), 'source_revision': expected,
            'source_snapshot_sha256': digest(raw['quality_detail']['n06_client_reply']['izvori'])}
        return made, row, raw, expected

    def start_update(label, did, text):
        state = {'label': label, 'ready': threading.Event(), 'go': threading.Event(),
                 'done': threading.Event(), 'result': {}}
        proof.setdefault('workers', []).append(state['result'])

        def run():
            db = None
            try:
                db, pid = connect(label)
                state['result'].update(label=label, pid=pid, committed=False)
                state['pid'] = pid
                state['ready'].set()
                if not state['go'].wait(10):
                    raise TimeoutError('Source worker start barrier expired')
                source_update(db, did, text)
                db.commit()
                state['result']['committed'] = True
            except Exception as exc:
                state['result'].update(error_type=type(exc).__name__, sqlstate=getattr(exc, 'sqlstate', None))
            finally:
                if db is not None:
                    close(db)
                state['ready'].set()
                state['done'].set()

        thread = threading.Thread(target=run, name='s17-r5-' + label, daemon=True)
        state['thread'] = thread
        workers.append(state)
        thread.start()
        case.assertTrue(state['ready'].wait(10), 'Source worker did not reach its start barrier')
        case.assertIn('pid', state)
        case.assertNotIn('error_type', state['result'])
        return state

    def finish(state):
        case.assertTrue(state['done'].wait(25), 'Source worker exceeded its bounded SQL timeout')
        state['thread'].join(2)
        case.assertFalse(state['thread'].is_alive())
        case.assertNotIn('error_type', state['result'])
        case.assertTrue(state['result']['committed'])

    monitor = None
    try:
        # These are real SDK-created owner scopes. Source files use actual app
        # upload/Storage/readback, not direct document fixtures.
        ma = sdk.table('predmeti').insert({'user_id': case.a['id'],
             'naziv': 'SYNTHETIC R5 source transaction case'}).execute().data[0]['id']
        mc = sdk.table('predmeti').insert({'user_id': case.a['id'],
             'naziv': 'SYNTHETIC R5 unrelated source case'}).execute().data[0]['id']
        first, second, other = case.upload(ma), case.upload(ma), case.upload(mc)
        proof['fixtures'] = {'owner_id': case.a['id'], 'matter_id': ma, 'unrelated_matter_id': mc,
                             'source_ids': [first['id'], second['id']], 'unrelated_source_id': other['id']}
        monitor = acceptance.pg()
        owned.append(monitor)
        monitor.autocommit = True
        mpid, current, session = monitor.execute('SELECT pg_backend_pid(), current_user, session_user').fetchone()
        proof['lock_observer'] = {'pid': mpid, 'current_user': current, 'session_user': session,
                                  'scope': 'LAB_SETUP read-only pg_stat_activity/pg_blocking_pids observer'}

        def blocked(state, blocker_pids, label):
            expected = set(blocker_pids)
            end = time.monotonic() + 8
            poll = threading.Event()
            while time.monotonic() < end:
                row = monitor.execute('SELECT pg_blocking_pids(pid),state,wait_event_type,wait_event '
                                      'FROM pg_stat_activity WHERE pid=%s', (state['pid'],)).fetchone()
                if row and expected.intersection(row[0]) and row[2] == 'Lock':
                    seen = {'blocked_pid': state['pid'], 'blocking_pids': row[0],
                            'state': row[1], 'wait_event_type': row[2], 'wait_event': row[3]}
                    proof.setdefault('lock_waits', {})[label] = seen
                    case.assertFalse(state['done'].is_set(), 'A supposedly blocked source already committed')
                    return seen
                if state['done'].is_set():
                    raise AssertionError('Source ended before the required lock wait was observed')
                poll.wait(.02)  # bounded metadata polling; correctness requires the observed DB wait.
            raise AssertionError('Required parent-row lock wait was not observed')

        _, draft1, raw1, expected1 = prepare('first_app_r3')
        first_effects_from = len(acceptance.boundary())
        text1 = source(first['id'])['tekst_sadrzaj'] + '\nSYNTHETIC R5 committed before publication.'
        before_rows = staging_ids()
        db, _ = connect('source-before-publication')
        source_update(db, first['id'], text1)
        db.commit(); close(db)
        rejected = rpc(raw1, expected1)
        after_revision = revision(ma)
        proof['checkpoints']['source_before_publication'] = {'expected_revision': expected1,
            'current_revision': after_revision, 'outcome': rejected['outcome'],
            'staging_ids_unchanged': before_rows == staging_ids(), 'source_text_sha256': sha(text1)}
        case.assertEqual(after_revision, expected1 + 1)
        case.assertEqual(rejected, {'outcome': 'source_changed', 'staging_id': None})
        case.assertEqual(staging_ids(), before_rows)
        case.assertEqual(source(first['id'])['tekst_sadrzaj'], text1)
        case.assertEqual(app_detail(draft1['id'])['client_reply']['stanje_izvora'], 'PROMENJEN_ILI_NEDOSTUPAN')
        first_effects = acceptance.boundary()[first_effects_from:]
        case.assertFalse(any(row.get('kind') in ('APPROVAL_AUDIT_CALL', 'MODEL_DOUBLE', 'VECTOR_DOUBLE') for row in first_effects))
        case.assertFalse(any(row.get('rpc') == 'n06_approve_client_reply_if_current' for row in first_effects))
        proof['checkpoints']['source_before_publication']['new_model_vector_approval_effects'] = 0

        task2, draft2, raw2, expected2 = prepare('second_app_r3')
        effects_from = len(acceptance.boundary())
        before_rows = staging_ids()
        publication, publication_pid = connect('publication-parent-lock')
        # Invoke the real function first and keep its transaction uncommitted.
        # No test-issued parent lock may substitute for the RPC's own lock.
        outcome, published_id = publish(publication, raw2, expected2)
        proof['checkpoints']['publication_before_source'] = {'publication_pid': publication_pid,
            'outcome': outcome, 'published_id': published_id,
            'published_source_revision': expected2, 'parent_lock_origin': 'actual publication RPC'}
        case.assertEqual(outcome, 'published')
        case.assertIsNotNone(published_id)
        text2 = source(second['id'])['tekst_sadrzaj'] + '\nSYNTHETIC R5 source after publication.'
        update = start_update('source-after-publication', second['id'], text2)
        update['go'].set()
        blocked(update, [publication_pid], 'publication_before_source')
        proof['checkpoints']['publication_before_source'].update(source_pid=update['pid'], source_was_blocked=True)
        publication.commit(); close(publication)
        finish(update)
        proof['checkpoints']['publication_before_source'].update(source_revision_after=revision(ma),
            staging_ids_after=sorted(staging_ids()), source_text_sha256=sha(source(second['id'])['tekst_sadrzaj']))
        case.assertEqual(revision(ma), expected2 + 1)
        case.assertEqual(staging_ids(), before_rows | {published_id})
        historical = raw_draft(published_id)
        case.assertEqual(historical['status'], 'pending')
        case.assertEqual(historical['tekst'], draft2['tekst'])
        case.assertEqual(historical['quality_detail'], raw2['quality_detail'])
        case.assertEqual(source(second['id'])['tekst_sadrzaj'], text2)
        stale = app_detail(published_id)
        case.assertEqual(stale['client_reply']['stanje_izvora'], 'PROMENJEN_ILI_NEDOSTUPAN')
        proof['checkpoints']['publication_before_source'].update(source_revision_after=revision(ma),
            published_pending=True, source_state_after=stale['client_reply']['stanje_izvora'],
            draft_r3_sha256=sha(stale['tekst']), source_text_sha256=sha(text2))

        before_revision, before_text = revision(ma), source(first['id'])['tekst_sadrzaj']
        rollback, _ = connect('source-explicit-rollback')
        aborted_text = before_text + '\nSYNTHETIC R5 rolled back, never a committed source.'
        source_update(rollback, first['id'], aborted_text)
        inside_revision = rollback.execute('SELECT n06_source_revision FROM public.predmeti WHERE id=%s', (ma,)).fetchone()[0]
        inside_text = rollback.execute('SELECT tekst_sadrzaj FROM public.predmet_dokumenti WHERE id=%s', (first['id'],)).fetchone()[0]
        case.assertEqual((inside_revision, inside_text), (before_revision + 1, aborted_text))
        rollback.rollback(); close(rollback)
        proof['checkpoints']['source_rollback'] = {'before_revision': before_revision,
            'inside_uncommitted_revision': inside_revision, 'after_revision': revision(ma),
            'before_text_sha256': sha(before_text), 'after_text_sha256': sha(source(first['id'])['tekst_sadrzaj']),
            'rolled_back': True}
        case.assertEqual((revision(ma), source(first['id'])['tekst_sadrzaj']), (before_revision, before_text))

        before_ma, before_mc = revision(ma), revision(mc)
        other_text = source(other['id'])['tekst_sadrzaj'] + '\nSYNTHETIC R5 unrelated committed source.'
        unrelated, _ = connect('unrelated-source')
        source_update(unrelated, other['id'], other_text)
        unrelated.commit(); close(unrelated)
        proof['checkpoints']['unrelated_source'] = {'main_revision_before': before_ma,
            'main_revision_after': revision(ma),
            'other_revision_before': before_mc, 'other_revision_after': revision(mc),
            'other_source_text_sha256': sha(source(other['id'])['tekst_sadrzaj'])}
        case.assertEqual((revision(ma), revision(mc)), (before_ma, before_mc + 1))
        case.assertEqual(source(other['id'])['tekst_sadrzaj'], other_text)

        # Old actor A loses the source owner capability. This does not assert or
        # change any role/RLS policy; it exercises existing RPC and HTTP checks.
        before_rows = staging_ids()
        items = acceptance.projection(case.a['id'], task2['staging_id'])
        case.assertTrue(items)
        item_ids = {row['id'] for row in items}
        before_owner_revision = revision(ma)
        sdk.table('predmeti').update({'user_id': case.b['id']}).eq('id', ma).execute()
        try:
            denied = rpc(raw2, expected2)
            proof['checkpoints']['owner_transfer'] = {'old_actor_outcome': denied['outcome'],
                'source_revision_before': before_owner_revision, 'source_revision_transferred': revision(ma),
                'staging_ids_before': sorted(before_rows), 'staging_ids_after': sorted(staging_ids())}
            case.assertEqual(denied, {'outcome': 'not_authorized', 'staging_id': None})
            case.assertEqual(staging_ids(), before_rows)
            workspace = case.app('GET', '/api/predmeti/' + ma)
            case.assertIn(workspace.status_code, (403, 404))
            for item_id in item_ids:
                case.assertIn(case.app('GET', '/api/beni/items/' + item_id).status_code, (403, 404))
            personal = acceptance.ok(case.app('GET', '/api/beni?history=true'), (200,)).json()
            case.assertTrue(item_ids.isdisjoint({row['id'] for row in personal['items']}))
            case.assertFalse(any(row['predmet_id'] == ma for row in personal['items']))
            proof['checkpoints']['owner_transfer'].update(old_actor_workspace_status=workspace.status_code,
                beni_item_ids_denied=sorted(item_ids), new_staging_rows=0)
        finally:
            sdk.table('predmeti').update({'user_id': case.a['id']}).eq('id', ma).execute()
        case.assertEqual(revision(ma), before_owner_revision + 2)
        proof['checkpoints']['owner_transfer']['restored_revision'] = revision(ma)

        # Separate source rows must each commit their material change and each
        # increment the common case counter, after a proven shared-parent wait.
        before_revision = revision(ma)
        texts = [source(did)['tekst_sadrzaj'] + '\nSYNTHETIC R5 serialized source ' + str(i) + '.'
                 for i, did in enumerate((first['id'], second['id']), 1)]
        coordinator, coordinator_pid = connect('two-source-parent-barrier')
        coordinator.execute('SELECT id FROM public.predmeti WHERE id=%s FOR UPDATE', (ma,)).fetchone()
        one = start_update('serialized-source-one', first['id'], texts[0])
        one['go'].set()
        blocked(one, [coordinator_pid], 'two_sources_first_wait')
        two = start_update('serialized-source-two', second['id'], texts[1])
        two['go'].set()
        # PostgreSQL may queue the second tuple updater behind the first one;
        # its direct blocker is then the first worker, whose parent wait above
        # has already been observed. Both legitimate wait graphs are explicit.
        blocked(two, [coordinator_pid, one['pid']], 'two_sources_second_wait')
        coordinator.commit(); close(coordinator)
        finish(one); finish(two)
        proof['checkpoints']['two_source_serialization'] = {'before_revision': before_revision,
            'after_revision': revision(ma), 'source_pids': [one['pid'], two['pid']],
            'source_text_sha256': [sha(source(did)['tekst_sadrzaj']) for did in (first['id'], second['id'])],
            'committed_updates': 2}
        case.assertEqual(revision(ma), before_revision + 2)
        case.assertEqual([source(did)['tekst_sadrzaj'] for did in (first['id'], second['id'])], texts)

        before_revision, before_text = revision(ma), source(first['id'])['tekst_sadrzaj']
        holder, holder_pid = connect('lock-timeout-parent-holder')
        holder.execute('SELECT id FROM public.predmeti WHERE id=%s FOR UPDATE', (ma,)).fetchone()
        timed, timed_pid = connect('source-lock-timeout', lock_timeout='800ms')
        sqlstate = None
        try:
            source_update(timed, first['id'], before_text + '\nSYNTHETIC R5 must time out and roll back.')
        except Exception as exc:
            sqlstate = getattr(exc, 'sqlstate', None)
        finally:
            timed.rollback(); close(timed)
            holder.rollback(); close(holder)
        proof['checkpoints']['lock_timeout_abort'] = {'holder_pid': holder_pid, 'source_pid': timed_pid,
            'lock_timeout': '800ms', 'statement_timeout': '20s', 'sqlstate': sqlstate,
            'before_revision': before_revision, 'after_revision': revision(ma),
            'before_after_text_sha256': sha(before_text), 'retry_count': 0}
        case.assertEqual(sqlstate, '55P03')
        case.assertEqual((revision(ma), source(first['id'])['tekst_sadrzaj']), (before_revision, before_text))

        # A distinct positive control ensures the timeout did not merely hide a
        # generally broken update path. This is a new explicit command, no retry.
        control_text = before_text + '\nSYNTHETIC R5 independent no-lock positive control.'
        control, _ = connect('no-lock-positive-control')
        source_update(control, first['id'], control_text)
        control.commit(); close(control)
        proof['checkpoints']['no_lock_positive_control'] = {'before_revision': before_revision,
            'after_revision': revision(ma), 'committed': True, 'sqlstate': None,
            'source_text_sha256': sha(source(first['id'])['tekst_sadrzaj'])}
        case.assertEqual((revision(ma), source(first['id'])['tekst_sadrzaj']), (before_revision + 1, control_text))

        for original in (draft1, draft2):
            final = app_detail(original['id'])
            case.assertEqual((final['tekst'], final['rev'], final['revisions']),
                             (original['tekst'], 3, original['revisions']))
        final_rows = [raw_draft(sid) for sid in (draft1['id'], draft2['id'], published_id)]
        for row in final_rows:
            case.assertEqual(row['status'], 'pending')
            case.assertIsNot(row.get('is_lawyer_approved'), True)
            case.assertIsNone(row.get('approved_by'))
            case.assertIsNone(row.get('approved_at'))
            case.assertIsNot(row.get('pinecone_indexed'), True)
        effects = acceptance.boundary()[effects_from:]
        case.assertFalse(any(row.get('kind') in ('APPROVAL_AUDIT_CALL', 'MODEL_DOUBLE', 'VECTOR_DOUBLE') for row in effects))
        case.assertFalse(any(row.get('rpc') == 'n06_approve_client_reply_if_current' for row in effects))
        case.assertEqual(staging_ids(), before_rows, 'Source controls unexpectedly created a business/staging job')
        case.assertEqual(revision(mc), before_mc + 1)
        proof['checkpoints']['preserved_app_results'] = {'draft_ids': [draft1['id'], draft2['id']],
            'r3_text_sha256': [sha(draft1['tekst']), sha(draft2['tekst'])],
            'pending_publication_id': published_id, 'all_pending_unapproved_unindexed': True,
            'new_model_vector_approval_effects_after_preparations': 0}
    finally:
        # Cancel only our exact handles if a failed assertion left a controlled
        # barrier held. Threads then unwind through their own rollback/close.
        for db in owned:
            if not db.closed:
                try:
                    db.cancel()
                except Exception:
                    pass
        for state in workers:
            state['go'].set()
        # Release coordinator/publication locks before waiting on source workers.
        worker_pids = {state.get('pid') for state in workers}
        for db in owned:
            if not db.closed and connection_pids.get(id(db)) not in worker_pids:
                close(db)
        for state in workers:
            state['thread'].join(25)
        alive = [state['label'] for state in workers if state['thread'].is_alive()]
        for db in owned:
            if not db.closed:
                close(db)
        proof['cleanup'] = {'all_owned_connections_closed': all(db.closed for db in owned),
                            'live_worker_threads': alive, 'connection_count': len(owned)}
        case.assertEqual(alive, [], 'Owned source transaction worker did not stop')
        case.assertTrue(proof['cleanup']['all_owned_connections_closed'])
