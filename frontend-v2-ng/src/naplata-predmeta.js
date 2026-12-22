/* Vindex V2 NG — naplata predmeta bez spoljnog slanja (NS005, Task 10).
 *
 * Ugovori (routers/billing.py, prefiks /billing):
 *   GET  /billing/entries?predmet_id → {entries[], ukupno_rsd, obracunato_rsd, neobracunato_rsd, ukupno_h}
 *        (samo stavke pozivaoca; pad baze → 5xx, nikad prazna lista)
 *   POST /billing/entries {predmet_id, opis, tip, tarifa_sifra?, iznos_rsd?, sati?, datum?} → {entry}
 *        Predmet mora biti pozivaočev (404). Uz tarifu bez iznosa iznos po AKS tarifi računa SERVER;
 *        uz same sate server primenjuje satnicu predmeta. Nepoznata tarifa → 400; bez osnova za iznos → 422.
 *   GET  /billing/tarifa → {tarifa:[{sifra, naziv, iznos_rsd, is_custom}], bod_rsd}
 *   GET  /billing/timer/aktivan → {aktivan, timer{predmet_id, start_at, opis}|null}
 *   POST /billing/timer/start {predmet_id, opis?} (404 tuđ predmet, 409 već radi)
 *   POST /billing/timer/stop {kreiraj_entry:true} → {trajanje_h, entry} — gasi JEDINI aktivni tajmer korisnika
 *   POST /billing/faktura {predmet_id, entry_ids, klijent_naziv, pdv_stopa, napomena?} → {faktura{broj_fakture, status:"nacrt"}}
 *        (samo sopstvene stavke tog predmeta; stavka već na fakturi → 409)
 *   GET  /billing/faktura?limit → {fakture[]} — sve fakture korisnika; ovde se filtrira po predmetu.
 *   PATCH /billing/faktura/{id}/status {status, iz_statusa} → {status} — N5: evidencija naplate (izdata / plaćena /
 *        stornirana); zastareo prikaz → 409; povratak u nacrt nije dozvoljen (server). Ništa se ne šalje klijentu.
 * NE izlaže se: slanje fakture mejlom, SEF, PDF, brisanje stavke, delimična uplata (ne postoji u modelu).
 * Upisi se nikad ne ponavljaju automatski; prekid posle slanja = ishod nepoznat (lista se ponovo čita).
 */
