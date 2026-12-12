"""Actual V2 browser + GoTrue + API + independent PG IPC. No HTTP fulfil mocks."""
import asyncio
import csv
from decimal import Decimal
import io
import json
from pathlib import Path
import time
import hashlib
import re
import traceback
from urllib.parse import urlsplit
from uuid import uuid4

CONTROL = Path('/lab/control')
OUTPUT = CONTROL / 's13-evidence'
BASE = 'http://app:8000'


def require(condition, code):
    if not condition:
        raise AssertionError(code)


def network_audit(proof, events):
    """Write the observed counters before any condition can fail."""
    kinds = ('LOCAL_DNS', 'LOCAL_CONNECT', 'DENIED', 'CANARY', 'CANARY_DENIED')
    proof['app_network_counts'] = {kind: sum(x['kind'] == kind for x in events) for kind in kinds}
    proof['app_denials'] = [x for x in events if x['kind'] == 'DENIED']
    require(bool(events), 'S13_NETWORK_EVIDENCE_MISSING')
    require(not proof['external_requests'], 'S13_BROWSER_EXTERNAL_REQUEST')
    require(proof['app_network_counts']['DENIED'] == 0, 'S13_APP_OUTBOUND_DENIED')
    require(proof['app_network_counts']['LOCAL_CONNECT'] > 0, 'S13_LOCAL_SERVICE_CONNECT_NOT_OBSERVED')


def replay_result(proof, label, response, state, matter, owner, entry, key_hash):
    observed = {'http_status': response['status'], 'replayed': response.get('replayed'), 'entry': response.get('entry'),
                'request_key_sha256': key_hash, 'state': state}
    proof.setdefault('replays', {})[label] = observed
    require(response['status'] == 200 and response.get('replayed') == 'true', 'S13_REPLAY_NOT_CACHED')
    require(response.get('entry') == entry['id'], 'S13_REPLAY_ID_CHANGED')
    assert_entry(state, matter, owner, entry)
    proof['steps'][label] = {'status': 'PASS', **observed}


def assert_entry(state, matter, owner, entry=None):
    assert len(state['entries']) == 1
    row = state['entries'][0]
    assert row['matter'] == matter and row['owner'] == owner
    assert Decimal(row['amount']) == Decimal('1200.50')
    assert row['billed'] is False and row['invoice'] is None and state['invoices'] == 0
    if entry is not None:
        assert row == entry
    return row


async def control(action):
    nonce = uuid4().hex
    reply = CONTROL / 's13-response.json'; reply.unlink(missing_ok=True)
    pending = CONTROL / 's13-request.pending'
    pending.write_text(json.dumps({'action': action, 'nonce': nonce}))
    pending.replace(CONTROL / 's13-request.json')
    end = time.monotonic() + 70
    while not reply.exists():
        if time.monotonic() > end:
            raise TimeoutError('S13_CONTROL_TIMEOUT')
        await asyncio.sleep(.05)
    response = json.loads(reply.read_text(encoding='utf-8'))
    assert response.get('ok') and response['nonce'] == nonce
    return response


