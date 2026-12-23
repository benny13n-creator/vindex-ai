/* Vindex V2 NG — PRIJEM DOKUMENATA u predmet: Smart Intake + OCR (NS005, Task 14).
 *
 * Ugovori (routers/smart_intake.py):
 *   POST /api/smart-intake/documents (multipart `files`, `receipt_ids`) → 202 {idempotency_mode, rezultati[{filename, receipt_id?, ok, job_id?, already_submitted?, greska?}],
 *        nastavlja, preostali_fajlovi}. Novi klijent ponavlja prijem po stabilnom receipt_id; novi prijem istih bajtova dobija drugi ID.
 *   GET  /api/smart-intake/jobs/{id} → {job{status, attempts, last_error, original_filename, predmet_id},
 *        dokument{tip, tip_pouzdanost, ocr_koriscen}|null, entiteti[{entity_id, entity_type, value, confidence, needs_review, corrected}],
 *        potrebna_provera{razlog, polja}|null}. Tuđ posao → 404.
 *   POST /api/smart-intake/entities/{id}/correct {corrected_value} — original se ne briše
 *   POST /api/smart-intake/jobs/{id}/review/resolve | /review/reject
 *   POST /api/smart-intake/jobs/{id}/finalize {predmet_id} — prikačuje dokument OVOM predmetu; polja predmeta se NE menjaju;
 *        bez imena klijenta ne pravi klijenta. Pre razrešenog pregleda → 409.
 * Stanja posla su STVARNA stanja baze (migracija 073), bez izmišljenih procenata:
 *   received (+attempts>0 = ponovni pokušaj) · preprocessing · classifying · extracting · matching · dedup_check ·
 *   awaiting_review · completed · failed (trajno, posle najvećeg broja pokušaja).
 * Izvučen podatak je PREDLOG: pouzdanost se prikazuje, nesiguran podatak traži pregled, odsutan podatak nije prazan.
 */
