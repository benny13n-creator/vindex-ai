/* Vindex V2 NG — DANAS: obaveze, odluka o predloženom roku, kalendar (NS005, CAP-070/075/081).
 *
 * Ugovori:
 *   GET  /api/rokovi/kandidati?od&dana → {rokovi[{id, predmet_id, dogadjaj, datum_iso, izvor, vrsta?, stanje?,
 *                                         stanje_odluke: UNCONFIRMED|CONFIRMED|REJECTED}], odseceno}; pad → 503
 *   GET  /api/kalendar/pregled?od&do   → {dogadjaji[{tip, datum, vreme, predmet_id, predmet_naziv, detalji}],
 *                                         degraded_sources[], truncated}
 *   POST /api/rokovi/{id}/potvrdi|odbij → {stanje_odluke}; tuđ rok 404; neuspeo upis 503 (rok ostaje nepotvrđen)
 * Pravila (preneta iz v2/domain/danas.js, FAZA 6.5 / migracija 129):
 *   • rok je SAMO red koji je izjavio `vrsta: "rok"` — po tekstu se ne pogađa; neizjavljen red nije ni obaveza ni predlog;
 *   • obaveza = potvrđen rok ili ročište; predlog (nepotvrđen) se nikad ne prikazuje kao obaveza ni u kalendaru;
 *   • odbijen / izvršen / otkazan rok ne traži pažnju; odbijanje NE briše (ostaje u hronologiji);
 *   • potvrda znači da je advokat rok video i prihvatio za upotrebu — NE da je sistem proverio tačnost;
 *   • nema „potvrdi sve"; odluka se nikad ne ponavlja automatski; prekid posle slanja = ishod nepoznat → ponovno čitanje.
 * Ekran NE tvrdi ništa o podsetnicima mejlom, SMS-u ni Viberu.
 */
