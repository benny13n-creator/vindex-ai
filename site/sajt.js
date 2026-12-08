/* Vindex — javni sajt: otkrivanje odeljaka, pretraga kataloga i prijava za rani pristup.
 * Bez spoljnih biblioteka i bez praćenja. Sajt radi i bez ovog skripta; skript
 * samo dodaje filter i šalje formu. */
(function () {
  "use strict";

  /* ── Otkrivanje odeljaka pri skrolovanju (Website V3) ─────────────── */
  /* Bez JS-a i uz „manje pokreta“ sve je odmah vidljivo: klasa `pokret` se
   * dodaje tek kada postoji IntersectionObserver i korisnik nije tražio mir. */
  var mirno = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var zaOtkrivanje = Array.prototype.slice.call(document.querySelectorAll(".otkrij"));
  if (!mirno && "IntersectionObserver" in window && zaOtkrivanje.length) {
    document.body.classList.add("pokret");
    var posmatrac = new IntersectionObserver(function (unosi) {
      unosi.forEach(function (u) {
        if (u.isIntersecting) { u.target.classList.add("vidljivo"); posmatrac.unobserve(u.target); }
      });
    }, { rootMargin: "0px 0px -8% 0px", threshold: 0.08 });
    zaOtkrivanje.forEach(function (el) { posmatrac.observe(el); });
    /* Sidro u adresi (npr. /funkcionalnosti#rokovi): ciljni odeljak odmah vidljiv. */
    if (location.hash) {
      var cilj = document.getElementById(location.hash.slice(1));
      if (cilj) { (cilj.classList.contains("otkrij") ? [cilj] : []).concat(Array.prototype.slice.call(cilj.querySelectorAll(".otkrij"))).forEach(function (el) { el.classList.add("vidljivo"); }); }
    }
  }

  /* Četiri koraka koje posetilac menja sam; bez JS-a svi ostaju čitljivi. */
  var tok = document.querySelector("[data-vx-tok]");
  if (tok) {
    var kontrole = tok.querySelector("[data-vx-kontrole]");
    var dugmad = Array.from(kontrole.querySelectorAll("button[aria-controls]"));
    var kadrovi = dugmad.map(function (dugme) {
      return document.getElementById(dugme.getAttribute("aria-controls"));
    });
    if (dugmad.length && kadrovi.every(function (kadar) { return kadar && tok.contains(kadar); })) {
      var prikaziKorak = function (indeks, pokret) {
        dugmad.forEach(function (dugme, i) {
          dugme.setAttribute("aria-pressed", String(indeks === i));
          kadrovi[i].hidden = indeks !== i;
          kadrovi[i].classList.toggle("vx-ulaz", indeks === i && pokret);
        });
      };
      dugmad.forEach(function (dugme, i) {
        dugme.addEventListener("click", function () {
          if (dugme.getAttribute("aria-pressed") !== "true") prikaziKorak(i, true);
        });
      });
      prikaziKorak(0, false);
      kontrole.hidden = false;
    }
  }

  /* ── Katalog: pretraga po tekstu ────────────────────────────────── */
  var katalog = document.getElementById("katalog-stavke");
  if (katalog) {
    var upit = document.getElementById("filter-tekst");
    var rezultat = document.getElementById("filter-rezultat");
    var stavke = Array.prototype.slice.call(katalog.querySelectorAll(".stavka"));
    var oblasti = Array.prototype.slice.call(katalog.querySelectorAll(".oblast"));
    var normalizuj = function (s) {
      return String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/đ/g, "dj");
    };
    var primeni = function () {
      var q = normalizuj(upit.value.trim());
      var vidljivih = 0;
      stavke.forEach(function (s) {
        var ok = !q || normalizuj(s.textContent).indexOf(q) !== -1;
        s.hidden = !ok;
        if (ok) vidljivih++;
      });
      oblasti.forEach(function (o) { o.hidden = !o.querySelector(".stavka:not([hidden])"); o.classList.add("vidljivo"); });
      rezultat.textContent = vidljivih === stavke.length
        ? "Prikazane su sve funkcije (" + stavke.length + ")."
        : "Prikazano " + vidljivih + " od " + stavke.length + " funkcija.";
    };
    document.getElementById("filter").hidden = false;
    upit.addEventListener("input", primeni);
  }

  /* ── Prijava za rani pristup (beta testiranje) ──────────────────────────────────── */
  var forma = document.getElementById("beta-forma");
  if (!forma) return;
  var ishod = document.getElementById("beta-ishod");
  var dugme = document.getElementById("beta-posalji");
  var polja = { ime: forma.elements.ime, email: forma.elements.email };

  function greskaPolja(ime, tekst) {
    var el = polja[ime], p = document.getElementById("greska-" + ime);
    el.setAttribute("aria-invalid", tekst ? "true" : "false");
    p.textContent = tekst || "";
    p.hidden = !tekst;
  }
  function prikaziIshod(vrsta, tekst) {
    ishod.className = "ishod ishod--" + vrsta;
    ishod.setAttribute("role", vrsta === "greska" ? "alert" : "status");
    ishod.innerHTML = "";
    tekst.forEach(function (t) { var p = document.createElement("p"); p.textContent = t; ishod.appendChild(p); });
    ishod.hidden = false;
    ishod.focus();
  }

  forma.addEventListener("submit", function (e) {
    e.preventDefault();
    var ime = polja.ime.value.trim(), email = polja.email.value.trim();
    greskaPolja("ime", ime ? "" : "Unesite ime i prezime.");
    greskaPolja("email", /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) ? "" : "Unesite ispravnu adresu e-pošte.");
    var prva = !ime ? polja.ime : (polja.email.getAttribute("aria-invalid") === "true" ? polja.email : null);
    if (prva) { prva.focus(); return; }

    dugme.disabled = true;
    dugme.textContent = "Slanje…";
    ishod.hidden = true;
    fetch("/waitlist/prijava", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ime: ime, email: email,
        firma: forma.elements.firma.value.trim(),
        telefon: forma.elements.telefon.value.trim(),
        poruka: forma.elements.poruka.value.trim()
      })
    }).then(function (r) {
      return r.json().then(function (telo) { return { status: r.status, telo: telo }; }, function () { return { status: r.status, telo: null }; });
    }).then(function (o) {
      if (o.status === 200 && o.telo && o.telo.ok === true) {
        forma.querySelectorAll("input, textarea").forEach(function (el) { el.disabled = true; });
        dugme.hidden = true;
        prikaziIshod("uspeh", [
          "Prijava je evidentirana za adresu " + email + ".",
          "Prijave pojedinačno pregleda tim Vindexa. Ova prijava ne otvara nalog, a potvrda se ne šalje e-poštom."
        ]);
        return;
      }
      if (o.status === 422) {
        var detalj = (o.telo && o.telo.detail) || [];
        var poEmailu = Array.isArray(detalj) && detalj.some(function (d) { return (d.loc || []).indexOf("email") !== -1; });
        if (poEmailu) greskaPolja("email", "Server nije prihvatio ovu adresu e-pošte.");
        prikaziIshod("greska", ["Prijava nije sačuvana: proverite unete podatke i pošaljite ponovo."]);
      } else {
        prikaziIshod("greska", [
          "Server nije potvrdio prijavu (" + o.status + "). Pokušajte ponovo kasnije.",
          "Ista adresa se ne upisuje dva puta, pa je ponovno slanje bezbedno."
        ]);
      }
      dugme.disabled = false;
      dugme.textContent = "Pošaljite prijavu";
    }, function () {
      prikaziIshod("greska", [
        "Veza sa serverom je prekinuta, pa nije poznato da li je prijava sačuvana.",
        "Možete je bezbedno poslati ponovo: ista adresa se ne upisuje dva puta."
      ]);
      dugme.disabled = false;
      dugme.textContent = "Pošaljite prijavu";
    });
  });
})();

