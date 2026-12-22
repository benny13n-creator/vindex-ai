/* Vindex V2 NG — nacrt podneska u predmetu + advokatska overa (NS005, CAP-060/061/063).
 *
 * Ugovori (routers/drafting.py):
 *   GET  /api/podnesak/types → {tipovi:[{tip, naziv}]}   (zatvoren spisak; nudi se SAMO on)
 *   GET  /api/courts         → {sudovi: {grupa: [{naziv, adresa, grad}]}}
 *   POST /api/podnesak {tip, opis 20–5000, sud_naziv?, sud_adresa?, predmet_id}
 *        → {status, odgovor, tip, naziv, critique_applied: true|false|null, ai_generated}
 *        Backend: predmet mora biti pozivaočev (404 pre modela), tip van spiska → 422 pre modela,
 *        šablon sam nosi „NAPOMENA SISTEMA … mora biti pregledan od strane ovlašćenog advokata",
 *        provera navoda menja izmišljen član sa „[proveriti relevantan član]",
 *        `critique_applied:false` = ta provera NIJE potvrđena; nacrt odlazi na overu (staging).
 *   POST /api/nacrti/export/docx {tekst, naslov, tip} → .docx
 *   GET  /api/staging/predmet/{id} → {stavke}; POST /api/staging/{id}/approve|reject
 *   NS4 O3: POST /api/staging/{id}/ponovi-upis — samo kad server kaže `ponovni_upis_moguc` (odobren, iznad praga,
 *        upis nije potvrđen kao potpun); konačnu podobnost proverava server (atomsko preuzimanje).
 *   MIR001 C3b: nacrt iz spisa (AI radni predlog) i dokument za sud imaju svoj tok — v. „AI radni predlog → izričito
 *        usvajanje → dokument za sud“ niže; ovde ih lista samo prikazuje i otvara.
 *   VCR001 T05: GET /api/staging/{id} → ceo nacrt (tekst); PATCH /api/staging/{id}/tekst {tekst} → čuva izmenu
 *        SAMO dok je nacrt na čekanju (409 posle odluke). Odobrava se tek OTVOREN nacrt, i to sačuvan tekst:
 *        nesačuvana izmena se prvo čuva, pa se odobrava — u bazu znanja ulazi ono što je advokat video.
 *        Odobrenje može uneti nacrt u bazu znanja kancelarije (samo iznad praga kvaliteta).
 * Ništa od suda, roka, nadležnosti ni takse ovde NIJE provereno i ne tvrdi se.
 * Generisanje se nikad ne ponavlja automatski (trošak); dupli klik je zaključan.
 */
