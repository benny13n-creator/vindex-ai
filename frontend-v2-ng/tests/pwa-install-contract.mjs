// DOM-unit contracts only. Synthetic events are not native installation proof.
import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import { readFileSync, existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
const root = fileURLToPath(new URL("../../", import.meta.url));
const read = name => readFileSync(new URL(name, new URL("../../", import.meta.url)), "utf8");

function harness({ legacy = false, mode = "browser", search = "" } = {}) {
  const handlers = new Map(), elements = new Map();
  let activation = false;
  const on = (map, type, fn) => map.set(type, [...(map.get(type) || []), fn]);
  function element(id) {
    if (elements.has(id)) return elements.get(id);
    const listeners = new Map(), attributes = new Map();
    const item = { id, hidden: id === "install-app-native", open: false, textContent: "",
      disabled: false, style: { display: "none" },
      addEventListener: (type, fn) => on(listeners, type, fn),
      setAttribute: (key, value) => { attributes.set(key, value); if (key === "open") item.open = true; },
      removeAttribute: key => { attributes.delete(key); if (key === "open") item.open = false; },
      getAttribute: key => attributes.get(key) ?? null,
      showModal: () => { item.open = true; }, close: () => { item.open = false; },
      focus: () => {}, listeners };
    elements.set(id, item); return item;
  }
  for (const id of ["install-app-btn", "install-app-dialog", "install-app-close",
    "install-app-confirm", "install-app-native", "install-app-instructions",
    "pwa-install-btn", "mob-more-install-btn", "ios-install-modal", "android-install-modal"]) element(id);
  const toasts = [];
  const context = { console, URLSearchParams, Promise, setTimeout, clearTimeout,
    navigator: { userAgent: "Mozilla/5.0 Windows Chrome/148.0.0.0", platform: "Win32", maxTouchPoints: 0,
      userActivation: { get isActive() { return activation; } } },
    location: { search }, matchMedia: query => ({ matches: [...query.matchAll(/\(display-mode:\s*([^)]+)\)/g)].some(match => match[1] === mode),
      addEventListener() {}, removeEventListener() {} }),
    addEventListener: (type, fn) => on(handlers, type, fn),
    document: { getElementById: element, addEventListener: (type, fn) => on(handlers, type, fn) },
    showToast: text => toasts.push(text) };
  context.window = context;
  vm.createContext(context);
  let source = read(legacy ? "static/vindex.js" : "frontend-v2-ng/src/pwa-install.js");
  if (legacy) {
    const start = source.indexOf("// ── PWA Install prompt ──");
    assert.ok(start >= 0, "actual legacy PWA section exists");
    const end = source.indexOf("/* ═", start);
    assert.ok(end > start, "legacy PWA section has its existing end marker");
    source = source.slice(start, end);
  }
  vm.runInContext(source, context);
  function emit(type, event = {}) {
    event.preventDefault ||= () => { event.defaultPrevented = true; };
    return (handlers.get(type) || []).map(fn => fn(event));
  }
  emit("DOMContentLoaded");
  function click(id = "install-app-btn") {
    if (!legacy && element(id).disabled) return [];
    activation = true;
    try {
      if (legacy) return [context.pwaInstall()];
      const item = element(id);
      return (item.listeners.get("click") || []).map(fn => fn({ target: item, isTrusted: true }));
    } finally { activation = false; }
  }
  function capture({ choice = Promise.resolve({ outcome: "accepted" }), rejectPrompt = false } = {}) {
    const state = { calls: 0, activeCalls: [], rejectionObserved: false };
    const event = { preventDefault() {}, userChoice: choice,
      prompt() {
        state.calls++; state.activeCalls.push(activation);
        if (!rejectPrompt) return Promise.resolve();
        // A controlled thenable tests rejection observation without leaking an
        // intentionally rejected native Promise into the node:test runner.
        return { then(resolve, reject) {
          state.rejectionObserved = true;
          return Promise.reject(new Error("synthetic prompt rejection")).then(resolve, reject);
        } };
      } };
    emit("beforeinstallprompt", event); return state;
  }
  return { context, element, emit, click, capture, toasts };
}
const flush = async () => { for (let i = 0; i < 8; i++) await Promise.resolve(); };
const settle = async results => { await Promise.allSettled(results); await flush(); };

