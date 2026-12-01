/* Vindex V2 NG — savetnik (agent) na zahtev u predmetu, kroz čuvar citata (VCR001 T06, VCR002 T07).
 *
 * Ugovori (routers/multi_agent.py):
 *   GET  /api/agents/lista → {agenti:[{id, naziv, opis}]}   (zatvoren spisak; nudi se SAMO on)
 *   POST /api/agents/run {agent, task, predmet_id} → {odgovor, naziv, provera_citata, kontekst_predmeta}
 *        provera_citata.status: PROVERENI | NEPROVERENI | BEZ_CITATA | NEPOZNATO (pad provere — nikad „provereno“)
 *        Svaki citiran član je proveren protiv izvora iz pravne baze koje je savetnik dobio (kanonski čuvar,
 *        isti kao pravno pitanje); dokumenti predmeta nisu izvor za proveru zakona.
 *   VCR002 T05: POST /api/agents/run-parallel {task, predmet_id, agenti} → {rezultati:[{agent_id, stanje USPEH|NEUSPEH,
 *        odgovor, provera_citata}], kontekst_predmeta, uspesnih, neuspesnih}  — naplata po isporučenom odgovoru.
 *   VCR002 T06: POST /api/agents/pipeline {opis, pipeline, predmet_id} → {rezultati:[{korak, agent, stanje, output,
 *        provera_citata, naplacen}], kompletan, prekid, provera_citata_zavrsnog, kontekst_predmeta,
 *        potreban_pregled_advokata}  — izlaz koraka je nepoverljiv podatak za sledeći; završni nikad ne nasleđuje proveru.
 *   Nude se SAMO dve proverene kombinacije (ne proizvoljne). `Idempotency-Key` šalje api.send (mrežno ponavljanje = 1 izvršenje).
 *   `multi_agent` je profesionalna funkcija: 403 se saopštava, ne skriva; 402 = nema kredita, ništa nije pokrenuto.
 * Odgovor se prikazuje kao tekst (bez HTML-a). Generisanje se nikad ne ponavlja automatski (trošak).
 */
