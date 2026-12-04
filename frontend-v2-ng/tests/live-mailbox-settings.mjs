// Actual V2 DOM/controller with a loopback-only transport double.
// This is not Google/Microsoft OAuth, real Auth/DB/Storage or mailbox synchronization proof.
import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { join } from 'node:path';
const { chromium } = await import(process.env.VX_PLAYWRIGHT_MODULE || 'playwright');
import { pokreniFixture, json } from './fixtures/api-fixture.mjs';
import { kombinuj, napraviPredmete, predmetiRuta } from './fixtures/predmeti-api.mjs';
import { podesavanjaRuta, podesavanjaMock, KORISNICI, sesija, KLJUC } from './fixtures/podesavanja-api.mjs';

const CID = '11111111-2222-4333-8444-555555555555';
let configured = false, fail = 0, rows = [], held = null;
const posts = [], outside = [], pageErrors = [], screenshots = [];
const testPath = '/api/mailboxes/connections/' + CID + '/test-message';
const testSubject = 'Vindex-Test 012345abcdef';
const testText = '<img src="https://outside.invalid/image">\nObičan tekst.';
let testUsed = false, testEnabled = false;
const inboxPath = '/api/mailboxes/connections/' + CID + '/inbox-auto';
let inboxEnabled = false, inboxState = 'off', previewReadCount = 0;
const incoming = {subject: 'Mobilni test', text: 'Samo tekst <b>poruke</b>', received_at: '2026-12-04T12:00:00Z', availability: 'text'};
const inboxStatus = () => ({state: inboxState, issue: null, skipped_count: 0, last_checked_at: null});
let checks = 0;
const check = (name, value) => { assert.ok(value, name); checks++; console.log('PASS ' + name); };
function listing(query, account) {
  const providers = [
    {provider: 'gmail', configured, readonly: true, content_processing_allowed: false},
    {provider: 'microsoft', configured: false, readonly: true, content_processing_allowed: false}
  ];
  const value = {enabled: true, providers, connections: rows};
  if (testEnabled && query.get('single_test') === '1' &&
      rows.some(r => r.connection_id === CID && r.provider === 'gmail' && r.state === 'ACTIVE' && !r.sync_configured)) {
    value.single_test_connection_id = CID;
  }
  if (inboxEnabled && query.get('inbox_auto') === '1' && account.id === KORISNICI.A.id &&
      rows.some(r => r.connection_id === CID && r.state === 'ACTIVE')) value.inbox_auto_connection_id = CID;
  return value;
}
const row = () => ({ connection_id: CID, provider: 'gmail', mailbox: 'advokat@example.invalid', state: 'ACTIVE', version: 1, selection: { kind: 'label', id: 'Label_123' }, content_processing_allowed: false, source_freshness: 'UNKNOWN', sync_started: false, sync_configured: false, last_successful_check: null });
async function mailboxRoute(req, url, res) {
  if (!url.pathname.startsWith('/api/mailboxes/')) return false;
  const account = Object.values(KORISNICI).find(k => req.headers.authorization === 'Bearer ' + k.token);
  if (!account) { json(res, 401, { detail: { code: 'MAILBOX_AUTH_REQUIRED' } }); return true; }
  if (req.method === 'GET' && url.pathname === '/api/mailboxes/connections') { json(res, fail || 200, fail ? { detail: { code: 'MAILBOX_UNAVAILABLE' } } : listing(url.searchParams, account)); return true; }
  if (url.pathname === inboxPath || url.pathname === inboxPath + '/messages') {
    if (!inboxEnabled || account.id !== KORISNICI.A.id) { json(res, 403, {}); return true; }
    if (req.method === 'GET' && url.pathname === inboxPath) { json(res, 200, inboxStatus()); return true; }
    if (req.method === 'GET' && url.pathname.endsWith('/messages')) {
      previewReadCount++; json(res, 200, {messages: [incoming], next_cursor: null}); return true;
    }
  }
  if (req.method === 'GET' && url.pathname === testPath) {
    json(res, 200, {state: testUsed ? 'used' : 'ready', subject: testSubject}); return true;
  }
  if (req.method === 'POST') {
    let raw = ''; for await (const chunk of req) raw += chunk;
    posts.push({ path: url.pathname, auth: req.headers.authorization, body: raw ? JSON.parse(raw) : null });
    if (url.pathname === inboxPath) {
      assert.deepEqual(Object.keys(posts.at(-1).body), ['action']);
      const action = posts.at(-1).body.action;
      assert.ok(action === 'enable' || action === 'pause');
      inboxState = action === 'enable' ? 'active' : 'off';
      json(res, 200, inboxStatus()); return true;
    }
    if (url.pathname === testPath) {
      json(res, 200, testUsed ? {state: 'used', subject: testSubject} : {state: 'read', subject: testSubject, text: testText});
      testUsed = true; return true;
    }
    if (url.pathname === '/api/mailboxes/gmail/connect') {
      if (held) await held;
      const target = new URL('https://accounts.google.com/o/oauth2/v2/auth');
      target.search = new URLSearchParams({ client_id: 'public-fixture-client', redirect_uri: 'http://127.0.0.1:' + fixture.port + '/api/mailboxes/gmail/callback', response_type: 'code', scope: 'openid email https://www.googleapis.com/auth/gmail.readonly', state: 'a'.repeat(43), code_challenge: 'b'.repeat(43), code_challenge_method: 'S256', login_hint: 'advokat@example.invalid', response_mode: 'form_post', access_type: 'offline', prompt: 'consent', include_granted_scopes: 'false' });
      json(res, 200, { authorization_url: target.href, expires_in: 600 }); return true;
    }
    if (url.pathname === '/api/mailboxes/connections/' + CID + '/disconnect') {
      rows = [{ ...row(), state: 'REVOKED', version: 2 }];
      json(res, 200, { connection_id: CID, state: 'REVOKED', credentials_removed: true, provider_grant_revoked: false, content_processing_allowed: false }); return true;
    }
  }
  json(res, 404, { detail: { code: 'MAILBOX_NOT_FOUND' } }); return true;
}
const fixture = await pokreniFixture(kombinuj(mailboxRoute, predmetiRuta(Object.fromEntries(Object.values(KORISNICI).map(k => [k.token, { id: k.id, predmeti: napraviPredmete(k.id, 1) }]))), podesavanjaRuta(podesavanjaMock())));
let browser, ctx;
const evidence = process.env.VX_MAILBOX_SCREENSHOT_DIR;
async function shot(page, name) { if (!evidence) return; await mkdir(evidence, { recursive: true }); const path = join(evidence, name + '.png'); await page.screenshot({ path, fullPage: true }); screenshots.push(name + '.png'); }
try {
  browser = await chromium.launch({ channel: process.env.VX_BROWSER_CHANNEL || undefined });
  ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await ctx.addInitScript(([key, value]) => localStorage.setItem(key, value), [KLJUC, sesija(KORISNICI.A)]);
  await ctx.route('**/*', route => { if (new URL(route.request().url()).hostname !== '127.0.0.1') { outside.push(new URL(route.request().url()).hostname); return route.abort(); } return route.continue(); });
  const page = await ctx.newPage(); page.on('pageerror', e => pageErrors.push(e.message));
  const refresh = async () => {
    await Promise.all([page.waitForResponse(r => new URL(r.url()).pathname === '/api/mailboxes/connections' && r.request().method() === 'GET'), page.locator('#pn-mailbox-refresh').click()]);
    await page.waitForFunction(() => !document.getElementById('pn-mailbox-refresh').disabled);
  };
  await page.goto('http://127.0.0.1:' + fixture.port + '/app#/podesavanja/integracije');
  await page.locator('#pn-mailbox-status').filter({ hasText: 'Pregled je potvrđen' }).waitFor();
  check('unconfigured Gmail and Microsoft cannot connect', await page.locator('#pn-mailbox-gmail-connect').isDisabled() && await page.locator('#pn-mailbox-microsoft-connect').isDisabled());
  check('existing integrations remain informational', await page.locator('#pn-integr-lista button, #pn-integr-lista input').count() === 0);
  check('initial settings view makes no connect mutation', posts.length === 0);
  await shot(page, 'mailbox-unconfigured-desktop');
  configured = true; await refresh();
  await page.locator('#pn-mailbox-gmail-address').fill('advokat@example.invalid');
  check('Gmail existing label is proposed without silent Inbox', await page.locator('#pn-mailbox-gmail-selection').inputValue() === 'Vindex-Test');
  check('explicit selection confirmation is required', await page.locator('#pn-mailbox-gmail-connect').isDisabled());
  await page.locator('#pn-mailbox-gmail-confirm').check();
  let release; held = new Promise(resolve => { release = resolve; });
  await page.locator('#pn-mailbox-gmail-connect').focus(); await page.keyboard.press('Enter');
  await page.waitForFunction(() => document.getElementById('pn-mailbox-gmail-connect').disabled);
  await page.locator('#pn-mailbox-gmail-connect').evaluate(button => button.form.requestSubmit());
  const ack = page.waitForResponse(r => r.url().endsWith('/api/mailboxes/gmail/connect'));
  release(); held = null; await ack;
  await page.locator('#pn-mailbox-gmail-consent').waitFor();
  check('keyboard connect plus repeated submit makes exactly one request', posts.length === 1);
  assert.deepEqual(posts[0].body, { mailbox: 'advokat@example.invalid', selection: { kind: 'label', name: 'Vindex-Test', allow_processing: false } }); checks++;
  const link = page.locator('#pn-mailbox-gmail-consent');
  check('consent is explicit new-tab navigation preserving the original page', await link.getAttribute('target') === '_blank' && await link.getAttribute('rel') === 'noopener noreferrer' && new URL(page.url()).hash === '#/podesavanja/integracije');
  check('consent generation is not displayed as connected', (await page.locator('#pn-mailbox-connections li').count()) === 0 && /Veza još nije uspostavljena/.test(await page.locator('#pn-mailbox-status').innerText()));
  check('no provider URL was contacted by the browser', outside.length === 0);
  await shot(page, 'mailbox-consent-desktop');
  rows = [row()]; await refresh();
  check('server readback distinguishes linked credentials from sync and processing', /Automatska provera nije podešena/.test(await page.locator('#pn-mailbox-connections').innerText()) && /Uspešna provera sandučeta nije potvrđena/.test(await page.locator('#pn-mailbox-connections').innerText()) && /Ažurnost izvora nije poznata/.test(await page.locator('#pn-mailbox-connections').innerText()) && /Obrada sadržaja modelom ili govorom nije dozvoljena/.test(await page.locator('#pn-mailbox-connections').innerText()));
  const single = page.getByRole('button', {name: 'Jedna testna poruka', exact: true});
  check('a legacy active connection offers no one-message control', await single.count() === 0);
  testEnabled = true; await refresh();
  await single.click();
  const read = page.getByRole('button', {name: 'Pročitaj jednu testnu poruku', exact: true});
  await read.waitFor();
  check('showing the exact subject makes no read request', posts.length === 1 && await page.getByText(testSubject, {exact: true}).isVisible());
  await read.click();
  await page.getByText(testText, {exact: true}).waitFor();
  check('the explicit read uses an empty body and text stays inert', posts.length === 2 && posts[1].path === testPath &&
    Object.keys(posts[1].body).length === 0 && await page.locator('#pn-mailbox-connections img').count() === 0);
  await page.getByRole('button', {name: 'Sakrij poruku', exact: true}).click();
  await single.click();
  await page.getByText('Jednokratno čitanje je iskorišćeno.', {exact: true}).waitFor();
  check('spent test cannot render or fetch email again', !(await page.locator('#pn-mailbox-connections').innerText()).includes(testText) &&
    await read.count() === 0 && posts.length === 2);
  rows = [{ ...row(), sync_configured: true, sync_started: true, last_successful_check: '2026-12-03T12:00:00.123456+00:00' }]; await refresh();
  check('past check and configured sync never become a fabricated current heartbeat', /Automatska provera je podešena/.test(await page.locator('#pn-mailbox-connections').innerText()) && /Poslednja uspešna provera \(UTC\): 2026-12-03/.test(await page.locator('#pn-mailbox-connections').innerText()) && /Ažurnost izvora nije poznata/.test(await page.locator('#pn-mailbox-connections').innerText()));
  await Promise.all([page.waitForResponse(r => new URL(r.url()).pathname === '/api/mailboxes/connections' && r.request().method() === 'GET'), page.getByRole('button', { name: 'Ukloni vezu iz Vindexa', exact: true }).click()]);
  await page.locator('#pn-mailbox-status').filter({ hasText: 'Saglasnost kod provajdera nije opozvana' }).waitFor();
  check('disconnect has no payload or invented provider revoke', posts.length === 3 && posts[2].body === null && /Veza je uklonjena/.test(await page.locator('#pn-mailbox-connections').innerText()));
  fail = 403; await refresh();
  check('permission failure clears old mailbox content and disables connect', !/advokat@example.invalid/.test(await page.locator('#pn-mailbox-connections').innerText()) && await page.locator('#pn-mailbox-gmail-connect').isDisabled() && /Pristup nije potvrđen/.test(await page.locator('#pn-mailbox-status').innerText()));
  fail = 0; rows = []; await refresh();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator('#nav').waitFor({ state: 'hidden' });
  await page.locator('#pn-mailbox-gmail-address').fill('advokat@example.invalid'); await page.locator('#pn-mailbox-gmail-confirm').check();
  check('390px page has no horizontal overflow', await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.locator('#pn-mailbox-gmail-connect').scrollIntoViewIfNeeded();
  check('390px connect control is in the viewport and unobscured after navigation closes', await page.locator('#pn-mailbox-gmail-connect').evaluate(button => {
    const box = button.getBoundingClientRect();
    return box.x >= 0 && box.y >= 0 && box.right <= innerWidth && box.bottom <= innerHeight && box.height >= 24 && document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2) === button;
  }));
  await shot(page, 'mailbox-mobile');
  const before = fixture.zahtevi.filter(r => r.putanja === '/api/mailboxes/connections').length;
  await page.evaluate(([key, value]) => { localStorage.setItem(key, value); dispatchEvent(new Event('focus')); }, [KLJUC, sesija(KORISNICI.B)]);
  await page.waitForFunction(() => document.getElementById('pn-mailbox-gmail-address').value === '' && !document.getElementById('pn-mailbox-refresh').disabled);
  check('session replacement clears input and requires a new explicit confirmation', !(await page.locator('#pn-mailbox-gmail-confirm').isChecked()) && await page.locator('#pn-mailbox-gmail-connect').isDisabled());
  check('new session obtains its own owner list', fixture.zahtevi.filter(r => r.putanja === '/api/mailboxes/connections').length > before && fixture.zahtevi.filter(r => r.putanja === '/api/mailboxes/connections').at(-1).auth === 'Bearer ' + KORISNICI.B.token);
  check('no provider egress, page script errors or unintended mutations', outside.length === 0 && pageErrors.length === 0 && posts.length === 3);
  rows = [row()]; inboxEnabled = true; await refresh();
  const inbox = page.getByRole('region', {name: 'Automatsko čitanje Gmaila'});
  check('automatic inbox panel only appears for its authorized account', await inbox.count() === 0);
  await page.evaluate(([key, value]) => { localStorage.setItem(key, value); dispatchEvent(new Event('focus')); }, [KLJUC, sesija(KORISNICI.A)]);
  await inbox.getByText('Automatsko čitanje je isključeno.', {exact: true}).waitFor();
  check('opening settings checks configuration without reading private previews', previewReadCount === 0 && posts.length === 3);
  await inbox.getByRole('button', {name: 'Uključi automatsko čitanje'}).click();
  await inbox.getByText(/Prva provera još nije potvrđena/).waitFor();
  check('background reading requires exactly one affirmative operator action', posts.length === 4 &&
    posts.at(-1).body.action === 'enable' && previewReadCount === 0);
  await inbox.getByRole('button', {name: 'Prikaži primljene poruke'}).click();
  await inbox.getByText(incoming.text, {exact: true}).waitFor();
  check('explicit saved preview is inert in mobile DOM', await inbox.locator('b, img, iframe').count() === 0 && previewReadCount === 1);
  await inbox.getByRole('button', {name: 'Sakrij preglede'}).click();
  check('hidden previews clear private text', await inbox.getByText(incoming.text, {exact:true}).count() === 0);
  await inbox.getByRole('button',{name:'Pauziraj čitanje'}).click();
  await inbox.getByText(/briše sačuvane preglede/).waitFor();
  check('pause discloses deletion before mutation', posts.length === 4);
  await inbox.getByRole('button',{name:'Potvrdi pauzu i obriši preglede'}).click();
  await inbox.getByText('Automatsko čitanje je isključeno.', {exact:true}).waitFor();
  check('paused mailbox is closed, unrequested reading and other mutations stay zero', posts.length === 5 &&
    posts.at(-1).body.action === 'pause' && previewReadCount === 1 && outside.length === 0 && pageErrors.length === 0);
  console.log(JSON.stringify({ scenario: 'mailbox-settings-ui', evidence_class: 'REAL_DOM_SYNTHETIC_TRANSPORT_NOT_REAL_OAUTH_AUTH_DB', checks, screenshots, provider_requests: outside.length, mutations: posts.length }));
} finally {
  try { if (ctx) await ctx.close(); }
  finally {
    try { if (browser) await browser.close(); }
    finally {
      await fixture.zatvori();
      console.log(JSON.stringify({ scope: 'mailbox-settings-ui', node_pid: process.pid, loopback_port: fixture.port, own_browser_and_fixture_closed: true }));
    }
  }
}
