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
let failure = false, repairBarrier = null, releaseRepair;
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
    window.__lifeFinite = [];const nativeAnimate = Element.prototype.animate;
    Element.prototype.animate = function(frames, options) {
      const animation = nativeAnimate.call(this, frames, options);
      if (animation.id === 'beni-working') { const timing = animation.effect.getTiming();window.__lifeFinite.push({ id: animation.id, duration: timing.duration, iterations: timing.iterations, target: this.classList[0], owner: this.closest('#beni-button,#beni-title')?.id }); }
      return animation;
    };
    window.__lifeRenders = 0;let sync;
    const observeSync = () => { const next = document.querySelector('#beni-auto-status');if (next && next !== sync) { sync = next;new MutationObserver(() => { window.__lifeRenders++; }).observe(sync, { childList: true, subtree: true, characterData: true }); } };
    new MutationObserver(observeSync).observe(document, { childList: true, subtree: true });observeSync();
  }, [KLJUC, sesija(KORISNICI.A), blocked]);
  await ctx.route('**/*', route => { if (new URL(route.request().url()).origin !== BASE) { external.push(new URL(route.request().url()).hostname); return route.abort(); } return route.continue(); });
}
function nativeState(selector) {
  const target = document.querySelector(selector), life = target.querySelector('.beni-sheet-life'), eyes = target.querySelector('.beni-sheet-eyes');
  const eyeNodes = [...eyes.querySelectorAll('ellipse')], paths = [...life.querySelectorAll('.beni-geometry-path')], animations = [life, ...paths, ...eyeNodes].flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-')));
  const outer = getComputedStyle(target.querySelector('.beni-mark')).transform;
  const style = getComputedStyle(life);
  const feature = selector => { const n = target.querySelector(selector), s = getComputedStyle(n);let opacity = 1;for (let p = n; p && p !== target; p = p.parentElement) opacity *= Number(getComputedStyle(p).opacity);return { count: target.querySelectorAll(selector).length, visibility: s.visibility, opacity, ownOpacity: Number(s.opacity), display: s.display }; };
  return { visual: target.dataset.beniVisual, pose: target.dataset.beniPose, ambient: target.dataset.beniAmbient, working: target.dataset.beniWorking, speaking: target.dataset.beniSpeaking, paths: paths.map(n => { const style = getComputedStyle(n), parentMatrix = n.parentElement.getScreenCTM(), screenMatrix = n.getScreenCTM(), matrix = parentMatrix && screenMatrix ? parentMatrix.inverse().multiply(screenMatrix) : null;return { role: n.classList[0], base: n.getAttribute('d'), current: style.d, rotation: parseFloat(style.rotate) || 0, origin: style.transformOrigin, box: style.transformBox, matrix: matrix ? { a: matrix.a, b: matrix.b, c: matrix.c, d: matrix.d, e: matrix.e, f: matrix.f } : null, clocks: n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-')).length }; }), animations: animations.map(a => ({ name: a.animationName, state: a.playState, start: a.startTime, time: a.currentTime, duration: a.effect.getTiming().duration, iterations: a.effect.getTiming().iterations })), life: { x: parseFloat(style.x), y: parseFloat(style.y), width: parseFloat(style.width), height: parseFloat(style.height), transform: style.transform }, eyes: eyeNodes.map(n => { const s = getComputedStyle(n);return { cx: parseFloat(s.cx), cy: parseFloat(s.cy), baseX: Number(n.getAttribute('cx')), baseY: Number(n.getAttribute('cy')), rx: Number(n.getAttribute('rx')), ry: Number(n.getAttribute('ry')), computedRx: parseFloat(s.rx), computedRy: parseFloat(s.ry), rotate: n.getAttribute('transform'), transform: s.transform }; }), outer, outerA: outer === 'none' ? 1 : new DOMMatrix(outer).a, features: { front: feature('.beni-sheet-front'), eyes: feature('.beni-sheet-eyes') }, frontChildren: [...target.querySelector('.beni-sheet-front').children].map(n => n.classList[0]), frontDescendants: target.querySelector('.beni-sheet-front').querySelectorAll('*').length, extraFeatures: target.querySelectorAll('.beni-sheet-tie,.beni-sheet-collar,[class*="beni-sheet-tie-"],[class*="beni-sheet-collar-"]').length };
}

// Observe the real finite CSS flip from the pose mutation through its terminal
// frame. No timeout sleeps, synthetic pose changes or animation seeking.
function watchFacingTransition([selector, pose]) {
  const target = document.querySelector(selector), mark = target.querySelector('.beni-mark');
  const finiteStart = window.__lifeFinite.length, finiteWorking = () => window.__lifeFinite.slice(finiteStart).filter(pulse => pulse.owner === target.id);
  window.__lifeFacing = new Promise(resolve => {
    const observer = new MutationObserver(() => {
      if (target.dataset.beniPose !== pose) return;
      observer.disconnect();
      (async () => {
        const samples = [], durations = []; let sawTransition = false;
        for (let frame = 0; frame < 90; frame++) {
          await new Promise(requestAnimationFrame);
          const style = getComputedStyle(mark), matrix = new DOMMatrix(style.transform), transition = mark.getAnimations().find(a => a.transitionProperty === 'transform');
          samples.push({ a: matrix.a, b: matrix.b, c: matrix.c, d: matrix.d });
          if (transition) { sawTransition = true;durations.push(transition.effect.getTiming().duration); }
          if (!transition && sawTransition) { resolve({ samples, durations, finiteWorking: finiteWorking(), terminal: samples.at(-1), completed: true });return; }
        }
        resolve({ samples, durations, finiteWorking: finiteWorking(), terminal: samples.at(-1), completed: false });
      })();
    });
    observer.observe(target, { attributes: true, attributeFilter: ['data-beni-pose'] });
  });
}
try {
  if (process.env.VX_BROWSER_DOWNLOADS) await mkdir(process.env.VX_BROWSER_DOWNLOADS, { recursive: true });
  browser = await chromium.launch({ channel: process.env.VX_BROWSER_CHANNEL || undefined, downloadsPath: process.env.VX_BROWSER_DOWNLOADS });
  context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'no-preference' }); await install(context);
  const page = await context.newPage(); page.setDefaultTimeout(10000); page.on('pageerror', e => errors.push(e.message));
  await page.goto(BASE + '/app');
  const trigger = page.locator('#beni-button'), toggle = page.locator('#beni-motion-toggle');
  await page.locator('#beni-button[data-beni-visual="idle"][data-beni-working="false"]').waitFor(); await page.mouse.move(0, 0); await page.locator('#theme-toggle').focus();
  await page.waitForFunction(() => document.querySelector('#beni-button .beni-sheet-life').getAnimations().some(a => a.animationName === 'beni-weight-shift' && a.playState === 'running' && a.currentTime > 0));
  const initial = await trigger.evaluate(() => ({ preference: sessionStorage.getItem('vindex.beni.ambient.v1'), box: (() => { const r = document.querySelector('#beni-button').getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height }; })() }));
  check(initial.preference === 'true', 'available per-tab boolean preference defaults on');
  const progress = await page.evaluate(async () => {
    const target = document.querySelector('#beni-button'), life = target.querySelector('.beni-sheet-life'), eyes = [...target.querySelectorAll('.beni-sheet-eyes ellipse')], paths = [...target.querySelectorAll('.beni-geometry-path')];
    const drift = life.getAnimations().find(a => a.animationName === 'beni-weight-shift'), gazes = eyes.map(n => n.getAnimations().find(a => a.animationName === 'beni-weight-look')), leans = paths.flatMap(n => n.getAnimations().filter(a => a.animationName === 'beni-weight-lean'));
    const animations = [drift, ...leans, ...gazes], nodes = [life, ...paths, ...eyes];
    const geometry = () => { const s = getComputedStyle(life);return { life: { x: parseFloat(s.x), y: parseFloat(s.y), width: parseFloat(s.width), transform: s.transform }, paths: paths.map(n => { const style = getComputedStyle(n), parentMatrix = n.parentElement.getScreenCTM(), screenMatrix = n.getScreenCTM(), matrix = parentMatrix && screenMatrix ? parentMatrix.inverse().multiply(screenMatrix) : null;return { role: n.classList[0], base: n.getAttribute('d'), current: style.d, rotation: parseFloat(style.rotate) || 0, origin: style.transformOrigin, box: style.transformBox, matrix: matrix ? { a: matrix.a, b: matrix.b, c: matrix.c, d: matrix.d, e: matrix.e, f: matrix.f } : null, clocks: n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-')).length }; }), eyes: eyes.map(n => { const e = getComputedStyle(n);return { cx: parseFloat(e.cx), cy: parseFloat(e.cy), baseX: Number(n.getAttribute('cx')), baseY: Number(n.getAttribute('cy')), dx: parseFloat(e.cx) - Number(n.getAttribute('cx')), dy: parseFloat(e.cy) - Number(n.getAttribute('cy')), rx: Number(n.getAttribute('rx')), ry: Number(n.getAttribute('ry')), computedRx: parseFloat(e.rx), computedRy: parseFloat(e.ry), rotate: n.getAttribute('transform') }; }) }; };
    // CSS retains ownership of play-state: imperative pause()/play() would
    // override later stylesheet hover/focus pauses and invalidate that oracle.
    nodes.forEach(n => n.style.setProperty('animation-play-state', 'paused'));getComputedStyle(life).animationPlayState;
    animations.forEach(a => { a.currentTime = 2000; });await new Promise(requestAnimationFrame);
    const first = geometry();
    animations.forEach(a => { a.currentTime = 6000; });await new Promise(requestAnimationFrame);
    const second = geometry();nodes.forEach(n => n.style.removeProperty('animation-play-state'));await new Promise(requestAnimationFrame);
    window.__lifeNodes = { target, life, eyes, paths, animations, starts: animations.map(a => a.startTime) };
    return { first, second, pathNodes: paths.length, activePathClocks: leans.length, names: animations.map(a => a.animationName), durations: animations.map(a => a.effect.getTiming().duration), iterations: animations.map(a => a.effect.getTiming().iterations) };
  });
  const roles = ['beni-sheet-body','beni-sheet-edge','beni-sheet-fold-shadow','beni-sheet-fold','beni-sheet-fold-crease','beni-sheet-ready'];
  const fullEyes = eyes => eyes.length === 2 && eyes.every(e => e.rx === 2 && e.ry === 3.8 && e.computedRx === 2 && e.computedRy === 3.8 && e.rotate === 'rotate(12 ' + e.baseX + ' ' + e.baseY + ')');
  const eyesOnly = state => state.extraFeatures === 0 && state.frontChildren.length === 1 && state.frontChildren[0] === 'beni-sheet-eyes' && state.frontDescendants === 3;
  const leanMatches = (paths, degrees) => paths.every(p => {
    if (p.role === 'beni-sheet-ready') return p.clocks === 0;
    const a = degrees * Math.PI / 180, c = Math.cos(a), sn = Math.sin(a), m = p.matrix;
    return p.clocks === 1 && p.rotation === degrees && p.origin === '16px 37.5px' && p.box === 'view-box' && m &&
      Math.abs(m.a-c)<.0001 && Math.abs(m.b-sn)<.0001 && Math.abs(m.c+sn)<.0001 && Math.abs(m.d-c)<.0001 &&
      Math.abs(m.e-(16-16*c+37.5*sn))<.0001 && Math.abs(m.f-(37.5-16*sn-37.5*c))<.0001;

  });
  check(progress.pathNodes === 6 && progress.activePathClocks === 5 && progress.first.paths.map(p => p.role).join('|') === roles.join('|') && leanMatches(progress.first.paths, 2.4) && leanMatches(progress.second.paths, -2.4), 'all six explicit path nodes retain geometry and five visible paths lean rigidly both ways about the bottom anchor');
  check(fullEyes(progress.first.eyes) && fullEyes(progress.second.eyes) && progress.first.eyes.every(e => e.dx > 0) && progress.second.eyes.every(e => e.dx < 0), 'both full-size rx2 ry3.8 oval eyes look left and right without radii or rotation morphing');
  check(Math.abs(progress.first.life.x - 2) < .0001 && Math.abs(progress.first.life.y + .25) < .0001 && Math.abs(progress.second.life.x + .4) < .0001 && Math.abs(progress.second.life.y + .1) < .0001 && [progress.first, progress.second].every(p => Math.abs(p.life.width - 30.4) < .0001 && p.life.transform === 'none'), 'native viewport shift and width yaw reach both exact restrained weight-shift poses without transforming the outer character bitmap');
  check(progress.durations.length === 8 && progress.durations.every(t => t === 8000) && progress.iterations.every(t => t === Infinity) && progress.names.filter(n => n === 'beni-weight-shift').length === 1 && progress.names.filter(n => n === 'beni-weight-lean').length === 5 && progress.names.filter(n => n === 'beni-weight-look').length === 2, 'idle owns exactly eight native eight-second clocks with the ready ornament inactive');
  await page.waitForFunction(() => { const target = document.querySelector('#beni-button'), front = getComputedStyle(target.querySelector('.beni-sheet-front'));return front.visibility === 'visible' && Number(front.opacity) === 1 && !target.querySelector('.beni-mark').getAnimations().some(a => a.transitionProperty === 'transform'); });
  const frontIdentity = await page.evaluate(nativeState, '#beni-button');
  check(Object.values(frontIdentity.features).every(f => f.count === 1 && f.visibility === 'visible' && f.opacity === 1 && f.display !== 'none') && fullEyes(frontIdentity.eyes) && eyesOnly(frontIdentity), 'front identity visibly contains only the two full-size eyes with no tie collar or extra facial feature');
  const clockProgress = await page.evaluate(async () => {
    const { animations } = __lifeNodes, before = animations.map(a => a.currentTime);
    for (let frame = 0; frame < 8; frame++) await new Promise(requestAnimationFrame);
    return { before, after: animations.map(a => a.currentTime) };
  });
  check(clockProgress.before.length === 8 && clockProgress.after.every((time, i) => time > clockProgress.before[i]), 'all eight native geometry animation clocks advance without scripted seeking between observations');
  const boxAfter = await trigger.evaluate(n => { const r = n.getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height }; }); check(JSON.stringify(boxAfter) === JSON.stringify(initial.box), 'native inner motion never changes the trigger click zone');
  const beforeQuiet = requests.length, beforeRender = await page.evaluate(() => __lifeRenders), quietResponse = page.waitForResponse(r => new URL(r.url()).pathname === '/api/beni' && r.request().method() === 'GET');
  await page.evaluate(() => __lifeForeground.advance()); await quietResponse;
  await page.waitForFunction(before => __lifeRenders > before, beforeRender);
  await page.waitForFunction(() => document.querySelector('#beni-button').dataset.beniWorking === 'false');
  const quiet = await page.evaluate(() => { const old = __lifeNodes, life = document.querySelector('#beni-button .beni-sheet-life'), eyes = [...document.querySelectorAll('#beni-button .beni-sheet-eyes ellipse')], paths = [...document.querySelectorAll('#beni-button .beni-geometry-path')], animations = [life, ...paths, ...eyes].flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-')));return life === old.life && eyes.length === 2 && eyes.every((n, i) => n === old.eyes[i]) && paths.length === 6 && paths.every((n, i) => n === old.paths[i]) && animations.length === 8 && animations.every((a, i) => a === old.animations[i] && a.startTime === old.starts[i]); });
  check(quiet && requests.length > beforeQuiet, 'actual quiet foreground GET preserves SVG nodes, native animations and their start times');
  await trigger.hover(); await page.waitForFunction(() => [...document.querySelectorAll('#beni-button .beni-sheet-life,#beni-button .beni-geometry-path,#beni-button .beni-sheet-eyes ellipse')].flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-'))).every(a => a.playState === 'paused')); check(true, 'pointer hover suspends decorative movement');
  await trigger.click(); await page.locator('#beni-panel[open]').waitFor(); await page.mouse.move(0, 0);
  await page.locator('#beni-title[data-beni-visual="idle"][data-beni-working="false"]').waitFor();
  await page.waitForFunction(() => document.querySelector('#beni-title .beni-sheet-life').getAnimations().some(a => a.playState === 'running'));
  check(await page.locator('#beni-close').evaluate(n => n === document.activeElement && !n.matches(':focus-visible')), 'normal mouse opening keeps close focus without permanently freezing header motion');
  const control = await toggle.evaluate(n => ({ label: n.getAttribute('aria-label'), pressed: n.getAttribute('aria-pressed'), title: n.title, width: n.getBoundingClientRect().width, height: n.getBoundingClientRect().height, live: n.getAttribute('aria-live') }));
  check(control.label === 'Animacija Benija' && control.pressed === 'true' && /Zaustavi/.test(control.title) && control.width >= 44 && control.height >= 44 && control.live === null, 'one accessible 44px wave control has a constant label and no announcement');
  await page.waitForFunction(() => { const target = document.querySelector('#beni-title'), front = getComputedStyle(target.querySelector('.beni-sheet-front'));return front.visibility === 'visible' && Number(front.opacity) === 1 && !target.querySelector('.beni-mark').getAnimations().some(a => a.transitionProperty === 'transform'); });
  await shot(page, 'life-desktop.png');
  await page.keyboard.press('Shift+Tab');
  check(await toggle.evaluate(n => n === document.activeElement && n.matches(':focus-visible')), 'keyboard reaches the new motion control from the unchanged close focus');
  await page.waitForFunction(() => [...document.querySelectorAll('#beni-title .beni-sheet-life,#beni-title .beni-geometry-path,#beni-title .beni-sheet-eyes ellipse')].flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-'))).every(a => a.playState === 'paused')); check(true, 'visible keyboard focus suspends header motion');
  await page.keyboard.press('Space');
  check(await toggle.getAttribute('aria-pressed') === 'false' && await page.evaluate(() => sessionStorage.getItem('vindex.beni.ambient.v1') === 'false' && [...document.querySelectorAll('#beni-title .beni-sheet-life,#beni-title .beni-geometry-path,#beni-title .beni-sheet-eyes ellipse')].flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-'))).length === 0), 'explicit pause persists only a boolean and removes ambient animation');
  await shot(page, 'life-paused.png');
  await page.reload(); await page.locator('#beni-button[data-beni-visual="idle"][data-beni-working="false"]').waitFor(); check(await trigger.getAttribute('data-beni-ambient') === 'false', 'reload honors the user pause without affecting Beni state');
  await trigger.click(); await page.locator('#beni-panel[open]').waitFor();
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.waitForFunction(() => document.querySelector('#beni-motion-toggle').disabled && document.querySelector('#beni-motion-toggle').getAttribute('aria-pressed') === 'false');
  check(await toggle.isDisabled() && await toggle.getAttribute('aria-pressed') === 'false' && /smanjenog pokreta/.test(await toggle.getAttribute('title')), 'reduced motion immediately disables the toggle with a clear explanation');
  await page.emulateMedia({ reducedMotion: 'no-preference' }); await page.waitForFunction(() => !document.querySelector('#beni-motion-toggle').disabled);check(!(await toggle.isDisabled()) && await toggle.getAttribute('aria-pressed') === 'false', 'OS preference restoration preserves an explicit user pause');
  await toggle.click(); await page.locator('#beni-refresh').focus(); await page.mouse.move(0, 0);
  await page.waitForFunction(() => document.querySelector('#beni-title .beni-sheet-life').getAnimations().some(a => a.playState === 'running'));
  repairBarrier = new Promise(resolve => { releaseRepair = resolve; });
  await page.evaluate(watchFacingTransition, ['#beni-title', 'back']);
  await page.locator('#beni-refresh').click(); await page.locator('#beni-title[data-beni-pose="back"]').waitFor();
  const intoBack = await page.evaluate(() => __lifeFacing);
  const smoothFacing = (value, terminal) => value.completed && value.durations.length > 0 && value.durations.every(t => t === 300) && Math.abs(value.terminal.a - terminal) < .0001 && value.samples.every(s => Math.abs(s.a) <= 1.0001 && Math.abs(s.b) < .0001 && Math.abs(s.c) < .0001 && Math.abs(s.d - 1) < .0001) && new Set(value.samples.filter(s => Math.abs(s.a) < .98).map(s => s.a.toFixed(3))).size >= 2;
  check(smoothFacing(intoBack, -1), 'real work entry interpolates a bounded smooth 300ms flip and reaches the exact back terminal');
  check(intoBack.finiteWorking.length === 1 && intoBack.finiteWorking[0].id === 'beni-working' && intoBack.finiteWorking[0].duration === 420 && intoBack.finiteWorking[0].iterations === 1 && intoBack.finiteWorking[0].target === 'beni-sheet-fold', 'real work retains its separate finite 420ms fold pulse outside the continuous geometry clock count');
  const back = await page.evaluate(nativeState, '#beni-title');
  check(back.working === 'true' && back.pose === 'back' && Object.values(back.features).every(f => f.count === 1 && f.visibility === 'hidden' && f.opacity === 0) && back.animations.length === 8 && back.outerA === -1 && fullEyes(back.eyes) && eyesOnly(back), 'actual held refresh hides every front feature while all eight native work clocks retain full-size eye geometry');
  const workingProgress = await page.evaluate(async () => {
    const target = document.querySelector('#beni-title'), nodes = [...target.querySelectorAll('.beni-sheet-life,.beni-geometry-path,.beni-sheet-eyes ellipse')], animations = nodes.flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-'))), before = animations.map(a => a.currentTime), starts = animations.map(a => a.startTime), body = target.querySelector('.beni-sheet-body'), beforePath = getComputedStyle(body).rotate;
    for (let frame = 0; frame < 8; frame++) await new Promise(requestAnimationFrame);
    const current = nodes.flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-')));
    return { count: animations.length, before, after: current.map(a => a.currentTime), same: current.length === animations.length && current.every((a, i) => a === animations[i] && a.startTime === starts[i]), pathChanged: beforePath !== getComputedStyle(body).rotate };
  });
  if (SHOTS) await writeFile(join(SHOTS, 'life-working-proof.json'), JSON.stringify({ back, intoBack, workingProgress }, null, 2));
  check(workingProgress.count === 8 && workingProgress.same && workingProgress.pathChanged && workingProgress.after.every((time, i) => time > workingProgress.before[i]), 'held real reconcile advances all eight existing back-pose clocks and visible paper lean without scripted seeking');
  await shot(page, 'life-back-moving.png');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.waitForFunction(() => document.querySelector('#beni-motion-toggle').disabled && document.querySelector('#beni-title').dataset.beniAmbient === 'false');
  const reducedBack = await page.evaluate(nativeState, '#beni-title'); if (SHOTS) await writeFile(join(SHOTS, 'life-reduced-proof.json'), JSON.stringify(reducedBack, null, 2)); check(reducedBack.pose === 'back' && Object.values(reducedBack.features).every(f => f.visibility === 'hidden' && f.opacity === 0) && reducedBack.animations.length === 0 && reducedBack.life.x === 0 && reducedBack.life.y === 0 && reducedBack.life.width === 32 && reducedBack.life.height === 40 && reducedBack.life.transform === 'none' && fullEyes(reducedBack.eyes) && reducedBack.eyes.every(e => Math.abs(e.cx - e.baseX) < .001 && Math.abs(e.cy - e.baseY) < .001 && e.transform !== 'none') && reducedBack.outerA === -1, 'reduced motion restores original geometry and eye rotation while the working back remains correct');
  await shot(page, 'life-back.png');
  await page.emulateMedia({ reducedMotion: 'no-preference' });await page.waitForFunction(() => !document.querySelector('#beni-motion-toggle').disabled);
  await page.evaluate(watchFacingTransition, ['#beni-title', 'front']);
  const repaired = page.waitForResponse(r => new URL(r.url()).pathname === '/api/beni' && r.request().method() === 'GET'); releaseRepair(); repairBarrier = null; await repaired;
  await page.locator('#beni-title[data-beni-working="false"]').waitFor();
  const fromBack = await page.evaluate(() => __lifeFacing);
  check(smoothFacing(fromBack, 1), 'real successful reconcile returns smoothly in 300ms to the exact front terminal');
  await page.waitForFunction(() => { const front = getComputedStyle(document.querySelector('#beni-title .beni-sheet-front'));return front.visibility === 'visible' && Number(front.opacity) === 1; });
  const returned = await page.evaluate(nativeState, '#beni-title');
  check(Object.values(returned.features).every(f => f.visibility === 'visible' && f.opacity === 1) && returned.animations.length === 8 && fullEyes(returned.eyes) && eyesOnly(returned), 'finished return restores only unchanged full eyes while native work motion becomes idle motion');
  check(await toggle.getAttribute('aria-pressed') === 'true', 'OS motion restoration restores the saved enabled preference');
  await page.setViewportSize({ width: 390, height: 844 }); await page.emulateMedia({ reducedMotion: 'reduce' });
  check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth && document.querySelector('#beni-panel').scrollWidth <= innerWidth), '390px panel has no horizontal overflow');
  for (const id of ['beni-motion-toggle', 'beni-close']) check(await page.locator('#' + id).evaluate(n => { const r = n.getBoundingClientRect(); return r.width >= 44 && r.height >= 44 && r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight; }), '390px header retains visible tap zone for ' + id);
  await shot(page, 'life-390.png');
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.locator('#beni-refresh').focus(); await page.mouse.move(0, 0);
  await page.waitForFunction(() => document.querySelector('#beni-title .beni-sheet-life').getAnimations().some(a => a.playState === 'running'));
  const mobileProgress = await page.evaluate(async () => {
    const animations = [...document.querySelectorAll('#beni-title .beni-sheet-life,#beni-title .beni-geometry-path,#beni-title .beni-sheet-eyes ellipse')].flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-')));
    const before = animations.map(a => a.currentTime);
    for (let frame = 0; frame < 8; frame++) await new Promise(requestAnimationFrame);
    return { before, after: animations.map(a => a.currentTime) };
  });
  check(mobileProgress.before.length === 8 && mobileProgress.after.every((time, i) => time > mobileProgress.before[i]) && fullEyes((await page.evaluate(nativeState, '#beni-title')).eyes), '390px all eight native lean yaw and full-size eye clocks advance with motion enabled');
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
  const proof = { class: 'APP_UI_HTTP_DOUBLES', runtime: 'Actual V2 modules, native Chrome SVG geometry CSS; loopback Beni HTTP responses are explicit doubles', native_progress: { ...progress, iterations: progress.iterations.map(() => 'infinite'), clockProgress, mobileProgress, workingProgress }, facing_transitions: { intoBack, fromBack }, frontIdentity, back, reducedBack, returned, quiet_same_nodes_and_animations: quiet, checks, screenshots, provider_requests: external.length, speech_requests: 0, actual_backend_auth_db: 'NOT_TESTED', real_speech_mode: 'COVERED_SEPARATELY_BY_EXISTING_FULL_AUDIO_CI', component_geometry: 'Six unchanged paper/fold/ready paths with actual relative SVG matrices proving rigid anchored rotation; full rx2/ry3.8 eyes only and no extra front feature; independently checked in identity unit tests' };
  if (SHOTS) await writeFile(join(SHOTS, 'life-proof.json'), JSON.stringify(proof, null, 2)); console.log(JSON.stringify({ scenario: 'beni-life', class: proof.class, checks: checks.length, screenshots, provider_requests: 0 }));
} finally {
  if (repairBarrier && releaseRepair) { releaseRepair();repairBarrier = null; }
  try { if (blockedContext) await blockedContext.close(); if (context) await context.close(); }
  finally { try { if (browser) await browser.close(); } finally {
    await fixture.zatvori();
    const closed = await new Promise(resolve => { const socket = net.connect({ host: '127.0.0.1', port: fixture.port });socket.once('connect', () => { socket.destroy();resolve(false); });socket.once('error', e => resolve(e.code === 'ECONNREFUSED'));socket.setTimeout(1000, () => { socket.destroy();resolve(false); }); });
    const resources = { server_exited: true, browser_closed: !!browser && !browser.isConnected(), port_closed: closed, node_pid: process.pid, port: fixture.port };
    if (SHOTS) { await mkdir(SHOTS, { recursive: true });await writeFile(join(SHOTS, 'resources.json'), JSON.stringify(resources, null, 2)); }
    console.log(JSON.stringify({ scope: 'beni-life-ui', node_pid: process.pid, loopback_port: fixture.port, own_browser_and_fixture_closed: closed }));assert.equal(closed, true, 'owned loopback fixture port closed');
  } }
}
