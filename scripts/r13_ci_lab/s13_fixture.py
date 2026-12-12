"""One-shot fixture: real GoTrue admin setup + real PostgREST, never test Auth."""
import hashlib
import json
import os
from pathlib import Path
import secrets
from uuid import uuid4

import httpx


def main():
    assert os.environ.get('R13_S13_ACCEPTANCE') == '1'
    assert os.environ['SUPABASE_URL'] == 'http://api-gw:8000'
    control = Path('/lab/control')
    assert not (control / 's13-private.json').exists(), 'S13_FIXTURE_REUSE_REFUSED'
    expected = json.loads(Path('tests/fixtures/s13_finance_case.json').read_text(encoding='utf-8'))
    headers = {'apikey': os.environ['SUPABASE_SERVICE_KEY'],
               'Authorization': 'Bearer ' + os.environ['SUPABASE_SERVICE_KEY'], 'Prefer': 'return=representation'}
    with httpx.Client(base_url='http://api-gw:8000', headers=headers, trust_env=False, timeout=20) as client:
        def post(path, body):
            response = client.post(path, json=body)
            assert response.status_code in (200, 201), 'S13_FIXTURE_HTTP_' + str(response.status_code)
            return response.json()
        actors = []
        for name in ('owner', 'foreign'):
            email = 's13-' + name + '-' + uuid4().hex + '@example.invalid'
            password = secrets.token_urlsafe(24) + 'Aa1!'
            user = post('/auth/v1/admin/users', {'email': email, 'password': password, 'email_confirm': True})
            post('/rest/v1/profiles', {'id': user['id'], 'email': email})
            post('/rest/v1/user_roles', {'user_id': user['id'], 'rola': 'advokat'})
            actors.append({'id': user['id'], 'email': email, 'password': password})
        matter = post('/rest/v1/predmeti', {'user_id': actors[0]['id'], 'naziv': expected['matter_name'], 'tip': 'parnicno'})[0]
        # Do not pre-create the work or financial entry: browser must create it.
        expected['fee_date'] = None  # browser chooses current date, CSV UI exports current year
        private = {'actors': actors, 'matter': matter['id'], 'expected': expected}
        path = control / 's13-private.json'
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as file:
            json.dump(private, file)
        (control / 's13-fixture-proof.json').write_text(json.dumps({
            'synthetic': True, 'users_created_by': 'GoTrue admin API', 'seed_transport': 'PostgREST',
            'user_count': 2, 'matter': matter['id'], 'roles': ['advokat', 'advokat'],
            'precreated_work': False, 'precreated_entries': False,
            'expectations_sha256': hashlib.sha256(Path('tests/fixtures/s13_finance_case.json').read_bytes()).hexdigest()}))


if __name__ == '__main__':
    main()
