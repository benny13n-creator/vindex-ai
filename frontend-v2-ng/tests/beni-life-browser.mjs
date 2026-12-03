// Actual V2 modules and native CSS animation, using the EXISTING loopback HTTP
// fixture only. Not real Auth/DB/workflow/TTS or production acceptance evidence.
const { chromium } = await import(process.env.VX_PLAYWRIGHT_MODULE || 'playwright');
import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import net from 'node:net';
import { pokreniFixture, json } from './fixtures/api-fixture.mjs';
import { kombinuj, napraviPredmete, predmetiRuta } from './fixtures/predmeti-api.mjs';
import { podesavanjaMock, podesavanjaRuta, KORISNICI, KLJUC, sesija } from './fixtures/podesavanja-api.mjs';

const checks = [], external = [], errors = [], requests = [], screenshots = [];
const check = (condition, name) => { assert.ok(condition, name); checks.push(name); console.log('PASS ' + name); };
let failure = false, repairBarrier = null;
async function beniRoute(req, url, res) {
  if (!url.pathname.startsWith('/api/beni')) return false;
  requests.push({ method: req.method, path: url.pathname });
  if (req.headers.authorization !== 'Bearer ' + KORISNICI.A.token) { json(res, 403, {}); return true; }
  if (req.method === 'GET' && url.pathname === '/api/beni') {
    json(res, failure ? 503 : 200, failure ? {} : { enabled: true, items: [], count: 0, total_count: 0, unread_count: 0, coverage: 'COMPLETE_SUPPORTED_SCOPE', last_successful_source_check: '2026-12-03T12:00:00Z', last_received_change: null, limitations: [], synthetic_email_freshness: 'UNKNOWN' }); return true;
  }
  if (req.method === 'POST' && url.pathname === '/api/beni/reconcile') { if (repairBarrier) await repairBarrier; json(res, 200, { status: 'SYNCHRONIZED', business_jobs_started: 0 }); return true; }
  throw Error('Unexpected Beni operation in ambient test');
}
const fixture = await pokreniFixture(kombinuj(beniRoute, predmetiRuta(Object.fromEntries(Object.values(KORISNICI).map(k => [k.token, { id: k.id, predmeti: napraviPredmete(k.id, 1) }]))), podesavanjaRuta(podesavanjaMock())));
const BASE = 'http://127.0.0.1:' + fixture.port, SHOTS = process.env.VX_N10_SCREENSHOTS;
let browser, context, blockedContext;
async function shot(page, name) { if (!SHOTS) return; await mkdir(SHOTS, { recursive: true }); await page.screenshot({ path: join(SHOTS, name), fullPage: true }); screenshots.push(name); }
async function install(ctx, blocked = false) {
  await ctx.addInitScript(([key, value, deny]) => {
    localStorage.setItem(key, value);
    if (deny) {
      const get = Storage.prototype.getItem, set = Storage.prototype.setItem;
      Storage.prototype.getItem = function(k) { if (this === sessionStorage && k === 'vindex.beni.ambient.v1') throw new DOMException('blocked', 'SecurityError'); return get.call(this, k); };
      Storage.prototype.setItem = function(k, v) { if (this === sessionStorage && k === 'vindex.beni.ambient.v1') throw new DOMException('blocked', 'SecurityError'); return set.call(this, k, v); };
    }
    const pending = new Map(); let timerId = 0, real;
    Object.defineProperty(window, 'VxBeniRefresh', { configurable: true, get: () => real, set(value) {
      real = Object.freeze({ create(options) { return value.create(Object.assign({}, options, {
        setTimeout(fn, delay) { if (delay !== 30000) throw Error('Unexpected foreground interval'); const id = ++timerId; pending.set(id, fn); return id; },
        clearTimeout(id) { pending.delete(id); }
      })); } });
    } });
    window.__lifeForeground = { advance() { if (pending.size !== 1) throw Error('Expected one owned foreground timer'); const [id, fn] = pending.entries().next().value; pending.delete(id); fn(); } };
    window.__lifeRenders = 0;let sync;
    const observeSync = () => { const next = document.querySelector('#beni-auto-status');if (next && next !== sync) { sync = next;new MutationObserver(() => { window.__lifeRenders++; }).observe(sync, { childList: true, subtree: true, characterData: true }); } };
    new MutationObserver(observeSync).observe(document, { childList: true, subtree: true });observeSync();
  }, [KLJUC, sesija(KORISNICI.A), blocked]);
  await ctx.route('**/*', route => { if (new URL(route.request().url()).origin !== BASE) { external.push(new URL(route.request().url()).hostname); return route.abort(); } return route.continue(); });
}
function nativeState(selector) {
  const target = document.querySelector(selector), life = target.querySelector('.beni-sheet-life'), eyes = target.querySelector('.beni-sheet-eyes');
  const eyeNodes = [...eyes.querySelectorAll('ellipse')], animations = [life, ...eyeNodes].flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-ambient-')));
  const outer = getComputedStyle(target.querySelector('.beni-mark')).transform;
  const style = getComputedStyle(life);
  return { visual: target.dataset.beniVisual, pose: target.dataset.beniPose, ambient: target.dataset.beniAmbient, working: target.dataset.beniWorking, speaking: target.dataset.beniSpeaking, animations: animations.map(a => ({ name: a.animationName, state: a.playState, start: a.startTime, time: a.currentTime, duration: a.effect.getTiming().duration, iterations: a.effect.getTiming().iterations })), life: { x: parseFloat(style.x), y: parseFloat(style.y), transform: style.transform }, eyes: eyeNodes.map(n => { const s = getComputedStyle(n);return { cx: parseFloat(s.cx), cy: parseFloat(s.cy), baseX: Number(n.getAttribute('cx')), baseY: Number(n.getAttribute('cy')), rotate: n.getAttribute('transform'), transform: s.transform }; }), outer, outerA: outer === 'none' ? 1 : new DOMMatrix(outer).a, front: getComputedStyle(target.querySelector('.beni-sheet-front')).display };
}
try {
  if (process.env.VX_BROWSER_DOWNLOADS) await mkdir(process.env.VX_BROWSER_DOWNLOADS, { recursive: true });
  browser = await chromium.launch({ channel: process.env.VX_BROWSER_CHANNEL || undefined, downloadsPath: process.env.VX_BROWSER_DOWNLOADS });
  context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'no-preference' }); await install(context);
  const page = await context.newPage(); page.setDefaultTimeout(10000); page.on('pageerror', e => errors.push(e.message));
  await page.goto(BASE + '/app');
  const trigger = page.locator('#beni-button'), toggle = page.locator('#beni-motion-toggle');
  await page.locator('#beni-button[data-beni-visual="idle"][data-beni-working="false"]').waitFor(); await page.mouse.move(0, 0); await page.locator('#theme-toggle').focus();
  await page.waitForFunction(() => document.querySelector('#beni-button .beni-sheet-life').getAnimations().some(a => a.animationName === 'beni-ambient-drift' && a.playState === 'running' && a.currentTime > 0));
  const initial = await trigger.evaluate(() => ({ preference: sessionStorage.getItem('vindex.beni.ambient.v1'), box: (() => { const r = document.querySelector('#beni-button').getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height }; })() }));
  check(initial.preference === 'true', 'available per-tab boolean preference defaults on');
  const progress = await page.evaluate(async () => {
    const target = document.querySelector('#beni-button'), life = target.querySelector('.beni-sheet-life'), eyes = [...target.querySelectorAll('.beni-sheet-eyes ellipse')];
    const drift = life.getAnimations().find(a => a.animationName === 'beni-ambient-drift'), gazes = eyes.map(n => n.getAnimations().find(a => a.animationName === 'beni-ambient-gaze'));
    const geometry = () => { const s = getComputedStyle(life);return { life: { x: parseFloat(s.x), y: parseFloat(s.y), transform: s.transform }, eyes: eyes.map(n => { const e = getComputedStyle(n);return { cx: parseFloat(e.cx), cy: parseFloat(e.cy), dx: parseFloat(e.cx) - Number(n.getAttribute('cx')), dy: parseFloat(e.cy) - Number(n.getAttribute('cy')), rx: Number(n.getAttribute('rx')), ry: Number(n.getAttribute('ry')), rotate: n.getAttribute('transform') }; }) }; };
    drift.currentTime = 4200; gazes.forEach(a => { a.currentTime = 7200; }); await new Promise(requestAnimationFrame);
    const first = geometry();
    drift.currentTime = 9100; gazes.forEach(a => { a.currentTime = 13500; }); await new Promise(requestAnimationFrame);
    const second = geometry(), animations = [drift, ...gazes];
    window.__lifeNodes = { target, life, eyes, animations, starts: animations.map(a => a.startTime) };
    return { first, second, duration: drift.effect.getTiming().duration, gazeDurations: gazes.map(a => a.effect.getTiming().duration), iterations: animations.map(a => a.effect.getTiming().iterations) };
  });
  check(JSON.stringify(progress.first.life) !== JSON.stringify(progress.second.life) && progress.first.eyes.every(e => e.dx > 0) && progress.second.eyes.every(e => e.dx < 0) && progress.first.eyes.every(e => e.rx === 1.35 && e.ry === 2.7) && progress.second.eyes.every((e, i) => e.rotate === progress.first.eyes[i].rotate), 'native SVG geometry interpolation drifts and looks both ways without changing eyes');
  check(progress.duration === 14000 && progress.gazeDurations.length === 2 && progress.gazeDurations.every(t => t === 18000) && progress.iterations.length === 3 && progress.iterations.every(t => t === Infinity) && [progress.first, progress.second].every(p => p.life.transform === 'none' && Math.abs(p.life.x) <= 1.1 && Math.abs(p.life.y) <= 1.1 && p.eyes.every(e => Math.abs(e.dx) <= 1 && Math.abs(e.dy) <= .16)), 'ambient timing and geometry displacement stay within the gentle visual contract');
  const clockProgress = await page.evaluate(async () => {
    const { animations } = __lifeNodes, before = animations.map(a => a.currentTime);
    for (let frame = 0; frame < 8; frame++) await new Promise(requestAnimationFrame);
    return { before, after: animations.map(a => a.currentTime) };
  });
  check(clockProgress.before.length === 3 && clockProgress.after.every((time, i) => time > clockProgress.before[i]), 'all three native geometry animation clocks advance without scripted seeking between observations');
  const boxAfter = await trigger.evaluate(n => { const r = n.getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height }; }); check(JSON.stringify(boxAfter) === JSON.stringify(initial.box), 'native inner motion never changes the trigger click zone');
  const beforeQuiet = requests.length, beforeRender = await page.evaluate(() => __lifeRenders), quietResponse = page.waitForResponse(r => new URL(r.url()).pathname === '/api/beni' && r.request().method() === 'GET');
  await page.evaluate(() => __lifeForeground.advance()); await quietResponse;
  await page.waitForFunction(before => __lifeRenders > before, beforeRender);
  await page.waitForFunction(() => document.querySelector('#beni-button').dataset.beniWorking === 'false');
  const quiet = await page.evaluate(() => { const old = __lifeNodes, life = document.querySelector('#beni-button .beni-sheet-life'), eyes = [...document.querySelectorAll('#beni-button .beni-sheet-eyes ellipse')], animations = [life, ...eyes].flatMap(n => n.getAnimations());return life === old.life && eyes.every((n, i) => n === old.eyes[i]) && animations.length === 3 && animations.every((a, i) => a === old.animations[i] && a.startTime === old.starts[i]); });
  check(quiet && requests.length > beforeQuiet, 'actual quiet foreground GET preserves SVG nodes, native animations and their start times');
  await trigger.hover(); await page.waitForFunction(() => document.querySelector('#beni-button .beni-sheet-life').getAnimations().every(a => a.playState === 'paused')); check(true, 'pointer hover suspends decorative movement');
  await trigger.click(); await page.locator('#beni-panel[open]').waitFor(); await page.mouse.move(0, 0);
  await page.locator('#beni-title[data-beni-visual="idle"][data-beni-working="false"]').waitFor();
  await page.waitForFunction(() => document.querySelector('#beni-title .beni-sheet-life').getAnimations().some(a => a.playState === 'running'));
  check(await page.locator('#beni-close').evaluate(n => n === document.activeElement && !n.matches(':focus-visible')), 'normal mouse opening keeps close focus without permanently freezing header motion');
  const control = await toggle.evaluate(n => ({ label: n.getAttribute('aria-label'), pressed: n.getAttribute('aria-pressed'), title: n.title, width: n.getBoundingClientRect().width, height: n.getBoundingClientRect().height, live: n.getAttribute('aria-live') }));
  check(control.label === 'Animacija Benija' && control.pressed === 'true' && /Zaustavi/.test(control.title) && control.width >= 44 && control.height >= 44 && control.live === null, 'one accessible 44px wave control has a constant label and no announcement');
  await shot(page, 'life-desktop.png');
  await page.keyboard.press('Shift+Tab');
  check(await toggle.evaluate(n => n === document.activeElement && n.matches(':focus-visible')), 'keyboard reaches the new motion control from the unchanged close focus');
  await page.waitForFunction(() => document.querySelector('#beni-title .beni-sheet-life').getAnimations().every(a => a.playState === 'paused')); check(true, 'visible keyboard focus suspends header motion');
  await page.keyboard.press('Space');
  check(await toggle.getAttribute('aria-pressed') === 'false' && await page.evaluate(() => sessionStorage.getItem('vindex.beni.ambient.v1') === 'false' && document.querySelector('#beni-title .beni-sheet-life').getAnimations().length === 0), 'explicit pause persists only a boolean and removes ambient animation');
  await shot(page, 'life-paused.png');
  await page.reload(); await page.locator('#beni-button[data-beni-visual="idle"][data-beni-working="false"]').waitFor(); check(await trigger.getAttribute('data-beni-ambient') === 'false', 'reload honors the user pause without affecting Beni state');
  await trigger.click(); await page.locator('#beni-panel[open]').waitFor();
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.waitForFunction(() => document.querySelector('#beni-motion-toggle').disabled && document.querySelector('#beni-motion-toggle').getAttribute('aria-pressed') === 'false');
  check(await toggle.isDisabled() && await toggle.getAttribute('aria-pressed') === 'false' && /smanjenog pokreta/.test(await toggle.getAttribute('title')), 'reduced motion immediately disables the toggle with a clear explanation');
  await page.emulateMedia({ reducedMotion: 'no-preference' }); await page.waitForFunction(() => !document.querySelector('#beni-motion-toggle').disabled);check(!(await toggle.isDisabled()) && await toggle.getAttribute('aria-pressed') === 'false', 'OS preference restoration preserves an explicit user pause');
  await toggle.click(); await page.locator('#beni-refresh').focus(); await page.mouse.move(0, 0);
  await page.waitForFunction(() => document.querySelector('#beni-title .beni-sheet-life').getAnimations().some(a => a.playState === 'running'));
  let releaseRepair; repairBarrier = new Promise(resolve => { releaseRepair = resolve; });
  await page.locator('#beni-refresh').click(); await page.locator('#beni-title[data-beni-pose="back"]').waitFor();
  const back = await page.evaluate(nativeState, '#beni-title'); check(back.working === 'true' && back.front === 'none' && back.animations.length === 0 && back.outerA === -1, 'actual held refresh keeps the back pose and hides eyes and tie without ambient motion');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const reducedBack = await page.evaluate(nativeState, '#beni-title'); check(reducedBack.pose === 'back' && reducedBack.front === 'none' && reducedBack.life.x === 0 && reducedBack.life.y === 0 && reducedBack.life.transform === 'none' && reducedBack.eyes.every(e => Math.abs(e.cx - e.baseX) < .001 && Math.abs(e.cy - e.baseY) < .001 && e.rotate === 'rotate(12 ' + e.baseX + ' ' + e.baseY + ')' && e.transform !== 'none') && reducedBack.outerA === -1, 'reduced motion restores original geometry and eye rotation while the working back remains correct');
  await shot(page, 'life-back.png');
  const repaired = page.waitForResponse(r => new URL(r.url()).pathname === '/api/beni' && r.request().method() === 'GET'); releaseRepair(); repairBarrier = null; await repaired;
  await page.locator('#beni-title[data-beni-working="false"]').waitFor(); await page.emulateMedia({ reducedMotion: 'no-preference' });await page.waitForFunction(() => !document.querySelector('#beni-motion-toggle').disabled);
  check(await toggle.getAttribute('aria-pressed') === 'true', 'OS motion restoration restores the saved enabled preference');
  await page.setViewportSize({ width: 390, height: 844 }); await page.emulateMedia({ reducedMotion: 'reduce' });
  check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth && document.querySelector('#beni-panel').scrollWidth <= innerWidth), '390px panel has no horizontal overflow');
  for (const id of ['beni-motion-toggle', 'beni-close']) check(await page.locator('#' + id).evaluate(n => { const r = n.getBoundingClientRect(); return r.width >= 44 && r.height >= 44 && r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight; }), '390px header retains visible tap zone for ' + id);
  await shot(page, 'life-390.png');
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.locator('#beni-refresh').focus(); await page.mouse.move(0, 0);
  await page.waitForFunction(() => document.querySelector('#beni-title .beni-sheet-life').getAnimations().some(a => a.playState === 'running'));
  const mobileProgress = await page.evaluate(async () => {
    const animations = [...document.querySelectorAll('#beni-title .beni-sheet-life,#beni-title .beni-sheet-eyes ellipse')].flatMap(n => n.getAnimations());
    const before = animations.map(a => a.currentTime);
    for (let frame = 0; frame < 8; frame++) await new Promise(requestAnimationFrame);
    return { before, after: animations.map(a => a.currentTime) };
  });
  check(mobileProgress.before.length === 3 && mobileProgress.after.every((time, i) => time > mobileProgress.before[i]), '390px native drift and both eye clocks advance with motion enabled');
  await shot(page, 'life-390-moving.png');
  failure = true;
  const unavailable = page.waitForResponse(r => new URL(r.url()).pathname === '/api/beni' && r.status() === 503); await page.evaluate(() => __lifeForeground.advance()); await unavailable;
  await page.locator('#beni-title[data-beni-visual="unknown"]').waitFor(); check((await page.evaluate(nativeState, '#beni-title')).animations.length === 0, 'unknown source state never keeps decorative motion running');
  failure = false; const restored = page.waitForResponse(r => new URL(r.url()).pathname === '/api/beni' && r.status() === 200); await page.evaluate(() => dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))); await restored;
  await page.locator('#beni-title[data-beni-visual="idle"]').waitFor(); await page.evaluate(() => dispatchEvent(new Event('pagehide')));
  await page.locator('#beni-title[data-beni-visual="unknown"]').waitFor(); check((await page.evaluate(nativeState, '#beni-title')).animations.length === 0, 'existing pagehide clearing stops ambient motion through the unknown presentation');
  blockedContext = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'no-preference' }); await install(blockedContext, true);
  const blocked = await blockedContext.newPage(); blocked.setDefaultTimeout(10000); blocked.on('pageerror', e => errors.push(e.message)); await blocked.goto(BASE + '/app');
  await blocked.locator('#beni-button[data-beni-visual="idle"]').waitFor(); await blocked.locator('#beni-button').click();
  check(await blocked.locator('#beni-motion-toggle').isDisabled() && await blocked.locator('#beni-motion-toggle').getAttribute('aria-pressed') === 'false' && /nije dostupno/.test(await blocked.locator('#beni-motion-toggle').getAttribute('title')) && (await blocked.evaluate(nativeState, '#beni-title')).animations.length === 0, 'blocked per-tab storage leaves real Beni usable and decorative motion static');
  check(external.length === 0 && errors.length === 0 && !requests.some(r => r.path.includes('/speech/')), 'ambient controls perform no external, speech or provider request');
  const proof = { class: 'APP_UI_HTTP_DOUBLES', runtime: 'Actual V2 modules, native Chrome SVG geometry CSS; loopback Beni HTTP responses are explicit doubles', native_progress: { ...progress, iterations: ['infinite', 'infinite', 'infinite'], clockProgress, mobileProgress }, quiet_same_nodes_and_animations: quiet, checks, screenshots, provider_requests: external.length, speech_requests: 0, actual_backend_auth_db: 'NOT_TESTED', real_speech_mode: 'COVERED_SEPARATELY_BY_EXISTING_FULL_AUDIO_CI', component_geometry: 'Unchanged paths and original eye attributes; independently checked in identity unit tests' };
  if (SHOTS) await writeFile(join(SHOTS, 'life-proof.json'), JSON.stringify(proof, null, 2)); console.log(JSON.stringify({ scenario: 'beni-life', class: proof.class, checks: checks.length, screenshots, provider_requests: 0 }));
} finally {
  try { if (blockedContext) await blockedContext.close(); if (context) await context.close(); }
  finally { try { if (browser) await browser.close(); } finally {
    await fixture.zatvori();
    const closed = await new Promise(resolve => { const socket = net.connect({ host: '127.0.0.1', port: fixture.port });socket.once('connect', () => { socket.destroy();resolve(false); });socket.once('error', e => resolve(e.code === 'ECONNREFUSED'));socket.setTimeout(1000, () => { socket.destroy();resolve(false); }); });
    const resources = { server_exited: true, browser_closed: !!browser && !browser.isConnected(), port_closed: closed, node_pid: process.pid, port: fixture.port };
    if (SHOTS) { await mkdir(SHOTS, { recursive: true });await writeFile(join(SHOTS, 'resources.json'), JSON.stringify(resources, null, 2)); }
    console.log(JSON.stringify({ scope: 'beni-life-ui', node_pid: process.pid, loopback_port: fixture.port, own_browser_and_fixture_closed: closed }));assert.equal(closed, true, 'owned loopback fixture port closed');
  } }
}
