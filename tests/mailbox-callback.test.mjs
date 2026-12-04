import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../routers/mailboxes.py', import.meta.url), 'utf8');
const script = source.match(/_CALLBACK_SCRIPT = r"""([\s\S]*?)"""/)[1];
const state = 'A'.repeat(43);
const envelope = 'mbx1:lab:' + 'x'.repeat(100);
const saved = {provider: 'gmail', state: 'ACTIVE', content_processing_allowed: false,
  initial_sync_required: false, connection_id: '11111111-2222-4333-8444-555555555555'};

async function exercise(provider, suffix = '', {receipt = null, token = 'fixture-bearer', ok = true, reject = false, data = saved} = {}) {
  const out = {textContent: ''}, calls = [], events = [];
  const path = '/api/mailboxes/' + provider + '/callback';
  const meta = {
    getAttribute(name) { assert.equal(name, 'content'); return receipt; },
    remove() { events.push('remove'); }
  };
  const ctx = {
    URL, URLSearchParams, location: {href: 'https://vindex.example.invalid' + path + suffix},
    document: {
      getElementById: () => out,
      querySelector(selector) {
        assert.equal(selector, 'meta[name="vindex-mailbox-receipt"]');
        return receipt === null ? null : meta;
      }
    },
    history: {replaceState(_a, _b, cleanPath) { assert.equal(cleanPath, path); events.push('clear'); }},
    VxSesija: {proveri() {}, token() { return token; }},
    VxApi: {send(endpoint, options) {
      events.push('send');
      calls.push({endpoint, options: JSON.parse(JSON.stringify(options))});
      return reject ? Promise.reject(new Error('private-error-detail')) : Promise.resolve({ok, podaci: data});
    }}
  };
  ctx.window = ctx;
  vm.runInNewContext(script, ctx, {timeout: 1000});
  await new Promise(resolve => setImmediate(resolve));
  return {out, calls, events};
}

test('Gmail removes the private receipt and sends only that receipt with the current bearer', async () => {
  const r = await exercise('gmail', '', {receipt: envelope});
  assert.deepEqual(r.events, ['clear', 'remove', 'send']);
  assert.deepEqual(r.calls, [{endpoint: '/api/mailboxes/gmail/complete',
    options: {metod: 'POST', token: 'fixture-bearer', telo: {receipt: envelope}}}]);
  assert.match(r.out.textContent, /Čitanje pošte još nije pokrenuto/);
});

test('Gmail rejects every URL response even with an otherwise valid receipt', async () => {
  for (const suffix of ['?code=private-code&state=' + state, '#code=private-code&state=' + state,
    '?unexpected=1#code=private-code', '#error=access_denied']) {
    for (const receipt of [null, envelope]) {
      const r = await exercise('gmail', suffix, {receipt});
      assert.equal(r.calls.length, 0);
      assert.match(r.out.textContent, /izvan očekivanog/);
      assert.doesNotMatch(r.out.textContent, /private-code|unexpected|access_denied|mbx1/);
    }
  }
});

test('reopening a cleared Gmail callback instructs the user to check saved connections', async () => {
  const r = await exercise('gmail');
  assert.deepEqual(r.events, ['clear']);
  assert.match(r.out.textContent, /osvežite veze/);
});

test('missing or malformed Gmail receipts never start authentication or provider requests', async () => {
  for (const receipt of ['', 'private-code', 'mbx1:lab:abc/def', 'mbx1:lab:' + 'x'.repeat(16384)]) {
    const r = await exercise('gmail', '', {receipt});
    assert.deepEqual(r.events, ['clear', 'remove']);
    assert.doesNotMatch(r.out.textContent, /private-code|mbx1/);
  }
});

test('missing session and failed completion never display success or provider details', async () => {
  const unauth = await exercise('gmail', '', {receipt: envelope, token: null});
  assert.deepEqual(unauth.events, ['clear', 'remove']);
  assert.match(unauth.out.textContent, /Prijava je potrebna/);
  for (const options of [{ok: false}, {reject: true}, {data: null}, {data: {}},
    {data: {...saved, state: 'REVOKED'}}, {data: {...saved, content_processing_allowed: true}},
    {data: {...saved, provider: 'microsoft'}}, {data: {...saved, initial_sync_required: true}},
    {data: {...saved, connection_id: 'invalid'}}]) {
    const r = await exercise('gmail', '', {receipt: envelope, ...options});
    assert.equal(r.calls.length, 1);
    assert.match(r.out.textContent, /nije potvrđeno/);
    assert.doesNotMatch(r.out.textContent, /private-error-detail|mbx1/);
  }
});

test('Microsoft keeps its authenticated query-mode code exchange and ignores session_state', async () => {
  const r = await exercise('microsoft', '?code=fixture-code&state=' + state + '&session_state=fixture-session');
  assert.deepEqual(r.calls, [{endpoint: '/api/mailboxes/microsoft/callback',
    options: {metod: 'POST', token: 'fixture-bearer', telo: {state, code: 'fixture-code'}}}]);
});

test('Microsoft rejects unknown, duplicate, mismatched and oversized returns and handles cancellation', async () => {
  for (const suffix of ['&new_field=1', '&code=other', '&state=' + state, '#extra', '&scope=' + 'x'.repeat(4097)]) {
    const r = await exercise('microsoft', '?code=fixture-code&state=' + state + suffix);
    assert.equal(r.calls.length, 0);
    assert.match(r.out.textContent, /nije potvrđeno/);
  }
  const denied = await exercise('microsoft', '?error=access_denied&error_description=private-error-detail');
  assert.equal(denied.calls.length, 0);
  assert.match(denied.out.textContent, /otkazano/);
  assert.doesNotMatch(denied.out.textContent, /private-error-detail/);
});
