"""Actual HTTP/Auth/PostgREST/Storage probes, isolated from unit conftest.

No manually signed user JWT, auth override, PermissionService replacement or
in-memory DB. Only app_entry's explicitly declared external AI/vector doubles.
"""
from pathlib import Path
import base64
import concurrent.futures
import hashlib
import io
import json
import os
import re
import time
import unittest
import uuid
import zipfile
import xml.etree.ElementTree as ET
import httpx
from docx import Document

GATEWAY = 'http://api-gw:8000'
APP = 'http://app:8000'
CONTROL = Path('/lab/control')
ADMIN = os.environ['SUPABASE_SERVICE_KEY']
ANON = os.environ['SUPABASE_ANON_KEY']
PASSWORD = uuid.uuid4().hex + 'Aa1!'
TRACE = []


def req(method, url, *, token=None, admin=False, **kwargs):
    headers = kwargs.pop('headers', {})
    if url.startswith(GATEWAY): headers['apikey'] = ADMIN if admin else ANON
    if admin: token = ADMIN
    if token: headers['Authorization'] = 'Bearer ' + token
    r = httpx.request(method, url, headers=headers, timeout=35, **kwargs)
    TRACE.append({'method': method, 'path': url.split(':8000')[-1].split('?')[0], 'status': r.status_code,
                  'caller': 'setup_service_role' if admin else ('auth_user' if token else 'anonymous')})
    if r.status_code >= 400:
        try:
            error = r.json()
            detail = error.get('detail', error)
            code = detail.get('code') if isinstance(detail, dict) else None
            if isinstance(code, str) and re.fullmatch('[A-Z0-9_]{1,60}', code): TRACE[-1]['error_code'] = code
        except (ValueError, AttributeError): pass
    return r


def ok(response, codes=(200, 201, 204)):
    assert response.status_code in codes, 'Unexpected HTTP status ' + str(response.status_code)
    return response


def rest(method, path, **kw): return req(method, GATEWAY + '/rest/v1/' + path, **kw)


def login(who):
    r = ok(req('POST', GATEWAY + '/auth/v1/token?grant_type=password',
               json={'email': who['email'], 'password': PASSWORD}))
    result = r.json()
    assert result['user']['id'] == who['id'], 'Auth identity mismatch'
    return result