async def run():
    from playwright.async_api import async_playwright
    cfg = json.loads((CONTROL / 's13-private.json').read_text(encoding='utf-8'))
    source = json.loads((CONTROL / 's13-source.json').read_text(encoding='utf-8'))
    OUTPUT.mkdir(exist_ok=False)
    proof = {'status': 'FAIL', 'source': source, 'steps': {}, 'external_requests': [], 'financial_post_responses': []}
    page = None
    phase = 'LOGIN'
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=['--no-sandbox'])
        context = await browser.new_context(accept_downloads=True, service_workers='block')
        async def network(route):
            u = urlsplit(route.request.url)
            if (u.scheme, u.hostname, u.port) not in (('http', 'app', 8000), ('http', 'api-gw', 8000)):
                proof['external_requests'].append({'scheme': u.scheme, 'host': u.hostname})
                await route.abort(); return
            await route.continue_()
        await context.route('**/*', network)
        page = await context.new_page()
        def financial_response(response):
            if response.request.method == 'POST' and urlsplit(response.url).path == '/billing/entries':
                proof['financial_post_responses'].append(response.status)
        page.on('response', financial_response)
        # Never collect raw request headers, body, console, HAR or session files.
        def matches(r, method, path):
            return r.request.method == method and urlsplit(r.url).path == path
        async def login(actor):
            await page.goto(BASE + '/__s13/login')
            await page.locator('#email').fill(actor['email'])
            await page.locator('#password').fill(actor['password'])
            async with page.expect_response(lambda r: matches(r, 'POST', '/auth/v1/token')) as auth:
                await page.get_by_role('button', name='Prijavi se preko GoTrue-a').click()
            response = await auth.value
            assert response.status == 200
            session = await response.json()
            assert session['user']['id'] == actor['id'] and session['access_token']
            await page.locator('#status').filter(has_text='GoTrue prijava potvrđena').wait_for()
            return session
        try:
            async def version():
                response = await page.request.get(BASE + '/api/version')
                assert response.status == 200
                data = await response.json()
                assert data['identity_proven'] and data['commit'] == source['execution_sha']
                return {'commit': data['commit'], 'started_at': data['started_at']}
            proof['version_initial'] = await version()
            owner = cfg['actors'][0]; matter = cfg['matter']
            session = await login(owner)
            proof['steps']['login'] = {'status': 'PASS', 'provider': 'REAL_GOTRUE', 'owner': owner['id']}
            async def ledger():
                response = await page.request.get(BASE + '/billing/entries', params={'predmet_id': matter},
                                                  headers={'Authorization': 'Bearer ' + session['access_token']})
                assert response.status == 200
                return await response.json()
            async def open_section(section):
                await page.goto(BASE + '/app#/predmeti/' + matter + '/' + section)
                await page.locator('#predmet-naslov').filter(has_text=cfg['expected']['matter_name']).wait_for()
            phase = 'WORK'
            await open_section('rad')
            await page.locator('#zd-naziv').fill('SYNTHETIC S13 reviewed internal work')
            async with page.expect_response(lambda r: matches(r, 'POST', '/api/zadaci/kreiraj')) as created:
                await page.locator('#zd-dodaj').click()
            created_response = await created.value
            assert created_response.status == 200
            work = (await created_response.json())['zadatak']['id']
            card = page.locator('[data-zadatak="' + work + '"]')
            async with page.expect_response(lambda r: matches(r, 'PATCH', '/api/zadaci/' + work + '/status')) as completed:
                await card.get_by_role('button').click()
            assert (await completed.value).status == 200
            initial = (await control('snapshot'))['state']
            assert initial['entries'] == [] and initial['invoices'] == 0
            assert any(w['id'] == work and w['matter'] == matter and w['status'] == 'zavrseno' for w in initial['work'])
            await open_section('naplata')
            await page.locator('#np-stavke-stanje').filter(has_text='Za ovaj predmet još nema stavki naplate.').wait_for()
            assert (await ledger())['entries'] == []
            await page.screenshot(path=OUTPUT / 'before-approval.png', full_page=True)
            proof['steps']['before_approval'] = {'status': 'PASS', 'state': initial}
            phase = 'EXPLICIT_APPROVAL'
            await page.locator('#np-opis').fill('SYNTHETIC approved work ' + work)
            await page.locator('#np-iznos').fill('1200,50')
            # No post until this normal explicit human-equivalent button action.
            assert (await control('snapshot'))['state']['entries'] == []
            async with page.expect_response(lambda r: matches(r, 'POST', '/billing/entries')) as accepted:
                await page.locator('#np-dodaj').click()
            result = await accepted.value
            assert result.status == 200
            entry_id = (await result.json())['entry']['id']
            committed = (await control('snapshot'))['state']
            entry = assert_entry(committed, matter, owner['id'])
            assert entry['id'] == entry_id and work in entry['description']
            original_body = result.request.post_data
            original_key = await result.request.header_value('idempotency-key')
            require(isinstance(original_key, str) and re.fullmatch('[a-f0-9-]{36}', original_key), 'S13_UI_REQUEST_KEY_MISSING')
            key_hash = hashlib.sha256(original_key.encode()).hexdigest()
            async def replay(label):
                # Same original UI action, same exact body/key; not a new decision.
                observed = await page.evaluate('''async cfg => {
                    const r = await fetch('/billing/entries', {method:'POST',
                        headers:{'Content-Type':'application/json',Accept:'application/json',
                                 Authorization:'Bearer '+cfg.token,'Idempotency-Key':cfg.key},
                        body:cfg.body,credentials:'omit',cache:'no-store',redirect:'error'});
                    const body = await r.json();
                    return {status:r.status,replayed:r.headers.get('idempotent-replayed'),entry:body.entry?.id};
                }''', {'token': session['access_token'], 'key': original_key, 'body': original_body})
                state = (await control('snapshot'))['state']
                replay_result(proof, label, observed, state, matter, owner['id'], entry, key_hash)
            await page.locator('#np-stavke').get_by_text('1.200,50 RSD', exact=True).wait_for()
            await page.screenshot(path=OUTPUT / 'approved.png', full_page=True)
            proof['steps']['approved'] = {'status': 'PASS', 'state': committed}
            phase = 'REFRESH'
            await page.reload()
            await page.locator('#np-stavke').get_by_text('1.200,50 RSD', exact=True).wait_for()
            assert (await ledger())['entries'][0]['id'] == entry_id
            assert_entry((await control('snapshot'))['state'], matter, owner['id'], entry)
            proof['steps']['refresh'] = {'status': 'PASS', 'entry': entry_id}
            phase = 'REPLAY_BEFORE_RESTART'
            await replay('replay_before_restart')
            phase = 'APP_RESTART'
            restart = await control('restart-app')
            assert restart['database_reset'] is False
            assert_entry(restart['state'], matter, owner['id'], entry)
            proof['version_after_restart'] = await version()
            assert proof['version_initial']['started_at'] != proof['version_after_restart']['started_at']
            await page.reload()
            await page.locator('#np-stavke').get_by_text('1.200,50 RSD', exact=True).wait_for()
            assert len((await ledger())['entries']) == 1 and (await ledger())['entries'][0]['id'] == entry_id
            await page.screenshot(path=OUTPUT / 'restarted.png', full_page=True)
            proof['steps']['restart'] = {'status': 'PASS', 'entry': entry_id, 'restart': restart}
            phase = 'REPLAY_AFTER_RESTART'
            await replay('replay_after_restart')
            phase = 'REPORT'
            async with page.expect_download() as download:
                await page.locator('#np-csv').click()
            await (await download.value).save_as(OUTPUT / 'report.csv')
            rows = list(csv.DictReader(io.StringIO((OUTPUT / 'report.csv').read_text(encoding='utf-8-sig')), delimiter=';'))
            assert len(rows) == 1 and rows[0]['Predmet'] == cfg['expected']['matter_name']
            assert Decimal(rows[0]['Iznos RSD']) == Decimal('1200.50')
            assert rows[0]['Opis'] == entry['description'] and rows[0]['Obračunato'] == 'ne'
            assert not rows[0]['Faktura ID'] and not rows[0]['Status fakture']
            proof['steps']['report'] = {'status': 'PASS', 'rows': rows, 'currency': 'RSD', 'paid': False}
            phase = 'REAL_RLS'
            # Real GoTrue second actor + authenticated PostgREST, never service-role.
            anon = (await (await page.request.get(BASE + '/__s13/config')).json())['anon']
            for actor, count in ((owner, 1), (cfg['actors'][1], 0)):
                auth = await login(actor)
                headers = {'apikey': anon, 'Authorization': 'Bearer ' + auth['access_token']}
                for table, ident in (('predmeti', matter), ('billing_entries', entry_id)):
                    response = await page.request.get('http://api-gw:8000/rest/v1/' + table,
                                                      params={'id': 'eq.' + ident, 'select': 'id'}, headers=headers)
                    assert response.status == 200 and len(await response.json()) == count
            proof['steps']['RLS'] = {'status': 'PASS', 'owner_visible': 1, 'foreign_visible': 0}
            phase = 'FINAL_READBACK'
            proof['final_state'] = (await control('snapshot'))['state']
            assert_entry(proof['final_state'], matter, owner['id'], entry)
            phase = 'EGRESS_AUDIT'
            events = [json.loads(x) for x in (CONTROL / 's13-egress.jsonl').read_text(encoding='utf-8').splitlines()]
            network_audit(proof, events)
            phase = 'PHYSICAL_REQUEST_COUNTS'
            require(proof['financial_post_responses'] == [200, 200, 200], 'S13_UNEXPECTED_FINANCIAL_REQUEST_COUNT')
            proof.update(status='PASS', real_external_calls=0, charge_or_delivery='NOT_RUN',
                         application_transport='REAL_POSTGREST', auth='REAL_GOTRUE')
        except Exception as exc:
            message = str(exc)
            proof['failure'] = {'phase': phase, 'type': type(exc).__name__,
                'code': message if re.fullmatch('S13_[A-Z0-9_]+', message) else 'S13_ASSERTION_OR_TRANSPORT_FAILED',
                'frames': [{'file': Path(x.filename).name, 'function': x.name, 'line': x.lineno}
                           for x in traceback.extract_tb(exc.__traceback__)[-4:]]}
            if page is not None:
                # Login screens could contain credentials: never screenshot them.
                if phase != 'LOGIN' and phase != 'REAL_RLS':
                    await page.screenshot(path=OUTPUT / 'failure.png', full_page=True)
            raise
        finally:
            network = CONTROL / 's13-egress.jsonl'
            if network.is_file():
                # This file contains only content-free, sanitized guard records.
                try:
                    events = [json.loads(x) for x in network.read_text(encoding='utf-8').splitlines()]
                    (OUTPUT / 'app-network.json').write_text(json.dumps(events, indent=2), encoding='utf-8')
                except (OSError, UnicodeError, ValueError) as exc:
                    proof.update(status='FAIL', network_export_error=type(exc).__name__)
                    if 'failure' not in proof:
                        proof['failure'] = {'phase': 'NETWORK_EXPORT', 'code': 'S13_NETWORK_EVIDENCE_UNREADABLE'}
            (OUTPUT / 'browser.json').write_text(json.dumps(proof, ensure_ascii=False, indent=2))
            await context.close(); await browser.close()


if __name__ == '__main__':
    asyncio.run(run())
