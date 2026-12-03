// Actual V2 modules and native CSS animation, using the EXISTING loopback HTTP
// fixture only. Not real Auth/DB/workflow/TTS or production acceptance evidence.
const { chromium } = await import(process.env.VX_PLAYWRIGHT_MODULE || 'playwright');
import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import net from 'node:net';
import { createHash } from 'node:crypto';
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
let browser, context, blockedContext, assetErrorContext;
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
  const target = document.querySelector(selector), mark = target.querySelector('.beni-mark'), life = target.querySelector('.beni-sheet-life'), paper = target.querySelector('.beni-sheet-paper'), gaze = target.querySelector('.beni-sheet-eyes'), contact = target.querySelector('.beni-sheet-contact'), image = target.querySelector('.beni-paper-image');
  const eyeNodes = [...gaze.querySelectorAll('.beni-sheet-eye')], animations = [life, paper, gaze].flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-')));
  const matrix = n => { const parent = n.parentElement.getScreenCTM(), current = n.getScreenCTM(), m = parent && current ? parent.inverse().multiply(current) : null;return m ? { a:m.a,b:m.b,c:m.c,d:m.d,e:m.e,f:m.f } : null; };
  const feature = selector => { const n = target.querySelector(selector), s = getComputedStyle(n);let opacity = 1;for (let p = n; p && p !== target; p = p.parentElement) opacity *= Number(getComputedStyle(p).opacity);return { count: target.querySelectorAll(selector).length, visibility: s.visibility, opacity, ownOpacity: Number(s.opacity), display: s.display }; };
  const style = getComputedStyle(life), ps = getComputedStyle(paper), gs = getComputedStyle(gaze), xy = gs.translate === 'none' ? [0,0] : gs.translate.split(' ').map(parseFloat), outer = style.transform;
  return { visual: target.dataset.beniVisual, pose: target.dataset.beniPose, ambient: target.dataset.beniAmbient, working: target.dataset.beniWorking, speaking: target.dataset.beniSpeaking,
    asset: { status: mark.dataset.beniAssetStatus, href: image.getAttribute('href'), count: target.querySelectorAll('.beni-paper-image').length, x: image.getAttribute('x'), y: image.getAttribute('y'), width: image.getAttribute('width'), height: image.getAttribute('height'), markWidth: mark.getBoundingClientRect().width, markHeight: mark.getBoundingClientRect().height },
    animations: animations.map(a => ({ name:a.animationName,state:a.playState,start:a.startTime,time:a.currentTime,duration:a.effect.getTiming().duration,iterations:a.effect.getTiming().iterations })),
    life: { x:parseFloat(style.x),y:parseFloat(style.y),width:parseFloat(style.width),height:parseFloat(style.height),transform:style.transform },
    paper: { rotation:parseFloat(ps.rotate)||0,origin:ps.transformOrigin,box:ps.transformBox,matrix:matrix(paper),children:[...paper.children].map(n=>n.classList[0]) },
    gaze: { x:xy[0],y:xy[1]||0,matrix:matrix(gaze) },
    eyes: eyeNodes.map(n => ({ d:n.getAttribute('d'),current:getComputedStyle(n).d,transform:n.getAttribute('transform'),matrix:matrix(n),clocks:n.getAnimations().length })),
    ground: { cx:contact.getAttribute('cx'),cy:contact.getAttribute('cy'),rx:contact.getAttribute('rx'),ry:contact.getAttribute('ry'),transform:getComputedStyle(contact).transform,matrix:matrix(contact),clocks:contact.getAnimations().length },
    outer,outerA:outer==='none'?1:new DOMMatrix(outer).a,markTransform:getComputedStyle(mark).transform,
    features:{front:feature('.beni-sheet-front'),eyes:feature('.beni-sheet-eyes')},
    frontChildren:[...target.querySelector('.beni-sheet-front').children].map(n=>n.classList[0]),frontDescendants:target.querySelector('.beni-sheet-front').querySelectorAll('*').length,
    pathCount:paper.querySelectorAll('path').length,ellipseEyes:gaze.querySelectorAll('ellipse').length,
    extraFeatures:target.querySelectorAll('.beni-sheet-tie,.beni-sheet-collar,.beni-sheet-body,.beni-sheet-fold,.beni-geometry-path,[class*="beni-sheet-tie-"],[class*="beni-sheet-collar-"]').length };
}

