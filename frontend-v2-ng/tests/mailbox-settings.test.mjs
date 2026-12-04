// Offline settings/controller contract only. No real Auth, DB, OAuth or mail proof.
import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { readFile } from 'node:fs/promises';

const source = await readFile(new URL('../src/podesavanja-mailboxes.js', import.meta.url), 'utf8');
const CID = '11111111-2222-4333-8444-555555555555';
const clone = v => JSON.parse(JSON.stringify(v));
function list(configured = true, rows = []) {
  return { enabled: true, providers: [{ provider: 'gmail', configured, readonly: true, content_processing_allowed: false }, { provider: 'microsoft', configured: false, readonly: true, content_processing_allowed: false }], connections: rows };
}
function connection() { return { connection_id: CID, provider: 'gmail', mailbox: 'advokat@example.invalid', state: 'ACTIVE', version: 1, selection: { kind: 'label', id: 'Label_123' }, content_processing_allowed: false, source_freshness: 'UNKNOWN', sync_started: false, sync_configured: false, last_successful_check: null }; }
function consent(provider = 'gmail', origin = 'https://vindex.example.invalid') {
  const u = new URL(provider === 'gmail' ? 'https://accounts.google.com/o/oauth2/v2/auth' : 'https://login.microsoftonline.com/common/oauth2/v2.0/authorize');
  const q = { client_id: 'public-fixture-client', redirect_uri: origin + '/api/mailboxes/' + provider + '/callback', response_type: 'code', scope: provider === 'gmail' ? 'openid email https://www.googleapis.com/auth/gmail.readonly' : 'https://graph.microsoft.com/Mail.Read openid email offline_access', state: 'a'.repeat(43), code_challenge: 'b'.repeat(43), code_challenge_method: 'S256', login_hint: 'advokat@example.invalid', prompt: provider === 'gmail' ? 'consent' : 'select_account' };
  if (provider === 'gmail') Object.assign(q, { response_mode: 'form_post', access_type: 'offline', include_granted_scopes: 'false' }); else q.response_mode = 'query';
  u.search = new URLSearchParams(q); return { authorization_url: u.href, expires_in: 600 };
}
class Element {
  constructor(tag, doc) { this.tagName = tag.toUpperCase(); this.doc = doc; this.children = []; this.attributes = {}; this.listeners = {}; this.dataset = {}; this.hidden = false; this.disabled = false; this.value = ''; this.checked = false; this._text = ''; }
  set id(v) { this._id = v; this.doc.ids.set(v, this); } get id() { return this._id; }
  set textContent(v) { this._text = v; this.children = []; } get textContent() { return this._text + this.children.map(c => c.textContent).join(''); }
  appendChild(n) { this.children.push(n); n.parent = this; return n; }
  replaceChildren(...nodes) { this._text = ''; this.children = nodes; }
  setAttribute(k, v) { this.attributes[k] = v; } removeAttribute(k) { delete this.attributes[k]; if (k === 'href') this.href = ''; } getAttribute(k) { return this.attributes[k] ?? null; }
  addEventListener(k, f) { (this.listeners[k] ||= []).push(f); }
  querySelectorAll(selector) { return this.children.flatMap(c => [ ...(selector === 'button' && c.tagName === 'BUTTON' ? [c] : []), ...c.querySelectorAll(selector) ]); }
  async emit(type) { const e = { prevented: false, preventDefault() { this.prevented = true; } }; for (const f of this.listeners[type] || []) await f(e); if (type === 'click' && this.onclick) this.onclick(e); return e; }
}
function environment() {
  const events = {};
  const doc = { ids: new Map(), hidden: false,
    addEventListener(name, handler) { events[name] = handler; },
    removeEventListener(name) { delete events[name]; }, createElement(tag) { return new Element(tag, this); }, getElementById(id) { return this.ids.get(id) || null; } };
  const host = doc.createElement('div'); host.id = 'pn-mailboxes';
  const timers = new Map(), callbacks = {}, calls = []; let seq = 0, token = 'fixture-session-A', user = 'A', listener;
  const session = { STANJA: { PRIJAVLJEN: 'signed-in' }, stanje: () => ({ stanje: user ? 'signed-in' : 'signed-out', korisnik: user }), token: () => token, naPromenu(f) { listener = f; return () => { listener = null; }; } };
  const queue = [];
  const api = Object.fromEntries(['get', 'send'].map(method => [method, async (path, options) => { calls.push({ method, path, options }); assert.ok(queue.length, 'unexpected API call'); return await queue.shift()(); }]));
  const root = { document: doc, location: { hash: '#/podesavanja/integracije', origin: 'https://vindex.example.invalid' }, AbortController, setTimeout(fn, ms) { const id = ++seq; timers.set(id, { fn, ms }); return id; }, clearTimeout(id) { timers.delete(id); }, addEventListener(k, f) { callbacks[k] = f; }, removeEventListener(k) { delete callbacks[k]; } };
  vm.runInNewContext(source, { window: root, URL, Set, Date, Object, Array, Number });
  const controller = root.VxPodesavanjaSekcije.integracije({ sesija: session, api });
  const get = id => doc.getElementById('pn-mailbox-' + id);
  const flush = async () => { for (let i = 0; i < 12; i++) await Promise.resolve(); };
  return { root, host, calls, queue, controller, get, flush,
    hide() { doc.hidden = true; events.visibilitychange(); },
    show() { doc.hidden = false; events.visibilitychange(); },
    pagehide() { callbacks.pagehide(); },
    routeAway() { root.location.hash = '#/predmeti'; callbacks.hashchange(); },
    pure: root.VxMailboxSettings, timers,
    reply(value, status = 200) { queue.push(async () => ({ ok: status === 200, status, podaci: value })); },
    defer() { let resolve; const promise = new Promise(r => { resolve = r; }); queue.push(() => promise); return resolve; },
    async open(value = list()) { this.reply(value); controller.otvori(); await flush(); },
    async form() { get('gmail-address').value = 'advokat@example.invalid'; get('gmail-confirm').checked = true; await get('gmail-address').emit('input'); },
    async rotate(newUser = 'A', notify = true) { user = newUser; token = 'fixture-session-' + newUser + '-rotated'; if (notify) listener({}, {}); await flush(); },
    close() { controller.zaustavi(); assert.equal(timers.size, 0); }
  };
}

