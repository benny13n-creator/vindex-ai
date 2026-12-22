/* Vindex V2 NG — jedina HTTP granica.
 *
 * Sve mrežne operacije V2 ekrana prolaze ovde: `get` (čitanje) i `send`
 * (pisanje, vidi dole). Svaki ishod je strukturisan objekat:
 *
 *   { ok: true,  status, podaci }
 *   { ok: false, status, greska: { kod, poruka, retryAfter? } }
 *
 * Kodovi: AUTH_REQUIRED 401 · FORBIDDEN 403 · NOT_FOUND 404 · RATE_LIMITED 429
 *         SERVER_ERROR 5xx · HTTP_ERROR ostali · NETWORK_ERROR · INVALID_RESPONSE
 *         ABORTED · CONFIG_ERROR (zahtev nije ni poslat)
 *
 * PRAVILA (fail-closed):
 *  • greška se NIKAD ne pretvara u prazan rezultat — 401/500/mreža nisu „0 predmeta“;
 *  • nema ponavljanja zahteva;
 *  • putanja mora biti `/api/...` na ISTOM izvoru — token nikad ne ide drugom hostu;
 *  • `user_id` se nikad ne šalje: o pripadnosti podataka odlučuje SERVER iz tokena;
 *  • kolačići se ne šalju (`credentials: "omit"`); jedini kredencijal je token
 *    koji je izdao postojeći Supabase login;
 *  • ovaj modul ništa ne ispisuje u konzolu (token ne sme u log).
 */
