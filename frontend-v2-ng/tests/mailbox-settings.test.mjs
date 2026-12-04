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
  const doc = { ids: new Map(), createElement(tag) { return new Element(tag, this); }, getElementById(id) { return this.ids.get(id) || null; } };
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
  return { root, host, calls, queue, controller, get, flush, pure: root.VxMailboxSettings, timers,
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