test('listing accepts the explicit unknown/not-started contract; rejects extra/private, partial and contradictory data', () => {
  const e = environment(); assert.equal(e.pure.validListing(list(true, [connection()])), true);
  for (const mutate of [x => x.providers.pop(), x => x.providers[1] = clone(x.providers[0]), x => x.connections.push(connection(), connection()), x => x.secret = 'must-not-render', x => x.connections.push({ ...connection(), source_freshness: 'CURRENT' }), x => x.connections.push({ ...connection(), sync_started: true }), x => x.connections.push({ ...connection(), content_processing_allowed: true }), x => x.connections.push({ ...connection(), mailbox: '<script>@example.invalid' })]) { const x = list(); mutate(x); assert.equal(e.pure.validListing(x), false); }
  e.close();
});
test('selection has no implicit Inbox and Gmail name differs from Microsoft canonical ID', () => {
  const e = environment();
  assert.deepEqual(clone(e.pure.selection('gmail', 'Vindex-Test')), { kind: 'label', name: 'Vindex-Test', allow_processing: false });
  assert.equal(e.pure.selection('gmail', ' Vindex-Test'), null); assert.equal(e.pure.selection('gmail', 'Vindex\nTest'), null);
  assert.equal(e.pure.selection('microsoft', ''), null); assert.equal(e.pure.selection('microsoft', 'folder/id'), null);
  for (const alias of ['archive', 'clutter', 'conflicts', 'conversationhistory', 'deleteditems', 'drafts', 'inbox', 'junkemail', 'localfailures', 'msgfolderroot', 'outbox', 'recoverableitemsdeletions', 'scheduled', 'searchfolders', 'sentitems', 'serverfailures', 'syncissues']) assert.equal(e.pure.selection('microsoft', alias.toUpperCase()), null);
  assert.deepEqual(clone(e.pure.selection('microsoft', 'AQMk_abc==')), { kind: 'folder', id: 'AQMk_abc==', allow_processing: false }); e.close();
});
test('an earlier successful check is distinct from configured polling and current freshness', () => {
  const e = environment(), checked = { ...connection(), sync_started: true, last_successful_check: '2026-12-03T12:00:00.123456+00:00' };
  assert.equal(e.pure.validListing(list(true, [checked])), true);
  assert.equal(e.pure.validListing(list(true, [{ ...checked, sync_configured: true }])), true);
  for (const changed of [{ ...checked, last_successful_check: null }, { ...checked, source_freshness: 'CURRENT' }, { ...checked, last_successful_check: 'not-a-date' }, { ...checked, last_successful_check: '2026-02-31T12:00:00Z' }, { ...checked, sync_configured: 'true' }]) assert.equal(e.pure.validListing(list(true, [changed])), false);
  e.close();
});
for (const provider of ['gmail', 'microsoft']) test(provider + ' consent uses the exact provider, scopes and same-origin callback', () => {
  const e = environment(), good = consent(provider), parse = v => e.pure.safeConsentUrl(provider, v, e.root.location.origin, 'advokat@example.invalid');
  assert.equal(parse(good), good.authorization_url);
  const edits = [u => u.hostname = 'attacker.invalid', u => u.protocol = 'http:', u => u.pathname += '/extra', u => u.searchParams.set('redirect_uri', 'https://attacker.invalid/api/mailboxes/' + provider + '/callback'), u => u.searchParams.set('scope', 'https://mail.google.com/'), u => u.searchParams.append('state', 'c'.repeat(43)), u => u.searchParams.set('code_challenge_method', 'plain'), u => u.searchParams.set('login_hint', 'other@example.invalid'), u => u.searchParams.set('access_token', 'not-allowed'), u => u.hash = '#fragment'];
  edits.push(u => u.searchParams.delete('response_mode'), u => u.searchParams.set('response_mode', provider === 'gmail' ? 'query' : 'fragment'));
  if (provider === 'gmail') {
    const read = 'https://www.googleapis.com/auth/gmail.readonly', email = 'https://www.googleapis.com/auth/userinfo.email';
    const alias = new URL(good.authorization_url);
    alias.searchParams.set('scope', [read, email, 'openid'].join(' '));
    assert.equal(parse({ ...good, authorization_url: alias.href }), alias.href);
    edits.push(u => u.searchParams.set('response_mode', 'fragment'));
    for (const scopes of [[read], ['email', read], ['openid', read], ['openid', 'email'], ['email|' + read + '|openid'], ['openid', 'email', email, read], ['openid', 'email', 'profile', read], ['openid', 'email', read, 'https://www.googleapis.com/auth/gmail.modify']]) {
      edits.push(u => u.searchParams.set('scope', scopes.join(' ')));
    }
  }
  for (const edit of edits) { const u = new URL(good.authorization_url); edit(u); assert.equal(parse({ authorization_url: u.href, expires_in: 600 }), null); }
  assert.equal(parse({ ...good, expires_in: 3600 }), null); assert.equal(parse({ ...good, credential: 'no' }), null); e.close();
});
test('initial and unconfigured UI never offers an enabled connect control or claims mail synchronization', async () => {
  const e = environment(); assert.equal(e.calls.length, 0); assert.equal(e.get('gmail-connect').disabled, true);
  await e.open(list(false)); await e.form(); assert.equal(e.get('gmail-connect').disabled, true); assert.equal(e.get('microsoft-connect').disabled, true);
  assert.match(e.host.textContent, /ne pokreće čitanje poruka/); assert.match(e.host.textContent, /ne sužava samu OAuth dozvolu/); assert.match(e.get('gmail-state').textContent, /nije podešeno/); e.close();
});
test('explicit confirmed submit sends only mailbox and selection, offers a new-tab link, never marks connected', async () => {
  const e = environment(); await e.open(); await e.form(); assert.equal(e.get('gmail-connect').disabled, false);
  e.reply(consent()); await e.get('gmail-connect').parent.emit('submit');
  const call = e.calls[1]; assert.equal(call.path, '/api/mailboxes/gmail/connect'); assert.equal(call.options.token, 'fixture-session-A');
  assert.deepEqual(clone(call.options.telo), { mailbox: 'advokat@example.invalid', selection: { kind: 'label', name: 'Vindex-Test', allow_processing: false } });
  const link = e.get('gmail-consent'); assert.equal(link.hidden, false); assert.equal(link.target, '_blank'); assert.equal(link.rel, 'noopener noreferrer'); assert.match(e.get('status').textContent, /Veza još nije uspostavljena/); assert.equal(e.get('connections').children.length, 0);
  await e.get('gmail-selection').emit('input'); assert.equal(link.hidden, true); assert.equal(link.href, ''); e.close();
});
test('in-flight double submit is one request and an invalid authorization URL is never offered', async () => {
  const e = environment(); await e.open(); await e.form(); const resolve = e.defer();
  const first = e.get('gmail-connect').parent.emit('submit'); await e.flush(); await e.get('gmail-connect').parent.emit('submit'); assert.equal(e.calls.length, 2);
  resolve({ ok: true, status: 200, podaci: { authorization_url: 'javascript:alert(1)', expires_in: 600 } }); await first;
  assert.equal(e.get('gmail-consent').hidden, true); assert.match(e.get('status').textContent, /nije potvrdio bezbedan/); assert.equal(e.get('gmail-connect').disabled, true); e.close();
});
test('403 and malformed list clear previously visible mailbox names instead of rendering an empty success', async () => {
  const e = environment(); await e.open(list(true, [connection()])); assert.match(e.get('connections').textContent, /advokat@example.invalid/);
  e.reply({}, 403); await e.get('refresh').emit('click'); await e.flush(); assert.equal(e.get('connections').textContent, ''); assert.match(e.get('status').textContent, /Pristup nije potvrđen/);
  e.reply({ ...list(), complete: false }); await e.get('refresh').emit('click'); await e.flush(); assert.equal(e.get('connections').textContent, ''); assert.match(e.get('status').textContent, /nije potvrđeno/); assert.equal(e.get('gmail-connect').disabled, true); e.close();
});
test('same-user token rotation invalidates old consent and stale delayed responses cannot render another account', async () => {
  const e = environment(); await e.open(); await e.form(); const resolve = e.defer(); const submitted = e.get('gmail-connect').parent.emit('submit');
  e.reply(list(false)); await e.rotate('B'); assert.equal(e.calls[2].options.token, 'fixture-session-B-rotated');
  resolve({ ok: true, status: 200, podaci: consent() }); await submitted; assert.equal(e.get('gmail-consent').hidden, true); assert.equal(e.get('gmail-address').value, ''); assert.equal(e.get('connections').textContent, '');
  e.reply(list()); await e.rotate('B'); assert.equal(e.get('gmail-confirm').checked, false); assert.equal(e.get('gmail-connect').disabled, true); e.close();
});
test('unannounced token change and close discard delayed results and abort their own request', async () => {
  const e = environment(); const resolve = e.defer(); e.controller.otvori(); await e.flush(); const pending = e.calls[0];
  await e.rotate('B', false); resolve({ ok: true, status: 200, podaci: list(true, [connection()]) }); await e.flush();
  assert.equal(e.get('connections').textContent, ''); assert.equal(e.get('gmail-connect').disabled, true);
  const resolve2 = e.defer(); e.get('refresh').emit('click'); await e.flush(); e.controller.zatvori(); assert.equal(e.calls[1].options.signal.aborted, true);
  resolve2({ ok: true, status: 200, podaci: list(true, [connection()]) }); await e.flush(); assert.equal(e.get('connections').textContent, ''); assert.equal(pending.options.signal.aborted, true); e.close();
});
test('disconnect is explicit, body-free, current owner readback; it does not claim provider grant revocation', async () => {
  const e = environment(); await e.open(list(true, [connection()]));
  e.reply({ connection_id: CID, state: 'REVOKED', credentials_removed: true, provider_grant_revoked: false, content_processing_allowed: false }); e.reply(list(true, [{ ...connection(), state: 'REVOKED', version: 2 }]));
  await e.get('connections').querySelectorAll('button')[0].emit('click');
  assert.equal(e.calls[1].path, '/api/mailboxes/connections/' + CID + '/disconnect'); assert.equal(e.calls[1].options.telo, undefined); assert.equal(e.calls[2].path, '/api/mailboxes/connections'); assert.match(e.get('status').textContent, /Saglasnost kod provajdera nije opozvana/); assert.equal(e.get('connections').querySelectorAll('button').length, 0); e.close();
});
test('connection URL expires locally and a changed route cannot navigate to the old consent', async () => {
  const e = environment(); await e.open(); await e.form(); e.reply(consent()); await e.get('gmail-connect').parent.emit('submit');
  const link = e.get('gmail-consent'); const expire = [...e.timers.values()].find(t => t.ms === 600000); assert.ok(expire); expire.fn(); assert.equal(link.hidden, true); assert.equal(link.href, '');
  e.reply(consent()); await e.get('gmail-connect').parent.emit('submit'); e.root.location.hash = '#/predmeti';
  const event = await link.emit('click'); assert.equal(event.prevented, true); assert.equal(link.hidden, true); e.close();
});
test('request deadline aborts and fails closed without retry or optimistic connected content', async () => {
  const e = environment(); const resolve = e.defer(); e.controller.otvori(); await e.flush();
  const deadline = [...e.timers.values()].find(t => t.ms === 12000); assert.ok(deadline); deadline.fn();
  resolve({ ok: true, status: 200, podaci: list(true, [connection()]) }); await e.flush();
  assert.equal(e.calls.length, 1); assert.equal(e.calls[0].options.signal.aborted, true); assert.equal(e.get('connections').textContent, ''); assert.equal(e.get('gmail-connect').disabled, true); assert.match(e.get('status').textContent, /nije potvrđeno/); e.close();
});
test('logout during pending connect clears only owned context and cannot create a late navigation link', async () => {
  const e = environment(); await e.open(); await e.form(); const resolve = e.defer(); const submitted = e.get('gmail-connect').parent.emit('submit');
  await e.rotate(null); assert.equal(e.calls.length, 2); assert.equal(e.calls[1].options.signal.aborted, true);
  resolve({ ok: true, status: 200, podaci: consent() }); await submitted;
  assert.equal(e.get('gmail-consent').hidden, true); assert.equal(e.get('gmail-address').value, ''); assert.equal(e.get('gmail-connect').disabled, true); assert.equal(e.get('connections').textContent, ''); e.close();
});