(function (root) {
  "use strict";

  var LIMIT_FAKTURA = 200;
  var STATUS_FAKTURE = { nacrt: "nacrt", izdata: "izdata", placena: "plaćena", stornirana: "stornirana" };
  /* N5: dugmad po stanju (isti skup prelaza kao server). */
  /* Storno se ovde NE nudi: stavke stornirane fakture ostaju obračunate (server), pa bi rad zauvek ostao nenaplativ —
   * da li storno oslobađa stavke je računovodstvena odluka osnivača (N5). */
  var AKCIJE_FAKTURE = { nacrt: [["izdata", "Označi kao izdatu"]], izdata: [["placena", "Plaćena"]], placena: [["izdata", "Vrati na neplaćenu"]], stornirana: [] };
  var PORUKA_FAKTURE = { izdata: "označena kao izdata (nije poslata klijentu ni prijavljena u SEF)", placena: "označena kao plaćena",
    stornirana: "stornirana" };
  var novac = new Intl.NumberFormat("sr-Latn-RS", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  var satiF = new Intl.NumberFormat("sr-Latn-RS", { maximumFractionDigits: 2 });
  function tekst(v) { return String(v == null ? "" : v).trim(); }
  function datum(iso) { var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(tekst(iso)); return m ? m[3] + "." + m[2] + "." + m[1] + "." : ""; }
  function vreme(iso) { var t = Date.parse(tekst(iso)); if (!Number.isFinite(t)) return ""; var x = new Date(t); return String(x.getHours()).padStart(2, "0") + ":" + String(x.getMinutes()).padStart(2, "0"); }
  function broj(v) { var n = typeof v === "number" ? v : typeof v === "string" && v.trim() !== "" ? Number(v) : NaN; return Number.isFinite(n) ? n : null; }
  function rsd(v) { var n = broj(v); return n === null ? "—" : novac.format(n) + " RSD"; }
  function ispravanId(v) { return /^[A-Za-z0-9_-]{1,64}$/.test(tekst(v)); }

  function napravi(o) {
    var output10=null, outputGeneration=0;
    var d = root.document, $ = function (id) { return d.getElementById(id); };
    var sesija = o.sesija, api = o.api, adresaPredmeta = o.adresaPredmeta;
    var trenutni = null, tarife = null, stavke = null;
    var genS = 0, genTf = 0, genTm = 0, genF = 0, kS = null, kTf = null, kTm = null, kF = null;
    var saljeS = false, saljeT = false, saljeF = false, tajmer = null;

    function el(tag, cls, t) { var e = d.createElement(tag); if (cls) e.className = cls; if (t != null) e.textContent = t; return e; }
    function poruka(id, st, t) { var n = $(id); if (!st) { n.hidden = true; n.textContent = ""; delete n.dataset.stanje; return; } n.hidden = false; n.dataset.stanje = st; n.textContent = t; }
    function prekini(x) { if (x) x.abort(); return null; }
    function istiPredmet(id, korisnik) { return !!trenutni && trenutni.id === id && sesija.stanje().korisnik === korisnik; }
    function prijavljen() { var s = sesija.stanje(); return s.stanje === sesija.STANJA.PRIJAVLJEN && !!trenutni && s.korisnik === trenutni.korisnik; }
    async function invoiceIntent(who, mid, body) {
      if (!root.crypto || !root.crypto.subtle || !root.crypto.getRandomValues) throw new Error('INTENT_CRYPTO_UNAVAILABLE');
      var canonical = JSON.stringify([who, mid, body.entry_ids.slice().sort(), body.klijent_naziv, body.pdv_stopa, body.napomena || null]);
      var hash = new Uint8Array(await root.crypto.subtle.digest('SHA-256', new TextEncoder().encode(canonical)));
      var slot = 'vx-billing-intent-v1:' + who + ':' + mid + ':' + Array.from(hash).map(function (x) { return x.toString(16).padStart(2, '0'); }).join('');
      var key = root.localStorage.getItem(slot);
      if (key !== null && !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(key)) throw new Error('INTENT_INVALID');
      if (!key) {
        var bytes = new Uint8Array(16); root.crypto.getRandomValues(bytes); bytes[6] = bytes[6] & 15 | 64; bytes[8] = bytes[8] & 63 | 128;
        var hex = Array.from(bytes).map(function (x) { return x.toString(16).padStart(2, '0'); }).join('');
        key = hex.slice(0, 8) + '-' + hex.slice(8, 12) + '-' + hex.slice(12, 16) + '-' + hex.slice(16, 20) + '-' + hex.slice(20);
        root.localStorage.setItem(slot, key);
      }
      if (root.localStorage.getItem(slot) !== key) throw new Error('INTENT_NOT_SAVED');
      return key;
    }
    function greskaUpisa(g, nista) {
      return {
        BAD_REQUEST: "Server nije prihvatio zahtev. " + nista,
        VALIDATION_ERROR: "Server nije prihvatio unete podatke. " + nista,
        NOT_FOUND: "Predmet nije dostupan. " + nista,
        FORBIDDEN: "Naplata nije dostupna za vaš nalog. " + nista,
        RATE_LIMITED: "Previše zahteva u kratkom roku. Pokušajte ponovo malo kasnije. " + nista,
        AUTH_REQUIRED: "Prijava više nije važeća. " + nista,
      }[g.kod] || "Server je odbio zahtev. " + nista;
    }

    function zakljucajStavku(da) { saljeS = da; $("np-dodaj").disabled = da; $("np-dodaj").textContent = da ? "Upisivanje…" : "Upiši stavku"; }
    function zakljucajFakturu(da) { saljeF = da; azurirajFakturu(); $("np-faktura-dugme").textContent = da ? (output10 && output10.enabled ? "Priprema…" : "Pravljenje nacrta…") : output10 && output10.enabled ? "Pregledaj obračun" : "Napravi nacrt fakture"; }
    function izabrane() { return Array.prototype.map.call(d.querySelectorAll("#np-stavke input[data-stavka]:checked"), function (c) { return c.dataset.stavka; }); }
    function azurirajFakturu() {
      var n = stavke ? izabrane().length : 0;
      $("np-faktura-dugme").disabled = saljeF || !stavke || n === 0;
      $("np-izabrano").textContent = !stavke ? "" : n === 0 ? "Nijedna stavka nije označena." : "Označeno stavki: " + n + ".";
    }

    function ocisti() {
      outputGeneration++;output10=null;
      if(izdavanjeController)izdavanjeController.abort();
      if($('np-output10'))$('np-output10').remove();
      if($('np-output10-pdv-empty'))$('np-output10-pdv-empty').remove();
      $('np-klijent').readOnly=false;
      $('np-faktura-forma').previousElementSibling.textContent='Označite nefakturisane stavke u tabeli. Faktura nastaje kao nacrt: ne izdaje se, ne šalje se klijentu i ne prijavljuje se u SEF.';
      $('np-faktura-forma').hidden=false;
      genS++; genTf++; genTm++; genF++; kS = prekini(kS); kTf = prekini(kTf); kTm = prekini(kTm); kF = prekini(kF);
      trenutni = null; stavke = null; tajmer = null;
      zakljucajStavku(false); saljeT = false; saljeF = false;
      $("np-forma").reset(); $("np-faktura-forma").reset(); $("np-tajmer-opis").value = "";
      $("np-zbir").replaceChildren(); $("np-zbir").hidden = true;
      $("np-stavke").replaceChildren(); $("np-tabela").hidden = true;
      $("np-fakture").replaceChildren();
      ["np-stavke-stanje", "np-poruka", "np-tajmer-stanje", "np-tajmer-poruka", "np-faktura-poruka", "np-fakture-stanje"].forEach(function (id) { poruka(id, null); });
      $("np-tajmer-drugi").hidden = true; $("np-tajmer-drugi").removeAttribute("href");
      $("np-tajmer-start").hidden = false; $("np-tajmer-start").disabled = true; $("np-tajmer-stop").hidden = true;
      zakljucajFakturu(false);
    }

    /* ── Stavke ── */
    async function ucitajStavke() {
      if (!trenutni) return;
      var moja = ++genS, id = trenutni.id, korisnik = trenutni.korisnik; kS = prekini(kS); kS = new AbortController();
      stavke = null; azurirajFakturu();
      poruka("np-stavke-stanje", "ucitavanje", "Učitavanje stavki naplate…");
      var r = await api.get("/billing/entries", { token: sesija.token(), signal: kS.signal, parametri: { predmet_id: id },
        oblik: function (x) { return Array.isArray(x.entries) && typeof x.ukupno_rsd === "number"; } });
      if (moja !== genS || !istiPredmet(id, korisnik)) return;
      kS = null;
      $("np-stavke").replaceChildren(); $("np-zbir").replaceChildren(); $("np-tabela").hidden = true; $("np-zbir").hidden = true;
      if (!r.ok) { if (r.greska && r.greska.kod === "ABORTED") return; poruka("np-stavke-stanje", "greska", "Stavke naplate nisu učitane zbog greške. Ovo nije prazna lista; faktura se ne može napraviti dok se ne učitaju."); return; }
      var x = r.podaci;
      stavke = x.entries.filter(function (e) { return e && ispravanId(e.id); });
      var zbir = $("np-zbir");
      [["Ukupno", rsd(x.ukupno_rsd)], ["Nije fakturisano", rsd(x.neobracunato_rsd)], ["Na fakturama", rsd(x.obracunato_rsd)],
       ["Evidentirano sati", broj(x.ukupno_h) === null ? "—" : satiF.format(broj(x.ukupno_h))]].forEach(function (p) { zbir.append(el("dt", null, p[0]), el("dd", null, p[1])); });
      zbir.hidden = false;
      if (!stavke.length) { poruka("np-stavke-stanje", "prazno", "Za ovaj predmet još nema stavki naplate."); azurirajFakturu(); return; }
      poruka("np-stavke-stanje", null);
      stavke.forEach(function (e) {
        var tr = el("tr"), naFakturi = e.obracunato === true;
        var c0 = el("td", "ledger__pick");
        if (!naFakturi) {
          var cb = el("input"); cb.type = "checkbox"; cb.dataset.stavka = String(e.id);
          cb.setAttribute("aria-label", "Na fakturu: " + (tekst(e.opis) || "stavka"));
          cb.addEventListener("change", azurirajFakturu);
          c0.append(cb);
        }
        tr.append(c0, el("td", "ledger__date", datum(e.datum) || "—"), el("td", "ledger__desc", tekst(e.opis) || "—"),
          el("td", null, tekst(e.tarifa_sifra) || "—"), el("td", "ledger__num", broj(e.sati) === null ? "—" : satiF.format(broj(e.sati))),
          el("td", "ledger__num", rsd(e.iznos_rsd)), el("td", "ledger__state", naFakturi ? "na fakturi" : "nije fakturisano"));
        $("np-stavke").append(tr);
      });
      $("np-tabela").hidden = false;
      azurirajFakturu();
    }

    async function ucitajTarife() {
      if (tarife) return;
      var moja = ++genTf; kTf = prekini(kTf); kTf = new AbortController();
      var sel = $("np-tarifa"); sel.disabled = true;
      var r = await api.get("/billing/tarifa", { token: sesija.token(), signal: kTf.signal, oblik: function (x) { return Array.isArray(x.tarifa); } });
      if (moja !== genTf) return;
      kTf = null;
      sel.replaceChildren(el("option", null, "Bez tarife (unosite iznos ili sate)")); sel.firstChild.value = "";
      if (!r.ok) { if (r.greska && r.greska.kod === "ABORTED") return; poruka("np-poruka", "greska", "Tarifa nije učitana. Stavku možete upisati sa iznosom ili satima."); return; }
      tarife = r.podaci.tarifa.filter(function (t) { return t && /^[A-Za-z0-9_-]{1,16}$/.test(tekst(t.sifra)) && tekst(t.naziv); });
      tarife.forEach(function (t) {
        var op = el("option", null, tekst(t.sifra) + " — " + tekst(t.naziv) + (broj(t.iznos_rsd) !== null ? " (" + rsd(t.iznos_rsd) + ")" : ""));
        op.value = tekst(t.sifra); sel.append(op);
      });
      sel.disabled = false;
    }

    async function dodajStavku() {
      if (saljeS || !trenutni) return;
      var opis = $("np-opis").value.trim(), sifra = $("np-tarifa").value, iznosT = $("np-iznos").value.trim(), satiT = $("np-sati").value.trim(), dat = $("np-datum").value;
      if (!opis) { poruka("np-poruka", "greska", "Unesite opis radnje."); $("np-opis").focus(); return; }
      var iznos = iznosT === "" ? null : broj(iznosT.replace(",", ".")), sati = satiT === "" ? null : broj(satiT.replace(",", "."));
      if (iznosT !== "" && (iznos === null || iznos < 0)) { poruka("np-poruka", "greska", "Iznos mora biti broj veći ili jednak nuli."); $("np-iznos").focus(); return; }
      if (satiT !== "" && (sati === null || sati <= 0 || sati > 24)) { poruka("np-poruka", "greska", "Sati moraju biti broj veći od nule (najviše 24)."); $("np-sati").focus(); return; }
      if (sifra && !(tarife || []).some(function (t) { return t.sifra === sifra; })) { poruka("np-poruka", "greska", "Izaberite tarifu sa spiska."); return; }
      if (!sifra && iznos === null && sati === null) { poruka("np-poruka", "greska", "Izaberite tarifu, unesite iznos ili unesite sate."); $("np-tarifa").focus(); return; }
      if (dat && !/^\d{4}-\d{2}-\d{2}$/.test(dat)) { poruka("np-poruka", "greska", "Datum nije ispravan."); return; }
      if (!prijavljen()) { poruka("np-poruka", "greska", "Niste prijavljeni. Stavka nije upisana."); return; }
      var telo = { predmet_id: trenutni.id, opis: opis.slice(0, 400), tip: sifra ? "tarifa" : iznos === null ? "satnica" : "ostalo" };
      if (sifra) telo.tarifa_sifra = sifra;
      if (iznos !== null) telo.iznos_rsd = iznos;
      if (sati !== null) telo.sati = sati;
      if (dat) telo.datum = dat;
      var id = trenutni.id, korisnik = trenutni.korisnik, serverRacuna = iznos === null;
      zakljucajStavku(true); poruka("np-poruka", "ucitavanje", "Upisivanje stavke…");
      var r = await api.send("/billing/entries", { telo: telo, token: sesija.token(), oblik: function (x) { return !!x.entry && typeof x.entry === "object"; } });
      if (!istiPredmet(id, korisnik)) return;
      zakljucajStavku(false);
      if (r.ok) {
        $("np-forma").reset();
        poruka("np-poruka", "uspeh", r.podaci ? "Stavka je upisana: " + rsd(r.podaci.entry.iznos_rsd) + (serverRacuna ? " (iznos je izračunao server)." : ".") : "Stavka je upisana, ali odgovor nije mogao da se pročita. Proverite listu.");
        ucitajStavke();
        return;
      }
      var g = r.greska || {};
      if (g.ishodNepoznat) { poruka("np-poruka", "nepoznato", "Ishod nije poznat: veza je prekinuta ili server nije odgovorio ispravno. Lista se ponovo učitava — proverite da li je stavka upisana pre ponovnog pokušaja."); ucitajStavke(); return; }
      poruka("np-poruka", "greska", greskaUpisa(g, "Stavka nije upisana."));
    }

    /* ── Tajmer ── */
    function prikaziTajmer() {
      var t = tajmer, start = $("np-tajmer-start"), stop = $("np-tajmer-stop"), drugi = $("np-tajmer-drugi");
      drugi.hidden = true; drugi.removeAttribute("href");
      if (!t) { start.hidden = false; start.disabled = true; stop.hidden = true; return; }
      if (!t.aktivan) { poruka("np-tajmer-stanje", "prazno", "Tajmer nije pokrenut."); start.hidden = false; start.disabled = saljeT; stop.hidden = true; return; }
      var kada = vreme(t.start_at), dan = datum(t.start_at);
      if (t.predmet_id === trenutni.id) {
        poruka("np-tajmer-stanje", "aktivan", "Tajmer radi za ovaj predmet" + (kada ? " od " + kada + (dan ? " (" + dan + ")" : "") : "") + (t.opis ? " — " + t.opis : "") + ".");
        start.hidden = true; stop.hidden = false; stop.disabled = saljeT; return;
      }
      poruka("np-tajmer-stanje", "aktivan", "Tajmer već radi na drugom vašem predmetu" + (kada ? " od " + kada : "") + ". Zaustavite ga tamo pre pokretanja novog.");
      if (ispravanId(t.predmet_id)) { drugi.href = adresaPredmeta(t.predmet_id, "naplata"); drugi.hidden = false; }
      start.hidden = false; start.disabled = true; stop.hidden = true;
    }
    async function ucitajTajmer() {
      if (!trenutni) return;
      var moja = ++genTm, id = trenutni.id, korisnik = trenutni.korisnik; kTm = prekini(kTm); kTm = new AbortController();
      tajmer = null; prikaziTajmer();
      poruka("np-tajmer-stanje", "ucitavanje", "Učitavanje stanja tajmera…");
      var r = await api.get("/billing/timer/aktivan", { token: sesija.token(), signal: kTm.signal,
        oblik: function (x) { return typeof x.aktivan === "boolean" && (!x.aktivan || (!!x.timer && typeof x.timer === "object")); } });
      if (moja !== genTm || !istiPredmet(id, korisnik)) return;
      kTm = null;
      if (!r.ok) { if (r.greska && r.greska.kod === "ABORTED") return; poruka("np-tajmer-stanje", "greska", "Stanje tajmera nije učitano. Tajmer se ne može pokrenuti ni zaustaviti dok se ne učita."); return; }
      tajmer = r.podaci.aktivan ? { aktivan: true, predmet_id: tekst(r.podaci.timer.predmet_id), start_at: r.podaci.timer.start_at, opis: tekst(r.podaci.timer.opis) } : { aktivan: false };
      prikaziTajmer();
    }
    async function tajmerRadnja(vrsta) {
      if (saljeT || !trenutni || !tajmer) return;
      if (!prijavljen()) { poruka("np-tajmer-poruka", "greska", "Niste prijavljeni. Ništa nije promenjeno."); return; }
      var id = trenutni.id, korisnik = trenutni.korisnik, telo;
      if (vrsta === "start") { telo = { predmet_id: id }; var op = $("np-tajmer-opis").value.trim(); if (op) telo.opis = op.slice(0, 200); }
      else { if (!tajmer.aktivan || tajmer.predmet_id !== id) return; telo = { kreiraj_entry: true }; }
      saljeT = true; $("np-tajmer-start").disabled = true; $("np-tajmer-stop").disabled = true;
      poruka("np-tajmer-poruka", "ucitavanje", vrsta === "start" ? "Pokretanje tajmera…" : "Zaustavljanje tajmera…");
      var r = await api.send("/billing/timer/" + vrsta, { telo: telo, token: sesija.token(),
        oblik: function (x) { return x.success === true; } });
      if (!istiPredmet(id, korisnik)) return;
      saljeT = false;
      if (r.ok) {
        if (vrsta === "start") { $("np-tajmer-opis").value = ""; poruka("np-tajmer-poruka", "uspeh", "Tajmer je pokrenut."); }
        else {
          var e = r.podaci && r.podaci.entry;
          poruka("np-tajmer-poruka", "uspeh", e ? "Tajmer je zaustavljen i upisana je stavka: " + satiF.format(broj(e.sati) || 0) + " h, " + rsd(e.iznos_rsd) + "." : "Tajmer je zaustavljen. Proverite listu stavki.");
          ucitajStavke();
        }
        ucitajTajmer();
        return;
      }
      var g = r.greska || {};
      if (g.ishodNepoznat) { poruka("np-tajmer-poruka", "nepoznato", "Ishod nije poznat. Stanje tajmera i lista stavki se ponovo učitavaju — proverite ih pre ponovnog pokušaja."); ucitajTajmer(); ucitajStavke(); return; }
      if (g.kod === "CONFLICT") { poruka("np-tajmer-poruka", "greska", "Tajmer već radi. Ništa nije promenjeno."); ucitajTajmer(); return; }
      if (g.kod === "NOT_FOUND" && vrsta === "stop") { poruka("np-tajmer-poruka", "greska", "Nema aktivnog tajmera. Ništa nije upisano."); ucitajTajmer(); return; }
      poruka("np-tajmer-poruka", "greska", greskaUpisa(g, "Ništa nije promenjeno."));
      prikaziTajmer();
    }

    /* ── Fakture ── */
    async function ucitajFakture() {
      if (!trenutni) return;
      var moja = ++genF, id = trenutni.id, korisnik = trenutni.korisnik; kF = prekini(kF); kF = new AbortController();
      $("np-fakture").replaceChildren();
      poruka("np-fakture-stanje", "ucitavanje", "Učitavanje faktura…");
      var r = await api.get("/billing/faktura", { token: sesija.token(), signal: kF.signal, parametri: { limit: LIMIT_FAKTURA }, oblik: function (x) { return Array.isArray(x.fakture); } });
      if (moja !== genF || !istiPredmet(id, korisnik)) return;
      kF = null;
      if (!r.ok) { if (r.greska && r.greska.kod === "ABORTED") return; poruka("np-fakture-stanje", "greska", "Fakture nisu učitane zbog greške. Ovo nije prazna lista."); return; }
      var sve = r.podaci.fakture, ove = sve.filter(function (f) { return f && tekst(f.predmet_id) === id; });
      var dopuna = sve.length >= LIMIT_FAKTURA ? " Prikazano je poslednjih " + LIMIT_FAKTURA + " faktura vašeg naloga; starije fakture ovog predmeta možda nisu na spisku." : "";
      if (!ove.length) { poruka("np-fakture-stanje", "prazno", "Za ovaj predmet nema faktura." + dopuna); return; }
      poruka("np-fakture-stanje", dopuna ? "nepotpuno" : null, dopuna.trim());
      ove.forEach(function (f) {
        var li = el("li", "review");
        li.append(el("span", "review__name", (f.is_proforma ? "Predračun " : "Faktura ") + (tekst(f.broj_fakture) || "bez broja") + (tekst(f.klijent_naziv) ? " — " + tekst(f.klijent_naziv) : "")));
        li.append(el("span", "review__meta", [rsd(f.iznos_sa_pdv), STATUS_FAKTURE[tekst(f.status)] || tekst(f.status), datum(f.datum_dospeca) ? "dospeva " + datum(f.datum_dospeca) : ""].filter(Boolean).join(" · ")));
        var akcije = el("span", "review__actions");
        (f.output10_key ? [] : AKCIJE_FAKTURE[tekst(f.status)] || []).forEach(function (a) {
          var b = el("button", "text-btn", a[1]); b.type = "button";
          b.setAttribute("aria-label", a[1] + ": faktura " + (tekst(f.broj_fakture) || ""));
          b.addEventListener("click", function () { promeniStatusFakture(f, a[0], akcije); });
          akcije.append(b);
        });
        if (akcije.children.length && ispravanId(f.id)) li.append(akcije);
        $("np-fakture").append(li);
      });
    }

    async function promeniStatusFakture(f, novo, akcije) {
      if (saljeF || !trenutni) return;
      if (!prijavljen()) { poruka("np-faktura-poruka", "greska", "Niste prijavljeni. Status nije promenjen."); return; }
      var id = trenutni.id, korisnik = trenutni.korisnik, broj = tekst(f.broj_fakture) || "—";
      saljeF = true; akcije.querySelectorAll("button").forEach(function (b) { b.disabled = true; });
      poruka("np-faktura-poruka", "ucitavanje", "Beleži se…");
      var r = await api.send("/billing/faktura/" + encodeURIComponent(tekst(f.id)) + "/status", { metod: "PATCH", telo: { status: novo, iz_statusa: tekst(f.status) },
        token: sesija.token(), oblik: function (x) { return typeof x.status === "string"; } });
      saljeF = false;
      if (!istiPredmet(id, korisnik)) return;
      var g = r.greska || {};
      if (r.ok && r.podaci && r.podaci.status === novo) poruka("np-faktura-poruka", "uspeh", "Faktura br. " + broj + " je " + PORUKA_FAKTURE[novo] + ".");
      else if (r.status === 409 || g.kod === "CONFLICT") poruka("np-faktura-poruka", "nepoznato", "Status fakture br. " + broj + " je u međuvremenu promenjen ili prelaz nije dozvoljen. Ništa nije upisano — spisak je osvežen.");
      else if (g.ishodNepoznat || r.ok) poruka("np-faktura-poruka", "nepoznato", "Ishod nije poznat. Spisak faktura se ponovo učitava — proverite status pre ponovnog pokušaja.");
      else poruka("np-faktura-poruka", "greska", greskaUpisa(g, "Status nije promenjen."));
      ucitajFakture();
    }

    async function napraviFakturu() {
      if(output10){if(output10.preview)return output10.preview();return;}
      if (saljeF || !trenutni || !stavke) return;
      var ids = izabrane(), klijent = $("np-klijent").value.trim(), pdv = Number($("np-pdv").value), nap = $("np-napomena").value.trim();
      if (!ids.length) { poruka("np-faktura-poruka", "greska", "Označite bar jednu nefakturisanu stavku."); return; }
      if (!klijent) { poruka("np-faktura-poruka", "greska", "Unesite naziv klijenta kome se faktura izdaje."); $("np-klijent").focus(); return; }
      if (pdv !== 0 && pdv !== 20) { poruka("np-faktura-poruka", "greska", "Izaberite stopu PDV-a sa spiska."); return; }
      if (!prijavljen()) { poruka("np-faktura-poruka", "greska", "Niste prijavljeni. Faktura nije napravljena."); return; }
      var telo = { predmet_id: trenutni.id, entry_ids: ids, klijent_naziv: klijent.slice(0, 300), pdv_stopa: pdv };
      if (nap) telo.napomena = nap.slice(0, 1000);
      var id = trenutni.id, korisnik = trenutni.korisnik;
      zakljucajFakturu(true); poruka("np-faktura-poruka", "ucitavanje", "Pravljenje nacrta fakture…");
      try { telo.request_key = await invoiceIntent(korisnik, id, telo); }
      catch (e) {
        if (istiPredmet(id, korisnik)) { zakljucajFakturu(false); poruka('np-faktura-poruka', 'greska', 'Zahtev nije mogao pouzdano da se sačuva u ovom pregledaču. Faktura nije zatražena.'); }
        return;
      }
      if (!istiPredmet(id, korisnik) || !prijavljen()) return;
      var r = await api.send("/billing/faktura", { telo: telo, token: sesija.token(), oblik: function (x) { return !!x.faktura && typeof x.faktura === "object"; } });
      if (!istiPredmet(id, korisnik)) return;
      zakljucajFakturu(false);
      if (r.ok) {
        var f = r.podaci && r.podaci.faktura;
        $("np-faktura-forma").reset();
        var replay = r.podaci.replay === true;
        poruka("np-faktura-poruka", r.podaci.audit_confirmed === false ? 'nepoznato' : 'uspeh',
          (replay ? 'Otvoren je već sačuvan zapis fakture br. ' : 'Napravljen je nacrt fakture br. ') + (tekst(f.broj_fakture) || '—') + ' na ' + rsd(f.iznos_sa_pdv) + '.'
          + (replay ? ' Nema nove fakture.' : ' Faktura nije izdata, nije poslata klijentu i nije prijavljena u SEF.')
          + (r.podaci.audit_confirmed === false ? ' Faktura je sačuvana; potvrda evidencije još nije dostupna.' : ''));
        ucitajStavke(); ucitajFakture();
        return;
      }
      var g = r.greska || {};
      if (g.ishodNepoznat) { poruka("np-faktura-poruka", "nepoznato", "Ishod nije poznat. Stavke i fakture se ponovo učitavaju — proverite da li je nacrt napravljen pre ponovnog pokušaja."); ucitajStavke(); ucitajFakture(); return; }
      if (g.kod === "CONFLICT") { poruka("np-faktura-poruka", "greska", "Neke stavke su u međuvremenu već na fakturi. Faktura nije napravljena; lista se ponovo učitava."); ucitajStavke(); return; }
      poruka("np-faktura-poruka", "greska", g.kod === "BAD_REQUEST" ? "Neke stavke ne pripadaju ovom predmetu. Faktura nije napravljena." : greskaUpisa(g, "Faktura nije napravljena."));
    }

    function postavi(predmet, aktivan) {
      if (trenutni && trenutni.id === predmet.id && trenutni.korisnik === sesija.stanje().korisnik) { if (aktivan) aktiviraj(); return; }
      ocisti();
      trenutni = { id: predmet.id, korisnik: sesija.stanje().korisnik, ucitano: false };
      if (aktivan) aktiviraj();
    }
    function aktiviraj() {
      if (!trenutni || trenutni.ucitano) return;
      trenutni.ucitano = true;
      ucitajTarife(); ucitajStavke(); ucitajTajmer(); ucitajFakture();
      ucitajIzdavanje();
    }

    async function ucitajIzdavanje() {
      var generation=++outputGeneration,id=trenutni.id,who=trenutni.korisnik;
      output10={loading:true};$('np-faktura-forma').hidden=true;
      var r=await api.get('/billing/predmet/'+encodeURIComponent(id)+'/izdavanje',{token:sesija.token(),oblik:function(x){return typeof x.enabled==='boolean';}});
      if(generation!==outputGeneration || !istiPredmet(id,who))return;
      if(r.ok && r.podaci.enabled===false){output10=null;$('np-faktura-forma').hidden=false;return;}
      var section=el('section','notice');section.id='np-output10';$('np-faktura-forma').after(section);
      if(!r.ok || !Array.isArray(r.podaci.clients) || !Array.isArray(r.podaci.invoices)){
        section.append(el('p',null,'Izdavanje nije dostupno. Sačuvani rad ostaje; osvežite pregled pre pokušaja.'));return;
      }
      output10={enabled:true};$('np-faktura-forma').hidden=false;zakljucajFakturu(false);
      $('np-faktura-forma').previousElementSibling.textContent='Izaberite radnje za pregled. Broj i izdata faktura nastaju tek posle izričitog odobrenja pregledanog obračuna; nema slanja ili SEF-a.';
      section.append(el('h3',null,'Pregled i izričito odobrenje fakture'),el('p',null,'Pregled ne dodeljuje broj. Odobrenje čuva fakturu; nema slanja, SEF-a ili plaćanja.'));
      function field(label,type){var l=el('label','field__label',label),input=el('input','field__input');input.type=type;input.setAttribute('aria-label',label);section.append(l,input);return input;}
      var select=el('select','field__input');select.setAttribute('aria-label','Klijent za izdavanje');
      var empty=el('option',null,'Izaberite potvrđenog klijenta predmeta');empty.value='';select.append(empty);
      r.podaci.clients.forEach(function(c){var opt=el('option',null,c.name+(c.eligible?'':' — podaci za izdavanje nisu potvrđeni'));opt.value=c.id;opt.disabled=!c.eligible;select.append(opt);});
      section.append(select);$('np-klijent').readOnly=true;
      var invoiceDate=field('Datum fakture','date'),dueDate=field('Datum dospeća','date'),basis=field('Potvrđeni osnov i stopa PDV-a','text');basis.maxLength=500;
      var noRate=el('option',null,'Izaberite potvrđenu stopu');noRate.value='';noRate.id='np-output10-pdv-empty';$('np-pdv').prepend(noRate);
      $('np-pdv').value='';
      var summary=el('p'),approve=el('button','btn','Odobri prikazani obračun i izdaj fakturu');approve.type='button';approve.disabled=true;
      var status=el('p');status.setAttribute('role','status');section.append(summary,approve,status);
      var plan=null,requestKey=null,busy=false,edits=0;
      function current(){return generation===outputGeneration && istiPredmet(id,who);}
      function invalidate(){edits++;plan=null;requestKey=null;approve.disabled=true;summary.textContent='Pregledajte aktuelne izabrane stavke pre odobrenja.';}
      select.onchange=function(){var c=r.podaci.clients.find(function(c){return c.id===select.value;});$('np-klijent').value=c?c.name:'';invalidate();};
      [invoiceDate,dueDate,basis,$('np-pdv'),$('np-napomena')].forEach(function(input){input.addEventListener('input',invalidate,{signal:signalZaPoljaIzdavanja()});});
      $('np-stavke').addEventListener('change',invalidate,{signal:signalZaIzdavanje()});
      output10.preview=async function(){
        if(busy || !current())return;
        var c=r.podaci.clients.find(function(c){return c.id===select.value;}),ids=izabrane();
        if(!c || !ids.length || !$('np-pdv').value || !invoiceDate.value || !dueDate.value || !basis.value.trim()){
          status.textContent='Izaberite stavke i klijenta i unesite oba datuma, stopu i potvrđeni osnov PDV-a.';return;
        }
        var body={predmet_id:id,entry_ids:ids,klijent_naziv:c.name,pdv_stopa:Number($('np-pdv').value),datum_dospeca:dueDate.value,
          napomena:$('np-napomena').value||null,
          output10:{client_id:c.id,tax_basis:basis.value,invoice_date:invoiceDate.value}};
        busy=true;invalidate();var editVersion=edits;status.textContent='Čitanje obračuna…';
        var preview=await api.send('/billing/faktura/pregled',{metod:'POST',telo:body,token:sesija.token(),oblik:function(x){return x.invoice_created===false && x.preview && typeof x.fingerprint==='string';}});
        busy=false;if(!current())return;
        if(editVersion!==edits){status.textContent='Unos je promenjen tokom pregleda. Ponovo pregledajte aktuelni obračun.';return;}
        if(!preview.ok){status.textContent='Obračun nije potvrđen. Ništa nije izdato.';return;}
        plan={body:body,fingerprint:preview.podaci.fingerprint};requestKey=root.crypto.randomUUID();approve.disabled=false;
        var p=preview.podaci.preview;summary.textContent='Osnovica: '+rsd(p.base_rsd)+' · PDV: '+rsd(p.vat_rsd)+' · Ukupno: '+rsd(p.total_rsd)+' · '+c.name;
        status.textContent='Pregled je spreman. Faktura i broj još ne postoje.';
      };
      async function file(path,type,params){var f=await api.preuzmi(path,{metod:'GET',parametri:params,token:sesija.token(),tip:type});if(!current())return;if(!f.ok){status.textContent='Fajl nije preuzet. Sačuvana faktura ostaje.';return;}var url=URL.createObjectURL(f.blob),a=el('a');a.href=url;a.download=f.ime||'Faktura';d.body.append(a);a.click();a.remove();setTimeout(function(){URL.revokeObjectURL(url);},10000);}
      function links(f){var line=el('p',null,'Faktura '+(f.number||f.broj_fakture)+' · '+f.status+' ');var pdf=el('button','btn','Preuzmi PDF fakture'),csv=el('button','btn','Preuzmi izveštaj fakture');pdf.type=csv.type='button';pdf.onclick=function(){file('/billing/faktura/'+encodeURIComponent(f.id)+'/pdf','application/pdf');};csv.onclick=function(){file('/billing/report/faktura/'+encodeURIComponent(f.id)+'.csv','text/csv',{predmet_id:id});};line.append(pdf,csv);section.append(line);}
      r.podaci.invoices.forEach(links);
      approve.onclick=async function(){
        if(busy || !plan || !current())return;busy=true;approve.disabled=true;
        var body=JSON.parse(JSON.stringify(plan.body));body.output10.expected_fingerprint=plan.fingerprint;body.output10.key=requestKey;body.output10.explicit_approval=true;
        var saved=await api.send('/billing/faktura',{metod:'POST',telo:body,token:sesija.token(),oblik:function(x){return x.success===true && x.faktura && x.faktura.predmet_id===id && x.faktura.status==='izdata';}});
        busy=false;if(!current())return;
        if(!saved.ok){status.textContent='Ishod izdavanja nije potvrđen. Osvežite sačuvane fakture pre ponavljanja; ništa nije poslato.';return;}
        status.textContent=saved.podaci.audit_confirmed===false?'Faktura je sačuvana; potvrda audit evidencije još nije dostupna. Proverite sačuvanu fakturu; ne izdajte novu.':'Faktura je sačuvana. Nije poslata i nije plaćena.';links(saved.podaci.faktura);plan=null;ucitajStavke();ucitajFakture();
      };
    }

    var izdavanjeController=null;
    function signalZaPoljaIzdavanja(){return signalZaIzdavanje();}
    function signalZaIzdavanje(){if(!izdavanjeController || izdavanjeController.signal.aborted)izdavanjeController=new AbortController();return izdavanjeController.signal;}

    /* N6: evidencija naplate (GET /billing/report/csv — sve stavke naloga od 1.1. tekuće godine, sa statusom fakture). */
    var csvZauzet = false;
    $("np-csv").addEventListener("click", async function () {
      if (csvZauzet || !trenutni) return;
      if (!prijavljen()) { poruka("np-csv-poruka", "greska", "Niste prijavljeni. Ništa nije preuzeto."); return; }
      var g = new Date().getFullYear();
      csvZauzet = true; $("np-csv").disabled = true; poruka("np-csv-poruka", "ucitavanje", "Pravljenje evidencije…");
      var r = await api.preuzmi("/billing/report/csv", { metod: "GET", parametri: { od: g + "-01-01", "do": g + "-12-31" }, token: sesija.token(), tip: "text/csv" });
      csvZauzet = false; $("np-csv").disabled = false;
      if (!r.ok) { poruka("np-csv-poruka", "greska", "Evidencija nije preuzeta (" + r.greska.kod + "). Ništa nije preuzeto."); return; }
      var url = URL.createObjectURL(r.blob), a = d.createElement("a");
      a.href = url; a.download = r.ime || ("evidencija-naplate-" + g + ".csv"); d.body.append(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 10000);
      poruka("np-csv-poruka", "uspeh", "Preuzeta je evidencija naplate za " + g + ". (sve stavke vašeg naloga, sa predmetom i statusom fakture).");
    });

    $("np-forma").addEventListener("submit", function (e) { e.preventDefault(); dodajStavku(); });
    $("np-faktura-forma").addEventListener("submit", function (e) { e.preventDefault(); napraviFakturu(); });
    $("np-tajmer-forma").addEventListener("submit", function (e) { e.preventDefault(); });
    $("np-tajmer-start").addEventListener("click", function () { tajmerRadnja("start"); });
    $("np-tajmer-stop").addEventListener("click", function () { tajmerRadnja("stop"); });
    var odjavi = sesija.naPromenu(function (novo, staro) { if (novo.korisnik !== staro.korisnik || novo.stanje !== staro.stanje) { tarife = null; $("np-tarifa").replaceChildren(); ocisti(); } });

    return { postavi: postavi, aktiviraj: aktiviraj, ocisti: ocisti, zaustavi: function () { odjavi(); ocisti(); } };
  }

  root.VxNaplataPredmeta = Object.freeze({ napravi: napravi });
})(window);
