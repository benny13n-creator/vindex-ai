"""Actual local UI + HTTP routes + observed memory repository. No real Auth/DB.

Run against tests.tos_manual_server on its separate loopback origin only.
"""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright


def run(base, evidence, baseline=False):
    assert base.startswith('http://127.0.0.1:')
    evidence.mkdir(parents=True, exist_ok=True)
    results = {}
    trace = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(service_workers='block', viewport={'width':1280,'height':900})
        page = context.new_page()
        page.set_default_timeout(10000)
        page.add_init_script('''window.__shownDialogs=[];
            const originalShow=HTMLDialogElement.prototype.showModal;
            HTMLDialogElement.prototype.showModal=function(){window.__shownDialogs.push(this.id);return originalShow.call(this);};''')

        def sent(req):
            path = urlsplit(req.url).path
            if path.startswith('/api/tos/'):
                item = {'method':req.method,'path':path}
                if req.method == 'POST':
                    item['version'] = json.loads(req.post_data or '{}').get('version')
                trace.append(item)  # no token, header, storage, query or user data

        def received(response):
            path = urlsplit(response.url).path
            if path.startswith('/api/tos/'):
                trace.append({'path':path,'status':response.status})

        page.on('request', sent)
        page.on('response', received)

        def state():
            return context.request.get(base + '/__tos/state').json()

        def control(mode):
            r = context.request.post(base + '/__tos/control', data={'mode':mode})
            assert r.ok

        def enter(who='a', path='/app-legacy'):
            page.goto(base + '/__tos')
            page.locator('#enter-' + who).click()
            page.goto(base + path, wait_until='load')
            page.wait_for_function('typeof tosCheck === "function" && !!window.currentSession')

        def accept():
            page.locator('#tos-confirm-chk').check()
            page.locator('#tos-accept-btn').click()

        control('reset')
        if baseline:
            enter()
            results['restored_session_modal'] = page.locator('#tos-overlay').evaluate('(e)=>e.open')
            page.evaluate('tosCheck()')
            page.locator('#tos-overlay').wait_for(state='visible')
            results['displayed'] = page.locator('#tos-description').inner_text()
            page.screenshot(path=str(evidence/'baseline-version.png'))
            accept()
            page.wait_for_function('!document.querySelector("#tos-overlay").open')
            results['stored'] = state()
            enter('expired')
            page.evaluate('tosCheck()')
            page.locator('#tos-overlay').wait_for(state='visible')
            accept()
            page.get_by_text('Prihvatanje NIJE zabeleženo. Pokušajte ponovo.', exact=True).wait_for()
            results['invalid_session_error'] = page.locator('#tos-greska').inner_text()
            results['invalid_session_modal_open'] = page.locator('#tos-overlay').evaluate('(e)=>e.open')
            page.screenshot(path=str(evidence/'baseline-invalid-session.png'))
        else:
            def shown():
                page.locator('#tos-overlay').wait_for(state='visible')
                assert page.locator('#tos-overlay').evaluate('(d)=>d.contains(document.activeElement)')

            def fault(action, enabled):
                r = context.request.post(base + '/__ns2/kvar', data={
                    'tabela':'tos_acceptances','radnja':action,'ukljucen':enabled})
                assert r.ok

            # Ordinary restored synthetic session must not skip acceptance.
            enter(path='/app-legacy?posle=app')
            shown()
            assert state()['record_count'] == 0
            # Fresh/private context for same not-yet-accepted user also blocks.
            private = browser.new_context(service_workers='block')
            other = private.new_page()
            other.goto(base + '/__tos'); other.locator('#enter-a').click()
            other.goto(base + '/app-legacy?posle=app', wait_until='load')
            other.locator('#tos-overlay').wait_for(state='visible')
            assert private.request.get(base + '/__tos/state').json()['record_count'] == 0
            private.close()
            results['ordinary_and_private_before_accept'] = 'PASS'

            control('hold-response')
            accept()
            # Independent HTTP connection observes committed fixture row while
            # browser has not received the acceptance response.
            page.wait_for_function("""async () => (await (await fetch('/__tos/state')).json()).response_ready""")
            committed = state()
            assert committed['record_count'] == 1
            assert page.locator('#tos-overlay').evaluate('(e)=>e.open')
            assert page.locator('#tos-accept-btn').get_attribute('data-stanje') == 'SUBMITTING'
            page.screenshot(path=str(evidence/'write-confirmation-pending.png'))
            results['commit_before_response'] = committed
            control('release-response')
            page.wait_for_url(base + '/app')
            assert state()['records'] == committed['records']
            page.reload(wait_until='load')
            # Inspect before redirect destroys the source document's spy.
            enter(path='/app-legacy')
            page.wait_for_function('window.tosSessionVerified && tosSessionVerified()')
            assert not page.evaluate('window.__shownDialogs.includes("tos-overlay")')
            enter(path='/app-legacy?posle=app')
            page.wait_for_url(base + '/app')
            assert state()['record_count'] == 1
            results['first_accept_reload_reentry'] = {'status':'PASS','records':state()['records']}

            # Existing row survives fresh/private browser and has no duplicate.
            private = browser.new_context(service_workers='block')
            other = private.new_page()
            other.goto(base + '/__tos');other.locator('#enter-a').click()
            other.goto(base + '/app-legacy?posle=app', wait_until='load')
            other.wait_for_url(base + '/app')
            assert state()['record_count'] == 1
            private.close()
            results['private_reentry_after_accept'] = 'PASS'

            fault('insert', True)
            enter('b', '/app-legacy?posle=app')
            shown();accept()
            page.get_by_text('Prihvatanje NIJE potvrđeno. Pokušajte ponovo.', exact=True).wait_for()
            assert page.locator('#tos-overlay').evaluate('(e)=>e.open')
            assert page.locator('#tos-accept-btn').is_enabled()
            assert state()['record_count'] == 1
            page.screenshot(path=str(evidence/'insert-failed-keeps-modal.png'))
            fault('insert', False)
            page.locator('#tos-accept-btn').click()
            page.wait_for_url(base + '/app')
            assert state()['record_count'] == 2
            results['failed_write_retry'] = {'status':'PASS','records':state()['records']}

            # Distinguish status read failure from accepted=true.
            fault('select', True)
            enter('a','/app-legacy?posle=app')
            shown()
            page.get_by_text('Prihvatanje NIJE potvrđeno. Pokušajte ponovo.', exact=True).wait_for()
            assert '?posle=app' in page.url
            fault('select', False)
            page.reload(wait_until='load');page.wait_for_url(base + '/app')
            results['status_failure_blocks_return'] = 'PASS'

            # A loaded old-version page must not record acceptance for next one.
            # Use unaccepted synthetic B on its new version after resetting only
            # this owned fixture's ToS rows; previous evidence remains on disk.
            control('reset')
            enter('b','/app-legacy?posle=app');shown()
            control('next-version')
            accept()
            page.get_by_text('Verzija uslova je promenjena. Osvežite stranicu i pregledajte važeće uslove.',exact=True).wait_for()
            assert page.locator('#tos-accept-btn').is_disabled()
            assert state()['record_count'] == 0
            results['version_changes_before_click'] = 'PASS'
            # Restore same original acceptance set using explicit UI actions.
            control('reset')
            enter('a','/app-legacy?posle=app');shown();accept();page.wait_for_url(base + '/app')
            enter('b','/app-legacy?posle=app');shown();accept();page.wait_for_url(base + '/app')

            # Next version is synthetic fixture identity; old decision retained.
            control('next-version')
            enter('a','/app-legacy?posle=app')
            shown()
            assert state()['record_count'] == 2
            assert page.locator('#tos-overlay').get_attribute('data-version').endswith('-SYNTHETIC-NEXT')
            accept();page.wait_for_url(base + '/app')
            assert state()['record_count'] == 3
            results['new_version'] = {'status':'PASS','records':state()['records']}

            # Invalid restored session stays blocked, with explicit login advice.
            enter('expired','/app-legacy?posle=app')
            shown()
            page.get_by_text('Sesija nije važeća. Izaberite „Odjavi se”, pa se ponovo prijavite.', exact=True).wait_for()
            assert page.locator('#tos-accept-btn').is_disabled()
            page.screenshot(path=str(evidence/'invalid-session-login-guidance.png'))
            assert state()['record_count'] == 3
            missing = context.request.post(base + '/api/tos/accept',data={'version':state()['current_version']})
            assert missing.status == 401
            results['invalid_or_absent_session'] = {'status':'PASS','unauthenticated_http':missing.status,'count':3}

            # Actual logout through modal clears only this context's fake session.
            page.locator('#tos-overlay').get_by_role('button',name='Odjavi se',exact=True).click()
            page.wait_for_function("!localStorage.getItem('sb-czsxymueizfqrbbgqqob-auth-token')")
            page.wait_for_function('typeof openModal === "function" && !window.currentSession')
            assert state()['record_count'] == 3
            assert not page.locator('#tos-overlay').evaluate('(e)=>e.open')
            # Normal synthetic login uses actual login form, not currentSession injection.
            page.locator('#nav-cta-btn').click()
            page.locator('#login-email').fill('a@example.test')
            page.locator('#login-password').fill('SYNTHETIC_PASSWORD_ONLY')
            page.locator('#login-btn').click()
            page.wait_for_url(base + '/app')
            assert state()['record_count'] == 3
            results['logout_and_normal_login'] = 'PASS'
            results['final'] = state()
            assert results['final']['external_attempts'] == 0
        browser.close()
    (evidence/('baseline-ui.json' if baseline else 'ui-green.json')).write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding='utf8')
    (evidence/('baseline-http.json' if baseline else 'ui-http.json')).write_text(
        json.dumps(trace, ensure_ascii=False, indent=2), encoding='utf8')
    print(json.dumps(results))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default='http://127.0.0.1:61743')
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--baseline', action='store_true')
    args = parser.parse_args()
    run(args.base, args.evidence, args.baseline)