const trialSubject = 'Vindex-Test a1b2c3d4e5f6';
const trialListing = () => ({...list(true, [connection()]), single_test_connection_id: CID});
const openTrial = 'Jedna testna poruka', readTrial = 'Pročitaj jednu testnu poruku';
const action = (e, label) => e.get('connections').querySelectorAll('button').find(b => b.textContent === label);
async function ready(e) {
  await e.open(trialListing());
  e.reply({state: 'ready', subject: trialSubject});
  await action(e, openTrial).emit('click');
}

test('only an explicit click on an active Gmail connection may show directions; reading needs a second click', async () => {
  const e = environment();
  await e.open(trialListing());
  assert.equal(e.calls.length, 1); assert.deepEqual(clone(e.calls[0].options.parametri), {single_test: '1', inbox_auto: '1'});
  const endpoint = '/api/mailboxes/connections/' + CID + '/test-message';
  assert.ok(!action(e, readTrial));
  e.reply({state: 'ready', subject: trialSubject}); await action(e, openTrial).emit('click');
  assert.equal(e.calls.at(-1).method, 'get'); assert.equal(e.calls.at(-1).path, endpoint);
  assert.match(e.get('connections').textContent, /Vindex-Test a1b2c3d4e5f6/);
  const resolve = e.defer(), button = action(e, readTrial), first = button.emit('click');
  await e.flush(); await button.emit('click');
  assert.equal(e.calls.length, 3); assert.equal(e.calls.at(-1).method, 'send');
  assert.equal(e.calls.at(-1).path, endpoint); assert.deepEqual(clone(e.calls.at(-1).options.telo), {});
  const body = '<img src=outside onerror=alert(1)>\nTekst probe';
  resolve({ok: true, status: 200, podaci: {state: 'read', subject: trialSubject, text: body}});
  await first;
  const panelText = e.get('connections').textContent;
  assert.ok(panelText.includes(body)); assert.match(panelText, /Testna poruka je pročitana/);
  assert.ok(!action(e, readTrial));
  await action(e, 'Sakrij poruku').emit('click');
  assert.ok(!e.get('connections').textContent.includes(body));
  e.reply({state: 'used', subject: trialSubject}); await action(e, openTrial).emit('click');
  assert.match(e.get('connections').textContent, /iskorišćeno/);
  assert.ok(!action(e, readTrial)); assert.equal(e.calls.filter(x => x.method === 'send').length, 1);
  e.close();
});