(() => {
  const section = document.querySelector("#beni-demo");
  if (!section) return;
  const controls = [...section.querySelectorAll("button[aria-controls]")];
  const activate = (next, move) => {
    controls.forEach((button, i) => {
      const show = next === i;
      button.setAttribute("aria-pressed", String(show));
      document.getElementById(button.getAttribute("aria-controls")).hidden = !show;
      if (show && move) button.focus();
    });
  };
  controls.forEach((button, i) => {
    button.addEventListener("click", () => activate(i, false));
    button.addEventListener("keydown", event => {
      const map = {ArrowRight:(i+1)%controls.length, ArrowLeft:(i+controls.length-1)%controls.length,Home:0,End:controls.length-1};
      if (Object.hasOwn(map,event.key)) { event.preventDefault(); activate(map[event.key],true); }
    });
  });
  section.classList.add("atlas-ready");
  activate(0,false);
})();

/* Početna — tri kadra, istim redom i bez JavaScripta. */
(function () {
  "use strict";
  const story = document.querySelector("[data-hero-story]");
  if (!story) return;
  const controls = story.querySelector("[data-hero-controls]");
  const toggle = story.querySelector("[data-hero-pause]");
  const frames = Array.from(story.querySelectorAll("[data-hero-frame]"));
  const buttons = Array.from(controls.querySelectorAll("button"));
  if (frames.length < 2 || frames.length !== buttons.length) return;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  let index = 0;
  let playing = !reduce.matches;
  let held = false;
  let timer;
  function select(next) {
    index = (next + frames.length) % frames.length;
    frames.forEach((frame, i) => {
      frame.classList.toggle("is-active", i === index);
      frame.setAttribute("aria-hidden", String(i !== index));
      buttons[i].setAttribute("aria-pressed", String(i === index));
    });
  }
  function schedule() {
    window.clearTimeout(timer);
    if (!playing || held || reduce.matches || document.hidden) return;
    timer = window.setTimeout(() => { select(index + 1); schedule(); }, 10000);
  }
  function setPlaying(value) {
    playing = value;
    toggle.textContent = value ? "Pauziraj slajdove" : "Pokreni slajdove";
    schedule();
  }
  buttons.forEach((button, i) => button.addEventListener("click", () => {
    select(i);
    setPlaying(false);
  }));
  toggle.addEventListener("click", () => setPlaying(!playing));
  story.addEventListener("focusin", (event) => {
    if (event.target !== toggle) setPlaying(false);
  });
  story.addEventListener("pointerenter", (event) => {
    if (event.pointerType === "mouse") { held = true; schedule(); }
  });
  story.addEventListener("pointerleave", () => { held = false; schedule(); });
  document.addEventListener("visibilitychange", schedule);
  function motionChanged() {
    toggle.hidden = reduce.matches;
    if (reduce.matches) setPlaying(false);
  }
  if (reduce.addEventListener) reduce.addEventListener("change", motionChanged);
  select(0);
  story.classList.add("is-enhanced");
  controls.hidden = false;
  motionChanged();
  schedule();
})();
