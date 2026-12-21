/* Shared inputs in the EXISTING three matter-entry modes. Data, not rights. */
(function (root) {
  "use strict";
  var POLJA = ["postupak", "oblast", "zahtev", "faza", "nasa_stranka_ime", "nasa_stranka_uloga"];
  function napravi(o) {
    var d = root.document, $ = function (k) { return d.getElementById("nov-tax-" + k); };
    var katalog = null, gen = 0, k = null;
    function opcija(v, t) { var e=d.createElement("option"); e.value=v; e.textContent=t; return e; }
    function uloge() {
      var p = katalog && katalog.procedures.find(function (x) { return x.value === $("postupak").value; });
      var sel=$("nasa_stranka_uloga"); sel.replaceChildren(opcija("", "— uloga nije određena —"));
      if (p) p.roles.forEach(function (r) { sel.append(opcija(r.value,r.label)); });
      sel.disabled=!p; $("nasa_stranka_ime").disabled=!p;
      if (!p) $("nasa_stranka_ime").value="";
      // Existing automatic source linking knows plaintiff/defendant only.
      // Other procedural roles are entered explicitly above, never guessed.
      var nd=d.getElementById("nd-klijent-strana");
      if (nd) { nd.value=""; nd.disabled=!p || p.value!=="parnica"; }
    }
    function ocisti() {
      gen++; if (k) { k.abort(); k=null; }
      POLJA.forEach(function (p) { $(p).value=""; });
      uloge();
    }
    async function ucitaj() {
      if(katalog) { $("postupak").disabled=false; return; }
      var moja=++gen; k=new AbortController();
      var r=await o.api.get("/api/predmeti/forma-opcije", {token:o.sesija.token(),signal:k.signal,
        oblik:function (x) { return x.version===1 && Array.isArray(x.procedures) && x.procedures.every(function (p) {
          return /^[a-z_]{1,40}$/.test(p.value) && typeof p.label==="string" && Array.isArray(p.roles)
            && p.roles.every(function (v) { return /^[a-z_]{1,40}$/.test(v.value) && typeof v.label==="string"; });
        }); }});
      if (moja!==gen) return; k=null;
      var por=d.getElementById("nov-tax-stanje");
      if (!r.ok) { por.textContent="Izbor postupka trenutno nije dostupan. Polja ostaju neodređena."; return; }
      if(r.podaci.enabled===false){katalog=null;d.getElementById("nov-taksonomija").hidden=true;return;}
      d.getElementById("nov-taksonomija").hidden=false;
      katalog=r.podaci; var vrednost=$("postupak").value;
      $("postupak").replaceChildren(opcija("", "— postupak nije određen —"));
      katalog.procedures.forEach(function (p) { $("postupak").append(opcija(p.value,p.label)); });
      $("postupak").value=vrednost; $("postupak").disabled=false; por.textContent="Postupak, oblast, zahtev i fazu određujete zasebno. Neodređeno ostaje prazno.";
      uloge();
    }
    function vrednosti() {
      if(!katalog)return {}; var out={}; POLJA.forEach(function (p) { var v=$(p).value.trim(); if(v) out[p]=v; }); return out;
    }
    function greska() {
      var v=vrednosti();
      return !!v.nasa_stranka_ime!==!!v.nasa_stranka_uloga ? "Odredite ime i odgovarajuću ulogu naše stranke zajedno." : "";
    }
    $("postupak").addEventListener("change",uloge);
    ocisti();
    return {ocisti:ocisti,ucitaj:ucitaj,vrednosti:vrednosti,greska:greska};
  }
  root.VxTaksonomijaPredmeta=Object.freeze({napravi:napravi});
})(window);
