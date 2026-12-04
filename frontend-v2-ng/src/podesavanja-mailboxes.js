/* Mailbox connection settings. VxApi remains the only authenticated transport.
 * Consent links are server-generated, validated, short-lived and never persisted.
 * Linking credentials does not start synchronization or authorize AI/TTS processing.
 */
(function (root) {
  "use strict";
  var DEFINITIONS = {
    gmail: { name: "Gmail", host: "accounts.google.com", path: "/o/oauth2/v2/auth", scopes: ["openid", "email", "https://www.googleapis.com/auth/gmail.readonly"] },
    microsoft: { name: "Outlook / Microsoft 365", host: "login.microsoftonline.com", path: "/common/oauth2/v2.0/authorize", scopes: ["https://graph.microsoft.com/Mail.Read", "openid", "email", "offline_access"] }
  };
  var IDS = Object.keys(DEFINITIONS), STATES = ["ACTIVE", "PAUSED", "REAUTH_REQUIRED", "REVOKED", "ERROR"];
  var FOLDER_ALIASES = ["archive", "clutter", "conflicts", "conversationhistory", "deleteditems", "drafts", "inbox", "junkemail", "localfailures", "msgfolderroot", "outbox", "recoverableitemsdeletions", "scheduled", "searchfolders", "sentitems", "serverfailures", "syncissues"];
  function keys(value, expected) {
    return !!value && typeof value === "object" && !Array.isArray(value) && Object.keys(value).sort().join("|") === expected.slice().sort().join("|");
  }
  function mailbox(value) { return typeof value === "string" && value.length <= 254 && /^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/.test(value) && /^[\x21-\x7e]+$/.test(value); }
  function canonical(value) { return typeof value === "string" && /^[A-Za-z0-9_=-]{1,512}$/.test(value); }
  function selection(provider, value) {
    if (provider === "gmail") return typeof value === "string" && value.length >= 1 && value.length <= 256 && value === value.trim() && !/[\x00-\x1f\x7f]/.test(value)
      ? { kind: "label", name: value, allow_processing: false } : null;
    return provider === "microsoft" && canonical(value) && !FOLDER_ALIASES.includes(value.toLowerCase()) ? { kind: "folder", id: value, allow_processing: false } : null;
  }
  function lastCheck(value) {
    return value === null || typeof value === "string" && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|\+00:00)$/.test(value) && Number.isFinite(Date.parse(value)) && new Date(value).toISOString().slice(0, 19) === value.slice(0, 19);
  }
  function listing(value) {
    var fields = ["enabled", "providers", "connections"];
    var withTest = !!value && Object.prototype.hasOwnProperty.call(value, "single_test_connection_id");
    if (withTest) fields.push("single_test_connection_id");
    if (!keys(value, fields) || value.enabled !== true || !Array.isArray(value.providers) || value.providers.length !== 2 || !Array.isArray(value.connections) || value.connections.length > 100) return false;
    var providers = new Set(), connections = new Set();
    if (!value.providers.every(function (p) {
      if (!keys(p, ["provider", "configured", "readonly", "content_processing_allowed"]) || !IDS.includes(p.provider) || providers.has(p.provider) || typeof p.configured !== "boolean" || p.readonly !== true || p.content_processing_allowed !== false) return false;
      providers.add(p.provider); return true;
    })) return false;
    var validRows = value.connections.every(function (c) {
      if (!keys(c, ["connection_id", "provider", "mailbox", "state", "version", "selection", "content_processing_allowed", "source_freshness", "sync_started", "sync_configured", "last_successful_check"]) || typeof c.connection_id !== "string" || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(c.connection_id) || connections.has(c.connection_id) || !IDS.includes(c.provider) || !mailbox(c.mailbox) || !STATES.includes(c.state) || !Number.isSafeInteger(c.version) || c.version < 1 || !keys(c.selection, ["kind", "id"]) || c.selection.kind !== (c.provider === "gmail" ? "label" : "folder") || !canonical(c.selection.id) || c.provider === "microsoft" && FOLDER_ALIASES.includes(c.selection.id.toLowerCase()) || c.content_processing_allowed !== false || c.source_freshness !== "UNKNOWN" || typeof c.sync_configured !== "boolean" || !lastCheck(c.last_successful_check) || c.sync_started !== (c.last_successful_check !== null)) return false;
      connections.add(c.connection_id); return true;
    });
    return validRows && (!withTest || value.connections.some(function (c) {
      return c.connection_id === value.single_test_connection_id && c.provider === "gmail" && c.state === "ACTIVE" && !c.sync_configured;
    }));
  }
  function consent(provider, value, origin, address) {
    if (!IDS.includes(provider) || !keys(value, ["authorization_url", "expires_in"]) || value.expires_in !== 600 || typeof value.authorization_url !== "string" || value.authorization_url.length > 8192 || !mailbox(address)) return null;
    try {
      var u = new URL(value.authorization_url), def = DEFINITIONS[provider], q = u.searchParams;
      var names = ["client_id", "redirect_uri", "response_type", "scope", "state", "code_challenge", "code_challenge_method", "login_hint", "response_mode", "prompt"].concat(provider === "gmail" ? ["access_type", "include_granted_scopes"] : []);
      if (u.protocol !== "https:" || u.hostname !== def.host || u.pathname !== def.path || u.port || u.username || u.password || u.hash || Array.from(q.keys()).length !== names.length || !names.every(function (n) { return q.getAll(n).length === 1; }) || Array.from(q.keys()).some(function (n) { return !names.includes(n); })) return null;
      var callback = new URL(q.get("redirect_uri")), home = new URL(origin), scopes = q.get("scope").split(" ");
      if (provider === "gmail") {
        if (scopes.length !== def.scopes.length) return null;
        scopes = scopes.map(function (scope) { return scope === "https://www.googleapis.com/auth/userinfo.email" ? "email" : scope; });
      }
      if (callback.origin !== home.origin || callback.pathname !== "/api/mailboxes/" + provider + "/callback" || callback.search || callback.hash || callback.username || callback.password || q.get("response_type") !== "code" || q.get("code_challenge_method") !== "S256" || !/^[A-Za-z0-9_-]{43}$/.test(q.get("state")) || !/^[A-Za-z0-9_-]{43}$/.test(q.get("code_challenge")) || !/^[\x21-\x7e]{1,512}$/.test(q.get("client_id")) || q.get("login_hint").toLowerCase() !== address.toLowerCase() || scopes.slice().sort().join("|") !== def.scopes.slice().sort().join("|")) return null;
      if (provider === "gmail" ? q.get("response_mode") !== "form_post" || q.get("access_type") !== "offline" || q.get("prompt") !== "consent" || q.get("include_granted_scopes") !== "false" : q.get("response_mode") !== "query" || q.get("prompt") !== "select_account") return null;
      return u.href;
    } catch (_) { return null; }
  }
  function testReply(value, reading, expectedSubject) {
    if (!value || typeof value.subject !== "string" || value.subject.length !== 24 ||
        !/^Vindex-Test [0-9a-f]{12}$/.test(value.subject) || (expectedSubject && value.subject !== expectedSubject)) return false;
    if (reading && value.state === "read") {
      return keys(value, ["state", "subject", "text"]) && typeof value.text === "string" &&
        value.text.length <= 8192 && value.text.trim().length > 0;
    }
    return keys(value, ["state", "subject"]) && (reading ? ["waiting", "ambiguous", "unsupported", "used"] : ["ready", "used"]).includes(value.state);
  }
  function errorText(status) {
    return ({ 401: "Prijava je istekla. Prijavite se ponovo.", 403: "Pristup nije potvrđen. Prethodni prikaz je uklonjen.", 404: "Povezivanje pošte trenutno nije uključeno ili dostupno.", 409: "Stanje veze se promenilo. Osvežite pregled pre novog pokušaja.", 422: "Proverite adresu i oznaku ili identifikator fascikle.", 429: "Previše zahteva. Sačekajte pre novog pokušaja." })[status] || "Stanje veza nije potvrđeno. Pokušajte ponovo kasnije.";
  }
  function make(o) {
    var d = root.document, host = d.getElementById("pn-mailboxes"), session = o.sesija, api = o.api;
    var open = false, stopped = false, generation = 0, request = null, busy = false, snapshot = null, links = [], forms = {};
    var privateRead = null;
    var readUnknown = "Ishod čitanja nije potvrđen. Otvorite probnu poruku ponovo da biste proverili status.";
    function discardRead() {
      if (privateRead) { var previous = privateRead; privateRead = null; previous(); }
    }
    function node(tag, text, parent, className) { var n = d.createElement(tag); if (text) n.textContent = text; if (className) n.className = className; if (parent) parent.appendChild(n); return n; }
    node("h3", "Povezivanje pošte", host, "answer__h");
    node("p", "Pri povezivanju sa Gmailom Vindex proverava vašu Google adresu i izabranu oznaku. Povezivanje naloga ne pokreće čitanje poruka, uvoz istorije, obradu modelom ili govor. Vindex ovim putem ne šalje poštu.", host, "field__help");
    node("p", "Dozvola provajdera je samo za čitanje pošte. Izbor oznake ili fascikle je Vindex filter; ne sužava samu OAuth dozvolu naloga.", host, "field__help");
    var status = node("p", "", host, "list-state"); status.id = "pn-mailbox-status"; status.setAttribute("role", "status"); status.setAttribute("aria-live", "polite");
    var reload = node("button", "Osveži veze", host, "text-btn"); reload.type = "button"; reload.id = "pn-mailbox-refresh";
    var providers = node("div", "", host), connections = node("ul", "", host, "people"); connections.id = "pn-mailbox-connections";
    connections.setAttribute("aria-label", "Vaše veze sa poštom");
    function invalidateLinks() { links.forEach(function (l) { root.clearTimeout(l.timer); l.anchor.removeAttribute("href"); l.anchor.hidden = true; }); links = []; }
    function actor() { var s = session.stanje(); return s.stanje === session.STANJA.PRIJAVLJEN && s.korisnik && session.token() ? { user: s.korisnik, token: session.token() } : null; }
    function clear(resetFields) {
      discardRead(); generation++; if (request) request.abort(); request = null; busy = false; snapshot = null; invalidateLinks(); connections.replaceChildren();
      IDS.forEach(function (id) { forms[id].state.textContent = "Stanje nije potvrđeno."; if (resetFields) { forms[id].address.value = ""; forms[id].choice.value = id === "gmail" ? "Vindex-Test" : ""; forms[id].confirm.checked = false; } }); controls();
    }
    function controls() {
      var authenticated = !!actor(); reload.disabled = !open || busy || !authenticated;
      IDS.forEach(function (id) {
        var f = forms[id], p = snapshot && snapshot.providers.find(function (x) { return x.provider === id; });
        f.submit.disabled = !open || busy || !authenticated || !p || !p.configured || !mailbox(f.address.value) || !selection(id, f.choice.value) || !f.confirm.checked;
        [f.address, f.choice, f.confirm].forEach(function (n) { n.disabled = !open || busy || !authenticated || !p || !p.configured; });
      });
      connections.querySelectorAll("button").forEach(function (n) { n.disabled = busy || !snapshot || !authenticated; });
    }
    function capture() { var a = actor(); return a && { generation: generation, user: a.user, token: a.token, hash: root.location.hash }; }
    function current(c) { var a = actor(); return !!c && open && !stopped && generation === c.generation && a && a.user === c.user && a.token === c.token && root.location.hash === c.hash; }
    async function call(path, body, send, testRead) {
      if (busy || !open) return null;
      if (!testRead) discardRead();
      var c = capture(); if (!c) { clear(true); status.textContent = errorText(401); return null; }
      busy = true; invalidateLinks(); request = new root.AbortController(); var own = request;
      var timeout = root.setTimeout(function () { own.abort(); }, testRead ? 60000 : 12000); controls();
      try {
        var opts = { token: c.token, signal: own.signal };
        if (send) { opts.metod = "POST"; if (body) opts.telo = body; }
        else if (body) opts.parametri = body;
        var result = await api[send ? "send" : "get"](path, opts);
        if (!current(c)) { if (generation === c.generation && open) { clear(true); status.textContent = "Korisnička sesija ili prikaz se promenio. Prethodni sadržaj je uklonjen."; } return null; }
        if (own.signal.aborted || !result || !result.ok) { clear(false); status.textContent = testRead && (!result || own.signal.aborted || !result.status || result.status >= 500)
          ? readUnknown + " Prvo kliknite na „Osveži veze“." : errorText(result && result.status); return null; }
        return { data: result.podaci, context: c };
      } catch (_) { if (current(c)) { clear(false); status.textContent = testRead ? readUnknown + " Prvo kliknite na „Osveži veze“." : errorText(0); } return null; }
      finally { root.clearTimeout(timeout); if (request === own) { request = null; busy = false; controls(); } }
    }
    function testMessage(row, connection) {
      var endpoint = "/api/mailboxes/connections/" + connection.connection_id + "/test-message";
      var owner = capture(), listed = snapshot;
      var panel = node("div", "", row), show = node("button", "Jedna testna poruka", panel, "text-btn");
      show.type = "button";
      var feedback = node("p", "", panel, "field__help"); feedback.setAttribute("role", "status");
      var detail = node("div", "", panel);
      function available() { return !busy && !d.hidden && current(owner) && snapshot === listed; }
      var messages = {
        waiting: "Poruka još nije pronađena. Proverite naslov i oznaku Vindex-Test pa pokušajte ponovo.",
        ambiguous: "Više poruka odgovara ovom naslovu. Ostavite oznaku Vindex-Test samo na jednoj od njih.",
        unsupported: "Za probu koristite kratak običan tekst bez priloga i potpisa. Označite samo jednu svoju poruku sa ovim naslovom.",
        used: "Jednokratno čitanje je iskorišćeno."
      };
      function renderReady(subject) {
        detail.replaceChildren();
        node("p", "Sa adrese " + connection.mailbox + " pošaljite sebi kratak probni tekst bez priloga i potpisa. Upišite tačno ovaj naslov:", detail);
        node("code", subject, detail);
        node("p", "Dodajte Gmail oznaku Vindex-Test toj poruci. Dugme prikazuje naslov i tekst samo jednom.", detail);
        var read = node("button", "Pročitaj jednu testnu poruku", detail, "text-btn"); read.type = "button";
        read.addEventListener("click", async function () {
          if (!available()) return;
          discardRead();
          feedback.textContent = "Provera testne poruke…";
          function forget() { detail.replaceChildren(); feedback.textContent = "Otvorite probnu poruku ponovo da biste proverili status."; }
          privateRead = forget;
          var reply = await call(endpoint, {}, true, true);
          if (!reply || !current(reply.context) || snapshot !== listed || privateRead !== forget) return;
          if (!testReply(reply.data, true, subject)) { discardRead(); feedback.textContent = readUnknown; return; }
          var result = reply.data;
          if (result.state !== "read") {
            privateRead = null;
            if (result.state === "used") detail.replaceChildren();
            feedback.textContent = messages[result.state];
            return;
          }
          detail.replaceChildren();
          feedback.textContent = "Testna poruka je pročitana.";
          node("h4", result.subject, detail, "answer__h");
          node("p", result.text, detail, "note__text");
          var hide = node("button", "Sakrij poruku", detail, "text-btn"); hide.type = "button";
          hide.addEventListener("click", discardRead);
        });
      }
      show.addEventListener("click", async function () {
        if (!available()) return;
        discardRead();
        detail.replaceChildren(); feedback.textContent = "Provera statusa…";
        var reply = await call(endpoint, null, false);
        if (!reply || !current(reply.context) || snapshot !== listed) return;
        if (!testReply(reply.data, false)) { feedback.textContent = "Status probe nije potvrđen."; return; }
        if (reply.data.state === "used") { feedback.textContent = messages.used; return; }
        feedback.textContent = ""; renderReady(reply.data.subject);
      });
    }
    function render(value) {
      snapshot = value; connections.replaceChildren();
      // All labels are static Serbian; server data is rendered only as text.
      value.providers.forEach(function (p) { forms[p.provider].state.textContent = p.configured ? "Server je podešen za početak povezivanja." : "Povezivanje nije podešeno na serveru."; });
      var labels = { ACTIVE: "Nalog je povezan.", PAUSED: "Veza je pauzirana.", REAUTH_REQUIRED: "Potrebna je nova saglasnost naloga.", REVOKED: "Veza je uklonjena iz Vindexa.", ERROR: "Veza zahteva proveru." };
      value.connections.forEach(function (c) {
        var row = node("li", "", connections, "people__item"); row.dataset.connectionId = c.connection_id;
        node("span", DEFINITIONS[c.provider].name + " — " + c.mailbox, row, "people__name");
        node("span", labels[c.state] + (c.sync_configured ? " Automatska provera je podešena." : " Automatska provera nije podešena.") + " Ažurnost izvora nije poznata. Obrada sadržaja modelom ili govorom nije dozvoljena.", row, "people__meta");
        node("span", c.last_successful_check ? "Poslednja uspešna provera (UTC): " + c.last_successful_check : "Uspešna provera sandučeta nije potvrđena.", row, "people__meta");
        node("span", (c.provider === "gmail" ? "Oznaka: " : "Fascikla: ") + c.selection.id, row, "people__meta");
        if (c.state !== "REVOKED") {
          var remove = node("button", "Ukloni vezu iz Vindexa", row, "text-btn"); remove.type = "button";
          remove.addEventListener("click", async function () {
            var r = await call("/api/mailboxes/connections/" + c.connection_id + "/disconnect", null, true);
            if (!r || !current(r.context)) return;
            if (!keys(r.data, ["connection_id", "state", "credentials_removed", "provider_grant_revoked", "content_processing_allowed"]) || r.data.connection_id !== c.connection_id || r.data.state !== "REVOKED" || r.data.credentials_removed !== true || r.data.provider_grant_revoked !== false || r.data.content_processing_allowed !== false) { clear(false); status.textContent = errorText(0); return; }
            await load("Veza i sačuvani pristup uklonjeni su iz Vindexa. Saglasnost kod provajdera nije opozvana ovim postupkom.");
          });
        }
        if (c.connection_id === value.single_test_connection_id) testMessage(row, c);
      });
      controls();
    }
    async function load(message) {
      if (busy || !open) return;
      snapshot = null; connections.replaceChildren(); invalidateLinks(); status.textContent = "Provera veza…"; controls();
      var r = await call("/api/mailboxes/connections", { single_test: "1" }, false); if (!r || !current(r.context)) return;
      if (!listing(r.data)) { clear(false); status.textContent = errorText(0); return; }
      render(r.data); status.textContent = message || (r.data.connections.length ? "Prikazane su samo veze trenutno prijavljenog naloga." : "Pregled je potvrđen: ovaj nalog nema sačuvanu vezu. To nije potvrda provere sandučeta.");
    }
    IDS.forEach(function (id) {
      var box = node("form", "", providers), title = node("h4", DEFINITIONS[id].name, box, "answer__h"); title.id = "pn-mailbox-" + id + "-title"; box.setAttribute("aria-labelledby", title.id);
      var state = node("p", "Stanje nije potvrđeno.", box, "field__help"); state.id = "pn-mailbox-" + id + "-state";
      var al = node("label", "Adresa naloga", box, "field"), address = node("input", "", al, "field__input"); address.type = "email"; address.maxLength = 254; address.autocomplete = "off"; address.placeholder = "advokat@example.invalid"; address.id = "pn-mailbox-" + id + "-address";
      var cl = node("label", id === "gmail" ? "Naziv postojeće test oznake" : "Kanonski identifikator postojeće test fascikle", box, "field"), choice = node("input", "", cl, "field__input"); choice.type = "text"; choice.maxLength = id === "gmail" ? 256 : 512; choice.autocomplete = "off"; choice.value = id === "gmail" ? "Vindex-Test" : ""; choice.id = "pn-mailbox-" + id + "-selection";
      node("p", id === "gmail" ? "Vindex-Test je predlog naziva postojeće korisničke oznake, nije izbor celog Inbox-a. Oznaka se ne kreira automatski. Koristite samo dogovorene sintetičke poruke." : "Unesite izričito potvrđen identifikator test fascikle. Inbox se ne bira automatski; njegova prečica nije identifikator.", box, "field__help");
      var checkLabel = node("label", "", box, "field__label"), confirm = node("input", "", checkLabel); confirm.type = "checkbox"; confirm.id = "pn-mailbox-" + id + "-confirm";
      node("span", "Potvrđujem postojeću test oznaku/fasciklu i sintetički sadržaj. Bez uvoza istorije, slanja i obrade modelom ili govorom.", checkLabel);
      var submit = node("button", "Pripremi povezivanje", box, "text-btn"); submit.type = "submit"; submit.id = "pn-mailbox-" + id + "-connect";
      var next = node("a", "Nastavi na " + DEFINITIONS[id].name + " u novom tabu", box, "text-btn"); next.id = "pn-mailbox-" + id + "-consent"; next.target = "_blank"; next.rel = "noopener noreferrer"; next.hidden = true;
      forms[id] = { state: state, address: address, choice: choice, confirm: confirm, submit: submit };
      [address, choice, confirm].forEach(function (n) { n.addEventListener("input", function () { invalidateLinks(); controls(); }); n.addEventListener("change", function () { invalidateLinks(); controls(); }); });
      box.addEventListener("submit", async function (e) {
        e.preventDefault(); if (submit.disabled) return;
        var value = { mailbox: address.value, selection: selection(id, choice.value) }, chosen = choice.value;
        var r = await call("/api/mailboxes/" + id + "/connect", value, true); if (!r || !current(r.context)) return;
        if (address.value !== value.mailbox || choice.value !== chosen || !confirm.checked) { invalidateLinks(); status.textContent = "Izbor se promenio. Pripremite novo povezivanje."; return; }
        var href = consent(id, r.data, root.location.origin, value.mailbox);
        if (!href) { clear(false); status.textContent = "Server nije potvrdio bezbedan put saglasnosti. Povezivanje nije pokrenuto."; return; }
        var expires = Date.now() + 600000;
        next.href = href; next.hidden = false;
        var link = { anchor: next, timer: root.setTimeout(function () { next.removeAttribute("href"); next.hidden = true; }, 600000) }; links.push(link);
        next.onclick = function (event) { if (!current(r.context) || Date.now() >= expires || address.value !== value.mailbox || choice.value !== chosen || !confirm.checked) { event.preventDefault(); invalidateLinks(); status.textContent = "Saglasnost je istekla ili se kontekst promenio. Pripremite novo povezivanje."; } };
        status.textContent = "Veza još nije uspostavljena. Izričito nastavite u novom tabu i dovršite saglasnost; zatim se vratite i osvežite veze.";
      });
    });
    reload.addEventListener("click", function () { load(); });
    var unsubscribe = session.naPromenu(function () { clear(true); status.textContent = "Korisnička sesija se promenila. Prethodni prikaz je uklonjen."; if (open && actor()) load(); });
    function routeChanged() { if (open && root.location.hash !== "#/podesavanja/integracije") { clear(true); status.textContent = ""; } }
    function hideIfNeeded() { if (d.hidden) discardRead(); }
    d.addEventListener("visibilitychange", hideIfNeeded);
    root.addEventListener("pagehide", discardRead);
    root.addEventListener("hashchange", routeChanged);
    clear(true);
    return {
      otvori: function () { open = true; clear(true); if (actor()) load(); else status.textContent = errorText(401); },
      zatvori: function () { open = false; clear(true); status.textContent = ""; },
      zaustavi: function () { stopped = true; open = false; clear(true); unsubscribe(); root.removeEventListener("hashchange", routeChanged);
        root.removeEventListener("pagehide", discardRead); d.removeEventListener("visibilitychange", hideIfNeeded); status.textContent = ""; }
    };
  }
  root.VxMailboxSettings = Object.freeze({ validListing: listing, safeConsentUrl: consent, selection: selection, validMailbox: mailbox });
  root.VxPodesavanjaSekcije = root.VxPodesavanjaSekcije || {};
  root.VxPodesavanjaSekcije.integracije = make;
})(window);