test('the server must identify exactly one eligible row for the single-message control', async () => {
  const e = environment(), other = {...connection(), connection_id: '02222222-2222-4333-8444-555555555555'};
  await e.open(list(true, [connection(), other]));
  assert.ok(!action(e, openTrial)); assert.equal(e.get('connections').children.length, 2);
  await e.open({...list(true, [other, connection()]), single_test_connection_id: CID});
  const [first, second] = e.get('connections').children;
  assert.ok(!first.querySelectorAll('button').some(b => b.textContent === openTrial));
  assert.ok(second.querySelectorAll('button').some(b => b.textContent === openTrial));
  for (const id of [null, 1, 'different', other.connection_id]) {
    assert.equal(e.pure.validListing({...list(true, [connection()]), single_test_connection_id: id}), false);
  }
  for (const row of [{...connection(), state: 'REVOKED'}, {...connection(), sync_configured: true},
    {...connection(), provider: 'microsoft', selection: {kind: 'folder', id: 'example'}}]) {
    assert.equal(e.pure.validListing({...list(true, [row]), single_test_connection_id: CID}), false);
  }
  assert.ok(e.calls.every(x => x.method === 'get')); e.close();
});

test('unavailable or polling connections offer no test-message actions', async () => {
  const e = environment();
  for (const c of [{...connection(), state: 'REVOKED'}, {...connection(), sync_configured: true},
    {...connection(), provider: 'microsoft', selection: {kind: 'folder', id: 'Folder_123'}}]) {
    await e.open(list(true, [c])); assert.ok(!action(e, openTrial)); assert.ok(!action(e, readTrial));
  }
  assert.ok(e.calls.every(x => x.method === 'get')); e.close();
});

