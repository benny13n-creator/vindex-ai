// sw.js — Vindex AI Service Worker
// Serviran sa /sw.js (root) — scope "/" pokriva /app i /api/*

const CACHE_NAME = "vindex-v168";

const PRECACHE = [
  "/offline",
  "/static/supabase.min.js",
  "/manifest.json",
  "/static/icon-192-v6.png",
  "/static/icon-512-v6.png",
  "/static/icon-192-maskable-v6.png",
  "/static/icon-512-maskable-v6.png",
  "/static/apple-touch-icon-v6.png",
  "/static/favicon-vindex-v6-16.png",
  "/static/favicon-vindex-v6-32.png",
  "/static/favicon-vindex-v6-64.png",
];

// ── Install ──────────────────────────────────────────────────────────────────
self.addEventListener("install", event => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => cache.addAll(PRECACHE).catch(e => console.warn("[SW] precache:", e)))
      .then(() => self.skipWaiting())
  );
});

// ── Activate — briši stare cache-ove ────────────────────────────────────────
self.addEventListener("activate", event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(
        keys
          .filter(k => k !== CACHE_NAME && /^vindex-v[0-9]+$/.test(k))
          .map(k => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

// ── Fetch ────────────────────────────────────────────────────────────────────
self.addEventListener("fetch", event => {
  const url = new URL(event.request.url);

  if (event.request.method !== "GET") return;

  // ── Vindex V2 izolacija (Z015 §11) ─────────────────────────────────────────
  // /app-v2 i /v2/@token/* NIKAD ne prolaze kroz ovaj service worker.
  //
  // Bez ovoga: navigacija na /app-v2 pri padu mreze pada na `caches.match("/offline")`,
  // a /offline vraca legacy index.html. Korisnik bi video STARI Vindex pod V2 URL-om,
  // sto je gore od greske -- izgleda kao da V2 ne radi, a zapravo je pogresan proizvod.
  //
  // V2 je u Wave 1 ONLINE-ONLY. Dozvoljen ishod pri padu mreze je nativna mrezna
  // greska pretrazivaca. Nije dozvoljen nijedan legacy app-shell dokument.
  // Legacy /app zadrzava svoje offline ponasanje nepromenjeno.
  if (
    url.origin === self.location.origin &&
    (url.pathname === "/app-v2" ||
     url.pathname.startsWith("/app-v2/") ||
     url.pathname.startsWith("/v2/"))
  ) {
    return; // bez respondWith -> pretrazivac ide direktno na mrezu
  }

  // Supabase i eksterni auth/API servisi — nikad ne keširati
  if (
    url.hostname.includes("supabase.co") ||
    url.hostname.includes("supabase.io")
  ) {
    return; // browser handles natively, no SW interference
  }

  // API — network-first, offline JSON fallback
  if (
    url.pathname.startsWith("/api/") ||
    url.pathname.startsWith("/strategija/") ||
    url.pathname.startsWith("/billing/") ||
    url.pathname.startsWith("/portfolio/") ||
    url.pathname.startsWith("/notifications") ||
    url.pathname.startsWith("/analytics/") ||
    url.pathname.startsWith("/copilot/") ||
    url.pathname.startsWith("/retrieve/") ||
    url.pathname.startsWith("/export/") ||
    url.pathname.startsWith("/push/") ||
    url.pathname.startsWith("/email-notif/") ||
    url.pathname.startsWith("/gdpr/")
  ) {
    event.respondWith(
      fetch(event.request).catch(() =>
        // Program Phoenix, Mission 015 (LIVINGSYS-DEBT-032): offline:true was
        // dead -- confirmed zero readers anywhere in static/vindex.js; each
        // fetch call's own generic error.error handling already covers this
        // response adequately. Removed rather than left as a flag nothing reads.
        new Response(
          JSON.stringify({ error: "Nema internet konekcije." }),
          { status: 503, headers: { "Content-Type": "application/json" } }
        )
      )
    );
    return;
  }

  // CDN resursi — cache-first
  if (
    url.hostname.includes("fonts.googleapis.com") ||
    url.hostname.includes("fonts.gstatic.com") ||
    url.hostname.includes("cdnjs.cloudflare.com") ||
    url.hostname.includes("cdn.jsdelivr.net") ||
    url.hostname.includes("unpkg.com")
  ) {
    event.respondWith(
      caches.match(event.request).then(cached => {
        if (cached) return cached;
        return fetch(event.request).then(resp => {
          if (resp.ok) {
            const copy = resp.clone();
            caches.open(CACHE_NAME).then(c => c.put(event.request, copy));
          }
          return resp;
        }).catch(() => new Response("", { status: 503 }));
      })
    );
    return;
  }

  // HTML navigacija (/app, /) — network-first da se uvek dobije sveža verzija
  if (event.request.mode === "navigate") {
    event.respondWith(
      fetch(event.request).then(resp => {
        if (resp.ok) {
          const copy = resp.clone();
          caches.open(CACHE_NAME).then(c => c.put(event.request, copy));
        }
        return resp;
      }).catch(() =>
        caches.match(event.request).then(c => c || caches.match("/offline"))
      )
    );
    return;
  }

  // Staticki fajlovi (JS, CSS, slike) — stale-while-revalidate
  event.respondWith(
    caches.open(CACHE_NAME).then(cache =>
      cache.match(event.request).then(cached => {
        const network = fetch(event.request).then(resp => {
          if (resp.ok) {
            const copy = resp.clone();
            cache.put(event.request, copy);
          }
          return resp;
        }).catch(() => null);
        return cached || network || caches.match("/offline");
      })
    )
  );
});

// ── Message — SKIP_WAITING za auto-update flow ───────────────────────────────
self.addEventListener("message", event => {
  if (event.data && event.data.type === "SKIP_WAITING") {
    self.skipWaiting();
  }
});

// ── Push notifikacije ─────────────────────────────────────────────────────────
// S05 protocol carries an opaque reference, never a document title/body/URL.
// Opening the reference still requires the app's current authenticated rights.
const BENI_NOTICE_PROTOCOL = "beni-office-notice-v1";
function beniNoticeReference(value) {
  return typeof value === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value);
}
self.addEventListener("push", event => {
  let data;
  try { data = event.data ? event.data.json() : {}; } catch (_) { return; }
  if (!data || typeof data !== "object" || Array.isArray(data)) return;
  if (data.kind === BENI_NOTICE_PROTOCOL) {
    if (!beniNoticeReference(data.id)) return;
    event.waitUntil(self.registration.showNotification("Vindex", {
      body: "Imate novu stavku za pregled.",
      icon: "/static/icon-192-v6.png", badge: "/static/favicon-vindex-v6-64.png",
      tag: "beni-office:" + data.id, renotify: false,
      data: { protocol: BENI_NOTICE_PROTOCOL, id: data.id },
      actions: [{action: "otvori", title: "Otvori"}, {action: "zatvori", title: "Zatvori"}],
    }));
    return;
  }
  event.waitUntil(
    self.registration.showNotification(data.title || "Vindex AI", {
      body:    data.body || "Imate novi podsetnik",
      icon:    "/static/icon-192-v6.png",
      badge:   "/static/favicon-vindex-v6-64.png",
      data:    { url: data.url || "/app" },
      actions: [
        { action: "otvori",  title: "Otvori" },
        { action: "zatvori", title: "Zatvori" },
      ],
    })
  );
});

self.addEventListener("notificationclick", event => {
  event.notification.close();
  const reference = event.notification.data;
  if (reference && reference.protocol === BENI_NOTICE_PROTOCOL) {
    if (event.action !== "zatvori" && beniNoticeReference(reference.id)) {
      event.waitUntil(clients.matchAll({type:"window",includeUncontrolled:true}).then(windows => {
        const existing=windows.find(client => {
          try {const u=new URL(client.url);return u.origin===self.location.origin && (u.pathname==="/app"||u.pathname==="/app/");} catch(_){return false;}
        });
        if(existing){
          // The app guards unsaved lawyer edits before changing its hash.
          // Never reload/navigate a living editor from the service worker.
          existing.postMessage({kind:"beni-office-notice-open-v1",id:reference.id});
          return existing.focus();
        }
        return clients.openWindow("/app#/obavestenja/" + reference.id);
      }));
    }
    return;
  }
  if (event.action !== "zatvori") {
    event.waitUntil(clients.openWindow(event.notification.data.url || "/app"));
  }
});

// ── Background Sync — retry offline akcija ──────────────────────────────────
self.addEventListener("sync", event => {
  if (event.tag === "sync-pending-actions") {
    event.waitUntil(
      caches.open("vindex-pending").then(async cache => {
        const keys = await cache.keys();
        const promises = keys.map(async req => {
          try {
            const cached = await cache.match(req);
            const body   = await cached.json();
            const resp   = await fetch(req.url, {
              method:  "POST",
              headers: { "Content-Type": "application/json", ...body._headers },
              body:    JSON.stringify(body._body),
            });
            if (resp.ok) await cache.delete(req);
          } catch (e) {
            // Ostavi u kesu za sledeći sync
          }
        });
        return Promise.all(promises);
      })
    );
  }
});

// ── Periodic Background Sync — podsetnici (ako browser podrzava) ────────────
self.addEventListener("periodicsync", event => {
  if (event.tag === "check-rokovi") {
    event.waitUntil(
      fetch("/api/notifications/rokovi-check", { method: "POST" }).catch(() => {})
    );
  }
});