(function (root) {
  "use strict";

  var ZABRANJENI_PARAMETRI = { user_id: 1, userid: 1, uid: 1, owner_id: 1 };

  function greska(kod, poruka, status, dodatak) {
    var g = { kod: kod, poruka: poruka };
    if (dodatak) for (var k in dodatak) g[k] = dodatak[k];
    return { ok: false, status: status || 0, greska: g };
  }

  function kodZaStatus(s) {
    if (s === 401) return "AUTH_REQUIRED";
    if (s === 403) return "FORBIDDEN";
    if (s === 404) return "NOT_FOUND";
    if (s === 429) return "RATE_LIMITED";
    if (s >= 500) return "SERVER_ERROR";
    return "HTTP_ERROR";
  }

  /* Dozvoljeni prefiksi API-ja na istom izvoru. `/klijenti` (klijenti/router.py),
   * `/interni-stavovi/` (routers/interni.py) i tačno `/portfolio/dashboard`
   * (routers/portfolio.py) su postojeći ruteri bez `/api` prefiksa; ništa drugo
   * van `/api/` ne prolazi osim ovde eksplicitno navedenih B10 ruta. */
  function dozvoljenaPutanja(p) {
    return p.indexOf("/api/") === 0 || p === "/klijenti" || p.indexOf("/klijenti/") === 0 || p.indexOf("/interni-stavovi/") === 0 || p === "/portfolio/dashboard" || p.indexOf("/billing/") === 0
      || p.indexOf("/zastarelost/") === 0  /* deterministički kalkulator */
      || p === "/email-notif/profil" || p === "/email-notif/test";  /* B10: samo rute korisničkog profila i probe */
  }

  function napraviAdresu(putanja, parametri) {
    if (typeof putanja !== "string" || !dozvoljenaPutanja(putanja) || putanja.indexOf("//") !== -1 || putanja.indexOf("?") !== -1
        || putanja.indexOf("#") !== -1 || putanja.indexOf("\\") !== -1 || /(^|\/)\.\.?(\/|$)/.test(putanja)) {
      throw new Error("putanja mora biti /api/... (ili /klijenti) bez upita i bez drugog hosta");
    }
    var q = new URLSearchParams();
    if (parametri) {
      Object.keys(parametri).forEach(function (k) {
        if (ZABRANJENI_PARAMETRI[String(k).toLowerCase()]) {
          throw new Error("parametar „" + k + "“ nije dozvoljen: pripadnost podataka određuje server");
        }
        var v = parametri[k];
        if (v !== undefined && v !== null) q.append(k, String(v));
      });
    }
    var s = q.toString();
    return putanja + (s ? "?" + s : "");
  }

  /**
   * GET /api/... sa opcionim tokenom.
   * @param {string} putanja  npr. "/api/predmeti"
   * @param {{token?: string, signal?: AbortSignal, parametri?: Object, oblik?: function(*):boolean}} opcije
   */
  async function get(putanja, opcije) {
    opcije = opcije || {};
    var adresa;
    try { adresa = napraviAdresu(putanja, opcije.parametri); }
    catch (e) { return greska("CONFIG_ERROR", e.message, 0); }

    if (opcije.signal && opcije.signal.aborted) return greska("ABORTED", "Zahtev je otkazan.", 0);

    var zaglavlja = { Accept: "application/json" };
    if (typeof opcije.token === "string" && opcije.token) zaglavlja.Authorization = "Bearer " + opcije.token;

    var odgovor;
    try {
      odgovor = await root.fetch(adresa, {
        method: "GET", headers: zaglavlja, signal: opcije.signal,
        credentials: "omit", cache: "no-store", redirect: "error",
      });
    } catch (e) {
      if ((opcije.signal && opcije.signal.aborted) || (e && e.name === "AbortError")) {
        return greska("ABORTED", "Zahtev je otkazan.", 0);
      }
      return greska("NETWORK_ERROR", "Server nije dostupan.", 0);
    }

    if (!odgovor.ok) {
      var dodatak = null;
      if (odgovor.status === 429) {
        var ra = odgovor.headers.get("Retry-After");
        if (ra) dodatak = { retryAfter: ra };
      }
      return greska(kodZaStatus(odgovor.status), "Server je odgovorio statusom " + odgovor.status + ".", odgovor.status, dodatak);
    }

    var tekst;
    try { tekst = await odgovor.text(); }
    catch (e) {
      if ((opcije.signal && opcije.signal.aborted) || (e && e.name === "AbortError")) {
        return greska("ABORTED", "Zahtev je otkazan.", odgovor.status);
      }
      return greska("NETWORK_ERROR", "Odgovor nije primljen do kraja.", odgovor.status);
    }

    var podaci;
    try { podaci = JSON.parse(tekst); }
    catch (e) { return greska("INVALID_RESPONSE", "Odgovor nije ispravan JSON.", odgovor.status); }
    if (podaci === null || typeof podaci !== "object" || Array.isArray(podaci)) {
      return greska("INVALID_RESPONSE", "Odgovor nema očekivani oblik.", odgovor.status);
    }
    if (typeof opcije.oblik === "function" && !opcije.oblik(podaci)) {
      return greska("INVALID_RESPONSE", "Odgovor nema očekivani oblik.", odgovor.status);
    }
    return { ok: true, status: odgovor.status, podaci: podaci };
  }

  /* ── Pisanje (NS005) ────────────────────────────────────────────────────
   * Odvojeno od `get` NAMERNO: čitanje bez posledice, pisanje sa posledicom.
   * Iste granice kao `get` (isti izvor, `/api/...`, bez kolačića, bez
   * preusmeravanja, bez ispisa), plus:
   *  • POST/PATCH; PUT i DELETE samo za tačno navedene putanje (`dozvoljenPut`, `dozvoljenDelete`):
   *    B10 deaktivacija, zahtev za brisanje naloga (P1.3), naziv/uloga/uklanjanje u kancelariji (P1.5),
   *    sopstvena satnica (P1.6);
   *  • telo ne sme nositi vlasnika (`user_id`, `owner_id`, `tenant_id`…) —
   *    pripadnost određuje server iz tokena;
   *  • NIKAD se ne ponavlja;
   *  • kada odgovor ne stigne (mreža, prekid, otkazivanje u letu) ili server
   *    padne (5xx), ishod NIJE poznat: zahtev je možda upisan. Takav ishod
   *    nosi `ishodNepoznat: true` i ekran ne sme reći „nije sačuvano“.
   *    Samo odbijanje servera (4xx) znači da upis nije izvršen.
   * Kodovi pored onih iz `get`: BAD_REQUEST 400 · CONFLICT 409 ·
   * TOO_LARGE 413 · UNSUPPORTED_MEDIA 415 · VALIDATION_ERROR 422 ·
   * OUTCOME_UNKNOWN (mreža/prekid posle slanja). */
  var METODI_PISANJA = { POST: 1, PATCH: 1, PUT: 1, DELETE: 1 };
  function dozvoljenPut(p) {
    return p === "/api/kancelarija/naziv" || p === "/api/tarife/moja-satnica" || /^\/api\/kancelarija\/uloga\/[A-Za-z0-9-]{1,64}$/.test(p);
  }
  function dozvoljenDelete(p) {
    return p === "/email-notif/profil" || p === "/api/gdpr/account" || /^\/api\/kancelarija\/ukloni\/[A-Za-z0-9-]{1,64}$/.test(p);
  }
  var ZABRANJENA_POLJA = { user_id: 1, userid: 1, uid: 1, owner_id: 1, tenant_id: 1, vlasnik_id: 1 };

  function kodPisanja(s) {
    if (s === 400) return "BAD_REQUEST";
    if (s === 409) return "CONFLICT";
    if (s === 413) return "TOO_LARGE";
    if (s === 415) return "UNSUPPORTED_MEDIA";
    if (s === 422) return "VALIDATION_ERROR";
    return kodZaStatus(s);
  }

  function zabranjenoPolje(telo) {
    var kljucevi = [];
    if (typeof FormData !== "undefined" && telo instanceof FormData) telo.forEach(function (v, k) { kljucevi.push(k); });
    else if (telo && typeof telo === "object") kljucevi = Object.keys(telo);
    for (var i = 0; i < kljucevi.length; i++) if (ZABRANJENA_POLJA[String(kljucevi[i]).toLowerCase()]) return kljucevi[i];
    return null;
  }

  /* NS005 Gate A2: jedan ključ po korisničkoj radnji (jedan poziv `send`). Chromium-ovo
   * mrežno ponavljanje istog fetch-a nosi ISTI ključ, pa server ne izvršava upis dvaput.
   * UUID v4 iz crypto.getRandomValues (radi i van „secure context“-a, za razliku od randomUUID). */
  function noviKljuc() {
    var b = new Uint8Array(16);
    root.crypto.getRandomValues(b);
    b[6] = (b[6] & 0x0f) | 0x40; b[8] = (b[8] & 0x3f) | 0x80;
    var h = Array.prototype.map.call(b, function (x) { return (x + 256).toString(16).slice(1); }).join("");
    return h.slice(0, 8) + "-" + h.slice(8, 12) + "-" + h.slice(12, 16) + "-" + h.slice(16, 20) + "-" + h.slice(20);
  }
  /* Kod zaštite od dvostrukog upisa iz tela odgovora (shared/idempotency.py), ili null. */
  function kodZastite(tekst) {
    try { var k = JSON.parse(tekst).kod; return typeof k === "string" && /^IDEMPOTENCY_[A-Z_]{1,40}$/.test(k) ? k : null; }
    catch (e) { return null; }
  }

  /* 422 nosi samo IMENA polja koja server nije prihvatio — nikad sirov tekst. */
  function poljaIz422(tekst) {
    try {
      var d = JSON.parse(tekst).detail;
      if (!Array.isArray(d)) return [];
      return d.map(function (x) { return x && Array.isArray(x.loc) ? String(x.loc[x.loc.length - 1]) : ""; })
        .filter(function (x) { return /^[A-Za-z_][A-Za-z0-9_]{0,40}$/.test(x); });
    } catch (e) { return []; }
  }

  /**
   * POST/PATCH/PUT/DELETE /api/... sa tokenom tekuće sesije.
   * @param {string} putanja
   * @param {{metod?: "POST"|"PATCH"|"PUT"|"DELETE", telo?: Object|FormData, token?: string, signal?: AbortSignal, oblik?: function(*):boolean}} opcije
   */
  async function send(putanja, opcije) {
    opcije = opcije || {};
    var metod = String(opcije.metod || "POST").toUpperCase();
    if (!METODI_PISANJA[metod] || (metod === "DELETE" && !dozvoljenDelete(putanja)) || (metod === "PUT" && !dozvoljenPut(putanja))) {
      return greska("CONFIG_ERROR", "Metod nije dozvoljen.", 0);
    }
    var adresa;
    try { adresa = napraviAdresu(putanja, null); }
    catch (e) { return greska("CONFIG_ERROR", e.message, 0); }
    var telo = opcije.telo;
    var zabranjeno = zabranjenoPolje(telo);
    if (zabranjeno) return greska("CONFIG_ERROR", "polje „" + zabranjeno + "“ nije dozvoljeno: pripadnost podataka određuje server", 0);
    if (typeof opcije.token !== "string" || !opcije.token) return greska("AUTH_REQUIRED", "Niste prijavljeni.", 0);
    if (opcije.signal && opcije.signal.aborted) return greska("ABORTED", "Zahtev je otkazan.", 0);

    var zaglavlja = { Accept: "application/json", Authorization: "Bearer " + opcije.token, "Idempotency-Key": noviKljuc() };
    var sadrzaj;
    if (typeof FormData !== "undefined" && telo instanceof FormData) sadrzaj = telo;
    else if (telo !== undefined && telo !== null) { zaglavlja["Content-Type"] = "application/json"; sadrzaj = JSON.stringify(telo); }

    var odgovor;
    try {
      odgovor = await root.fetch(adresa, {
        method: metod, headers: zaglavlja, body: sadrzaj, signal: opcije.signal,
        credentials: "omit", cache: "no-store", redirect: "error",
      });
    } catch (e) {
      /* Zahtev je možda stigao do servera: ishod nije poznat ni kad je otkazan u letu. */
      if ((opcije.signal && opcije.signal.aborted) || (e && e.name === "AbortError")) {
        return greska("ABORTED", "Zahtev je otkazan; ishod upisa nije poznat.", 0, { ishodNepoznat: true });
      }
      return greska("OUTCOME_UNKNOWN", "Veza je prekinuta pre odgovora; ishod upisa nije poznat.", 0, { ishodNepoznat: true });
    }

    var tekst;
    try { tekst = await odgovor.text(); }
    catch (e) {
      if (!odgovor.ok) return greska(kodPisanja(odgovor.status), "Server je odgovorio statusom " + odgovor.status + ".", odgovor.status, { ishodNepoznat: odgovor.status >= 500 });
      return greska("OUTCOME_UNKNOWN", "Odgovor nije primljen do kraja; ishod upisa nije poznat.", odgovor.status, { ishodNepoznat: true });
    }

    if (!odgovor.ok) {
      var zastita = kodZastite(tekst);
      /* Isti zahtev je već primljen i još se obrađuje (ili je ključ već upotrebljen): ruta NIJE
       * ponovo izvršena, ali ishod prvog izvršavanja nije poznat. */
      if (odgovor.status === 409 && (zastita === "IDEMPOTENCY_IN_PROGRESS" || zastita === "IDEMPOTENCY_CONFLICT")) {
        return greska("OUTCOME_UNKNOWN", "Isti zahtev je već primljen; ishod upisa nije poznat.", 409, { ishodNepoznat: true });
      }
      /* Zaštita nije dostupna: server je odbio PRE izvršavanja — upis sigurno nije izvršen. */
      if (odgovor.status === 503 && zastita === "IDEMPOTENCY_UNAVAILABLE") {
        return greska("PROTECTION_UNAVAILABLE", "Zaštita od dvostrukog upisa trenutno nije dostupna; ništa nije izvršeno.", 503, { ishodNepoznat: false });
      }
      /* Only these pre-write source guards on these two operations are definitive.
       * A previous partial correction is not undone by this request's rejection. */
      if (metod === "POST" && /^\/api\/rokovi\/[A-Za-z0-9_-]{1,64}\/(potvrdi|ispravi)$/.test(putanja)) {
        var izvorRazlog = odgovor.headers.get("X-Vindex-Source-Reason");
        if (odgovor.status === 409 && izvorRazlog === "SOURCE_WITHDRAWN") {
          return greska(izvorRazlog, "Izvor ovog predloga je povučen ili više nije prepoznatljiv u predmetu. Ovaj pokušaj nije zabeležio novu odluku. Otvorite predmet i proverite izvor.", 409, { ishodNepoznat: false });
        }
        if (odgovor.status === 409 && izvorRazlog === "SOURCE_CHANGED") {
          return greska(izvorRazlog, "Izvor ili osnov odluke više ne odgovara prikazanoj verziji. Ovaj pokušaj nije zabeležio novu odluku. Osvežite pregled i proverite tačan izvor.", 409, { ishodNepoznat: false });
        }
        if (odgovor.status === 503 && izvorRazlog === "SOURCE_CHECK_UNAVAILABLE") {
          return greska(izvorRazlog, "Provera izvora ovog predloga trenutno je nedostupna. Ovaj pokušaj nije zabeležio novu odluku. Osvežite pregled ili otvorite predmet.", 503, { ishodNepoznat: false });
        }
      }
      var dodatak = { ishodNepoznat: odgovor.status >= 500 };
      if (odgovor.status === 429) { var ra = odgovor.headers.get("Retry-After"); if (ra) dodatak.retryAfter = ra; }
      if (odgovor.status === 422) dodatak.polja = poljaIz422(tekst);
      return greska(kodPisanja(odgovor.status), "Server je odgovorio statusom " + odgovor.status + ".", odgovor.status, dodatak);
    }

    /* 2xx: upis JE prihvaćen. Neispravno telo ne pretvara uspeh u grešku,
     * ali pozivalac zna da podatke odgovora ne može da koristi. */
    var podaci = null;
    if (tekst) { try { podaci = JSON.parse(tekst); } catch (e) { podaci = null; } }
    var ispravno = podaci !== null && typeof podaci === "object" && !Array.isArray(podaci)
      && (typeof opcije.oblik !== "function" || opcije.oblik(podaci));
    return ispravno ? { ok: true, status: odgovor.status, podaci: podaci }
      : { ok: true, status: odgovor.status, podaci: null, neispravanOdgovor: true };
  }

  /**
   * POST (ili GET, P1.3 izvoz podataka) koji vraća FAJL (npr. .docx nacrta, .zip izvoza). Iste granice kao
   * `send` (isti izvor, dozvoljene putanje, bez vlasnika u telu, bez ponavljanja, token obavezan); uspeh
   * je samo 2xx sa očekivanim tipom sadržaja — sve ostalo je strukturisan neuspeh.
   * @param {string} putanja
   * @param {{telo?: Object, token: string, signal?: AbortSignal, tip: string, metod?: "POST"|"GET"}} opcije  tip = očekivani MIME
   * @returns {Promise<{ok:true, status, blob, ime}|{ok:false, status, greska}>}
   */
  async function preuzmi(putanja, opcije) {
    opcije = opcije || {};
    var adresa;
    try { adresa = napraviAdresu(putanja, opcije.metod === "GET" ? (opcije.parametri || null) : null); }   // N6: upit samo uz GET
    catch (e) { return greska("CONFIG_ERROR", e.message, 0); }
    var zabranjeno = zabranjenoPolje(opcije.telo);
    if (zabranjeno) return greska("CONFIG_ERROR", "polje „" + zabranjeno + "“ nije dozvoljeno: pripadnost podataka određuje server", 0);
    if (typeof opcije.token !== "string" || !opcije.token) return greska("AUTH_REQUIRED", "Niste prijavljeni.", 0);
    if (typeof opcije.tip !== "string" || !opcije.tip) return greska("CONFIG_ERROR", "Očekivani tip fajla nije naveden.", 0);
    var metod = opcije.metod === "GET" ? "GET" : opcije.metod === undefined || opcije.metod === "POST" ? "POST" : null;
    if (!metod) return greska("CONFIG_ERROR", "Metod nije dozvoljen.", 0);
    if (opcije.signal && opcije.signal.aborted) return greska("ABORTED", "Zahtev je otkazan.", 0);
    var zaglavlja = { Accept: opcije.tip, Authorization: "Bearer " + opcije.token };
    if (metod === "POST") zaglavlja["Content-Type"] = "application/json";
    var odgovor;
    try {
      odgovor = await root.fetch(adresa, {
        method: metod, headers: zaglavlja, body: metod === "POST" ? JSON.stringify(opcije.telo || {}) : undefined,
        signal: opcije.signal, credentials: "omit", cache: "no-store", redirect: "error",
      });
    } catch (e) {
      if ((opcije.signal && opcije.signal.aborted) || (e && e.name === "AbortError")) return greska("ABORTED", "Zahtev je otkazan.", 0);
      return greska("NETWORK_ERROR", "Server nije dostupan. Fajl nije preuzet.", 0);
    }
    if (!odgovor.ok) {
      // Only this speech response may carry these two static budget outcomes.
      // Never parse or expose an arbitrary provider/error body as a file.
      var kod = kodPisanja(odgovor.status);
      if (putanja === "/api/beni/speech/audio" && metod === "POST") {
        var govorKod = odgovor.headers.get("X-Vindex-Speech-Error");
        if ((odgovor.status === 429 && govorKod === "SPEECH_MONTHLY_BUDGET_EXHAUSTED")
            || (odgovor.status === 503 && govorKod === "SPEECH_BUDGET_UNAVAILABLE")) kod = govorKod;
      }
      return greska(kod, "Server je odgovorio statusom " + odgovor.status + ".", odgovor.status);
    }
    var vrsta = (odgovor.headers.get("Content-Type") || "").split(";")[0].trim().toLowerCase();
    if (vrsta !== opcije.tip.toLowerCase()) return greska("INVALID_RESPONSE", "Server nije vratio očekivani fajl.", odgovor.status);
    var blob;
    try { blob = await odgovor.blob(); }
    catch (e) { return greska("NETWORK_ERROR", "Fajl nije primljen do kraja.", odgovor.status); }
    if (!blob || !blob.size) return greska("INVALID_RESPONSE", "Server je vratio prazan fajl.", odgovor.status);
    var m = /filename="([^"]{1,120})"/.exec(odgovor.headers.get("Content-Disposition") || "");
    return { ok: true, status: odgovor.status, blob: blob, ime: m ? m[1] : "",
        originalSha256: odgovor.headers.get("X-Vindex-Original-SHA256") || null,
        archiveSha256: odgovor.headers.get("X-Vindex-Archive-SHA256") || null,
        archiveBytes: odgovor.headers.get("X-Vindex-Archive-Bytes") || null,
        declaredBytes: odgovor.headers.get("Content-Length") || null,
      originalPage: odgovor.headers.get("X-Vindex-Original-Page") || null,
      previewSha256: odgovor.headers.get("X-Vindex-Preview-SHA256") || null };
  }

  root.VxApi = Object.freeze({ get: get, send: send, preuzmi: preuzmi });
})(window);