test('empty, ambiguous and unsupported selections explain how to fix the test without retrying it', async () => {
  const e = environment(); await ready(e);
  for (const [state, explanation] of [['waiting', /još nije pronađena/], ['ambiguous', /Više poruka/], ['unsupported', /bez priloga i potpisa/]]) {
    const before = e.calls.length;
    e.reply({state, subject: trialSubject}); await action(e, readTrial).emit('click');
    assert.match(e.get('connections').textContent, explanation);
    assert.equal(e.calls.length, before + 1); assert.ok(action(e, readTrial));
  }
  e.close();
});

test('malformed status, changed subject and unusable read receipts never display sender data', async () => {
  for (const bad of [{state: 'used', subject: trialSubject, text: 'private-fixture'},
    {state: 'read', subject: trialSubject + '\n', text: 'private-fixture'},
    {state: 'read', subject: 'Vindex-Test 0123456789ab', text: 'private-fixture'},
    {state: 'read', subject: trialSubject, text: 'private-fixture'.repeat(1024)}, null]) {
    const e = environment(); await ready(e);
    e.reply(bad); await action(e, readTrial).emit('click');
    assert.match(e.get('connections').textContent, /Ishod čitanja nije potvrđen/);
    assert.doesNotMatch(e.get('connections').textContent, /private-fixture|Testna poruka je pročitana/);
    assert.ok(!action(e, readTrial)); e.close();
  }
  const e = environment(); await e.open(trialListing());
  e.reply({state: 'ready', subject: trialSubject, text: 'private-fixture'});
  await action(e, openTrial).emit('click');
  assert.ok(!action(e, readTrial)); assert.match(e.get('connections').textContent, /Status probe nije potvrđen/);
  assert.doesNotMatch(e.get('connections').textContent, /private-fixture/); e.close();
});