(function (root) {
  "use strict";

  var NAZIV = { intake: "Prijem i klasifikacija", research: "Pravno istraživanje", drafting: "Pisanje podnesaka",
                litigation: "Parnična strategija", billing: "Troškovi i naplata", deadline: "Rokovi" };
  var NACINI = {
    pojedinacno: { pomoc: "Jedan izabran savetnik. Naplaćuje se kao jedan poziv savetnika." },
    paralelno: { agenti: ["research", "litigation", "intake"], ruta: "/api/agents/run-parallel",
      naslov: "Tri pogleda istovremeno",
      pomoc: "Pravno istraživanje, parnična strategija i prijem rade istovremeno nad istim zadatkom. Naplaćuje se po jedan poziv za svakog savetnika koji odgovori; neuspeli se ne naplaćuju." },
    /* VCR002 RC FIX 2: niz je ISKLJUČEN. Pad radnika posle plaćenog koraka ostavlja plaćen rad nigde zabeležen,
     * a nova radnja ga ponovo naplaćuje (tests/test_vcr002_rc_fix2_niz_oporavak.py). Uključuje se tek kad postoji
     * trajna evidencija koraka i bezbedan oporavak — to traži novu šemu i posebno odobrenje. */
    niz: { iskljucen: true, agenti: ["research", "litigation", "drafting"], ruta: "/api/agents/pipeline",
      naslov: "Od istraživanja do nacrta",
      pomoc: "Istraživanje, zatim parnična strategija, zatim nacrt — svaki korak koristi prethodni kao nepoverljiv radni materijal. Svaki završen korak se naplaćuje kao jedan poziv; ako se niz prekine, završeni koraci ostaju vidljivi." },
  };
  var EMODZI = /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{2B00}-\u{2BFF}\u{FE0F}]/gu;
  function tekst(v) { return String(v == null ? "" : v).trim(); }
  function cisto(t) { return String(t || "").replace(/\*\*/g, "").replace(EMODZI, "").trim(); }

  function napravi(o) {
    var d = root.document, $ = function (id) { return d.getElementById(id); };
    var sesija = o.sesija, api = o.api;
    var officeUi = root.VxOfficeProfile && root.VxOfficeProfile.mount(o);
    if(officeUi)officeUi.host.addEventListener("change",function(){zakljucaj(salje);});
    var trenutni = null, katalog = null, gen = 0, k = null, kK = null, salje = false;
    var n10Opcije = null, n10Profil = null, n10Controller = null, n10Gen = 0, n10Busy = false;

    function odgovorKlijentu() { return $("ag-odgovor-klijentu").checked === true; }

    function el(tag, cls, t) { var e = d.createElement(tag); if (cls) e.className = cls; if (t != null) e.textContent = t; return e; }
    function poruka(id, st, t) { var n = $(id); if (!st) { n.hidden = true; n.textContent = ""; delete n.dataset.stanje; return; } n.hidden = false; n.dataset.stanje = st; n.textContent = t; }
    function nacin() { var v = $("ag-nacin").value; return NACINI.hasOwnProperty(v) ? v : "pojedinacno"; }
    function zakljucaj(da) {
      salje = da;
      var n06Dostupan = !!katalog && katalog.some(function (a) { return a.id === "drafting"; });
      var izborProfila = $("ag-n10-profile-choice").value;
      var profilPotvrdjen = !!(n10Opcije && n10Opcije.profili.some(function (p) {
        return p.profil_id === izborProfila && p.status === "CONFIRMED";
      }));
      var izborN06Validan = !odgovorKlijentu() || izborProfila === "basic" || profilPotvrdjen || (officeUi && officeUi.selection());
      $("ag-posalji").disabled = da || !katalog || (odgovorKlijentu() && (!n06Dostupan || !izborN06Validan));
      $("ag-n10-profile-choice").disabled = da;
      $("ag-nacin").disabled = da || odgovorKlijentu(); $("ag-agent").disabled = da || odgovorKlijentu();
      $("ag-posalji").textContent = da ? (nacin() === "pojedinacno" ? "Savetnik radi…" : "Savetnici rade…") : "Pokreni savetnika";
    }
    function ocistiOdgovor() {
      $("ag-odgovor").hidden = true; $("ag-odgovor-naslov").textContent = "";
      $("ag-citati").replaceChildren(); $("ag-tekst").replaceChildren(); poruka("ag-kontekst", null);
      poruka("ag-odgovor-klijentu-stanje", null); $("ag-otvori-nacrt").hidden = true; $("ag-otvori-nacrt").removeAttribute("href");
    }
    function ocisti() {
      gen++; if (k) k.abort(); if (kK) kK.abort(); k = null; kK = null;
      ocistiN10();
      trenutni = null; zakljucaj(false);
      $("ag-forma").reset(); $("ag-court-fields").hidden=true; $("ag-court-document").replaceChildren(); $("ag-court-service-source").replaceChildren(); $("ag-expert-fields").hidden=true; $("ag-expert-report").replaceChildren(); $("ag-expert-evidence").replaceChildren(); poruka("ag-stanje", null); ocistiOdgovor(); promeniNacin(); azurirajNamenu();
    }

    async function ucitajKatalog() {
      if (katalog) { zakljucaj(salje); return; }
      kK = new AbortController();
      var r = await api.get("/api/agents/lista", { token: sesija.token(), signal: kK.signal, oblik: function (x) { return Array.isArray(x.agenti); } });
      kK = null;
      if (!r.ok) { if (r.greska && r.greska.kod === "ABORTED") return; poruka("ag-stanje", "greska", "Spisak savetnika nije učitan. Savetnik trenutno nije dostupan."); return; }
      var lista = r.podaci.agenti.filter(function (a) { return a && NAZIV.hasOwnProperty(a.id); });
      if (!lista.length) { poruka("ag-stanje", "greska", "Nijedan savetnik nije dostupan."); return; }
      katalog = lista;
      var s = $("ag-agent"); s.replaceChildren();
      lista.forEach(function (a) { var op = el("option", null, NAZIV[a.id]); op.value = a.id; s.append(op); });
      /* Kombinovani načini se nude SAMO ako server nudi sve njihove savetnike. */
      Object.keys(NACINI).forEach(function (n) {
        var ag = NACINI[n].agenti; if (!ag) return;
        var op = $("ag-nacin").querySelector('option[value="' + n + '"]');
        if (op) op.disabled = !!NACINI[n].iskljucen || !ag.every(function (id) { return lista.some(function (a) { return a.id === id; }); });
      });
      opis(); promeniNacin(); zakljucaj(salje);
    }
    function opis() {
      var a = (katalog || []).filter(function (x) { return x.id === $("ag-agent").value; })[0];
      $("ag-agent-pomoc").textContent = a ? cisto(a.opis) : "";
    }
    function promeniNacin() {
      var n = nacin();
      $("ag-agent-polje").hidden = n !== "pojedinacno";
      $("ag-nacin-pomoc").textContent = NACINI[n].pomoc;
    }
    function azurirajNamenu() {
      var aktivna = odgovorKlijentu();
      $("ag-poruka-klijenta-polje").hidden = !aktivna;
      $("ag-n10-profile").hidden = !aktivna;
      $("ag-poruka-klijenta").required = aktivna;
      if (aktivna) {
        $("ag-nacin").value = "pojedinacno";
        if (katalog && katalog.some(function (a) { return a.id === "drafting"; })) $("ag-agent").value = "drafting";
        if (trenutni && !n10Opcije && !n10Busy) ucitajN10Opcije(false);
        opis(); promeniNacin();
      } else {
        $("ag-n10-profile-choice").value = "";
        $("ag-n10-panel").hidden = true;
        $("ag-n10-manage").setAttribute("aria-expanded", "false");
      }
      zakljucaj(salje);
    }

    function prikaziCitate(p, ul, uvod) {
      ul = ul || $("ag-citati"); ul.replaceChildren(); uvod = uvod || "";
      function upozorenje(kljuc, naslov, telo, nivo) {
        var li = el("li", nivo === "ok" ? "warn warn--ok" : "warn"); li.dataset.kljuc = kljuc;
        li.append(el("p", "warn__title", uvod + naslov)); if (telo) li.append(telo); ul.append(li);
      }
      var st = p && tekst(p.status);
      if (st === "PROVERENI") { upozorenje("citati-provereni", "Svi citirani članovi (" + p.ukupno + ") potvrđeni su u izvorima iz pravne baze.", null, "ok"); return; }
      if (st === "BEZ_CITATA") { upozorenje("bez-citata", "Odgovor ne citira članove zakona.", null, "ok"); return; }
      if (st === "NEPROVERENI") {
        var n = (p.neprovereni || []).length;
        var lista = el("ul", "warn__list");
        (p.neprovereni || []).forEach(function (c) {
          lista.append(el("li", null, "Član " + tekst(c.clan) + (c.zakon ? " (" + tekst(c.zakon) + ")" : "") + (c.razlog ? " — " + tekst(c.razlog) : "")));
        });
        upozorenje("citati-neprovereni", n + (n === 1 ? " citiran član nije potvrđen" : " citiranih članova nije potvrđeno") + " u pravnoj bazi. Proverite u izvoru pre upotrebe.", lista);
        return;
      }
      upozorenje("citati-nepoznato", "Provera citata nije izvršena. Ne oslanjajte se na navedene članove bez provere u izvoru.", null);
    }
    function prikaziTekst(t, telo, nivo) {
      telo = telo || $("ag-tekst"); if (!nivo) telo.replaceChildren();
      var pasus = [], h = nivo || "h4";
      function zatvori() { var x = cisto(pasus.join("\n")); if (x) telo.append(el("p", "answer__p", x)); pasus = []; }
      String(t || "").replace(/\r\n/g, "\n").split("\n").forEach(function (r) {
        var m = /^\s*#{1,6}\s*(.*)$/.exec(r);
        if (m) { zatvori(); var x = cisto(m[1]); if (x) telo.append(el(h, "answer__h", x)); return; }
        if (!r.trim()) { zatvori(); return; }
        pasus.push(r);
      });
      zatvori();
    }
    /* QA-08: „predmet pročitan“ (kp) NIJE „dokumenti pročitani“. Šta je savetnik stvarno dobio javlja server
     * (`izvori_predmeta`); bez te evidencije se ne tvrdi da je savet zasnovan na dokumentima. */
    function oznake(lista) {
      var a = (Array.isArray(lista) ? lista : []).map(function (x) { return tekst(x && x.oznaka); }).filter(Boolean);
      return a.slice(0, 12).join(", ") + (a.length > 12 ? " i još " + (a.length - 12) : "");
    }
    function prikaziKontekst(kp, iz) {
      if (kp === false) { poruka("ag-kontekst", "nepoznato", "Podaci ovog predmeta NISU pročitani; savet je opšti."); return; }
      if (kp !== true) return;
      if (!iz || typeof iz !== "object") { poruka("ag-kontekst", "nepoznato", "Predmet je pročitan, ali nije utvrđeno koje je dokumente savetnik dobio."); return; }
      var uk = Array.isArray(iz.ukljuceni) ? iz.ukljuceni : [], n = iz.dokumenata_u_predmetu;
      var del = uk.filter(function (u) { return !u.potpun; });
      var t;
      if (iz.greska_citanja) t = "Dokumenti predmeta nisu (potpuno) pročitani zbog greške. Ne oslanjajte se na savet kao na pregled dokumenata.";
      else if (!n) t = "Predmet je pročitan, ali nema dokumenata; savet nije zasnovan na dokumentima.";
      else if (!uk.length) t = "Savetnik nije dobio tekst nijednog od " + n + " dokumenata predmeta.";
      else t = "Savetnik je dobio tekst " + uk.length + " od " + n + " dokumenata: " + oznake(uk) + "."
        + (del.length ? " Delimično (samo početak): " + oznake(del) + "." : "")
        + (iz.izostavljenih_ukupno ? " Ostali (" + iz.izostavljenih_ukupno + ") nisu pročitani u ovom odgovoru — za određeni dokument navedite njegov redni broj, npr. DOK-01." : "");
      var nisu = (Array.isArray(iz.trazeni_nisu_dostavljeni) ? iz.trazeni_nisu_dostavljeni : []).map(function (x) {
        return tekst(x.oznaka) + (x.razlog === "NE_POSTOJI" ? " ne postoji u ovom predmetu" : x.razlog === "BEZ_TEKSTA" ? " nema izdvojen tekst"
          : x.razlog === "OGRANICENJE" ? " nije dostavljen (ograničenje broja dokumenata)" : " nije pročitan (nije utvrđeno zašto)");
      });
      var visak = (Number(iz.trazenih_nedostavljenih_ukupno) || 0) - nisu.length;
      if (nisu.length) t += " Traženo, a NIJE pročitano: " + nisu.join("; ") + (visak > 0 ? " i još " + visak : "") + ".";
      var potpun = !iz.greska_citanja && n > 0 && iz.svi_dokumenti_u_celini === true && !nisu.length;
      poruka("ag-kontekst", potpun ? "uspeh" : "nepoznato", t);
    }
    function upozoriNedostavljene(lista, ime) {
      var oz = (Array.isArray(lista) ? lista : []).map(tekst).filter(Boolean);
      if (oz.length) upozorenjeVrh("nedostavljeni", (ime ? ime + ": " : "") + "odgovor pominje " + oz.join(", ")
        + ", čiji tekst savetnik nije dobio — te tvrdnje nisu proverene u izvoru.");
    }
    /* Jedan rezultat kombinovanog rada: naslov, stanje, SOPSTVENA provera citata, tekst. */
    function blokRezultata(agent, stanje, provera, odgovor, napomena) {
      var s = el("section", "ag-rez"); s.dataset.agent = agent; s.dataset.stanje = stanje;
      s.append(el("h4", "answer__h ag-rez__naslov", (NAZIV[agent] || "Savetnik") + (stanje === "USPEH" ? "" : " — nije uspeo")));
      if (stanje === "USPEH") {
        var ul = el("ul", "warns"); ul.setAttribute("aria-label", "Provera citata: " + (NAZIV[agent] || "savetnik"));
        s.append(ul); prikaziCitate(provera, ul);
        var telo = el("div", "ag-rez__telo"); s.append(telo); prikaziTekst(odgovor, telo, "h5");
      } else {
        s.append(el("p", "notice", napomena || "Ovaj savetnik nije odgovorio i nije naplaćen."));
      }
      $("ag-tekst").append(s);
    }
    function upozorenjeVrh(kljuc, naslov, nivo) {
      var li = el("li", nivo === "ok" ? "warn warn--ok" : "warn"); li.dataset.kljuc = kljuc;
      li.append(el("p", "warn__title", naslov)); $("ag-citati").append(li);
    }

    function n10Status(stanje, porukaTekst) {
      var n = $("ag-n10-state");
      if (!porukaTekst) { n.hidden = true; n.textContent = ""; delete n.dataset.stanje; return; }
      n.hidden = false; n.dataset.stanje = stanje || "ucitavanje"; n.textContent = porukaTekst;
    }
    function n10Stil(p) { return p && p.stil && typeof p.stil === "object" ? p.stil : {}; }
    function n10Current(seq, id, uid) {
      var s = sesija.stanje();
      return seq === n10Gen && trenutni && trenutni.id === id && trenutni.korisnik === uid
        && s.stanje === sesija.STANJA.PRIJAVLJEN && s.korisnik === uid && odgovorKlijentu();
    }
    function n10BusyState(v) {
      n10Busy = v;
      ["ag-n10-refresh", "ag-n10-propose", "ag-n10-save", "ag-n10-confirm", "ag-n10-revoke"].forEach(function (id) {
        var e = $(id); if (e) e.disabled = v;
      });
      osveziBrojIzabranih();
      zakljucaj(salje);
    }
    function ocistiN10() {
      n10Gen++;
      // Let an already-sent request settle so the identity/generation guard below
      // is exercised even when the response arrives after logout or account change.
      // Its result is never rendered into the next user's view.
      n10Controller = null; n10Opcije = null; n10Profil = null; n10Busy = false;
      $("ag-n10-examples").replaceChildren(); $("ag-n10-profiles").replaceChildren();
      $("ag-n10-profile-choice").replaceChildren();
      var blank = el("option", null, "Izaberite osnovni način ili potvrđeni lični profil…"); blank.value = "";
      var basic = el("option", null, "Osnovni način — bez ličnog profila"); basic.value = "basic";
      $("ag-n10-profile-choice").append(blank, basic); $("ag-n10-profile-choice").value = "";
      $("ag-n10-panel").hidden = true; $("ag-n10-manage").setAttribute("aria-expanded", "false");
      $("ag-n10-editor").hidden = true; n10Status(null, null);
    }
    function n10NazivProfila(p) {
      return p.status === "PROPOSED" ? "Predlog nije potvrđen"
        : p.status === "CONFIRMED" ? "Potvrđen lični profil" : "Opozvan profil";
    }
    function n10LabelPrimer(id) {
      var row = n10Opcije && n10Opcije.primeri.find(function (x) { return x.id === id; });
      if (!row) return "Izvor primera više nije prikazan";
      var datum = typeof row.created_at === "string" ? row.created_at.slice(0, 10) : "";
      return row.predmet_naziv + (datum ? " · " + datum : "");
    }
    function osveziBrojIzabranih() {
      var count = $("ag-n10-examples").querySelectorAll("input[type=checkbox]:checked").length;
      var btn = $("ag-n10-propose");
      if (btn) btn.disabled = n10Busy || count < 3 || count > 5;
    }
    function n10RenderOpcije(data) {
      n10Opcije = data;
      var examples = $("ag-n10-examples"); examples.replaceChildren();
      data.primeri.forEach(function (row) {
        var li = el("li", "n10-profile__example"), label = el("label", "field__label");
        var check = d.createElement("input"); check.type = "checkbox"; check.value = row.id;
        check.addEventListener("change", osveziBrojIzabranih);
        label.append(check, d.createTextNode(" " + row.predmet_naziv
          + (typeof row.created_at === "string" ? " · " + row.created_at.slice(0, 10) : "")));
        li.append(label); examples.append(li);
      });
      if (!data.primeri.length) {
        var empty = el("li", "field__help", "Nema trenutno dostupnih odobrenih odgovora za izbor. Možete nastaviti osnovnim načinom, bez profila.");
        examples.append(empty);
      }
      var choice = $("ag-n10-profile-choice"), selected = choice.value;
      choice.replaceChildren();
      var blank = el("option", null, "Izaberite osnovni način ili potvrđeni lični profil…"); blank.value = "";
      var basic = el("option", null, "Osnovni način — bez ličnog profila"); basic.value = "basic";
      choice.append(blank, basic);
      data.profili.filter(function (p) { return p.status === "CONFIRMED"; }).forEach(function (p) {
        var opt = el("option", null, "Moj potvrđeni stil — verzija " + p.verzija); opt.value = p.profil_id; choice.append(opt);
      });
      choice.value = selected && Array.prototype.some.call(choice.options, function (x) { return x.value === selected; }) ? selected : "";
      var list = $("ag-n10-profiles"); list.replaceChildren();
      data.profili.forEach(function (p) {
        var li = el("li", "n10-profile__item");
        var details = el("span", "n10-profile__item-text", n10NazivProfila(p) + " · verzija " + p.verzija);
        var open = el("button", "text-btn", "Pregledaj"); open.type = "button";
        open.addEventListener("click", function () { ucitajN10Profil(p.profil_id); });
        li.append(details, open); list.append(li);
      });
      if (!data.profili.length) list.append(el("li", "field__help", "Još nema ličnih profila."));
      if (data.nedostupni_profili) n10Status("nepoznato", "Neki raniji profili nisu mogli da se provere i zato nisu ponuđeni.");
      else if (!data.primeri.length) n10Status("nepoznato", "Nema dostupnih primera; osnovni način rada ostaje dostupan.");
      else n10Status("uspeh", "Primeri i lični profili učitani su sa servera za ovaj nalog.");
      osveziBrojIzabranih(); zakljucaj(salje);
    }
    async function ucitajN10Opcije(silent) {
      if (!trenutni || !odgovorKlijentu() || n10Busy) return;
      var id = trenutni.id, uid = trenutni.korisnik, seq = ++n10Gen;
      if (n10Controller) n10Controller.abort();
      n10Controller = new AbortController(); n10BusyState(true);
      if (!silent) n10Status("ucitavanje", "Učitavam vaše primere i profile…");
      var r = await api.get("/api/style/profil/odgovor-klijentu/opcije", {
        token: sesija.token(), signal: n10Controller.signal,
        oblik: function (x) { return Array.isArray(x.primeri) && Array.isArray(x.profili)
          && Number.isInteger(x.nedostupni_profili); }
      });
      if (!n10Current(seq, id, uid)) return;
      n10Controller = null; n10BusyState(false);
      if (!r.ok) {
        n10Opcije = null;
        n10Status("greska", "Primeri i profili nisu pouzdano učitani. Osnovni način rada možete izabrati ako je dostupan.");
        return;
      }
      n10RenderOpcije(r.podaci);
    }
    function n10StyleFromForm() {
      var list = $("ag-n10-list-style").value;
      return { ton: $("ag-n10-tone").value, duzina_recenice: $("ag-n10-sentence").value,
        preferira_bullet_liste: list === "bullets", preferira_numerisane_tacke: list === "numbered" };
    }
    function n10FillEditor(profile) {
      n10Profil = profile;
      var style = n10Stil(profile), proposed = profile.status === "PROPOSED", confirmed = profile.status === "CONFIRMED";
      $("ag-n10-editor").hidden = false;
      $("ag-n10-editor-meta").textContent = n10NazivProfila(profile) + " · lični opseg · verzija " + profile.verzija
        + (profile.status === "REVOKED" ? ". Ne primenjuje se na nove zadatke." : ".");
      $("ag-n10-tone").value = style.ton || "neutralan";
      $("ag-n10-sentence").value = style.duzina_recenice || "srednja";
      $("ag-n10-list-style").value = style.preferira_bullet_liste ? "bullets"
        : style.preferira_numerisane_tacke ? "numbered" : "none";
      ["ag-n10-tone", "ag-n10-sentence", "ag-n10-list-style", "ag-n10-save"].forEach(function (id) { $(id).disabled = n10Busy || !proposed; });
      $("ag-n10-confirm").hidden = !proposed;
      $("ag-n10-confirm").disabled = n10Busy || !proposed;
      $("ag-n10-revoke").hidden = !confirmed;
      $("ag-n10-revoke").disabled = n10Busy || !confirmed;
      var labels = (profile.primeri || []).map(function (x) { return n10LabelPrimer(x.staging_id); });
      $("ag-n10-samples-used").textContent = "Izabrani odobreni primeri: " + labels.join("; ");
    }
    async function n10ReadProfile(profileId, seq, id, uid, signal) {
      var r = await api.get("/api/style/profil/odgovor-klijentu/" + encodeURIComponent(profileId), {
        token: sesija.token(), signal: signal,
        oblik: function (x) { return x.profil_id === profileId && Number.isInteger(x.verzija)
          && ["PROPOSED", "CONFIRMED", "REVOKED"].indexOf(x.status) >= 0 && typeof x.kandidat_sha256 === "string"; }
      });
      return n10Current(seq, id, uid) ? r : null;
    }
    async function ucitajN10Profil(profileId) {
      if (!trenutni || n10Busy) return;
      var id = trenutni.id, uid = trenutni.korisnik, seq = ++n10Gen;
      if (n10Controller) n10Controller.abort();
      n10Controller = new AbortController(); n10BusyState(true); n10Status("ucitavanje", "Proveravam sačuvani profil…");
      var r = await n10ReadProfile(profileId, seq, id, uid, n10Controller.signal);
      if (!r || !n10Current(seq, id, uid)) return;
      n10Controller = null; n10BusyState(false);
      if (!r.ok) { n10Status("greska", "Profil nije mogao pouzdano da se učita. Nije promenjen."); return; }
      n10FillEditor(r.podaci); n10Status("uspeh", "Profil je učitan iz vašeg naloga. Pregled ili potvrda ne menja druge profile.");
    }
    async function n10RefreshAfterWrite(profileId, expected, successText) {
      var id = trenutni.id, uid = trenutni.korisnik, seq = ++n10Gen;
      if (n10Controller) n10Controller.abort();
      n10Controller = new AbortController(); n10BusyState(true);
      var r = await n10ReadProfile(profileId, seq, id, uid, n10Controller.signal);
      if (!r || !n10Current(seq, id, uid)) return;
      n10Controller = null; n10BusyState(false);
      if (!r.ok) { n10Status("nepoznato", "Zahtev je poslat, ali sačuvano stanje nije potvrđeno. Osvežite profile pre nove odluke."); return; }
      var p = r.podaci;
      if (expected && (p.status !== expected.status || p.verzija !== expected.verzija || p.kandidat_sha256 !== expected.sha)) {
        n10FillEditor(p); n10Status("nepoznato", "Server je vratio drugačije stanje od očekivanog. Proverite prikaz; ništa nije pretpostavljeno.");
        await ucitajN10Opcije(true); return;
      }
      n10FillEditor(p); n10Status("uspeh", successText);
      await ucitajN10Opcije(true);
    }
    async function n10Propose() {
      if (!trenutni || n10Busy || !n10Opcije) return;
      var ids = Array.prototype.map.call($("ag-n10-examples").querySelectorAll("input[type=checkbox]:checked"), function (x) { return x.value; });
      if (ids.length < 3 || ids.length > 5) { n10Status("greska", "Izaberite od 3 do 5 odobrenih odgovora."); return; }
      var id = trenutni.id, uid = trenutni.korisnik, seq = ++n10Gen;
      if (n10Controller) n10Controller.abort();
      n10Controller = new AbortController(); n10BusyState(true); n10Status("ucitavanje", "Tražim neaktivan predlog od izabranih primera…");
      var r = await api.send("/api/style/profil/odgovor-klijentu/predlog", {
        telo: { primeri_ids: ids }, token: sesija.token(), signal: n10Controller.signal,
        oblik: function (x) { return x.status === "PROPOSED" && x.opseg === "USER" && x.verzija === 1; }
      });
      if (!n10Current(seq, id, uid)) return;
      n10Controller = null; n10BusyState(false);
      if (!r.ok || !r.podaci) {
        n10Status(r.greska && r.greska.ishodNepoznat ? "nepoznato" : "greska",
          r.greska && r.greska.ishodNepoznat ? "Ishod predloga nije poznat. Ne šaljem ponovo; osvežite profile i proverite stanje." : "Predlog nije potvrđen. Izbor primera ostaje sačuvan samo u ovom prikazu.");
        if (r.greska && r.greska.ishodNepoznat) await ucitajN10Opcije(true);
        return;
      }
      n10FillEditor(r.podaci); n10Status("ucitavanje", "Proveravam sačuvani predlog…");
      await n10RefreshAfterWrite(r.podaci.profil_id, { status: "PROPOSED", verzija: r.podaci.verzija, sha: r.podaci.kandidat_sha256 },
        "Predlog je sačuvan i ostaje neaktivan. Pregledajte ili izmenite pravila pre potvrde.");
    }
    async function n10Save() {
      if (!n10Profil || n10Profil.status !== "PROPOSED" || n10Busy) return;
      var p = n10Profil, id = trenutni.id, uid = trenutni.korisnik, seq = ++n10Gen;
      if (n10Controller) n10Controller.abort();
      n10Controller = new AbortController(); n10BusyState(true); n10Status("ucitavanje", "Čuvam izmenu predloga…");
      var r = await api.send("/api/style/profil/odgovor-klijentu/" + encodeURIComponent(p.profil_id), {
        metod: "PATCH", telo: { verzija: p.verzija, kandidat_sha256: p.kandidat_sha256, stil: n10StyleFromForm() },
        token: sesija.token(), signal: n10Controller.signal,
        oblik: function (x) { return x.status === "PROPOSED" && x.opseg === "USER" && x.verzija === p.verzija + 1; }
      });
      if (!n10Current(seq, id, uid)) return;
      n10Controller = null; n10BusyState(false);
      if (!r.ok || !r.podaci) {
        n10Status(r.greska && r.greska.ishodNepoznat ? "nepoznato" : "greska", "Izmena nije potvrđena. Ponovo učitajte profil pre nove odluke.");
        if (r.greska && r.greska.ishodNepoznat) await ucitajN10Profil(p.profil_id);
        return;
      }
      await n10RefreshAfterWrite(p.profil_id, { status: "PROPOSED", verzija: r.podaci.verzija, sha: r.podaci.kandidat_sha256 },
        "Izmena je sačuvana kao nova neaktivna verzija. Potvrdite je tek posle pregleda.");
    }
    async function n10Confirm() {
      if (!n10Profil || n10Profil.status !== "PROPOSED" || n10Busy) return;
      var p = n10Profil, id = trenutni.id, uid = trenutni.korisnik, seq = ++n10Gen;
      if (n10Controller) n10Controller.abort();
      n10Controller = new AbortController(); n10BusyState(true); n10Status("ucitavanje", "Potvrđujem tačno pregledanu verziju…");
      var r = await api.send("/api/style/profil/odgovor-klijentu/" + encodeURIComponent(p.profil_id) + "/potvrdi", {
        telo: { verzija: p.verzija, kandidat_sha256: p.kandidat_sha256 }, token: sesija.token(), signal: n10Controller.signal,
        oblik: function (x) { return x.status === "CONFIRMED" && x.opseg === "USER" && x.verzija === p.verzija; }
      });
      if (!n10Current(seq, id, uid)) return;
      if (!r.ok || !r.podaci) {
        n10BusyState(false); n10Controller = null;
        n10Status(r.greska && r.greska.ishodNepoznat ? "nepoznato" : "greska", "Potvrda nije prikazana kao uspešna dok server ne potvrdi njeno stanje.");
        await n10RefreshAfterWrite(p.profil_id, null, "Profil je ponovo učitan.");
        return;
      }
      await n10RefreshAfterWrite(p.profil_id, { status: "CONFIRMED", verzija: p.verzija, sha: p.kandidat_sha256 },
        "Server je ponovo učitao i potvrdio upravo pregledanu verziju. Profil nije automatski izabran za zadatak.");
    }
    async function n10Revoke() {
      if (!n10Profil || n10Profil.status !== "CONFIRMED" || n10Busy) return;
      var p = n10Profil, id = trenutni.id, uid = trenutni.korisnik, seq = ++n10Gen;
      if (n10Controller) n10Controller.abort();
      n10Controller = new AbortController(); n10BusyState(true); n10Status("ucitavanje", "Tražim opoziv za buduću primenu…");
      var r = await api.send("/api/style/profil/odgovor-klijentu/" + encodeURIComponent(p.profil_id) + "/opozovi", {
        token: sesija.token(), signal: n10Controller.signal,
        oblik: function (x) { return x.status === "REVOKED" && x.opseg === "USER"; }
      });
      if (!n10Current(seq, id, uid)) return;
      if (!r.ok || !r.podaci) {
        n10BusyState(false); n10Controller = null;
        n10Status(r.greska && r.greska.ishodNepoznat ? "nepoznato" : "greska", "Opoziv nije prikazan kao uspešan. Ponovo učitajte stanje pre nove primene.");
        await n10RefreshAfterWrite(p.profil_id, null, "Profil je ponovo učitan.");
        return;
      }
      await n10RefreshAfterWrite(p.profil_id, { status: "REVOKED", verzija: p.verzija, sha: p.kandidat_sha256 },
        "Server je potvrdio opoziv. Profil se neće nuditi za buduće odgovore.");
      if ($("ag-n10-profile-choice").value === p.profil_id) $("ag-n10-profile-choice").value = "";
      zakljucaj(salje);
    }
    async function n10PrikaziPotvrduNacrta(stageId, profileId, generation, uid) {
      var r = await api.get("/api/staging/" + encodeURIComponent(stageId), {
        token: sesija.token(), signal: k && k.signal,
        oblik: function (x) { return !!x && typeof x.client_reply === "object"; }
      });
      if (generation !== gen || !trenutni || trenutni.korisnik !== uid || sesija.stanje().korisnik !== uid) return;
      if (!r.ok || !r.podaci) {
        poruka("ag-odgovor-klijentu-stanje", "nepoznato", "Nacrt je prihvaćen za pregled, ali sačuvani trag profila nije mogao ponovo da se učita. Ne pretpostavljajte da je profil primenjen.");
        return;
      }
      var provenance = r.podaci.client_reply.radni_paket && r.podaci.client_reply.radni_paket.n09_potvrdjeni_profil;
      var osnova = "Ručno uneta poruka nije potvrđen email. Radni nacrt nije odobren niti poslat. ";
      if (profileId) {
        if (provenance && provenance.profil_id === profileId && provenance.opseg === "USER") {
          poruka("ag-odgovor-klijentu-stanje", "uspeh", osnova + "Radni nacrt je sačuvan za pregled. Serverov sačuvani trag potvrđuje upotrebu vašeg ličnog profila, verzija " + provenance.verzija + ".");
        } else {
          poruka("ag-odgovor-klijentu-stanje", "nepoznato", osnova + "Nacrt je sačuvan za pregled, ali serverov trag ne potvrđuje izabrani profil. Nije prikazan kao primenjen.");
        }
      } else if (!provenance) {
        poruka("ag-odgovor-klijentu-stanje", "uspeh", osnova + "Radni nacrt je sačuvan za pregled bez ličnog profila.");
      } else {
        poruka("ag-odgovor-klijentu-stanje", "nepoznato", osnova + "Serverov trag sadrži lični profil iako je izabran osnovni način. Proverite sačuvani nacrt; stanje nije pretpostavljeno.");
      }
    }

    function prikaziParalelno(p) {
      var rez = Array.isArray(p.rezultati) ? p.rezultati : [];
      $("ag-odgovor-naslov").textContent = NACINI.paralelno.naslov;
      $("ag-citati").replaceChildren();
      var neusp = rez.filter(function (x) { return x.stanje !== "USPEH"; }).length;
      if (neusp) upozorenjeVrh("delimicno", "Odgovorilo je " + (rez.length - neusp) + " od " + rez.length + " savetnika. Savetnici koji nisu odgovorili nisu naplaćeni.");
      upozorenjeVrh("pregled", "Radni materijal: pre upotrebe ga mora pregledati advokat. Citati su provereni za svakog savetnika posebno.", "ok");
      prikaziKontekst(p.kontekst_predmeta, p.izvori_predmeta);
      rez.forEach(function (x) { if (x.stanje === "USPEH") upozoriNedostavljene(x.pominje_nedostavljene, NAZIV[x.agent_id]); });
      $("ag-tekst").replaceChildren();
      rez.forEach(function (x) { blokRezultata(x.agent_id, x.stanje === "USPEH" ? "USPEH" : "NEUSPEH", x.provera_citata, x.odgovor); });
    }
    function prikaziNiz(p) {
      var rez = Array.isArray(p.rezultati) ? p.rezultati : [];
      $("ag-odgovor-naslov").textContent = NACINI.niz.naslov;
      $("ag-citati").replaceChildren();
      if (!p.kompletan) {
        var kor = p.prekid && p.prekid.korak ? p.prekid.korak : rez.length;
        upozorenjeVrh("prekinut", "Niz je prekinut na koraku " + kor + ". Završeni koraci su prikazani i naplaćeni; prekinuti nije naplaćen.");
      }
      var zav = $("ag-citati"), li = el("li", "warn__grupa"); li.dataset.kljuc = "zavrsni";
      var ul = el("ul", "warns"); li.append(ul); zav.append(li);
      prikaziCitate(p.provera_citata_zavrsnog, ul, "Završni odgovor: ");
      upozorenjeVrh("pregled", "Radni materijal, ne pravni zaključak: pre upotrebe ga mora pregledati advokat. Provera citata ranijeg koraka ne važi za završni odgovor.", "ok");
      prikaziKontekst(p.kontekst_predmeta, p.izvori_predmeta);
      $("ag-tekst").replaceChildren();
      rez.forEach(function (x) {
        blokRezultata(x.agent, x.stanje === "USPEH" ? "USPEH" : "NEUSPEH", x.provera_citata, x.output,
          "Ovaj korak nije izvršen i nije naplaćen.");
      });
    }

    async function pokreni() {
      if (salje || !trenutni || !katalog) return;
      var expert = $("ag-expert").checked, court = $("ag-court").checked;
      var n06 = odgovorKlijentu(), n = nacin(), agent = $("ag-agent").value, zadatak = $("ag-zadatak").value.trim();
      var porukaKlijenta = n06 ? $("ag-poruka-klijenta").value.trim() : "";
      var n10Selection = null;
      var opcija = $("ag-nacin").querySelector('option[value="' + n + '"]');
      if (opcija && opcija.disabled) { poruka("ag-stanje", "greska", "Ovaj način rada trenutno nije dostupan."); return; }
      if (n06 && (n !== "pojedinacno" || agent !== "drafting" || !katalog.some(function (a) { return a.id === "drafting"; }))) {
        poruka("ag-stanje", "greska", "Odgovor klijentu nije dostupan kroz izabrani tip savetnika."); return;
      }
      if (n === "pojedinacno" && (!NAZIV.hasOwnProperty(agent) || !katalog.some(function (a) { return a.id === agent; }))) { poruka("ag-stanje", "greska", "Izaberite savetnika sa spiska."); return; }
      if (zadatak.length < 10) { poruka("ag-stanje", "greska", "Opišite zadatak (bar 10 znakova)."); $("ag-zadatak").focus(); return; }
      // A confirmed task may be saved while its concrete message is still missing.
      if (n06) {
        var profileChoice = $("ag-n10-profile-choice").value;
        if (profileChoice !== "basic" && !(officeUi && officeUi.selection() && !profileChoice)) {
          var selectedProfile = n10Opcije && n10Opcije.profili.find(function (p) {
            return p.profil_id === profileChoice && p.status === "CONFIRMED" && p.opseg === "USER";
          });
          if (!selectedProfile) { poruka("ag-stanje", "greska", "Izabrani lični profil nije potvrđen ili više nije dostupan. Osvežite prikaz."); return; }
          n10Selection = selectedProfile.profil_id;
        }
      }
      var moja = ++gen, id = trenutni.id, korisnik = sesija.stanje().korisnik;
      k = new AbortController(); zakljucaj(true); ocistiOdgovor();
      var zahtev;
      if (n === "pojedinacno") {
        poruka("ag-stanje", "ucitavanje", "Savetnik radi i proverava citate… (do minut)");
        var telo = { agent: agent, task: zadatak.slice(0, 2000), predmet_id: id };
        if (n06) {
          telo.namena = "odgovor_klijentu"; telo.poruka_klijenta = porukaKlijenta.slice(0, 10000);
          if(!porukaKlijenta)telo.sacuvaj_pripremu=true;
          if (n10Selection) telo.profil_stila_odgovora_id = n10Selection;
        }
        if (court) {
          if(n06 || expert){zakljucaj(false);poruka("ag-stanje","greska","Izaberite jednu namenu.");return;}
          telo.agent="drafting";telo.namena="pregled_sudskog_poziva";telo.sudski_dokument_id=$("ag-court-document").value;
          if(!telo.sudski_dokument_id)telo.sacuvaj_pripremu=true;
          if($("ag-court-service-quote").value.trim())telo.potvrdjena_dostava={dokument_id:$("ag-court-service-source").value,citat:$("ag-court-service-quote").value};
        }
        if (expert) {
          if (n06) { zakljucaj(false); poruka("ag-stanje","greska","Izaberite samo jednu namenu."); return; }
          telo.agent="drafting"; telo.namena="pregled_nalaza"; telo.nalaz_id=$("ag-expert-report").value; telo.radnja_nalaza=$("ag-expert-action").value;
          if(!telo.nalaz_id)telo.sacuvaj_pripremu=true;
          if(telo.radnja_nalaza==="primedbe")telo.oslonci_nalaza=[{dokument_id:telo.nalaz_id,citat:$("ag-expert-quote").value},{dokument_id:$("ag-expert-evidence").value,citat:$("ag-expert-evidence-quote").value}];
        }
        var officeId=officeUi&&officeUi.selection();if(officeId&&n10Selection){zakljucaj(false);poruka("ag-stanje","greska","Izaberite OFFICE ili lični USER profil za ovaj zadatak.");return;}if(officeId)telo.office_profile_id=officeId;
        zahtev = { putanja: "/api/agents/run", telo: telo,
          oblik: function (x) { return !!x.preparation || (typeof x.odgovor === "string" && x.odgovor.trim() !== ""
            && (!n06 || (x.client_reply && typeof x.staging_id === "string" && x.client_reply.status === "pending"))); } };
      } else if (n === "paralelno") {
        poruka("ag-stanje", "ucitavanje", "Tri savetnika rade istovremeno i proveravaju citate… (do minut)");
        zahtev = { putanja: NACINI.paralelno.ruta, telo: { task: zadatak.slice(0, 2000), predmet_id: id, agenti: NACINI.paralelno.agenti.slice() },
          oblik: function (x) { return Array.isArray(x.rezultati) && x.rezultati.length > 0; } };
      } else {
        poruka("ag-stanje", "ucitavanje", "Savetnici rade jedan za drugim: istraživanje, strategija, nacrt… (do tri minuta)");
        zahtev = { putanja: NACINI.niz.ruta, telo: { opis: zadatak.slice(0, 2000), predmet_id: id, pipeline: NACINI.niz.agenti.slice() },
          oblik: function (x) { return Array.isArray(x.rezultati) && x.rezultati.length > 0; } };
      }
      var r = await api.send(zahtev.putanja, { telo: zahtev.telo, token: sesija.token(), signal: k.signal, oblik: zahtev.oblik });
      if (moja !== gen || !trenutni || trenutni.id !== id || sesija.stanje().korisnik !== korisnik) return;
      k = null; zakljucaj(false);
      if (r.ok && r.podaci) {
        if(r.podaci.preparation){
          poruka('ag-stanje','nepoznato','Zadatak je sačuvan. Dopunite nedostajući podatak u pregledu pripreme; prompt ne unosite ponovo.');
          var preparedLink=$('ag-otvori-nacrt');preparedLink.href='#/predmeti/'+encodeURIComponent(id)+'/nacrt';preparedLink.hidden=false;
          return;
        }
        poruka("ag-stanje", null);
        if (n === "pojedinacno") {
          if (n06 && r.podaci.client_reply) {
            $("ag-odgovor-naslov").textContent = "Radni nacrt odgovora klijentu — nije poslat";
            poruka("ag-odgovor-klijentu-stanje", "nepoznato",
              "Ručno uneta poruka nije potvrđen email. Proveravam sačuvani trag radnog nacrta; odgovor nije odobren niti poslat.");
            var link = $("ag-otvori-nacrt"); link.href = "#/predmeti/" + encodeURIComponent(id) + "/nacrt"; link.hidden = false;
          } else {
          // MIR001 C3b: nacrt iz spisa je AI RADNI PREDLOG — naslov to kaže rečima; dokument za sud se sastavlja
          // izričitim usvajanjem na kartici Nacrt (ovaj tekst se ne izvozi).
            $("ag-odgovor-naslov").textContent = r.podaci.status_teksta === "AI_RADNI_PREDLOG"
              ? "AI radni predlog — samo za pregled, ne ide u dokument za sud (usvajanje: kartica Nacrt)" : "Savetnik: " + NAZIV[agent];
          }
          if(court && r.podaci.court_notice){
            $("ag-odgovor-naslov").textContent="Radni pregled sudskog poziva — rok/procesni osnov za proveru";
            var courtLink=$("ag-otvori-nacrt");courtLink.href="#/predmeti/"+encodeURIComponent(id)+"/nacrt";courtLink.hidden=false;
          }
          if (expert && r.podaci.expert_review) {
            $("ag-odgovor-naslov").textContent="Radni pregled nalaza — stručni pregled obavezan";
            var expertLink=$("ag-otvori-nacrt"); expertLink.href="#/predmeti/"+encodeURIComponent(id)+"/nacrt";expertLink.hidden=false;
          }
          prikaziCitate(r.podaci.provera_citata);
          prikaziKontekst(r.podaci.kontekst_predmeta, r.podaci.izvori_predmeta);
          upozoriNedostavljene(r.podaci.izvori_predmeta && r.podaci.izvori_predmeta.odgovor_pominje_nedostavljene);
          prikaziTekst(r.podaci.odgovor);
          if (n06 && r.podaci.client_reply) {
            await n10PrikaziPotvrduNacrta(r.podaci.staging_id, n10Selection, moja, korisnik);
          }
        } else if (n === "paralelno") {
          var p = r.podaci;
          if (!p.rezultati.some(function (x) { return x.stanje === "USPEH"; })) { poruka("ag-stanje", "greska", "Nijedan savetnik nije odgovorio. Ništa nije naplaćeno; pokušajte kasnije."); return; }
          prikaziParalelno(p);
        } else {
          prikaziNiz(r.podaci);
        }
        $("ag-odgovor").hidden = false;
        return;
      }
      if (r.ok) { poruka("ag-stanje", "nepoznato", "Savetnik je odgovorio, ali odgovor nije mogao da se pročita. Pokušajte ponovo."); return; }
      var g = r.greska || {};
      if (r.status === 402) { poruka("ag-stanje", "greska", "Nemate dovoljno kredita za ovaj način rada. Ništa nije pokrenuto ni naplaćeno."); return; }
      if (r.status === 503) { poruka("ag-stanje", "greska", n06
        ? "Priprema nije potvrđena. Proverite nacrte na pregledu pre ponovnog pokušaja."
        : "AI servis trenutno nije dostupan. Savet nije dobijen; pokušajte kasnije."); return; }
      if (n06 && r.status === 409) { poruka("ag-stanje", "greska", "Server nije prihvatio pripremu u ovom stanju. Proverite nacrte na pregledu pre novog pokušaja."); return; }
      if (g.ishodNepoznat) { poruka("ag-stanje", "nepoznato", "Odgovor nije dobijen: veza je prekinuta ili server nije odgovorio ispravno. Ne ponavljajte odmah — rad je možda naplaćen."); return; }
      // MIR001 R4: 409 PRE izrade (nacrt iz spisa upravo izrađen). 409 mrežnog ponavljanja (`Idempotency-Key`) je gore:
      // ishod nepoznat — prvo izvršavanje možda teče i biće naplaćeno (GATE-R4 B1).
      if (r.status === 409 && n === "pojedinacno" && agent === "drafting") { poruka("ag-stanje", "greska", "AI radni predlog za ovaj predmet je upravo izrađen — nalazi se na kartici Nacrt. Ništa nije pokrenuto ni naplaćeno; novi predlog možete zatražiti za pola minuta."); return; }
      poruka("ag-stanje", "greska", {
        FORBIDDEN: "Savetnik nije dostupan za vaš nalog (profesionalni paket) ili su krediti potrošeni.",
        RATE_LIMITED: "Previše zahteva u kratkom roku. Pokušajte ponovo malo kasnije.",
        AUTH_REQUIRED: "Prijava više nije važeća.",
        VALIDATION_ERROR: "Server nije prihvatio zahtev.",
      }[g.kod] || "Server je odbio zahtev. Savet nije dobijen.");
    }

    /* Spisak se čita tek kad je kartica pitanja otvorena (ugovor „cena“: otvaranje drugih kartica ne zove ništa više). */
    function postavi(predmet, aktivan) {
      if (trenutni && trenutni.id === predmet.id && trenutni.korisnik === sesija.stanje().korisnik) { if (aktivan) aktiviraj(); return; }
      ocisti();
      trenutni = { id: predmet.id, korisnik: sesija.stanje().korisnik, ucitano: false };
      if (aktivan) aktiviraj();
    }
    function aktiviraj() { if (!trenutni || trenutni.ucitano) return; trenutni.ucitano = true; ucitajKatalog(); }

    $("ag-forma").addEventListener("submit", function (e) { e.preventDefault(); pokreni(); });
    $("ag-court").addEventListener("change", async function(){
      $("ag-court-fields").hidden=!this.checked;
      $("ag-court-document").replaceChildren();$("ag-court-service-source").replaceChildren();
      if(!this.checked || !trenutni)return;
      $("ag-expert").checked=false;$("ag-expert-fields").hidden=true;
      $("ag-odgovor-klijentu").checked=false;azurirajNamenu();$("ag-nacin").value="pojedinacno";$("ag-agent").value="drafting";
      var id=trenutni.id,uid=sesija.stanje().korisnik;
      var r=await api.get("/api/predmeti/"+encodeURIComponent(id),{token:sesija.token(),oblik:function(x){return x.predmet && String(x.predmet.id)===String(id) && Array.isArray(x.dokumenti);}});
      if(!trenutni || trenutni.id!==id || sesija.stanje().korisnik!==uid || !$("ag-court").checked)return;
      if(!r.ok){poruka("ag-stanje","greska","Izvori predmeta nisu učitani.");return;}
      [$("ag-court-document"),$("ag-court-service-source")].forEach(function(select){
        var empty=document.createElement("option");empty.value="";empty.textContent="Izaberite dokument";select.append(empty);
        r.podaci.dokumenti.forEach(function(d){if(String(d.predmet_id)!==String(id))return;var o=document.createElement("option");o.value=d.id;o.textContent=d.naziv_fajla||"Dokument";select.append(o);});
      });
    });
    $("ag-expert").addEventListener("change", async function () {
      $("ag-expert-fields").hidden=!this.checked;
      if(this.checked){$("ag-court").checked=false;$("ag-court-fields").hidden=true;}
      $("ag-expert-report").replaceChildren(); $("ag-expert-evidence").replaceChildren();
      if(!this.checked || !trenutni)return;
      $("ag-odgovor-klijentu").checked=false;azurirajNamenu();
      $("ag-nacin").value="pojedinacno";$("ag-agent").value="drafting";
      var id=trenutni.id, uid=sesija.stanje().korisnik;
      var r=await api.get("/api/predmeti/"+encodeURIComponent(id),{token:sesija.token(),oblik:function(x){return x.predmet && String(x.predmet.id)===String(id) && Array.isArray(x.dokumenti);}});
      if(!trenutni || trenutni.id!==id || sesija.stanje().korisnik!==uid || !$("ag-expert").checked)return;
      if(!r.ok){poruka("ag-stanje","greska","Izvori predmeta nisu učitani.");return;}
      [$("ag-expert-report"),$("ag-expert-evidence")].forEach(function(select){
        var empty=document.createElement("option");empty.value="";empty.textContent="Izaberite dokument";select.append(empty);
        r.podaci.dokumenti.forEach(function(d){if(String(d.predmet_id)!==String(id))return;var o=document.createElement("option");o.value=d.id;o.textContent=d.naziv_fajla||"Dokument";select.append(o);});
      });
    });
    $("ag-agent").addEventListener("change", opis);
    $("ag-nacin").addEventListener("change", function () { promeniNacin(); poruka("ag-stanje", null); });
    $("ag-odgovor-klijentu").addEventListener("change", function () { azurirajNamenu(); poruka("ag-stanje", null); });
    $("ag-n10-manage").addEventListener("click", function () {
      var panel = $("ag-n10-panel"), open = panel.hidden;
      panel.hidden = !open; $("ag-n10-manage").setAttribute("aria-expanded", String(open));
      if (open && !n10Opcije && !n10Busy) ucitajN10Opcije(false);
    });
    $("ag-n10-refresh").addEventListener("click", function () { ucitajN10Opcije(false); });
    $("ag-n10-propose").addEventListener("click", n10Propose);
    $("ag-n10-save").addEventListener("click", n10Save);
    $("ag-n10-confirm").addEventListener("click", n10Confirm);
    $("ag-n10-revoke").addEventListener("click", n10Revoke);
    $("ag-n10-close").addEventListener("click", function () { $("ag-n10-editor").hidden = true; });
    $("ag-n10-profile-choice").addEventListener("change", function () {
      zakljucaj(salje);
      if (this.value && this.value !== "basic") n10Status("uspeh", "Izabrali ste potvrđeni lični profil za ovaj odgovor. Server će ponovo proveriti pravo i važeći status.");
      else if (this.value === "basic") n10Status("uspeh", "Za ovaj odgovor izabrali ste osnovni način bez ličnog profila.");
      else n10Status("nepoznato", "Izaberite osnovni način ili potvrđeni lični profil pre pokretanja odgovora.");
    });
    $("ag-otvori-nacrt").addEventListener("click", function (e) { if (!e.currentTarget.href) e.preventDefault(); });
    var odjavi = sesija.naPromenu(function (novo, staro) { if (novo.korisnik !== staro.korisnik || novo.stanje !== staro.stanje) { katalog = null; ocisti(); } });

    return { postavi: postavi, aktiviraj: aktiviraj, ocisti: ocisti, zaustavi: function () { odjavi(); ocisti(); } };
  }

  root.VxAgentiPredmeta = Object.freeze({ napravi: napravi });
})(window);
