// Isolated SW protocol test: no browser, real subscription, server or egress.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source = fs.readFileSync(new URL('../../static/sw.js', import.meta.url), 'utf8');
const id = 'a1111111-1111-4111-8111-111111111111';
const kind = 'beni-office-notice-v1';
function harness(windows=[]) {
  const events = {}, shown = [], opened = [];
  vm.runInNewContext(source, {
    self: {location:{origin:'https://vindex.invalid'},addEventListener: (n, f) => {events[n] = f;},
      registration: {showNotification: async (title, options) => {shown.push({title, options});}}},
    clients: {matchAll:async()=>windows,openWindow: async url => {opened.push(url);}}, URL, console,
  });
  async function push(data, broken = false) {
    let waiting;
    events.push({data: {json() {if (broken) throw Error('synthetic invalid JSON'); return data;}}, waitUntil: p => {waiting = p;}});
    await waiting;
  }
  async function click(data, action = 'otvori') {
    let waiting;
    events.notificationclick({action, notification: {data, close() {}}, waitUntil: p => {waiting = p;}});
    await waiting;
  }
  return {push, click, shown, opened};
}
const cases = {
  async neutral_payload() {
    const h = harness(); await h.push({kind, id, title: 'SYNTHETIC PRIVATE', body: 'SYNTHETIC CONTENT', url: 'https://example.invalid/leak'});
    assert.equal(h.shown.length, 1); const notice = h.shown[0];
    assert.equal(notice.title, 'Vindex');
    assert.equal(notice.options.body, 'Imate novu stavku za pregled.');
    assert.equal(JSON.stringify(notice).includes('SYNTHETIC'), false);
    assert.equal(JSON.stringify(notice).includes('example.invalid'), false);
    assert.equal(notice.options.tag, 'beni-office:' + id);
    assert.equal(notice.options.renotify, false);
  },
  async invalid_reference_is_not_shown() {
    for (const bad of ['', '../other', 'not-a-uuid', id.toUpperCase()]) {
      const h = harness(); await h.push({kind, id: bad}); assert.equal(h.shown.length, 0);
    }
  },
  async malformed_input_is_controlled() {
    const h = harness(); await h.push(null, true); assert.equal(h.shown.length, 0);
  },
  async same_notice_uses_same_browser_tag() {
    const h = harness(); await h.push({kind, id}); await h.push({kind, id});
    assert.equal(h.shown[0].options.tag, 'beni-office:' + id);
    assert.equal(h.shown[0].options.tag, h.shown[1].options.tag);
  },
  async click_constructs_only_internal_reference_route() {
    const h = harness(); await h.click({protocol: kind, id, url: 'https://example.invalid/leak'});
    assert.deepEqual(h.opened, ['/app#/obavestenja/' + id]);
  },
  async invalid_click_does_not_open() {
    const h = harness(); await h.click({protocol: kind, id: '../other', url: '/app'});
    assert.equal(h.opened.length, 0);
  },
  async existing_app_is_focused_without_reload() {
    const messages=[];let focused=0;
    const h=harness([{url:'https://vindex.invalid/app#/predmeti/test/nacrt',postMessage:v=>messages.push(v),focus:async()=>{focused++;}}]);
    await h.click({protocol:kind,id});
    assert.equal(h.opened.length,0);assert.equal(focused,1);
    assert.equal(messages[0].kind,'beni-office-notice-open-v1');assert.equal(messages[0].id,id);
  },
  async dismiss_does_not_open() {
    const h = harness(); await h.click({protocol: kind, id}, 'zatvori'); assert.equal(h.opened.length, 0);
  },
  async existing_notification_stays_compatible() {
    const h = harness(); await h.push({title: 'Existing test', body: 'Existing body', url: '/app'});
    assert.equal(h.shown[0].title, 'Existing test'); assert.equal(h.shown[0].options.body, 'Existing body');
    await h.click(h.shown[0].options.data); assert.deepEqual(h.opened, ['/app']);
  },
};
let failed = 0;
for (const [name, test] of Object.entries(cases)) {
  try {await test(); console.log('PASS ' + name);} catch (e) {failed++; console.log('FAIL ' + name + ': ' + e.message.split('\n')[0]);}
}
console.log(JSON.stringify({criterion: 'S05_SW_PROTOCOL', passed: Object.keys(cases).length - failed, failed,
  evidence: 'VM protocol only; not browser, physical phone, server Auth or delivery proof', provider_requests: 0}));
process.exitCode = failed ? 1 : 0;