(function (root) {
  "use strict";

  var DANA_UNAZAD = 90, DANA_UNAPRED = 30, DANA_OBAVEZE = 7;
  var IZ_ODLUKE = { CONFIRMED: "potvrdjen", REJECTED: "odbijen", UNCONFIRMED: "kandidat" };
  var STANJA = { kandidat: 1, potvrdjen: 1, odbijen: 1, izvrsen: 1, otkazan: 1 };
  var NEAKTIVNA_ROCISTA = { otkazano: 1, odlozeno: 1, odrzano: 1 };
  var MESECI = ["januar", "februar", "mart", "april", "maj", "jun", "jul", "avgust", "septembar", "oktobar", "novembar", "decembar"];
  var DANI = ["nedelja", "ponedeljak", "utorak", "sreda", "četvrtak", "petak", "subota"];
  var GRUPE = [["propusteno", "Propušteno"], ["danas", "Danas"], ["sutra", "Sutra"], ["nedelja", "Narednih 7 dana"]];

  function tekst(v) { return String(v == null ? "" : v).trim(); }
  function bezUkrasa(t) { return tekst(t).replace(/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{FE0F}\u{2B00}-\u{2BFF}]/gu, "").replace(/\s{2,}/g, " ").trim(); }
  function iso(d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
  function pomeraj(n) { var d = new Date(); d.setDate(d.getDate() + n); return iso(d); }
  function uDan(s) { var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(tekst(s)); return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null; }
  function razlika(s) { var d = uDan(s); if (!d) return null; var n = new Date(); return Math.round((d - new Date(n.getFullYear(), n.getMonth(), n.getDate())) / 86400000); }
  function datumTekst(s) { var d = uDan(s); return d ? String(d.getDate()).padStart(2, "0") + "." + String(d.getMonth() + 1).padStart(2, "0") + "." + d.getFullYear() + "." : "—"; }
  function danTekst(s) { var d = uDan(s); return d ? DANI[d.getDay()] + ", " + datumTekst(s) : tekst(s); }
  function mesecTekst(s) { var d = uDan(s); return d ? MESECI[d.getMonth()] + " " + d.getFullYear() : ""; }
  function kadaTekst(r) { if (r === null) return ""; if (r === 0) return "danas"; if (r === 1) return "sutra"; if (r === -1) return "juče"; return r < 0 ? "pre " + (-r) + " dana" : "za " + r + " dana"; }
  function grupa(r) { if (r === null) return null; if (r < 0) return "propusteno"; if (r === 0) return "danas"; if (r === 1) return "sutra"; return r <= DANA_OBAVEZE ? "nedelja" : null; }
  function jeRok(red) { return tekst(red && red.vrsta).toLowerCase() === "rok"; }
  /* `izvrsen`/`otkazan` samo iz kolone; potvrda/odbijanje iz audit lanca; kolona za ostalo tek ako odluke nema. */
  function stanjeZapisa(red) {
    var s = tekst(red && red.stanje).toLowerCase();
    if (s === "izvrsen" || s === "otkazan") return s;
    var o = IZ_ODLUKE[tekst(red && red.stanje_odluke).toUpperCase()];
    if (o && o !== "kandidat") return o;
    /* NS2-A2: `potvrdjen` u koloni nije odluka — potvrdu nosi SAMO lanac odluka (`stanje_odluke`), isto kao
     * kanonska `sme_pristupiti` za .ics i podsetnike. Pisac koji pri upisu stavi `potvrdjen` ne sme da napravi obavezu. */
    if (STANJA[s] && s !== "potvrdjen") return s;
    return o || null;
  }
  /* Poreklo (`izvor`, migracija 127) je podatak o NASTANKU zapisa, nikad odluka: nijedna vrednost ne potvrđuje rok. */
  var POREKLO = { AI_AUTONOMOUS: "predložio sistem (AI)", AI_ASSISTED: "uneto uz pomoć AI", HUMAN_DIRECT: "uneto ručno",
    DETERMINISTIC: "izračunato iz kataloga rokova", SYSTEM: "zabeležio sistem", LEGACY_UNKNOWN: "poreklo nepoznato", ai: "predložio sistem" };
  function porekloTekst(v) { return POREKLO[tekst(v)] || "poreklo nije zabeleženo"; }
  function ispravanId(v) { return /^[A-Za-z0-9_-]{1,64}$/.test(tekst(v)); }
  function validObligations(y) {
    if (y.enabled === false) return true;
    if (y.enabled !== true || !Array.isArray(y.items) || y.timezone !== "Europe/Belgrade" || !Number.isFinite(Date.parse(y.read_at))) return false;
    var keys = new Set(), states = { UNSET: 1, CANCELLED: 1, SCHEDULED: 1, DUE: 1, SOURCE_CHANGED: 1 };
    return y.items.every(function (v) {
      if (!v || (v.kind !== "rok" && v.kind !== "rociste") || !ispravanId(v.id) || !ispravanId(v.matter_id) || typeof v.label !== "string" || typeof v.matter_name !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(v.date) || typeof v.time !== "string" || !/^[a-f0-9]{64}$/.test(v.source_revision) || typeof v.source_current !== "boolean" || !v.reminder || !states[v.reminder.state]) return false;
      if (v.reminder.at !== null && !Number.isFinite(Date.parse(v.reminder.at))) return false;
      if (v.reminder.decision_id !== null && !ispravanId(v.reminder.decision_id)) return false;
      var key = v.kind + ":" + v.id; if (keys.has(key)) return false; keys.add(key); return true;
    });
  }

  /* Čist sastav (bez DOM-a): ista pravila kao v2/domain/danas.js::sastavi + sastaviKalendar. */
  function sastavi(kand, kal, nazivIzRegistra) {
    var dog = kal && Array.isArray(kal.dogadjaji) ? kal.dogadjaji : [];
    var imena = {};
    dog.forEach(function (e) { if (e && e.predmet_id && e.predmet_naziv) imena[e.predmet_id] = tekst(e.predmet_naziv); });
    var redovi = kand && Array.isArray(kand.rokovi) ? kand.rokovi : [];
    var rokovi = redovi.filter(jeRok);
    /* Obaveza i predlog se biraju POZITIVNO (samo `potvrdjen`, samo `kandidat`), pa odbijen / izvršen /
     * otkazan rok ne može ući ni u jednu listu — poseban filter „razrešenih“ bi bio mrtav kod. */
    var aktivni = rokovi;
    function stavka(r, vrsta) {
      var dat = tekst(r.datum_iso || r.datum);
      return { vrsta: vrsta, id: tekst(r.id), opis: bezUkrasa(r.dogadjaj) || (vrsta === "predlog" ? "Predlog bez opisa" : "Rok bez opisa"),
        predmetId: tekst(r.predmet_id), predmet: imena[r.predmet_id] || (nazivIzRegistra ? tekst(nazivIzRegistra(tekst(r.predmet_id))) : ""), vreme: "", datumIso: dat, razlika: razlika(dat), izvor: tekst(r.izvor),
        sourceSnapshot: typeof r.source_snapshot_sha256==='string'?r.source_snapshot_sha256:null, sourceScope:r.source_approval_scope||null, sourceCurrent:r.source_approval_current,
        izvorUklonjen: r.izvor_uklonjen_posle_potvrde === true, izvorPovucen: r.izvor_povucen === true };
    }
    var potvrdjeni = aktivni.filter(function (r) { return stanjeZapisa(r) === "potvrdjen"; }).map(function (r) { return stavka(r, "rok"); });
    /* N3: obaveza je samo ZAKAZANO ročište; otkazano / odloženo / održano ostaje istorija u predmetu (bez stanja = zakazano). */
    var rocista = dog.filter(function (e) { return e && e.tip === "rociste" && !NEAKTIVNA_ROCISTA[tekst((e.detalji || {}).status).toLowerCase()]; }).map(function (e) {
      var d = e.detalji || {}, dat = tekst(e.datum);
      return { vrsta: "rociste", id: tekst(d.id), opis: [tekst(d.sud), tekst(d.sudnica)].filter(Boolean).join(", ") || "Ročište",
        predmetId: tekst(e.predmet_id), predmet: tekst(e.predmet_naziv), vreme: tekst(e.vreme), datumIso: dat, razlika: razlika(dat) };
    });
    var poDatumu = function (a, b) { return a.datumIso === b.datumIso ? (a.vreme || "").localeCompare(b.vreme || "") : (a.datumIso < b.datumIso ? -1 : 1); };
    var sve = potvrdjeni.concat(rocista).filter(function (x) { return x.razlika !== null; }).sort(poDatumu);
    var sviPredlozi = aktivni.filter(function (r) { return stanjeZapisa(r) === "kandidat"; }).map(function (r) { return stavka(r, "predlog"); });
    var predlozi = sviPredlozi.filter(function (x) { return x.razlika !== null; }).sort(poDatumu);
    return {
      grupe: GRUPE.map(function (g) { return { kljuc: g[0], naziv: g[1], stavke: sve.filter(function (x) { return grupa(x.razlika) === g[0]; }) }; })
        .filter(function (g) { return g.stavke.length; }),
      kalendar: sve.filter(function (x) { return x.razlika >= 0; }),
      predlozi: predlozi,
      neizjavljeno: redovi.length - rokovi.length,
      bezDatuma: sviPredlozi.length - predlozi.length,
    };
  }

  function napravi(o) {
    var d = root.document, $ = function (id) { return d.getElementById(id); };
    var sesija = o.sesija, api = o.api, adresaPredmeta = o.adresaPredmeta, nazivPredmeta = o.nazivPredmeta || null;
    var gen = 0, k1 = null, k2 = null, k3 = null, otvoren = false, korisnik = null, reminderTimer = null;

    function el(tag, cls, t) { var e = d.createElement(tag); if (cls) e.className = cls; if (t != null) e.textContent = t; return e; }
    function stanje(id, st, t) { var n = $(id); if (!st) { n.hidden = true; n.textContent = ""; delete n.dataset.stanje; return; } n.hidden = false; n.dataset.stanje = st; n.textContent = t; }
    function prekini(x) { if (x) x.abort(); return null; }
    function ponovniPregled() {
      var b = el("button", "text-btn", "Osveži pregled"); b.type = "button";
      b.addEventListener("click", async function () { b.disabled = true; await ucitaj(); if (b.isConnected) b.disabled = false; });
      $("da-poruka").append(d.createTextNode(" "), b);
    }
    function ocisti() {
      gen++; k1 = prekini(k1); k2 = prekini(k2); k3 = prekini(k3); korisnik = null;
      if (reminderTimer !== null) { clearTimeout(reminderTimer); reminderTimer = null; }
      $("da-kalendar").closest("section").hidden = false;
      ["da-obaveze", "da-predlozi", "da-kalendar"].forEach(function (id) { $(id).replaceChildren(); });
      ["da-stanje", "da-obaveze-stanje", "da-predlozi-stanje", "da-kalendar-stanje", "da-napomena", "da-poruka"].forEach(function (id) { stanje(id, null); });
    }

    function vezaPredmeta(x, odeljak) {
      var naziv = x.predmet || "Predmet";
      if (!ispravanId(x.predmetId)) return el("span", "today__case", naziv);
      var a = el("a", "today__case", naziv); a.href = adresaPredmeta(x.predmetId, odeljak); return a;
    }
    function redObaveze(x) {
      var li = el("li", "today__item");
      li.dataset.vrsta = x.vrsta;
      li.append(el("span", "today__when", datumTekst(x.datumIso) + (x.vreme ? " u " + x.vreme : "") + " · " + kadaTekst(x.razlika)));
      li.append(el("span", "today__kind", x.vrsta === "rociste" ? "Ročište" : "Rok"));
      li.append(el("span", "today__what", x.opis));
      li.append(vezaPredmeta(x, "rad"));
      /* N03-FD6: potvrda NIJE poništena (veza roka sa dokumentom nije dokaziva), ali advokat mora da zna da se izvor
       * promenio posle njegove potvrde. Ne tvrdi se da je rok nevažeći. */
      if(x.sourceScope&&x.sourceCurrent===false)li.append(el('span','review__meta','Potvrda je sačuvana, ali aktuelni izvor ili njegova revizija nisu potvrđeni. Spoljašnja upotreba i podsetnici su zaustavljeni do novog pregleda.'));
      if (x.izvorUklonjen) li.append(el("span", "review__meta", "Posle vaše potvrde iz predmeta je uklonjen dokument. Ne zna se da li je ovaj rok poticao iz njega — proverite da li i dalje važi."));
      if (x.sourceRevision) li.append(reminderControl(x));
      return li;
    }

    function localReminder(at) {
      if (!at) return "";
      var parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Belgrade", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(new Date(at));
      var values = {}; parts.forEach(function (p) { values[p.type] = p.value; });
      return values.year + "-" + values.month + "-" + values.day + "T" + values.hour + ":" + values.minute;
    }
    function reminderControl(x) {
      var box = el("div", "today__reminder"), selected = x.reminder || {}, mine = gen;
      var status = el("span", "review__meta"), state = selected.state;
      status.setAttribute("role", "status");
      status.textContent = state === "DUE" ? "Vreme je za podsetnik u aplikaciji." : state === "SOURCE_CHANGED" ? "Obaveza ili izvor su promenjeni. Raniji podsetnik zahteva nov izbor." : state === "CANCELLED" ? "Podsetnik je uklonjen; obaveza ostaje otvorena." : selected.at ? "Podsetnik u aplikaciji: " + localReminder(selected.at).replace("T", " ") + " (Beograd)." : "Vreme podsetnika nije izabrano.";
      var label = el("label", "field", "Datum i vreme podsetnika (Beograd)");
      var input = el("input", "field__input"); input.type = "datetime-local";
      input.setAttribute("aria-label", "Vreme podsetnika: " + x.opis); input.value = localReminder(selected.at);
      label.append(input);
      var save = el("button", "text-btn text-btn--line", "Sačuvaj podsetnik"), cancel = el("button", "text-btn", "Ukloni podsetnik");
      save.type = cancel.type = "button"; cancel.hidden = !selected.at;
      var busy = false;
      if (x.sourceCurrent === false) { input.disabled = save.disabled = cancel.disabled = true; status.textContent = "Aktuelni izvor nije potvrđen. Podsetnik je zaustavljen do provere izvora."; }
      async function write(value) {
        if (busy || mine !== gen) return;
        var session = sesija.stanje();
        if (session.stanje !== sesija.STANJA.PRIJAVLJEN || session.korisnik !== korisnik) return;
        if (value !== null && !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) { status.textContent = "Izaberite datum i vreme podsetnika."; return; }
        busy = true; save.disabled = cancel.disabled = true; status.textContent = "Čuva se izbor…";
        var r = await api.send("/api/obaveze/" + x.vrsta + "/" + encodeURIComponent(x.id) + "/podsetnik", { token: sesija.token(), telo: { local_time: value, source_revision: x.sourceRevision, previous_decision_id: selected.decision_id || null }, oblik: function (y) { return y.ok === true && y.reminder && typeof y.reminder.decision_id === "string"; } });
        if (mine !== gen || sesija.stanje().korisnik !== korisnik) return;
        busy = false;
        if (r.ok) { stanje("da-poruka", "uspeh", value === null ? "Podsetnik je uklonjen. Obaveza nije završena." : "Izbor podsetnika u aplikaciji je sačuvan. Ništa nije poslato spolja."); await ucitaj(); return; }
        save.disabled = cancel.disabled = false;
        if (r.status === 409 || r.status === 503 || (r.greska || {}).ishodNepoznat) {
          stanje("da-poruka", "nepoznato", "Izbor nije potvrđen. Pregled se ponovo čita — proverite sačuvano vreme pre ponavljanja."); await ucitaj();
        } else status.textContent = r.status === 422 ? "Vreme nije prihvaćeno. Izaberite buduće, jednoznačno vreme u Beogradu." : "Izbor nije sačuvan. Ponovo se prijavite ako je sesija istekla.";
      }
      save.addEventListener("click", function () { write(input.value); }); cancel.addEventListener("click", function () { write(null); });
      box.append(status, label, save, cancel); return box;
    }

    function redPredloga(x, moja) {
      var li = el("li", "review");
      li.dataset.rok = x.id;
      var naziv = el("span", "review__name", x.opis);
      li.append(naziv);
      li.append(el("span", "review__meta", [datumTekst(x.datumIso) + " · " + kadaTekst(x.razlika), x.predmet || "", porekloTekst(x.izvor), "čeka vašu odluku"].filter(Boolean).join(" · ")));
      var akcije = el("span", "review__actions");
      var da = el("button", "text-btn text-btn--line", "Potvrdi"); da.type = "button"; da.setAttribute("aria-label", "Potvrdi rok: " + x.opis);
      var ne = el("button", "text-btn", "Odbij"); ne.type = "button"; ne.setAttribute("aria-label", "Odbij rok: " + x.opis);
      var st = el("span", "review__meta"); st.setAttribute("role", "status"); st.hidden = true;
      /* MIR001 TASK-07: dokument iz kog je rok predložen uklonjen je iz predmeta — predlog nema izvor, pa se ne nudi potvrda. */
      if (x.izvorPovucen) { da.hidden = true; li.append(el("span", "review__meta", "Izvor ovog predloga više nije prepoznatljiv u predmetu. Proverite izvor; predlog možete odbiti. Drugi provereni osnov unesite zasebno.")); }
      /* N4: ispravka pogrešno pročitanog datuma — nov rok sa datumom advokata se potvrđuje, predlog se odbija (server). */
      var isp = el("button", "text-btn", "Ispravi datum"); isp.type = "button"; isp.setAttribute("aria-label", "Ispravi datum roka: " + x.opis);
      var ispForma = el("span", "review__actions"); ispForma.hidden = true;
      var ispDatum = el("input", "field__input"); ispDatum.type = "date"; ispDatum.setAttribute("aria-label", "Tačan datum roka: " + x.opis);
      var ispSacuvaj = el("button", "text-btn text-btn--line", "Sačuvaj tačan datum"); ispSacuvaj.type = "button";
      ispForma.append(ispDatum, ispSacuvaj);
      if (x.izvorPovucen) isp.hidden = true;
      if(x.sourceScope&&!x.sourceSnapshot){da.disabled=true;isp.disabled=true;li.append(el('span','review__meta','Tačna revizija izvora nije dostupna za potvrdu. Otvorite predmet; predlog možete odbiti.'));}
      akcije.append(da, ne, isp, st); li.append(akcije); li.append(ispForma);
      if (ispravanId(x.predmetId)) { var a = el("a", "review__meta", "Otvori predmet"); a.href = adresaPredmeta(x.predmetId, "rad"); li.append(a); }
      var radi = false;
      isp.addEventListener("click", function () { ispForma.hidden = false; ispDatum.value = ""; ispDatum.focus();   /* N4: prazno — tačan datum unosi advokat (isti datum = „Potvrdi“) */ });
      ispSacuvaj.addEventListener("click", async function () {
        if (radi || moja !== gen || !ispravanId(x.id)) return;
        var s = sesija.stanje();
        if (s.stanje !== sesija.STANJA.PRIJAVLJEN || s.korisnik !== korisnik) { st.hidden = false; st.textContent = "Niste prijavljeni. Ništa nije zabeleženo."; return; }
        if (!/^\d{4}-\d{2}-\d{2}$/.test(ispDatum.value)) { st.hidden = false; st.textContent = "Unesite tačan datum."; ispDatum.focus(); return; }
        radi = true; [da, ne, isp, ispSacuvaj].forEach(function (b) { b.disabled = true; }); st.hidden = false; st.textContent = "Beleži se…";
        var r = await api.send("/api/rokovi/" + encodeURIComponent(x.id) + "/ispravi", { telo: Object.assign({datum_iso:ispDatum.value},x.sourceSnapshot?{source_snapshot_sha256:x.sourceSnapshot}:{}), token: sesija.token(),
          oblik: function (y) { return y.ok === true && typeof y.datum_iso === "string"; } });
        if (moja !== gen) return;
        radi = false;
        var g = r.greska || {};
        if (r.ok && r.podaci && r.podaci.stanje_odluke === "CONFIRMED") {
          if(r.podaci.source_approval_current===false){stanje('da-poruka','nepoznato','Ispravka je sačuvana, ali njena revizija izvora nije potvrđena za upotrebu. Osvežite pregled.');ucitaj();return;}
          stanje("da-poruka", r.podaci.stari_odbijen ? "uspeh" : "nepoznato", "Rok „" + x.opis + "“ je upisan sa datumom koji ste uneli (" + datumTekst(r.podaci.datum_iso) + ") i potvrđen."
            + (r.podaci.stari_odbijen ? " Predlog sa pogrešnim datumom je odbijen i ostaje u hronologiji." : " Predlog sa pogrešnim datumom NIJE odbijen — odbijte ga sami."));
          ucitaj(); return;
        }
        if (g.kod === "SOURCE_WITHDRAWN" || g.kod === "SOURCE_CHECK_UNAVAILABLE" || g.kod === "SOURCE_CHANGED") {
          stanje("da-poruka", "nepoznato", g.poruka + " Ranija nepotvrđena ispravka, ako postoji, nije poništena.");
          ponovniPregled(); ucitaj(); return;
        }
        if (g.kod === "CONFLICT" || g.ishodNepoznat || r.status === 503) {
          stanje("da-poruka", "nepoznato", "Ispravka roka „" + x.opis + "“ nije potvrđena (" + (g.poruka || "stanje se promenilo ili ishod nije poznat") + "). Spisak se ponovo učitava — proverite pre ponovnog pokušaja.");
          ponovniPregled(); ucitaj(); return;
        }
        [da, ne, isp, ispSacuvaj].forEach(function (b) { b.disabled = false; });
        st.textContent = g.kod === "VALIDATION_ERROR" ? "Datum nije prihvaćen. Ništa nije zabeleženo." : "Server je odbio ispravku. Ništa nije zabeleženo.";
      });
      async function odluci(radnja) {
        if (radi || moja !== gen || !ispravanId(x.id)) return;
        var s = sesija.stanje();
        if (s.stanje !== sesija.STANJA.PRIJAVLJEN || s.korisnik !== korisnik) { st.hidden = false; st.textContent = "Niste prijavljeni. Ništa nije zabeleženo."; return; }
        radi = true; da.disabled = true; ne.disabled = true; st.hidden = false; st.textContent = "Beleži se…";
        var r = await api.send("/api/rokovi/" + encodeURIComponent(x.id) + "/" + radnja, { telo: radnja==='potvrdi'&&x.sourceSnapshot?{source_snapshot_sha256:x.sourceSnapshot}:{}, token: sesija.token(),
          oblik: function (y) { return typeof y.stanje_odluke === "string"; } });
        if (moja !== gen) return;
        radi = false;
        if (r.ok) {
          /* NS2-A2: poruka se bira po stanju koje je SERVER pročitao iz lanca posle upisa, ne po kliknutom dugmetu.
           * UNKNOWN (lanac nije pročitan), neispravan odgovor ili drugo stanje (odluka iz druge sesije) → ishod se ne tvrdi. */
          var potvrdjeno = radnja === "potvrdi", st2 = r.podaci ? r.podaci.stanje_odluke : null;
          if(potvrdjeno&&st2==='CONFIRMED'&&r.podaci.source_approval_current===false){stanje('da-poruka','nepoznato','Potvrda je sačuvana, ali izvor više nije potvrđen za upotrebu. Podsetnici i spoljašnja upotreba ostaju zaustavljeni.');ucitaj();return;}
          if (st2 === (potvrdjeno ? "CONFIRMED" : "REJECTED")) stanje("da-poruka", "uspeh", potvrdjeno ? "Rok „" + x.opis + "“ je potvrđen: preuzeli ste ga za upotrebu. Potvrda ne znači da je sistem proverio njegovu tačnost."
            : "Rok „" + x.opis + "“ je odbijen. Ne briše se — ostaje u hronologiji predmeta.");
          else stanje("da-poruka", "nepoznato", "Vaša odluka za rok „" + x.opis + "“ je primljena, ali trenutno stanje roka nije potvrđeno čitanjem. Spisak se ponovo učitava — proverite stanje pre ponovnog pokušaja.");
          ucitaj();
          return;
        }
        var g = r.greska || {};
        /* NS2B-C: 409 = stanje roka na serveru se razlikuje od ovog prozora (npr. rok je u međuvremenu odbijen)
         * ili zapis nije označen kao rok. Ništa nije zabeleženo; prikaz se osvežava sa servera, bez tvrdnje o uspehu. */
        if (g.kod === "SOURCE_WITHDRAWN" || g.kod === "SOURCE_CHECK_UNAVAILABLE" || g.kod === "SOURCE_CHANGED") {
          stanje("da-poruka", "nepoznato", g.poruka); ponovniPregled(); ucitaj(); return;
        }
        if (g.kod === "CONFLICT") { stanje("da-poruka", "nepoznato", "Rok „" + x.opis + "“ nije potvrđen: stanje roka se u međuvremenu promenilo (npr. već je odbijen) ili zapis nije označen kao rok. Ništa nije zabeleženo. Spisak se ponovo učitava."); ponovniPregled(); ucitaj(); return; }
        if (g.ishodNepoznat) { stanje("da-poruka", "nepoznato", "Ishod odluke za rok „" + x.opis + "“ nije poznat: veza je prekinuta ili server nije odgovorio ispravno. Spisak se ponovo učitava — proverite stanje pre ponovnog pokušaja."); ponovniPregled(); ucitaj(); return; }
        da.disabled = false; ne.disabled = false;
        st.textContent = g.kod === "NOT_FOUND" ? "Rok nije dostupan. Ništa nije zabeleženo."
          : g.kod === "AUTH_REQUIRED" ? "Prijava više nije važeća. Ništa nije zabeleženo."
          : g.kod === "RATE_LIMITED" ? "Previše zahteva. Pokušajte malo kasnije. Ništa nije zabeleženo."
          : "Server je odbio zahtev. Ništa nije zabeleženo; rok ostaje nepotvrđen.";
      }
      da.addEventListener("click", function () { odluci("potvrdi"); });
      ne.addEventListener("click", function () { odluci("odbij"); });
      return li;
    }

    async function ucitaj() {
      var s = sesija.stanje();
      var moja = ++gen; k1 = prekini(k1); k2 = prekini(k2); k3 = prekini(k3);
      if (reminderTimer !== null) { clearTimeout(reminderTimer); reminderTimer = null; }
      korisnik = s.korisnik;
      if (s.stanje !== sesija.STANJA.PRIJAVLJEN) { stanje("da-stanje", "greska", "Niste prijavljeni."); return; }
      k1 = new AbortController(); k2 = new AbortController(); k3 = new AbortController();
      stanje("da-stanje", "ucitavanje", "Učitavanje obaveza i rokova…");
      var od = pomeraj(-DANA_UNAZAD), t = sesija.token();
      var rez = await Promise.all([
        api.get("/api/rokovi/kandidati", { token: t, signal: k1.signal, parametri: { od: od, dana: DANA_UNAPRED }, oblik: function (x) { return Array.isArray(x.rokovi); } }),
        api.get("/api/kalendar/pregled", { token: t, signal: k2.signal, parametri: { od: od, "do": pomeraj(DANA_UNAPRED) }, oblik: function (x) { return Array.isArray(x.dogadjaji); } }),
        api.get("/api/obaveze", { token: t, signal: k3.signal, oblik: validObligations }),
      ]);
      if (moja !== gen || sesija.stanje().korisnik !== korisnik) return;
      k1 = null; k2 = null; k3 = null;
      var rk = rez[0], rc = rez[1];
      if ((!rk.ok && rk.greska && rk.greska.kod === "ABORTED") || (!rc.ok && rc.greska && rc.greska.kod === "ABORTED")) return;
      ["da-obaveze", "da-predlozi", "da-kalendar"].forEach(function (id) { $(id).replaceChildren(); });
      if (!rk.ok && !rc.ok && !(rez[2].ok && rez[2].podaci.enabled === true)) {
        stanje("da-stanje", "greska", rk.greska && rk.greska.kod === "AUTH_REQUIRED" ? "Prijava više nije važeća. Obaveze se ne prikazuju." : "Obaveze i rokovi nisu učitani zbog greške. Ovo nije prazan dan.");
        ["da-obaveze-stanje", "da-predlozi-stanje", "da-kalendar-stanje"].forEach(function (id) { stanje(id, null); });
        return;
      }
      var kal = rc.ok ? rc.podaci : null, kand = rk.ok ? rk.podaci : null;
      var x = sastavi(kand, kal, nazivPredmeta);
      var unified = rez[2].ok && rez[2].podaci.enabled === true, unifiedData = unified ? rez[2].podaci : null;
      $("da-kalendar").closest("section").hidden = unified;
      if (unified) {
        var all = unifiedData.items.map(function (v) { return { vrsta: v.kind, id: v.id, opis: v.label, predmetId: v.matter_id, predmet: v.matter_name, vreme: v.time, datumIso: v.date, razlika: razlika(v.date), sourceRevision: v.source_revision, sourceCurrent: v.source_current, reminder: v.reminder }; });
        x.grupe = GRUPE.concat([["kasnije", "Kasnije — narednih 30 dana"]]).map(function (g) { return { kljuc: g[0], naziv: g[1], stavke: all.filter(function (v) { return (grupa(v.razlika) || (v.razlika > DANA_OBAVEZE ? "kasnije" : null)) === g[0]; }) }; }).filter(function (g) { return g.stavke.length; });
        var next = unifiedData.items.filter(function (v) { return v.reminder && v.reminder.state === "SCHEDULED"; }).map(function (v) { return Date.parse(v.reminder.at) - Date.parse(unifiedData.read_at); }).filter(function (v) { return v > 0; });
        if (next.length) reminderTimer = setTimeout(function () { reminderTimer = null; if (otvoren) ucitaj(); }, Math.min(Math.min.apply(null, next) + 10, 2147483647));
      }
      var nepotpuno = [];
      if (!rk.ok) nepotpuno.push("rokovi nisu učitani");
      if (!rc.ok) nepotpuno.push("ročišta nisu učitana");
      if (kal && Array.isArray(kal.degraded_sources) && kal.degraded_sources.indexOf("rocista") !== -1) nepotpuno.push("ročišta nisu učitana");
      if (kal && Array.isArray(kal.degraded_sources) && kal.degraded_sources.indexOf("predmeti") !== -1) nepotpuno.push("nazivi predmeta nisu učitani");
      if (kand && kand.odseceno) nepotpuno.push("rokova ima više nego što je prikazano");
      if (kand && kand.provera_izvora_dostupna === false) nepotpuno.push("provera izvora predloga i potvrđenih rokova nije dostupna");
      if (kal && kal.truncated) nepotpuno.push("ročišta ima više nego što je prikazano");
      if (!rez[2].ok && rez[2].status !== 404) nepotpuno.push("izbori podsetnika nisu učitani");
      nepotpuno = nepotpuno.filter(function (v, i, a) { return a.indexOf(v) === i; });
      stanje("da-stanje", nepotpuno.length ? "nepotpuno" : null, nepotpuno.length ? "Pregled NIJE potpun: " + nepotpuno.join("; ") + "." : "");

      // Obaveze (7 dana i propušteno)
      if (!rk.ok && !x.grupe.length) stanje("da-obaveze-stanje", "greska", "Rokovi nisu učitani; ovde mogu nedostajati obaveze.");
      else if (!x.grupe.length) stanje("da-obaveze-stanje", "prazno", nepotpuno.length ? "U učitanim podacima nema obaveza za narednih " + (unified ? "30" : "7") + " dana." : "Nema potvrđenih rokova ni ročišta za narednih " + (unified ? "30" : "7") + " dana, niti propuštenih u poslednjih 90 dana.");
      else stanje("da-obaveze-stanje", null);
      if (unified) $("da-obaveze").append(el("p", "field__help", "Jedan pregled potvrđenih rokova i zakazanih ročišta za narednih 30 dana, uz propuštene iz poslednjih 90 dana. Podsetnik se prikazuje ovde kada otvorite ili osvežite pregled; nije potvrda spoljne dostave."));
      x.grupe.forEach(function (g) {
        var sek = el("section", "today__group");
        sek.append(el("h3", "answer__h", g.naziv + " (" + g.stavke.length + ")"));
        var ul = el("ul", "today__list");
        g.stavke.forEach(function (s2) { ul.append(redObaveze(s2)); });
        sek.append(ul); $("da-obaveze").append(sek);
      });

      // Predlozi za odluku
      if (!rk.ok) stanje("da-predlozi-stanje", "greska", "Predloženi rokovi nisu učitani zbog greške. Ovo nije prazan spisak.");
      else if (!x.predlozi.length) stanje("da-predlozi-stanje", "prazno", "Nema predloženih rokova koji čekaju vašu odluku.");
      else stanje("da-predlozi-stanje", null);
      x.predlozi.forEach(function (p) { $("da-predlozi").append(redPredloga(p, moja)); });
      var napomene = [];
      if (x.neizjavljeno > 0) napomene.push(x.neizjavljeno + (x.neizjavljeno === 1 ? " zapis hronologije nema" : " zapisa hronologije nema") + " oznaku da je rok, pa se ovde ne prikazuje ni kao obaveza ni kao predlog. Vidite ih u hronologiji predmeta.");
      if (x.bezDatuma > 0) napomene.push(x.bezDatuma + (x.bezDatuma === 1 ? " predloženi rok nema ispravan datum" : " predloženih rokova nema ispravan datum") + ", pa se ovde ne prikazuje. Proverite ga u hronologiji predmeta.");
      if (napomene.length) stanje("da-napomena", "prazno", napomene.join(" "));

      // Kalendar 30 dana: samo potvrđeni rokovi i ročišta, grupisano po mesecu i danu
      if (!x.kalendar.length) stanje("da-kalendar-stanje", nepotpuno.length ? "nepotpuno" : "prazno", nepotpuno.length ? "U učitanim podacima nema termina u narednih 30 dana." : "Nema potvrđenih rokova ni ročišta u narednih 30 dana.");
      else stanje("da-kalendar-stanje", null);
      var mesec = "", dan = "", ul2 = null;
      x.kalendar.forEach(function (s3) {
        var m = mesecTekst(s3.datumIso);
        if (m !== mesec) { mesec = m; $("da-kalendar").append(el("h3", "answer__h", m)); }
        if (s3.datumIso !== dan) { dan = s3.datumIso; $("da-kalendar").append(el("p", "today__day", danTekst(s3.datumIso))); ul2 = el("ul", "today__list"); $("da-kalendar").append(ul2); }
        ul2.append(redObaveze(s3));
      });
      if (x.predlozi.length) $("da-kalendar").append(el("p", "field__help", "Predloženi rokovi koji čekaju odluku (" + x.predlozi.length + ") nisu u kalendaru dok ih ne potvrdite."));
    }

    var odjavi = sesija.naPromenu(function (novo, staro) {
      if (novo.korisnik !== staro.korisnik || novo.stanje !== staro.stanje) { ocisti(); if (otvoren && novo.stanje === sesija.STANJA.PRIJAVLJEN) ucitaj(); }
    });

    return {
      otvori: function () { otvoren = true; ocisti(); ucitaj(); },
      zatvori: function () { otvoren = false; gen++; k1 = prekini(k1); k2 = prekini(k2); k3 = prekini(k3); if (reminderTimer !== null) { clearTimeout(reminderTimer); reminderTimer = null; } },
      zaustavi: function () { odjavi(); ocisti(); },
    };
  }

  root.VxDanas = Object.freeze({ napravi: napravi, _sastavi: sastavi });
})(window);