def docx(label):
    d = Document(); d.add_paragraph('SYNTHETIC CI TEST DOCUMENT. ' + label)
    d.add_paragraph('No real client facts or legal authority. ' * 12)
    b = io.BytesIO(); d.save(b)
    # Freeze ZIP timestamps as well as text: replay really sends identical bytes.
    out = io.BytesIO()
    with zipfile.ZipFile(b) as original, zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as target:
        for name in sorted(original.namelist()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            target.writestr(info, original.read(name))
    return out.getvalue()


def wait_file(name, timeout=35):
    end = time.monotonic() + timeout
    while not (CONTROL / name).exists():
        if time.monotonic() > end: raise TimeoutError('Barrier not reached: ' + name)
        time.sleep(.05)


def service_request(service, action):
    request = CONTROL / 'service-request.json'
    response = CONTROL / 'service-response.json'
    response.unlink(missing_ok=True)
    request.write_text(json.dumps({'service': service, 'action': action}))
    wait_file('service-response.json')
    assert json.loads(response.read_text())['ok'], 'Owned service control failed'


def boundary():
    p = CONTROL / 'boundary.jsonl'
    return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []


class Acceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        end = time.monotonic() + 90
        while True:
            try:
                if req('GET', APP + '/api/version').status_code == 200: break
            except httpx.HTTPError: pass
            if time.monotonic() > end: raise TimeoutError('Actual app not ready')
            time.sleep(1)
        cls.actors = []
        for label in ['a', 'b']:
            email = f'synthetic-{label}@example.invalid'
            user = ok(req('POST', GATEWAY + '/auth/v1/admin/users', admin=True,
                          json={'email': email, 'password': PASSWORD, 'email_confirm': True})).json()
            actor = {'id': user['id'], 'email': email}
            cls.actors.append(actor)
            ok(rest('POST', 'profiles', admin=True, json={'id': user['id'], 'email': email,
                                                       'subscription_type': 'professional'}))
            # Bounded synthetic test allowance, not a privilege or paid resource.
            ok(rest('PATCH', 'user_credits?user_id=eq.' + user['id'], admin=True,
                    json={'credits_remaining': 200}))
            firm = ok(rest('POST', 'kancelarije', admin=True, headers={'Prefer': 'return=representation'},
                          json={'naziv': 'SYNTHETIC OFFICE ' + label, 'admin_uid': user['id']})).json()[0]
            actor['firm'] = firm['id']
            actor['cases'] = []
            for i in range(2):
                row = ok(rest('POST', 'predmeti', admin=True, headers={'Prefer': 'return=representation'},
                             json={'user_id': user['id'], 'naziv': f'SYNTHETIC same client matter {label}-{i}'})).json()[0]
                actor['cases'].append(row['id'])
        cls.a, cls.b = cls.actors

    def setUp(self):
        self.ta = login(self.a)['access_token']
        self.tb = login(self.b)['access_token']

    def upload(self, actor=None, matter=None, token=None, label='permitted synthetic'):
        actor = actor or self.a
        matter = matter or actor['cases'][0]
        token = token or (self.ta if actor is self.a else self.tb)
        raw = docx(label)
        r = req('POST', APP + '/api/predmeti/' + matter + '/upload', token=token,
                files={'file': ('synthetic.docx', raw, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')})
        return r, raw

    def document(self, actor=None, matter=None, label='positive control'):
        actor = actor or self.a; matter = matter or actor['cases'][0]
        r, raw = self.upload(actor, matter, label=label)
        ok(r, (200,))
        rows = ok(rest('GET', 'predmet_dokumenti?predmet_id=eq.' + matter + '&order=created_at.desc&limit=1', admin=True)).json()
        assert rows and rows[0]['user_id'] == actor['id'], 'Actual document ownership missing'
        return rows[0], raw

    def download(self, row, token=None, matter=None):
        return req('GET', APP + '/api/predmeti/' + (matter or row['predmet_id']) + '/dokumenti/' + row['id'] + '/download', token=token or self.ta)

    def test_01_auth_and_positive_encrypted_original(self):
        row, raw = self.document()
        downloaded = ok(self.download(row))
        self.assertEqual(hashlib.sha256(downloaded.content).digest(), hashlib.sha256(raw).digest())
        self.assertEqual(downloaded.headers['cache-control'], 'no-store')
        stored = ok(req('GET', GATEWAY + '/storage/v1/object/intake-dokumenti/' + row['storage_path'], admin=True)).content
        self.assertNotEqual(stored, raw)
        from security.crypto import _get_field_key
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        decoded = base64.urlsafe_b64decode(stored + b'==')
        self.assertEqual(AESGCM(_get_field_key()).decrypt(decoded[:12], decoded[12:], None), raw)
        self.assertTrue(row['storage_path'].startswith(self.a['id'] + '/' + row['predmet_id'] + '/'))

    def test_02_api_cross_tenant_and_matter(self):
        a, _ = self.document()
        b, braw = self.document(self.b)
        self.assertEqual(ok(self.download(b, self.tb)).content, braw)
        self.assertIn(self.download(a, self.tb).status_code, [403, 404])
        self.assertIn(self.download(a, self.ta, self.a['cases'][1]).status_code, [403, 404])
        forged = req('GET', APP + '/api/predmeti/' + a['predmet_id'] + '/dokumenti/' + a['id'] + '/download', token=self.tb,
                     headers={'X-User-ID': self.a['id'], 'X-Kancelarija-ID': self.a['firm']})
        self.assertIn(forged.status_code, [403, 404])

    def test_03_direct_postgrest_row_isolation(self):
        own = ok(rest('GET', 'predmeti?id=eq.' + self.a['cases'][0], token=self.ta)).json()
        self.assertEqual([r['id'] for r in own], [self.a['cases'][0]])
        foreign = ok(rest('GET', 'predmeti?id=eq.' + self.a['cases'][0], token=self.tb)).json()
        self.assertEqual(foreign, [])
        denied = rest('PATCH', 'predmeti?id=eq.' + self.a['cases'][0], token=self.tb,
                      headers={'Prefer': 'return=representation'}, json={'naziv': 'UNAUTHORIZED'})
        self.assertTrue(denied.status_code in [401, 403] or denied.json() == [])

    def test_04_storage_user_denial_service_path(self):
        row, raw = self.document()
        # Source 073 creates a private service-mediated bucket, no user object
        # policy. End-user positive path is app download, not invented direct ACL.
        self.assertEqual(ok(self.download(row)).content, raw)
        for token in [self.ta, self.tb, None]:
            r = req('GET', GATEWAY + '/storage/v1/object/intake-dokumenti/' + row['storage_path'], token=token)
            self.assertIn(r.status_code, [400, 401, 403, 404])
            self.assertNotEqual(hashlib.sha256(r.content).digest(), hashlib.sha256(raw).digest())

    def test_05_forged_row_identifiers(self):
        row, _ = self.document()
        attempt = rest('PATCH', 'predmet_dokumenti?id=eq.' + row['id'], token=self.tb,
                       headers={'Prefer': 'return=representation'}, json={'user_id': self.b['id']})
        self.assertTrue(attempt.status_code in [401, 403] or attempt.json() == [])
        after = ok(rest('GET', 'predmet_dokumenti?id=eq.' + row['id'], admin=True)).json()[0]
        self.assertEqual(after['user_id'], self.a['id'])

    def test_06_invalid_anonymous_and_expired_auth(self):
        row, _ = self.document()
        self.assertEqual(ok(self.download(row)).status_code, 200)
        path = APP + '/api/predmeti/' + row['predmet_id'] + '/dokumenti/' + row['id'] + '/download'
        for token in [None, 'invalid.invalid.invalid']:
            self.assertEqual(req('GET', path, token=token).status_code, 401)
        token = login(self.a)['access_token']
        payload = json.loads(base64.urlsafe_b64decode(token.split('.')[1] + '=='))
        delay = payload['exp'] - time.time() + 2
        self.assertLess(delay, 85, 'Lab JWT expiry not configured as requested')
        if delay > 0: time.sleep(delay)
        self.assertEqual(req('GET', path, token=token).status_code, 401)
        self.assertEqual(req('GET', path, token=login(self.a)['access_token']).status_code, 200)

    def test_07_logout_is_distinct_from_jwt_expiry(self):
        row, _ = self.document()
        session = login(self.a)
        ok(req('POST', GATEWAY + '/auth/v1/logout', token=session['access_token']))
        refresh = req('POST', GATEWAY + '/auth/v1/token?grant_type=refresh_token', json={'refresh_token': session['refresh_token']})
        self.assertIn(refresh.status_code, [400, 401, 403])
        # Candidate permits cryptographic fallback until access-token expiry.
        observed = self.download(row, session['access_token'])
        self.assertIn(observed.status_code, [200, 401])
        TRACE.append({'criterion': 'logout_vs_access_expiry', 'observed_status': observed.status_code,
                      'instant_access_revocation_claimed': False})

    def test_08_revoke_matter_and_cached_readback(self):
        row, _ = self.document()
        ok(self.download(row))
        ok(rest('PATCH', 'predmeti?id=eq.' + row['predmet_id'], admin=True, json={'user_id': self.b['id']}))
        try:
            self.assertIn(self.download(row).status_code, [403, 404])
        finally:
            ok(rest('PATCH', 'predmeti?id=eq.' + row['predmet_id'], admin=True, json={'user_id': self.a['id']}))
        ok(self.download(row))

    def test_09_rpc_privilege_and_positive_service_control(self):
        before = ok(rest('GET', 'user_credits?user_id=eq.' + self.a['id'], admin=True)).json()[0]['credits_remaining']
        ok(rest('POST', 'rpc/deduct_credit', admin=True, json={'p_user_id': self.a['id']}))
        before = max(0, before - 1)
        for token in [self.ta, self.tb]:
            r = rest('POST', 'rpc/deduct_credit', token=token, json={'p_user_id': self.a['id']})
            self.assertIn(r.status_code, [401, 403, 404])
        unchanged = ok(rest('GET', 'user_credits?user_id=eq.' + self.a['id'], admin=True)).json()[0]['credits_remaining']
        self.assertEqual(before, unchanged)
        claim = {'p_from_status': '__synthetic_no_jobs__', 'p_to_status': 'preprocessing'}
        self.assertEqual(ok(rest('POST', 'rpc/claim_intake_job', admin=True, json=claim)).json(), [])
        jobs_before = ok(rest('GET', 'intake_jobs?select=id', admin=True)).json()
        for token in [self.ta, self.tb, None]:
            self.assertIn(rest('POST', 'rpc/claim_intake_job', token=token, json=claim).status_code, [401, 403])
            enqueue = {'p_source': 'api', 'p_content_sha256': 'synthetic',
                       'p_storage_path': 'SYNTHETIC never admitted', 'p_uploaded_by': self.a['id']}
            self.assertIn(rest('POST', 'rpc/enqueue_intake_job', token=token, json=enqueue).status_code, [401, 403])
        self.assertEqual(ok(rest('GET', 'intake_jobs?select=id', admin=True)).json(), jobs_before)

    def test_10_storage_failure_no_downstream_and_sentinel(self):
        sentinel, raw = self.document()
        before = ok(rest('GET', 'predmet_dokumenti?select=id', admin=True)).json()
        credits_before = ok(rest('GET', 'user_credits?user_id=eq.' + self.a['id'], admin=True)).json()[0]['credits_remaining']
        usage_before = ok(rest('GET', 'feature_usage?user_id=eq.' + self.a['id'] + '&order=id', admin=True)).json()
        effects = len(boundary())
        service_request('storage', 'stop')
        try:
            r, _ = self.upload(label='failure case')
            self.assertEqual(r.status_code, 503)
            cid = r.headers.get('x-correlation-id')
            self.assertTrue(cid, 'Actual request correlation missing')
            self.assertFalse([b for b in boundary()[effects:] if b.get('correlation_id') == cid])
        finally:
            service_request('storage', 'start')
        after = ok(rest('GET', 'predmet_dokumenti?select=id', admin=True)).json()
        self.assertEqual(len(before), len(after))
        self.assertEqual(ok(rest('GET', 'user_credits?user_id=eq.' + self.a['id'], admin=True)).json()[0]['credits_remaining'], credits_before)
        self.assertEqual(ok(rest('GET', 'feature_usage?user_id=eq.' + self.a['id'] + '&order=id', admin=True)).json(), usage_before)
        self.assertEqual(ok(self.download(sentinel)).content, raw)
        self.document(label='positive after failure')

    def test_11_overlapping_contexts_and_unique_keys(self):
        (CONTROL / 'overlap-on').touch()
        try:
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                jobs = [pool.submit(self.upload, self.a, p, self.ta, 'overlap ' + str(i)) for i, p in enumerate(self.a['cases'])]
                replies = [j.result() for j in jobs]
            self.assertTrue(all(r.status_code == 200 for r, _ in replies))
        finally:
            (CONTROL / 'overlap-on').unlink(missing_ok=True)
        enters = [e for e in boundary() if e['kind'] == 'STORAGE_BARRIER_ENTER']
        self.assertEqual(len(enters), 2)
        keys = []
        for matter, (_, raw) in zip(self.a['cases'], replies):
            row = ok(rest('GET', 'predmet_dokumenti?predmet_id=eq.' + matter + '&order=created_at.desc&limit=1', admin=True)).json()[0]
            self.assertEqual(ok(self.download(row)).content, raw)
            keys.append(row['storage_path'])
        self.assertEqual(len(set(keys)), 2)

    def test_12_replay_matches_existing_upload_semantics(self):
        first, _ = self.document(label='repeat same semantic document')
        second, _ = self.document(label='repeat same semantic document')
        self.assertNotEqual(first['id'], second['id'])
        self.assertNotEqual(first['storage_path'], second['storage_path'])
        self.assertEqual(first['content_sha256'], second['content_sha256'])

    def test_13_storage_restart_persistence(self):
        row, raw = self.document()
        ok(self.download(row))
        service_request('storage', 'restart')
        self.assertEqual(ok(self.download(row)).content, raw)

    def test_14_db_failure_restores_positive_path(self):
        row, raw = self.document()
        effects = len(boundary())
        service_request('db', 'stop')
        try:
            r = self.download(row)
            self.assertGreaterEqual(r.status_code, 400)
            self.assertNotEqual(r.content, raw)
            cid = r.headers.get('x-correlation-id')
            self.assertTrue(cid, 'Actual request correlation missing')
            self.assertFalse([b for b in boundary()[effects:] if b.get('correlation_id') == cid])
        finally:
            service_request('db', 'start')
        self.assertEqual(ok(self.download(row)).content, raw)

    def test_15_actual_background_worker_and_job_owner(self):
        raw = docx('actual background worker input')
        r = ok(req('POST', APP + '/api/smart-intake/documents', token=self.ta,
                   files=[('files', ('synthetic.docx', raw, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'))]), (202,))
        data = r.json()
        jobs = data['rezultati']
        assert jobs and jobs[0].get('job_id'), 'Actual intake job not returned'
        job = jobs[0]['job_id']
        own = APP + '/api/smart-intake/jobs/' + job
        ok(req('GET', own, token=self.ta))
        self.assertIn(req('GET', own, token=self.tb).status_code, [403, 404])
        end = time.monotonic() + 50
        while True:
            rows = ok(rest('GET', 'intake_jobs?id=eq.' + job, admin=True)).json()
            state = rows[0]['status']
            if state in ['completed', 'awaiting_review', 'failed']: break
            if time.monotonic() > end: raise TimeoutError('Actual worker did not finish')
            time.sleep(.2)
        self.assertIn(state, ['completed', 'awaiting_review'])
        outcomes = ok(rest('GET', 'intake_processing_outcomes?intake_job_id=eq.' + job, admin=True)).json()
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(rows[0]['uploaded_by'], self.a['id'])

    def test_16_revocation_during_real_worker_acl_probe(self):
        row, _ = self.document()
        p = row['predmet_id']
        # The probe derives identity from real GoTrue, then waits before the
        # original candidate RAG ACL query. It does not replace that query.
        (CONTROL / 'acl-input.json').write_text(json.dumps({'token': self.ta}))
        (CONTROL / 'acl-input.json').chmod(0o600)
        (CONTROL / 'acl-start').touch()
        wait_file('acl-entered')
        ok(rest('PATCH', 'predmeti?id=eq.' + p, admin=True, json={'user_id': self.b['id']}))
        try:
            (CONTROL / 'acl-release').touch()
            wait_file('acl-output.json')
            data = json.loads((CONTROL / 'acl-output.json').read_text())
            self.assertEqual(data['actor'], self.a['id'])
            self.assertNotIn(p, data['allowed'])
            self.assertIn(self.a['cases'][1], data['allowed'])
            self.assertIn(self.download(row).status_code, [403, 404])
        finally:
            ok(rest('PATCH', 'predmeti?id=eq.' + p, admin=True, json={'user_id': self.a['id']}))
            (CONTROL / 'acl-input.json').unlink(missing_ok=True)
        ok(self.download(row))

    def test_17_direct_forged_parent_has_no_unauthorized_effect(self):
        payload = {'user_id': self.b['id'], 'predmet_id': self.b['cases'][0],
                   'naziv_fajla': 'SYNTHETIC policy control', 'storage_path': 'synthetic-control',
                   'pinecone_namespace': 'synthetic-control'}
        good = ok(rest('POST', 'predmet_dokumenti', token=self.tb,
                       headers={'Prefer': 'return=representation'}, json=payload)).json()[0]
        ok(rest('DELETE', 'predmet_dokumenti?id=eq.' + good['id'], admin=True))
        forged = dict(payload, predmet_id=self.a['cases'][0])
        attempt = rest('POST', 'predmet_dokumenti', token=self.tb,
                       headers={'Prefer': 'return=representation'}, json=forged)
        try:
            self.assertIn(attempt.status_code, [401, 403], 'Forged parent accepted by actual RLS')
        finally:
            # Only the exact synthetic rows made by this probe, never other data.
            if attempt.status_code in [200, 201]:
                for row in attempt.json():
                    ok(rest('DELETE', 'predmet_dokumenti?id=eq.' + row['id'], admin=True))


EXPECTED = {
 'test_01_auth_and_positive_encrypted_original', 'test_02_api_cross_tenant_and_matter',
 'test_03_direct_postgrest_row_isolation', 'test_04_storage_user_denial_service_path',
 'test_05_forged_row_identifiers', 'test_06_invalid_anonymous_and_expired_auth',
 'test_07_logout_is_distinct_from_jwt_expiry', 'test_08_revoke_matter_and_cached_readback',
 'test_09_rpc_privilege_and_positive_service_control', 'test_10_storage_failure_no_downstream_and_sentinel',
 'test_11_overlapping_contexts_and_unique_keys', 'test_12_replay_matches_existing_upload_semantics',
 'test_13_storage_restart_persistence', 'test_14_db_failure_restores_positive_path',
 'test_15_actual_background_worker_and_job_owner', 'test_16_revocation_during_real_worker_acl_probe',
 'test_17_direct_forged_parent_has_no_unauthorized_effect',
}


class Result(unittest.TestResult):
    def __init__(self): super().__init__(); self.nodes = []
    def addSuccess(self, test): super().addSuccess(test); self.nodes.append({'id': test.id(), 'status': 'PASS'})
    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.nodes.append({'id': test.id(), 'status': 'FAIL', 'reason': str(err[1])[:220]})
    def addError(self, test, err):
        super().addError(test, err)
        self.nodes.append({'id': test.id(), 'status': 'ERROR', 'reason': err[0].__name__})


if __name__ == '__main__':
    collected = unittest.defaultTestLoader.loadTestsFromTestCase(Acceptance)
    assert {t._testMethodName for t in collected} == EXPECTED
    # Runtime phase 6 (connected flow + persistence) precedes phase 7 negatives
    # and phase 8 deliberate outages/concurrency. No pytest global fixtures.
    names = {int(n[5:7]): n for n in EXPECTED}
    phases = [(6, [1, 13]), (7, [2, 3, 4, 5, 6, 7, 8, 9, 15, 16, 17]),
              (8, [10, 11, 12, 14])]
    result = Result(); phase_results = []
    for phase, numbers in phases:
        unittest.TestSuite(Acceptance(names[i]) for i in numbers).run(result)
        phase_results.append({'task': phase, 'status': 'PASS' if result.wasSuccessful() else 'FAIL'})
        if not result.wasSuccessful(): break
    passed = result.wasSuccessful() and result.testsRun == len(EXPECTED) and not result.skipped
    data = {'execution_class': 'REAL_AUTH_POSTGREST_POSTGRES_STORAGE_WITH_APP',
            'expected_nodes': sorted(EXPECTED), 'tests': result.testsRun, 'nodes': result.nodes,
            'failures': len(result.failures), 'errors': len(result.errors), 'skips': len(result.skipped),
            'requests': TRACE, 'external_effects': {
                'real_provider_execution': 'NOT_AUTHORIZED_NOT_RUN',
                'double_calls': {kind: len([b for b in boundary() if b['kind'] == kind])
                                 for kind in ['MODEL_DOUBLE', 'VECTOR_DOUBLE']},
                'network_isolation': 'owned internal network verified in target evidence'},
            'phase_results': phase_results,
            'not_executed': sorted(EXPECTED - {n['id'].split('.')[-1] for n in result.nodes}),
            'remaining': ['production configuration parity', 'all privileged production worker paths not generalized from source-function probe',
                          'real provider quality', 'N07 approval', 'P production', 'recovery'],
            'status': 'LAB_ACCEPTANCE_PASS' if passed else 'LAB_ACCEPTANCE_FAIL'}
    (CONTROL / 'acceptance.json').write_text(json.dumps(data, indent=2))
    xml = ET.Element('testsuite', name='r13-real-services', tests=str(result.testsRun), failures=str(len(result.failures)), errors=str(len(result.errors)), skipped=str(len(result.skipped)))
    for node in result.nodes:
        case = ET.SubElement(xml, 'testcase', classname='Acceptance', name=node['id'].split('.')[-1])
        if node['status'] != 'PASS': ET.SubElement(case, 'failure' if node['status'] == 'FAIL' else 'error').text = node.get('reason', '')
    (CONTROL / 'acceptance.xml').write_bytes(ET.tostring(xml, encoding='utf-8', xml_declaration=True))
    print('R13_ACCEPTANCE ' + json.dumps(data))
    raise SystemExit(0 if passed else 1)