(function (root) {
  "use strict";

  /* Praćenje stanja posla (OCR001-STATUS-RECOVERY). Ruta stanja ima „60/minute“ po IP adresi i putanji posla; jedan
   * posao na 10 s je 6 zahteva u minutu, a svaki posao ima svoj brojač. Rok praćenja važi i kad zahtevi stalno padaju, a zahtev koji
   * „visi“ prekida se posle ZAHTEV_MS. Posle 429 čeka se `Retry-After` ako ga server pošalje, inače ceo prozor limita. */
  var RAZMAK_MS = 10000, NAJDUZE_MS = 5 * 60 * 1000, ZAHTEV_MS = 20000, POSLE_429_MS = 60000, NAJDUZE_CEKANJE_MS = 60000;
  var KONACNE_GRESKE = { NOT_FOUND: "Posao nije dostupan.", AUTH_REQUIRED: "Prijava više nije važeća. Stanje posla se ne prati.",
    FORBIDDEN: "Nemate pristup ovom poslu." };
  function cekanjePosleGreske(g, uzastopno) {
    if (g && g.kod === "RATE_LIMITED") {
      var ra = Number(g.retryAfter);
      return Number.isFinite(ra) && ra > 0 ? Math.min(Math.max(ra * 1000, RAZMAK_MS), NAJDUZE_MS) : POSLE_429_MS;
    }
    return Math.min(RAZMAK_MS * Math.pow(2, Math.max(0, uzastopno - 1)), NAJDUZE_CEKANJE_MS);   // 10 · 20 · 40 · 60 · 60 s
  }
  var ZAVRSNA = { awaiting_review: 1, completed: 1, failed: 1 };
  var STANJA = { received: "U redu za obradu", preprocessing: "Priprema dokumenta", classifying: "Prepoznavanje vrste dokumenta",
    extracting: "Izdvajanje podataka", matching: "Povezivanje podataka", dedup_check: "Provera duplikata",
    awaiting_review: "Čeka vaš pregled", completed: "Obrađeno — spremno za prikačivanje", failed: "Obrada nije uspela" };
  /* QA-03: nazivi vrsta dokumenata i izdvojenih polja su u src/nazivi.js (isti rečnik kao dosije i analiza). */
  var NAZIVI = root.VxNazivi;
  var RAZLOZI = { ocr_failed: "Tekst dokumenta nije mogao da se pročita (OCR nije uspeo). Ništa nije izvučeno.",
    classification_uncertain: "Vrsta dokumenta nije pouzdano prepoznata.", low_confidence_extraction: "Neki podaci nisu pouzdano izdvojeni.",
    segmentation_uncertain: "Nije sigurno gde jedan dokument prestaje, a drugi počinje." };
  var DOZVOLJENO = /\.(pdf|docx|txt|jpe?g|png)$/i, MAX_B = 25 * 1024 * 1024;
  /* N1: finalize `razlog: "prazan_tekst"` — iz dokumenta nije izdvojen nijedan znak teksta (OCR ga nije pročitao). */
  var PORUKA_BEZ_TEKSTA = "Dokument NIJE prikačen: iz njega nije izdvojen tekst (OCR nije pročitao sadržaj), a predmetu se prikačuju samo "
    + "dokumenti sa izdvojenim tekstom. Ponovno prikačivanje neće pomoći — otpremite čitljiviji snimak ili isti dokument kao PDF sa tekstom.";

  function tekst(v) { return String(v == null ? "" : v).trim(); }
  /* OCR001: PRIKACENO · U_TOKU · NEPOTPUNO · NIJE_PRIKACENO (routers/smart_intake.py::_stanje_prikacivanja). Server bez
   * tog polja (pre OCR001): `predmet_id` je tada bio jedini znak. */
  var PRIKACIVANJA = { PRIKACENO: 1, U_TOKU: 1, NEPOTPUNO: 1, NIJE_PRIKACENO: 1 };
  function prikacivanje(j) { var s = tekst(j && j.prikacivanje); return PRIKACIVANJA[s] ? s : "NEPOZNATO"; }
  function ispravanId(v) { return /^[A-Za-z0-9_-]{1,64}$/.test(tekst(v)); }
  function procenat(p) { var n = Number(p); return Number.isFinite(n) ? Math.round(n * 100) + "%" : "—"; }
  function nazivPolja(t) { return NAZIVI.poljePodatka(t); }
  function nazivVrste(t) { return NAZIVI.vrstaDokumenta(t) || "Nije prepoznato"; }

  function napravi(o) {
    /* VCR001 T02: isti modul služi i strani „Nov predmet → Iz dokumenta“ (prefiks „nd“, ID-jevi nd-*). U tom režimu
     * finalize NE nosi predmet_id (backend otvara predmet iz dokumenta, uz `klijent_strana` po izboru advokata);
     * kad predmet nastane, ostali dokumenti iste sesije se prikače njemu. */
    var P = o.prefiks || "pd";
    var d = root.document, $ = function (id) { return d.getElementById(P === "pd" ? id : P + id.slice(2)); };
    var sesija = o.sesija, api = o.api, osvezi = o.osvezi || function () {}, naOtvoren = o.naOtvoren || function () {};
    var trenutni = null, gen = 0, poslovi = [], saljem = false, originalUrls = [];
    var officePanel = null, officeRequest = null, ocrPolicyAvailable = false;
    var NASTAVAK_PREFIX = "vindex:smart-intake:resume:v1:";

    function kljucNastavka(korisnik, predmet) {
      return NASTAVAK_PREFIX + encodeURIComponent(korisnik) + ":" + encodeURIComponent(predmet);
    }
    function procitajNastavak(korisnik, predmet) {
      var sirovo;
      try { sirovo = root.sessionStorage.getItem(kljucNastavka(korisnik, predmet)); }
      catch (e) { return { ok: false, kod: "nedostupan" }; }
      if (sirovo === null) return { ok: true, poslovi: [] };
      var zapis;
      try { zapis = JSON.parse(sirovo); } catch (e) { return { ok: false, kod: "neispravan" }; }
      if (!zapis || typeof zapis !== "object" || Array.isArray(zapis)
          || Object.keys(zapis).sort().join(",") !== "korisnik,poslovi,predmet_id,verzija"
          || zapis.verzija !== 1 || zapis.korisnik !== korisnik || zapis.predmet_id !== predmet
          || !Array.isArray(zapis.poslovi) || zapis.poslovi.some(function (id) { return typeof id !== "string" || id !== tekst(id) || !ispravanId(id); }))
        return { ok: false, kod: "neispravan" };
      var jedinstveni = [];
      zapis.poslovi.forEach(function (id) { if (jedinstveni.indexOf(id) < 0) jedinstveni.push(id); });
      return { ok: true, poslovi: jedinstveni };
    }
    function sacuvajNastavak(ids) {
      if (P !== "pd" || !ids.length || !trenutni || !trenutni.id) return true;
      var s = sesija.stanje();
      if (s.stanje !== sesija.STANJA.PRIJAVLJEN || s.korisnik !== trenutni.korisnik) return false;
      var prethodno = procitajNastavak(trenutni.korisnik, trenutni.id);
      if (!prethodno.ok && prethodno.kod === "nedostupan") return false;
      var svi = prethodno.ok ? prethodno.poslovi.slice() : [];
      ids.forEach(function (id) { if (ispravanId(id) && svi.indexOf(id) < 0) svi.push(id); });
      try {
        root.sessionStorage.setItem(kljucNastavka(trenutni.korisnik, trenutni.id), JSON.stringify({
          verzija: 1, korisnik: trenutni.korisnik, predmet_id: trenutni.id, poslovi: svi
        }));
        return true;
      } catch (e) { return false; }
    }
    function ukloniNastavakPosla(id) {
      if (P !== "pd" || !trenutni || !trenutni.id) return;
      var prethodno = procitajNastavak(trenutni.korisnik, trenutni.id);
      if (!prethodno.ok) return;
      var ostali = prethodno.poslovi.filter(function (x) { return x !== id; });
      if (ostali.length === prethodno.poslovi.length) return;
      try {
        var storage = root.sessionStorage, key = kljucNastavka(trenutni.korisnik, trenutni.id);
        if (ostali.length) storage.setItem(key, JSON.stringify({ verzija: 1, korisnik: trenutni.korisnik, predmet_id: trenutni.id, poslovi: ostali }));
        else storage.removeItem(key);
      } catch (e) {}
    }
    function ukloniNastavkeKorisnika(korisnik) {
      if (P !== "pd" || !ispravanId(korisnik)) return;
      try {
        var storage = root.sessionStorage, pocetak = NASTAVAK_PREFIX + encodeURIComponent(korisnik) + ":", kljucevi = [];
        for (var i = 0; i < storage.length; i++) {
          var key = storage.key(i);
          if (key && key.indexOf(pocetak) === 0) kljucevi.push(key);
        }
        kljucevi.forEach(function (key) { storage.removeItem(key); });
      } catch (e) {}
    }
    function obnoviNastavak() {
      if (P !== "pd" || !trenutni || !trenutni.id) return;
      var s = sesija.stanje();
      if (s.stanje !== sesija.STANJA.PRIJAVLJEN || !ispravanId(s.korisnik) || s.korisnik !== trenutni.korisnik) return;
      var zapis = procitajNastavak(trenutni.korisnik, trenutni.id);
      if (!zapis.ok) {
        poruka("pd-poruka", "nepoznato", "Nastavak poslova nije mogao da se učita. Proverite prijavu i stanje predmeta.");
        return;
      }
      zapis.poslovi.forEach(function (id) { dodajPosao(id, "", false, true); });
    }
    function upozorenjeNastavka() {
      return "Prikaz poslova nije sačuvan u ovoj kartici. Ostanite na ovoj stranici da biste pratili obradu.";
    }
    var receiptUser = null, receiptEntries = [], receiptStorageOk = true;

    function el(tag, cls, t) { var e = d.createElement(tag); if (cls) e.className = cls; if (t != null) e.textContent = t; return e; }
    function poruka(id, st, t) { var n = $(id); if (!st) { n.hidden = true; n.textContent = ""; delete n.dataset.stanje; return; } n.hidden = false; n.dataset.stanje = st; n.textContent = t; }
    function zivi(p) { var s = sesija.stanje(); return !!trenutni && p.gen === gen && s.stanje === sesija.STANJA.PRIJAVLJEN && s.korisnik === trenutni.korisnik; }
    function zaustaviPracenje(p) { if (p.tajmer) { clearTimeout(p.tajmer); p.tajmer = null; } if (p.k) { p.k.abort(); p.k = null; } p.radiStatusa = false; }

    /* N02: the retry key survives an unknown response/reload in this tab. Only opaque receipt IDs and file descriptors
     * are stored; document bytes, extracted text and auth tokens never enter browser storage. The server still binds
     * receipt IDs to the authenticated user and verifies the submitted content hash. */
    // Share PR #89's user-cleanup prefix while keeping a distinct suffix from per-matter job records.
    function receiptStorageKey(uid) { return "vindex:smart-intake:resume:v1:" + encodeURIComponent(tekst(uid)) + ":receipt"; }
    function validReceiptId(v) { return /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(tekst(v)); }
    function descriptor(f) { return { name: tekst(f && f.name), size: Number(f && f.size) || 0,
      lastModified: Number(f && f.lastModified) || 0, type: tekst(f && f.type) }; }
    function descriptorKey(x) { return JSON.stringify([x.name, x.size, x.lastModified, x.type]); }
    function ucitajReceiptEvidenciju(uid) {
      uid = tekst(uid);
      if (receiptUser === uid) return;
      receiptUser = uid; receiptEntries = []; receiptStorageOk = true;
      try {
        var raw = root.sessionStorage && root.sessionStorage.getItem(receiptStorageKey(uid));
        var saved = raw ? JSON.parse(raw) : [];
        if (Array.isArray(saved)) receiptEntries = saved.filter(function (x) {
          return x && validReceiptId(x.receipt_id) && x.file && typeof x.file.name === "string"
            && Number.isFinite(Number(x.file.size)) && Number.isFinite(Number(x.file.lastModified))
            && typeof x.file.type === "string";
        }).slice(-500);
      } catch (_) { receiptStorageOk = false; receiptEntries = []; }
    }
    function sacuvajReceiptEvidenciju() {
      try {
        if (!root.sessionStorage || !receiptUser) throw new Error("sessionStorage unavailable");
        root.sessionStorage.setItem(receiptStorageKey(receiptUser), JSON.stringify(receiptEntries.slice(-500)));
        receiptStorageOk = true; return true;
      } catch (_) { receiptStorageOk = false; return false; }
    }
    function noviReceiptId() {
      var c = root.crypto;
      if (c && typeof c.randomUUID === "function") return c.randomUUID().toLowerCase();
      if (!c || typeof c.getRandomValues !== "function") throw new Error("secure UUID generator unavailable");
      var b = new Uint8Array(16); c.getRandomValues(b); b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128;
      var h = Array.prototype.map.call(b, function (n) { return n.toString(16).padStart(2, "0"); }).join("");
      return h.slice(0, 8) + "-" + h.slice(8, 12) + "-" + h.slice(12, 16) + "-" + h.slice(16, 20) + "-" + h.slice(20);
    }
    function receiptIdsFor(files, uid, ocrLanguage) {
      ucitajReceiptEvidenciju(uid);
      var used = {}, ids = [];
      files.forEach(function (f) {
        var d = descriptor(f), key = descriptorKey(d), old = receiptEntries.find(function (x) {
          return !used[x.receipt_id] && descriptorKey(x.file) === key;
        });
        if (old) {
          if ((old.ocr_language || null) !== (ocrLanguage || null)) throw new Error("OCR_RECEIPT_POLICY_CHANGED");
          used[old.receipt_id] = true; ids.push(old.receipt_id);
        }
        else {
          var id = noviReceiptId();
          receiptEntries.push({ receipt_id: id, file: d, ocr_language: ocrLanguage || null });
          used[id] = true; ids.push(id);
        }
      });
      sacuvajReceiptEvidenciju();
      return ids;
    }
    function ukloniReceiptIds(ids) {
      var remove = {}; ids.forEach(function (id) { remove[id] = true; });
      receiptEntries = receiptEntries.filter(function (x) { return !remove[x.receipt_id]; });
      sacuvajReceiptEvidenciju();
    }

    function ocisti() {
      gen++;
      ocrPolicyAvailable = false;
      var policyControl=$("pd-ocr-policy"); if(policyControl)policyControl.hidden=true;
      if (officeRequest) { officeRequest.abort(); officeRequest = null; }
      if (officePanel) { officePanel.remove(); officePanel = null; }
      poslovi.forEach(zaustaviPracenje);
      originalUrls.forEach(function (x) { clearTimeout(x.tajmer); try { root.URL.revokeObjectURL(x.url); } catch (_) {} });
      originalUrls = [];
      poslovi = []; trenutni = null; saljem = false;
      $("pd-forma").reset(); $("pd-poslovi").replaceChildren();
      var stranka=$("pd-klijent-strana"); if(stranka)stranka.value="";
      poruka("pd-poruka", null); poruka("pd-stanje", null);
      $("pd-otpremi").disabled = false; $("pd-otpremi").textContent = "Otpremi";
    }

    /* ── Otpremanje ── */
    async function otpremi() {
      if (saljem || !trenutni) return;
      var fajlovi = Array.prototype.slice.call($("pd-fajlovi").files || []);
      if (!fajlovi.length) { poruka("pd-poruka", "greska", "Izaberite bar jedan fajl."); return; }
      var losi = fajlovi.filter(function (f) { return !DOZVOLJENO.test(f.name) || f.size > MAX_B || f.size < 1; });
      if (losi.length) { poruka("pd-poruka", "greska", "Nije poslato: " + losi.map(function (f) { return f.name; }).join(", ") + " — podržano je PDF, DOCX, TXT, JPG i PNG, do 25 MB po fajlu."); return; }
      var s = sesija.stanje();
      if (s.stanje !== sesija.STANJA.PRIJAVLJEN || s.korisnik !== trenutni.korisnik) { poruka("pd-poruka", "greska", "Niste prijavljeni. Ništa nije poslato."); return; }
      var languageControl=$("pd-ocr-language");
      var ocrLanguage=ocrPolicyAvailable && languageControl ? languageControl.value : null;
      if (ocrLanguage && ["eng","srp_latn+eng","srp+eng"].indexOf(ocrLanguage)<0) {
        poruka("pd-poruka", "greska", "OCR jezik izvora nije potvrđen. Ništa nije poslato."); return;
      }
      var receiptIds;
      try { receiptIds = receiptIdsFor(fajlovi, s.korisnik, ocrLanguage); }
      catch (e) { poruka("pd-poruka", "greska", e.message === "OCR_RECEIPT_POLICY_CHANGED"
        ? "Jezik prethodnog pokušaja je promenjen. Vratite isti izbor i prvo razjasnite ishod tog prijema; ništa nije poslato."
        : "Bezbedan identitet prijema nije mogao da se napravi. Ništa nije poslato."); return; }
      var fd = new FormData();
      fajlovi.forEach(function (f) { fd.append("files", f, f.name); });
      receiptIds.forEach(function (id) { fd.append("receipt_ids", id); });
      if (ocrLanguage) fd.append("ocr_language", ocrLanguage);
      if(ocrPolicyAvailable)fd.append("check_original_duplicates","true");
      var nova=root.document.getElementById(P+"-nova-dostava");
      fd.append("confirm_duplicate_originals",nova && nova.checked ? "true":"false");
      var moja = gen;
      saljem = true; $("pd-otpremi").disabled = true; $("pd-otpremi").textContent = "Otpremanje…";
      poruka("pd-poruka", "ucitavanje", "Otpremanje " + fajlovi.length + (fajlovi.length === 1 ? " fajla…" : " fajlova…"));
      var r = await api.send("/api/smart-intake/documents", { telo: fd, token: sesija.token(), oblik: function (x) { return Array.isArray(x.rezultati); } });
      if (moja !== gen) return;
      saljem = false; $("pd-otpremi").disabled = false; $("pd-otpremi").textContent = "Otpremi";
      if (!r.ok) {
        var g = r.greska || {};
        poruka("pd-poruka", g.ishodNepoznat ? "nepoznato" : "greska", g.ishodNepoznat
          ? "Ishod prijema nije poznat. Zadržan je identitet ovog prijema; ponovo izaberite iste fajlove u ovoj kartici." + (receiptStorageOk ? "" : " Osvežavanje stranice može izgubiti mogućnost istog pokušaja jer browser skladište nije dostupno.")
          : g.kod === "RATE_LIMITED" ? "Previše otpremanja u kratkom roku. Pokušajte malo kasnije. Ništa nije poslato."
          : g.kod === "AUTH_REQUIRED" ? "Prijava više nije važeća. Ništa nije poslato." : "Server je odbio otpremanje. Ništa nije poslato.");
        return;
      }
      if (!r.podaci) { poruka("pd-poruka", "nepoznato", "Odgovor prijema nije mogao da se pročita. Identitet je sačuvan ako je browser skladište dostupno; ponovo izaberite iste fajlove."); return; }
      if (r.podaci.idempotency_mode !== "receipt_v1" || !Array.isArray(r.podaci.rezultati)) {
        poruka("pd-poruka", "nepoznato", "Server nije potvrdio podršku za identitet prijema. Ishod ostaje nepoznat; ne menjajte fajlove niti započinjite novi prijem dok se isto slanje ne razreši.");
        return;
      }
      var selected = {}; receiptIds.forEach(function (id) { selected[id] = true; });
      var byReceipt = {}, protocolValid = true;
      r.podaci.rezultati.forEach(function (x) {
        if (!x || !validReceiptId(x.receipt_id) || !selected[x.receipt_id] || byReceipt[x.receipt_id]) protocolValid = false;
        else byReceipt[x.receipt_id] = x;
      });
      if (!protocolValid) {
        poruka("pd-poruka", "nepoznato", "Odgovor ne odgovara identitetima poslatih fajlova. Ishod ostaje nepoznat; ponovite iste fajlove u ovoj kartici.");
        return;
      }
      var neuspeli = [], nepoznati = [], poznati = [], prihvaceni = [];
      receiptIds.forEach(function (id, idx) {
        var x = byReceipt[id];
        if (!x) { nepoznati.push(tekst(fajlovi[idx].name)); return; }
        if (x.ishod === "prihvaceno" && x.ok === true && ispravanId(x.job_id)) {
          prihvaceni.push({ receiptId: id, id: tekst(x.job_id), ime: tekst(x.filename), vecPoslat: !!x.already_submitted });
          poznati.push(id); return;
        }
        if (x.ishod === "odbijeno" && x.ok === false) {
          poznati.push(id); neuspeli.push(tekst(x.filename || fajlovi[idx].name) + ": " + (tekst(x.greska) || "prijem nije prihvaćen")); return;
        }
        nepoznati.push(tekst(x.filename || fajlovi[idx].name));
      });

      // Persist accepted job IDs before adding jobs starts any status GET.
      var nastavakZaPredmet = P === "pd" && !!(trenutni && trenutni.id);
      var nastavakSacuvan = prihvaceni.length
        ? (nastavakZaPredmet ? sacuvajNastavak(prihvaceni.map(function (x) { return x.id; })) : false)
        : true;
      var uklonjeniReceiptIds = poznati.slice();
      if (nastavakZaPredmet && prihvaceni.length && !nastavakSacuvan) {
        // Retain the confirmed receipt ID as a same-receipt fallback if its job pointer could not be stored.
        var prihvaceniPoReceipt = {};
        prihvaceni.forEach(function (x) { prihvaceniPoReceipt[x.receiptId] = true; });
        uklonjeniReceiptIds = uklonjeniReceiptIds.filter(function (id) { return !prihvaceniPoReceipt[id]; });
      }
      ukloniReceiptIds(uklonjeniReceiptIds);
      $("pd-forma").reset();
      prihvaceni.forEach(function (x) { dodajPosao(x.id, x.ime, x.vecPoslat, false); });
      var delovi = [];
      if (neuspeli.length) delovi.push("Nije primljeno — " + neuspeli.join("; ") + ".");
      if (nepoznati.length) delovi.push("Ishod nije poznat za: " + nepoznati.join(", ") + ". Ponovo izaberite samo te fajlove; identitet prijema ostaje sačuvan." + (receiptStorageOk ? "" : " Nastavak posle osvežavanja nije dostupan jer browser skladište nije omogućeno."));
      if (r.podaci.nastavlja && Array.isArray(r.podaci.preostali_fajlovi) && r.podaci.preostali_fajlovi.length)
        delovi.push("Server je obradio deo fajlova; ponovo otpremite preostale: " + r.podaci.preostali_fajlovi.map(tekst).join(", ") + ".");
      if (prihvaceni.length && nastavakZaPredmet && !nastavakSacuvan) delovi.push(upozorenjeNastavka());
      if (prihvaceni.length && !nastavakZaPredmet) delovi.push("Nastavak statusa za prijem pre otvaranja predmeta nije sačuvan za povratak posle osvežavanja. Ostanite u ovom prikazu dok predmet ne bude otvoren.");
      var imaNepotpuno = nepoznati.length > 0 || (r.podaci.nastavlja && r.podaci.preostali_fajlovi && r.podaci.preostali_fajlovi.length);
      var porukaStanje = imaNepotpuno ? "nepoznato"
        : (neuspeli.length ? "greska" : (nastavakZaPredmet && prihvaceni.length && !nastavakSacuvan ? "nepoznato" : "uspeh"));
      poruka("pd-poruka", porukaStanje, delovi.length ? delovi.join(" ") : "Dokumenti su primljeni i obrađuju se. Obrada se nastavlja na serveru i ako napustite ovu stranicu.");
    }

    /* ── Posao ── */
    function dodajPosao(id, ime, vecPoslat, obnovljen) {
      if (!ispravanId(id) || poslovi.some(function (p) { return p.id === id; })) return;
      var p = { id: id, ime: ime, vecPoslat: vecPoslat, obnovljen: obnovljen === true, gen: gen, od: Date.now(), podaci: null,
        tajmer: null, k: null, radi: false, radiStatusa: false, pracenjeZaustavljeno: false, li: el("li", "intake") };
      p.li.dataset.posao = id;
      poslovi.push(p);
      if(P==="nd")root.document.dispatchEvent(new CustomEvent("vindex:intake-input-changed"));
      $("pd-poslovi").append(p.li);
      prikazi(p, null);
      prati(p);
    }

    /* Sledeće čitanje se zakazuje samo ako staje u rok praćenja — i posle greške i posle 429. Ručna radnja (ispravka,
     * pregled, prikačivanje) i dalje pokreće jedno sveže čitanje i kad je rok prošao. */
    function zakazi(p, ms, napomena) {
      if (Date.now() + ms - p.od > NAJDUZE_MS) {
        p.pracenjeZaustavljeno = true;
        prikazi(p, (napomena ? napomena + " " : "") + "Praćenje je zaustavljeno posle 5 minuta. Obrada se nastavlja na serveru; možete ručno proveriti stanje. Ponovno slanje istih bajtova bi započelo novi prijem.");
        return;
      }
      if (napomena) prikazi(p, napomena);
      p.tajmer = setTimeout(function () { prati(p); }, ms);
    }

    async function prati(p, rucno) {
      if (rucno && p.radiStatusa) return;
      zaustaviPracenje(p);
      if (!zivi(p)) return;
      p.radiStatusa = true;
      var k = p.k = new AbortController(), istekao = false;
      var rok = setTimeout(function () { istekao = true; k.abort(); }, ZAHTEV_MS);
      var r = await api.get("/api/smart-intake/jobs/" + encodeURIComponent(p.id), { token: sesija.token(), signal: k.signal,
        oblik: function (x) { return x.job && typeof x.job.status === "string" && Array.isArray(x.entiteti); } });
      clearTimeout(rok);
      if (!zivi(p) || p.k !== k) return;                       // novo čitanje ili gašenje praćenja je preuzelo posao
      p.k = null; p.radiStatusa = false;
      if (!r.ok) {
        var g = r.greska || {};
        if (g.kod === "ABORTED" && !istekao) return;
        p.stanjePotvrdjeno = false;
        if (KONACNE_GRESKE[g.kod]) { ukloniNastavakPosla(p.id); p.podaci = null; p.ime = ""; p.pracenjeZaustavljeno = true; }
        if (KONACNE_GRESKE[g.kod]) { p.greske = 0; prikazi(p, KONACNE_GRESKE[g.kod]); return; }
        p.greske = (p.greske || 0) + 1;
        zakazi(p, cekanjePosleGreske(g, p.greske), g.kod === "RATE_LIMITED"
          ? "Server je privremeno ograničio broj zahteva; stanje posla se ponovo proverava malo kasnije. Ovo ne znači da obrada nije uspela."
          : "Stanje posla nije učitano zbog greške. Ovo ne znači da obrada nije uspela.");
        return;
      }
      p.greske = 0; p.stanjePotvrdjeno = true;
      p.podaci = r.podaci;
      if (p.obnovljen) {
        var nazivSaServera = tekst(p.podaci.job.original_filename);
        if (nazivSaServera) p.ime = nazivSaServera;
        p.obnovljen = false;
      }
      if (p.otvara) usvojiIliOslobodi(p);
      else if (p.usvojen && prikacivanje(p.podaci.job) !== "U_TOKU") {
        p.usvojen = false;
        var mu = PORUKE_USVOJENOG[prikacivanje(p.podaci.job)];
        if (mu) javi(p, mu[0], mu[1]);
      }
      var st = tekst(p.podaci.job.status), signalPrikacivanja = prikacivanje(p.podaci.job);
      if (signalPrikacivanja === "PRIKACENO" && ispravanId(p.podaci.job.predmet_id)) ukloniNastavakPosla(p.id);
      if (ZAVRSNA[st] && signalPrikacivanja !== "U_TOKU") {
        p.pracenjeZaustavljeno = signalPrikacivanja === "NEPOZNATO"
          || (signalPrikacivanja === "PRIKACENO" && !ispravanId(p.podaci.job.predmet_id));
        prikazi(p, null); return;
      }
      prikazi(p, null);
      zakazi(p, RAZMAK_MS, null);
    }

    function dodajRucnuProveru(akcije, p, j) {
      var pr = j ? prikacivanje(j) : "";
      if (p.stanjePotvrdjeno === false || p.pracenjeZaustavljeno || pr === "NEPOZNATO" || (pr === "PRIKACENO" && !ispravanId(j.predmet_id))) {
        akcije.append(dugme("Proveri stanje obrade", "text-btn", function (b) {
          if (!p.radiStatusa && zivi(p)) { b.disabled = true; prati(p, true); }
        }));
        akcije.lastChild.dataset.samoCitanje = "1";
        akcije.lastChild.disabled = !!p.radiStatusa;
      }
    }
    function prikazi(p, napomena) {
      var li = p.li, x = p.podaci;
      li.replaceChildren();
      var glava = el("div", "intake__head");
      glava.append(el("span", "intake__name", p.ime || "Dokument"));
      var st = x ? tekst(x.job.status) : "";
      var oznaka = !x ? "Učitavanje stanja…" : (st === "received" && Number(x.job.attempts) > 0 ? "Ponovni pokušaj zakazan" : (STANJA[st] || st || "Nepoznato stanje"));
      if (p.stanjePotvrdjeno === false) oznaka = "Aktuelno stanje nije potvrđeno";
      var stanje = el("span", "intake__state", oznaka);
      stanje.dataset.stanje = p.stanjePotvrdjeno === false ? "nepoznato" : (st || "ucitavanje");
      glava.append(stanje);
      li.append(glava);
      if (p.vecPoslat) li.append(el("p", "field__help", "Ovaj prijem je već bio prihvaćen — prikazuje se postojeći posao, bez duplikata."));
      if (napomena) { var n = el("p", "notice", napomena); n.dataset.stanje = "nepoznato"; li.append(n); }
      var akcije = el("div", "form__actions");
      if (!x) {
        dodajRucnuProveru(akcije, p, null);
        if (akcije.childNodes.length) li.append(akcije);
        return;
      }
      var j = x.job;
      akcije.append(dugme("Preuzmi original", "text-btn", function (b) { preuzmiOriginal(p, b); }));
      akcije.lastChild.dataset.samoCitanje = "1";
      if (st === "failed") { var f = el("p", "notice", "Obrada nije uspela posle više pokušaja. Dokument nije prikačen; otpremite ga ponovo ili ga dodajte drugim putem."); f.dataset.stanje = "greska"; li.append(f); }
      var dok = x.dokument, provera = x.potrebna_provera;
      /* OCR001: svi razlozi pregleda; `ocr_failed` SA opisom znači da deo dokumenta nije pročitan (ostatak jeste),
       * bez opisa — da tekst uopšte nije pročitan. */
      var provere = Array.isArray(x.potrebne_provere) && x.potrebne_provere.length ? x.potrebne_provere : (provera ? [provera] : []);
      var nistaProcitano = false;
      provere.forEach(function (q) {
        var raz = tekst(q && q.razlog), polja = Array.isArray(q && q.polja) ? q.polja.map(tekst).filter(Boolean) : [];
        var t = raz === "ocr_failed" && polja.length ? "Deo dokumenta nije pouzdano pročitan — " + polja.join("; ") + ". Proverite original pre oslanjanja na izvučene podatke." : RAZLOZI[raz];
        if (raz === "ocr_failed" && !polja.length) nistaProcitano = true;
        if (t) { var pr = el("p", "notice", t); pr.dataset.stanje = "nepoznato"; li.append(pr); }
      });
      if (dok && !nistaProcitano) {
        var meta = [nazivVrste(dok.tip) + " (pouzdanost " + procenat(dok.tip_pouzdanost) + ")"];
        if (dok.ocr_koriscen === true) meta.push("tekst pročitan OCR-om");
        li.append(el("p", "intake__meta", meta.join(" · ")));
      }
      // S08: only persisted evidence of this exact source, never guessed pages.
      var poreklo = dok && dok.poreklo;
      if (poreklo && poreklo.version === 1 && poreklo.source_id === p.id
          && /^[a-f0-9]{64}$/.test(tekst(poreklo.original_sha256))) {
        var brojevi = Array.isArray(poreklo.pages) ? poreklo.pages.map(function (q) { return q.number; }) : [];
        var opisPorekla = poreklo.unit === "page" && brojevi.length
          ? "Izvorne PDF strane: " + brojevi.join(", ")
          : (poreklo.unit === "image" ? "Izvor: originalna slika" : "Izvor: dokument bez fizičke numeracije strana");
        var izvor = el("p", "intake__meta", opisPorekla + " · Otisak originala: " + poreklo.original_sha256.slice(0, 12));
        var jezikOcr = { eng: "engleski", "srp_latn+eng": "srpska latinica i engleski", "srp+eng": "srpska ćirilica i engleski" }[poreklo.ocr_language];
        if (poreklo.ocr_used && jezikOcr) izvor.append(document.createTextNode(" · Jezik OCR čitanja: " + jezikOcr));
        izvor.style.whiteSpace = "normal"; izvor.style.overflowWrap = "anywhere";
        izvor.dataset.poreklo = "s08";
        li.append(izvor);
      }
      var pregled = dok && dok.pregled_izvora;
      if (pregled && pregled.version === 1 && pregled.source_id === p.id) {
        var pregledBlok = el("section", "intake__source-review");
        var vrstaPredloga = {court_summons: "Sudski poziv — predlog za pregled", ambiguous: "Protivrečni signali vrste dokumenta — potreban pregled", lawsuit: "Tužba — predlog za pregled"}[pregled.document_kind];
        if (vrstaPredloga) pregledBlok.append(el("h3", null, vrstaPredloga));
        if (pregled.availability === "NOT_PREPARED") pregledBlok.append(el("p", "notice", "Datumi nisu pročitani za ovaj prijem. Proverite original; ovaj pregled ne potvrđuje da nema ročišta ili rokova."));
        if (pregled.truncated) pregledBlok.append(el("p", "notice", "Pregled nije potpun. Proverite ceo original; prikazani predlozi nisu sve obaveze."));
        (Array.isArray(pregled.hearing_proposals) ? pregled.hearing_proposals : []).forEach(function (h) {
          pregledBlok.append(el("p", null, "Predlog ročišta: " + tekst(h.date) + " · " + (tekst(h.time) || "vreme nije navedeno") + " · " + (h.room ? "prostorija " + tekst(h.room) : "prostorija nije navedena") + ". Nije zakazano ovim pregledom."));
          pregledBlok.append(el("blockquote", null, (h.quote_transliterated ? "Preslovljen izvod: " : "Izvod: ") + tekst(h.source_quote)));
        });
        (Array.isArray(pregled.relative_deadlines) ? pregled.relative_deadlines : []).forEach(function (r) {
          pregledBlok.append(el("p", "notice", "Relativni rok: " + tekst(r.text) + (r.trigger_text ? " " + tekst(r.trigger_text) : " · okidač nije utvrđen") + ". Datum dostave nije potvrđen u ovom prijemu. Kalendarski datum nije izračunat; potrebna je advokatska odluka."));
          pregledBlok.append(el("blockquote", null, (r.quote_transliterated ? "Preslovljen izvod: " : "Izvod: ") + tekst(r.source_quote)));
        });
        li.append(pregledBlok);
      } else if (dok && (st === "completed" || st === "awaiting_review")) {
        li.append(el("p", "field__help", "Pregled ročišta i relativnih rokova nije pripremljen u ovom prijemu. Proverite original."));
      }
      /* QA-02: advokat bira vrstu JEDNOG dokumenta (svaki deo segmentiranog fajla posebno), pre prikačivanja.
       * Šalje se i vrsta koju je video (`prethodna`): novija ispravka iz drugog prozora se ne gazi (409). */
      var vrste = Array.isArray(x.dozvoljene_vrste) ? x.dozvoljene_vrste.map(tekst).filter(Boolean) : [];
      var delovi = (Array.isArray(x.dokumenti) && x.dokumenti.length ? x.dokumenti : (dok ? [dok] : []))
        .filter(function (q) { return q && ispravanId(q.document_id); });
      if (vrste.length && delovi.length && !nistaProcitano && !j.predmet_id && (st === "awaiting_review" || st === "completed")
          && prikacivanje(j) !== "U_TOKU") {
        var blok = el("div", "intake__vrste");
        delovi.forEach(function (q, i) {
          var red = el("p", "intake__fix");
          var sel = el("select", "field__input intake__vrsta");
          var naziv = "Vrsta dokumenta" + (delovi.length > 1 ? " — deo " + (i + 1) : "");
          sel.setAttribute("aria-label", naziv);
          sel.dataset.dokument = tekst(q.document_id);
          vrste.forEach(function (v) { var op = el("option", null, nazivVrste(v)); op.value = v; sel.append(op); });
          if (vrste.indexOf(tekst(q.tip)) >= 0) sel.value = tekst(q.tip);
          var b = el("button", "text-btn text-btn--line", "Sačuvaj vrstu"); b.type = "button";
          b.addEventListener("click", function () { sacuvajVrstu(p, q, sel, b); });
          red.append(el("span", null, naziv + ": "), sel, b);
          if (q.tip_odredio_advokat === true) red.append(el("span", "intake__flag", " · odredio advokat"));
          blok.append(red);
        });
        li.append(blok);
      }
      var ents = (x.entiteti || []).filter(function (e) { return e && ispravanId(e.entity_id); });
      if (ents.length) {
        var dl = el("dl", "facts facts--doc");
        ents.forEach(function (e) {
          var v = e.value === null || e.value === undefined ? "" : tekst(e.value);
          var treba = e.needs_review === true || !v;
          var dt = el("dt", null, nazivPolja(e.entity_type));
          var dd = el("dd", "intake__value");
          dd.dataset.polje = tekst(e.entity_type);
          dd.append(el("span", null, v || "nije pronađeno"));
          var lokacija = e.izvorna_lokacija;
          var strane = poreklo && poreklo.version === 1 && poreklo.source_id === p.id && poreklo.unit === "page"
            && /^[a-f0-9]{64}$/.test(tekst(poreklo.original_sha256)) && Array.isArray(poreklo.pages)
            && lokacija && ["FOUND", "AMBIGUOUS"].indexOf(lokacija.status) >= 0 && Array.isArray(lokacija.pages) ? lokacija.pages.filter(function (n) {
              return Number.isInteger(n) && n > 0 && poreklo.pages.some(function (q) { return q.number === n; });
            }) : [];
          if (strane.length) {
            dd.append(el("span", "intake__conf", " · izvorne strane " + strane.join(", ")
              + (lokacija.status === "AMBIGUOUS" ? " (više podudaranja; proverite original)" : "")));
            strane.forEach(function (n) {
              dd.append(dugme("Prikaži stranu " + n + " originala", "text-btn", function (b) { preuzmiOriginal(p, b, n, poreklo.original_sha256); }));
            });
          } else if (lokacija && lokacija.status === "LAWYER_CORRECTED") {
            dd.append(el("span", "intake__flag", " · ručna ispravka; lokacija nove vrednosti nije potvrđena"));
          } else {
            dd.append(el("span", "intake__flag", " · tačna lokacija nije potvrđena; proverite original"));
          }

          dd.append(el("span", "intake__conf", v ? " · pouzdanost " + procenat(e.confidence) : ""));
          if (e.corrected) dd.append(el("span", "intake__flag", e.review_state === "CONFIRMED" ? " · potvrđeno" : " · ispravljeno / potvrđeno"));
          else dd.append(el("span", "intake__flag", (treba ? " · proverite" : "") + " · predlog, nije potvrđeno"));
          // Model confidence is not a human decision. High-confidence critical
          // values remain correctable, also after attaching the original.
          if (st === "awaiting_review" || st === "completed") {
            var u = el("input", "field__input intake__input"); u.type = "text"; u.maxLength = 300; u.value = v;
            u.setAttribute("aria-label", "Ispravka: " + nazivPolja(e.entity_type));
            var b = el("button", "text-btn text-btn--line", "Ispravi / potvrdi polje"); b.type = "button";
            b.addEventListener("click", function () { ispravi(p, e, u, b); });
            var red = el("span", "intake__fix"); red.append(u, b); dd.append(red);
          }
          dl.append(dt, dd);
        });
        li.append(dl);
      }
      // A selected destination is not proof that review or attachment finished.
      // The server still authorizes the review and the separate finalization.
      if (st === "awaiting_review") {
        akcije.append(dugme("Potvrđujem pregled", "text-btn text-btn--primary", function (b) { odluci(p, "resolve", b); }));
        akcije.append(dugme("Odbij dokument", "text-btn", function (b) { odluci(p, "reject", b); }));
        li.append(el("p", "field__help", "Potvrdom kažete da ste pregledali označene podatke. Tek posle toga dokument može da se prikači predmetu."));
      }
      /* OCR001: „prikačeno“ se čita iz izvedenog stanja servera (`job.prikacivanje`), ne iz `predmet_id`: predmet se
       * beleži pre dokumenata i ostaje posle neuspelog ili prekinutog prikačivanja. */
      var pr = prikacivanje(j);
      if (st === "completed" && pr === "NIJE_PRIKACENO") akcije.append(dugme(trenutni.id ? "Prikači ovom predmetu" : "Otvori predmet iz ovog dokumenta",
        "text-btn text-btn--primary", function (b) { prikaci(p, b); }));
      if (pr === "U_TOKU") { var ut = el("p", "notice", "Prikačivanje je u toku ili je upravo prekinuto. Dokument još nije potvrđen u predmetu; stanje se ponovo proverava."); ut.dataset.stanje = "nepoznato"; li.append(ut); }
      else if (pr === "NEPOZNATO" || (pr === "PRIKACENO" && !ispravanId(j.predmet_id))) {
        var npr = el("p", "notice", "Stanje prikačivanja nije potvrđeno. Podatak o predmetu sam po sebi nije potvrda.");
        npr.dataset.stanje = "nepoznato"; li.append(npr);
      }
      else if (pr === "NEPOTPUNO" && p.bezTeksta) {
        /* N1: server ne prikačuje dokument iz kog nije izdvojen tekst (`prazan_tekst`) — ponavljanje ne može da uspe. */
        var bt = el("p", "notice", PORUKA_BEZ_TEKSTA); bt.dataset.stanje = "greska"; li.append(bt);
      } else if (pr === "NEPOTPUNO" && (!trenutni.id || j.predmet_id === trenutni.id)) {
        var np = el("p", "notice", "Prikačivanje nije završeno: dokument nije potvrđen u predmetu. Ponovite prikačivanje — deo koji je već sačuvan neće biti dupliran.");
        np.dataset.stanje = "greska"; li.append(np);
        if (st === "completed") akcije.append(dugme("Ponovi prikačivanje", "text-btn text-btn--primary", function (b) { prikaci(p, b); }));
      } else if (pr === "NEPOTPUNO") { var nd = el("p", "notice", "Prikačivanje ovog dokumenta drugom vašem predmetu nije završeno. Nastavite ga iz tog predmeta."); nd.dataset.stanje = "greska"; li.append(nd); }
      else if (pr === "PRIKACENO" && ispravanId(j.predmet_id) && j.predmet_id === trenutni.id) li.append(el("p", "intake__done", "Prikačeno ovom predmetu."));
      else if (pr === "PRIKACENO" && ispravanId(j.predmet_id)) li.append(el("p", "notice", "Ovaj dokument je već prikačen drugom vašem predmetu (" + tekst(j.predmet_id) + ")."));
      if (ocrPolicyAvailable && pr === "PRIKACENO" && ispravanId(j.predmet_id)) {
        var pregledPolja = el("section", "intake__field-review");
        pregledPolja.append(dugme("Pregledaj upis potvrđenih polja", "text-btn", function (b) { pregledajPolja(p, pregledPolja, b); }));
        li.append(pregledPolja);
      }
      dodajRucnuProveru(akcije, p, j);
      if (akcije.childNodes.length) li.append(akcije);
      var por = el("p", "notice intake__msg"); por.hidden = true; por.setAttribute("role", "status"); li.append(por);
      p.poruka = por;
      if (p.stanjePotvrdjeno === false) ograniciNepotvrdjenPrikaz(p);
      if (p.zadnja) { por.hidden = false; por.dataset.stanje = p.zadnja[0]; por.textContent = p.zadnja[1]; }   // preživljava ponovno čitanje
    }
    function dugme(t, cls, fn) { var b = el("button", cls, t); b.type = "button"; b.addEventListener("click", function () { fn(b); }); return b; }
    function javi(p, st, t) { p.zadnja = st === "ucitavanje" ? null : [st, t]; if (!p.poruka) return; p.poruka.hidden = false; p.poruka.dataset.stanje = st; p.poruka.textContent = t; }

    async function pregledajPolja(p, blok, b) {
      if (p.radi || !zivi(p)) return;
      var moja = gen;
      zakljucaj(p, b, true);
      var r = await api.get("/api/smart-intake/jobs/" + encodeURIComponent(p.id) + "/fields", {
        token: sesija.token(), oblik: function (x) { return x.ok === true && x.current && Array.isArray(x.reviewed); }
      });
      if (moja !== gen || !zivi(p)) return;
      zakljucaj(p, b, false);
      if (!r.ok) { neuspeh(p, r.greska || {}, "Pregled polja nije dostupan. Nijedno polje nije promenjeno."); return; }
      var x = r.podaci, izbori = [], zamene = [];
      var nazivi = {broj_predmeta: "Broj predmeta", tuzilac: "Tužilac", tuzeni: "Tuženi", sud_naziv: "Sud / organ", vrednost_spora: "Vrednost spora"};
      blok.replaceChildren(el("h3", null, "Potvrđena polja → predmet"));
      blok.append(el("p", "field__help", "Prikačivanje originala ne upisuje ova polja. Izaberite pregledane vrednosti; zamena postojećeg podatka zahteva posebnu potvrdu."));
      x.reviewed.forEach(function (e) {
        var red = el("p"), cb = el("input"); cb.type = "checkbox";
        var naziv = nazivi[e.field] || "Podatak";
        cb.setAttribute("aria-label", "Upiši " + naziv);
        var label = el("label"); label.append(cb, document.createTextNode(" " + naziv + ": " + tekst(e.raw)));
        red.append(label, el("span", null, " · u predmetu: " + (x.current[e.field] || "nije uneto")));
        izbori.push({input: cb, entity: {id: e.id, raw: e.raw}});
        if (x.current[e.field]) {
          var zam = el("input"); zam.type = "checkbox";
          var zl = el("label"); zl.append(zam, document.createTextNode(" Dozvoljavam zamenu: " + naziv));
          red.append(zl); zamene.push({input: zam, field: e.field});
        }
        blok.append(red);
      });
      if (!izbori.length) { blok.append(el("p", "notice", "Nema pojedinačno potvrđenih polja. Pregledajte i potvrdite polje iznad.")); return; }
      blok.append(dugme("Sačuvaj izabrana polja u predmet", "text-btn text-btn--primary", async function (sb) {
        if (p.radi || !zivi(p)) return;
        var selected = izbori.filter(function (v) { return v.input.checked; }).map(function (v) { return v.entity; });
        if (!selected.length) { javi(p, "greska", "Izaberite najmanje jedno pregledano polje."); return; }
        zakljucaj(p, sb, true);
        var rr = await api.send("/api/smart-intake/jobs/" + encodeURIComponent(p.id) + "/fields", {
          telo: {expected: Object.assign({_source_hash: x.source_hash}, x.current), confirmed: selected, replace: zamene.filter(function (v) { return v.input.checked; }).map(function (v) { return v.field; })},
          token: sesija.token(), oblik: function (v) { return v.ok === true; }
        });
        if (moja !== gen || !zivi(p)) return;
        zakljucaj(p, sb, false);
        if (!rr.ok) { neuspeh(p, rr.greska || {}, "Upis nije potvrđen. Osvežite pregled polja pre ponavljanja."); return; }
        if (rr.podaci.conflict) { javi(p, "greska", "Postojeći podatak se razlikuje. Pregledajte i izričito dozvolite zamenu; ništa nije promenjeno."); return; }
        javi(p, "uspeh", rr.podaci.replayed ? "Ova potvrda je ranije zabeležena. Proverite aktuelna polja u predmetu." : "Potvrđena polja su sačuvana. Ponovo otvorite predmet da proverite vrednosti.");
      }));
    }
    function ograniciNepotvrdjenPrikaz(p) {
      p.li.querySelectorAll("button, input, select").forEach(function (x) {
        if (x.dataset.samoCitanje !== "1") x.disabled = true;
      });
    }
    function zakljucaj(p, b, da) {
      p.radi = da; p.li.querySelectorAll("button").forEach(function (x) { x.disabled = da; });
      if (!da && p.stanjePotvrdjeno === false) ograniciNepotvrdjenPrikaz(p);
    }

    function neuspeh(p, g, nista) {
      if (g.ishodNepoznat) { javi(p, "nepoznato", "Ishod nije poznat. Stanje posla se ponovo učitava — proverite ga pre ponovnog pokušaja."); prati(p); return; }
      javi(p, "greska", ({ NOT_FOUND: "Posao nije dostupan. ", CONFLICT: "Posao trenutno nije u stanju za ovu radnju. ", RATE_LIMITED: "Previše zahteva. ",
        AUTH_REQUIRED: "Prijava više nije važeća. ", PROTECTION_UNAVAILABLE: "Zaštita od dvostrukog upisa nije dostupna. " }[g.kod] || "Server je odbio zahtev. ") + nista);
    }

    async function preuzmiOriginal(p, b, strana, expectedHash) {
      if (p.radi || !zivi(p)) return;
      var moja = gen;
      if (strana) {
        var prethodni = p.li.querySelector("img[data-original-page]"); if (prethodni) prethodni.remove();
        if (p.previewUrl) {
          root.URL.revokeObjectURL(p.previewUrl);
          originalUrls = originalUrls.filter(function (x) { return x.url !== p.previewUrl; });
          p.previewUrl = null;
        }
      }
      zakljucaj(p, b, true); javi(p, "ucitavanje", "Preuzimanje originala…");
      var r = await api.preuzmi("/api/smart-intake/jobs/" + encodeURIComponent(p.id) + "/original" + (strana ? "/pages/" + strana : ""), {
        metod: "GET", token: sesija.token(), tip: strana ? "image/png" : "application/octet-stream"
      });
      if (moja !== gen || !zivi(p)) return;
      if (!strana) zakljucaj(p, b, false);
      if (!r.ok) {
        zakljucaj(p, b, false);
        javi(p, "greska", r.greska && r.greska.kod === "AUTH_REQUIRED"
          ? "Prijava nije važeća. Original nije preuzet."
          : "Original nije dostupan za ovaj prijem. Status obrade i pregled nisu promenjeni.");
        return;
      }
      try {
        if (strana) {
          var raw = await r.blob.arrayBuffer();
          var sha = Array.from(new Uint8Array(await root.crypto.subtle.digest("SHA-256", raw))).map(function (x) { return x.toString(16).padStart(2, "0"); }).join("");
          if (moja !== gen || !zivi(p)) return;
          if (sha !== r.previewSha256 || r.originalSha256 !== expectedHash || r.originalPage !== String(strana)) {
            javi(p, "greska", "Strana nije prikazana: veza sa tačnim originalom nije potvrđena. Ponovo učitajte izvor."); return;
          }
          var pdfUrl = root.URL.createObjectURL(r.blob);
          p.previewUrl = pdfUrl;
          originalUrls.push({url: pdfUrl, tajmer: 0});
          var okvir = el("img"); okvir.alt = "Original — strana " + strana;
          okvir.dataset.originalPage = String(strana); okvir.src = pdfUrl; okvir.referrerPolicy = "no-referrer";
          okvir.style.width = "100%"; okvir.style.height = "auto";
          await okvir.decode();
          if (moja !== gen || !zivi(p)) { root.URL.revokeObjectURL(pdfUrl); return; }
          p.li.append(okvir);
          javi(p, "uspeh", "Original, strana " + strana + ". Polje nije posebno označeno unutar strane. Otvaranje nije potvrda polja.");
          return;
        }
        var url = root.URL.createObjectURL(r.blob), a = d.createElement("a");
        var unos = { url: url, tajmer: 0 };
        originalUrls.push(unos);
        a.href = url; a.download = r.ime || p.ime || "original"; a.rel = "noopener";
        d.body.append(a); a.click(); a.remove();
        unos.tajmer = setTimeout(function () {
          try { root.URL.revokeObjectURL(url); } catch (_) {}
          originalUrls = originalUrls.filter(function (x) { return x !== unos; });
        }, 10000);
        javi(p, "uspeh", "Preuzimanje originala je pokrenuto. Ovo ne beleži potvrdu pregleda.");
      } catch (_) {
        javi(p, "greska", strana ? "Strana nije prikazana. Preuzmite original za pregled." : "Original je preuzet sa servera, ali pregledač nije pokrenuo preuzimanje.");
      } finally {
        if (strana && moja === gen && zivi(p)) zakljucaj(p, b, false);
      }
    }

    async function ispravi(p, e, ulaz, b) {
      if (p.radi || !zivi(p)) return;
      var v = ulaz.value.trim();
      if (!v) { javi(p, "greska", "Unesite ispravnu vrednost."); ulaz.focus(); return; }
      var moja = gen;
      zakljucaj(p, b, true); javi(p, "ucitavanje", "Čuvanje ispravke…");
      var r = await api.send("/api/smart-intake/entities/" + encodeURIComponent(e.entity_id) + "/correct", { telo: { corrected_value: v.slice(0, 300) }, token: sesija.token(),
        oblik: function (x) { return typeof x.corrected_value === "string"; } });
      if (moja !== gen || !zivi(p)) return;
      zakljucaj(p, b, false);
      if (r.ok) { javi(p, "uspeh", "Ispravka je sačuvana: " + nazivPolja(e.entity_type) + "."); prati(p); return; }
      neuspeh(p, r.greska || {}, "Ispravka nije sačuvana.");
    }

    async function sacuvajVrstu(p, q, sel, b) {
      if (p.radi || !zivi(p)) return;
      var vrsta = tekst(sel.value), prethodna = tekst(q.tip);
      if (!vrsta || vrsta === prethodna) { javi(p, "greska", "Izaberite drugu vrstu dokumenta."); sel.focus(); return; }
      var moja = gen;
      zakljucaj(p, b, true); javi(p, "ucitavanje", "Čuvanje vrste dokumenta…");
      var r = await api.send("/api/smart-intake/documents/" + encodeURIComponent(tekst(q.document_id)) + "/vrsta", {
        telo: { vrsta: vrsta, prethodna: prethodna }, token: sesija.token(),
        oblik: function (x) { return x.ok === true && typeof x.vrsta === "string"; } });
      if (moja !== gen || !zivi(p)) return;
      zakljucaj(p, b, false);
      if (r.ok) { javi(p, "uspeh", "Vrsta dokumenta je sačuvana: " + nazivVrste(vrsta) + "."); prati(p); return; }
      var g = r.greska || {};
      if (g.kod === "CONFLICT") { javi(p, "greska", "Vrsta nije promenjena: u međuvremenu je promenjena ili je prikačivanje u toku. Stanje je ponovo učitano — proverite vrstu."); prati(p); return; }
      neuspeh(p, g, "Vrsta nije promenjena.");
    }

    async function odluci(p, radnja, b) {
      if (p.radi || !zivi(p)) return;
      var moja = gen;
      zakljucaj(p, b, true); javi(p, "ucitavanje", radnja === "resolve" ? "Beleženje pregleda…" : "Odbijanje…");
      var r = await api.send("/api/smart-intake/jobs/" + encodeURIComponent(p.id) + "/review/" + radnja, { telo: {}, token: sesija.token(),
        oblik: function (x) { return x.ok === true; } });
      if (moja !== gen || !zivi(p)) return;
      zakljucaj(p, b, false);
      if (r.ok) { javi(p, "uspeh", radnja === "resolve" ? "Pregled je zabeležen." : "Dokument je odbijen i neće biti prikačen."); prati(p); return; }
      neuspeh(p, r.greska || {}, "Ništa nije promenjeno.");
    }

    async function prikaci(p, b) {
      if (p.radi || !zivi(p)) return;
      var moja = gen, pid = trenutni.id;
      if(!pid && o.taksonomija && o.taksonomija.greska()) { javi(p,"greska",o.taksonomija.greska()); return; }
      /* N1: dok jedan dokument otvara predmet (ili je ishod tog otvaranja nepoznat), drugi ne sme da otvori još jedan. */
      if (!pid && trenutni.otvara && trenutni.otvara !== p.id) {
        javi(p, "nepoznato", "Predmet se upravo otvara iz drugog dokumenta ove sesije. Ovaj dokument prikačite kad taj predmet bude potvrđen.");
        return;
      }
      var telo = { predmet_id: pid };
      if (!pid) {
        var strana = $("pd-klijent-strana") ? tekst($("pd-klijent-strana").value) : "";
        telo = strana === "plaintiff" || strana === "defendant" ? { klijent_strana: strana } : {};
        if(o.taksonomija)Object.assign(telo,o.taksonomija.vrednosti());
        trenutni.otvara = p.id;                                 // vlasnik otvaranja: samo ovaj posao sme da ga ponovi
      }
      zakljucaj(p, b, true); javi(p, "ucitavanje", pid ? "Prikačivanje dokumenta predmetu…" : "Otvaranje predmeta iz dokumenta…");
      if(ocrPolicyAvailable)telo.reviewed_fields_only = true;
      p.od = Date.now();                                        // praćenje stanja posle prikačivanja ima svoj rok
      /* OCR001: `ok` je true SAMO za potvrđeno potpuno prikačivanje; false nosi `prikacivanje` (DELIMICNO/NIJE_PRIKACENO). */
      if (!pid) p.otvara = true;                                // dok ishod nije poznat, ovaj posao možda otvara predmet
      var r = await api.send("/api/smart-intake/jobs/" + encodeURIComponent(p.id) + "/finalize", { telo: telo, token: sesija.token(),
        oblik: function (x) { return typeof x.ok === "boolean"; } });
      /* N1: ako ishod nije poznat (veza prekinuta, odgovor nečitljiv), predmet je možda otvoren. Drugi dokumenti tada
       * NE smeju da otvore još jedan predmet: zaključavanje ostaje dok ponovno čitanje posla ne kaže ishod. */
      var nepoznat = !r.ok ? !!(r.greska && r.greska.ishodNepoznat) : !r.podaci;
      if (!pid && moja === gen && trenutni && !nepoznat) { trenutni.otvara = false; p.otvara = false; }
      if (moja !== gen || !zivi(p) || trenutni.id !== pid) return;
      zakljucaj(p, b, false);
      if (!pid && r.ok && r.podaci && ispravanId(r.podaci.predmet_id)) { otvoren(p, r.podaci); return; }
      if (r.ok && r.podaci && r.podaci.ok !== true) {
        var n = r.podaci, dup = Array.isArray(n.dokumenti) && n.dokumenti.some(function (q) { return q && q.razlog === "duplikat_u_drugom_predmetu"; });
        p.bezTeksta = bezTeksta(n);
        var deloviBezTeksta = Array.isArray(n.dokumenti) && n.dokumenti.some(function (q) { return q && q.razlog === "prazan_tekst"; });
        javi(p, "greska", n.predmet_id && n.predmet_id !== pid ? "Ovaj dokument se prikačuje drugom vašem predmetu i to prikačivanje nije završeno; ovde nije prikačen."
          : p.bezTeksta ? PORUKA_BEZ_TEKSTA
          : n.prikacivanje === "DELIMICNO" ? "Prikačivanje nije završeno: prikačeno je " + n.dokumenata_povezano + " od " + n.dokumenata_ukupno
            + " delova dokumenta. " + (deloviBezTeksta ? "Delovi iz kojih nije izdvojen tekst neće biti prikačeni ni ponovnim pokušajem; ostale ponovite — već prikačeni delovi neće biti duplirani."
              : "Ponovite prikačivanje za ostatak — već prikačeni delovi neće biti duplirani.")
          : dup ? "Dokument NIJE prikačen: isti sadržaj već postoji u drugom vašem predmetu."
          : "Dokument NIJE prikačen. Ponovite prikačivanje — ništa neće biti duplirano.");
        prati(p);
        osvezi();
        return;
      }
      if (r.ok && r.podaci) {
        var x = r.podaci, delovi = [];
        if (x.predmet_id && x.predmet_id !== pid) delovi.push("Ovaj dokument je već bio prikačen drugom vašem predmetu; ovde nije ponovo prikačen.");
        else delovi.push("Dokument je prikačen predmetu. Podaci predmeta nisu menjani.");
        var preparation=x.preparation;
        if(preparation && preparation.preparation)delovi.push('Dozvoljena priprema je sačuvana; pitanje ili rezultat otvorite u prikazu Nacrt.');
        if(preparation && preparation.preparation_rule){
          var reason=preparation.preparation_rule.reason;
          delovi.push(reason==='MULTIPLE_INSTRUCTIONS_REQUIRE_CHOICE'?'Više uputstava odgovara ulazu. Razjasnite izbor u podešavanjima ili zadajte pojedinačni zadatak.':reason==='MATTER_REQUIRED'?'Predmet nije potvrđen. Najpre proverite odredište.':'Nema odgovarajućeg aktivnog uputstva. Postojeći pojedinačni zadatak ostaje dostupan.');
        }
        if (x.rok_dodat === true) delovi.push("Rok pronađen u dokumentu upisan je u hronologiju predmeta kao podatak iz dokumenta — proverite ga.");
        dodajPorukeRoka(x, delovi);
        javi(p, delovi[0].indexOf("Dokument je prikačen") === 0 ? "uspeh" : "nepoznato", delovi.join(" "));
        prati(p);
        osvezi();
        return;
      }
      if (r.ok) { javi(p, "nepoznato", "Prikačivanje je prihvaćeno, ali odgovor nije mogao da se pročita. Proverite dokumente predmeta."); prati(p); osvezi(); return; }
      /* OCR001: 409 = drugi pokušaj je u toku, prethodni je upravo prekinut, ili posao traži ručnu proveru. Ništa se ne
       * šalje ponovo samo od sebe; stanje se čita sa servera. */
      if (r.greska && r.greska.kod === "CONFLICT") { javi(p, "nepoznato", "Server sada ne prihvata prikačivanje (drugi pokušaj je u toku, prethodni je upravo prekinut ili dokument traži ručnu proveru). Dokument nije potvrđen u predmetu; stanje se ponovo proverava."); prati(p); return; }
      neuspeh(p, r.greska || {}, "Dokument nije prikačen.");
    }

    /* VCR001 T02: predmet je OTVOREN iz dokumenta — od sada se ostali dokumenti prikače njemu. Ishod se čita iz
     * odgovora servera; ništa se ne pretpostavlja (klijent, provera sukoba, rok). */
    /* N03: zašto rok iz dokumenta NIJE upisan — svaki razlog servera je posebna poruka; nepoznat razlog se prikazuje
     * doslovno, nikad se ne prećutkuje (izgledao bi kao dokument bez roka). */
    var RAZLOZI_ROKA = {
      niska_pouzdanost: "Rok iz dokumenta nije upisan jer njegova pouzdanost nije dovoljna.",
      bez_konkretnog_datuma: "Dokument pominje rok, ali bez konkretnog datuma — rok nije izračunat ni upisan. Utvrdite ga i unesite ručno.",
      upis_nije_uspeo: "Rok iz dokumenta NIJE upisan: upis nije uspeo. Unesite ga ručno u hronologiju predmeta.",
      vec_postoji: "Rok iz dokumenta već postoji u hronologiji predmeta; nije upisan ponovo."
    };
    function porukaPreskocenogRoka(razlog) {
      return Object.prototype.hasOwnProperty.call(RAZLOZI_ROKA, razlog) ? RAZLOZI_ROKA[razlog]
        : "Rok iz dokumenta nije upisan (razlog: " + tekst(razlog) + ").";
    }
    /* N03-FD1: razlog neupisa se kaže i kad je rok iz DRUGOG dela otpremanja upisan; različiti datumi u dokumentima
     * se ne razrešavaju — svaki je zaseban predlog, a advokat to mora da zna. Nema tvrdnje da je reč o istoj obavezi. */
    function dodajPorukeRoka(x, delovi) {
      if (x.rok_preskocen_razlog) delovi.push(porukaPreskocenogRoka(x.rok_preskocen_razlog));
      if (x.rokovi_razliciti_datumi === true) delovi.push("Delovi dokumenta navode različite datume roka. Nijedan nije izabran umesto drugog: svaki upisan datum je zaseban predlog koji čeka vašu potvrdu ili odbijanje. Sistem ne zna da li je reč o istoj obavezi — proverite ih u dokumentu.");
    }

    /* N1: ponovno čitanje posla posle nepoznatog ishoda otvaranja predmeta iz dokumenta. Server beleži predmet u posao
     * pre dokumenata, pa `job.predmet_id` znači: predmet JE otvoren — taj predmet se usvaja kao predmet ove sesije
     * (inače bi ga UI prikazao kao „drugi vaš predmet“, a sledeći dokument bi otvorio još jedan). Posao bez predmeta,
     * a u konačnom stanju, NE dokazuje da zahtev nije još u redu na serveru — zato se blokada NE skida: samo ovaj posao
     * sme da ponovi otvaranje (server ga atomski zauzima; zakasneli prvi zahtev tada ne otvara drugi predmet). */
    var PORUKE_USVOJENOG = {
      PRIKACENO: ["uspeh", "Veza je bila prekinuta, ali predmet JE otvoren iz ovog dokumenta i dokument je prikačen (provereno ponovnim čitanjem)."],
      U_TOKU: ["nepoznato", "Veza je bila prekinuta: predmet JE otvoren iz ovog dokumenta, a prikačivanje je u toku. Stanje se ponovo proverava."],
      NEPOTPUNO: ["greska", "Veza je bila prekinuta: predmet JE otvoren iz ovog dokumenta, ali dokument još nije potvrđen u njemu. Ponovite prikačivanje — ništa neće biti duplirano."]
    };
    function usvojiIliOslobodi(p) {
      var j = p.podaci.job, pid = tekst(j.predmet_id);
      if (!trenutni || trenutni.id || !trenutni.nov) { p.otvara = false; return; }
      if (ispravanId(pid)) {
        p.otvara = false; p.usvojen = true; trenutni.otvara = false; trenutni.id = pid;
        var m = PORUKE_USVOJENOG[prikacivanje(j)] || PORUKE_USVOJENOG.NEPOTPUNO;
        javi(p, m[0], m[1]);
        naOtvoren(pid, "");
        poslovi.forEach(function (q) { if (q !== p && q.podaci) prikazi(q, null); });
        return;
      }
      if (ZAVRSNA[tekst(j.status)] && prikacivanje(j) === "NIJE_PRIKACENO")
        javi(p, "nepoznato", "Prema ponovnom čitanju predmet još nije otvoren. Ponovite otvaranje OVIM dokumentom — ako je prethodni pokušaj ipak stigao do servera, drugi predmet neće biti otvoren.");
    }
    function bezTeksta(n) {
      return Array.isArray(n.dokumenti) && n.dokumenti.length > 0 && n.dokumenti.every(function (q) { return q && q.razlog === "prazan_tekst"; });
    }

    function otvoren(p, x) {
      trenutni.id = tekst(x.predmet_id);
      var delovi = ["Predmet „" + (tekst(x.naziv) || "bez naziva") + "“ je otvoren iz dokumenta."];
      if (x.klijent_dodat === true) delovi.push("Klijent iz dokumenta je povezan sa predmetom.");
      else if (x.klijent_nesiguran === true) delovi.push("Klijent NIJE povezan: u kartoteci postoji više klijenata sličnog imena. Povežite pravog u kartici Klijenti.");
      else delovi.push("Klijent nije povezan automatski. Povežite ga u kartici Klijenti.");
      if (x.coi_status === "COI_PENDING") delovi.push("Provera sukoba interesa iz dokumenta je zakazana u pozadini — to nije rezultat; pre prihvatanja zastupanja pokrenite proveru u kartici Klijenti.");
      else if (x.coi_status === "COI_FAILED") delovi.push("Provera sukoba interesa iz dokumenta NIJE zakazana. Pokrenite je ručno u kartici Klijenti.");
      if (x.rok_dodat === true) delovi.push("Rok pronađen u dokumentu upisan je u hronologiju kao podatak iz dokumenta — proverite ga.");
      dodajPorukeRoka(x, delovi);
      p.bezTeksta = x.ok !== true && bezTeksta(x);
      if (x.ok !== true) delovi.unshift(p.bezTeksta ? PORUKA_BEZ_TEKSTA
        : "Dokument NIJE prikačen u novi predmet. Ponovite prikačivanje — predmet i deo koji je već sačuvan neće biti duplirani.");
      javi(p, x.ok === true ? "uspeh" : "greska", delovi.join(" "));
      naOtvoren(trenutni.id, tekst(x.naziv));
      poslovi.forEach(function (q) { if (q !== p && q.podaci) prikazi(q, null); });
      prati(p);
    }

    async function ucitajOfficeRezultate() {
      if (P !== "pd" || !trenutni || trenutni.nov) return;
      var ctx = trenutni, g = gen, token = sesija.token();
      if (officeRequest) officeRequest.abort();
      var controller = officeRequest = new AbortController();
      var r = await api.get("/api/beni/office/sources", { token: token, signal: controller.signal,
        parametri: { matter_id: ctx.id } });
      if (g !== gen || trenutni !== ctx || sesija.stanje().korisnik !== ctx.korisnik || controller !== officeRequest) return;
      if (!r.ok && (r.status === 404 || r.greska && r.greska.kod === "ABORTED")) {
        if (officePanel) { officePanel.remove(); officePanel = null; } return;
      }
      if (!officePanel) {
        officePanel = el("section", "card"); officePanel.id = "pd-office-results";
        $("pd-poslovi").parentNode.insertBefore(officePanel, $("pd-poslovi"));
      }
      officePanel.replaceChildren(el("h3", null, "Sačuvani interni poslovi"));
      var refresh = el("button", "text-btn text-btn--line", "Osveži pregled"); refresh.type = "button";
      refresh.addEventListener("click", ucitajOfficeRezultate); officePanel.append(refresh);
      var data = r.podaci;
      if (!r.ok || !data || !Array.isArray(data.results) || data.scope !== "configured_synthetic_sources") {
        officePanel.append(el("p", "field__help", "Pregled trenutno nije dostupan. Sačuvani poslovi nisu promenjeni.")); return;
      }
      var observedIds = {};
      if (data.results.some(function (value) {
        if (!value || value.matter_id !== ctx.id || !ispravanId(value.source_id) || observedIds[value.source_id]) return true;
        observedIds[value.source_id] = true; return false;
      })) { officePanel.append(el("p", "field__help", "Pregled nije usaglašen sa predmetom. Podaci nisu prikazani.")); return; }
      officePanel.append(el("p", "field__help", "Prikaz odobrenih sintetičkih prijema. Spremno za pregled nije pravno odobreno."));
      var notices=el("a","text-btn","Obaveštenja za ovaj uređaj");notices.href="#/obavestenja/uredjaj/"+ctx.id;officePanel.append(notices);
      if (data.truncated) officePanel.append(el("p", "field__help", "Prikaz je ograničen na prvih 50 odobrenih referenci."));
      if (!data.results.length) officePanel.append(el("p", "field__help", "Nema sačuvanih poslova u ovom dozvoljenom prikazu."));
      var list = el("ul", "reviews"); officePanel.append(list);
      data.results.forEach(function (value) {
        if (!value || value.matter_id !== ctx.id || !ispravanId(value.source_id)) return;
        var item = el("li", "intake"); item.dataset.officeSource = value.source_id;
        var ready = value.ready_for_review === true && !!value.document;
        var status = ready ? "Spremno za interni pregled" : value.state === "failed" ? "Priprema je zaustavljena" : value.state === "received" ? "Prijem je sačuvan; obrada čeka dozvolu ili zakazani nastavak" : "Posao je preuzet; rezultat još nije potvrđen";
        item.append(el("h4", null, status), el("p", "field__help", "Referenca izvora: " + value.source_id.slice(0, 8)));
        var mailIssues = {waiting_event: "Čeka se odobrena poruka. Sadržaj priloga još nije preuzet.", reauth_required: "Potrebno je ponovo povezati nalog. Prijem je zaustavljen.", source_unavailable: "Dozvola ili izvor više nisu dostupni.", rate_limited: "Izvor privremeno ograničava pristup.", temporary: "Provera izvora privremeno nije uspela.", history_expired: "Potrebno je razjasniti prekid praćenja izvora.", input_invalid: "Prilog nije čitljiv ili ne odgovara odobrenom prijemu.", revision_conflict: "Izvor je promenjen. Potreban je pregled.", attempt_limit: "Automatske provere su zaustavljene posle ograničenog broja pokušaja.", revoked: "Dozvola za dalju obradu je opozvana."};
        if (mailIssues[value.mailbox_issue]) item.append(el("p", "field__help", mailIssues[value.mailbox_issue]));
        if (value.stop_reason === "OFFICE_PROVIDER_OUTCOME_UNKNOWN") item.append(el("p", null, "Ishod prethodne obrade nije poznat. Zahtev se neće automatski slati ponovo."));
        else if (value.state === "failed") item.append(el("p", null, "Potpun rezultat nije potvrđen. Potreban je pregled pre nastavka."));
        if (ready) {
          item.dataset.officeDocument = value.document.id;
          item.append(el("p", null, "Sačuvan rezultat: " + nazivVrste(value.document.document_type)));
          (value.entities || []).forEach(function (e) {
            var text = e.corrected_value != null ? e.corrected_value : e.value;
            if (text != null) item.append(el("p", null, nazivPolja(e.entity_type) + ": " + tekst(text)));
          });
          (value.reviews || []).forEach(function (review) {
            var reason = review.reason === "ocr_failed" ? "Tekst dobijen OCR-om zahteva proveru." : (RAZLOZI[review.reason] || "Potrebna je stručna provera.");
            item.append(el("p", "field__help", reason + (review.resolved ? " Pregled je evidentiran." : "")));
          });
        }
        if(value.reply){
          var reply=value.reply;
          if(reply.state==='DONE'&&ispravanId(reply.staging_id)){
            var draftLink=el('a','text-btn text-btn--line','Pregledaj sačuvani nacrt');
            draftLink.href='#/predmeti/'+encodeURIComponent(ctx.id)+'/nacrt/'+encodeURIComponent(reply.staging_id);item.append(draftLink);
            item.append(el('p','field__help','Nacrt je sačuvan za pregled. Nije odobren niti poslat.'));
          }else{
            var messages={REQUESTED:'Priprema nacrta je primljena.',IN_FLIGHT:'Ishod pripreme nacrta još nije potvrđen.',UNKNOWN:'Ishod pripreme nacrta nije poznat. Nema automatskog ponavljanja.',WAITING_INPUT:'Izvor zahteva pregled pre pripreme nacrta.',FAILED:'Priprema nacrta je zaustavljena; potreban je pregled.'};
            item.append(el('p','field__help',messages[reply.state]||'Stanje pripreme nacrta nije potvrđeno.'));
          }
        }
        list.append(item);
      });
    }

    async function ucitajOcrPolitiku() {
      var ctx=trenutni, g=gen, box=$("pd-ocr-policy");
      if(!ctx || !box)return;
      var r=await api.get("/api/smart-intake/capabilities",{token:sesija.token()});
      if(g!==gen || ctx!==trenutni || sesija.stanje().korisnik!==ctx.korisnik)return;
      ocrPolicyAvailable=!!(r.ok && r.podaci && r.podaci.ocr_language_confirmation===true
        && Array.isArray(r.podaci.ocr_languages) && ["eng","srp_latn+eng","srp+eng"].every(function(x){return r.podaci.ocr_languages.indexOf(x)>=0;}));
      box.hidden=!ocrPolicyAvailable;
    }

    function postavi(predmet) {
      var s = sesija.stanje(), id = tekst(predmet && predmet.id);
      if (!predmet || !ispravanId(id) || s.stanje !== sesija.STANJA.PRIJAVLJEN || !ispravanId(s.korisnik)) { ocisti(); return; }
      if (trenutni && trenutni.id === id && trenutni.korisnik === s.korisnik) return;
      ocisti();
      trenutni = { id: id, korisnik: s.korisnik };
      ucitajReceiptEvidenciju(trenutni.korisnik);
      ucitajOcrPolitiku();
      obnoviNastavak();
      ucitajOfficeRezultate();
    }
    /** „Nov predmet → Iz dokumenta“: prijem bez predmeta (prvi finalize ga otvara). */
    function pocniNov() {
      if (trenutni && trenutni.nov && trenutni.korisnik === sesija.stanje().korisnik) return;
      ocisti();
      trenutni = { id: null, nov: true, otvara: false, korisnik: sesija.stanje().korisnik };
      ucitajReceiptEvidenciju(trenutni.korisnik);
      ucitajOcrPolitiku();
    }

    /** Predaje privremeno izabrane File objekte postojećoj formi predmeta.
     * Ne pravi receipt, ne šalje zahtev i ne čuva sadržaj van memorije ove stranice. */
    function pripremiIzabraneFajlove(fajlovi, nazivPredmeta) {
      var s = sesija.stanje();
      if (P !== "pd" || !trenutni || !trenutni.id || !Array.isArray(fajlovi) || !fajlovi.length
          || s.stanje !== sesija.STANJA.PRIJAVLJEN || s.korisnik !== trenutni.korisnik) return false;
      try {
        if (typeof root.DataTransfer !== "function") return false;
        var transfer = new root.DataTransfer();
        fajlovi.forEach(function (f) { transfer.items.add(f); });
        $("pd-fajlovi").files = transfer.files;
        $("pd-fajlovi").dispatchEvent(new root.Event("change", { bubbles: true }));
        poruka("pd-poruka", "informacija", "Izabrani fajlovi su pripremljeni za predmet „" + tekst(nazivPredmeta || "bez naziva")
          + "“. Nisu poslati. Pregledajte izbor i kliknite „Otpremi“ da pokrenete prijem i obradu.");
        return true;
      } catch (_) { return false; }
    }

    $("pd-forma").addEventListener("submit", function (e) { e.preventDefault(); otpremi(); });
    var odjavi = sesija.naPromenu(function (novo, staro) {
      var odjava = (staro.stanje === sesija.STANJA.PRIJAVLJEN || staro.stanje === sesija.STANJA.ISTEKLA)
        && novo.stanje === sesija.STANJA.NEPRIJAVLJEN;
      var promenaKorisnika = !!staro.korisnik && !!novo.korisnik && novo.korisnik !== staro.korisnik;
      if (odjava || promenaKorisnika) ukloniNastavkeKorisnika(staro.korisnik);
      if (novo.korisnik !== staro.korisnik || novo.stanje !== staro.stanje) {
        ocisti();
        receiptUser = null; receiptEntries = []; receiptStorageOk = true;
      }
    });

    return { postavi: postavi, pocniNov: pocniNov, pripremiIzabraneFajlove: pripremiIzabraneFajlove,
      idsPrijema:function(){return poslovi.map(function(p){return p.id;});},
      obnoviPrijem:function(ids){pocniNov();ids.forEach(function(id){if(ispravanId(id))dodajPosao(id,"Sačuvani prijem",true,true);});},
      aktiviraj: ucitajOfficeRezultate, ocisti: ocisti, zaustavi: function () { odjavi(); ocisti(); } };
  }

  root.VxPrijemPredmeta = Object.freeze({ napravi: napravi });
})(window);