test('a failed read does not claim success and no pending text survives session, visibility or route changes', async () => {
  const failed = environment(); await ready(failed); failed.reply(null, 503);
  await action(failed, readTrial).emit('click');
  assert.match(failed.get('status').textContent, /Ishod čitanja nije potvrđen/); failed.close();
  for (const change of ['hide', 'pagehide', 'routeAway', 'rotate']) {
    const e = environment(); await ready(e);
    const finish = e.defer(), submitted = action(e, readTrial).emit('click');
    if (change === 'rotate') { e.reply(list()); await e.rotate('B'); } else e[change]();
    finish({ok: true, status: 200, podaci: {state: 'read', subject: trialSubject, text: 'private-fixture'}});
    await submitted;
    assert.doesNotMatch(e.get('connections').textContent, /private-fixture|Testna poruka je pročitana/);
    assert.equal(e.calls.filter(x => x.method === 'send').length, 1); e.close();
  }
});

test('leaving the tab clears a displayed message and returning never reloads its body', async () => {
  const e = environment(); await ready(e);
  e.reply({state: 'read', subject: trialSubject, text: 'jednokratni sadržaj'});
  await action(e, readTrial).emit('click');
  assert.match(e.get('connections').textContent, /jednokratni sadržaj/);
  e.hide(); e.show();
  assert.doesNotMatch(e.get('connections').textContent, /jednokratni sadržaj/);
  assert.ok(!action(e, readTrial)); assert.equal(e.calls.length, 3);
  e.close();
});