test("available native prompt runs from the primary user gesture", async () => {
  const h = harness(), native = h.capture();
  await settle(h.click());
  assert.equal(native.calls, 1, "primary Install must invoke the captured prompt directly");
  assert.deepEqual(native.activeCalls, [true], "prompt stays inside the modeled user gesture");
});
test("load and installation query never prompt automatically", async () => {
  const h = harness({ search: "?instaliraj=1" }), native = h.capture();
  h.emit("load"); await flush();
  assert.equal(native.calls, 0);
});
test("desktop without an offered native event gets usable instructions", async () => {
  const h = harness();
  await settle(h.click());
  assert.equal(h.element("install-app-dialog").open, true);
  assert.match(h.element("install-app-instructions").textContent, /Chrome|Edge/);
  assert.equal(h.element("install-app-native").hidden, true);
});
for (const legacy of [false, true]) {
  test(`${legacy ? "legacy" : "V2"} native event is single-use under double click and after dismissal`, async () => {
    const h = harness({ legacy });
    let finish;
    const choice = new Promise(resolve => { finish = resolve; });
    const native = h.capture({ choice });
    const first = h.click(), second = h.click();
    await flush();
    try {
      assert.equal(native.calls, 1, "two gestures cannot reuse one native event");
      assert.deepEqual(native.activeCalls, [true]);
    } finally {
      finish({ outcome: "dismissed" });
      await settle([...first, ...second]);
    }
    await settle(h.click());
    assert.equal(native.calls, 1, "dismissed one-shot event stays consumed");
    if (legacy) assert.ok(h.toasts.length > 0, "desktop fallback remains available");
    else assert.equal(h.element("install-app-dialog").open, true);
    const replacement = h.capture();
    await settle(h.click());
    assert.equal(replacement.calls, 1, "a newly offered event can be used");
  });
  test(`${legacy ? "legacy" : "V2"} observes native prompt rejection and exposes fallback`, async () => {
    const h = harness({ legacy }), native = h.capture({ rejectPrompt: true });
    await settle(h.click());
    assert.equal(native.calls, 1);
    assert.equal(native.rejectionObserved, true, "native rejection must not be an ignored Promise");
    if (legacy) assert.ok(h.toasts.length > 0, "rejection is explained instead of silently failing");
    else {
      assert.equal(h.element("install-app-dialog").open, true);
      assert.match(h.element("install-app-instructions").textContent, /nije|Pokušajte|ponovo/i);
    }
    await settle(h.click());
    assert.equal(native.calls, 1, "failed one-shot event is not retried");
  });
}
test("dismissed V2 prompt does not claim installation or hide the entry point", async () => {
  const h = harness(), native = h.capture({ choice: Promise.resolve({ outcome: "dismissed" }) });
  await settle(h.click());
  assert.equal(native.calls, 1);
  assert.equal(h.element("install-app-btn").hidden, false);
  assert.equal(h.element("install-app-dialog").open, true);
  assert.match(h.element("install-app-instructions").textContent, /nije|ponovo/i);
});
for (const mode of ["standalone", "window-controls-overlay"]) {
  test(`installed ${mode} hides the V2 install entry point`, () => {
    const h = harness({ mode });
    assert.equal(h.element("install-app-btn").hidden, true);
  });
}
for (const mode of ["standalone", "window-controls-overlay"]) {
  test(`installed ${mode} keeps both legacy install controls hidden`, () => {
    const h = harness({ legacy: true, mode });
    assert.equal(h.element("pwa-install-btn").style.display, "none");
    assert.equal(h.element("mob-more-install-btn").style.display, "none");
  });
}
test("appinstalled hides both legacy desktop and mobile install controls", () => {
  const h = harness({ legacy: true });
  assert.equal(h.element("pwa-install-btn").style.display, "flex", "positive pre-install control");
  assert.equal(h.element("mob-more-install-btn").style.display, "flex");
  h.emit("appinstalled");
  assert.equal(h.element("pwa-install-btn").style.display, "none");
  assert.equal(h.element("mob-more-install-btn").style.display, "none");
});
test("every listed manifest image is a real PNG of its declared size", () => {
  const manifest = JSON.parse(read("static/manifest.json"));
  for (const size of ["192x192", "512x512"]) {
    assert.ok(manifest.icons.some(icon => icon.sizes === size), `required install icon ${size}`);
  }
  for (const image of [...manifest.icons, ...(manifest.screenshots || [])]) {
    const path = root + image.src.replace(/^\//, "");
    assert.ok(existsSync(path), `manifest references missing asset: ${image.src}`);
    const bytes = readFileSync(path);
    assert.equal(bytes.subarray(0, 8).toString("hex"), "89504e470d0a1a0a", image.src);
    assert.equal(`${bytes.readUInt32BE(16)}x${bytes.readUInt32BE(20)}`, image.sizes, image.src);
  }
});
