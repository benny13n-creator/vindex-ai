/* Vindex V2 NG — ponašanje početnog radnog prostora (prototip 001).
 *
 * Bez mreže i bez backend-a: čita samo window.VX_DEMO.
 * Stanje ekrana (pretraga, sortiranje, navigacija) živi u `stanje` i NE
 * zavisi od teme — promena teme menja samo atribut na <html>.
 */
(function () {
  "use strict";

  /* Režim odlučuje src/runtime.js. Demo podaci se čitaju ISKLJUČIVO u DEMO
   * režimu; LIVE i neispravna konfiguracija nikad ne dodiruju `VX_DEMO`. */
  var rt = window.VxRuntime;
  var rezim = rt ? rt.rezim : "neispravan";
  var demo = rt && rezim === rt.DEMO ? window.VX_DEMO : null;
  var $ = function (id) { return document.getElementById(id); };
  var koren = document.documentElement;

  var stanje = { upit: "", kljuc: "izmenjeno", smer: "desc" };
  window.__vxStanje = stanje;

  /* ── Pomoćne ───────────────────────────────────────────────────────── */
  var kolator = new Intl.Collator("sr-Latn", { sensitivity: "base", numeric: true });
  var MESECI = ["jan.", "feb.", "mar.", "apr.", "maj", "jun", "jul", "avg.", "sep.", "okt.", "nov.", "dec."];

  /* Pretraga ne sme zavisiti od toga da li je korisnik kucao dijakritike. */
  function normalizuj(s) {
    return String(s || "").toLowerCase()
      .replace(/đ/g, "dj").replace(/[čć]/g, "c").replace(/š/g, "s").replace(/ž/g, "z")
      .normalize("NFD").replace(/[̀-ͯ]/g, "");
  }

  function oblik(n, jedan, dva, pet) {
    var d = n % 10, s = n % 100;
    if (d === 1 && s !== 11) return jedan;
    if (d >= 2 && d <= 4 && (s < 12 || s > 14)) return dva;
    return pet;
  }

  function datum(iso) { var p = iso.split("-"); return p[2] + "." + p[1] + "." + p[0] + "."; }
  function kratak(iso) { var p = iso.split("-"); return Number(p[2]) + ". " + MESECI[Number(p[1]) - 1]; }
  function razlikaDana(iso) { return Math.round((Date.parse(iso) - Date.parse(demo.danas)) / 86400000); }

  function el(tag, cls, tekst) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (tekst != null) e.textContent = tekst;
    return e;
  }

  var tajmer = 0;
  function poruka(t) {
    var s = $("status");
    s.textContent = t; s.classList.add("is-on");
    clearTimeout(tajmer);
    tajmer = setTimeout(function () { s.classList.remove("is-on"); }, 2600);
  }

  /* ── Registar predmeta ─────────────────────────────────────────────── */
  var NAZIV_STANJA = { aktivan: "Aktivan", cekanje: "Na čekanju" };
  var RED_STANJA = { aktivan: 0, cekanje: 1 };
  var POCETNI_SMER = { naziv: "asc", broj: "asc", stanje: "asc", izmenjeno: "desc" };

  var indeks = [];
  var a1Predaja = { generacija: 0, naCekanju: null };

  function odbaciA1Predaju(poruka) {
    a1Predaja.generacija++;
    a1Predaja.naCekanju = null;
    if ($("a1-fajlovi")) $("a1-fajlovi").value = "";
    if ($("a1-predaja-fajlovi")) $("a1-predaja-fajlovi").replaceChildren();
    if ($("a1-predaja-predmet")) {
      var izbor = $("a1-predaja-predmet");
      izbor.replaceChildren(el("option", null, "Izaberite predmet"));
      izbor.options[0].value = "";
    }
    if ($("a1-predaja")) $("a1-predaja").hidden = true;
    if (poruka && $("a1-predaja-stanje")) $("a1-predaja-stanje").textContent = poruka;
  }

  function prikaziA1Predaju() {
    var q = a1Predaja.naCekanju;
    if (!q || !$("a1-predaja")) return;
    $("a1-predaja").hidden = false;
    var lista = $("a1-predaja-fajlovi");
    lista.replaceChildren();
    q.fajlovi.forEach(function (f) {
      var stavka = el("li", null, f.name + " · " + f.size.toLocaleString("sr-Latn-RS") + " B");
      lista.append(stavka);
    });
    var izbor = $("a1-predaja-predmet"), prethodni = izbor.value;
    izbor.replaceChildren(el("option", null, "Izaberite predmet"));
    izbor.options[0].value = "";
    if (izvor.stanje === "podaci") {
      indeks.forEach(function (x) {
        var p = x.p, id = String(p && p.id || "");
        if (!id) return;
        var naziv = String(p.naziv || "Predmet bez naziva");
        if (p.broj) naziv += " · " + p.broj;
        var op = el("option", null, naziv); op.value = id; izbor.append(op);
      });
      izbor.value = indeks.some(function (x) { return String(x.p.id) === prethodni; }) ? prethodni : "";
      $("a1-predaja-stanje").textContent = indeks.length
        ? "Izaberite predmet iz liste koju je Vindex učitao za ovaj nalog. Izbor fajla sam po sebi ništa ne šalje."
        : "Nijedan postojeći predmet nije učitan. Fajlovi nisu poslati; možete zatvoriti ovaj izbor ili otvoriti postojeći tok „Nov predmet“.";
    } else {
      $("a1-predaja-stanje").textContent = "Predmeti nisu dostupni za izbor dok se lista ne učita. Fajlovi nisu poslati.";
    }
    $("a1-predaja-nastavi").disabled = izvor.stanje !== "podaci" || !izbor.value;
  }

  function inicijalizujA1Predaju() {
    var dugme = $("a1-dodaj"), input = $("a1-fajlovi");
    if (!primarni || !dugme || !input || dugme.dataset.povezano === "1") return;
    dugme.dataset.povezano = "1";
    function otvoriBirac() {
      var s = window.VxSesija.stanje();
      if (s.stanje !== window.VxSesija.STANJA.PRIJAVLJEN || !s.korisnik) return;
      input.value = "";
      input.click();
    }
    dugme.addEventListener("click", otvoriBirac);
    $("a1-predaja-drugi").addEventListener("click", otvoriBirac);
    input.addEventListener("change", function () {
      var fajlovi = Array.prototype.slice.call(input.files || []);
      if (!fajlovi.length) return;
      var s = window.VxSesija.stanje();
      if (s.stanje !== window.VxSesija.STANJA.PRIJAVLJEN || !s.korisnik) {
        odbaciA1Predaju("Prijava više nije važeća. Fajlovi nisu poslati.");
        return;
      }
      a1Predaja.generacija++;
      a1Predaja.naCekanju = { fajlovi: fajlovi, korisnik: s.korisnik, predmetId: null, generacija: a1Predaja.generacija };
      input.value = "";
      prikaziA1Predaju();
      $("a1-predaja-predmet").focus();
    });
    $("a1-predaja-predmet").addEventListener("change", prikaziA1Predaju);
    $("a1-predaja-nastavi").addEventListener("click", function () {
      var q = a1Predaja.naCekanju, s = window.VxSesija.stanje(), id = $("a1-predaja-predmet").value;
      var dozvoljen = izvor.stanje === "podaci" && indeks.some(function (x) { return String(x.p.id) === id; });
      if (!q || !dozvoljen || !id || s.stanje !== window.VxSesija.STANJA.PRIJAVLJEN || s.korisnik !== q.korisnik) {
        $("a1-predaja-stanje").textContent = "Nije moguće potvrditi prijavu i izabrani predmet. Fajlovi nisu poslati.";
        if (s.stanje !== window.VxSesija.STANJA.PRIJAVLJEN || s.korisnik !== (q && q.korisnik)) odbaciA1Predaju();
        return;
      }
      q.predmetId = id;
      q.generacija = a1Predaja.generacija;
      $("a1-predaja").hidden = true;
      location.hash = adresaPredmeta(id, "prijem");
    });
    $("a1-predaja-odustani").addEventListener("click", function () {
      odbaciA1Predaju("Izbor je odbačen. Nijedan fajl nije poslat.");
      dugme.focus();
    });
    window.VxSesija.naPromenu(function (novo, staro) {
      var q = a1Predaja.naCekanju;
      if (q && (novo.stanje !== window.VxSesija.STANJA.PRIJAVLJEN || novo.korisnik !== q.korisnik))
        odbaciA1Predaju("Sesija se promenila. Neslati fajlovi su uklonjeni iz ovog prikaza.");
      var prijavljen = novo.stanje === window.VxSesija.STANJA.PRIJAVLJEN;
      dugme.hidden = !prijavljen;
      prikaziA1Predaju();
    });
    window.addEventListener("hashchange", function () {
      var q = a1Predaja.naCekanju;
      if (!q || !q.predmetId) return;
      var r = rutaIzAdrese();
      if (!r || String(r.id || "") !== q.predmetId) odbaciA1Predaju("Odredište se promenilo. Fajlovi nisu poslati.");
    });
  }

  function pripremiA1ZaPredmet(predmet) {
    var q = a1Predaja.naCekanju;
    if (!q || !q.predmetId) return;
    var s = window.VxSesija.stanje(), id = String(predmet && predmet.id || "");
    var potvrden = ruta && ruta.id === id && id === q.predmetId
      && s.stanje === window.VxSesija.STANJA.PRIJAVLJEN && s.korisnik === q.korisnik
      && indeks.some(function (x) { return String(x.p.id) === id; });
    if (!potvrden || q.generacija !== a1Predaja.generacija) {
      odbaciA1Predaju();
      if ($("pd-poruka")) { $("pd-poruka").hidden = false; $("pd-poruka").dataset.stanje = "greska";
        $("pd-poruka").textContent = "Prijava ili pristup izabranom predmetu nisu potvrđeni. Fajlovi nisu poslati."; }
      return;
    }
    var ok = prijemPredmeta && prijemPredmeta.pripremiIzabraneFajlove(q.fajlovi, predmet.naziv);
    odbaciA1Predaju();
    if (!ok && $("pd-poruka")) { $("pd-poruka").hidden = false; $("pd-poruka").dataset.stanje = "greska";
      $("pd-poruka").textContent = "Fajlovi nisu mogli da se pripreme u postojećoj formi. Ništa nije poslato; izaberite ih ponovo."; }
    if (ok) $("pd-fajlovi").focus();
  }
  /* Samo za proveru (kao __vxStanje): koliko predmeta ekran drži u memoriji. */
  window.__vxPredmetaUMemoriji = function () { return indeks.length; };
  function postaviPredmete(lista) {
    indeks = lista.map(function (p) {
      return { p: p, tekst: normalizuj([p.naziv, p.klijent, p.broj, p.sud, p.vrsta].concat(p.stranke || []).join(" ")) };
    });
    prikaziA1Predaju();
  }

  function uporedi(a, b) {
    var r;
    switch (stanje.kljuc) {
      case "naziv": r = kolator.compare(a.naziv, b.naziv); break;
      case "broj": r = kolator.compare(a.broj, b.broj); break;
      case "stanje": r = RED_STANJA[a.stanje] - RED_STANJA[b.stanje]; break;
      default: r = a.izmenjeno < b.izmenjeno ? -1 : a.izmenjeno > b.izmenjeno ? 1 : 0;
    }
    if (stanje.smer === "desc") r = -r;
    /* Determinističan ishod i za jednake vrednosti: konačna veza je broj, pa id. */
    return r || kolator.compare(a.broj, b.broj) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  }

  function vidljivi() {
    var reci = normalizuj(stanje.upit).split(/\s+/).filter(Boolean);
    return indeks
      .filter(function (x) { return reci.every(function (r) { return x.tekst.indexOf(r) !== -1; }); })
      .map(function (x) { return x.p; })
      .sort(uporedi);
  }

  function red(p) {
    var tr = el("tr");
    tr.dataset.id = p.id;

    var c1 = el("td", "cell-name");
    var a = el("a", "case__name", p.naziv);
    /* LIVE: stvaran link na detalj predmeta (radi i „otvori u novom tabu“).
     * DEMO nema detalj: ostaje poštena poruka da to nije deo prikaza. */
    if (demo) { a.href = "#"; a.dataset.akcija = "predmet"; }
    else a.href = adresaPredmeta(p.id, "pregled");
    /* Prikaz je ograničen na dva reda (CSS). Podatak se ne skraćuje: ceo naziv
     * je u DOM-u (čitač ekrana, pretraga), u `title` za miš, a fokus tastature
     * otkriva ceo naziv na mestu. */
    a.title = p.naziv;
    /* DEMO: „klijent · vrsta“. LIVE: stranke iz odgovora (tužilac · tuženi);
     * prazni delovi se ne prikazuju, ništa se ne izmišlja. */
    var delovi = p.stranke ? p.stranke : [p.klijent, p.vrsta];
    delovi = delovi.filter(function (x) { return x; });
    var meta = el("span", "case__meta");
    delovi.forEach(function (d, i) { if (i) meta.append(el("span", "sep", "·")); meta.append(d); });
    c1.append(a, meta);

    var c2 = el("td", "cell-ref");
    c2.append(el("span", "ref__no", p.broj || "—"));
    if (p.sud) c2.append(el("span", "ref__court", p.sud));

    /* Klasa stanja samo iz poznatog skupa; nepoznato stanje se prikazuje
     * doslovno, nikad kao „undefined“. */
    var c3 = el("td", "cell-state");
    var poznato = Object.prototype.hasOwnProperty.call(NAZIV_STANJA, p.stanje);
    c3.append(el("span", poznato ? "state state--" + p.stanje : "state", poznato ? NAZIV_STANJA[p.stanje] : p.stanje));

    var c4 = el("td", "cell-date num");
    var vreme = el("time", "date", p.izmenjeno ? datum(p.izmenjeno) : "");
    vreme.dateTime = p.izmenjeno;
    c4.append(vreme);

    tr.append(c1, c2, c3, c4);
    return tr;
  }

  function prikaziRegistar() {
    if ($("empty-prijava")) $("empty-prijava").hidden = true;
    var lista = vidljivi();
    /* LIVE: broj je `ukupno` iz API-ja (ne broj u memoriji, ne demo broj). */
    var ukupno = izvor.stanje === "podaci" && typeof izvor.ukupno === "number" ? izvor.ukupno : indeks.length;
    var telo = $("rows");
    var frag = document.createDocumentFragment();
    lista.forEach(function (p) { frag.append(red(p)); });
    telo.replaceChildren(frag);

    document.querySelectorAll(".cases th[data-kljuc]").forEach(function (th) {
      if (th.dataset.kljuc === stanje.kljuc) th.setAttribute("aria-sort", stanje.smer === "asc" ? "ascending" : "descending");
      else th.removeAttribute("aria-sort");
    });

    var pretraga = stanje.upit.trim() !== "";
    $("count").textContent = pretraga
      ? lista.length + " od " + ukupno + " " + oblik(ukupno, "predmeta", "predmeta", "predmeta")
      : ukupno + " " + oblik(ukupno, "predmet", "predmeta", "predmeta");

    var prazno = lista.length === 0;
    $("registry").hidden = prazno;
    $("empty").hidden = !prazno;
    /* Oznaka stanja mora pratiti ono što piše na ekranu (ne sme ostati
     * „ucitavanje“ iz prethodnog stanja). DEMO je nema, kao i ranije. */
    if (izvor.stanje === "podaci") $("empty").dataset.stanje = ukupno === 0 ? "prazno" : "bez-rezultata";
    else delete $("empty").dataset.stanje;
    if (prazno) {
      if (ukupno === 0) {
        $("empty-title").textContent = "Nema aktivnih predmeta";
        $("empty-text").textContent = "Kada predmet bude otvoren, pojaviće se ovde.";
        $("empty-clear").hidden = true;
      } else {
        $("empty-title").textContent = "Nijedan predmet ne odgovara pretrazi";
        $("empty-text").textContent = (izvor.stanje === "podaci"
          ? "Pretraženo po nazivu, broju predmeta i strankama za „"
          : "Pretraženo po nazivu, klijentu, vrsti, broju predmeta i sudu za „") + stanje.upit.trim() + "“.";
        $("empty-clear").hidden = false;
      }
    }
    $("pretraga").disabled = ukupno === 0;
  }

  /* ── Stanje bez podataka (LIVE / neispravna konfiguracija) ─────────────
   * Koristi postojeći blok „empty“ (struktura ekrana se ne menja), ali NIKAD
   * ne kaže „nema predmeta“: ovo je greška ili nepovezan izvor, ne prazna
   * kancelarija. Pretraga je isključena, broj se ne prikazuje. */
  var izvor = { stanje: "demo", naslov: "", tekst: "" };

  /* Stanja u kojima je jedini ispravan sledeći korak postojeća prijava. */
  var STANJA_PRIJAVE = { "bez-prijave": 1, "istekla": 1, "greska-sesije": 1, "greska-prijava": 1,
                         "greska-auth_required": 1 };
  function linkPrijave(id, stanjeOznaka) {
    var a = $(id);
    if (!a) {
      /* Registar: link se pravi tek kad zatreba (samo LIVE), da DEMO DOM ostane
       * identičan foundation-u (verify:demo-otisak). */
      if (!STANJA_PRIJAVE[stanjeOznaka]) return;
      a = el("a", "text-btn text-btn--line", "Prijavite se");
      a.id = id;
      $("empty").append(a);
    }
    a.href = (rt && rt.prijava) || "/app";
    a.hidden = !STANJA_PRIJAVE[stanjeOznaka];
  }

  function prikaziStanje() {
    linkPrijave("empty-prijava", izvor.stanje);
    $("rows").replaceChildren();
    $("registry").hidden = true;
    $("empty").hidden = false;
    $("empty").dataset.stanje = izvor.stanje;
    $("empty-title").textContent = izvor.naslov;
    $("empty-text").textContent = izvor.tekst;
    $("empty-clear").hidden = true;
    $("count").textContent = "";
    $("pretraga").disabled = true;
  }

  function osvezi() {
    if (izvor.stanje === "demo" || izvor.stanje === "podaci") prikaziRegistar();
    else prikaziStanje();
  }

  /* ── LIVE: prikaz stanja koja javlja kontroler (src/live.js) ───────────
   * Svako stanje osim „podaci“ ODMAH briše predmete iz memorije ekrana i
   * pretragu: ništa od prethodne sesije ne sme ostati kao trenutno. */
  var TEKST_STANJA = {
    "ucitavanje": ["Učitavanje predmeta…", "Predmeti se učitavaju sa servera."],
    "bez-prijave": ["Niste prijavljeni", "Prijavite se u Vindex da biste videli svoje predmete."],
    "istekla": ["Sesija je istekla", "Prijavite se ponovo u Vindex. Predmeti se ne prikazuju dok sesija ne bude obnovljena."],
    "greska-sesije": ["Sesija nije mogla da se pročita", "Prijavite se ponovo u Vindex. Predmeti se ne prikazuju."],
    "nepovezano": ["Živi izvor podataka nije povezan", "Predmeti se ne prikazuju dok se ne učitaju sa servera. Primeri se u ovom režimu ne prikazuju."],
    "greska": ["Predmeti nisu učitani", "Došlo je do greške pri učitavanju. Ovo nije prazna lista."],
  };

  /* Svaka klasa greške ima SVOJE stanje. Nijedna ne kaže „nema predmeta“:
   * neuspelo čitanje nije prazna kancelarija. */
  var STANJE_GRESKE = {
    AUTH_REQUIRED: ["greska-prijava", "Prijava više nije važeća", "Server nije prihvatio sesiju. Prijavite se ponovo u Vindex; predmeti se do tada ne prikazuju."],
    FORBIDDEN: ["greska-pristup", "Nemate pristup predmetima", "Server je odbio pristup za ovaj nalog. Predmeti se ne prikazuju."],
    NOT_FOUND: ["greska-servis", "Servis za predmete nije pronađen", "Server nije pronašao listu predmeta. Predmeti nisu učitani."],
    RATE_LIMITED: ["greska-ogranicenje", "Previše zahteva", "Server je privremeno ograničio zahteve. Predmeti nisu učitani; pokušajte ponovo malo kasnije."],
    SERVER_ERROR: ["greska-server", "Server trenutno ne odgovara ispravno", "Predmeti nisu učitani zbog greške na serveru. Ovo nije prazna lista."],
    HTTP_ERROR: ["greska-server", "Predmeti nisu učitani", "Server je vratio neočekivan odgovor. Ovo nije prazna lista."],
    NETWORK_ERROR: ["greska-mreza", "Server nije dostupan", "Veza sa serverom nije uspostavljena. Predmeti nisu učitani; ovo nije prazna lista."],
    INVALID_RESPONSE: ["greska-odgovor", "Odgovor servera nije ispravan", "Podaci nisu prikazani jer odgovor nije mogao pouzdano da se pročita."],
    INCONSISTENT: ["greska-nedosledno", "Lista se promenila tokom učitavanja", "Predmeti nisu prikazani da ne bi bili prikazani nepotpuno. Osvežite stranicu."],
    CONFIG_ERROR: ["greska-konfiguracija", "Greška u podešavanju zahteva", "Zahtev nije poslat. Predmeti se ne prikazuju."],
  };

  function sekundi(ra) { var n = Number(ra); return Number.isFinite(n) && n > 0 && n < 86400 ? Math.ceil(n) : 0; }

  function prikaziLive(v) {
    if (v.vrsta === "podaci") {
      postaviPredmete(v.predmeti || []);
      izvor = { stanje: "podaci", naslov: "", tekst: "", ukupno: v.ukupno };
    } else {
      postaviPredmete([]);
      stanje.upit = "";
      $("pretraga").value = "";
      if (v.vrsta === "greska") {
        var g = (v.greska && STANJE_GRESKE[v.greska.kod]) || ["greska", TEKST_STANJA["greska"][0], TEKST_STANJA["greska"][1]];
        var tekstG = g[2];
        var za = v.greska && v.greska.kod === "RATE_LIMITED" ? sekundi(v.greska.retryAfter) : 0;
        if (za) tekstG = "Server je privremeno ograničio zahteve. Predmeti nisu učitani; pokušajte ponovo za " + za + " s.";
        izvor = { stanje: g[0], naslov: g[1], tekst: tekstG };
      } else {
        var t = TEKST_STANJA[v.vrsta] || TEKST_STANJA["greska"];
        izvor = { stanje: v.vrsta, naslov: t[0], tekst: t[1] };
      }
    }
    osvezi();
    prikaziA1Predaju();
  }

  /* ── Panel: zahteva pažnju ─────────────────────────────────────────── */
  function kadaTekst(s) {
    var d = razlikaDana(s.kada);
    if (s.primljen) return { t: "Primljeno " + kratak(s.kada), blizu: false };
    var t = d === 0 ? "Danas" : d === 1 ? "Sutra" : "Za " + d + " " + oblik(d, "dan", "dana", "dana");
    t += " · " + kratak(s.kada) + (s.vreme ? " " + s.vreme : "");
    return { t: t, blizu: d <= 2 };
  }

  var NAJVISE_STAVKI = 5;

  function prikaziPanel() {
    var sve = demo.paznja.slice().sort(function (a, b) {
      return a.kada < b.kada ? -1 : a.kada > b.kada ? 1 : kolator.compare(a.broj, b.broj);
    });
    var stavke = sve.slice(0, NAJVISE_STAVKI);
    var ol = $("attention");
    ol.replaceChildren();
    stavke.forEach(function (s) {
      var li = el("li", "att");
      var top = el("div", "att__top");
      var k = kadaTekst(s);
      var when = el("time", "att__when" + (k.blizu ? " att__when--soon" : ""), k.t);
      when.dateTime = s.kada;
      top.append(el("span", "att__kind", s.vrsta), when);
      var a = el("a", "att__title", s.naslov);
      a.href = "#"; a.dataset.akcija = "stavka";
      var c = el("span", "att__case");
      c.append(el("span", "no", s.broj), " · " + s.predmet);
      li.append(top, a, c);
      ol.append(li);
    });
    ol.hidden = stavke.length === 0;
    $("attention-empty").hidden = stavke.length !== 0;
    /* Bez odredišta „Prikaži sve“ u prototipu: samo pošteno kažemo da ih ima više. */
    var vise = sve.length - stavke.length;
    $("attention-more").hidden = vise <= 0;
    $("attention-more").textContent = vise > 0 ? "Prikazano " + stavke.length + " od " + sve.length + ", po datumu." : "";
    $("panel-toggle-count").textContent = sve.length ? String(sve.length) : "";
    $("demo-date").textContent = "Referentni demo datum: " + datum(demo.danas);
  }

  /* Van DEMO režima panel ne prikazuje nijednu stavku: demo obaveze uz stvarne
   * predmete bile bi izmišljene pravne obaveze. Ne tvrdi ni „nema obaveza“. */
  function prikaziPanelNepovezan() {
    $("attention").replaceChildren();
    $("attention").hidden = true;
    $("attention-empty").hidden = false;
    $("attention-empty").dataset.stanje = "nepovezano";
    document.querySelector("#attention-empty .panel__empty-title").textContent = "Ovaj deo još nije povezan u ovom pregledu.";
    document.querySelector("#attention-empty .panel__empty-text").textContent = "Rokove i obaveze proverite u spisima predmeta.";
    $("attention-more").hidden = true;
    $("attention-more").textContent = "";
    $("panel-toggle-count").textContent = "";
    $("demo-date").textContent = "";
  }

  /* ── Detalj predmeta (LIVE, samo čitanje) ──────────────────────────────
   * Ruta je u hash-u: #/predmeti/<id> i #/predmeti/<id>/dokumenti. Radi isto
   * pod /v2/preview/ i pod /app; Back, osvežavanje i direktan link rade bez
   * serverske rute. Token nikad nije u adresi. Svaki drugi hash (npr. #glavni)
   * je registar. Sav sadržaj se upisuje kao tekst. */
  function adresaPredmeta(id, odeljak) {
    return "#/predmeti/" + encodeURIComponent(id) + (odeljak === "dokumenti" ? "/dokumenti" : odeljak === "rad" ? "/rad" : odeljak === "pitanje" ? "/pitanje" : odeljak === "nacrt" ? "/nacrt" : odeljak === "naplata" ? "/naplata" : odeljak === "prijem" ? "/prijem" : odeljak === "analiza" ? "/analiza" : "");
  }
  function rutaIzAdrese() {
    /* NS005: radni pogledi bez id-a predmeta imaju prednost nad #/predmeti/<id>. */
    if (/^#\/predmeti\/nov\/?$/.test(location.hash)) return { pogled: "nov" };
    if (/^#\/pretraga\/?$/.test(location.hash)) return { pogled: "pretraga" };
    if (/^#\/znanje\/?$/.test(location.hash)) return { pogled: "znanje" };
    if (/^#\/kancelarija\/?$/.test(location.hash)) return { pogled: "kancelarija" };
    var mpn = /^#\/podesavanja(?:\/([a-z]{1,20}))?\/?$/.exec(location.hash);
    if (mpn) return { pogled: "podesavanja", sekcija: mpn[1] || null };
    if (/^#\/danas\/?$/.test(location.hash)) return { pogled: "danas" };
    var bn=/^#\/obavestenja\/(uredjaj\/)?([0-9a-f-]{36})\/?$/.exec(location.hash);
    if(bn)return {pogled:"officeNotice",id:bn[1]?null:bn[2],matter:bn[1]?bn[2]:null};
    var mp = /^#\/pripremljeno\/([0-9a-fA-F-]{36})\/?$/.exec(location.hash);
    if (mp) return { pogled: "pripremljeno", id: mp[1] };
    var directDraft=/^#\/predmeti\/([^\/?#]+)\/nacrt\/([0-9a-fA-F-]{36})\/?$/.exec(location.hash);
    if(directDraft){try{return {id:decodeURIComponent(directDraft[1]),odeljak:'nacrt',staging_id:directDraft[2]};}catch(e){return null;}}
    var m = /^#\/predmeti\/([^\/?#]*)(\/dokumenti|\/rad|\/pitanje|\/nacrt|\/naplata|\/prijem|\/analiza)?\/?$/.exec(location.hash);
    if (!m) return null;
    var id;
    try { id = decodeURIComponent(m[1]); } catch (e) { id = ""; }
    return { id: id, odeljak: m[2] === "/dokumenti" ? "dokumenti" : m[2] === "/rad" ? "rad" : m[2] === "/pitanje" ? "pitanje" : m[2] === "/nacrt" ? "nacrt" : m[2] === "/naplata" ? "naplata" : m[2] === "/prijem" ? "prijem" : m[2] === "/analiza" ? "analiza" : "pregled" };
  }

  var NAZIV_STATUSA = { aktivan: "Aktivan", cekanje: "Na čekanju", zatvoren: "Zatvoren", arhiviran: "Arhiviran" };
  var brojFormat = new Intl.NumberFormat("sr-Latn-RS", { maximumFractionDigits: 2 });
  var STANJE_PREDMETA = {
    "ucitavanje": ["Učitavanje predmeta…", "Podaci predmeta se učitavaju sa servera."],
    "bez-prijave": TEKST_STANJA["bez-prijave"],
    "istekla": TEKST_STANJA["istekla"],
    "greska-sesije": TEKST_STANJA["greska-sesije"],
  };
  /* 403 i 404 daju ISTU poruku: spolja se ne razlikuje tuđ od nepostojećeg predmeta. */
  var GRESKA_PREDMETA = {
    NOT_FOUND: ["Predmet nije dostupan", "Predmet ne postoji ili nemate pristup. Podaci se ne prikazuju."],
    FORBIDDEN: ["Predmet nije dostupan", "Predmet ne postoji ili nemate pristup. Podaci se ne prikazuju."],
    AUTH_REQUIRED: ["Prijava više nije važeća", "Server nije prihvatio sesiju. Prijavite se ponovo u Vindex."],
    RATE_LIMITED: ["Previše zahteva", "Server je privremeno ograničio zahteve. Pokušajte ponovo malo kasnije."],
    SERVER_ERROR: ["Predmet nije učitan", "Greška na serveru. Podaci predmeta se ne prikazuju."],
    HTTP_ERROR: ["Predmet nije učitan", "Server je vratio neočekivan odgovor. Podaci se ne prikazuju."],
    NETWORK_ERROR: ["Server nije dostupan", "Veza sa serverom nije uspostavljena. Predmet nije učitan."],
    INVALID_RESPONSE: ["Odgovor servera nije ispravan", "Podaci nisu prikazani jer odgovor nije mogao pouzdano da se pročita."],
  };
  var GRESKA_DOKUMENTA = {
    NOT_FOUND: "Dokument nije dostupan za pregled.",
    FORBIDDEN: "Dokument nije dostupan za pregled.",
    AUTH_REQUIRED: "Server nije prihvatio sesiju. Tekst dokumenta se ne prikazuje.",
    RATE_LIMITED: "Server je privremeno ograničio zahteve. Pokušajte ponovo malo kasnije.",
    NETWORK_ERROR: "Server nije dostupan. Tekst dokumenta nije učitan.",
    INVALID_RESPONSE: "Odgovor servera nije ispravan. Tekst se ne prikazuje.",
  };

  var detalj = null, ruta = null, detaljPodaci = null, izabraniDok = null, radPredmeta = null, klijentiPredmeta = null, rocistaPredmeta = null, pitanjePredmeta = null, agentiPredmeta = null, dokazUnos = null, zastarelost = null, zadaciPredmeta = null, nacrtPredmeta = null, naplataPredmeta = null, prijemPredmeta = null, analizaPredmeta = null, ziviPregled = null, cekaDokument = null, beniTarget=null;
  /* Samo za proveru: šta ekran detalja drži u memoriji. */
  window.__vxDetaljUMemoriji = function () {
    return { predmet: detaljPodaci ? detaljPodaci.predmet.id : null, dokumenata: detaljPodaci ? detaljPodaci.dokumenti.length : 0,
             tekst: $("dok-tekst").textContent.length };
  };

  function cinjenica(dl, naziv, vrednost) {
    if (vrednost === null || vrednost === undefined || vrednost === "") return;
    dl.append(el("dt", null, naziv), el("dd", null, String(vrednost)));
  }
  function nazivStatusa(s) { return Object.prototype.hasOwnProperty.call(NAZIV_STATUSA, s) ? NAZIV_STATUSA[s] : s; }

  function ocistiDokument() {
    izabraniDok = null;
    $("dok-sadrzaj").hidden = true;
    $("dok-uputstvo").hidden = false;
    $("dok-naslov").textContent = "";
    $("dok-cinjenice").replaceChildren();
    $("dok-stanje").hidden = true; $("dok-stanje").textContent = ""; delete $("dok-stanje").dataset.stanje;
    $("dok-tekst").hidden = true; $("dok-tekst").textContent = "";
    $("odeljak-dokumenti").classList.remove("is-doc-open");
    $("dok-nazad").hidden = true;
    document.querySelectorAll("#dok-lista .docs__item").forEach(function (b) { b.removeAttribute("aria-current"); });
  }

  function ocistiPredmet() {
    detaljPodaci = null;
    spisGeneracija++; if (spisAbort) spisAbort.abort();
    if ($("spis-output10")) $("spis-output10").remove();
    if ($("predmet-izvori-upozorenje")) $("predmet-izvori-upozorenje").remove();
    if ($("iz-poruka")) izvestajPoruka(null);
    $("predmet-naslov").textContent = "";
    $("predmet-ref").replaceChildren();
    $("predmet-cinjenice").replaceChildren();
    $("predmet-klijenti").replaceChildren();
    $("predmet-klijenti-blok").hidden = true;
    $("predmet-klijenti-prazno").hidden = true;
    if (klijentiPredmeta) klijentiPredmeta.ocisti();
    $("dok-lista").replaceChildren();
    $("dok-prazno").hidden = true;
    $("dok-broj").textContent = "";
    $("predmet-odeljci").hidden = true;
    $("odeljak-pregled").hidden = true;
    $("odeljak-rad").hidden = true;
    $("odeljak-pitanje").hidden = true;
    $("odeljak-nacrt").hidden = true;
    $("odeljak-naplata").hidden = true;
    $("odeljak-prijem").hidden = true;
    $("odeljak-analiza").hidden = true;
    $("odeljak-dokumenti").hidden = true;
    $("predmet-stanje").hidden = true;
    if (radPredmeta) radPredmeta.ocisti();
    if (rocistaPredmeta) rocistaPredmeta.ocisti();
    $("predmet-prijava").hidden = true;
    ocistiDokument();
  }

  function prikaziStanjePredmeta(naslov, tekst, oznaka) {
    ocistiPredmet();
    $("predmet-stanje").hidden = false;
    $("predmet-stanje").dataset.stanje = oznaka;
    $("predmet-stanje-naslov").textContent = naslov;
    $("predmet-stanje-tekst").textContent = tekst;
    linkPrijave("predmet-prijava", oznaka);
  }

  function prikaziOdeljak() {
    if (!ruta || !detaljPodaci) return;
    var o = ruta.odeljak;
    if (o === "rad" && rocistaPredmeta) rocistaPredmeta.aktiviraj();
    if (o === "rad" && zastarelost) zastarelost.aktiviraj();
    if (o === "rad" && zadaciPredmeta) zadaciPredmeta.aktiviraj();
    $("odeljak-pregled").hidden = o !== "pregled";
    $("odeljak-rad").hidden = o !== "rad";
    $("odeljak-pitanje").hidden = o !== "pitanje";
    $("odeljak-nacrt").hidden = o !== "nacrt";
    $("odeljak-naplata").hidden = o !== "naplata";
    $("odeljak-prijem").hidden = o !== "prijem";
    $("odeljak-analiza").hidden = o !== "analiza";
    $("odeljak-dokumenti").hidden = o !== "dokumenti";
    if (o === "analiza" && analizaPredmeta) analizaPredmeta.aktiviraj();
    if (o === "pregled" && ziviPregled) ziviPregled.aktiviraj();
    /* NS006: „Izvor" iz Analize otvara Dokumente sa izabranim dokumentom (isti predmet, već učitan). */
    if (o === "dokumenti" && cekaDokument) { var _dok = cekaDokument; cekaDokument = null; izaberiDokument(_dok); }
    if (o === "nacrt" && nacrtPredmeta) nacrtPredmeta.aktiviraj();
    if(o==='nacrt'&&ruta.staging_id&&!ruta.stagingOpened&&nacrtPredmeta&&detaljPodaci.predmet.id===ruta.id){
      ruta.stagingOpened=true;nacrtPredmeta.beniOtvori(ruta.id,ruta.staging_id);
    }
    if (o === "pitanje" && agentiPredmeta) agentiPredmeta.aktiviraj();
    if (o === "naplata" && naplataPredmeta) naplataPredmeta.aktiviraj();
    ["pregled", "analiza", "rad", "pitanje", "nacrt", "naplata", "dokumenti", "prijem"].forEach(function (x) {
      var tab = $("tab-" + x);
      tab.href = adresaPredmeta(ruta.id, x);
      if (x === o) tab.setAttribute("aria-current", "page"); else tab.removeAttribute("aria-current");
    });
  }

  /* N6: izveštaj o predmetu (GET /api/predmeti/{id}/pdf-export — vlasnik iz tokena). */
  var izvestajZauzet = false;
  function izvestajPoruka(st, t) { var n = $("iz-poruka"); if (!st) { n.hidden = true; n.textContent = ""; return; } n.hidden = false; n.dataset.stanje = st; n.textContent = t; }
  async function preuzmiIzvestaj() {
    if (izvestajZauzet || !detaljPodaci || !detaljPodaci.predmet) return;
    var id = detaljPodaci.predmet.id;
    izvestajZauzet = true; $("iz-pdf").disabled = true; izvestajPoruka("ucitavanje", "Pravljenje izveštaja…");
    var r = await window.VxApi.preuzmi("/api/predmeti/" + encodeURIComponent(id) + "/pdf-export", { metod: "GET", token: window.VxSesija.token(), tip: "application/pdf" });
    izvestajZauzet = false; $("iz-pdf").disabled = false;
    if (!detaljPodaci || !detaljPodaci.predmet || detaljPodaci.predmet.id !== id) return;
    if (!r.ok) { izvestajPoruka("greska", r.greska.kod === "AUTH_REQUIRED" ? "Prijava je istekla. Izveštaj nije preuzet." : "Izveštaj nije napravljen (" + r.greska.kod + "). Fajl nije preuzet."); return; }
    var url = URL.createObjectURL(r.blob), a = document.createElement("a");
    a.href = url; a.download = r.ime || "vindex-predmet.pdf"; document.body.append(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 10000);
    izvestajPoruka("uspeh", "Izveštaj „" + (r.ime || "vindex-predmet.pdf") + "“ je preuzet.");
  }

  var spisGeneracija = 0, spisAbort = null;
  async function pripremiSpis(id) {
    var gen = spisGeneracija; spisAbort = new AbortController(); var signal = spisAbort.signal;
    var box = el("section", "notice"); box.id = "spis-output10";
    var state = el("p", "field__help", "Provera potpunog izvoza…"); state.setAttribute("role", "status");
    box.append(state); $("iz-pdf").parentElement.after(box);
    var path = "/api/export/predmet/" + encodeURIComponent(id);
    var r = await window.VxApi.get(path, {token:window.VxSesija.token(), signal:signal});
    if (signal.aborted || gen !== spisGeneracija || !detaljPodaci || detaljPodaci.predmet.id !== id) return;
    if (r.ok && r.podaci.enabled === false) {box.remove();return;}
    if (!r.ok || r.podaci.enabled !== true || r.podaci.complete !== true || r.podaci.scope_version !== "complete_authorized_case_v2" || !/^[0-9a-f]{64}$/.test(r.podaci.snapshot || "")) {
      state.textContent = "Potpun izvoz nije dostupan. Originali i pregled spisa moraju biti potvrđeni.";return;
    }
    var snapshot = r.podaci.snapshot;
    state.textContent = "Proveren je dozvoljeni obuhvat ovog spisa: originali, sačuvani rezultati i verzije, odluke i povezana istorija. Manifest navodi sadržaj i zaštićene kategorije izvan obuhvata. Nedostajući obavezni original zaustavlja izvoz. Ništa se ne šalje.";
    var button = el("button", "text-btn text-btn--line", "Preuzmi spis sa originalima"); button.type = "button";box.append(button);
    button.addEventListener("click", async function () {
      button.disabled = true;state.textContent = "Priprema i provera originala…";
      var file = await window.VxApi.preuzmi(path, {token:window.VxSesija.token(),telo:{snapshot:snapshot},tip:"application/zip",signal:signal});
      if (signal.aborted || gen !== spisGeneracija || !detaljPodaci || detaljPodaci.predmet.id !== id) return;
      if (!file.ok) {state.textContent = "Izvoz nije dovršen. Osvežite predmet i proverite dostupnost originala. Nema potvrde potpunog izvoza.";return;}
      try {
        // Fetch decodes HTTP gzip. Content-Length describes the encoded wire
        // representation (and may be absent for streaming), not ZIP bytes.
        if (!/^[0-9a-f]{64}$/.test(file.archiveSha256 || "") || !/^[1-9][0-9]*$/.test(file.archiveBytes || "") || Number(file.archiveBytes) !== file.blob.size) throw Error("incomplete");
        var digest = await crypto.subtle.digest("SHA-256", await file.blob.arrayBuffer());
        var hash = Array.from(new Uint8Array(digest)).map(function(x){return x.toString(16).padStart(2,"0");}).join("");
        if (hash !== file.archiveSha256) throw Error("integrity");
        if (signal.aborted || gen !== spisGeneracija) return;
        var url = URL.createObjectURL(file.blob), a = document.createElement("a");
        a.href=url;a.download=file.ime || "Spis.zip";document.body.append(a);a.click();a.remove();
        setTimeout(function(){URL.revokeObjectURL(url);},1000);
        state.textContent="Arhiva je proverena i predata pregledaču za preuzimanje. Manifest opisuje njen obuhvat.";
      } catch (error) {state.textContent="Arhiva nije primljena cela ili integritet nije potvrđen. Fajl nije preuzet.";}
      button.disabled=false;
    });
  }

  function prikaziPredmetPodatke(v) {
    ocistiPredmet();
    detaljPodaci = { predmet: v.predmet, dokumenti: v.dokumenti };
    var p = v.predmet;
    pripremiSpis(p.id);
    if (v.dokumentiDostupni === false) {
      var warning = el("p", "notice", "Dokumenti i aktuelnost izvora trenutno nisu dostupni. Sačuvani nacrti ostaju dostupni za pregled. Ovo nije potvrda da predmet nema dokumenata.");
      warning.id = "predmet-izvori-upozorenje"; warning.setAttribute("role", "status");
      $("predmet-ref").after(warning);
    }
    $("predmet-naslov").textContent = p.naziv || "Predmet bez naziva";
    var ref = $("predmet-ref");
    if (p.broj) ref.append(el("span", "ref__no", p.broj));
    if (p.status) {
      var poznat = Object.prototype.hasOwnProperty.call(NAZIV_STATUSA, p.status);
      ref.append(el("span", poznat ? "state state--" + p.status : "state", nazivStatusa(p.status)));
    }
    var dl = $("predmet-cinjenice");
    cinjenica(dl, "Broj predmeta", p.broj);
    cinjenica(dl, "Sud / organ", p.sud);
    cinjenica(dl, "Vrsta", window.VxNazivi.vrstaPredmeta(p.tip));
    cinjenica(dl, "Postupak", p.postupak ? window.VxNazivi.vrstaPredmeta(p.postupak) : "");
    cinjenica(dl, "Oblast", p.oblast); cinjenica(dl, "Zahtev", p.zahtev); cinjenica(dl, "Faza", p.faza);
    cinjenica(dl, "Naša stranka", p.nasaStranka);
    cinjenica(dl, "Uloga naše stranke", p.nasaUloga ? window.VxNazivi.ulogaStranke(p.nasaUloga) : "");
    var drugaUloga = p.postupak && p.postupak !== "parnica";
    cinjenica(dl, drugaUloga ? "Tužilac — uloga za pregled" : "Tužilac", p.tuzilac);
    cinjenica(dl, drugaUloga ? "Tuženi — uloga za pregled" : "Tuženi", p.tuzeni);
    cinjenica(dl, "Vrednost spora", p.vrednost !== null ? brojFormat.format(p.vrednost) + " RSD" : "");
    cinjenica(dl, "Otvoren", p.otvoren ? datum(p.otvoren) : "");
    cinjenica(dl, "Poslednja izmena", p.izmenjeno ? datum(p.izmenjeno) : "");
    v.klijenti.forEach(function (k) {
      var li = el("li", "people__item");
      li.append(el("span", "people__name", k.naziv));
      var meta = [k.firma, k.uloga].filter(Boolean).join(" · ");
      if (meta) li.append(el("span", "people__meta", meta));
      $("predmet-klijenti").append(li);
    });
    /* NS005: blok je uvek vidljiv (vezivanje); `klijenti_linked` je obavezan niz,
     * pa je prazan niz istinito „nijedan klijent". */
    $("predmet-klijenti-prazno").hidden = v.klijenti.length !== 0;
    $("predmet-klijenti-blok").hidden = false;
    if (klijentiPredmeta) klijentiPredmeta.postavi(v.predmet);
    $("dok-broj").textContent = v.dokumentiDostupni === false ? "?" : String(v.dokumenti.length);
    var lista = $("dok-lista");
    v.dokumenti.forEach(function (d) {
      var li = el("li");
      var b = el("button", "docs__item");
      b.type = "button"; b.dataset.dok = d.id;
      b.append(el("span", "docs__name", d.naziv || "Dokument bez naziva"));
      var meta = [window.VxNazivi.vrstaDokumenta(d.tip), d.datum ? datum(d.datum) : ""].filter(Boolean).join(" · ");
      if (meta) b.append(el("span", "docs__meta", meta));
      li.append(b); lista.append(li);
    });
    $("dok-prazno").querySelector("h2").textContent = v.dokumentiDostupni === false ? "Dokumenti trenutno nisu dostupni" : "Predmet nema dokumenata";
    $("dok-prazno").querySelector("p").textContent = v.dokumentiDostupni === false ? "Lista nije učitana. Sačuvane nacrte možete pregledati u odeljku Nacrt podneska." : "Dokumenti dodati u predmet pojaviće se ovde.";
    $("dok-prazno").hidden = v.dokumenti.length !== 0;
    $("predmet-odeljci").hidden = false;
    if (radPredmeta) radPredmeta.postavi(v);
    if (rocistaPredmeta) rocistaPredmeta.postavi(v.predmet, !!ruta && ruta.odeljak === "rad");
    if (pitanjePredmeta) pitanjePredmeta.postavi(v.predmet);
    if (agentiPredmeta) agentiPredmeta.postavi(v.predmet, !!ruta && ruta.odeljak === "pitanje");
    if (nacrtPredmeta) nacrtPredmeta.postavi(v.predmet, !!ruta && ruta.odeljak === "nacrt");
    if (naplataPredmeta) naplataPredmeta.postavi(v.predmet, !!ruta && ruta.odeljak === "naplata");
    if (prijemPredmeta) prijemPredmeta.postavi(v.predmet);
    if (analizaPredmeta) analizaPredmeta.postavi(v.predmet, !!ruta && ruta.odeljak === "analiza");
    if (dokazUnos) dokazUnos.postavi(v.predmet);
    if (zadaciPredmeta) zadaciPredmeta.postavi(v.predmet, !!ruta && ruta.odeljak === "rad");
    if (ziviPregled) ziviPregled.postavi(v.predmet, !!ruta && ruta.odeljak === "pregled");
    prikaziOdeljak();
    pripremiA1ZaPredmet(v.predmet);
    if(beniTarget&&beniTarget.predmet_id===v.predmet.id&&beniTarget.actor===window.VxSesija.stanje().korisnik){var bt=beniTarget;beniTarget=null;if(bt.kind==='source'){cekaDokument=bt.document_id;prikaziOdeljak();}else nacrtPredmeta.beniOtvori(bt.predmet_id,bt.target_id);}
  }

  function prikaziDokumentStanje(v) {
    if (!detaljPodaci || v.dokId !== izabraniDok) return;
    var st = $("dok-stanje");
    $("dok-tekst").hidden = true; $("dok-tekst").textContent = "";
    st.hidden = false; st.dataset.stanje = v.stanje === "greska" ? "greska" : v.stanje;
    st.textContent = v.stanje === "ucitavanje" ? "Učitavanje teksta dokumenta…"
      : (GRESKA_DOKUMENTA[v.greska && v.greska.kod] || "Tekst dokumenta nije učitan zbog greške na serveru.");
  }

  function prikaziDokumentTekst(v) {
    if (!detaljPodaci || v.dokId !== izabraniDok) return;
    var st = $("dok-stanje");
    if (!v.dostupan) {
      st.hidden = false; st.dataset.stanje = "bez-teksta";
      st.textContent = "Tekst ovog dokumenta nije izdvojen, pa ne može da se prikaže u ovom pregledu.";
      $("dok-tekst").hidden = true; $("dok-tekst").textContent = "";
      return;
    }
    st.hidden = true; st.textContent = ""; delete st.dataset.stanje;
    $("dok-tekst").textContent = v.tekst;
    $("dok-tekst").hidden = false;
  }

  /* QA-02: advokat menja vrstu JEDNOG dokumenta u predmetu (POST /api/evidence/predmeti/{p}/dokumenti/{d}/vrsta).
   * Šifre su shared/intake_classify.py::DOCUMENT_TYPES (tests/test_qa02_rucna_vrsta.py proverava da su iste).
   * Šalje se i vrsta koju je advokat video: ako je u međuvremenu promenjena, server odbija (409). */
  var VRSTE_IZBOR = ["lawsuit", "response", "appeal", "judgment", "contract", "invoice", "power_of_attorney", "evidence",
    "email", "court_decision", "enforcement", "legal_opinion", "other"];
  var porukaVrste = null;   // {dok, stanje, tekst} — preživljava ponovno učitavanje predmeta posle čuvanja

  function izmenaVrste(dl, d) {
    var dd = el("dd", "intake__fix");
    var sel = el("select", "field__input");
    sel.id = "dok-vrsta-izbor";
    sel.setAttribute("aria-label", "Nova vrsta dokumenta");
    VRSTE_IZBOR.forEach(function (v) { var op = el("option", null, window.VxNazivi.vrstaDokumenta(v)); op.value = v; sel.append(op); });
    if (VRSTE_IZBOR.indexOf(d.tip) >= 0) sel.value = d.tip;
    var b = el("button", "text-btn text-btn--line", "Sačuvaj vrstu"); b.type = "button"; b.id = "dok-vrsta-sacuvaj";
    var por = el("p", "notice"); por.id = "dok-vrsta-poruka"; por.setAttribute("role", "status"); por.hidden = true;
    function javi(stanje, t) { por.hidden = false; por.dataset.stanje = stanje; por.textContent = t; }
    if (porukaVrste && porukaVrste.dok === d.id) { javi(porukaVrste.stanje, porukaVrste.tekst); porukaVrste = null; }
    b.addEventListener("click", async function () {
      var vrsta = sel.value, pid = detaljPodaci && detaljPodaci.predmet.id;
      if (!pid || b.disabled) return;
      if (vrsta === d.tip) { javi("greska", "Izaberite drugu vrstu dokumenta."); sel.focus(); return; }
      b.disabled = true; sel.disabled = true; javi("ucitavanje", "Čuvanje vrste dokumenta…");
      var r = await window.VxApi.send("/api/evidence/predmeti/" + encodeURIComponent(pid) + "/dokumenti/" + encodeURIComponent(d.id) + "/vrsta", {
        telo: { vrsta: vrsta, prethodna: d.tip || null }, token: window.VxSesija.token(),
        oblik: function (x) { return x.ok === true && typeof x.vrsta === "string"; } });
      if (!detaljPodaci || detaljPodaci.predmet.id !== pid || izabraniDok !== d.id) return;
      var g = r.greska || {};
      porukaVrste = { dok: d.id,
        stanje: r.ok ? "uspeh" : (g.ishodNepoznat ? "nepoznato" : "greska"),
        tekst: r.ok ? "Vrsta dokumenta je sačuvana: " + window.VxNazivi.vrstaDokumenta(vrsta) + "."
          : g.ishodNepoznat ? "Ishod nije poznat. Prikaz je ponovo učitan — proverite vrstu dokumenta."
          : g.kod === "CONFLICT" ? "Vrsta nije promenjena: u međuvremenu je promenjena. Prikaz je ponovo učitan — proverite vrstu."
          : g.kod === "NOT_FOUND" ? "Dokument nije dostupan. Vrsta nije promenjena."
          : "Server je odbio zahtev. Vrsta nije promenjena." };
      cekaDokument = d.id;
      detalj.osvezi();
    });
    dd.append(sel, b, por);
    dl.append(el("dt", null, "Promena vrste"), dd);
  }

  function izaberiDokument(id) {
    if (!detaljPodaci) return;
    var d = detaljPodaci.dokumenti.find(function (x) { return x.id === id; });
    if (!d) return;
    ocistiDokument();
    izabraniDok = id;
    document.querySelectorAll("#dok-lista .docs__item").forEach(function (b) {
      if (b.dataset.dok === id) b.setAttribute("aria-current", "true"); else b.removeAttribute("aria-current");
    });
    $("dok-uputstvo").hidden = true;
    $("dok-sadrzaj").hidden = false;
    $("dok-naslov").textContent = d.naziv || "Dokument bez naziva";
    var dl = $("dok-cinjenice");
    cinjenica(dl, "Vrsta dokumenta", window.VxNazivi.vrstaDokumenta(d.tip));
    izmenaVrste(dl, d);
    cinjenica(dl, "Dodat", d.datum ? datum(d.datum) : "");
    cinjenica(dl, "Veličina", d.velicinaKb !== null ? brojFormat.format(d.velicinaKb) + " KB" : "");
    cinjenica(dl, "Redni broj", d.redniBroj);
    $("odeljak-dokumenti").classList.add("is-doc-open");
    $("dok-nazad").hidden = false;
    $("dok-naslov").focus();
    detalj.otvoriDokument(id);
  }

  function prikaziDetalj(v) {
    if (v.vrsta === "predmet-ocisti") { ocistiPredmet(); if (pitanjePredmeta) pitanjePredmeta.ocisti(); if (agentiPredmeta) agentiPredmeta.ocisti(); if (dokazUnos) dokazUnos.ocisti(); if (zastarelost) zastarelost.ocisti(); if (zadaciPredmeta) zadaciPredmeta.ocisti(); if (nacrtPredmeta) nacrtPredmeta.ocisti(); if (naplataPredmeta) naplataPredmeta.ocisti(); if (prijemPredmeta) prijemPredmeta.ocisti(); if (analizaPredmeta) analizaPredmeta.ocisti(); if (ziviPregled) ziviPregled.ocisti(); cekaDokument = null; return; }
    if (v.vrsta === "dokument-ocisti") { ocistiDokument(); return; }
    if (v.vrsta === "predmet") { prikaziPredmetPodatke(v); return; }
    if (v.vrsta === "dokument-stanje") { prikaziDokumentStanje(v); return; }
    if (v.vrsta === "dokument") { prikaziDokumentTekst(v); return; }
    if (v.stanje === "greska") {
      var g = GRESKA_PREDMETA[v.greska && v.greska.kod] || GRESKA_PREDMETA.SERVER_ERROR;
      var neuspeoA1 = a1Predaja.naCekanju && ruta && a1Predaja.naCekanju.predmetId === ruta.id;
      if (neuspeoA1) odbaciA1Predaju();
      prikaziStanjePredmeta(g[0], g[1] + (neuspeoA1 ? " Fajlovi nisu poslati; pristup izabranom predmetu nije potvrđen." : ""),
        "greska-" + String((v.greska && v.greska.kod) || "nepoznato").toLowerCase());
    } else {
      var t = STANJE_PREDMETA[v.stanje] || GRESKA_PREDMETA.SERVER_ERROR;
      prikaziStanjePredmeta(t[0], t[1], v.stanje);
    }
  }

  var novPredmet = null, pretraga = null, znanje = null, kancelarija = null, podesavanja = null, danas = null, pogledRada = null, pripremljeno = null, pripremljenoPogled = null, officeNotice=null, officeNoticePogled=null;
  /* Radni pogledi bez predmeta: id sekcije + kontroler (otvori/zatvori). */
  function pogledi() { return { nov: ["nov-predmet", novPredmet], pretraga: ["pretraga-pogled", pretraga], znanje: ["znanje-pogled", znanje], kancelarija: ["kancelarija-pogled", kancelarija], podesavanja: ["podesavanja-pogled", podesavanja], danas: ["danas-pogled", danas], pripremljeno: ["pripremljeno-pogled", pripremljenoPogled],officeNotice:["office-notice-pogled",officeNoticePogled] }; }
  /* Aktivna stavka navigacije prati pogled (Znanje ili Predmeti). */
  function uskladiNavigaciju() {
    var stavke = { znanje: '.sidenav__item[href="#/znanje"]', kancelarija: '.sidenav__item[href="#/kancelarija"]', podesavanja: '.sidenav__item[href="#/podesavanja"]', danas: '.sidenav__item[href="#/danas"]' };
    var modul = Object.prototype.hasOwnProperty.call(stavke, pogledRada) ? pogledRada : null;
    Object.keys(stavke).forEach(function (m) {
      var a = document.querySelector(stavke[m]);
      if (a) { if (m === modul) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); }
    });
    var pr = document.querySelector('.sidenav__item[href="#glavni"]');
    if (pr) { if (modul) pr.removeAttribute("aria-current"); else pr.setAttribute("aria-current", "page"); }
  }
  function zatvoriPogledRada() {
    var p = pogledRada && pogledi()[pogledRada];
    if (p) { p[1].zatvori(); $(p[0]).hidden = true; }
    pogledRada = null;
  }

  function primeniRutu() {
    var r = rutaIzAdrese();
    if (r && r.pogled) {
      if (ruta) { ruta = null; detalj.zatvori(); $("predmet").hidden = true; }
      if (pogledRada === "officeNotice" && r.pogled === "officeNotice") { officeNoticePogled.otvori();return; }
      if (pogledRada === r.pogled && r.pogled !== "pripremljeno") {
        if (r.pogled === "podesavanja") podesavanja.sekcija(r.sekcija);
        return;
      }
      if (pogledRada === "pripremljeno" && r.pogled === "pripremljeno") { pripremljenoPogled.otvori(); return; }
      zatvoriPogledRada();
      pogledRada = r.pogled;
      zatvoriFioku(false);
      koren.dataset.pogled = r.pogled;
      var pg = pogledi()[r.pogled];
      $(pg[0]).hidden = false;
      pg[1].otvori(r.sekcija);
      uskladiNavigaciju();
      return;
    }
    if (pogledRada) {
      zatvoriPogledRada();
      uskladiNavigaciju();
      if (!r) { delete koren.dataset.pogled; $("glavni").focus(); return; }
    }
    if (!r) {
      if (ruta) {
        ruta = null;
        detalj.zatvori();
        delete koren.dataset.pogled;
        $("predmet").hidden = true;
        $("glavni").focus();
      }
      return;
    }
    var noviPredmet = !ruta || ruta.id !== r.id;
    ruta = r;
    zatvoriFioku(false);
    koren.dataset.pogled = "predmet";
    $("predmet").hidden = false;
    if (noviPredmet) { detalj.otvori(r.id); $("predmet-naslov").focus(); }
    prikaziOdeljak();
  }

  /* Razdelnik liste dokumenata: miš i strelice, 240–480 px; pamti se lokalno. */
  function postaviSirinuListe(px, pamti) {
    var w = Math.max(240, Math.min(480, Math.round(px)));
    $("odeljak-dokumenti").style.setProperty("--docs-list-w", w + "px");
    $("dok-razdelnik").setAttribute("aria-valuenow", String(w));
    if (pamti) { try { localStorage.setItem("vx-ng-dok-sirina", String(w)); } catch (e) {} }
  }

  /* ── Tema ──────────────────────────────────────────────────────────── */
  function postaviTemu(t) {
    koren.dataset.theme = t;
    $("theme-toggle-label").textContent = t === "dark" ? "Svetla tema" : "Tamna tema";
    $("theme-toggle").setAttribute("aria-label", t === "dark" ? "Uključi svetlu temu" : "Uključi tamnu temu");
    try { localStorage.setItem("vx-ng-tema", t); } catch (e) {}
    document.dispatchEvent(new CustomEvent("vx-tema", { detail: t }));
  }
  /* P2.1: Podešavanja › Izgled i rad menjaju temu ISTOM funkcijom kao prekidač u gornjoj traci — jedno stanje,
     dva prikaza; oba slušaju „vx-tema“. */
  window.VxTema = Object.freeze({
    postavi: function (t) { if (t === "light" || t === "dark") postaviTemu(t); },
    trenutna: function () { return koren.dataset.theme === "light" ? "light" : "dark"; },
  });

  /* ── Navigacija i fioke ────────────────────────────────────────────── */
  var uski = window.matchMedia("(max-width: 859px)");
  var srednji = window.matchMedia("(max-width: 1279px)");
  var otvorenaFioka = null, okidac = null;

  function postaviSkupljanje(skupljena) {
    if (skupljena) koren.dataset.nav = "skupljena"; else delete koren.dataset.nav;
    var b = $("nav-collapse");
    b.setAttribute("aria-expanded", String(!skupljena));
    b.querySelector(".sidenav__label").textContent = skupljena ? "Proširi navigaciju" : "Skupi navigaciju";
    b.title = skupljena ? "Proširi navigaciju" : "";
    try { localStorage.setItem("vx-ng-nav", skupljena ? "skupljena" : "puna"); } catch (e) {}
  }

  function otvoriFioku(fioka, dugme) {
    zatvoriFioku(false);
    otvorenaFioka = fioka; okidac = dugme;
    fioka.classList.add("is-open");
    dugme.setAttribute("aria-expanded", "true");
    $("scrim").hidden = false;
    ["glavni", "nav", "panel"].forEach(function (id) { var e = $(id); if (e !== fioka) e.inert = true; });
    document.querySelector(".topbar").inert = true;
    var prvi = fioka.querySelector("a[href], button:not([hidden])");
    if (prvi) setTimeout(function () { prvi.focus(); }, 0);
  }

  function zatvoriFioku(vratiFokus) {
    if (!otvorenaFioka) return;
    otvorenaFioka.classList.remove("is-open");
    okidac.setAttribute("aria-expanded", "false");
    $("scrim").hidden = true;
    ["glavni", "nav", "panel"].forEach(function (id) { $(id).inert = false; });
    document.querySelector(".topbar").inert = false;
    if (vratiFokus !== false) okidac.focus();
    otvorenaFioka = null;
  }

  function uskladiRaspored() {
    zatvoriFioku(false);
    /* Na srednjoj širini panel je fioka; na uskoj i navigacija. */
    $("nav-toggle").setAttribute("aria-expanded", "false");
    $("panel-toggle").setAttribute("aria-expanded", "false");
  }

  /* ── Događaji ──────────────────────────────────────────────────────── */
  $("pretraga").addEventListener("input", function (e) { stanje.upit = e.target.value; osvezi(); });
  $("pretraga").addEventListener("keydown", function (e) {
    if (e.key === "Escape" && e.target.value) { e.target.value = ""; stanje.upit = ""; osvezi(); }
  });
  $("empty-clear").addEventListener("click", function () {
    $("pretraga").value = ""; stanje.upit = ""; osvezi(); $("pretraga").focus();
  });

  document.querySelectorAll(".cases th[data-kljuc] .sort").forEach(function (b) {
    b.addEventListener("click", function () {
      var k = b.closest("th").dataset.kljuc;
      if (stanje.kljuc === k) stanje.smer = stanje.smer === "asc" ? "desc" : "asc";
      else { stanje.kljuc = k; stanje.smer = POCETNI_SMER[k]; }
      osvezi();
    });
  });

  $("theme-toggle").addEventListener("click", function () {
    postaviTemu(koren.dataset.theme === "light" ? "dark" : "light");
  });

  $("nav-collapse").addEventListener("click", function () { postaviSkupljanje(koren.dataset.nav !== "skupljena"); });
  $("nav-toggle").addEventListener("click", function () { otvoriFioku($("nav"), $("nav-toggle")); });
  $("panel-toggle").addEventListener("click", function () { otvoriFioku($("panel"), $("panel-toggle")); });
  $("panel-close").addEventListener("click", function () { zatvoriFioku(); });
  $("scrim").addEventListener("click", function () { zatvoriFioku(); });

  document.addEventListener("click", function (e) {
    var a = e.target.closest("a");
    if (!a) return;
    if (a.dataset.modul) {
      e.preventDefault();
      poruka("Modul „" + a.dataset.modul + "“ nije deo ovog prototipa.");
    } else if (a.dataset.akcija) {
      e.preventDefault();
      poruka(a.dataset.akcija === "predmet"
        ? "Detalj predmeta nije deo ovog prototipa."
        : "Otvaranje stavke nije deo ovog prototipa.");
    }
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && otvorenaFioka) { zatvoriFioku(); return; }
    var t = e.target;
    var kuca = t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable);
    if (e.key === "/" && !kuca && !e.ctrlKey && !e.metaKey && !e.altKey && !$("pretraga").disabled) {
      e.preventDefault(); $("pretraga").focus();
    }
  });

  if (uski.addEventListener) { uski.addEventListener("change", uskladiRaspored); srednji.addEventListener("change", uskladiRaspored); }

  /* ── Start ─────────────────────────────────────────────────────────── */
  postaviTemu(koren.dataset.theme === "light" ? "light" : "dark");
  postaviSkupljanje(koren.dataset.nav === "skupljena");
  if (demo) {
    postaviPredmete(demo.predmeti);
    osvezi();
    prikaziPanel();
  } else if (rt && rezim === rt.LIVE && window.VxLive && window.VxSesija) {
    /* PRIMARNI prikaz (/app): samo stvarne funkcije. Moduli koji još ne
     * postoje se uklanjaju (ne glume rad), panel „Zahteva pažnju“ nije povezan
     * sa stvarnim obavezama pa se ne prikazuje; odjava ide postojećim tokom. */
    var primarni = rt.prikaz === rt.PRIMARNI;
    /* NS005: Znanje je stvaran, testiran modul — u LIVE postaje pravi link (pre uklanjanja
     * nedovršenih modula u primarnom prikazu). DEMO zadržava prototip. */
    [["Danas", "#/danas"], ["Znanje", "#/znanje"], ["Kancelarija", "#/kancelarija"], ["Podešavanja", "#/podesavanja"]].forEach(function (m) {
      var a = document.querySelector('.sidenav__item[data-modul="' + m[0] + '"]');
      if (a) { a.removeAttribute("data-modul"); a.setAttribute("href", m[1]); if (m[0] === "Podešavanja") a.closest("li").hidden = false; }
    });
    if (primarni) {
      koren.dataset.prikaz = "primarni";
      document.querySelectorAll(".sidenav__item[data-modul]").forEach(function (a) { a.closest("li").remove(); });
      $("odjava").href = rt.odjava;
      var uskladiOdjavu = function () { $("odjava").hidden = window.VxSesija.stanje().stanje !== window.VxSesija.STANJA.PRIJAVLJEN; };
      window.VxSesija.naPromenu(uskladiOdjavu);
      window.__vxUskladiOdjavu = uskladiOdjavu;
    }
    /* Pretraga u LIVE režimu radi samo nad učitanim poljima; sud i klijent
     * nisu deo odgovora, pa se ne obećavaju. */
    $("pretraga").placeholder = "Naziv, broj predmeta ili stranka";
    /* Sud nema kanonski izvor u podacima predmeta, pa ga LIVE ne obećava:
     * ista kolona, samo poštena oznaka (DEMO zadržava „Broj i sud“). */
    document.querySelector('.cases th[data-kljuc="broj"] .sort').firstChild.nodeValue = "Broj predmeta";
    /* LIVE ne sme nositi oznake demo podataka: ni značku, ni „Demo nalog“,
     * ni napomenu panela, ni natpis tabele. Ne dodaje se nova značka. */
    document.querySelector(".demo-badge").hidden = true;
    document.querySelector(".account").hidden = true;
    document.querySelector(".panel__note").hidden = true;
    document.querySelector(".cases caption").textContent = "Aktivni predmeti";
    prikaziPanelNepovezan();
    prikaziLive({ vrsta: "ucitavanje" });
    var kontrolerLive = window.VxLive.napravi({ sesija: window.VxSesija, izvor: window.VxLiveIzvor || null, prikazi: prikaziLive });
    /* Samo za proveru (kao __vxStanje): ponovno učitavanje bez UI elementa. */
    window.__vxLiveOsvezi = function () { kontrolerLive.osvezi(); };

    /* Detalj predmeta: isti izvor sesije, sopstveni životni ciklus. */
    detalj = window.VxDetalj.napravi({ sesija: window.VxSesija, izvor: window.VxPredmetIzvor, prikazi: prikaziDetalj });
    /* NS005 — izmena, beleške, hronologija; posle upisa predmet se ponovo čita. */
    radPredmeta = window.VxRadPredmeta.napravi({ sesija: window.VxSesija, api: window.VxApi, osvezi: function () { detalj.osvezi(); } });
    klijentiPredmeta = window.VxKlijentiPredmeta.napravi({ sesija: window.VxSesija, api: window.VxApi, osvezi: function () { detalj.osvezi(); } });
    rocistaPredmeta = window.VxRocistaPredmeta.napravi({ sesija: window.VxSesija, api: window.VxApi });
    pitanjePredmeta = window.VxPitanjePredmeta.napravi({ sesija: window.VxSesija, api: window.VxApi });
    /* VCR001 T06 — savetnik (agent) u kartici pravnog pitanja. */
    agentiPredmeta = window.VxAgentiPredmeta.napravi({ sesija: window.VxSesija, api: window.VxApi });
    nacrtPredmeta = window.VxNacrtPredmeta.napravi({ sesija: window.VxSesija, api: window.VxApi });
    naplataPredmeta = window.VxNaplataPredmeta.napravi({ sesija: window.VxSesija, api: window.VxApi, adresaPredmeta: adresaPredmeta });
    /* NS005 Task 14 — prijem dokumenata (Smart Intake + OCR); posle prikačivanja predmet se ponovo čita (lista dokumenata). */
    prijemPredmeta = window.VxPrijemPredmeta.napravi({ sesija: window.VxSesija, api: window.VxApi, osvezi: function () { detalj.osvezi(); } });
    /* NS006 — Analiza (samo čitanje, bez modela). */
    var analizaGenoma = window.VxAnalizaPredmeta.napravi({ sesija: window.VxSesija, api: window.VxApi, otvoriDokument: function (id) {
      if (!ruta || !ruta.id) return;
      cekaDokument = id;
      location.hash = adresaPredmeta(ruta.id, "dokumenti");
    } });
    /* NS008 Task 14 — sekundarna sekcija „Iskustvo kancelarije" u Analizi (čitanje bez modela; sinteza samo na klik). */
    var iskustvoPredmeta = window.VxLawBrain.predmet({ sesija: window.VxSesija, api: window.VxApi });
    analizaPredmeta = {
      postavi: function (p, a) { analizaGenoma.postavi(p, a); iskustvoPredmeta.postavi(p, a); },
      aktiviraj: function () { analizaGenoma.aktiviraj(); iskustvoPredmeta.aktiviraj(); },
      ocisti: function () { analizaGenoma.ocisti(); iskustvoPredmeta.ocisti(); },
      osvezi: function () { analizaGenoma.osvezi(); },
      zaustavi: function () { analizaGenoma.zaustavi(); iskustvoPredmeta.zaustavi(); },
    };
    /* VCR001 T07 — ručni unos tvrdnje (posle upisa Analiza se ponovo čita) i kalkulator zastarelosti (kartica Rad). */
    dokazUnos = window.VxDokazUnos.napravi({ sesija: window.VxSesija, api: window.VxApi, posle: function () { if (analizaPredmeta) analizaPredmeta.osvezi(); } });
    zastarelost = window.VxZastarelostKalkulator.napravi({ sesija: window.VxSesija, api: window.VxApi });
    zadaciPredmeta = window.VxZadaciPredmeta.napravi({ sesija: window.VxSesija, api: window.VxApi });
    /* Website V3: prijava problema ili predloga — samo prijavljenom korisniku (LIVE). */
    if (window.VxPrijavaProblema) window.VxPrijavaProblema.napravi({ sesija: window.VxSesija, api: window.VxApi });
    /* NS006 Task 11 — Pregled: šta se promenilo, šta traži pažnju, sledeći korak (samo čitanje, bez modela). */
    ziviPregled = window.VxZiviPregled.napravi({ sesija: window.VxSesija, api: window.VxApi,
      adresaAnalize: function (id) { return adresaPredmeta(id, "analiza"); },
      /* NS007 Task 16 — pripremljen rad predmeta (READY) u Pregledu. */
      prikaziPripremljeno: function (stavke, st) { if (pripremljeno) pripremljeno.prikaziListu("zp-prip-blok", "zp-prip", "zp-prip-stanje", stavke, st, null); } });
    $("dok-lista").addEventListener("click", function (e) {
      var b = e.target.closest("button[data-dok]");
      if (b) izaberiDokument(b.dataset.dok);
    });
    $("dok-nazad").addEventListener("click", function () {
      var id = izabraniDok;
      detalj.zatvoriDokument();
      var b = id && document.querySelector('#dok-lista .docs__item[data-dok="' + CSS.escape(id) + '"]');
      if (b) b.focus();
    });
    var razdelnik = $("dok-razdelnik");
    try { var sacuvana = Number(localStorage.getItem("vx-ng-dok-sirina")); if (sacuvana) postaviSirinuListe(sacuvana); else postaviSirinuListe(320); }
    catch (e) { postaviSirinuListe(320); }
    razdelnik.addEventListener("keydown", function (e) {
      var w = Number(razdelnik.getAttribute("aria-valuenow")) || 320;
      if (e.key === "ArrowLeft") { e.preventDefault(); postaviSirinuListe(w - 16, true); }
      else if (e.key === "ArrowRight") { e.preventDefault(); postaviSirinuListe(w + 16, true); }
    });
    razdelnik.addEventListener("pointerdown", function (e) {
      e.preventDefault();
      var levo = $("dok-lista-okvir").getBoundingClientRect().left;
      razdelnik.setPointerCapture(e.pointerId);
      function pomeri(ev) { postaviSirinuListe(ev.clientX - levo, true); }
      function pusti() { razdelnik.removeEventListener("pointermove", pomeri); razdelnik.removeEventListener("pointerup", pusti); }
      razdelnik.addEventListener("pointermove", pomeri);
      razdelnik.addEventListener("pointerup", pusti);
    });
    /* NS005 — Nov predmet: samo u LIVE, samo prijavljenom korisniku. */
    var taksonomija = window.VxTaksonomijaPredmeta.napravi({sesija:window.VxSesija,api:window.VxApi});
    var novRucno = window.VxNovPredmet.napravi({ taksonomija:taksonomija, sesija: window.VxSesija, api: window.VxApi, naUspeh: function (id) {
      kontrolerLive.osvezi();
      location.hash = adresaPredmeta(id, "pregled");
    } });
    /* VCR001 T02 — isti pogled „Nov predmet“, još dva ulaza: iz opisa problema i iz dokumenta. */
    var novPrijem = window.VxNovPredmetPrijem.napravi({ taksonomija:taksonomija, sesija: window.VxSesija, api: window.VxApi, ishodCoi: window.VxKlijentiPredmeta.ishod,
      adresaPredmeta: adresaPredmeta, osveziListu: function () { kontrolerLive.osvezi(); },
      naUspeh: function (id) { kontrolerLive.osvezi(); location.hash = adresaPredmeta(id, "pregled"); } });
    var intakeDraft=window.VxIntakeDraft.napravi({sesija:window.VxSesija,api:window.VxApi,prijem:novPrijem,rucno:novRucno,tax:taksonomija});
    novPredmet = { otvori: function () { novPrijem.ocisti(); novRucno.otvori(); intakeDraft.otvori(); }, zatvori: function () { intakeDraft.zatvori();novRucno.zatvori(); novPrijem.ocisti(); } };
    pretraga = window.VxPretraga.napravi({ sesija: window.VxSesija, api: window.VxApi, adresaPredmeta: adresaPredmeta });
    /* NS008 Task 13 — Znanje: sudska praksa i stavovi (NS005) + iskustvo kancelarije (Law Brain, čitanje bez modela). */
    var znanjePrakse = window.VxZnanje.napravi({ sesija: window.VxSesija, api: window.VxApi });
    var znanjeKancelarije = window.VxLawBrain.znanje({ sesija: window.VxSesija, api: window.VxApi });
    znanje = {
      otvori: function () { znanjePrakse.otvori(); znanjeKancelarije.otvori(); },
      zatvori: function () { znanjePrakse.zatvori(); znanjeKancelarije.zatvori(); },
      zaustavi: function () { znanjePrakse.zaustavi(); znanjeKancelarije.zaustavi(); },
    };
    kancelarija = window.VxKancelarija.napravi({ sesija: window.VxSesija, api: window.VxApi, adresaPredmeta: adresaPredmeta });
    podesavanja = window.VxPodesavanja.napravi({ sesija: window.VxSesija, api: window.VxApi });
    /* Nazivi predmeta bez ročišta: iz već učitanog registra (isti korisnik; registar se prazni pri promeni sesije). */
    var danasObaveze = window.VxDanas.napravi({ sesija: window.VxSesija, api: window.VxApi, adresaPredmeta: adresaPredmeta,
      nazivPredmeta: function (id) { for (var i = 0; i < indeks.length; i++) if (String(indeks[i].p.id) === id) return indeks[i].p.naziv; return ""; } });
    /* NS006 Task 12 — radna lista iz kanonske table; isti pogled, sopstveni zahtev i stanje. */
    /* NS007 Task 15 — „Vindex je pripremio": lista iz ISTOG odgovora table (bez dodatnog zahteva) + pogled detalja. */
    pripremljeno = window.VxPripremljeno.napravi({ sesija: window.VxSesija, api: window.VxApi, adresaPredmeta: adresaPredmeta,
      adresaRada: function (id) { return "#/pripremljeno/" + encodeURIComponent(id); } });
    pripremljenoPogled = {
      otvori: function () { var r = rutaIzAdrese(); pripremljeno.otvori(r && r.id); $("vpr-naslov").focus(); },
      zatvori: function () { pripremljeno.zatvori(); },
    };
    officeNotice=window.VxOfficeNotice.napravi({sesija:window.VxSesija,api:window.VxApi});
    officeNoticePogled={otvori:function(){var r=rutaIzAdrese();officeNotice.otvori(r&&r.id,r&&r.matter);$("bn-title").focus();},zatvori:function(){officeNotice.zatvori();}};
    var radnaLista = window.VxRadnaLista.napravi({ sesija: window.VxSesija, api: window.VxApi, adresaPredmeta: adresaPredmeta,
      naPodatke: function (x, st) { pripremljeno.prikaziListu("dp-blok", "dp-lista", "dp-stanje", x ? x.vindex_je_pripremio : null, st,
        "Vindex trenutno nema pripremljenog rada za pregled."); } });
    danas = {
      otvori: function () { radnaLista.otvori(); danasObaveze.otvori(); },
      zatvori: function () { radnaLista.zatvori(); danasObaveze.zatvori(); },
      zaustavi: function () { radnaLista.zaustavi(); danasObaveze.zaustavi(); },
    };
    var uskladiNovLink = function () {
      var prijavljen = window.VxSesija.stanje().stanje === window.VxSesija.STANJA.PRIJAVLJEN;
      $("nov-predmet-link").hidden = !prijavljen;
      $("pretraga-link").hidden = !prijavljen;
      if (primarni) $("a1-dodaj").hidden = !prijavljen;
    };
    inicijalizujA1Predaju();
    window.VxSesija.naPromenu(uskladiNovLink);
    window.addEventListener("hashchange", primeniRutu);
    if(navigator.serviceWorker)navigator.serviceWorker.addEventListener('message',function(event){
      var data=event.data;
      if(!event.source||event.source!==navigator.serviceWorker.controller||!data||data.kind!=='beni-office-notice-open-v1'||typeof data.id!=='string'||!(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/).test(data.id))return;
      if(nacrtPredmeta&&!nacrtPredmeta.beniOdlazak())return;
      location.hash='#/obavestenja/'+data.id;
    });
    window.addEventListener('vx:beni-ready',function(){window.VxBeni.napravi({sesija:window.VxSesija,api:window.VxApi,onClear:function(){beniTarget=null;},navigate:function(a){
      if(nacrtPredmeta&&!nacrtPredmeta.beniOdlazak())return false;
      if(ruta&&ruta.id===a.predmet_id){location.hash=adresaPredmeta(a.predmet_id,a.kind==='source'?'dokumenti':'nacrt');if(a.kind==='source'){cekaDokument=a.document_id;prikaziOdeljak();}else nacrtPredmeta.beniOtvori(a.predmet_id,a.target_id);}
      else{beniTarget=Object.assign({actor:window.VxSesija.stanje().korisnik},a);location.hash=adresaPredmeta(a.predmet_id,a.kind==='source'?'dokumenti':'nacrt');}
      return true;
    }});},{once:true});
    $("iz-pdf").addEventListener("click", preuzmiIzvestaj);

    kontrolerLive.pokreni();
    if (window.__vxUskladiOdjavu) window.__vxUskladiOdjavu();
    uskladiNovLink();
    primeniRutu();
  } else {
    izvor = { stanje: "neispravna-konfiguracija", naslov: "Neispravna konfiguracija",
              tekst: (rt && rt.greska) || "Režim podataka nije učitan. Podaci se ne prikazuju." };
    osvezi();
    prikaziPanelNepovezan();
  }
})();
