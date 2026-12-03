"""S17 native Beni target qualification; synthetic data, real Auth/PG/REST/Storage.

Run only from the owned r13_ci_lab one-shot driver container. No auth/database
overrides, manually signed user tokens, projection-card seed or production use.
The app entrypoint supplies only the declared external model/vector doubles.
"""
from pathlib import Path
import asyncio
import concurrent.futures
import copy
import hashlib
import io
import json
import os
import re
import threading
import time
import unittest
import uuid
import zipfile
import xml.etree.ElementTree as ET

from docx import Document
from supabase import create_client
from scripts.r13_ci_lab import acceptance as base
from shared.beni_repository import SupabaseRepository, Conflict

APP, GATEWAY, CONTROL = base.APP, base.GATEWAY, base.CONTROL
req, rest, login, boundary = base.req, base.rest, base.login, base.boundary
TRACE, PROOF = base.TRACE, {}


def ok(response, codes=(200, 201, 204)):
    if response.status_code in codes: return response
    # Diagnose the failing boundary, without printing a URL query, credentials,
    # raw response, document content or unstructured server exception detail.
    request = response.request
    reason = f'Unexpected HTTP status {response.status_code}: {request.method} {request.url.path}'
    try:
        body = response.json()
        detail = body.get('detail', body) if isinstance(body, dict) else None
        code = detail.get('code') if isinstance(detail, dict) else None
        if isinstance(code, str) and re.fullmatch('[A-Z0-9_]{1,60}', code): reason += ' code=' + code
    except (ValueError, AttributeError): pass
    raise AssertionError(reason)


def service_request(service, action):
    request = {'service': service, 'action': action}
    response = CONTROL / 'service-response.json'
    response.unlink(missing_ok=True)
    (CONTROL / 'service-request.json').write_text(json.dumps(request))
    base.wait_file('service-response.json', 90)
    value = json.loads(response.read_text())
    assert value.get('ok') is True and value.get('request') == request, 'Owned control acknowledgement mismatch'
    assert value.get('lab_only') is True, 'Control is not explicitly lab scoped'
    return value


def synthetic_docx():
    document = Document()
    document.add_paragraph('Organ: SYNTHETIC BENI SOURCE.')
    document.add_paragraph('Synthetic fixture only; no service date, legal basis or real client facts.')
    stream = io.BytesIO(); document.save(stream)
    frozen = io.BytesIO()
    with zipfile.ZipFile(stream) as original, zipfile.ZipFile(frozen, 'w', zipfile.ZIP_DEFLATED) as target:
        for name in sorted(original.namelist()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)); info.compress_type = zipfile.ZIP_DEFLATED
            target.writestr(info, original.read(name))
    return frozen.getvalue()


def model_count():
    return len([row for row in boundary() if row.get('kind') == 'MODEL_DOUBLE'])


def native():
    return create_client(GATEWAY, base.ADMIN)


def projection(uid, task=None):
    query = 'beni_projection?user_id=eq.' + uid + '&record_type=eq.item&order=id'
    if task: query += '&task_id=eq.' + task
    return ok(rest('GET', query, admin=True)).json()


def snapshot(uid):
    return [{key: row[key] for key in ('id', 'task_id', 'predmet_id', 'version', 'read_version', 'payload')}
            for row in projection(uid)]


def pg():
    import psycopg
    # LAB_SETUP catalog/control identity, never the application repository role.
    assert os.environ.get('R13_CI_LAB') == '1' and os.environ['SUPABASE_URL'] == GATEWAY
    return psycopg.connect(host='db', dbname='postgres', user='postgres',
                           password=os.environ['R13_LAB_DB_PASSWORD'], connect_timeout=10)


class Acceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if getattr(cls, 'initialized', False): return
        assert os.environ.get('R13_CI_LAB') == '1' and os.environ.get('VINDEX_BENI_ENABLED') == '1'
        # Reuse bounded actual GoTrue admin-create/password-login setup. It seeds
        # only users/profiles/offices/matters, never tasks or Beni projections.
        base.Acceptance.setUpClass.__func__(cls)
        cls.tasks = {}; cls.results = {}; cls.documents = []; cls.initialized = True

    def setUp(self):
        self.ta = login(self.a)['access_token']; self.tb = login(self.b)['access_token']

    def app(self, method, path, **kwargs):
        return req(method, APP + path, token=kwargs.pop('token', self.ta), **kwargs)

    def task(self, purpose='odgovor_klijentu', matter=None):
        value = ok(self.app('POST', '/api/agents/run', json={
            'agent': 'drafting', 'task': 'SYNTHETIC: pregled izvora i konkretna pitanja; bez slanja i pravnog odobrenja.',
            'namena': purpose, 'predmet_id': matter or self.a['cases'][0], 'sacuvaj_pripremu': True}), (200,)).json()
        self.assertEqual(value['preparation']['state'], 'WAITING_INPUT')
        return value

    def parent(self, sid):
        return ok(self.app('GET', '/api/staging/' + sid), (200,)).json()['preparation']

    def wait_parent(self, sid):
        end = time.monotonic() + 50
        while True:
            value = self.parent(sid)
            if value['state'] != 'PROCESSING': return value
            if time.monotonic() > end: raise TimeoutError('Saved native task did not settle')
            time.sleep(.2)

    def answer(self, sid, values):
        previous = self.parent(sid)
        value = ok(self.app('POST', '/api/agents/run', json={
            'task': '', 'nastavak_id': sid, 'nastavak_rev': previous['rev'], 'dopuna': values}), (200,)).json()
        return self.wait_parent(value['staging_id'])

    def upload(self, matter=None):
        matter = matter or self.a['cases'][0]
        before = {row['id'] for row in ok(rest('GET', 'predmet_dokumenti?predmet_id=eq.' + matter, admin=True)).json()}
        raw = synthetic_docx()
        ok(self.app('POST', '/api/predmeti/' + matter + '/upload', files={
            'file': ('synthetic-beni.docx', raw, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')}), (200,))
        after = ok(rest('GET', 'predmet_dokumenti?predmet_id=eq.' + matter, admin=True)).json()
        created = [row for row in after if row['id'] not in before]
        self.assertEqual(len(created), 1); row = created[0]
        self.assertEqual(row['user_id'], self.a['id'])
        self.assertIn('SYNTHETIC BENI SOURCE.', row['tekst_sadrzaj'])
        downloaded = ok(self.app('GET', '/api/predmeti/' + matter + '/dokumenti/' + row['id'] + '/download'), (200,))
        self.assertEqual(hashlib.sha256(downloaded.content).digest(), hashlib.sha256(raw).digest())
        self.documents.append(row)
        return row

    def test_01_actual_tasks_project_without_beni_get(self):
        empty = ok(self.app('GET', '/api/beni'), (200,)).json()
        self.assertEqual((empty['items'], empty['count'], empty['coverage']), ([], 0, 'COMPLETE_SUPPORTED_SCOPE'))
        before = model_count()
        for family in ('odgovor_klijentu', 'pregled_nalaza', 'pregled_sudskog_poziva'):
            made = self.task(family); self.tasks[family] = made['staging_id']
            rows = projection(self.a['id'], made['staging_id'])  # independent REST, not list GET/projector
            self.assertEqual(len(rows), 1)
            self.assertEqual((rows[0]['payload']['kind'], rows[0]['payload']['state']), ('clarification', 'WAITING_INPUT'))
            self.assertEqual(rows[0]['payload']['source']['task_id'], made['staging_id'])
        self.assertEqual(len(projection(self.a['id'])), 3); self.assertEqual(model_count(), before)
        first, second = self.upload(), self.upload()
        self.assertNotEqual(first['id'], second['id']); self.assertNotEqual(first['storage_path'], second['storage_path'])
        self.assertEqual(first['content_sha256'], second['content_sha256'])
        PROOF['backend_event_before_beni_get'] = {'task_ids': dict(self.tasks), 'item_ids': [r['id'] for r in projection(self.a['id'])], 'model_calls': 0}

    def test_02_confirmed_rule_and_real_manual_intake(self):
        path = '/api/kancelarija/priprema'
        bank = ok(self.app('GET', path), (200,)).json()
        bank = ok(self.app('POST', path, json={'expected_revision': bank['revision'], 'instruction': {
            'purpose': 'odgovor_klijentu', 'task': 'SYNTHETIC: pripremi neutralan odgovor i pitanja.',
            'matter_ids': [self.a['cases'][0]], 'triggers': ['manual']}}), (200,)).json()
        rule = bank['items'][-1]; self.assertEqual(rule['state'], 'DRAFT')
        bank = ok(self.app('POST', path + '/' + rule['id'] + '/potvrdi', json={
            'expected_revision': bank['revision'], 'version': rule['version'], 'sha256': rule['sha256']}), (200,)).json()
        self.assertEqual(bank['items'][-1]['state'], 'ACTIVE')
        made = ok(self.app('POST', '/api/smart-intake/documents', files=[('files', (
            'synthetic-beni-intake.docx', synthetic_docx(), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'))]), (202,)).json()
        jid = made['rezultati'][0]['job_id']; end = time.monotonic() + 50
        while True:
            state = ok(self.app('GET', '/api/smart-intake/jobs/' + jid), (200,)).json()['job']['status']
            if state in ('completed', 'awaiting_review', 'failed'): break
            if time.monotonic() > end: raise TimeoutError('Native intake worker did not settle')
            time.sleep(.2)
        self.assertIn(state, ('completed', 'awaiting_review'))
        if state == 'awaiting_review': ok(self.app('POST', '/api/smart-intake/jobs/' + jid + '/review/resolve'), (200,))
        finalized = ok(self.app('POST', '/api/smart-intake/jobs/' + jid + '/finalize', json={
            'predmet_id': self.a['cases'][0], 'use_preparation_rules': True}), (200,)).json()
        prepared = finalized['preparation']; sid = prepared['staging_id']
        self.assertEqual(prepared['preparation']['state'], 'WAITING_INPUT')
        self.assertEqual(prepared['preparation']['preparation_rule']['id'], rule['id'])
        rows = projection(self.a['id'], sid); self.assertEqual(len(rows), 1)
        self.tasks['rule_question'] = sid
        PROOF['s15_rule'] = {'rule_id': rule['id'], 'rule_version': rule['version'], 'job_id': jid, 'task_id': sid, 'item_id': rows[0]['id']}

    def test_03_native_ce_k_supplements_revisions_and_docx(self):
        source = self.documents[-1]['id']
        for family, values in (
            ('odgovor_klijentu', {'poruka_klijenta': 'SYNTHETIC: molim neutralan pregled dokumentacije i pitanja.'}),
            ('pregled_nalaza', {'nalaz_id': source}),
            ('pregled_sudskog_poziva', {'sudski_dokument_id': source})):
            sid = self.tasks[family]; state = self.answer(sid, values)
            if family == 'pregled_sudskog_poziva':
                self.assertEqual(state['state'], 'WAITING_INPUT')
                state = self.answer(sid, {'dostava_nepoznata': True})
            self.assertEqual(state['state'], 'READY_FOR_REVIEW', 'Native supported workpack did not save a draft')
            row = ok(self.app('GET', '/api/staging/' + state['result_id']), (200,)).json()
            self.assertEqual(row['predmet_id'], self.a['cases'][0]); self.assertEqual(row['status'], 'pending')
            texts = [row['tekst']]
            for suffix in ('\nS17 ADVOKAT: prva izmena; tačno.', '\nS17 ADVOKAT: druga izmena — pitanje?'):
                text = row['tekst'] + suffix
                ok(self.app('PATCH', '/api/staging/' + row['id'] + '/tekst', json={'tekst': text, 'rev': row['rev'], 'sha256': row['sha256']}), (200,))
                row = ok(self.app('GET', '/api/staging/' + row['id']), (200,)).json(); self.assertEqual(row['tekst'], text); texts.append(text)
            self.assertEqual(row['rev'], 3); self.assertEqual([r['tekst'] for r in row['revisions']], texts)
            downloaded = ok(self.app('POST', '/api/staging/' + row['id'] + '/docx', json={'rev': 3}), (200,))
            with zipfile.ZipFile(io.BytesIO(downloaded.content)) as archive:
                self.assertIsNone(archive.testzip()); xml = archive.read('word/document.xml')
            ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
            paragraphs = [''.join(t.text or '' for t in p.findall('.//w:t', ns)) for p in ET.fromstring(xml).findall('./w:body/w:p', ns)]
            self.assertEqual(paragraphs[-len(texts[-1].split('\n')):], texts[-1].split('\n'))
            if family == 'pregled_nalaza': self.assertEqual(row['expert_review']['structured']['primedbe'], [])
            if family == 'pregled_sudskog_poziva':
                self.assertIsNone(row['court_notice']['rok']['krajnji_datum'])
                self.assertIsNone(row['court_notice']['dostava']['izvor'])
            self.results[family] = row
            rows = projection(self.a['id'], sid)
            self.assertTrue(any(r['payload']['kind'] == 'clarification' and not r['payload']['active'] for r in rows))
            self.assertTrue(any(r['payload']['kind'] == 'review' and r['payload']['state'] == 'READY_FOR_REVIEW' and r['payload']['source']['result_revision'] == 3 for r in rows))
            (CONTROL / ('s17-' + family + '.docx')).write_bytes(downloaded.content)
            PROOF.setdefault('exports', []).append({'family': family, 'task_id': sid, 'result_id': row['id'], 'revision': 3,
                'docx_sha256': hashlib.sha256(downloaded.content).hexdigest(), 'xml_sha256': hashlib.sha256(xml).hexdigest(),
                'expected_text_sha256': hashlib.sha256(texts[-1].encode()).hexdigest(), 'exact_full_text_and_both_edits': True})

    def test_04_personal_api_read_and_native_cross_denial(self):
        data = ok(self.app('GET', '/api/beni'), (200,)).json()
        self.assertEqual(data['count'], len(data['items'])); self.assertEqual(data['coverage'], 'COMPLETE_SUPPORTED_SCOPE')
        item = next(r for r in data['items'] if r['task_id'] == self.tasks['rule_question'])
        self.question = item
        type(self).question = item
        self.assertEqual(ok(self.app('GET', '/api/beni/items/' + item['id']), (200,)).json()['id'], item['id'])
        action = ok(self.app('GET', '/api/beni/items/' + item['id'] + '/action'), (200,)).json()
        self.assertEqual(action['target_id'], item['task_id']); self.assertIn(item['predmet_id'], action['route'])
        source = ok(self.app('GET', '/api/beni/items/' + item['id'] + '/action?kind=source'), (200,)).json()
        self.assertIn(source['document_id'], item['source']['currently_available_document_ids'])
        read = ok(self.app('POST', '/api/beni/items/' + item['id'] + '/read', json={'version': item['version']}), (200,)).json()
        self.assertFalse(read['resolved'])
        after = ok(self.app('GET', '/api/beni/items/' + item['id']), (200,)).json()
        self.assertTrue(after['active']); self.assertEqual(after['read_version'], item['version'])
        history = ok(self.app('GET', '/api/beni?history=true'), (200,)).json()
        self.assertTrue(any(r['state'] == 'RESOLVED' for r in history['items']))
        before = snapshot(self.a['id'])
        for path in ('/api/beni/items/' + item['id'], '/api/beni/items/' + item['id'] + '/action'):
            response = self.app('GET', path, token=self.tb); self.assertIn(response.status_code, (403, 404)); self.assertNotIn(item['predmet_naziv'], response.text)
        self.assertIn(self.app('POST', '/api/beni/items/' + item['id'] + '/read', token=self.tb, json={'version': item['version']}).status_code, (403, 404))
        foreign = ok(self.app('GET', '/api/beni?history=true', token=self.tb), (200,)).json()
        self.assertEqual((foreign['items'], foreign['count'], foreign['unread_count']), ([], 0, 0))
        self.assertEqual(snapshot(self.a['id']), before)

    def test_05_revoke_same_jwt_and_source_change_preserves_r3(self):
        item = self.question; matter = self.a['cases'][0]
        ok(rest('PATCH', 'predmeti?id=eq.' + matter, admin=True, json={'user_id': self.b['id']}))
        try:
            for suffix in ('', '/action'):
                self.assertIn(self.app('GET', '/api/beni/items/' + item['id'] + suffix).status_code, (403, 404))
            self.assertIn(self.app('POST', '/api/beni/items/' + item['id'] + '/read', json={'version': item['version']}).status_code, (403, 404))
            hidden = ok(self.app('GET', '/api/beni?history=true'), (200,)).json()
            self.assertEqual((hidden['items'], hidden['count'], hidden['unread_count']), ([], 0, 0))
            self.assertNotIn(matter, json.dumps(hidden))
        finally: ok(rest('PATCH', 'predmeti?id=eq.' + matter, admin=True, json={'user_id': self.a['id']}))
        before_upload = model_count(); self.upload()
        # Upload retains its existing classification/model steps. The derived
        # reconciliation boundary must not rerun those or create business jobs.
        before = model_count()
        tasks_before = ok(rest('GET', 'staging_memory?user_id=eq.' + self.a['id'] + '&tip=eq.priprema_zadatka&select=id', admin=True)).json()
        reconciled = ok(self.app('POST', '/api/beni/reconcile'), (200,)).json()
        self.assertEqual((reconciled['status'], reconciled['business_jobs_started']), ('SYNCHRONIZED', 0))
        self.assertEqual(model_count(), before)
        tasks_after = ok(rest('GET', 'staging_memory?user_id=eq.' + self.a['id'] + '&tip=eq.priprema_zadatka&select=id', admin=True)).json()
        self.assertEqual({r['id'] for r in tasks_after}, {r['id'] for r in tasks_before})
        PROOF['source_change_effects'] = {'existing_upload_model_double_calls': before-before_upload,
            'reconciliation_model_calls': 0, 'new_business_jobs': 0}
        stale = ok(self.app('GET', '/api/beni'), (200,)).json()
        for family, row in self.results.items():
            current = ok(self.app('GET', '/api/staging/' + row['id']), (200,)).json()
            self.assertEqual(current['tekst'], row['tekst']); self.assertEqual(current['revisions'], row['revisions'])
            self.assertTrue(any(i['task_id'] == self.tasks[family] and i['state'] == 'STALE' for i in stale['items']))
            self.assertEqual(self.app('PATCH', '/api/staging/' + row['id'] + '/tekst', json={'tekst': 'SYNTHETIC stale overwrite', 'rev': 3, 'sha256': row['sha256']}).status_code, 409)
        self.assertEqual(self.app('POST', '/api/beni/items/' + self.question['id'] + '/read', json={'version': max(1, self.question['version'] - 1)}).status_code, 409)

    def test_06_current_store_failure_is_not_empty_success(self):
        service_request('rest', 'stop')
        try:
            response = self.app('GET', '/api/beni'); self.assertEqual(response.status_code, 503)
            self.assertNotIn('COMPLETE_SUPPORTED_SCOPE', response.text)
        finally: service_request('rest', 'start')
        self.assertGreater(ok(self.app('GET', '/api/beni'), (200,)).json()['count'], 0)

    def test_07_real_schema_service_crud_constraints_and_user_denial(self):
        from postgrest.exceptions import APIError
        sdk = native(); repo = SupabaseRepository(sdk); existing = projection(self.a['id'])[0]
        self.assertEqual(repo.get(self.a['id'], existing['id']), existing)
        duplicate = {**existing, 'id': str(uuid.uuid4())}
        self.assertFalse(repo.insert(duplicate))  # different PK, identical semantic decision
        for changes, code in (({'task_id': str(uuid.uuid4())}, '23503'), ({'payload': {'kind': 'unapproved_kind'}}, '23514')):
            bad = {**duplicate, **changes}
            with self.assertRaises(APIError) as caught: repo.insert(bad)
            self.assertEqual(caught.exception.code, code)
        for token in (self.ta, self.tb, None):
            for method, path, kwargs in (
                ('GET', 'beni_projection?select=id', {}),
                ('POST', 'beni_projection', {'json': duplicate}),
                ('PATCH', 'beni_projection?id=eq.' + existing['id'], {'json': {'read_version': existing['version']}}),
                ('DELETE', 'beni_projection?id=eq.' + existing['id'], {})):
                self.assertIn(rest(method, path, token=token, **kwargs).status_code, (401, 403))
        with pg() as connection:
            privileges = connection.execute("SELECT privilege_type FROM information_schema.role_table_grants WHERE table_schema='public' AND table_name='beni_projection' AND grantee='service_role'").fetchall()
            self.assertEqual({p[0] for p in privileges}, {'SELECT', 'INSERT', 'UPDATE', 'DELETE'})
            self.assertEqual(connection.execute("SELECT relrowsecurity FROM pg_class WHERE oid='public.beni_projection'::regclass").fetchone(), (True,))
        PROOF['schema'] = {'service_role_privileges': ['SELECT', 'INSERT', 'UPDATE', 'DELETE'], 'rls_enabled': True,
            'semantic_duplicate_denied': True, 'foreign_key_and_kind_denied': True, 'catalog_probe_identity': 'LAB_SETUP_POSTGRES'}

    def test_08_native_cas_and_mark_read_barriers(self):
        repo = SupabaseRepository(native()); item = repo.get(self.a['id'], self.question['id']); barrier = threading.Barrier(2, timeout=15)
        def compete():
            own = SupabaseRepository(native()); barrier.wait(); return own.cas(self.a['id'], item['id'], item['version'], item['payload'])
        with concurrent.futures.ThreadPoolExecutor(2) as pool: outcomes = list(pool.map(lambda _: compete(), range(2)))
        self.assertEqual(sorted(outcomes), [False, True]); current = repo.get(self.a['id'], item['id'])
        self.assertEqual(current['version'], item['version'] + 1)
        entered, release = threading.Event(), threading.Event()
        class ReadBarrier(SupabaseRepository):
            def get(inner, uid, key):
                value = super().get(uid, key); entered.set()
                if not release.wait(15): raise TimeoutError('Native read/CAS barrier not released')
                return value
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            future = pool.submit(ReadBarrier(native()).mark_read, self.a['id'], current['id'], current['version'])
            try:
                self.assertTrue(entered.wait(15)); self.assertTrue(repo.cas(self.a['id'], current['id'], current['version'], current['payload']))
            finally: release.set()
            with self.assertRaises(Conflict): future.result(timeout=20)
        after = repo.get(self.a['id'], item['id']); self.assertEqual(after['read_version'], current['read_version'])
        read = repo.mark_read(self.a['id'], after['id'], after['version'])
        self.assertEqual(read['read_version'], read['version'])
        self.assertTrue(repo.cas(self.a['id'], read['id'], read['version'], read['payload']))
        final = repo.get(self.a['id'], read['id']); self.assertEqual(final['read_version'], read['version'])
        PROOF['native_concurrency'] = {'two_cas': outcomes, 'read_after_cas': '409_CONFLICT', 'read_before_cas_preserved': True}

    def test_09_persistent_event_replay_and_conflicting_identity(self):
        from shared import beni
        from shared.beni_contract import Change, receipt_id
        # Real app function on real service SDK; this hint contains no ready card.
        sdk = native(); sid = self.tasks['rule_question']; parent = self.parent(sid)
        event = Change(event_id='S17-native-replay-' + sid, user_id=self.a['id'], matter_id=self.a['cases'][0], task_id=sid,
                       source_revision=parent['rev'], kind='TASK_CHANGED')
        before = model_count(); first = asyncio.run(beni.apply_change(sdk, event))
        self.assertEqual(first['status'], 'SYNCHRONIZED'); once = snapshot(self.a['id'])
        self.assertEqual(asyncio.run(beni.apply_change(sdk, event))['status'], 'SYNCHRONIZED')
        self.assertEqual(snapshot(self.a['id']), once)
        conflict = event.model_copy(update={'source_revision': event.source_revision + 1})
        self.assertEqual(asyncio.run(beni.apply_change(sdk, conflict))['status'], 'EVENT_CONFLICT')
        self.assertIsNotNone(SupabaseRepository(sdk).get(self.a['id'], receipt_id(event)))
        self.assertEqual(snapshot(self.a['id']), once); self.assertEqual(model_count(), before)
        disposable = event.model_copy(update={'event_id': event.event_id + ':delete-probe'})
        self.assertEqual(asyncio.run(beni.apply_change(sdk, disposable))['status'], 'SYNCHRONIZED')
        disposable_id = receipt_id(disposable)
        removed = sdk.table('beni_projection').delete(count='exact', returning='representation').eq('id', disposable_id).eq('user_id', self.a['id']).execute()
        self.assertEqual(removed.count, 1); self.assertEqual([row['id'] for row in removed.data], [disposable_id])
        self.assertIsNone(SupabaseRepository(sdk).get(self.a['id'], disposable_id))
        self.assertIsNotNone(SupabaseRepository(sdk).get(self.a['id'], receipt_id(event)))
        PROOF['events'] = {'event_id': event.event_id, 'receipt_id': receipt_id(event), 'replay_unchanged': True, 'conflict': 'EVENT_CONFLICT',
            'service_delete_acknowledged_on_separate_app_created_receipt': True}

    def test_10_restart_reads_disk_before_any_replay(self):
        before = snapshot(self.a['id']); self.assertGreaterEqual(len(before), 2)
        self.assertTrue(any(row['read_version'] > 0 for row in before)); calls = model_count()
        database = service_request('db', 'restart'); application = service_request('app', 'restart')
        for result in (database, application):
            self.assertNotEqual((result['before']['host_pid'], result['before']['started_at']), (result['after']['host_pid'], result['after']['started_at']))
        after = snapshot(self.a['id'])  # independent REST before Beni GET/reconcile
        self.assertEqual(after, before); self.assertEqual(model_count(), calls)
        PROOF['restart'] = {'database': database, 'application': application, 'read_before_replay': True,
            'projection_before': before, 'projection_after': after, 'scope': 'owned native lab only; no HA/power-loss claim'}

    def test_11_projection_insert_failure_preserves_primary_and_reconciles(self):
        before_tasks = ok(rest('GET', 'staging_memory?user_id=eq.' + self.a['id'] + '&tip=eq.priprema_zadatka&select=id', admin=True)).json()
        calls = model_count(); service_request('projection', 'fault-on')
        try:
            made = self.task(matter=self.a['cases'][0]); sid = made['staging_id']
            self.assertEqual(self.parent(sid)['state'], 'WAITING_INPUT')
            self.assertEqual(projection(self.a['id'], sid), [])
        finally: service_request('projection', 'fault-off')
        limited = ok(self.app('GET', '/api/beni'), (200,)).json(); self.assertEqual(limited['coverage'], 'REFRESH_REQUIRED')
        reads = {r['id']: r['read_version'] for r in projection(self.a['id'])}
        fixed = ok(self.app('POST', '/api/beni/reconcile'), (200,)).json()
        self.assertEqual((fixed['status'], fixed['business_jobs_started']), ('SYNCHRONIZED', 0))
        self.assertEqual(len(projection(self.a['id'], sid)), 1)
        after_tasks = ok(rest('GET', 'staging_memory?user_id=eq.' + self.a['id'] + '&tip=eq.priprema_zadatka&select=id', admin=True)).json()
        self.assertEqual(len(after_tasks), len(before_tasks) + 1); self.assertEqual(model_count(), calls)
        self.assertTrue(all(r['read_version'] == reads[r['id']] for r in projection(self.a['id']) if r['id'] in reads))
        type(self).recovery_task = sid
        PROOF['projection_recovery'] = {'task_id': sid, 'primary_preserved': True, 'business_jobs_started': 0, 'read_state_preserved': True}

    def test_12_exact_caps_and_historical_forged_parent_containment(self):
        from shared import beni
        self.assertGreaterEqual(len(projection(self.a['id'])), 3); service_request('rest', 'cap2')
        try:
            self.assertEqual(self.app('GET', '/api/beni').status_code, 503)
            with self.assertRaises(RuntimeError): SupabaseRepository(native()).list(self.a['id'])
            with self.assertRaises(RuntimeError): asyncio.run(beni.supported_tasks(native(), self.a['id']))
            self.assertEqual(asyncio.run(beni.refresh_matter(native(), self.a['id'], self.a['cases'][0])), {'status': 'REFRESH_REQUIRED'})
        finally: service_request('rest', 'cap1000')
        complete = ok(self.app('GET', '/api/beni'), (200,)).json(); self.assertEqual(complete['coverage'], 'COMPLETE_SUPPORTED_SCOPE')
        forged_payload = {'user_id': self.b['id'], 'predmet_id': self.a['cases'][0], 'naziv_fajla': 'SYNTHETIC forged parent control',
            'tekst_sadrzaj': 'SYNTHETIC FORGED PARENT MUST NOT ENTER BENI CONTEXT.', 'storage_path': 'synthetic-forged-only', 'pinecone_namespace': 'synthetic-forged-only'}
        baseline_history = ok(self.app('GET', '/api/beni?history=true'), (200,)).json()
        attempt = rest('POST', 'predmet_dokumenti', token=self.tb, headers={'Prefer': 'return=representation'}, json=forged_payload)
        self.assertIn(attempt.status_code, (200, 201, 401, 403))
        inserted = attempt.json() if attempt.status_code in (200, 201) else []
        try:
            ids = {r['id'] for r in inserted}
            before = model_count(); result = ok(self.app('POST', '/api/beni/reconcile'), (200,)).json()
            self.assertEqual(result['business_jobs_started'], 0)
            data = ok(self.app('GET', '/api/beni?history=true'), (200,)).json()
            self.assertNotIn('FORGED PARENT', json.dumps(data)); self.assertEqual(model_count(), before)
            self.assertEqual(data['count'], baseline_history['count'])
            self.assertEqual({i['id'] for i in data['items']}, {i['id'] for i in baseline_history['items']})
            for item in data['items']:
                self.assertTrue(ids.isdisjoint(item['source']['currently_available_document_ids']))
            foreign = ok(self.app('GET', '/api/beni?history=true', token=self.tb), (200,)).json()
            self.assertEqual((foreign['items'], foreign['count']), ([], 0))
            PROOF['historical_forged_parent'] = {'direct_authenticated_insert_status': attempt.status_code,
                'legacy_13_4': 'FAIL_REMAINS_OPEN' if inserted else 'DENIED_IN_THIS_LAB_NO_HISTORICAL_REWRITE',
                'beni_source_list_count_context_contained': True}
            # The existing matter workspace is part of the panel's action
            # path. Probe while the forged row still exists, before cleanup;
            # containment of the derived list alone is insufficient.
            workspace = ok(self.app('GET', '/api/predmeti/' + self.a['cases'][0]), (200,)).json()
            workspace_ids = {r['id'] for r in workspace['dokumenti']}
            contained = ids.isdisjoint(workspace_ids)
            PROOF['historical_forged_parent']['linked_workspace_contains_foreign_row'] = not contained
            PROOF['historical_forged_parent']['workspace_probe_before_forged_row_cleanup'] = True
            self.assertTrue(contained, 'Historical 13.4 forged-parent row reaches the linked Beni matter workspace')
        finally:
            for row in inserted: ok(rest('DELETE', 'predmet_dokumenti?id=eq.' + row['id'], admin=True))
        ok(self.app('POST', '/api/beni/reconcile'), (200,))
        # Deliberate stale-source probes above leave old r3 drafts stale. Prepare
        # one genuinely current C r3 for browser/editor checks using the same
        # public workflow, never relabel the older stale result as ready.
        fresh = self.task(); state = self.answer(fresh['staging_id'], {'poruka_klijenta': 'SYNTHETIC: neutralan odgovor za browser proveru.'})
        self.assertEqual(state['state'], 'READY_FOR_REVIEW')
        ready = ok(self.app('GET', '/api/staging/' + state['result_id']), (200,)).json()
        for suffix in ('\nS17 ADVOKAT: prva izmena; tačno.', '\nS17 ADVOKAT: druga izmena — pitanje?'):
            text = ready['tekst'] + suffix
            ok(self.app('PATCH', '/api/staging/' + ready['id'] + '/tekst', json={'tekst': text, 'rev': ready['rev'], 'sha256': ready['sha256']}), (200,))
            ready = ok(self.app('GET', '/api/staging/' + ready['id']), (200,)).json()
            self.assertEqual(ready['tekst'], text)
        self.assertEqual(ready['rev'], 3)
        # The panel's existing action requires the real matter workspace too.
        # A healthy projection must never hide a broken primary case endpoint.
        matter_view = ok(self.app('GET', '/api/predmeti/' + self.a['cases'][0]), (200,)).json()
        self.assertEqual(matter_view['predmet']['id'], self.a['cases'][0])
        active = ok(self.app('GET', '/api/beni'), (200,)).json()
        self.assertTrue(any(i['task_id'] == fresh['staging_id'] and i['state'] == 'READY_FOR_REVIEW' for i in active['items']))
        question = next(i for i in active['items'] if i['task_id'] == self.recovery_task)
        # R7 browser must complete the SAME real confirmed-rule intake task,
        # rather than joining different already-prepared drafts by family name.
        connected = next(i for i in active['items'] if i['task_id'] == self.tasks['rule_question']
                         and i['kind'] == 'clarification' and i['active'])
        self.assertEqual(connected['state'], 'WAITING_INPUT')
        connected_source = connected['source']['currently_available_document_ids'][0]
        source_row = native().table('predmet_dokumenti').select('*').eq('id', connected_source).execute().data[0]
        self.assertEqual(source_row['user_id'], self.a['id'])
        self.assertEqual(source_row['predmet_id'], self.a['cases'][0])
        ingress_job = PROOF['s15_rule']['job_id']
        direct_source_link = source_row.get('source_intake_job_id') == ingress_job
        delivery_links = native().table('intake_audit_log').select('after').eq(
            'intake_job_id', ingress_job).eq('event_type', 'preparation_source_linkage').execute().data
        journal_source_link = any(isinstance(link.get('after'), dict)
            and link['after'].get('actor_id') == self.a['id']
            and link['after'].get('matter_id') == self.a['cases'][0]
            and connected_source in link['after'].get('document_ids', []) for link in delivery_links)
        # Identical delivered bytes may reuse an existing source. The actual
        # finalize journal then preserves THIS delivery; do not rewrite lineage.
        self.assertTrue(direct_source_link or journal_source_link)
        expected_original = hashlib.sha256(synthetic_docx()).hexdigest()
        original = ok(self.app('GET', '/api/predmeti/' + self.a['cases'][0] + '/dokumenti/'
                               + connected_source + '/download'), (200,))
        self.assertEqual(hashlib.sha256(original.content).hexdigest(), expected_original)
        connected_ingress = {**PROOF['s15_rule'], 'source_document_id': connected_source,
                             'source_original_sha256': expected_original,
                             'source_linkage': 'DIRECT_SOURCE_JOB' if direct_source_link else 'FINALIZE_AUDIT_LINKAGE'}
        self.assertEqual(connected_ingress['task_id'], connected['task_id'])
        self.assertEqual(connected_ingress['item_id'], connected['id'])
        # Reserve a real empty matter for the A→B response oracle. Later R4
        # source tests legitimately create work in a['cases'][1].
        empty_context = native().table('predmeti').insert({
            'user_id': self.a['id'], 'naziv': 'SYNTHETIC reserved empty browser context'}).execute().data[0]['id']
        session = login(self.a)  # private runtime only, never acceptance JSON/log
        browser = {'session': session, 'other_session': login(self.b), 'actor_id': self.a['id'], 'other_actor_id': self.b['id'],
            'other_actor_matter_id': self.b['cases'][0], 'matter_id': question['predmet_id'], 'question_task_id': question['task_id'],
            'question_item_id': question['id'], 'ready_draft_id': ready['id'], 'other_matter_id': empty_context,
            'connected_ingress': connected_ingress}
        (CONTROL / 'browser-session.json').write_text(json.dumps(browser)); (CONTROL / 'browser-session.json').chmod(0o600)


    def test_13_release_blocks_new_approval_even_with_historical_rpc(self):
        """Explicit compatibility setup, never part of release/bootstrap DDL."""
        source = Path('docs/implementation/n07/proposed_n07_atomic_source_decisions.sql').read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(),
            '23a7831f8ceb09428868afb7242af4253e156cc77a5f3c6d2a809631f1bbef00')
        legacy = source.decode('utf-8')
        approval_only = legacy[legacy.index('CREATE OR REPLACE FUNCTION public.n06_approve_client_reply_if_current('):legacy.rindex('COMMIT;')]
        signature = 'public.n06_approve_client_reply_if_current(uuid,uuid,bigint,integer,text,text,timestamptz)'
        with pg() as db:
            self.assertIsNone(db.execute('SELECT to_regprocedure(%s)', (signature,)).fetchone()[0])
            db.execute(approval_only)
            db.execute("NOTIFY pgrst, 'reload schema'")
        try:
            # Wait only for a deliberate PostgREST schema reload. The actual
            # RPC and API assertions below execute once, with no test retry.
            deadline = time.monotonic() + 15
            while True:
                catalog = ok(req('GET', GATEWAY + '/rest/v1/', admin=True,
                    headers={'Accept': 'application/openapi+json'}), (200,)).json()
                if '/rpc/n06_approve_client_reply_if_current' in catalog.get('paths', {}): break
                if time.monotonic() > deadline: raise TimeoutError('Compatibility RPC schema reload not observed')
                time.sleep(.2)
            with pg() as db:
                function = db.execute('SELECT p.proowner::regrole::text,p.prosecdef,has_function_privilege(\'service_role\',p.oid,\'EXECUTE\') '
                    'FROM pg_proc p WHERE p.oid=to_regprocedure(%s)', (signature,)).fetchone()
            self.assertEqual(function, ('postgres', False, True))
            # Real service-role/PostgREST positive control proves this is an
            # executable historical RPC, not a missing-function coincidence.
            result = native().rpc('n06_approve_client_reply_if_current', {
                'p_actor_id': self.a['id'], 'p_staging_id': str(uuid.uuid4()),
                'p_expected_source_revision': 0, 'p_expected_draft_revision': 1,
                'p_expected_sha256': '0' * 64, 'p_expected_text': 'SYNTHETIC',
                'p_approved_at': '2026-12-01T00:00:00+00:00'}).execute().data
            self.assertEqual(result[0]['outcome'], 'not_found')
            task = self.task()
            state = self.answer(task['staging_id'], {'poruka_klijenta': 'SYNTHETIC R3: neutralan nacrt za pregled.'})
            self.assertEqual(state['state'], 'READY_FOR_REVIEW')
            sid = state['result_id']
            detail = ok(self.app('GET', '/api/staging/' + sid), (200,)).json()
            self.assertIs(detail['client_reply']['approval_available'], False)
            before = ok(rest('GET', 'staging_memory?id=eq.' + sid, admin=True)).json()
            effects_before = boundary()
            denied = self.app('POST', '/api/staging/' + sid + '/approve',
                json={'rev': detail['rev'], 'sha256': detail['sha256']})
            self.assertEqual(denied.status_code, 409)
            self.assertIn('BLOCKED_BY_N07', str(denied.json()))
            after = ok(rest('GET', 'staging_memory?id=eq.' + sid, admin=True)).json()
            self.assertEqual(before, after)
            self.assertEqual(after[0]['status'], 'pending')
            self.assertFalse(after[0]['is_lawyer_approved'])
            self.assertIsNone(after[0].get('approved_by'))
            self.assertIsNone(after[0].get('approved_at'))
            effects = boundary()[len(effects_before):]
            self.assertFalse(any(row.get('kind') in ('APPROVAL_AUDIT_CALL','MODEL_DOUBLE','VECTOR_DOUBLE') for row in effects))
            self.assertFalse(any(row.get('rpc') == 'n06_approve_client_reply_if_current' for row in effects))
            export = ok(self.app('POST', '/api/staging/' + sid + '/docx',
                json={'rev': detail['rev']}), (200,))
            self.assertTrue(export.content.startswith(b'PK'))
            PROOF['R3_release_boundary'] = {'compatibility_setup': 'TEST_ONLY historical approval RPC installed after exact release package',
                'rpc_present_and_executable': True, 'api_status': denied.status_code,
                'staging_before_after_equal': True, 'new_approval_audit_calls': 0,
                'new_app_approval_rpc_calls': 0, 'new_model_vector_calls': 0,
                'pending_review_and_docx_preserved': True, 'release_bundle_installs_approval': False}
        finally:
            with pg() as db:
                db.execute('DROP FUNCTION ' + signature)
                db.execute("NOTIFY pgrst, 'reload schema'")


    def test_14_foreign_document_has_no_matter_revision_or_publication_effect(self):
        matter_a, matter_b = self.a['cases'][1], self.b['cases'][0]
        own_source = self.upload(matter_a)
        task = self.task(matter=matter_a)
        state = self.answer(task['staging_id'], {'poruka_klijenta': 'SYNTHETIC R4: pregled dozvoljenog izvora.'})
        self.assertEqual(state['state'], 'READY_FOR_REVIEW')
        sid = state['result_id']
        draft = ok(self.app('GET', '/api/staging/' + sid), (200,)).json()
        raw_draft = ok(rest('GET', 'staging_memory?id=eq.' + sid, admin=True)).json()[0]
        self.assertEqual(draft['client_reply']['stanje_izvora'], 'AKTUELNI_SNAPSHOT')
        def revisions():
            return {r['id']: r['n06_source_revision'] for r in ok(rest('GET',
                'predmeti?select=id,n06_source_revision&id=in.(' + matter_a + ',' + matter_b + ')', admin=True)).json()}
        before = revisions()
        payload = {'user_id': self.b['id'], 'predmet_id': matter_a,
            'naziv_fajla': 'SYNTHETIC R4 foreign owner', 'tekst_sadrzaj': 'SYNTHETIC R4 EXCLUDED SOURCE.',
            'storage_path': 'synthetic-r4-forged-only', 'pinecone_namespace': 'synthetic-r4-forged-only'}
        attempt = rest('POST', 'predmet_dokumenti', token=self.tb, headers={'Prefer': 'return=representation'}, json=payload)
        self.assertIn(attempt.status_code, (200, 201, 401, 403))
        inserted = attempt.json() if attempt.status_code in (200, 201) else []
        try:
            after = revisions()
            workspace = ok(self.app('GET', '/api/predmeti/' + matter_a), (200,)).json()
            source_ids = {r['id'] for r in workspace['dokumenti']}
            refreshed = ok(self.app('GET', '/api/staging/' + sid), (200,)).json()
            result = native().rpc('n06_publish_client_reply_if_current', {
                'p_actor_id': self.a['id'], 'p_predmet_id': matter_a,
                'p_expected_source_revision': before[matter_a], 'p_staging_row': raw_draft}).execute().data
            PROOF['R4_foreign_source'] = {'insert_status': attempt.status_code,
                'inserted_ids': [r['id'] for r in inserted], 'matter_a': matter_a, 'matter_b': matter_b,
                'source_revision_before': before, 'source_revision_after': after,
                'read_source_ids': sorted(source_ids), 'legitimate_source_id': own_source['id'],
                'draft_id': sid, 'draft_source_state_before': draft['client_reply']['stanje_izvora'],
                'draft_source_state_after': refreshed['client_reply']['stanje_izvora'],
                'publication_outcome': result[0]['outcome'],
                'publication_probe': 'real service RPC using exact app-produced draft/source snapshot; no Beni card seed',
                'historical_13_4': 'UNCHANGED; row-policy is not repaired by new source protocol'}
            self.assertTrue({r['id'] for r in inserted}.isdisjoint(source_ids))
            self.assertIn(own_source['id'], source_ids)
            self.assertEqual(after[matter_a], before[matter_a], 'R4 forged source changed matter A revision')
            self.assertEqual(after[matter_b], before[matter_b])
            self.assertEqual(refreshed['client_reply']['stanje_izvora'], 'AKTUELNI_SNAPSHOT')
            self.assertEqual(result[0]['outcome'], 'published')
        finally:
            for row in inserted:
                ok(rest('DELETE', 'predmet_dokumenti?id=eq.' + row['id'], admin=True))


    def test_15_owned_source_old_new_links_and_delegate_read_controls(self):
        """Native source-protocol component fixtures, not seeded Beni cards."""
        sdk = native(); ma, mb = self.a['cases'][1], self.b['cases'][0]
        mc = sdk.table('predmeti').insert({'user_id': self.a['id'], 'naziv': 'SYNTHETIC R4 second owned matter'}).execute().data[0]['id']
        ids = [ma, mb, mc]; changes = []
        def revs():
            return {r['id']: r['n06_source_revision'] for r in sdk.table('predmeti').select('id,n06_source_revision').in_('id', ids).execute().data}
        def mutation(label, table, op, value, changed=(), row_id=None):
            before = revs(); query = getattr(sdk.table(table), op)(value) if op != 'delete' else sdk.table(table).delete()
            if row_id: query = query.eq('id', row_id)
            result = query.execute(); after = revs()
            changes.append({'label': label, 'before': before, 'after': after, 'expected_changed': list(changed)})
            PROOF['R4_positive_source_controls'] = {'scope': 'real service-role source-protocol CRUD; typed synthetic reference fixtures, not model/Auth/Beni replacements',
                'matter_ids': ids, 'mutations': changes}
            for mid in ids:
                self.assertEqual(after[mid], before[mid] + (1 if mid in changed else 0), 'R4 source OLD/NEW control: ' + label)
            return result.data
        pd = mutation('valid owned case document insert', 'predmet_dokumenti', 'insert', {
            'user_id': self.a['id'], 'predmet_id': ma, 'naziv_fajla': 'SYNTHETIC R4 source control',
            'tekst_sadrzaj': 'SYNTHETIC source-protocol reference only.',
            'storage_path': 'synthetic-r4-component-only', 'pinecone_namespace': 'synthetic-r4-component-only'}, (ma,))[0]
        mutation('legitimate document move invalidates OLD and NEW owned matter', 'predmet_dokumenti', 'update', {'predmet_id': mc}, (ma, mc), pd['id'])
        mutation('move back invalidates both owned matter sides', 'predmet_dokumenti', 'update', {'predmet_id': ma}, (ma, mc), pd['id'])
        mutation('legitimate source removed by owner mismatch invalidates OLD only', 'predmet_dokumenti', 'update', {'user_id': self.b['id']}, (ma,), pd['id'])
        mutation('restored source validates NEW owner side', 'predmet_dokumenti', 'update', {'user_id': self.a['id']}, (ma,), pd['id'])
        delegation = sdk.table('predmet_delegiranja').insert({'predmet_id': ma, 'od_user_id': self.a['id'], 'na_user_id': self.b['id']}).execute().data[0]
        before_read = revs()
        delegated = ok(self.app('GET', '/api/predmeti/' + ma, token=self.tb), (200,)).json()
        self.assertIn(pd['id'], {d['id'] for d in delegated['dokumenti']})
        refused = self.app('POST', '/api/agents/run', token=self.tb, json={'agent': 'drafting', 'task': 'SYNTHETIC delegate READ is not preparation authority',
            'namena': 'odgovor_klijentu', 'predmet_id': ma, 'sacuvaj_pripremu': True})
        self.assertIn(refused.status_code, (403, 404))
        self.assertEqual(revs(), before_read)
        sdk.table('predmet_delegiranja').delete().eq('id', delegation['id']).execute()
        def job(owner, suffix):
            return mutation('unlinked job has no source effect ' + suffix, 'intake_jobs', 'insert', {
                'uploaded_by': owner, 'content_sha256': hashlib.sha256(suffix.encode()).hexdigest(),
                'storage_path': 'synthetic-r4-component-' + suffix, 'status': 'completed'})[0]['id']
        ja, jb = job(self.a['id'], 'a'), job(self.b['id'], 'b')
        def document(jid, suffix):
            return mutation('unlinked intake document ' + suffix, 'intake_documents', 'insert', {
                'intake_job_id': jid, 'document_type': 'other', 'classification_confidence': 1,
                'classification_method': 'heuristic'})[0]['id']
        da, db = document(ja, 'a'), document(jb, 'b')
        mutation('single document lineage linked', 'predmet_dokumenti', 'update', {'source_intake_job_id': ja}, (ma,), pd['id'])
        entity = mutation('authorized corrected entity enters source', 'extracted_entities', 'insert', {
            'document_id': da, 'entity_type': 'case_number', 'value': 'SYNTHETIC original', 'confidence': 1,
            'extraction_method': 'heuristic', 'reviewed': True, 'corrected_value': 'SYNTHETIC corrected'}, (ma,))[0]['id']
        mutation('authorized entity correction update', 'extracted_entities', 'update', {'corrected_value': 'SYNTHETIC corrected2'}, (ma,), entity)
        mutation('owner loss invalidates OLD valid linked job', 'intake_jobs', 'update', {'uploaded_by': self.b['id']}, (ma,), ja)
        mutation('owner restoration invalidates NEW linked job', 'intake_jobs', 'update', {'uploaded_by': self.a['id']}, (ma,), ja)
        # A second document invalidates the old unsegmented exactly-one link.
        extra = mutation('fallback one-to-two invalidates OLD unambiguous source', 'intake_documents', 'insert', {
            'intake_job_id': ja, 'document_type': 'other', 'classification_confidence': 1, 'classification_method': 'heuristic'}, (ma,))[0]['id']
        seg = mutation('unlinked segment has no independent source authority', 'intake_job_segments', 'insert', {
            'intake_job_id': ja, 'document_id': da, 'segment_index': 99, 'start_page': 1, 'end_page': 1,
            'segmentation_reason': 'synthetic_r4_control', 'status': 'completed'})[0]['id']
        mutation('explicit matching segment becomes source', 'predmet_dokumenti', 'update', {'source_intake_job_segment_id': seg}, (ma,), pd['id'])
        unrelated = mutation('other document in segmented job does not invalidate', 'extracted_entities', 'insert', {
            'document_id': extra, 'entity_type': 'case_number', 'value': 'SYNTHETIC other', 'confidence': 1,
            'extraction_method': 'heuristic', 'reviewed': True, 'corrected_value': 'SYNTHETIC other correction'})[0]['id']
        mutation('explicit segment points at foreign-job document; OLD source lost', 'intake_job_segments', 'update', {'document_id': db}, (ma,), seg)
        mutation('matching segment restored; NEW source regained', 'intake_job_segments', 'update', {'document_id': da}, (ma,), seg)
        mutation('document moves to foreign job; OLD tuple invalidated', 'intake_documents', 'update', {'intake_job_id': jb}, (ma,), da)
        mutation('document returns to authorized job; NEW tuple invalidated', 'intake_documents', 'update', {'intake_job_id': ja}, (ma,), da)
        mutation('unrelated segmented entity removed', 'extracted_entities', 'delete', None, row_id=unrelated)
        mutation('unrelated segmented document removed', 'intake_documents', 'delete', None, row_id=extra)
        mutation('switch from segment to valid one-document fallback', 'predmet_dokumenti', 'update', {'source_intake_job_segment_id': None}, (ma,), pd['id'])
        extra = mutation('second fallback document again invalidates OLD source', 'intake_documents', 'insert', {
            'intake_job_id': ja, 'document_type': 'other', 'classification_confidence': 1, 'classification_method': 'heuristic'}, (ma,))[0]['id']
        mutation('fallback two-to-one regains NEW source', 'intake_documents', 'delete', None, (ma,), extra)
        mutation('legitimate source deletion invalidates former matter', 'predmet_dokumenti', 'delete', None, (ma,), pd['id'])
        PROOF['R4_positive_source_controls']['delegate_read_preserved_without_preparation_authority'] = True


    def test_16_native_source_publication_ordering_rollback_and_timeouts(self):
        from scripts.s17_beni_lab.source_transactions import verify
        proof = PROOF.setdefault('R5_source_transactions', {})
        verify(self, proof)


    def test_17_pending_reject_preserves_terminal_review_history(self):
        task = self.task(matter=self.a['cases'][1])
        state = self.answer(task['staging_id'], {
            'poruka_klijenta': 'SYNTHETIC R6: zaseban nacrt za proveru postojećeg odbijanja.'})
        self.assertEqual(state['state'], 'READY_FOR_REVIEW')
        sid = state['result_id']
        before = native().table('staging_memory').select('*').eq('id', sid).execute().data[0]
        rejected = self.app('POST', '/api/staging/' + sid + '/reject')
        self.assertEqual(rejected.status_code, 200)
        after = native().table('staging_memory').select('*').eq('id', sid).execute().data[0]
        self.assertEqual(after['status'], 'rejected')
        self.assertFalse(after['is_lawyer_approved'])
        self.assertEqual(after['tekst'], before['tekst'])
        self.assertEqual(after['quality_detail'], before['quality_detail'])
        self.assertEqual(ok(self.app('GET', '/api/staging/' + sid), (200,)).json()['tekst'], before['tekst'])
        # Exact no-op remains safe. A terminal-history rewrite must abort in
        # the target backend, not merely be hidden by the current API.
        same = native().table('staging_memory').update({'status': 'rejected'}).eq('id', sid).execute().data
        self.assertEqual(len(same), 1)
        self.assertEqual(same[0], after)
        with self.assertRaises(Exception) as denied:
            native().table('staging_memory').update({'tekst': 'SYNTHETIC forbidden history rewrite'}).eq('id', sid).execute()
        self.assertEqual(getattr(denied.exception, 'code', None), '23514')
        final = native().table('staging_memory').select('*').eq('id', sid).execute().data[0]
        self.assertEqual(final, after)
        PROOF['R6_rejection_history'] = {'task_id': task['staging_id'], 'result_id': sid,
            'origin': 'actual task and preparation API, not a seeded draft',
            'reject_status': rejected.status_code, 'saved_text_and_metadata_preserved': True,
            'readable_terminal_history': True, 'exact_noop_allowed': True,
            'terminal_rewrite_sqlstate': '23514', 'terminal_readback_unchanged': True}

    def test_18_reference_speech_real_auth_source_and_revoke(self):
        from scripts.s17_beni_lab.speech import verify
        verify(self, PROOF.setdefault('reference_speech', {}))

    def test_19_monthly_speech_budget_native_roles_concurrency_and_restart(self):
        from scripts.s17_beni_lab.speech import verify_budget
        verify_budget(self, PROOF.setdefault('monthly_speech_budget', {}))


EXPECTED = {
    'test_01_actual_tasks_project_without_beni_get', 'test_02_confirmed_rule_and_real_manual_intake',
    'test_03_native_ce_k_supplements_revisions_and_docx', 'test_04_personal_api_read_and_native_cross_denial',
    'test_05_revoke_same_jwt_and_source_change_preserves_r3', 'test_06_current_store_failure_is_not_empty_success',
    'test_07_real_schema_service_crud_constraints_and_user_denial', 'test_08_native_cas_and_mark_read_barriers',
    'test_09_persistent_event_replay_and_conflicting_identity', 'test_10_restart_reads_disk_before_any_replay',
    'test_11_projection_insert_failure_preserves_primary_and_reconciles', 'test_12_exact_caps_and_historical_forged_parent_containment',
    'test_13_release_blocks_new_approval_even_with_historical_rpc',
    'test_14_foreign_document_has_no_matter_revision_or_publication_effect',
    'test_15_owned_source_old_new_links_and_delegate_read_controls',
    'test_16_native_source_publication_ordering_rollback_and_timeouts',
    'test_17_pending_reject_preserves_terminal_review_history',
    'test_18_reference_speech_real_auth_source_and_revoke',
    'test_19_monthly_speech_budget_native_roles_concurrency_and_restart',
}


class Result(unittest.TestResult):
    def __init__(self): super().__init__(); self.nodes = []
    def addSuccess(self, test): super().addSuccess(test); self.nodes.append({'id': test.id(), 'status': 'PASS'})
    def failed(self, test, error, status):
        # Failure messages are fixed assertions or exception class names; never
        # print SDK responses, credentials, session objects or document text.
        reason = str(error[1])[:160] if error[0] in (AssertionError, TimeoutError) else error[0].__name__
        self.nodes.append({'id': test.id(), 'status': status, 'reason': reason})
        self.shouldStop = True
    def addFailure(self, test, error): super().addFailure(test, error); self.failed(test, error, 'FAIL')
    def addError(self, test, error): super().addError(test, error); self.failed(test, error, 'ERROR')


if __name__ == '__main__':
    collected = unittest.defaultTestLoader.loadTestsFromTestCase(Acceptance)
    assert {test._testMethodName for test in collected} == EXPECTED and len(EXPECTED) == 19
    result = Result(); collected.run(result)
    passed = result.wasSuccessful() and result.testsRun == len(EXPECTED) and not result.skipped
    data = {'execution_class': 'REAL_AUTH_POSTGREST_POSTGRES_STORAGE_WITH_APP', 'status': 'S17_NATIVE_ACCEPTANCE_PASS' if passed else 'S17_NATIVE_ACCEPTANCE_FAIL',
        'expected_nodes': sorted(EXPECTED), 'tests': result.testsRun, 'nodes': result.nodes, 'failures': len(result.failures), 'errors': len(result.errors), 'skips': len(result.skipped),
        'not_executed': sorted(EXPECTED - {node['id'].split('.')[-1] for node in result.nodes}), 'requests': TRACE, 'proof': PROOF,
        'boundaries': {'auth': 'real GoTrue-issued password-session JWT', 'repository': 'real service-role SDK/PostgREST', 'schema': 'owned native PostgreSQL lab only',
            'storage': 'real owned local Storage path', 'model_vector': 'declared external response doubles only',
            'voice': 'REAL_AUTH_DB_SPEECH_HANDLERS_ELEVEN_MOCK_ONLY; real provider/audio quality NOT_RUN',
            'production_db_or_deployment': 'NOT_EXECUTED_BY_THIS_DRIVER', 'historical_13_4': 'not repaired or closed by Beni scope'}}
    (CONTROL / 'acceptance.json').write_text(json.dumps(data, ensure_ascii=False, indent=2))
    xml = ET.Element('testsuite', name='s17-beni-real-services', tests=str(result.testsRun), failures=str(len(result.failures)), errors=str(len(result.errors)), skipped=str(len(result.skipped)))
    for node in result.nodes:
        case = ET.SubElement(xml, 'testcase', classname='Acceptance', name=node['id'].split('.')[-1])
        if node['status'] != 'PASS': ET.SubElement(case, 'failure' if node['status'] == 'FAIL' else 'error').text = node.get('reason', '')
    (CONTROL / 'acceptance.xml').write_bytes(ET.tostring(xml, encoding='utf-8', xml_declaration=True))
    print('S17_NATIVE_ACCEPTANCE ' + json.dumps({'status': data['status'], 'tests': data['tests'], 'failures': data['failures'], 'errors': data['errors'], 'skips': data['skips'], 'nodes': result.nodes}))
    raise SystemExit(0 if passed else 1)