// Observe the real finite CSS flip from the pose mutation through its terminal
// frame. No timeout sleeps, synthetic pose changes or animation seeking.
function watchFacingTransition([selector, pose]) {
  const target = document.querySelector(selector), mark = target.querySelector('.beni-sheet-life');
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
  context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'no-preference' }); await install(context);await context.addInitScript({content:'window.__lifeSnapshot = '+nativeState.toString()});
  const page = await context.newPage(); page.setDefaultTimeout(10000); page.on('pageerror', e => errors.push(e.message));
  const assetResponse = page.waitForResponse(r => new URL(r.url()).pathname.endsWith('/beni-assets/beni-paper-reference-v1.png'));
  await page.goto(BASE + '/app');
  const trigger = page.locator('#beni-button'), toggle = page.locator('#beni-motion-toggle');
  await page.locator('#beni-button .beni-mark[data-beni-asset-status="ready"]').waitFor();
  const assetHTTP = await assetResponse, assetBytes = await assetHTTP.body(), assetSHA = createHash('sha256').update(assetBytes).digest('hex');
  const assetBinding = await trigger.evaluate(n => ({ href:n.querySelector('.beni-paper-image').getAttribute('href'),script:[...document.scripts].find(s=>s.src&&new URL(s.src).pathname.endsWith('/beni-identity.js'))?.src }));
  check(assetHTTP.status()===200&&assetBytes.length===1043378&&assetSHA==='7645f7f9992f04d2a047e2bdfb7d768258e693badf55d76a7107c59475bdf252'&&new URL(assetHTTP.url()).origin===BASE&&assetBinding.href===assetHTTP.url()&&assetBinding.href===new URL('./beni-assets/beni-paper-reference-v1.png',assetBinding.script).href,'actual same-origin version-bound PNG returns HTTP200 exact bytes and hash before ready artwork is tested');
  await page.locator('#beni-button[data-beni-visual="idle"][data-beni-working="false"]').waitFor(); await page.mouse.move(0, 0); await page.locator('#theme-toggle').focus();
  await page.waitForFunction(() => document.querySelector('#beni-button .beni-sheet-life').getAnimations().some(a => a.animationName === 'beni-weight-shift' && a.playState === 'running' && a.currentTime > 0));
  const initial = await trigger.evaluate(() => ({ preference: sessionStorage.getItem('vindex.beni.ambient.v1'), box: (() => { const r = document.querySelector('#beni-button').getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height }; })() }));
  check(initial.preference === 'true', 'available per-tab boolean preference defaults on');
  const progress = await page.evaluate(async () => {
    const target = document.querySelector('#beni-button'), life = target.querySelector('.beni-sheet-life'), paper = target.querySelector('.beni-sheet-paper'), gaze = target.querySelector('.beni-sheet-eyes'), eyes = [...gaze.querySelectorAll('.beni-sheet-eye')], contact = target.querySelector('.beni-sheet-contact'), image = target.querySelector('.beni-paper-image'), nodes = [life,paper,gaze];
    const animations = nodes.flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-')));
    // CSS retains play-state ownership: never call CSSAnimation.pause()/play().
    nodes.forEach(n=>n.style.setProperty('animation-play-state','paused'));getComputedStyle(life).animationPlayState;
    animations.forEach(a=>{a.currentTime=2000;});await new Promise(requestAnimationFrame);
    const first=window.__lifeSnapshot('#beni-button');
    animations.forEach(a=>{a.currentTime=6000;});await new Promise(requestAnimationFrame);
    const second=window.__lifeSnapshot('#beni-button');nodes.forEach(n=>n.style.removeProperty('animation-play-state'));await new Promise(requestAnimationFrame);
    window.__lifeNodes={target,life,paper,gaze,eyes,contact,image,animations,starts:animations.map(a=>a.startTime)};
    return {first,second,names:animations.map(a=>a.animationName),durations:animations.map(a=>a.effect.getTiming().duration),iterations:animations.map(a=>a.effect.getTiming().iterations)};
  });
  const eyeHashes=['5e3061c5a2be889ad283b44633f742ab0366b039b79c808a530bf44a937a4d9a','fd692c234ae7ceb36f2b0a3424712cd1d453e9b7f4bbb731e90e749094449554'];
  const fullEyes=eyes=>eyes.length===2&&eyes.every((e,i)=>createHash('sha256').update(e.d).digest('hex')===eyeHashes[i]&&e.transform===null&&e.clocks===0);
  const eyesOnly=state=>state.extraFeatures===0&&state.frontChildren.length===1&&state.frontChildren[0]==='beni-sheet-eyes'&&state.frontDescendants===3&&state.pathCount===4&&state.ellipseEyes===0;
  const leanMatches=(paper,degrees)=>{
    const a=degrees*Math.PI/180,c=Math.cos(a),sn=Math.sin(a),m=paper.matrix;
    return paper.rotation===degrees&&paper.origin==='16px 37.5px'&&paper.box==='view-box'&&m&&Math.abs(m.a-c)<.0001&&Math.abs(m.b-sn)<.0001&&Math.abs(m.c+sn)<.0001&&Math.abs(m.d-c)<.0001&&Math.abs(m.e-(16-16*c+37.5*sn))<.0001&&Math.abs(m.f-(37.5-16*sn-37.5*c))<.0001;
  };
  check([progress.first,progress.second].every(s=>s.asset.count===1&&s.asset.status==='ready'&&s.asset.markWidth===64&&s.asset.markHeight===80&&s.paper.children.join('|')==='beni-paper-image|beni-sheet-front|beni-sheet-ready'&&eyesOnly(s))&&leanMatches(progress.first.paper,2.4)&&leanMatches(progress.second.paper,-2.4),'one actual reference bitmap with two traced capsules leans rigidly both ways about the bottom anchor');
  check(fullEyes(progress.first.eyes)&&fullEyes(progress.second.eyes)&&progress.first.eyes.every((e,i)=>e.d===progress.second.eyes[i].d&&e.current===progress.second.eyes[i].current)&&Math.abs(progress.first.gaze.x-.25)<.0001&&progress.first.gaze.y===0&&Math.abs(progress.second.gaze.x+.25)<.0001&&Math.abs(progress.second.gaze.y-.05)<.0001,'both fixed traced capsule contours glance left and right without morphing shape');
  check(Math.abs(progress.first.life.x-2)<.0001&&Math.abs(progress.first.life.y+.25)<.0001&&Math.abs(progress.second.life.x+.4)<.0001&&Math.abs(progress.second.life.y+.1)<.0001&&[progress.first,progress.second].every(s=>Math.abs(s.life.width-30.4)<.0001&&s.life.height===40&&s.markTransform==='none'),'native viewport shift and yaw reach the exact restrained poses inside the fixed outer mark');
  check(progress.durations.length===3&&progress.durations.every(t=>t===8000)&&progress.iterations.every(t=>t===Infinity)&&new Set(progress.names).size===3&&['beni-weight-shift','beni-weight-lean','beni-weight-look'].every(n=>progress.names.includes(n)),'reference artwork owns exactly three continuous native eight-second clocks');
  check(JSON.stringify(progress.first.ground)===JSON.stringify(progress.second.ground)&&progress.first.ground.clocks===0&&progress.first.ground.transform==='none','actual contact shadow stays stationary while the whole paper plane moves');
  await page.waitForFunction(() => { const target = document.querySelector('#beni-button'), front = getComputedStyle(target.querySelector('.beni-sheet-front'));return front.visibility === 'visible' && Number(front.opacity) === 1 && !target.querySelector('.beni-sheet-life').getAnimations().some(a => a.transitionProperty === 'transform'); });
  const frontIdentity = await page.evaluate(nativeState, '#beni-button');
  check(Object.values(frontIdentity.features).every(f => f.count === 1 && f.visibility === 'visible' && f.opacity === 1 && f.display !== 'none') && fullEyes(frontIdentity.eyes) && eyesOnly(frontIdentity), 'front identity visibly contains only the two fixed traced eyes on the reference bitmap with no extra facial feature');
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
  const quiet = await page.evaluate(() => { const old=__lifeNodes,target=document.querySelector('#beni-button'),life=target.querySelector('.beni-sheet-life'),paper=target.querySelector('.beni-sheet-paper'),gaze=target.querySelector('.beni-sheet-eyes'),eyes=[...gaze.querySelectorAll('.beni-sheet-eye')],animations=[life,paper,gaze].flatMap(n=>n.getAnimations().filter(a=>a.animationName?.startsWith('beni-weight-')));return life===old.life&&paper===old.paper&&gaze===old.gaze&&target.querySelector('.beni-paper-image')===old.image&&target.querySelector('.beni-sheet-contact')===old.contact&&eyes.length===2&&eyes.every((n,i)=>n===old.eyes[i])&&animations.length===3&&animations.every((a,i)=>a===old.animations[i]&&a.startTime===old.starts[i]); });
  check(quiet && requests.length > beforeQuiet, 'actual quiet foreground GET preserves SVG nodes, native animations and their start times');
  await trigger.hover(); await page.waitForFunction(() => [...document.querySelectorAll('#beni-button .beni-sheet-life,#beni-button .beni-sheet-paper,#beni-button .beni-sheet-eyes')].flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-'))).every(a => a.playState === 'paused')); check(true, 'pointer hover suspends decorative movement');
  await trigger.click(); await page.locator('#beni-panel[open]').waitFor(); await page.mouse.move(0, 0);
  await page.locator('#beni-title .beni-mark[data-beni-asset-status="ready"]').waitFor();
  await page.locator('#beni-title[data-beni-visual="idle"][data-beni-working="false"]').waitFor();
  await page.waitForFunction(() => document.querySelector('#beni-title .beni-sheet-life').getAnimations().some(a => a.playState === 'running'));
  check(await page.locator('#beni-close').evaluate(n => n === document.activeElement && !n.matches(':focus-visible')), 'normal mouse opening keeps close focus without permanently freezing header motion');
  const control = await toggle.evaluate(n => ({ label: n.getAttribute('aria-label'), pressed: n.getAttribute('aria-pressed'), title: n.title, width: n.getBoundingClientRect().width, height: n.getBoundingClientRect().height, live: n.getAttribute('aria-live') }));
  check(control.label === 'Animacija Benija' && control.pressed === 'true' && /Zaustavi/.test(control.title) && control.width >= 44 && control.height >= 44 && control.live === null, 'one accessible 44px wave control has a constant label and no announcement');
  await page.waitForFunction(() => { const target = document.querySelector('#beni-title'), front = getComputedStyle(target.querySelector('.beni-sheet-front'));return front.visibility === 'visible' && Number(front.opacity) === 1 && !target.querySelector('.beni-sheet-life').getAnimations().some(a => a.transitionProperty === 'transform'); });
  await shot(page, 'life-desktop.png');
  await page.keyboard.press('Shift+Tab');
  check(await toggle.evaluate(n => n === document.activeElement && n.matches(':focus-visible')), 'keyboard reaches the new motion control from the unchanged close focus');
  await page.waitForFunction(() => [...document.querySelectorAll('#beni-title .beni-sheet-life,#beni-title .beni-sheet-paper,#beni-title .beni-sheet-eyes')].flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-'))).every(a => a.playState === 'paused')); check(true, 'visible keyboard focus suspends header motion');
  await page.keyboard.press('Space');
  check(await toggle.getAttribute('aria-pressed') === 'false' && await page.evaluate(() => sessionStorage.getItem('vindex.beni.ambient.v1') === 'false' && [...document.querySelectorAll('#beni-title .beni-sheet-life,#beni-title .beni-sheet-paper,#beni-title .beni-sheet-eyes')].flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-'))).length === 0), 'explicit pause persists only a boolean and removes ambient animation');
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
  check(intoBack.finiteWorking.length === 1 && intoBack.finiteWorking[0].id === 'beni-working' && intoBack.finiteWorking[0].duration === 420 && intoBack.finiteWorking[0].iterations === 1 && intoBack.finiteWorking[0].target === 'beni-sheet-paper', 'real work retains its separate finite 420ms whole-paper pulse outside the continuous geometry clock count');
  const back = await page.evaluate(nativeState, '#beni-title');
  check(back.working === 'true' && back.pose === 'back' && Object.values(back.features).every(f => f.count === 1 && f.visibility === 'hidden' && f.opacity === 0) && back.animations.length === 3 && back.outerA === -1 && fullEyes(back.eyes) && eyesOnly(back) && JSON.stringify(back.ground) === JSON.stringify(frontIdentity.ground), 'actual held refresh hides every front feature while all three native work clocks retain fixed capsule contours and stationary contact shadow');
  const workingProgress = await page.evaluate(async () => {
    const target = document.querySelector('#beni-title'), nodes = [...target.querySelectorAll('.beni-sheet-life,.beni-sheet-paper,.beni-sheet-eyes')], animations = nodes.flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-'))), before = animations.map(a => a.currentTime), starts = animations.map(a => a.startTime), paper = target.querySelector('.beni-sheet-paper'), beforeRotation = getComputedStyle(paper).rotate;
    for (let frame = 0; frame < 8; frame++) await new Promise(requestAnimationFrame);
    const current = nodes.flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-')));
    return { count: animations.length, before, after: current.map(a => a.currentTime), same: current.length === animations.length && current.every((a, i) => a === animations[i] && a.startTime === starts[i]), paperChanged: beforeRotation !== getComputedStyle(paper).rotate };
  });
  if (SHOTS) await writeFile(join(SHOTS, 'life-working-proof.json'), JSON.stringify({ back, intoBack, workingProgress }, null, 2));
  check(workingProgress.count === 3 && workingProgress.same && workingProgress.paperChanged && workingProgress.after.every((time, i) => time > workingProgress.before[i]), 'held real reconcile advances all three existing back-pose clocks and visible whole-paper lean without scripted seeking');
  await shot(page, 'life-back-moving.png');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.waitForFunction(() => document.querySelector('#beni-motion-toggle').disabled && document.querySelector('#beni-title').dataset.beniAmbient === 'false');
  const reducedBack = await page.evaluate(nativeState, '#beni-title'); if (SHOTS) await writeFile(join(SHOTS, 'life-reduced-proof.json'), JSON.stringify(reducedBack, null, 2)); check(reducedBack.pose === 'back' && Object.values(reducedBack.features).every(f => f.visibility === 'hidden' && f.opacity === 0) && reducedBack.animations.length === 0 && reducedBack.life.x === 0 && reducedBack.life.y === 0 && reducedBack.life.width === 32 && reducedBack.life.height === 40 && leanMatches(reducedBack.paper,0) && fullEyes(reducedBack.eyes) && reducedBack.gaze.x === 0 && reducedBack.gaze.y === 0 && reducedBack.outerA === -1 && reducedBack.markTransform === 'none', 'reduced motion restores full 32x40 paper and fixed capsule geometry while the correct mirrored back and stationary ground remain');
  await shot(page, 'life-back.png');
  await page.emulateMedia({ reducedMotion: 'no-preference' });await page.waitForFunction(() => !document.querySelector('#beni-motion-toggle').disabled);
  await page.evaluate(watchFacingTransition, ['#beni-title', 'front']);
  const repaired = page.waitForResponse(r => new URL(r.url()).pathname === '/api/beni' && r.request().method() === 'GET'); releaseRepair(); repairBarrier = null; await repaired;
  await page.locator('#beni-title[data-beni-working="false"]').waitFor();
  const fromBack = await page.evaluate(() => __lifeFacing);
  check(smoothFacing(fromBack, 1), 'real successful reconcile returns smoothly in 300ms to the exact front terminal');
  await page.waitForFunction(() => { const front = getComputedStyle(document.querySelector('#beni-title .beni-sheet-front'));return front.visibility === 'visible' && Number(front.opacity) === 1; });
  const returned = await page.evaluate(nativeState, '#beni-title');
  check(Object.values(returned.features).every(f => f.visibility === 'visible' && f.opacity === 1) && returned.animations.length === 3 && fullEyes(returned.eyes) && eyesOnly(returned), 'finished return restores only unchanged traced eyes while native work motion becomes idle motion');
  check(await toggle.getAttribute('aria-pressed') === 'true', 'OS motion restoration restores the saved enabled preference');
  await page.setViewportSize({ width: 390, height: 844 }); await page.emulateMedia({ reducedMotion: 'reduce' });
  check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth && document.querySelector('#beni-panel').scrollWidth <= innerWidth), '390px panel has no horizontal overflow');
  for (const id of ['beni-motion-toggle', 'beni-close']) check(await page.locator('#' + id).evaluate(n => { const r = n.getBoundingClientRect(); return r.width >= 44 && r.height >= 44 && r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight; }), '390px header retains visible tap zone for ' + id);
  await shot(page, 'life-390.png');
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.locator('#beni-refresh').focus(); await page.mouse.move(0, 0);
  await page.waitForFunction(() => document.querySelector('#beni-title .beni-sheet-life').getAnimations().some(a => a.playState === 'running'));
  const mobileProgress = await page.evaluate(async () => {
    const animations = [...document.querySelectorAll('#beni-title .beni-sheet-life,#beni-title .beni-sheet-paper,#beni-title .beni-sheet-eyes')].flatMap(n => n.getAnimations().filter(a => a.animationName?.startsWith('beni-weight-')));
    const before = animations.map(a => a.currentTime);
    for (let frame = 0; frame < 8; frame++) await new Promise(requestAnimationFrame);
    return { before, after: animations.map(a => a.currentTime) };
  });
  check(mobileProgress.before.length === 3 && mobileProgress.after.every((time, i) => time > mobileProgress.before[i]) && fullEyes((await page.evaluate(nativeState, '#beni-title')).eyes), '390px all three native lean yaw and full-size eye clocks advance with motion enabled');
  await shot(page, 'life-390-moving.png');
  failure = true;
  const unavailable = page.waitForResponse(r => new URL(r.url()).pathname === '/api/beni' && r.status() === 503); await page.evaluate(() => __lifeForeground.advance()); await unavailable;
  await page.locator('#beni-title[data-beni-visual="unknown"]').waitFor(); check((await page.evaluate(nativeState, '#beni-title')).animations.length === 0, 'unknown source state never keeps decorative motion running');
  failure = false; const restored = page.waitForResponse(r => new URL(r.url()).pathname === '/api/beni' && r.status() === 200); await page.evaluate(() => dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))); await restored;
  await page.locator('#beni-title[data-beni-visual="idle"]').waitFor(); await page.evaluate(() => dispatchEvent(new Event('pagehide')));
  await page.locator('#beni-title[data-beni-visual="unknown"]').waitFor(); check((await page.evaluate(nativeState, '#beni-title')).animations.length === 0, 'existing pagehide clearing stops ambient motion through the unknown presentation');
  assetErrorContext = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'no-preference' });await install(assetErrorContext);
  await assetErrorContext.route('**/beni-assets/beni-paper-reference-v1.png', route => route.fulfill({ status:404,contentType:'text/plain',body:'Synthetic asset error' }));
  const assetErrorPage = await assetErrorContext.newPage();assetErrorPage.setDefaultTimeout(10000);assetErrorPage.on('pageerror', e => errors.push(e.message));
  const failedImageHTTP = assetErrorPage.waitForResponse(r => new URL(r.url()).pathname.endsWith('/beni-assets/beni-paper-reference-v1.png') && r.status() === 404);
  await assetErrorPage.goto(BASE + '/app');await failedImageHTTP;await assetErrorPage.locator('#beni-button .beni-mark[data-beni-asset-status="error"]').waitFor();
  await assetErrorPage.locator('#beni-button[data-beni-visual="idle"][data-beni-working="false"]').waitFor();await assetErrorPage.locator('#beni-button').click();await assetErrorPage.locator('#beni-panel[open]').waitFor();
  await assetErrorPage.locator('#beni-title .beni-mark[data-beni-asset-status="error"]').waitFor();
  const failedAsset = await assetErrorPage.evaluate(() => ({ marks:[...document.querySelectorAll('#beni-button .beni-mark,#beni-title .beni-mark')].map(n=>({ status:n.dataset.beniAssetStatus,paperOpacity:Number(getComputedStyle(n.querySelector('.beni-sheet-life')).opacity),groundOpacity:Number(getComputedStyle(n.querySelector('.beni-sheet-contact')).opacity),images:n.querySelectorAll('image').length })),buttonVisible:document.querySelector('#beni-button').getClientRects().length>0,panelOpen:document.querySelector('#beni-panel').open,statusText:document.querySelector('#beni-header-status').textContent,visual:document.querySelector('#beni-title').dataset.beniVisual }));
  check(failedAsset.marks.length===2&&failedAsset.marks.every(n=>n.status==='error'&&n.paperOpacity===0&&n.groundOpacity===0&&n.images===1)&&failedAsset.buttonVisible&&failedAsset.panelOpen&&failedAsset.statusText.length>0&&failedAsset.visual==='idle','actual failed PNG load hides paper and ground without fallback art while existing text and functional panel remain available');
  blockedContext = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'no-preference' }); await install(blockedContext, true);
  const blocked = await blockedContext.newPage(); blocked.setDefaultTimeout(10000); blocked.on('pageerror', e => errors.push(e.message)); await blocked.goto(BASE + '/app');
  await blocked.locator('#beni-button[data-beni-visual="idle"]').waitFor(); await blocked.locator('#beni-button').click();
  check(await blocked.locator('#beni-motion-toggle').isDisabled() && await blocked.locator('#beni-motion-toggle').getAttribute('aria-pressed') === 'false' && /nije dostupno/.test(await blocked.locator('#beni-motion-toggle').getAttribute('title')) && (await blocked.evaluate(nativeState, '#beni-title')).animations.length === 0, 'blocked per-tab storage leaves real Beni usable and decorative motion static');
  check(external.length === 0 && errors.length === 0 && !requests.some(r => r.path.includes('/speech/')), 'ambient controls perform no external, speech or provider request');
  const proof = { class: 'APP_UI_HTTP_DOUBLES', runtime: 'Actual V2 modules, same-origin reference PNG, native Chrome SVG geometry CSS; loopback Beni HTTP responses are explicit doubles', asset_http:{status:assetHTTP.status(),bytes:assetBytes.length,sha256:assetSHA,binding:assetBinding}, failedAsset, native_progress: { ...progress, iterations: progress.iterations.map(() => 'infinite'), clockProgress, mobileProgress, workingProgress }, facing_transitions: { intoBack, fromBack }, frontIdentity, back, reducedBack, returned, quiet_same_nodes_and_animations: quiet, checks, screenshots, provider_requests: external.length, speech_requests: 0, actual_backend_auth_db: 'NOT_TESTED', real_speech_mode: 'COVERED_SEPARATELY_BY_EXISTING_FULL_AUDIO_CI', appearance_acceptance:'PENDING_USER_REVIEW_NOT_GO', component_geometry: 'One real alpha reference PNG on a whole-paper plane; two immutable traced capsule paths; stationary contact shadow; three actual native clocks and relative SVG matrices proving anchored rotation; no substitute paper/fold vectors' };
  if (SHOTS) await writeFile(join(SHOTS, 'life-proof.json'), JSON.stringify(proof, null, 2)); console.log(JSON.stringify({ scenario: 'beni-life', class: proof.class, checks: checks.length, screenshots, provider_requests: 0 }));
} finally {
  if (repairBarrier && releaseRepair) { releaseRepair();repairBarrier = null; }
  try { if (assetErrorContext) await assetErrorContext.close();if (blockedContext) await blockedContext.close(); if (context) await context.close(); }
  finally { try { if (browser) await browser.close(); } finally {
    await fixture.zatvori();
    const closed = await new Promise(resolve => { const socket = net.connect({ host: '127.0.0.1', port: fixture.port });socket.once('connect', () => { socket.destroy();resolve(false); });socket.once('error', e => resolve(e.code === 'ECONNREFUSED'));socket.setTimeout(1000, () => { socket.destroy();resolve(false); }); });
    const resources = { server_exited: true, browser_closed: !!browser && !browser.isConnected(), port_closed: closed, node_pid: process.pid, port: fixture.port };
    if (SHOTS) { await mkdir(SHOTS, { recursive: true });await writeFile(join(SHOTS, 'resources.json'), JSON.stringify(resources, null, 2)); }
    console.log(JSON.stringify({ scope: 'beni-life-ui', node_pid: process.pid, loopback_port: fixture.port, own_browser_and_fixture_closed: closed }));assert.equal(closed, true, 'owned loopback fixture port closed');
  } }
}