const inboxListing = (value = connection()) => ({...list(true, [value]), inbox_auto_connection_id: CID});
const inboxState = (state, issue = null) => ({state, issue, last_checked_at: null, skipped_count: 0});
const inboxEndpoint = '/api/mailboxes/connections/' + CID + '/inbox-auto';
const inboxButton = (e, text) => e.get('inbox').querySelectorAll('button').find(b => b.textContent === text);
const exampleMail = {subject: 'A & B', text: '<b>Običan tekst</b>', received_at: '2026-12-04T12:00:00Z', availability: 'text'};
async function openInbox(e, value, listing = inboxListing()) {
  e.reply(listing); e.reply(value); e.controller.otvori(); await e.flush();
}
test('automatic Inbox controls require an explicit capability; opening status never fetches mail text', async () => {
  const e = environment(); await e.open(trialListing()); assert.ok(e.get('inbox').hidden);
  assert.equal(e.calls.length, 1);
  assert.equal(e.pure.validListing({...inboxListing(), single_test_connection_id: CID}), true);
  for (const bad of [null, 1, '22222222-3333-4444-aaaa-444444444444']) {
    assert.equal(e.pure.validListing({...inboxListing(), inbox_auto_connection_id: bad}), false);
  }
  await openInbox(e, inboxState('off'));
  assert.ok(!e.get('inbox').hidden); assert.ok(inboxButton(e, 'Uključi automatsko čitanje'));
  assert.ok(!inboxButton(e, 'Prikaži primljene poruke')); assert.equal(e.calls.at(-1).path, inboxEndpoint);
  assert.deepEqual(clone(e.calls.at(-2).options.parametri), {single_test: '1', inbox_auto: '1'});
  const done = e.defer(), enable = inboxButton(e, 'Uključi automatsko čitanje');
  const firstClick = enable.emit('click'); await enable.emit('click');
  assert.equal(e.calls.filter(c => c.method === 'send').length, 1);
  assert.equal(e.calls.at(-1).path, inboxEndpoint); assert.deepEqual(clone(e.calls.at(-1).options.telo), {action: 'enable'});
  assert.doesNotMatch(e.get('inbox').textContent, /čitanje je uključeno/);
  done({ok:true, status:200, podaci:inboxState('active')}); await firstClick;
  assert.match(e.get('inbox').textContent, /Prva provera još nije potvrđena/);
  assert.ok(inboxButton(e, 'Prikaži primljene poruke'));
  assert.ok(!e.calls.some(c=>c.path.endsWith('/messages'))); e.close();
});

test('previews are fetched only on owner clicks, paged by server cursor, rendered as inert text, then cleared', async()=>{
  const e=environment(); await openInbox(e, {...inboxState('active'), last_checked_at:'2026-12-04T13:00:00+00:00'});
  assert.match(e.get('inbox').textContent, /Poslednja uspešna provera/);
  e.reply({messages:[exampleMail], next_cursor:'2026-12-04T12:00:00Z_fixture'});
  await inboxButton(e,'Prikaži primljene poruke').emit('click');
  assert.equal(e.calls.at(-1).path,inboxEndpoint+'/messages'); assert.equal(e.calls.at(-1).options.parametri,undefined);
  assert.ok(e.get('inbox').textContent.includes(exampleMail.text));
  e.reply({messages:[{...exampleMail,subject:'Ograničen tekst',text:'deo',availability:'limited'},
    {...exampleMail,subject:'Bez teksta',text:'',availability:'unavailable'}],next_cursor:null});
  await inboxButton(e,'Starije poruke').emit('click');
  assert.deepEqual(clone(e.calls.at(-1).options.parametri), {cursor:'2026-12-04T12:00:00Z_fixture'});
  assert.ok(!e.get('inbox').textContent.includes(exampleMail.text)); assert.match(e.get('inbox').textContent,/Dostupan je deo teksta/);
  assert.match(e.get('inbox').textContent,/Tekst ove poruke nije dostupan/); assert.ok(!inboxButton(e,'Starije poruke'));
  const n=e.calls.length; e.hide(); e.show(); assert.equal(e.calls.length,n);
  assert.doesNotMatch(e.get('inbox').textContent,/Ograničen tekst|Bez teksta|Sakrij preglede/); e.close();
});

