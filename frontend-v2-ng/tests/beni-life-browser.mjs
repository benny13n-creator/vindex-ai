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
  const target = document.querySelector(selector), mark = target.querySelector('.beni-mark'), life = target.querySelector('.beni-sheet-life'), paper = target.querySelector('.beni-sheet-paper'), upper=target.querySelector('.beni-paper-upper'),lower=target.querySelector('.beni-paper-lower'),gaze = target.querySelector('.beni-sheet-eyes'),expression=target.querySelector('.beni-eye-expression'),blink=target.querySelector('.beni-eye-blink'),contact = target.querySelector('.beni-sheet-contact');
  const masters=[...mark.querySelectorAll('defs image')],layers=[...mark.querySelectorAll('.beni-paper-layer')],image=masters.find(n=>'#'+n.id===layers[0].getAttribute('href'));
  const eyeNodes = [...gaze.querySelectorAll('.beni-sheet-eye')], animations = [life,paper,upper,gaze,expression,blink].flatMap(n => n.getAnimations().filter(a => a.animationName));
  const matrix = n => { const parent = n.parentElement.getScreenCTM(), current = n.getScreenCTM(), m = parent && current ? parent.inverse().multiply(current) : null;return m ? { a:m.a,b:m.b,c:m.c,d:m.d,e:m.e,f:m.f } : null; };
  const feature = selector => { const n = target.querySelector(selector), s = getComputedStyle(n);let opacity = 1;for (let p = n; p && p !== target; p = p.parentElement) opacity *= Number(getComputedStyle(p).opacity);return { count: target.querySelectorAll(selector).length, visibility: s.visibility, opacity, ownOpacity: Number(s.opacity), display: s.display }; };
  const style = getComputedStyle(life), ps = getComputedStyle(paper), gs = getComputedStyle(gaze), xy = gs.translate === 'none' ? [0,0] : gs.translate.split(' ').map(parseFloat), outer = style.transform;
  const pair=value=>value==='none'?[1,1]:value.split(' ').map(Number);
  return { visual: target.dataset.beniVisual, pose: target.dataset.beniPose, ambient: target.dataset.beniAmbient, working: target.dataset.beniWorking, speaking: target.dataset.beniSpeaking,listening:target.dataset.beniListening,
    asset: { status: mark.dataset.beniAssetStatus,artwork:mark.dataset.beniArtwork,href: image.getAttribute('href'),count:masters.length,layers:layers.map(n=>n.getAttribute('href')), x: image.getAttribute('x'), y: image.getAttribute('y'), width: image.getAttribute('width'), height: image.getAttribute('height'), markWidth: mark.getBoundingClientRect().width, markHeight: mark.getBoundingClientRect().height },
    animations: animations.map(a => ({ name:a.animationName,state:a.playState,start:a.startTime,time:a.currentTime,duration:a.effect.getTiming().duration,iterations:a.effect.getTiming().iterations===Infinity?'infinite':a.effect.getTiming().iterations })),
    life: { x:parseFloat(style.x),y:parseFloat(style.y),width:parseFloat(style.width),height:parseFloat(style.height),origin:style.transformOrigin,matrix:matrix(life),transform:style.transform },
    paper: { rotation:parseFloat(ps.rotate)||0,scale:pair(ps.scale),origin:ps.transformOrigin,box:ps.transformBox,matrix:matrix(paper),children:[...paper.children].map(n=>n.classList[0]) },upper:{origin:getComputedStyle(upper).transformOrigin,matrix:matrix(upper)},lower:{matrix:matrix(lower)},expression:pair(getComputedStyle(expression).scale),blink:pair(getComputedStyle(blink).scale),
    gaze: { x:xy[0],y:xy[1]||0,matrix:matrix(gaze) },
    eyes: eyeNodes.map(n => ({ d:n.getAttribute('d'),current:getComputedStyle(n).d,transform:n.getAttribute('transform'),matrix:matrix(n),clocks:n.getAnimations().length })),
    ground: { cx:contact.getAttribute('cx'),cy:contact.getAttribute('cy'),rx:contact.getAttribute('rx'),ry:contact.getAttribute('ry'),transform:getComputedStyle(contact).transform,matrix:matrix(contact),clocks:contact.getAnimations().length },
    outer,outerA:outer==='none'?1:new DOMMatrix(outer).a,markTransform:getComputedStyle(mark).transform,
    features:{front:feature('.beni-sheet-front'),eyes:feature('.beni-sheet-eyes'),glasses:feature('.beni-working-glasses')},
    frontTransform:target.querySelector('.beni-sheet-front').getAttribute('transform'),frontChildren:[...target.querySelector('.beni-sheet-front').children].map(n=>n.classList[0]),frontDescendants:target.querySelector('.beni-sheet-front').querySelectorAll('*').length,
    pathCount:paper.querySelectorAll('path').length,ellipseEyes:gaze.querySelectorAll('ellipse').length,
    extraFeatures:target.querySelectorAll('.beni-sheet-tie,.beni-sheet-collar,.beni-sheet-mouth,.beni-sheet-tongue,.beni-sheet-body,.beni-sheet-fold,.beni-geometry-path,[class*="beni-sheet-tie-"],[class*="beni-sheet-collar-"]').length };
}
const IDLE_CLOCKS={'beni-weight-shift':4000,'beni-weight-lean':4000,'beni-upper-look':5000,'beni-upper-gaze':5000,'beni-natural-blink':7400};
const WORK_CLOCKS={'beni-focused-shift':2800,'beni-focused-nod':2800,'beni-read-look':2200,'beni-work-expression':3200,'beni-natural-blink':7400};
const LISTEN_CLOCKS={'beni-listening-nod':3800,'beni-natural-blink':7400};
const near=(a,b)=>Math.abs(a-b)<.0001;
const identity=m=>m&&near(m.a,1)&&near(m.b,0)&&near(m.c,0)&&near(m.d,1)&&near(m.e,0)&&near(m.f,0);
const clocksMatch=(s,expected)=>s.animations.length===Object.keys(expected).length&&new Set(s.animations.map(a=>a.name)).size===s.animations.length&&s.animations.every(a=>expected[a.name]===a.duration&&a.iterations==='infinite');
async function naturalProgress(page,selector){return page.evaluate(async selector=>{const nodes=[...document.querySelector(selector).querySelectorAll('.beni-sheet-life,.beni-sheet-paper,.beni-paper-upper,.beni-sheet-eyes,.beni-eye-expression,.beni-eye-blink')],animations=nodes.flatMap(n=>n.getAnimations().filter(a=>a.animationName));const initialStarts=animations.map(a=>a.startTime),initiallyPending=animations.map(a=>a.pending);await Promise.all(animations.map(a=>a.ready));const before=animations.map(a=>a.currentTime),starts=animations.map(a=>a.startTime);for(let frame=0;frame<8;frame++)await new Promise(requestAnimationFrame);const after=nodes.flatMap(n=>n.getAnimations().filter(a=>a.animationName));return {names:animations.map(a=>a.animationName),initialStarts,initiallyPending,readyStarts:starts,afterStarts:after.map(a=>a.startTime),before,after:after.map(a=>a.currentTime),same:after.length===animations.length&&after.every((a,i)=>a===animations[i]&&a.startTime===starts[i]),running:after.every(a=>a.playState==='running')};},selector);}
const advanced=(p,count)=>p.before.length===count&&p.same&&p.running&&p.after.every((time,i)=>time>p.before[i]);
try {
  if (process.env.VX_BROWSER_DOWNLOADS) await mkdir(process.env.VX_BROWSER_DOWNLOADS, { recursive: true });
  browser = await chromium.launch({ channel: process.env.VX_BROWSER_CHANNEL || undefined, downloadsPath: process.env.VX_BROWSER_DOWNLOADS });
  context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'no-preference' }); await install(context);await context.addInitScript({content:'window.__lifeSnapshot = '+nativeState.toString()});
  const page = await context.newPage(); page.setDefaultTimeout(10000); page.on('pageerror', e => errors.push(e.message));
  const assetResponses=['beni-paper-upright-v2.png','beni-paper-reference-v1.png'].map(name=>page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/beni-assets/'+name)));
  await page.goto(BASE + '/app');
  const trigger = page.locator('#beni-button'), toggle = page.locator('#beni-motion-toggle');
  await page.locator('#beni-button .beni-mark[data-beni-asset-status="ready"]').waitFor();
  const assetHTTP=[];for(const pending of assetResponses){const r=await pending,bytes=await r.body();assetHTTP.push({status:r.status(),url:r.url(),bytes:bytes.length,sha256:createHash('sha256').update(bytes).digest('hex')});}
  const assetBinding=await trigger.evaluate(n=>({masters:[...n.querySelectorAll('defs image')].map(x=>x.getAttribute('href')),script:[...document.scripts].find(s=>s.src&&new URL(s.src).pathname.endsWith('/beni-identity.js'))?.src}));
  const expectedAssets=[['beni-paper-upright-v2.png',1364086,'fd7be06a830def1762ccfdf5282075d211d2eda98836a55d0d705b7646062e47'],['beni-paper-reference-v1.png',1043378,'7645f7f9992f04d2a047e2bdfb7d768258e693badf55d76a7107c59475bdf252']];
  check(assetHTTP.every((r,i)=>r.status===200&&r.bytes===expectedAssets[i][1]&&r.sha256===expectedAssets[i][2]&&new URL(r.url).origin===BASE&&r.url===new URL('./beni-assets/'+expectedAssets[i][0],assetBinding.script).href&&assetBinding.masters.includes(r.url)),'both fixed same-origin version-bound PNGs return HTTP200 with exact approved bytes and hashes');
  await page.locator('#beni-button[data-beni-visual="idle"][data-beni-working="false"]').waitFor(); await page.mouse.move(0, 0); await page.locator('#theme-toggle').focus();
  await page.waitForFunction(() => document.querySelector('#beni-button .beni-sheet-life').getAnimations().some(a => a.animationName === 'beni-weight-shift' && a.playState === 'running' && a.currentTime > 0));
  const initial = await trigger.evaluate(() => ({ preference: sessionStorage.getItem('vindex.beni.ambient.v1'), box: (() => { const r = document.querySelector('#beni-button').getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height }; })() }));
  check(initial.preference === 'true', 'available per-tab boolean preference defaults on');
  const progress = await page.evaluate(async () => {
    const target = document.querySelector('#beni-button'), life = target.querySelector('.beni-sheet-life'), paper = target.querySelector('.beni-sheet-paper'), gaze = target.querySelector('.beni-sheet-eyes'), eyes = [...gaze.querySelectorAll('.beni-sheet-eye')], contact = target.querySelector('.beni-sheet-contact'), images = [...target.querySelectorAll('defs image')], nodes = [...target.querySelectorAll('.beni-sheet-life,.beni-sheet-paper,.beni-paper-upper,.beni-sheet-eyes,.beni-eye-expression,.beni-eye-blink')];
    const animations = nodes.flatMap(n => n.getAnimations().filter(a => a.animationName));
    // CSS retains play-state ownership: never call CSSAnimation.pause()/play().
    nodes.forEach(n=>n.style.setProperty('animation-play-state','paused'));getComputedStyle(life).animationPlayState;
    const seek=side=>animations.forEach(a=>{a.currentTime=a.animationName==='beni-natural-blink'?0:['beni-upper-look','beni-upper-gaze'].includes(a.animationName)?(side===1?3250:4250):(side===1?1400:2600);});
    seek(1);await new Promise(requestAnimationFrame);
    const first=window.__lifeSnapshot('#beni-button');
    seek(2);await new Promise(requestAnimationFrame);
    const second=window.__lifeSnapshot('#beni-button');nodes.forEach(n=>n.style.removeProperty('animation-play-state'));await new Promise(requestAnimationFrame);
    window.__lifeNodes={target,life,paper,gaze,eyes,contact,images,nodes,animations,starts:animations.map(a=>a.startTime)};
    return {first,second,names:animations.map(a=>a.animationName),durations:animations.map(a=>a.effect.getTiming().duration),iterations:animations.map(a=>a.effect.getTiming().iterations===Infinity?'infinite':a.effect.getTiming().iterations)};
  });
  const eyeHashes=['5e3061c5a2be889ad283b44633f742ab0366b039b79c808a530bf44a937a4d9a','fd692c234ae7ceb36f2b0a3424712cd1d453e9b7f4bbb731e90e749094449554'];
  const fullEyes=eyes=>eyes.length===2&&eyes.every((e,i)=>createHash('sha256').update(e.d).digest('hex')===eyeHashes[i]&&e.transform===null&&e.clocks===0);
  const eyesOnly=state=>state.extraFeatures===0&&state.frontChildren.join('|')==='beni-sheet-eyes|beni-working-glasses'&&state.frontDescendants===9&&state.pathCount===5&&state.ellipseEyes===0;
  const visibleFront=s=>['front','eyes'].every(k=>s.features[k].count===1&&s.features[k].visibility==='visible'&&s.features[k].opacity===1&&s.features[k].display!=='none');
  const leanMatches=(paper,degrees)=>{
    const a=degrees*Math.PI/180,c=Math.cos(a),sn=Math.sin(a),m=paper.matrix;
    return paper.rotation===degrees&&paper.origin==='16px 37.5px'&&paper.box==='view-box'&&m&&Math.abs(m.a-c)<.0001&&Math.abs(m.b-sn)<.0001&&Math.abs(m.c+sn)<.0001&&Math.abs(m.d-c)<.0001&&Math.abs(m.e-(16-16*c+37.5*sn))<.0001&&Math.abs(m.f-(37.5-16*sn-37.5*c))<.0001;
  };
  const upperMatches=(upper,degrees)=>{const k=Math.tan(degrees*Math.PI/180),m=upper.matrix;return upper.origin==='16px 26px'&&m&&near(m.a,1)&&near(m.b,0)&&near(m.c,k)&&near(m.d,1)&&near(m.e,-26*k)&&near(m.f,0);};
  check([progress.first,progress.second].every(s=>s.asset.count===2&&new Set(s.asset.layers).size===1&&s.asset.artwork==='upright-v2'&&s.asset.status==='ready'&&s.asset.markWidth===64&&s.asset.markHeight===80&&s.paper.children.join('|')==='beni-paper-lower|beni-paper-upper'&&eyesOnly(s)&&visibleFront(s)&&s.features.glasses.display==='none')&&leanMatches(progress.first.paper,4.2)&&leanMatches(progress.second.paper,-4.2),'one selected upright paper with original capsules reaches both accepted anchored whole-body lean extrema');
  check(fullEyes(progress.first.eyes)&&fullEyes(progress.second.eyes)&&progress.first.eyes.every((e,i)=>e.d===progress.second.eyes[i].d&&e.current===progress.second.eyes[i].current)&&upperMatches(progress.first.upper,7.5)&&upperMatches(progress.second.upper,-7.5)&&identity(progress.first.lower.matrix)&&identity(progress.second.lower.matrix)&&near(progress.first.gaze.x,-.65)&&near(progress.second.gaze.x,.65)&&progress.first.gaze.y===0&&progress.second.gaze.y===0,'upper paper and congruent capsule gaze look both ways on the five-second clock while the lower layer stays fixed at y26');
  check(near(progress.first.life.x,2.13)&&near(progress.second.life.x,-1.17)&&[progress.first,progress.second].every(s=>s.life.y===0&&near(s.life.width,31.04)&&s.life.height===40&&s.markTransform==='none'),'four-second weight shifts reach the exact held poses without vertical floating or moving the outer mark');
  check(clocksMatch(progress.first,IDLE_CLOCKS)&&clocksMatch(progress.second,IDLE_CLOCKS),'idle owns exactly four-second sway, five-second upper-look and gaze, plus independent7.4s blink clocks');
  check(JSON.stringify(progress.first.ground)===JSON.stringify(progress.second.ground)&&progress.first.ground.clocks===0&&progress.first.ground.transform==='none','actual contact shadow stays stationary while the whole paper plane moves');
  await page.waitForFunction(() => { const target = document.querySelector('#beni-button'), front = getComputedStyle(target.querySelector('.beni-sheet-front'));return front.visibility === 'visible' && Number(front.opacity) === 1 && !target.querySelector('.beni-sheet-life').getAnimations().some(a => a.transitionProperty === 'transform'); });
  const frontIdentity = await page.evaluate(nativeState, '#beni-button');
  check(visibleFront(frontIdentity)&&frontIdentity.features.glasses.display==='none'&&fullEyes(frontIdentity.eyes)&&eyesOnly(frontIdentity),'idle front visibly contains the original eyes while work glasses remain hidden');
  const clockProgress = await page.evaluate(async () => {
    const { animations } = __lifeNodes, before = animations.map(a => a.currentTime);
    for (let frame = 0; frame < 8; frame++) await new Promise(requestAnimationFrame);
    return { before, after: animations.map(a => a.currentTime) };
  });
  check(clockProgress.before.length === 5 && clockProgress.after.every((time, i) => time > clockProgress.before[i]), 'all five native geometry and blink clocks advance without scripted seeking between observations');
  const boxAfter = await trigger.evaluate(n => { const r = n.getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height }; }); check(JSON.stringify(boxAfter) === JSON.stringify(initial.box), 'native inner motion never changes the trigger click zone');
  const beforeQuiet = requests.length, beforeRender = await page.evaluate(() => __lifeRenders), quietResponse = page.waitForResponse(r => new URL(r.url()).pathname === '/api/beni' && r.request().method() === 'GET');
  await page.evaluate(() => __lifeForeground.advance()); await quietResponse;
  await page.waitForFunction(before => __lifeRenders > before, beforeRender);
  await page.waitForFunction(() => document.querySelector('#beni-button').dataset.beniWorking === 'false');
  const quiet = await page.evaluate(() => { const old=__lifeNodes,target=document.querySelector('#beni-button'),nodes=[...target.querySelectorAll('.beni-sheet-life,.beni-sheet-paper,.beni-paper-upper,.beni-sheet-eyes,.beni-eye-expression,.beni-eye-blink')],eyes=[...target.querySelectorAll('.beni-sheet-eye')],images=[...target.querySelectorAll('defs image')],animations=nodes.flatMap(n=>n.getAnimations().filter(a=>a.animationName));return target===old.target&&nodes.length===old.nodes.length&&nodes.every((n,i)=>n===old.nodes[i])&&images.length===2&&images.every((n,i)=>n===old.images[i])&&target.querySelector('.beni-sheet-contact')===old.contact&&eyes.length===2&&eyes.every((n,i)=>n===old.eyes[i])&&animations.length===5&&animations.every((a,i)=>a===old.animations[i]&&a.startTime===old.starts[i]); });
  check(quiet && requests.length > beforeQuiet, 'actual quiet foreground GET preserves SVG nodes, native animations and their start times');
  await trigger.hover();const hoverProgress=await naturalProgress(page,'#beni-button');check(advanced(hoverProgress,5),'pointer hover leaves all accepted ambient clocks running');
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
  const focusProgress=await naturalProgress(page,'#beni-title');check(advanced(focusProgress,5),'visible keyboard focus leaves header motion running until explicit pause');
  await page.keyboard.press('Space');
  const paused=await page.evaluate(nativeState,'#beni-title');check(await toggle.getAttribute('aria-pressed')==='false'&&await page.evaluate(()=>sessionStorage.getItem('vindex.beni.ambient.v1')==='false')&&paused.animations.length===0&&identity(paused.life.matrix)&&leanMatches(paused.paper,0)&&identity(paused.upper.matrix)&&paused.gaze.x===0&&paused.gaze.y===0&&paused.expression.every(v=>v===1)&&paused.blink.every(v=>v===1),'explicit pause persists only a boolean and restores neutral front geometry and open original eyes');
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
  const finiteBefore=await page.evaluate(()=>__lifeFinite.length);
  await page.locator('#beni-refresh').click();await page.locator('#beni-title[data-beni-working="true"][data-beni-pose="front"]').waitFor();
  const workFront=await page.evaluate(nativeState,'#beni-title'),finiteWorking=await page.evaluate(start=>__lifeFinite.slice(start).filter(x=>x.owner==='beni-title'),finiteBefore);
  check(workFront.working==='true'&&workFront.pose==='front'&&visibleFront(workFront)&&fullEyes(workFront.eyes)&&eyesOnly(workFront)&&workFront.features.glasses.display==='block'&&workFront.asset.artwork==='upright-v2'&&clocksMatch(workFront,WORK_CLOCKS)&&workFront.life.matrix.a>0&&workFront.life.matrix.a*workFront.life.matrix.d-workFront.life.matrix.b*workFront.life.matrix.c>0&&JSON.stringify(workFront.ground)===JSON.stringify(frontIdentity.ground),'actual held refresh remains front-facing with balanced work glasses, exact focus/read/blink clocks and stationary shadow');
  check(finiteWorking.length===1&&finiteWorking[0].id==='beni-working'&&finiteWorking[0].duration===420&&finiteWorking[0].iterations===1&&finiteWorking[0].target==='beni-sheet-paper','real work retains its separate finite420ms whole-paper pulse outside continuous clocks');
  const workingProgress=await naturalProgress(page,'#beni-title');
  if(SHOTS)await writeFile(join(SHOTS,'life-working-proof.json'),JSON.stringify({workFront,finiteWorking,workingProgress},null,2));
  check(advanced(workingProgress,5),'held real reconcile advances all five native work clocks naturally without scripted seeking');
  await shot(page,'life-working-front-moving.png');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.waitForFunction(() => document.querySelector('#beni-motion-toggle').disabled && document.querySelector('#beni-title').dataset.beniAmbient === 'false');
  const reducedWork=await page.evaluate(nativeState,'#beni-title');if(SHOTS)await writeFile(join(SHOTS,'life-reduced-proof.json'),JSON.stringify(reducedWork,null,2));check(reducedWork.pose==='front'&&visibleFront(reducedWork)&&reducedWork.features.glasses.display==='block'&&fullEyes(reducedWork.eyes)&&eyesOnly(reducedWork)&&reducedWork.animations.length===0&&reducedWork.life.x===0&&reducedWork.life.y===0&&reducedWork.life.width===32&&reducedWork.life.height===40&&identity(reducedWork.life.matrix)&&leanMatches(reducedWork.paper,0)&&identity(reducedWork.upper.matrix)&&reducedWork.gaze.x===0&&near(reducedWork.gaze.y,.2)&&near(reducedWork.expression[0],1)&&near(reducedWork.expression[1],.78)&&reducedWork.blink.every(v=>v===1)&&reducedWork.markTransform==='none','reduced motion retains static32x40 front, visible capsules, focused eyes and work glasses without mirroring');
  await shot(page,'life-working-front.png');
  await page.emulateMedia({ reducedMotion: 'no-preference' });await page.waitForFunction(() => !document.querySelector('#beni-motion-toggle').disabled);
  const repaired = page.waitForResponse(r => new URL(r.url()).pathname === '/api/beni' && r.request().method() === 'GET'); releaseRepair(); repairBarrier = null; await repaired;
  await page.locator('#beni-title[data-beni-working="false"]').waitFor();
  await page.waitForFunction(() => { const front = getComputedStyle(document.querySelector('#beni-title .beni-sheet-front'));return front.visibility === 'visible' && Number(front.opacity) === 1; });
  const returned = await page.evaluate(nativeState, '#beni-title');
  check(returned.pose==='front'&&visibleFront(returned)&&returned.features.glasses.display==='none'&&clocksMatch(returned,IDLE_CLOCKS)&&fullEyes(returned.eyes)&&eyesOnly(returned),'finished reconcile removes glasses and restores unchanged front with exact idle clocks without a back flip');
  check(await toggle.getAttribute('aria-pressed') === 'true', 'OS motion restoration restores the saved enabled preference');
  // Explicit component UI fact only: there is no production microphone or
  // listening input path, and this scenario must not claim either one.
  await page.evaluate(()=>{const box=document.createElement('section');box.id='life-listening-demo';box.className='beni-component-preview beni-identity';box.style.cssText='padding:20px;background:#171a1b;color:#f2e9d8';box.dataset.beniAmbient='true';box.append(document.createTextNode('KOMPONENTNA PROVERA — MIKROFON NIJE AKTIVAN'),VxBeniIdentity.mark(document,64));const label=document.createElement('p');box.append(label);document.querySelector('#beni-scroll').append(box);VxBeniIdentity.paint(box,label,{state:'idle',label:'Demonstracija poze',attention:false},'Komponenta',{listening:true});window.__lifeListeningEyes=[...box.querySelectorAll('.beni-sheet-eye')];});
  await page.locator('#life-listening-demo .beni-mark[data-beni-asset-status="ready"][data-beni-artwork="listening-ref"]').waitFor();await page.waitForFunction(()=>!document.querySelector('#life-listening-demo .beni-sheet-life').getAnimations().some(a=>a.transitionProperty==='transform'));
  const listening=await page.evaluate(nativeState,'#life-listening-demo'),k=Math.tan(-6*Math.PI/180),lm=listening.life.matrix;
  check(listening.pose==='attentive'&&listening.listening==='true'&&listening.asset.artwork==='listening-ref'&&listening.asset.href.endsWith('/beni-paper-reference-v1.png')&&listening.frontTransform==='translate(0 0)'&&visibleFront(listening)&&fullEyes(listening.eyes)&&eyesOnly(listening)&&listening.expression.every(v=>v===1)&&listening.gaze.x===0&&listening.gaze.y===0&&listening.life.origin==='16px 37.5px'&&near(lm.a,1)&&near(lm.b,0)&&near(lm.c,k)&&near(lm.d,1)&&near(lm.e,-37.5*k)&&near(lm.f,0)&&near(lm.c*37.5+lm.e,0)&&clocksMatch(listening,LISTEN_CLOCKS),'component-only listening selects historical paper and natural capsules with foot-anchored six-degree shear and only nod-plus-blink clocks');
  const nod=await page.evaluate(async()=>{const p=document.querySelector('#life-listening-demo .beni-sheet-paper');p.style.setProperty('animation-play-state','paused');const a=p.getAnimations().find(a=>a.animationName==='beni-listening-nod');a.currentTime=1520;await new Promise(requestAnimationFrame);const middle=__lifeSnapshot('#life-listening-demo');a.currentTime=3040;await new Promise(requestAnimationFrame);const rest=__lifeSnapshot('#life-listening-demo');p.style.removeProperty('animation-play-state');return{middle,rest};});
  check(near(nod.middle.paper.scale[0],1)&&near(nod.middle.paper.scale[1],.975)&&nod.rest.paper.scale.every(v=>v===1)&&nod.middle.paper.origin==='16px 37.5px'&&near(nod.middle.paper.matrix.f,37.5*(1-.975)),'native3.8s listening nod compresses only2.5percent around the flat foot and settles back');check(advanced(await naturalProgress(page,'#life-listening-demo'),2),'listening nod and independent blink advance naturally');
  await page.locator('#life-listening-demo').scrollIntoViewIfNeeded();await shot(page,'life-listening-reference-component.png');
  await page.evaluate(()=>document.querySelector('#life-listening-demo').dataset.beniAmbient='false');const pausedListening=await page.evaluate(nativeState,'#life-listening-demo');check(pausedListening.animations.length===0&&pausedListening.expression.every(v=>v===1)&&pausedListening.paper.scale.every(v=>v===1)&&near(pausedListening.life.matrix.c,k),'explicit component pause retains meaningful reference listening pose and natural eyes');
  await page.evaluate(()=>document.querySelector('#life-listening-demo').dataset.beniAmbient='true');await page.emulateMedia({reducedMotion:'reduce'});const reducedListening=await page.evaluate(nativeState,'#life-listening-demo');check(reducedListening.animations.length===0&&reducedListening.paper.scale.every(v=>v===1)&&near(reducedListening.life.matrix.c,k)&&reducedListening.expression.every(v=>v===1),'reduced motion retains static reference listening pose with natural eyes');
  await page.emulateMedia({reducedMotion:'no-preference'});await page.evaluate(()=>{VxBeniIdentity.pose(document.querySelector('#life-listening-demo'),{state:'idle',label:'Demonstracija poze'},{});});await page.locator('#life-listening-demo .beni-mark[data-beni-artwork="upright-v2"][data-beni-asset-status="ready"]').waitFor();await page.waitForFunction(()=>!document.querySelector('#life-listening-demo .beni-sheet-life').getAnimations().some(a=>a.transitionProperty==='transform'));
  const listeningReturned=await page.evaluate(nativeState,'#life-listening-demo');check(listeningReturned.listening==='false'&&listeningReturned.pose==='front'&&listeningReturned.frontTransform==='translate(-1.6 -0.5)'&&listeningReturned.asset.artwork==='upright-v2'&&listeningReturned.life.transform==='matrix(1, 0, 0, 1, 0, 0)'&&clocksMatch(listeningReturned,IDLE_CLOCKS)&&await page.evaluate(()=>[...document.querySelectorAll('#life-listening-demo .beni-sheet-eye')].every((n,i)=>n===__lifeListeningEyes[i])),'ending explicit listening restores upright master and zero semantic tilt while idle motion resumes without replacing either capsule');await page.locator('#life-listening-demo').evaluate(n=>n.remove());
  await page.setViewportSize({ width: 390, height: 844 }); await page.emulateMedia({ reducedMotion: 'reduce' });
  check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth && document.querySelector('#beni-panel').scrollWidth <= innerWidth), '390px panel has no horizontal overflow');
  for (const id of ['beni-motion-toggle', 'beni-close']) check(await page.locator('#' + id).evaluate(n => { const r = n.getBoundingClientRect(); return r.width >= 44 && r.height >= 44 && r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight; }), '390px header retains visible tap zone for ' + id);
  await shot(page, 'life-390.png');
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.locator('#beni-refresh').focus(); await page.mouse.move(0, 0);
  await page.waitForFunction(() => document.querySelector('#beni-title .beni-sheet-life').getAnimations().some(a => a.playState === 'running'));
  const mobileProgress = await page.evaluate(async () => {
    const animations = [...document.querySelectorAll('#beni-title .beni-sheet-life,#beni-title .beni-sheet-paper,#beni-title .beni-paper-upper,#beni-title .beni-sheet-eyes,#beni-title .beni-eye-expression,#beni-title .beni-eye-blink')].flatMap(n => n.getAnimations().filter(a => a.animationName));
    const before = animations.map(a => a.currentTime);
    for (let frame = 0; frame < 8; frame++) await new Promise(requestAnimationFrame);
    return { before, after: animations.map(a => a.currentTime) };
  });
  check(mobileProgress.before.length === 5 && mobileProgress.after.every((time, i) => time > mobileProgress.before[i]) && fullEyes((await page.evaluate(nativeState, '#beni-title')).eyes), '390px all five accepted geometry and blink clocks advance with original capsule contours');
  await shot(page, 'life-390-moving.png');
  failure = true;
  const unavailable = page.waitForResponse(r => new URL(r.url()).pathname === '/api/beni' && r.status() === 503); await page.evaluate(() => __lifeForeground.advance()); await unavailable;
  await page.locator('#beni-title[data-beni-visual="unknown"]').waitFor(); check((await page.evaluate(nativeState, '#beni-title')).animations.length === 0, 'unknown source state never keeps decorative motion running');
  failure = false; const restored = page.waitForResponse(r => new URL(r.url()).pathname === '/api/beni' && r.status() === 200); await page.evaluate(() => dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))); await restored;
  await page.locator('#beni-title[data-beni-visual="idle"]').waitFor(); await page.evaluate(() => dispatchEvent(new Event('pagehide')));
  await page.locator('#beni-title[data-beni-visual="unknown"]').waitFor(); check((await page.evaluate(nativeState, '#beni-title')).animations.length === 0, 'existing pagehide clearing stops ambient motion through the unknown presentation');
  assetErrorContext = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'no-preference' });await install(assetErrorContext);
  await assetErrorContext.route('**/beni-assets/beni-paper-upright-v2.png', route => route.fulfill({ status:404,contentType:'text/plain',body:'Synthetic asset error' }));
  const assetErrorPage = await assetErrorContext.newPage();assetErrorPage.setDefaultTimeout(10000);assetErrorPage.on('pageerror', e => errors.push(e.message));
  const failedImageHTTP = assetErrorPage.waitForResponse(r => new URL(r.url()).pathname.endsWith('/beni-assets/beni-paper-upright-v2.png') && r.status() === 404);
  await assetErrorPage.goto(BASE + '/app');await failedImageHTTP;await assetErrorPage.locator('#beni-button .beni-mark[data-beni-asset-status="error"]').waitFor();
  await assetErrorPage.locator('#beni-button[data-beni-visual="idle"][data-beni-working="false"]').waitFor();await assetErrorPage.locator('#beni-button').click();await assetErrorPage.locator('#beni-panel[open]').waitFor();
  await assetErrorPage.locator('#beni-title .beni-mark[data-beni-asset-status="error"]').waitFor();
  const failedAsset = await assetErrorPage.evaluate(() => ({ marks:[...document.querySelectorAll('#beni-button .beni-mark,#beni-title .beni-mark')].map(n=>({ status:n.dataset.beniAssetStatus,paperOpacity:Number(getComputedStyle(n.querySelector('.beni-sheet-life')).opacity),groundOpacity:Number(getComputedStyle(n.querySelector('.beni-sheet-contact')).opacity),images:n.querySelectorAll('image').length })),buttonVisible:document.querySelector('#beni-button').getClientRects().length>0,panelOpen:document.querySelector('#beni-panel').open,statusText:document.querySelector('#beni-header-status').textContent,visual:document.querySelector('#beni-title').dataset.beniVisual }));
  check(failedAsset.marks.length===2&&failedAsset.marks.every(n=>n.status==='error'&&n.paperOpacity===0&&n.groundOpacity===0&&n.images===2)&&failedAsset.buttonVisible&&failedAsset.panelOpen&&failedAsset.statusText.length>0&&failedAsset.visual==='idle','actual selected PNG failure hides artwork without a silent listening-art fallback while text and functional panel remain available');
  blockedContext = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'no-preference' }); await install(blockedContext, true);
  const blocked = await blockedContext.newPage(); blocked.setDefaultTimeout(10000); blocked.on('pageerror', e => errors.push(e.message)); await blocked.goto(BASE + '/app');
  await blocked.locator('#beni-button[data-beni-visual="idle"]').waitFor(); await blocked.locator('#beni-button').click();
  check(await blocked.locator('#beni-motion-toggle').isDisabled() && await blocked.locator('#beni-motion-toggle').getAttribute('aria-pressed') === 'false' && /nije dostupno/.test(await blocked.locator('#beni-motion-toggle').getAttribute('title')) && (await blocked.evaluate(nativeState, '#beni-title')).animations.length === 0, 'blocked per-tab storage leaves real Beni usable and decorative motion static');
  check(external.length === 0 && errors.length === 0 && !requests.some(r => r.path.includes('/speech/')), 'ambient controls perform no external, speech or provider request');
  const proof = { class: 'APP_UI_HTTP_DOUBLES', runtime: 'Actual V2 modules, two fixed same-origin PNGs and native Chrome SVG/CSS; loopback Beni HTTP responses are explicit doubles',asset_http:assetHTTP,asset_binding:assetBinding,failedAsset,native_progress:{...progress,clockProgress,hoverProgress,focusProgress,mobileProgress,workingProgress},frontIdentity,workFront,reducedWork,returned,finiteWorking,listening_component_only:{listening,nod,pausedListening,reducedListening,listeningReturned,microphone:'NOT_IMPLEMENTED'},quiet_same_nodes_and_animations:quiet,checks,screenshots,provider_requests:external.length,speech_requests:0,actual_backend_auth_db:'NOT_TESTED',real_speech_mode:'COVERED_SEPARATELY_BY_EXISTING_FULL_AUDIO_CI',appearance_acceptance:'FOUNDER_ACCEPTED_V8_PREVIEW; THIS_RUN_TECHNICAL_ONLY',component_geometry:'One selected bitmap across two complementary bands; immutable capsules; stationary ground; exact4s/5s geometry plus independent blink and work expression; always front with explicit reference-only listening pose' };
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