(function (root) {
  "use strict";

  var DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
  function tekst(v) { return String(v == null ? "" : v).trim(); }
  function datum(iso) { var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(tekst(iso)); return m ? m[3] + "." + m[2] + "." + m[1] + "." : ""; }
  var STATUS_OVERE = { pending: "čeka overu", approved: "odobren", rejected: "odbijen" };
  var TIP_PREDLOGA = "nacrt_iz_spisa", TIP_ZA_SUD = "dokument_za_sud", TIP_ODGOVOR_KLIJENTU = "odgovor_klijentu";
  function statusStavke(x) {
    if(x.preparation_state)return {WAITING_INPUT:'Čeka dopunu',PROCESSING:'Priprema se',ERROR:'Priprema nije završena — proverite kontekst'}[x.preparation_state]||'Proverite pripremu';
    if(x.review_state==='STALE')return 'Zastarelo — izvori su promenjeni ili nedostupni';
    var st = tekst(x.status);
    if (tekst(x.tip) === TIP_PREDLOGA) return st === "rejected" ? "AI predlog — odbijen" : "AI predlog — za pregled, ne izvozi se";
    if (tekst(x.tip) === TIP_ZA_SUD) return { pending: "dokument za sud — čeka vaše odobrenje", approved: "dokument za sud — odobren", rejected: "dokument za sud — odbijen" }[st] || st;
    if (tekst(x.tip) === TIP_ODGOVOR_KLIJENTU) return { pending: "odgovor klijentu — čeka pregled advokata", approved: "odgovor klijentu — odobrena sačuvana verzija, nije poslat", rejected: "odgovor klijentu — odbijen" }[st] || st;
    return STATUS_OVERE[st] || st;
  }

  function napravi(o) {
    var d = root.document, $ = function (id) { return d.getElementById(id); };
    var sesija = o.sesija, api = o.api;
    var genOt = 0, radiOvera = false;
    var trenutni = null, katalog = null, gen = 0, genO = 0, genK = 0, k = null, kO = null, kK = null, salje = false, nacrt = null;

    function el(tag, cls, t) { var e = d.createElement(tag); if (cls) e.className = cls; if (t != null) e.textContent = t; return e; }
    function poruka(id, st, t) { var n = $(id); if (!st) { n.hidden = true; n.textContent = ""; delete n.dataset.stanje; return; } n.hidden = false; n.dataset.stanje = st; n.textContent = t; }
    function prekini(x) { if (x) x.abort(); return null; }
    function zakljucaj(da) { salje = da; $("nc-generisi").disabled = da || !katalog; $("nc-generisi").textContent = da ? "Izrada nacrta…" : "Izradi nacrt"; }
    function odobrenjeDostupno() {
      if (!nacrt || ["pregled_nalaza", "pregled_sudskog_poziva"].includes(nacrt.tip)) return false;
      return nacrt.tip !== TIP_ODGOVOR_KLIJENTU || !!(nacrt.clientReply && nacrt.clientReply.approval_available === true);
    }

    var ZA_GENERISAN = "Tekst nacrta (izmene ovde ulaze samo u .docx koji preuzmete; ne čuvaju se na serveru)";
    function ocistiNacrt() {
      nacrt = null; genOt++; radiOvera=false;
      if ($('nc-saved-output')) $('nc-saved-output').remove();
      $('nc-docx').hidden = false;
      $('nc-docx').disabled = false;
      if($("nc-instruction"))$("nc-instruction").remove();
      if ($('nc-dopuna')) $('nc-dopuna').remove();
      if ($("nc-n06-poredjenje")) $("nc-n06-poredjenje").remove();
      $("nc-rezultat").hidden = true; $("nc-tekst").value = ""; $("nc-naslov-nacrta").textContent = "";
      $("nc-tekst").readOnly = false; $("nc-tekst-oznaka").textContent = ZA_GENERISAN;
      $("nc-sacuvaj").hidden = true; $("nc-odobri").hidden = true;
      $("nc-n06-meta").hidden = true; $("nc-n06-poruka").textContent = ""; $("nc-n06-zadatak").textContent = "";
      $("nc-n06-izvori").replaceChildren(); poruka("nc-n06-poreklo", null); poruka("nc-n06-reference", null);
      $("nc-tekst").hidden = false; $("nc-tekst-oznaka").hidden = false; $("nc-akcije").hidden = false;
      $("nc-usvajanje").hidden = true; $("nc-stavke").replaceChildren(); $("nc-tacke").replaceChildren();
      $("nc-razlozi").replaceChildren(); $("nc-sud-tekst").value = ""; $("nc-napomene").textContent = "";
      poruka("nc-sud-poruka", null);
      poruka("nc-provera", null); poruka("nc-docx-poruka", null); poruka("nc-otvoren-stanje", null);
    }
    function ocisti() {
      gen++; genO++; genK++; k = prekini(k); kO = prekini(kO); kK = prekini(kK);
      trenutni = null; zakljucaj(false);
      $("nc-forma").reset(); poruka("nc-poruka", null); ocistiNacrt();
      $("nc-overa-lista").replaceChildren(); poruka("nc-overa-stanje", null);
    }

    /* ── Katalog tipova i sudova (jednom po prijavi) ── */
    async function ucitajKatalog() {
      if (katalog) return;
      var moja = ++genK; kK = prekini(kK); kK = new AbortController();
      poruka("nc-poruka", "ucitavanje", "Učitavanje vrsta podnesaka…");
      var t = sesija.token() || undefined;
      var r1 = await api.get("/api/podnesak/types", { token: t, signal: kK.signal, oblik: function (x) { return Array.isArray(x.tipovi); } });
      var r2 = await api.get("/api/courts", { token: t, signal: kK.signal, oblik: function (x) { return x.sudovi && typeof x.sudovi === "object"; } });
      if (moja !== genK) return;
      kK = null;
      if (!r1.ok) { poruka("nc-poruka", "greska", "Spisak vrsta podnesaka nije učitan, pa nacrt ne može da se izradi. Osvežite stranicu."); zakljucaj(false); return; }
      var tipovi = r1.podaci.tipovi.filter(function (x) { return x && tekst(x.tip) && tekst(x.naziv); });
      var sel = $("nc-tip"); sel.replaceChildren(el("option", null, "Izaberite vrstu podneska")); sel.firstChild.value = "";
      tipovi.forEach(function (x) { var op = el("option", null, tekst(x.naziv)); op.value = tekst(x.tip); sel.append(op); });
      var sud = $("nc-sud"); sud.replaceChildren(el("option", null, "Bez unapred izabranog suda")); sud.firstChild.value = "";
      if (r2.ok) {
        Object.keys(r2.podaci.sudovi).forEach(function (grupa) {
          var lista = r2.podaci.sudovi[grupa];
          if (!Array.isArray(lista)) return;
          var og = d.createElement("optgroup"); og.label = grupa;
          lista.forEach(function (s, i) { if (!s || !tekst(s.naziv)) return; var op = el("option", null, tekst(s.naziv)); op.value = grupa + "\u0001" + i; og.append(op); });
          sud.append(og);
        });
      }
      katalog = { tipovi: tipovi, sudovi: r2.ok ? r2.podaci.sudovi : null };
      $("nc-sud-red").hidden = !r2.ok;
      poruka("nc-poruka", r2.ok ? null : "greska", r2.ok ? "" : "Spisak sudova nije učitan; nacrt se može izraditi bez unapred izabranog suda.");
      zakljucaj(false);
    }

    /* ── Nacrti na overi ── */
    async function ucitajOveru() {
      if (!trenutni) return;
      var moja = ++genO, id = trenutni.id; kO = prekini(kO); kO = new AbortController();
      poruka("nc-overa-stanje", "ucitavanje", "Učitavanje nacrta na overi…");
      var r = await api.get("/api/staging/predmet/" + encodeURIComponent(id), { token: sesija.token(), signal: kO.signal, oblik: function (x) { return Array.isArray(x.stavke); } });
      if (moja !== genO || !trenutni || trenutni.id !== id) return;
      kO = null;
      $("nc-overa-lista").replaceChildren();
      if (!r.ok) { if (r.greska && r.greska.kod === "ABORTED") return; poruka("nc-overa-stanje", "greska", "Nacrti na overi nisu učitani. Ovo nije prazna lista."); return; }
      var st = r.podaci.stavke.filter(function (x) { return x && x.id !== undefined && x.id !== null; });
      if (!st.length) { poruka("nc-overa-stanje", "prazno", "Za ovaj predmet nema nacrta na overi."); return; }
      poruka("nc-overa-stanje", null);
      st.forEach(function (x) {
        var li = el("li", "review");
        li.dataset.stavka = String(x.id);
        li.append(el("span", "review__name", tekst(x.naziv) || tekst(x.tip) || "Nacrt"));
        li.append(el("span", "review__meta", [datum(x.created_at), statusStavke(x)].filter(Boolean).join(" · ")));
        var akcije = el("span", "review__actions");
        var ot = el("button", "text-btn text-btn--line", tekst(x.status) === "pending" ? "Otvori i pregledaj" : "Otvori"); ot.type = "button";
        if(x.preparation_state)ot.textContent=x.preparation_state==='WAITING_INPUT'?'Odgovori na pitanje':'Proveri pripremu';
        ot.setAttribute("aria-label", "Otvori nacrt: " + (tekst(x.naziv) || tekst(x.tip) || "Nacrt"));
        ot.addEventListener("click", function () { otvori(String(x.id)); });
        akcije.append(ot);
        if (tekst(x.status) === "pending") {
          // Odobrenje je u otvorenom nacrtu (VCR001 T05): ne odobrava se tekst koji advokat nije video.
          var ne = el("button", "text-btn", "Odbij"); ne.type = "button";
          ne.addEventListener("click", function () { odluci(String(x.id), "reject", li); });
          akcije.append(ne);
        }
        if (x.ponovni_upis_moguc === true) {
          var pu = el("button", "text-btn", "Ponovi upis u bazu znanja"); pu.type = "button";
          pu.addEventListener("click", function () { odluci(String(x.id), "ponovi-upis", li); });
          akcije.append(pu);
        }
        li.append(akcije);
        $("nc-overa-lista").append(li);
      });
    }
    async function odluci(sid, radnja, li) {
      if (!trenutni) return false;
      var id = trenutni.id, moja = genO;
      if (li) li.querySelectorAll("button").forEach(function (b) { b.disabled = true; });
      var opcije = { token: sesija.token(), oblik: function (x) { return typeof x.status === "string"; } };
      if (radnja === "approve" && nacrt && nacrt.sid === sid && nacrt.tip === TIP_ODGOVOR_KLIJENTU) {
        opcije.telo = { sha256: nacrt.sha256, rev: nacrt.rev };
      }
      var r = await api.send("/api/staging/" + encodeURIComponent(sid) + "/" + radnja, opcije);
      if (moja !== genO || !trenutni || trenutni.id !== id) return false;
      if (r.ok && r.podaci) {
        poruka("nc-overa-poruka", "uspeh", radnja === "reject" ? "Nacrt je odbijen." : (nacrt && nacrt.sid === sid && nacrt.tip === TIP_ODGOVOR_KLIJENTU ? "Tačno sačuvana verzija nacrta odgovora klijentu je odobrena. Nije poslata niti dodata u kancelarijsko znanje."
          : r.podaci.indexed ? (radnja === "ponovi-upis" ? "Nacrt je dodat u bazu znanja kancelarije." : "Nacrt je odobren i dodat u bazu znanja kancelarije.")
          : r.podaci.razlog === "INDEKSIRANJE_NIJE_USPELO" ? "Nacrt je odobren, ali upis u bazu znanja kancelarije nije potvrđen kao potpun — sistem ga zato ne koristi kao overen izvor u znanju kancelarije. Upis možete ponoviti iz liste."
          : r.podaci.razlog === "NACRT_IZ_SPISA" ? "Nacrt je odobren kao radni nacrt. Nacrt iz spisa se ne dodaje u bazu znanja kancelarije ni u dokumente predmeta."
          : "Nacrt je odobren. Nije dodat u bazu znanja kancelarije jer ocena kvaliteta nije dovoljna."));
        // C3b (GATE-02 N5): odluka iz liste o otvorenom AI predlogu / dokumentu za sud → ponovo se čita sa servera
        if (nacrt && nacrt.tip === TIP_ODGOVOR_KLIJENTU && nacrt.sid === sid && radnja === "approve") otvori(sid);
        else if (nacrt && nacrt.usvajanje && (nacrt.sid === sid || (nacrt.dok && String(nacrt.dok.id) === sid))) otvori(sid);
        else if (nacrt && nacrt.sid === sid) prikaziOtvoren({ status: radnja === "reject" ? "rejected" : "approved" });
        ucitajOveru();
        return true;
      }
      if (li) li.querySelectorAll("button").forEach(function (b) { b.disabled = false; });
      var g = r.greska || {};
      poruka("nc-overa-poruka", g.ishodNepoznat ? "nepoznato" : "greska", g.ishodNepoznat ? "Ishod nije poznat. Osvežite listu pre ponovnog pokušaja."
        : g.kod === "NOT_FOUND" ? "Nacrt nije dostupan. Ništa nije promenjeno."
        : radnja === "ponovi-upis" ? "Ponovni upis sada nije moguć (nacrt nije podoban ili je upis već u toku). Osvežite listu."
        : "Server je odbio zahtev. Ništa nije promenjeno.");
      return false;
    }

    /* ── Otvoren nacrt sa overe (VCR001 T05) ── */
    function prikaziOtvoren(promena) {
      if (!nacrt || !nacrt.sid || nacrt.usvajanje) return;
      if (promena) Object.assign(nacrt, promena);
      var naCekanju = nacrt.status === "pending";
      var officeInfo=$("nc-office-info");if(!officeInfo){officeInfo=el("p","notice","");officeInfo.id="nc-office-info";$("nc-tekst").before(officeInfo);}
      officeInfo.hidden=!nacrt.officeProfile;
        var ruleInfo=$('nc-rule-info');if(!ruleInfo){ruleInfo=el('p','notice','');ruleInfo.id='nc-rule-info';$('nc-tekst').before(ruleInfo);}
        ruleInfo.hidden=!nacrt.preparationRule;
        if(nacrt.preparationRule)ruleInfo.textContent='Pripremljeno po potvrđenom uputstvu — verzija '+nacrt.preparationRule.version+'. Izlaz čeka stručni pregled; ovo nije pravno odobrenje.';
      if(nacrt.officeProfile){var op=nacrt.officeProfile;officeInfo.textContent=op.review_state==="PROFILE_CHANGED_OR_REVOKED"?"OFFICE pravilo je promenjeno/opozvano ili primer više nije važeći. Pregledajte nacrt; sačuvani advokatski tekst nije prepisan. Istorijska verzija "+op.office_profile_version+".":op.state==="APPLIED"?"Potvrđeni OFFICE profil — verzija "+op.office_profile_version+". Primena stila ne potvrđuje činjenice, pravo ili pravno odobrenje.":"Osnovni stil: OFFICE profil nije primenljiv ili više nije važeći. Potreban pregled pravila.";}

      var court = nacrt.tip === "pregled_sudskog_poziva", expert = ["pregled_nalaza","pregled_sudskog_poziva"].includes(nacrt.tip), n06 = nacrt.tip === TIP_ODGOVOR_KLIJENTU;
      var izvoriAktuelni = expert ? nacrt.expertReview && nacrt.expertReview.stanje_izvora === "AKTUELNI_SNAPSHOT" : !n06 || (nacrt.clientReply && nacrt.clientReply.stanje_izvora === "AKTUELNI_SNAPSHOT");
      $("nc-tekst").readOnly = !naCekanju || !izvoriAktuelni;
      $("nc-sacuvaj").hidden = !naCekanju; $("nc-odobri").hidden = !naCekanju;
      $("nc-sacuvaj").disabled = (n06 || expert) && !izvoriAktuelni; $("nc-odobri").disabled = !odobrenjeDostupno() || (n06 && !izvoriAktuelni);
      if (expert) { $("nc-odobri").hidden = true; }
      $("nc-odobri").textContent = n06 ? "Odobri sačuvanu verziju (nije poslata)" : "Odobri ovaj tekst";
      $("nc-tekst-oznaka").textContent = n06
        ? (naCekanju ? "Tekst nacrta odgovora klijentu (izmena stvara novu reviziju; odobrava se sačuvan tekst)"
          : "Tekst nacrta odgovora klijentu (" + (STATUS_OVERE[nacrt.status] || nacrt.status) + " — sačuvana verzija se ne menja)")
        : (naCekanju ? "Tekst nacrta na overi (izmene sačuvajte; odobrava se sačuvan tekst)"
          : "Tekst nacrta (" + (STATUS_OVERE[nacrt.status] || nacrt.status) + " — više se ne menja; izmene ulaze samo u .docx)");
      poruka("nc-otvoren-stanje", naCekanju ? "nepoznato" : "uspeh",
        (n06 && !izvoriAktuelni ? "Izvori od kojih je nacrt napravljen promenjeni su ili nisu dostupni. Ova verzija je sačuvana za pregled, ali se sada ne može menjati niti odobriti; pripremite novi nacrt iz aktuelnog predmeta. "
          : n06 && nacrt.clientReply && nacrt.clientReply.odobrenje ? "Odobrena je tačno sačuvana revizija " + nacrt.clientReply.odobrenje.rev + "; poruka nije poslata. "
          : n06 ? "Ručno uneta poruka nije potvrđen email. Nacrt nije poslat. "
          : naCekanju ? "Čeka vašu overu." : "Nacrt je " + (STATUS_OVERE[nacrt.status] || nacrt.status) + ".")
        + (nacrt.izmenjeno ? " Tekst je izmenio advokat" + (nacrt.izmenjenoAt ? " (" + datum(nacrt.izmenjenoAt) + ")" : "") + "." : " Tekst je onakav kakav je Vindex izradio.")
        + (n06 && izvoriAktuelni && naCekanju && !odobrenjeDostupno() ? " Odobravanje nije dostupno u ovom izdanju. Nacrt možete pregledati, ispraviti i izvesti; ništa nije poslato." : ""));
      var poredjenje = $("nc-n06-poredjenje");
      if (n06 || expert) {
        if (!poredjenje) {
          poredjenje = el("details", "notice"); poredjenje.id = "nc-n06-poredjenje";
          poredjenje.append(el("summary", null, ""), el("pre", null, ""));
          poredjenje.lastElementChild.style.whiteSpace = "pre-wrap";
          poredjenje.lastElementChild.style.overflowWrap = "anywhere";
          $("nc-tekst").insertAdjacentElement("afterend", poredjenje);
        }
        poredjenje.firstElementChild.textContent = "Uporedi sa sačuvanom revizijom " + nacrt.rev;
        poredjenje.lastElementChild.textContent = nacrt.sacuvan || "";
        if(nacrt.revisions && nacrt.revisions.length>1){
          var choice=$('nc-revision-choice');if(choice)choice.remove();
          choice=el('select','field__input');choice.id='nc-revision-choice';choice.setAttribute('aria-label','Sačuvana revizija za poređenje');
          nacrt.revisions.forEach(function(r){var op=el('option',null,'Sačuvana revizija '+r.rev);op.value=String(r.rev);choice.append(op);});
          choice.value=String(nacrt.rev);poredjenje.lastElementChild.before(choice);
          choice.onchange=async function(){
            var current=nacrt,version=genOt,selected=choice.value;
            if(current.revisionDiffAvailable){
              var result=await api.get('/api/staging/'+encodeURIComponent(current.sid)+'/revisions/diff',{token:sesija.token(),parametri:{base_rev:selected,target_rev:current.rev},oblik:function(x){return typeof x.diff==='string';}});
              if(nacrt!==current||genOt!==version||choice.value!==selected)return;
              poredjenje.lastElementChild.textContent=result.ok?(result.podaci.diff||'Nema razlike u tekstu.'):'Sačuvana razlika nije pouzdano potvrđena.';
            }else{var r=current.revisions.find(function(x){return String(x.rev)===selected;});if(r)poredjenje.lastElementChild.textContent=r.tekst;}
          };
        }
        if(n06)prikaziInstrukciju();
        if (n06) prikaziN06Meta(nacrt.clientReply);
        if (expert) poruka("nc-otvoren-stanje", izvoriAktuelni ? "nepoznato" : "greska", (court ? "Radni pregled sudskog poziva; kalendar je samo predlog. " : "Radni pregled nalaza. ") + "Odobrenje BLOCKED_BY_N07. Izvoz nije slanje. " + (izvoriAktuelni ? "Izvori odgovaraju snimku." : "Izvori ili prava promenjeni — izmena zaustavljena."));
      } else if (poredjenje) poredjenje.remove();
    }
    function prikaziInstrukciju(){
      if($("nc-instruction"))$("nc-instruction").remove();
      if(!nacrt||!nacrt.instructionAvailable||nacrt.status!=="pending")return;
      var box=el('div','notice'),label=el('label','field__label','Instrukcija za izmenu sačuvanog nacrta'),input=el('textarea','field__input field__input--area'),button=el('button','text-btn text-btn--line','Pripremi izmenu po instrukciji'),status=el('p','field__help');
      status.setAttribute('role','status');status.setAttribute('aria-live','polite');box.id='nc-instruction';input.id='nc-instruction-text';input.maxLength=2000;label.htmlFor=input.id;
      button.type='button';box.append(label,input,button,status);$('nc-tekst').after(box);
      if(nacrt.instruction&&nacrt.instruction.state==='DONE')status.textContent='Sačuvana instrukcijska revizija '+nacrt.instruction.target_rev+'. Instrukcija: '+(nacrt.instruction.instruction||'');
      var pending=nacrt.instruction&&['IN_FLIGHT','UNKNOWN'].includes(nacrt.instruction.state);
      if(pending){button.disabled=true;status.textContent='Ishod prethodne instrukcije nije potvrđen. Nema automatskog ponavljanja; proverite sačuvani nacrt.';}
      if(!nacrt.clientReply || nacrt.clientReply.stanje_izvora!=='AKTUELNI_SNAPSHOT'){
        button.disabled=true;input.disabled=true;
        status.textContent+=(status.textContent?' ':'')+'Izvor trenutno nije potvrđen. Sačuvani nacrt je dostupan za pregled; nova obrada je zaustavljena.';
      }
      button.onclick=async function(){
        if(!nacrt||radiOvera||button.disabled)return;
        if($('nc-tekst').value!==nacrt.sacuvan){status.textContent='Prvo sačuvajte svoje izmene teksta. Instrukcija nije poslata.';return;}
        if(input.value.trim().length<3){status.textContent='Unesite konkretnu instrukciju.';return;}
        if(!root.crypto||!root.crypto.randomUUID){status.textContent='Ovaj browser ne podržava bezbedan identitet zahteva.';return;}
        var current=nacrt,version=genOt,token=sesija.token(),command=input.value.trim();
        button.disabled=true;radiOvera=true;input.disabled=true;
        $('nc-tekst').readOnly=true;$('nc-sacuvaj').disabled=true;$('nc-odobri').disabled=true;
        status.textContent='Priprema izmene; nacrt nije odobren niti poslat.';
        try{
          var response=await api.send('/api/staging/'+encodeURIComponent(current.sid)+'/instruction',{token:token,telo:{request_id:root.crypto.randomUUID(),base_rev:current.rev,base_sha256:current.sha256,instruction:command},oblik:function(x){return typeof x.state==='string';}});
          if(nacrt!==current||version!==genOt||sesija.token()!==token)return;
          if(response.ok&&response.podaci.state==='DONE'){radiOvera=false;await otvori(current.sid);return;}
          status.textContent='Izmena nije potvrđena. Otvorite sačuvani nacrt pre sledećeg pokušaja; slanje se ne ponavlja automatski.';
        }catch(error){
          if(nacrt===current&&version===genOt&&sesija.token()===token)status.textContent='Potvrda izmene nije dostupna. Ponovo otvorite sačuvani nacrt; nema automatskog ponavljanja.';
        }finally{
          if(nacrt===current&&version===genOt&&sesija.token()===token)radiOvera=false;
        }
      };
    }
    function prikaziN06Meta(p) {
      p = p && typeof p === "object" ? p : {};
      $("nc-n06-meta").hidden = false;
      $("nc-n06-poruka").textContent = p.poruka_klijenta && p.poruka_klijenta.tekst || "Poruka nije dostupna u sačuvanom zapisu.";
      $("nc-n06-zadatak").textContent = p.zadatak_advokata && p.zadatak_advokata.tekst || "Zadatak advokata nije dostupan u sačuvanom zapisu.";
      var lista = $("nc-n06-izvori"); lista.replaceChildren();
      var ev = p.evidencija_izvora || {}, uklj = Array.isArray(ev.ukljuceni) ? ev.ukljuceni : [];
      var bez = Array.isArray(ev.bez_teksta) ? ev.bez_teksta : [];
      var izost = Array.isArray(ev.izostavljeni) ? ev.izostavljeni : [];
      var nedost = Array.isArray(ev.trazeni_nisu_dostavljeni) ? ev.trazeni_nisu_dostavljeni : [];
      function stavka(d, status) {
        var li = el("li", null, tekst(d.oznaka) + (d.naziv ? " — " + tekst(d.naziv) : "") + " · " + status);
        lista.append(li);
      }
      uklj.forEach(function (d) { stavka(d, d.potpun ? "tekst dostavljen u celini" : "tekst dostavljen delimično"); });
      bez.forEach(function (d) { stavka(d, "nema izdvojenog teksta; nije dostavljen modelu"); });
      izost.forEach(function (d) { stavka(d, "izostavljen; tekst nije dostavljen modelu"); });
      nedost.forEach(function (d) { stavka(d, "tražen, ali nije dostavljen: " + (tekst(d.razlog_tekst) || tekst(d.razlog))); });
      (Array.isArray(ev.korekcije_status_po_dokumentu) ? ev.korekcije_status_po_dokumentu : []).forEach(function (x) {
        var opis = x.status === "NEMA_ZABELEZENE_KOREKCIJE" ? "nema zabeležene N05 korekcije izdvojenih podataka"
          : x.status === "NEMA_N05_VEZE" ? "nije dostupna veza ka N05 pregledu ispravki"
          : x.status === "KOREKCIJE_DOSTAVLJENE" ? "N05 ispravke izdvojenih podataka dostavljene su odvojeno od originala"
          : "N05 korekcije nisu proverene za ovaj nedostavljeni izvor";
        stavka(x, opis);
      });
      (Array.isArray(ev.korekcije_izdvojenih_podataka) ? ev.korekcije_izdvojenih_podataka : []).forEach(function (x) {
        var li = el("li", null, tekst(x.oznaka) + " · polje „" + tekst(x.polje) + "“: originalno izdvojeno „"
          + tekst(x.originalna_vrednost || "[prazno]") + "“; ispravljeno u pregledu „"
          + tekst(x.ispravljena_vrednost) + "“. Ispravka izdvojenog podatka nije utvrđena činjenica.");
        lista.append(li);
      });
      if (!lista.childElementCount) stavka({ oznaka: "" }, "nema teksta dokumenta dostavljenog za ovaj nacrt");
      if (p.stanje_izvora === "AKTUELNI_SNAPSHOT") poruka("nc-n06-poreklo", "nepoznato", (p.poruka_klijenta && p.poruka_klijenta.poreklo === 'REGISTERED_SYNTHETIC_DOCUMENT'
        ? 'Poruka potiče iz registrovanog sintetičkog dokumenta, nije verifikovan email.' : 'Poruka je ručno uneta, nije verifikovan email.')
        + ' Lista pokazuje šta je server dostavio modelu; ne potvrđuje da izvor podržava svaku tvrdnju.');
      else poruka("nc-n06-poreklo", "greska", "Izvorni podaci su promenjeni ili nedostupni u odnosu na snimak nacrta.");
      var refs = Array.isArray(p.reference_koje_nisu_dostavljene) ? p.reference_koje_nisu_dostavljene : [];
      if (refs.length) poruka("nc-n06-reference", "greska", "Nacrt pominje oznake koje nisu dostavljene modelu: " + refs.map(function (x) { return x.oznaka + (x.status === "NIJE_DOSTAVLJEN" ? " (postoji u spisku, ali nije pročitana)" : " (nije u spisku izvora)"); }).join(", ") + ". Proverite i ispravite nacrt pre odobrenja.");
      else poruka("nc-n06-reference", null);
    }
    async function prikaziPripremu(x, moja) {
      ocistiNacrt(); genOt=moja;
      var p=x.preparation, sid=x.id, id=trenutni.id;
      if(p.state==='READY_FOR_REVIEW' && p.result_id){await otvori(p.result_id);return;}
      $('nc-rezultat').hidden=false;
      $('nc-naslov-nacrta').textContent='Priprema: '+(tekst(x.naziv)||'sačuvani zadatak');
      $('nc-tekst').hidden=true; $('nc-tekst-oznaka').hidden=true; $('nc-akcije').hidden=true;
      var box=el('section','notice');box.id='nc-dopuna';
      box.append(el('p',null,p.state==='WAITING_INPUT'?'Čeka dopunu — zadatak i predmet su sačuvani.':p.state==='PROCESSING'?'Priprema se na serveru. Ovaj prozor možete zatvoriti.':'Priprema nije završena. Proverite izvore i kontekst; sačuvana dopuna nije izgubljena.'));
      box.append(el('p',null,'Zadatak: '+p.original_request.task));
      $('nc-tekst').before(box);
      if(p.state!=='WAITING_INPUT') {
        var refresh=el('button','text-btn text-btn--line','Proveri sačuvano stanje');refresh.type='button';refresh.onclick=function(){otvori(sid);};box.append(refresh);
        if(p.state==='ERROR' && p.retry_allowed){
          var retry=el('button','text-btn text-btn--line','Pokušaj ponovo isti zadatak');retry.type='button';retry.id='nc-ponovi';box.append(retry);
          retry.onclick=async function(){retry.disabled=true;var r=await api.send('/api/agents/run',{token:sesija.token(),telo:{task:'',nastavak_id:sid,nastavak_rev:p.rev,dopuna:{retry:true}},oblik:function(v){return !!v.preparation;}});if(moja!==genOt||!trenutni||trenutni.id!==id)return;if(r.ok)await otvori(sid);else{retry.disabled=false;poruka('nc-otvoren-stanje','greska','Nastavak nije potvrđen; proverite sačuvano stanje.');}};
        }
        return;
      }
      var inputs={};
      var docsResponse=await api.get('/api/predmeti/'+encodeURIComponent(id),{token:sesija.token(),oblik:function(v){return !!v.predmet;}});
      if(moja!==genOt || !trenutni || trenutni.id!==id)return;
      var docs=docsResponse.ok ? docsResponse.podaci.dokumenti||[] : [];
      function docSelect(){var sel=el('select');sel.append(el('option',null,'Izaberite dokument'));sel.firstChild.value='';docs.forEach(function(doc){var op=el('option',null,tekst(doc.naziv_fajla)||'Dokument');op.value=doc.id;sel.append(op);});return sel;}
      p.questions.forEach(function(q){
        var label=el('label',null,q.text);box.append(label);
        if(q.field==='nalaz_id'||q.field==='sudski_dokument_id'||q.field==='prilog_klijenta_id'){var sel=docSelect();sel.id='nc-dopuna-'+q.field;label.append(sel);inputs[q.field]=function(){return sel.value;};}
        else if(q.field==='potvrdjena_dostava'||q.field==='oslonci_nalaza'){
          var pairs=[];for(var i=0;i<(q.field==='oslonci_nalaza'?2:1);i++){var s=docSelect(),t=el('textarea');t.setAttribute('aria-label','Doslovni citat iz izvora');label.append(s,t);pairs.push([s,t]);}
          inputs[q.field]=function(){var a=pairs.map(function(pair){return {dokument_id:pair[0].value,citat:pair[1].value};});return q.field==='oslonci_nalaza'?a:a[0];};
          if(q.field==='potvrdjena_dostava'){var unknown=el('input');unknown.type='checkbox';unknown.id='nc-dostava-nepoznata';var l=el('label',null,'Dostava nije poznata; zadržati otvoreno pitanje i ne računati rok');l.prepend(unknown);box.append(l);inputs.dostava_nepoznata=function(){return unknown.checked;};}
        } else {var t=el('textarea');t.id='nc-dopuna-'+q.field;label.append(t);inputs[q.field]=function(){return t.value;};}
      });
      var save=el('button','text-btn text-btn--line','Sačuvaj dopunu i nastavi');save.id='nc-nastavi';save.type='button';box.append(save);
      save.onclick=async function(){
        save.disabled=true;var answer={};Object.keys(inputs).forEach(function(key){answer[key]=inputs[key]();});
        if(answer.dostava_nepoznata){answer={dostava_nepoznata:true};}else delete answer.dostava_nepoznata;
        var r=await api.send('/api/agents/run',{token:sesija.token(),telo:{task:'',nastavak_id:sid,nastavak_rev:p.rev,dopuna:answer},oblik:function(v){return !!v.preparation;}});
        if(moja!==genOt || !trenutni || trenutni.id!==id)return;
        if(r.ok){await otvori(sid);ucitajOveru();}
        else {save.disabled=false;poruka('nc-otvoren-stanje','greska','Dopuna nije potvrđena. Proverite unos i otvorite sačuvano stanje pre ponovnog pokušaja.');}
      };
    }
    async function otvori(sid) {
      if (!trenutni) return;
      var moja = ++genOt, id = trenutni.id;
      poruka("nc-overa-poruka", "ucitavanje", "Otvaranje nacrta…");
      var r = await api.get("/api/staging/" + encodeURIComponent(sid), { token: sesija.token(), oblik: function (x) { return typeof x.tekst === "string" && typeof x.status === "string"; } });
      if (moja !== genOt || !trenutni || trenutni.id !== id) return;
      if (!r.ok) {
        var g = r.greska || {};
        poruka("nc-overa-poruka", "greska", g.kod === "NOT_FOUND" ? "Nacrt nije dostupan." : "Nacrt nije otvoren. Ništa nije promenjeno.");
        return;
      }
      var x = r.podaci;
      if(x.id!==sid||x.predmet_id!==id){poruka('nc-overa-poruka','greska','Nacrt ne pripada izabranom predmetu. Ništa nije promenjeno.');return;}
      var draftPath='#/predmeti/'+encodeURIComponent(id)+'/nacrt';
      if(/^[0-9a-fA-F-]{36}$/.test(sid)&&root.location.hash.indexOf(draftPath)===0)root.history.replaceState(root.history.state,'',draftPath+'/'+encodeURIComponent(sid));
      root.dispatchEvent(new Event('vx:beni-source-read')); // Read-model refresh only; no business command.
      if(x.preparation){await prikaziPripremu(x,moja);return;}
      if (x.tip === TIP_PREDLOGA || x.tip === TIP_ZA_SUD) { otvoriUsvajanje(x, moja); return; }
      poruka("nc-overa-poruka", null); ocistiNacrt(); genOt = moja;
      nacrt = { sid: sid, tekst: x.tekst, sacuvan: x.tekst, naziv: tekst(x.naziv) || "Nacrt", tip: tekst(x.tip), status: tekst(x.status),
                izmenjeno: !!x.izmenio_advokat, izmenjenoAt: x.izmenjeno_at,
                instructionAvailable:x.instruction_available===true, revisionDiffAvailable:x.revision_diff_available===true, instruction:x.instruction||null,
                sha256: x.sha256, rev: x.rev, revisions:x.revisions||[], officeProfile: x.office_profile || null, preparationRule:x.preparation_rule||null, clientReply: x.client_reply || null, expertReview: x.expert_review || x.court_notice || null };
      $("nc-naslov-nacrta").textContent = "Nacrt: " + nacrt.naziv;
      $("nc-tekst").value = nacrt.tekst;
      $("nc-rezultat").hidden = false;
      prikaziOtvoren();
      if (nacrt.tip === TIP_ODGOVOR_KLIJENTU) ucitajIzvoz(moja);
      $("nc-naslov-nacrta").setAttribute("tabindex", "-1"); $("nc-naslov-nacrta").focus();
    }

    async function ucitajIzvoz(moja) {
      var mid=trenutni.id, sid=nacrt.sid;
      nacrt.savedOutput={loading:true}; $('nc-docx').disabled=true;
      var base='/api/predmeti/'+encodeURIComponent(mid)+'/nacrti/'+encodeURIComponent(sid);
      var r=await api.get(base+'/izvoz',{token:sesija.token(),oblik:function(x){return typeof x.enabled==='boolean';}});
      if(moja!==genOt || !nacrt || nacrt.sid!==sid || !trenutni || trenutni.id!==mid)return;
      if(r.ok && r.podaci.enabled===false){nacrt.savedOutput=null;$('nc-docx').disabled=false;return;}
      $('nc-docx').hidden=true;
      var card=el('section','notice');card.id='nc-saved-output';
      $('nc-akcije').after(card);
      if(!r.ok || !Array.isArray(r.podaci.revisions) || !r.podaci.memorandum){
        card.append(el('p',null,'Sačuvani izvoz nije dostupan. Proverite memorandum kancelarije i osvežite nacrt. Nacrt nije promenjen.'));
        nacrt.savedOutput={blocked:true};return;
      }
      var state=r.podaci, select=el('select');select.id='nc-output-revision';
      var label=el('label','field__label','Sačuvana revizija za Word');label.htmlFor=select.id;
      state.revisions.forEach(function(v){var opt=el('option',null,'Revizija '+v.revision);opt.value=String(v.revision);select.append(opt);});
      select.value=String(state.current_revision);
      var button=el('button','btn','Preuzmi sačuvanu reviziju na memorandumu');button.type='button';
      var message=el('p');message.setAttribute('role','status');
      card.append(el('h3',null,'Word na memorandumu'),el('p',null,state.memorandum.naziv),label,select,
        el('p',null,'Izvozi se izabrani sačuvani tekst. Nesačuvane izmene u editoru se ne unose u fajl.'),button,message);
      nacrt.savedOutput={state:state};
      var existing=state.artifacts && state.artifacts.find(function(a){return a.kind==='docx' && a.revision===state.current_revision;});
      if(existing) porukaEml(card,existing,mid,sid,moja,state.artifacts);
      button.onclick=async function(){
        if(button.disabled)return;button.disabled=true;select.disabled=true;
        var selected=state.revisions.find(function(v){return String(v.revision)===select.value;});
        message.textContent='Čuvanje izabrane revizije…';
        var prepared=await api.send(base+'/docx-artefakt',{metod:'POST',token:sesija.token(),
          telo:{revision:selected.revision,text_sha256:selected.sha256,memorandum_sha256:state.memorandum.sha256},
          oblik:function(x){return typeof x.id==='string' && x.kind==='docx' && x.revision===selected.revision;}});
        if(moja!==genOt || !nacrt || nacrt.sid!==sid || !trenutni || trenutni.id!==mid)return;
        if(!prepared.ok){message.textContent='Priprema nije potvrđena. Osvežite sačuvane izlaze pre ponavljanja.';button.disabled=false;select.disabled=false;return;}
        var file=await api.preuzmi('/api/predmeti/'+encodeURIComponent(mid)+'/izlazi/'+encodeURIComponent(prepared.podaci.id),{metod:'GET',token:sesija.token(),tip:DOCX});
        if(moja!==genOt || !nacrt || nacrt.sid!==sid || !trenutni || trenutni.id!==mid)return;
        button.disabled=false;select.disabled=false;
        if(!file.ok){message.textContent='Sačuvani fajl nije preuzet. Osvežite izlaze; nacrt nije promenjen.';return;}
        nacrt.savedOutput.artifact=prepared.podaci;
        preuzmiBlob(file);
        message.textContent='Preuzeta sačuvana revizija '+selected.revision+'. Nacrt nije promenjen.';
        porukaEml(card,prepared.podaci,mid,sid,moja,[]);
      };
    }

    function porukaEml(card,attachment,mid,sid,moja,artifacts) {
      var previous=$('nc-output-email');if(previous)previous.remove();
      var section=el('section');section.id='nc-output-email';
      section.append(el('h3',null,'Neposlata poruka sa prilogom'),
        el('p',null,'Lokalni .eml izvoz sam ne pravi Gmail nacrt i ne šalje poruku.'),
        el('p',null,'Prilog: '+attachment.filename+' · sačuvana revizija '+attachment.revision));
      function field(id,label,multiline){
        var l=el('label','field__label',label),input=el(multiline?'textarea':'input','field__input');
        input.id=id;l.htmlFor=id;section.append(l,input);return input;
      }
      var recipient=field('nc-output-recipient','Primalac',false);recipient.type='email';recipient.maxLength=254;
      var subject=field('nc-output-subject','Naslov poruke',false);subject.maxLength=200;
      var body=field('nc-output-body','Tekst poruke',true);body.maxLength=50000;
      var label=el('label'),confirm=el('input');confirm.type='checkbox';confirm.id='nc-output-confirm-recipient';
      label.append(confirm,d.createTextNode(' Potvrđujem izabranog primaoca i prikazani prilog.'));
      var button=el('button','btn','Pripremi poruku (.eml)');button.type='button';
      var status=el('p');status.setAttribute('role','status');section.append(label,button,status);card.append(section);
      function current(){return genOt===moja && nacrt && nacrt.sid===sid && trenutni && trenutni.id===mid;}
      async function testDraft(artifact){
        if(!artifact.test_draft_adapter_available || !current())return;
        var box=el('section','notice'),info=el('p',null,'Lokalni testni adapter. Pravi Gmail nije pozvan.');box.append(info);section.append(box);
        var path='/api/predmeti/'+encodeURIComponent(mid)+'/poruke/eml/'+encodeURIComponent(artifact.id)+'/test-nacrt';
        var read=await api.get(path,{token:sesija.token()});if(!current())return;
        if(!read.ok || !read.podaci.preview){info.textContent='Pregled testnog nacrta nije dostupan. Ništa nije poslato.';return;}
        var saved=read.podaci.preview;
        box.append(el('p',null,'Primalac: '+saved.recipient),el('p',null,'Naslov: '+saved.subject),el('pre',null,saved.body),
          el('p',null,'Prilog: '+saved.filename+' · '+saved.attachment_sha256));
        var confirm=el('button','btn','Potvrđujem ovaj testni nacrt');confirm.type='button';box.append(confirm);
        function state(value){
          info.textContent=value.state==='CONFIRMED_TEST_DRAFT'?'Testni nacrt je sačuvan i ponovo pročitan. Pravi Gmail nije pozvan; ništa nije poslato.':
            value.state==='OUTCOME_UNKNOWN'?'Ishod nacrta nije poznat. Ne ponavljajte zahtev; potrebno je razjašnjenje.':
            value.state==='NOT_SENT'?'Potvrđeno je da zahtev nije poslat. Nema automatskog ponavljanja.':'Pregledajte sačuvanu poruku pre potvrde testnog nacrta.';
          confirm.disabled=value.state!=='NOT_REQUESTED';
        }
        state(read.podaci);
        confirm.onclick=async function(){
          if(confirm.disabled || !current())return;confirm.disabled=true;
          var result=await api.send(path,{metod:'POST',token:sesija.token(),telo:{}});
          if(!current())return;
          if(result.ok && result.podaci.live_gmail===false && result.podaci.sent===false)state(result.podaci);
          else info.textContent='Ishod testnog nacrta nije potvrđen. Osvežite status; ne ponavljajte naslepo.';
        };
      }
      async function gmailDraft(artifact){
        if(!artifact.gmail_draft_adapter_available || !current())return;
        var previous=d.getElementById('nc-output-gmail-'+artifact.id);if(previous)previous.remove();
        var box=el('section','notice'),info=el('p',null,'Gmail nacrt se pravi samo na odobrenom testnom nalogu. Ništa se ne šalje.');
        box.style.minWidth='0';box.style.overflowWrap='anywhere';
        box.id='nc-output-gmail-'+artifact.id;box.append(info);section.append(box);
        var path='/api/predmeti/'+encodeURIComponent(mid)+'/poruke/eml/'+encodeURIComponent(artifact.id)+'/gmail-nacrt';
        var read=await api.get(path,{token:sesija.token()});if(!current() || !box.isConnected)return;
        if(!read.ok || !read.podaci.preview || read.podaci.live_gmail!==true){
          info.textContent='Gmail prijava ili trajna zaštita nisu potvrđene. Nacrt nije zatražen.';return;
        }
        var saved=read.podaci.preview;
        var preview=el('pre',null,saved.body);preview.style.whiteSpace='pre-wrap';preview.style.overflowWrap='anywhere';
        box.append(el('p',null,'Primalac: '+saved.recipient),el('p',null,'Naslov: '+saved.subject),preview,
          el('p',null,'Prilog: '+saved.filename+' · '+saved.attachment_sha256));
        var confirm=el('button','btn','Potvrđujem pravljenje Gmail nacrta');confirm.type='button';box.append(confirm);
        function state(value){
          confirm.textContent=value.can_verify_existing?'Proveri već napravljeni Gmail nacrt':'Potvrđujem pravljenje Gmail nacrta';
          confirm.disabled=value.state!=='NOT_REQUESTED' && !value.can_verify_existing;
          info.textContent=value.state==='CONFIRMED_GMAIL_DRAFT'?'Gmail nacrt je sačuvan i ponovo pročitan. Ništa nije poslato.':
            value.state==='READBACK_PENDING'?'Poznat nacrt čeka proveru. Dugme samo ponovo čita taj nacrt; ne pravi novi.':
            value.state==='OUTCOME_UNKNOWN'?'Ishod Gmail pokušaja nije poznat. Ne pravite ponovo isti nacrt; potrebna je provera.':
            'Pregledajte primaoca, tekst i prilog pre pravljenja Gmail nacrta.';
        }
        state(read.podaci);
        confirm.onclick=async function(){
          if(confirm.disabled || !current() || !box.isConnected)return;confirm.disabled=true;
          var result=await api.send(path,{metod:'POST',token:sesija.token(),telo:{}});
          if(!current() || !box.isConnected)return;
          if(result.ok && result.podaci.live_gmail===true && result.podaci.sent===false)state(result.podaci);
          else info.textContent='Ishod Gmail pokušaja nije potvrđen. Osvežite status; ne ponavljajte naslepo.';
        };
      }
      async function download(id){
        var file=await api.preuzmi('/api/predmeti/'+encodeURIComponent(mid)+'/poruke/eml/'+encodeURIComponent(id),{metod:'GET',token:sesija.token(),tip:'message/rfc822'});
        if(!current())return;
        if(file.ok){preuzmiBlob(file);status.textContent='Preuzeta je neposlata .eml poruka. Preuzimanje ne pravi Gmail nacrt.';}
        else status.textContent='Poruka nije preuzeta. Proverite sačuvane izlaze; ništa nije poslato.';
      }
      (artifacts||[]).filter(function(a){return a.kind==='eml' && a.revision===attachment.revision;}).forEach(function(a){
        var saved=el('button','btn','Preuzmi sačuvanu neposlatu poruku');saved.type='button';saved.onclick=function(){download(a.id);};section.append(saved);
        testDraft(a);gmailDraft(a);
      });
      button.onclick=async function(){
        if(button.disabled || !current())return;
        if(!confirm.checked || !recipient.checkValidity() || !recipient.value || !subject.value.trim() || !body.value.trim()){
          status.textContent='Unesite i potvrdite primaoca, naslov i tekst poruke.';return;
        }
        button.disabled=true;status.textContent='Priprema lokalne neposlate poruke…';
        var r=await api.send('/api/predmeti/'+encodeURIComponent(mid)+'/poruke/eml',{metod:'POST',token:sesija.token(),
          telo:{attachment_id:attachment.id,attachment_sha256:attachment.sha256,recipient:recipient.value,recipient_confirmed:true,subject:subject.value,body:body.value},
          oblik:function(x){return x.kind==='eml' && typeof x.id==='string' && x.gmail_draft_created===false && x.sent===false;}});
        if(!current())return;
        if(!r.ok){status.textContent='Ishod čuvanja nije potvrđen. Osvežite sačuvane izlaze pre novog pokušaja; ništa nije poslato.';return;}
        await download(r.podaci.id);
        if(current())await testDraft(r.podaci);
        if(current())await gmailDraft(r.podaci);
        if(current())button.disabled=false;
      };
    }

    function preuzmiBlob(file) {
      var url=URL.createObjectURL(file.blob),a=el('a');a.href=url;a.download=file.ime||'Nacrt.docx';d.body.append(a);a.click();a.remove();
      setTimeout(function(){URL.revokeObjectURL(url);},10000);
    }
    async function sacuvaj() {
      if (!nacrt || !nacrt.sid || nacrt.status !== "pending" || radiOvera) return false;
      var t = $("nc-tekst").value;
      if (!t.trim()) { poruka("nc-otvoren-stanje", "greska", "Nacrt ne može biti prazan. Ništa nije sačuvano."); return false; }
      if (t === nacrt.sacuvan) return true;
      var sid = nacrt.sid, moja = genOt;
      radiOvera = true; $("nc-sacuvaj").disabled = true; $("nc-odobri").disabled = true;
      poruka("nc-otvoren-stanje", "ucitavanje", "Čuvanje izmena…");
      var telo = { tekst: t.slice(0, 100000) };
      if (nacrt.tip === TIP_ODGOVOR_KLIJENTU || ["pregled_nalaza","pregled_sudskog_poziva"].includes(nacrt.tip)) { telo.sha256 = nacrt.sha256; telo.rev = nacrt.rev; }
      var r = await api.send("/api/staging/" + encodeURIComponent(sid) + "/tekst", { metod: "PATCH", telo: telo, token: sesija.token(),
        oblik: function (x) { return x.sacuvano === true && ((nacrt.tip !== TIP_ODGOVOR_KLIJENTU && !["pregled_nalaza","pregled_sudskog_poziva"].includes(nacrt.tip))
          || (/^[0-9a-f]{64}$/.test(x.sha256 || "") && Number.isInteger(x.rev) && x.rev > nacrt.rev)); } });
      radiOvera = false; $("nc-sacuvaj").disabled = false; $("nc-odobri").disabled = !odobrenjeDostupno();
      if (moja !== genOt || !nacrt || nacrt.sid !== sid) return false;
      if (r.ok && r.podaci) {
        nacrt.sacuvan = t; nacrt.izmenjeno = true; nacrt.izmenjenoAt = r.podaci.izmenjeno_at;
        if (nacrt.tip === TIP_ODGOVOR_KLIJENTU || ["pregled_nalaza","pregled_sudskog_poziva"].includes(nacrt.tip)) {
          nacrt.sha256 = r.podaci.sha256; nacrt.rev = r.podaci.rev;
          if (nacrt.clientReply) nacrt.clientReply.odobrenje = null;
        }
        prikaziOtvoren();
        poruka("nc-otvoren-stanje", "uspeh", "Izmene su sačuvane. " + (nacrt.tip === TIP_ODGOVOR_KLIJENTU && !odobrenjeDostupno()
          ? "Čeka stručni pregled. Odobravanje nije dostupno u ovom izdanju." : "Čeka vašu overu."));
        return true;
      }
      var g = r.greska || {};
      if (g.kod === "CONFLICT") { poruka("nc-otvoren-stanje", "greska", "Nacrt je u međuvremenu odobren ili odbijen — izmena nije sačuvana."); ucitajOveru(); return false; }
      poruka("nc-otvoren-stanje", g.ishodNepoznat ? "nepoznato" : "greska", g.ishodNepoznat
        ? "Ishod čuvanja nije poznat. Otvorite nacrt ponovo pre odobrenja." : "Izmene nisu sačuvane. Tekst je i dalje na ekranu.");
      return false;
    }
    async function odobri() {
      if (!nacrt || !nacrt.sid || nacrt.status !== "pending" || radiOvera) return;
      if (!odobrenjeDostupno()) {
        poruka("nc-otvoren-stanje", "nepoznato", "Odobravanje nije dostupno u ovom izdanju. Nacrt možete pregledati, ispraviti i izvesti; ništa nije poslato.");
        return;
      }
      var sid = nacrt.sid;
      if (!(await sacuvaj())) return;                         // odobrava se SAČUVAN tekst — nikad onaj sa ekrana bez čuvanja
      if (!nacrt || nacrt.sid !== sid) return;
      radiOvera = true; $("nc-odobri").disabled = true; $("nc-sacuvaj").disabled = true;
      await odluci(sid, "approve", null);
      radiOvera = false; $("nc-odobri").disabled = !odobrenjeDostupno(); $("nc-sacuvaj").disabled = false;
    }

    /* ── MIR001 C3b: AI radni predlog → izričito usvajanje → dokument za sud ──
     * Ugovori (routers/drafting.py, shared/usvajanje_nacrta.py):
     *   GET  /api/staging/{predlog} → {tip:"nacrt_iz_spisa", status_teksta, predlog:{stavke, procesne_tacke, dokumenti}, dokumenti_za_sud}
     *   POST /api/staging/{predlog}/dokument-za-sud → dokument za sud (prazan; ponovljen zahtev = ista verzija na čekanju)
     *   POST /api/staging/{dok}/stavka {stavka, odluka: USVOJENO|ODBACENO} — tekst stavke dodaje SERVER iz snimka
     *   POST /api/staging/{dok}/procesne-tacke {tacke}; PATCH /api/staging/{dok}/tekst {tekst}
     *   POST /api/staging/{dok}/approve {sha256, rev} — odobrava se tačno prikazan tekst i odluke
     *   POST /api/staging/{dok}/docx → samo odobren tekst, bez naslova i podnožja sistema
     * AI predlog se ne menja, ne odobrava i ne izvozi. Ništa se ne usvaja automatski; „usvoji sve“ ne postoji. */
    var GRANICA_NAPOMENA = "═══ VINDEX — INTERNE NAPOMENE";
    // isto pravilo kao server (shared/usvajanje_nacrta._RE_OZNAKA): velikim slovima uz bilo koji razdvajač, ili uz crticu
    var OZNAKA_SPISA = /(^|[^\wА-Яа-я])(?:(?:DOK|ДОК)[ \t\u00a0.\-\u2010-\u2015\u2212]*|(?:[Dd][Oo][Kk]|[Дд][Оо][Кк])[\-\u2010-\u2015\u2212])\d/;
    var ODLUKE_TACKE = [["", "— izaberite —"], ["POTVRDJENO", "Potvrđujem (upišite stanje)"], ["ISPRAVLJENO", "Ispravljam (upišite tačno stanje)"],
                        ["NEPOZNATO", "Nepoznato — ne mogu pouzdano da utvrdim"], ["NIJE_PRIMENLJIVO", "Nije primenljivo"]];
    var STANJE_DOK = { PROCITAN: "pročitan", DELIMICNO_PROCITAN: "delimično pročitan", BEZ_TEKSTA: "bez teksta", NIJE_PROCITAN: "nije pročitan" };
    function enc(x) { return encodeURIComponent(String(x)); }
    function zaSudPorukaGreske(g, podrazumevano) {
      return g.ishodNepoznat ? "Ishod nije poznat. Osvežite dokument pre sledećeg koraka."
        : g.kod === "CONFLICT" ? "Dokument za sud je u međuvremenu promenjen, odobren ili odbijen. Prikazano je trenutno stanje — proverite ga."
        : g.kod === "NOT_FOUND" ? "Dokument nije dostupan." : podrazumevano;
    }
    async function otvoriUsvajanje(x, moja) {
      var pr = x, dokId = null;
      if (x.tip === TIP_ZA_SUD) {
        dokId = x.id;
        var rp = await api.get("/api/staging/" + enc((x.usvajanje || {}).predlog_id), { token: sesija.token(), oblik: function (y) { return typeof y.tip === "string"; } });
        if (moja !== genOt) return;
        if (!rp.ok || rp.podaci.tip !== TIP_PREDLOGA) { poruka("nc-overa-poruka", "greska", "AI predlog iz kog je dokument nastao nije dostupan. Ništa nije promenjeno."); return; }
        pr = rp.podaci;
      } else {
        var dz = (pr.dokumenti_za_sud || []).slice().sort(function (a, b) { return (b.verzija || 0) - (a.verzija || 0); });
        var cek = dz.filter(function (d) { return d.status === "pending"; })[0] || dz[0];
        dokId = cek ? cek.id : null;
      }
      var dok = null;
      if (dokId) {
        var rd = await api.get("/api/staging/" + enc(dokId), { token: sesija.token(), oblik: function (y) { return !!y.usvajanje; } });
        if (moja !== genOt) return;
        if (!rd.ok) { poruka("nc-overa-poruka", "greska", "Dokument za sud nije otvoren. Ništa nije promenjeno."); return; }
        dok = rd.podaci.usvajanje;
      }
      poruka("nc-overa-poruka", null); ocistiNacrt(); genOt = moja;
      nacrt = { sid: pr.id, usvajanje: true, naziv: "AI radni predlog", tip: TIP_PREDLOGA, status: tekst(pr.status),
                predmetId: pr.predmet_id, predlog: pr.predlog || null, dok: dok, sacuvanSud: dok ? dok.tekst : "", radi: false,
                crtanoZa: dok ? String(dok.id) : null };
      $("nc-naslov-nacrta").textContent = "AI radni predlog i dokument za sud";
      $("nc-tekst").hidden = true; $("nc-tekst-oznaka").hidden = true; $("nc-akcije").hidden = true;
      $("nc-rezultat").hidden = false;
      var deo = String(pr.tekst || "").split(GRANICA_NAPOMENA);
      if (!nacrt.predlog) {
        $("nc-tekst").hidden = false; $("nc-tekst-oznaka").hidden = false; $("nc-tekst").readOnly = true; $("nc-tekst").value = deo[0].trim();
        $("nc-tekst-oznaka").textContent = "AI predlog (samo za čitanje; ne izvozi se)";
        poruka("nc-otvoren-stanje", "nepoznato", "Ovaj nacrt je izrađen pre kontrolisanog usvajanja i nema zapis za usvajanje. Ne izvozi se kao dokument za sud; izradite novi predlog.");
      } else {
        $("nc-napomene").textContent = deo.length > 1 ? (GRANICA_NAPOMENA + deo.slice(1).join(GRANICA_NAPOMENA)).trim() : "(nema)";
        $("nc-usvajanje").hidden = false;
        crtajUsvajanje();
      }
      $("nc-naslov-nacrta").setAttribute("tabindex", "-1"); $("nc-naslov-nacrta").focus();
    }
    function dokumentIzvora(oznaka) {
      return ((nacrt && nacrt.predlog && nacrt.predlog.dokumenti) || []).filter(function (d) { return d.oznaka === oznaka; })[0] || null;
    }
    function prikazIzvora(oznaka) {
      var d = dokumentIzvora(oznaka), det = el("details", "adopt__src");
      det.append(el("summary", null, oznaka + (d && tekst(d.naziv) ? " — " + tekst(d.naziv) : "") + (d && STANJE_DOK[d.stanje] ? " (" + STANJE_DOK[d.stanje] + ")" : "") + " · prikaži dokument"));
      var pre = el("pre", "adopt__pre", d && d.dokument_id ? "Učitavanje…" : "Dokument nije dostupan za prikaz (nije pročitan ili nije u spisu).");
      det.append(pre);
      det.addEventListener("toggle", async function () {
        if (!det.open || !d || !d.dokument_id || det.dataset.ucitan) return;
        det.dataset.ucitan = "1";
        var izv = root.VxPredmetIzvor;
        var r = izv ? await izv.ucitajTekst(nacrt.predmetId, d.dokument_id, sesija.token()) : { ok: false };
        pre.textContent = r.ok ? (r.dostupan ? r.tekst : "Dokument nema pročitan tekst.") : "Tekst dokumenta nije učitan.";
      });
      return det;
    }
    function tackeSaEkrana() {
      var m = {};
      $("nc-tacke").querySelectorAll("li[data-tacka]").forEach(function (li) {
        m[li.dataset.tacka] = { odluka: li.querySelector("[data-polje=odluka]").value, tekst: li.querySelector("[data-polje=tekst]").value };
      });
      return m;
    }
    /* Tačke čiji izbor ili opis na ekranu nije ono što je sačuvano (GATE-02 B1: odobrava se samo sačuvano). */
    function nesacuvaneTacke(ekr) {
      var sac = (nacrt && nacrt.dok && nacrt.dok.procesne_tacke) || {};
      ekr = ekr || tackeSaEkrana();
      return Object.keys(ekr).filter(function (k) {
        var x = sac[k] || {};
        if (!ekr[k].odluka) return false;               // bez odluke nema šta da se sačuva (sačuvana se ne može poništiti)
        return ekr[k].odluka !== (x.odluka || "") || tekst(ekr[k].tekst) !== tekst(x.tekst);
      });
    }
    function crtajUsvajanje() {
      if (!nacrt || !nacrt.usvajanje || !nacrt.predlog) return;
      var ekranTacke = tackeSaEkrana(), zadrzi = {}, dokId = nacrt.dok ? String(nacrt.dok.id) : null;
      if (nacrt.crtanoZa === dokId || nacrt.crtanoZa === null)
        nesacuvaneTacke(ekranTacke).forEach(function (k) { zadrzi[k] = ekranTacke[k]; });
      nacrt.crtanoZa = dokId;
      var dok = nacrt.dok, odluke = {};
      ((dok && dok.stavke) || []).forEach(function (s) { odluke[s.id] = s; });
      var otvoreno = nacrt.status !== "rejected" && (!dok || dok.status === "pending");
      var lista = $("nc-stavke"); lista.replaceChildren();
      nacrt.predlog.stavke.forEach(function (s) {
        var li = el("li", "adopt__item"); li.dataset.stavka = s.id;
        li.append(el("p", "adopt__text", s.tekst));
        // R1: u dokument za sud ulazi `tekst_za_dokument` — izvod naveden bez interne oznake spisa (DOK-nn)
        var zaDok = tekst(s.tekst_za_dokument) ? s.tekst_za_dokument : s.tekst;
        if (zaDok !== s.tekst) {
          li.append(el("p", "adopt__meta", "U dokument za sud ulazi (izvod bez interne oznake spisa):"));
          li.append(el("p", "adopt__text", zaDok));
        }
        if (OZNAKA_SPISA.test(zaDok)) li.append(el("p", "adopt__state", "Sadrži internu oznaku spisa (DOK-nn), koju sud ne poznaje — posle usvajanja je u tekstu zamenite nazivom dokumenta; dok je u tekstu, odobrenje nije moguće."));
        if (s.izvori && s.izvori.length) {
          li.append(el("p", "adopt__meta", "Izvori koje navodi AI (nisu provereni): " + s.izvori.join(", ")));
          s.izvori.forEach(function (oz) { li.append(prikazIzvora(oz)); });
        } else li.append(el("p", "adopt__meta", "AI uz ovu stavku ne navodi dokument spisa."));
        var o = odluke[s.id] || {};
        li.append(el("p", "adopt__state", o.odluka === "USVOJENO" ? "Usvojeno u dokument za sud" + (o.u_tekstu_doslovno ? "" : " — u dokumentu je izmenjeno ili uklonjeno")
          : o.odluka === "ODBACENO" ? "Ne usvajam — ne ulazi u dokument za sud" : "Nije odlučeno — nije u dokumentu za sud"));
        if (otvoreno && o.odluka !== "USVOJENO") {
          var a = el("span", "review__actions");
          var da = el("button", "text-btn text-btn--line", "Proverio sam — usvajam u dokument za sud"); da.type = "button";
          da.addEventListener("click", function () { odluciStavku(s.id, "USVOJENO"); });
          a.append(da);
          if (!o.odluka) {
            var ne = el("button", "text-btn", "Ne usvajam"); ne.type = "button";
            ne.addEventListener("click", function () { odluciStavku(s.id, "ODBACENO"); });
            a.append(ne);
          }
          li.append(a);
        }
        lista.append(li);
      });
      var tl = $("nc-tacke"); tl.replaceChildren();
      var sacuvane = (dok && dok.procesne_tacke) || {};
      nacrt.predlog.procesne_tacke.forEach(function (t) {
        var li = el("li", "adopt__item"); li.dataset.tacka = t.kljuc;
        li.append(el("p", "adopt__state", t.naziv));
        if (tekst(t.pomoc)) li.append(el("p", "adopt__meta", t.pomoc));
        (t.kandidati || []).forEach(function (c) {
          li.append(el("p", "adopt__meta", "Iz spisa (doslovno, značenje nije utvrđeno): " + c.oznaka + " — „" + c.izvod + "“"
            + (c.nije_utvrdjeno && c.nije_utvrdjeno.length ? " · Nije utvrđeno: " + c.nije_utvrdjeno.join("; ") : "")
            + (c.kasnije && c.kasnije.length ? " · Kasnije u spisu: " + c.kasnije.join("; ") : "")));
        });
        var s = sacuvane[t.kljuc] || {}, z = otvoreno ? zadrzi[t.kljuc] : null;
        var sel = el("select", "field__input"); sel.setAttribute("aria-label", "Odluka: " + t.naziv);
        ODLUKE_TACKE.forEach(function (x) { var op = el("option", null, x[1]); op.value = x[0]; op.disabled = !x[0] && !!s.odluka; sel.append(op); });
        sel.value = (z ? z.odluka : s.odluka) || ""; sel.disabled = !otvoreno; sel.dataset.polje = "odluka";
        var ta = el("textarea", "field__input field__input--area"); ta.rows = 2; ta.maxLength = 2000;
        ta.setAttribute("aria-label", "Stanje kako ga vi utvrđujete: " + t.naziv); ta.value = (z ? z.tekst : s.tekst) || ""; ta.readOnly = !otvoreno; ta.dataset.polje = "tekst";
        li.append(sel, ta);
        if (z) li.append(el("p", "adopt__state", "Nesačuvana izmena — sačuvajte odluke pre odobrenja."));
        else if (s.odluka) li.append(el("p", "adopt__meta", "Sačuvano: vaša odluka (" + (datum(s.at) || "") + ")."));
        tl.append(li);
      });
      $("nc-tacke-sacuvaj").hidden = !otvoreno;
      // dokument za sud
      var t2 = $("nc-sud-tekst");
      t2.value = dok ? dok.tekst : ""; nacrt.sacuvanSud = t2.value;
      t2.readOnly = !otvoreno;
      t2.placeholder = dok ? "" : "Prazno: dokument za sud nastaje tek kad usvojite stavku ili sami napišete tekst.";
      var odobren = !!(dok && dok.status === "approved" && dok.odobreno);
      $("nc-sud-sacuvaj").hidden = !otvoreno; $("nc-sud-odobri").hidden = !otvoreno;
      $("nc-sud-docx").hidden = !odobren; $("nc-sud-nova").hidden = !odobren || nacrt.status === "rejected";
      var r = $("nc-razlozi"); r.replaceChildren();
      ((dok && dok.razlozi_protiv_odobrenja) || []).forEach(function (x) { r.append(el("li", null, x)); });
      poruka("nc-sud-stanje", odobren ? "uspeh" : "nepoznato",
        nacrt.status === "rejected" && !odobren ? "AI predlog je odbijen — iz njega se više ništa ne usvaja."
        : !dok ? "Dokument za sud još ne postoji. Ništa iz AI predloga nije u njemu."
        : odobren ? "Odobren dokument za sud (verzija " + dok.verzija + ", " + datum(dok.odobreno.at) + "). .docx sadrži ovaj tekst (osnovno formatiranje: red sa „# “ je naslov, **…** podebljano). Usvajanje je vaša odluka — sistem nije proverio da su tvrdnje tačne."
        : dok.status === "rejected" ? "Ova verzija dokumenta za sud je odbijena."
        : "Dokument za sud, verzija " + dok.verzija + " — čeka vaše odobrenje. Usvojene stavke su ovde; nijedna nije proverena od strane sistema.");
    }
    async function obezbediDokument() {
      if (nacrt.dok) return true;
      var pid = nacrt.sid;
      var r = await api.send("/api/staging/" + enc(nacrt.sid) + "/dokument-za-sud", { token: sesija.token(), oblik: function (x) { return typeof x.id === "string" || typeof x.id === "number"; } });
      if (!isti(pid)) return false;
      if (!r.ok) { poruka("nc-sud-poruka", "greska", zaSudPorukaGreske(r.greska || {}, "Dokument za sud nije napravljen. Ništa nije promenjeno.")); return false; }
      nacrt.dok = r.podaci;
      return true;
    }
    async function osveziDokument() {
      if (!nacrt || !nacrt.dok) return;
      var sid = nacrt.sid;
      var rd = await api.get("/api/staging/" + enc(nacrt.dok.id), { token: sesija.token(), oblik: function (y) { return !!y.usvajanje; } });
      if (rd.ok && nacrt && nacrt.sid === sid) { nacrt.dok = rd.podaci.usvajanje; crtajUsvajanje(); }
    }
    async function zaSud(fn) {                     // jedna radnja odjednom; ishod uvek ponovo nacrta ekran
      if (!nacrt || !nacrt.usvajanje || nacrt.radi) return;
      var sid = nacrt.sid;
      nacrt.radi = true; $("nc-usvajanje").querySelectorAll("button").forEach(function (b) { b.disabled = true; });
      try { await fn(); } finally {
        if (nacrt && nacrt.sid === sid) {
          nacrt.radi = false; $("nc-usvajanje").querySelectorAll("button").forEach(function (b) { b.disabled = false; });
        }
      }
    }
    function nesacuvanTekst() {
      return !!nacrt && (!nacrt.dok || nacrt.dok.status === "pending") && $("nc-sud-tekst").value !== (nacrt.dok ? nacrt.sacuvanSud : "");
    }
    function isti(pid) { return !!nacrt && nacrt.sid === pid; }       // GATE-02 N4: kasan odgovor drugog predloga se odbacuje
    function odluciStavku(sid, odluka) {
      return zaSud(async function () {
        poruka("nc-sud-poruka", null);
        if (nesacuvanTekst()) { poruka("nc-sud-poruka", "greska", "Prvo sačuvajte izmene teksta dokumenta za sud — usvojena stavka se dodaje na kraj sačuvanog teksta."); return; }
        var pid = nacrt.sid;
        if (!(await obezbediDokument())) return;
        var r = await api.send("/api/staging/" + enc(nacrt.dok.id) + "/stavka", { telo: { stavka: sid, odluka: odluka }, token: sesija.token(), oblik: function (x) { return !!x.id; } });
        if (!isti(pid)) return;
        if (r.ok) { nacrt.dok = r.podaci; crtajUsvajanje(); poruka("nc-sud-poruka", "uspeh", odluka === "USVOJENO" ? "Stavka " + sid + " je dodata na kraj dokumenta za sud." : "Stavka " + sid + " ne ulazi u dokument za sud."); return; }
        poruka("nc-sud-poruka", "greska", zaSudPorukaGreske(r.greska || {}, "Odluka nije sačuvana. Ništa nije promenjeno."));
        await osveziDokument();
      });
    }
    function sacuvajTacke() {
      return zaSud(async function () {
        poruka("nc-sud-poruka", null);
        var tacke = {}, n = 0;
        $("nc-tacke").querySelectorAll("li[data-tacka]").forEach(function (li) {
          var o = li.querySelector("[data-polje=odluka]").value;
          if (!o) return;
          tacke[li.dataset.tacka] = { odluka: o, tekst: li.querySelector("[data-polje=tekst]").value.slice(0, 2000) }; n++;
        });
        var bezOdluke = [];
        $("nc-tacke").querySelectorAll("li[data-tacka]").forEach(function (li) {
          if (!li.querySelector("[data-polje=odluka]").value && tekst(li.querySelector("[data-polje=tekst]").value)) bezOdluke.push(li.dataset.tacka);
        });
        if (bezOdluke.length) { poruka("nc-sud-poruka", "greska", "Uz opis izaberite i odluku (" + bezOdluke.length + " tačk" + (bezOdluke.length === 1 ? "a" : "e") + "). Ništa nije sačuvano."); return; }
        if (!n) { poruka("nc-sud-poruka", "greska", "Niste izabrali nijednu odluku. Ništa nije sačuvano."); return; }
        var bez = Object.keys(tacke).filter(function (k) { return (tacke[k].odluka === "POTVRDJENO" || tacke[k].odluka === "ISPRAVLJENO") && !tacke[k].tekst.trim(); });
        if (bez.length) { poruka("nc-sud-poruka", "greska", "Uz „potvrđujem“ ili „ispravljam“ upišite stanje kako ga vi utvrđujete. Ništa nije sačuvano."); return; }
        if (nesacuvanTekst()) { poruka("nc-sud-poruka", "greska", "Prvo sačuvajte izmene teksta dokumenta za sud."); return; }
        var pid = nacrt.sid;
        if (!(await obezbediDokument())) return;
        var r = await api.send("/api/staging/" + enc(nacrt.dok.id) + "/procesne-tacke", { telo: { tacke: tacke }, token: sesija.token(), oblik: function (x) { return !!x.id; } });
        if (!isti(pid)) return;
        if (r.ok) { nacrt.dok = r.podaci; crtajUsvajanje(); poruka("nc-sud-poruka", "uspeh", "Odluke o procesnim informacijama su sačuvane (" + n + ")."); return; }
        poruka("nc-sud-poruka", "greska", zaSudPorukaGreske(r.greska || {}, "Odluke nisu sačuvane (proverite opis i izvore). Ništa nije promenjeno."));
        await osveziDokument();
      });
    }
    async function sacuvajSudTekst() {
      var t = $("nc-sud-tekst").value;
      if (!t.trim()) { poruka("nc-sud-poruka", "greska", "Dokument za sud je prazan. Ništa nije sačuvano."); return false; }
      if (nacrt.dok && t === nacrt.sacuvanSud) return true;
      var pid = nacrt.sid;
      if (!(await obezbediDokument())) return false;
      var r = await api.send("/api/staging/" + enc(nacrt.dok.id) + "/tekst", { metod: "PATCH", telo: { tekst: t.slice(0, 100000) }, token: sesija.token(), oblik: function (x) { return x.sacuvano === true; } });
      if (!isti(pid)) return false;
      if (r.ok) { await osveziDokument(); poruka("nc-sud-poruka", "uspeh", "Tekst dokumenta za sud je sačuvan."); return true; }
      poruka("nc-sud-poruka", "greska", zaSudPorukaGreske(r.greska || {}, "Tekst nije sačuvan. Tekst je i dalje na ekranu."));
      if ((r.greska || {}).kod === "CONFLICT") await osveziDokument();
      return false;
    }
    function odobriZaSud() {
      return zaSud(async function () {
        poruka("nc-sud-poruka", null);
        var nes = nesacuvaneTacke();
        if (nes.length) {
          poruka("nc-sud-poruka", "greska", "Imate nesačuvane odluke o procesnim informacijama (" + nes.length + "). Sačuvajte ih ili ih vratite — odobrava se samo ono što je sačuvano. Ništa nije odobreno.");
          return;
        }
        var pid = nacrt.sid;
        if (!(await sacuvajSudTekst()) || !isti(pid)) return;
        var d0 = nacrt.dok;
        if (d0.razlozi_protiv_odobrenja && d0.razlozi_protiv_odobrenja.length) {
          poruka("nc-sud-poruka", "greska", "Dokument još ne može da se odobri — pogledajte spisak ispod teksta."); return;
        }
        var r = await api.send("/api/staging/" + enc(d0.id) + "/approve", { telo: { sha256: d0.sha256, rev: d0.rev }, token: sesija.token(), oblik: function (x) { return typeof x.status === "string"; } });
        if (!isti(pid)) return;
        await osveziDokument();
        if (r.ok && r.podaci.status === "approved") { poruka("nc-sud-poruka", "uspeh", "Dokument za sud je odobren. Ne dodaje se u bazu znanja kancelarije."); ucitajOveru(); return; }
        poruka("nc-sud-poruka", "greska", zaSudPorukaGreske(r.greska || {}, "Dokument nije odobren. Pogledajte šta još nedostaje."));
      });
    }
    function docxZaSud() {
      return zaSud(async function () {
        if (!nacrt.dok || nacrt.dok.status !== "approved") return;
        poruka("nc-sud-poruka", "ucitavanje", "Priprema .docx fajla…");
        var r = await api.preuzmi("/api/staging/" + enc(nacrt.dok.id) + "/docx", { telo: {}, token: sesija.token(), tip: DOCX });
        if (!r.ok) { poruka("nc-sud-poruka", "greska", r.greska.kod === "CONFLICT" ? "Fajl nije napravljen: izvozi se samo odobren tekst, a sačuvan tekst se razlikuje od odobrenog." : "Fajl nije preuzet. Pokušajte ponovo."); return; }
        var url = URL.createObjectURL(r.blob), a = el("a");
        a.href = url; a.download = r.ime || "Dokument_za_sud.docx"; d.body.append(a); a.click(); a.remove();
        setTimeout(function () { URL.revokeObjectURL(url); }, 10000);
        poruka("nc-sud-poruka", "uspeh", "Fajl „" + (r.ime || "Dokument_za_sud.docx") + "“ je preuzet — sadrži odobren tekst.");
      });
    }
    function novaVerzija() {
      return zaSud(async function () {
        var pid = nacrt.sid;
        var r = await api.send("/api/staging/" + enc(nacrt.sid) + "/dokument-za-sud", { token: sesija.token(), oblik: function (x) { return !!x.id; } });
        if (!isti(pid)) return;
        if (r.ok) { nacrt.dok = r.podaci; crtajUsvajanje(); poruka("nc-sud-poruka", "uspeh", "Nova verzija " + r.podaci.verzija + " — ponovo je odobravate; procesne informacije ponovo odlučujete."); ucitajOveru(); return; }
        poruka("nc-sud-poruka", "greska", zaSudPorukaGreske(r.greska || {}, "Nova verzija nije napravljena."));
      });
    }

    /* ── Izrada nacrta ── */
    async function generisi() {
      if (salje || !trenutni || !katalog) return;
      var tip = $("nc-tip").value, opis = $("nc-opis").value.trim();
      if (!katalog.tipovi.some(function (x) { return x.tip === tip; })) { poruka("nc-poruka", "greska", "Izaberite vrstu podneska sa spiska."); $("nc-tip").focus(); return; }
      if (opis.length < 20) { poruka("nc-poruka", "greska", "Opis činjenica mora imati bar 20 znakova."); $("nc-opis").focus(); return; }
      var telo = { tip: tip, opis: opis.slice(0, 5000), predmet_id: trenutni.id };
      var sv = $("nc-sud").value;
      if (sv && katalog.sudovi) {
        var del = sv.split("\u0001"), s = (katalog.sudovi[del[0]] || [])[Number(del[1])];
        if (s) { telo.sud_naziv = tekst(s.naziv).slice(0, 200); if (tekst(s.adresa)) telo.sud_adresa = tekst(s.adresa).slice(0, 300); }
      }
      var ss = sesija.stanje();
      if (ss.stanje !== sesija.STANJA.PRIJAVLJEN || ss.korisnik !== trenutni.korisnik) { poruka("nc-poruka", "greska", "Niste prijavljeni. Nacrt nije izrađen."); return; }
      var moja = ++gen, id = trenutni.id, korisnik = trenutni.korisnik;
      k = new AbortController();
      zakljucaj(true); ocistiNacrt();
      poruka("nc-poruka", "ucitavanje", "Izrada nacrta i provera navoda… (do minut)");
      var r = await api.send("/api/podnesak", { telo: telo, token: sesija.token(), signal: k.signal, oblik: function (x) { return typeof x.odgovor === "string" && x.odgovor.trim() !== ""; } });
      if (moja !== gen || !trenutni || trenutni.id !== id || sesija.stanje().korisnik !== korisnik) return;
      k = null; zakljucaj(false);
      if (r.ok && r.podaci) {
        poruka("nc-poruka", null);
        nacrt = { tekst: r.podaci.odgovor, naziv: tekst(r.podaci.naziv) || "Nacrt", tip: tip };
        $("nc-naslov-nacrta").textContent = "Nacrt: " + nacrt.naziv;
        $("nc-tekst").value = nacrt.tekst;
        $("nc-rezultat").hidden = false;
        var mesta = (nacrt.tekst.match(/\[proveriti relevantan član\]/g) || []).length;
        if (r.podaci.critique_applied === false) poruka("nc-provera", "nepoznato", "Provera izmišljenih navoda NIJE potvrđena za ovaj nacrt. Svaki naveden član i broj odluke proverite u izvoru.");
        else if (r.podaci.critique_applied === null) poruka("nc-provera", "nepoznato", "Prikazan je nacrt iste vrste za ovaj predmet izrađen pre nekoliko minuta (nije izrađen ponovo).");
        else if (mesta) poruka("nc-provera", "nepoznato", "Nacrt sadrži " + mesta + (mesta === 1 ? " mesto označeno" : " mesta označena") + " „[proveriti relevantan član]“ — tamo član nije potkrepljen izvorom.");
        setTimeout(function () { if (trenutni && trenutni.id === id) ucitajOveru(); }, 1500);
        return;
      }
      if (r.ok) { poruka("nc-poruka", "nepoznato", "Nacrt je izrađen, ali odgovor nije mogao da se pročita. Proverite nacrte na overi."); return; }
      var g = r.greska || {};
      if (g.ishodNepoznat) { poruka("nc-poruka", "nepoznato", "Nacrt nije dobijen: veza je prekinuta ili server nije odgovorio ispravno. Možda je izrađen — proverite nacrte na overi pre ponovnog pokušaja."); setTimeout(ucitajOveru, 1500); return; }
      poruka("nc-poruka", "greska", {
        VALIDATION_ERROR: "Server nije prihvatio vrstu ili opis. Nacrt nije izrađen.",
        NOT_FOUND: "Predmet nije dostupan. Nacrt nije izrađen.",
        FORBIDDEN: "Izrada nacrta nije dostupna za vaš nalog ili su krediti potrošeni.",
        RATE_LIMITED: "Previše nacrta u kratkom roku (najviše 5 u minutu). Pokušajte ponovo malo kasnije.",
        AUTH_REQUIRED: "Prijava više nije važeća. Nacrt nije izrađen.",
      }[g.kod] || "Server je odbio zahtev. Nacrt nije izrađen.");
    }

    async function docx() {
      if (!nacrt || !trenutni) return;
      if (nacrt.savedOutput) return;
      var t = $("nc-tekst").value;
      if (!t.trim()) { poruka("nc-docx-poruka", "greska", "Nacrt je prazan."); return; }
      var r;
      if (nacrt.sid) {
        /* MIR001 C3b: nacrt sa pregleda izvozi SERVER iz sačuvanog teksta — samo tekst za sud, bez internih napomena.
           Nesačuvana izmena se prvo čuva (kao pre odobrenja), da DOCX bude ono što advokat vidi. */
        if (nacrt.status === "pending" && t !== nacrt.sacuvan && !(await sacuvaj())) return;
        $("nc-docx").disabled = true;
        poruka("nc-docx-poruka", "ucitavanje", "Priprema .docx fajla…");
        r = await api.preuzmi("/api/staging/" + encodeURIComponent(nacrt.sid) + "/docx", { telo: {}, token: sesija.token(), tip: DOCX });
      } else {
        $("nc-docx").disabled = true;
        poruka("nc-docx-poruka", "ucitavanje", "Priprema .docx fajla…");
        r = await api.preuzmi("/api/nacrti/export/docx", { telo: { tekst: t.slice(0, 100000), naslov: nacrt.naziv.slice(0, 200), tip: nacrt.tip }, token: sesija.token(), tip: DOCX });
      }
      $("nc-docx").disabled = false;
      if (!r.ok && r.greska.kod === "CONFLICT") {
        poruka("nc-docx-poruka", "greska", "Fajl nije napravljen: tekst za sud još sadrži izostavljena mesta [IZOSTAVLJENO …] ili [PROVERITI …], " +
          "ili granica internih napomena nije pronađena. Razrešite ih u tekstu, sačuvajte i pokušajte ponovo. Interne napomene se ne izvoze.");
        return;
      }
      if (!r.ok) { poruka("nc-docx-poruka", "greska", "Fajl nije preuzet (" + (r.greska.kod === "SERVER_ERROR" ? "greška na serveru" : "neispravan odgovor") + "). Nacrt je i dalje na ekranu."); return; }
      var url = URL.createObjectURL(r.blob), a = el("a");
      a.href = url; a.download = r.ime || "Nacrt.docx"; d.body.append(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 10000);
      poruka("nc-docx-poruka", "uspeh", "Fajl „" + (r.ime || "Nacrt.docx") + "“ je preuzet.");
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
      ucitajKatalog();
      ucitajOveru();
    }

    $("nc-forma").addEventListener("submit", function (e) { e.preventDefault(); generisi(); });
    $("nc-docx").addEventListener("click", docx);
    $("nc-sacuvaj").addEventListener("click", sacuvaj);
    $("nc-odobri").addEventListener("click", odobri);
    $("nc-tacke-sacuvaj").addEventListener("click", sacuvajTacke);
    $("nc-sud-sacuvaj").addEventListener("click", function () { zaSud(sacuvajSudTekst); });
    $("nc-sud-odobri").addEventListener("click", odobriZaSud);
    $("nc-sud-docx").addEventListener("click", docxZaSud);
    $("nc-sud-nova").addEventListener("click", novaVerzija);
    var odjavi = sesija.naPromenu(function (novo, staro) { if (novo.korisnik !== staro.korisnik || novo.stanje !== staro.stanje) { katalog = null; ocisti(); } });

    function beniOdlazak(){var dirty=!!nacrt&&(nacrt.dok?nesacuvanTekst():$('nc-tekst').value!==nacrt.sacuvan);return !dirty||root.confirm('Imate nesačuvane izmene. Napustiti ovaj tekst bez čuvanja?');}
    return { postavi: postavi, aktiviraj: aktiviraj, ocisti: ocisti, beniOdlazak:beniOdlazak, beniOtvori:function(pid,sid){if(trenutni&&trenutni.id===pid)return otvori(sid);}, zaustavi: function () { odjavi(); ocisti(); } };
  }

  root.VxNacrtPredmeta = Object.freeze({ napravi: napravi });
})(window);