test('pause clearly discloses purge, can be cancelled, and only a confirmed action changes state', async()=>{
  const e=environment(); await openInbox(e,{...inboxState('needs_attention','history_gap'),skipped_count:2});
  assert.match(e.get('inbox').textContent,/potpun zapis promena/);
  e.reply({messages:[exampleMail],next_cursor:null}); await inboxButton(e,'Prikaži primljene poruke').emit('click');
  const requests=e.calls.length; await inboxButton(e,'Pauziraj čitanje').emit('click');
  assert.match(e.get('inbox').textContent,/briše sačuvane preglede/);
  assert.ok(!e.get('inbox').textContent.includes(exampleMail.text));
  await inboxButton(e,'Odustani').emit('click'); assert.equal(e.calls.length,requests);
  await inboxButton(e,'Pauziraj čitanje').emit('click'); e.reply(inboxState('off'));
  await inboxButton(e,'Potvrdi pauzu i obriši preglede').emit('click');
  assert.deepEqual(clone(e.calls.at(-1).options.telo),{action:'pause'});
  assert.match(e.get('inbox').textContent,/čitanje je isključeno/); assert.ok(!inboxButton(e,'Prikaži primljene poruke'));
  assert.equal(e.calls.filter(c=>c.method==='send').length,1); e.close();
});

test('late or malformed saved previews cannot expose email after tab, route, account or session changes',async()=>{
  for(const change of ['hide','pagehide','routeAway','rotate']) {
    const e=environment(); await openInbox(e,inboxState('active'));
    const finish=e.defer(); const req=inboxButton(e,'Prikaži primljene poruke').emit('click');
    if(change==='rotate'){e.reply(list());await e.rotate('B');} else { e[change](); if(change==='hide')e.show(); }
    finish({ok:true,status:200,podaci:{messages:[exampleMail],next_cursor:null}}); await req;
    assert.ok(!e.get('inbox').textContent.includes(exampleMail.text)); e.close();
  }
  for(const invalid of [{messages:[{...exampleMail,private_token:'bad'}],next_cursor:null},
    {messages:[{...exampleMail,availability:'unavailable'}],next_cursor:null},
    {messages:[{...exampleMail,received_at:'2026-02-31T12:00:00Z'}],next_cursor:null},
    {messages:[exampleMail],next_cursor:'https://outside.invalid/foo'}]) {
    const e=environment(); await openInbox(e,inboxState('active')); e.reply(invalid);
    await inboxButton(e,'Prikaži primljene poruke').emit('click');
    assert.doesNotMatch(e.get('inbox').textContent,/A & B|Običan tekst/); e.close();
  }
});

test('Inbox denial, malformed status and failed mutations never claim success or silently retry', async()=>{
  for(const reply of [inboxState('wrong'),{...inboxState('off'),secret:'hidden'}, {...inboxState('active'),skipped_count:-1}]) {
    const e=environment(); await openInbox(e,reply); assert.match(e.get('inbox').textContent,/nije potvrđen/);
    assert.ok(!inboxButton(e,'Uključi automatsko čitanje')); assert.ok(!inboxButton(e,'Prikaži primljene poruke')); e.close();
  }
  for(const code of [403,503]){
    const e=environment(); await openInbox(e,inboxState('off')); e.reply(null,code);
    await inboxButton(e,'Uključi automatsko čitanje').emit('click');
    assert.ok(e.get('inbox').hidden); assert.equal(e.calls.filter(c=>c.method==='send').length,1);
    assert.doesNotMatch(e.get('inbox').textContent,/je uključeno/); e.close();
  }
});
