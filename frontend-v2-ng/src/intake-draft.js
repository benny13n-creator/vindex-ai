/* Explicit durable unfinished input. No localStorage content or final writer. */
(function(root){"use strict";
  function napravi(o){
    var d=root.document,$=function(k){return d.getElementById(k);},version=null,saved=null,gen=0,busy=false,edit=0;
    var keys=['nov-naziv','nov-tip','nov-opis','npo-opis'].concat(['postupak','oblast','zahtev','faza','nasa_stranka_ime','nasa_stranka_uloga'].map(function(k){return 'nov-tax-'+k;}));
    function status(t){$('nov-draft-stanje').textContent=t;}
    function changed(){edit++;status('Poslednja izmena nije sačuvana.');}
    keys.forEach(function(k){$(k).addEventListener('input',changed);$(k).addEventListener('change',changed);});
    d.addEventListener("vindex:intake-input-changed",changed);
    function content(){var f={};keys.forEach(function(k){f[k]=$(k).value;});return {fields:f,jobs:o.prijem.idsPrijema()};}
    function reset(){gen++;version=null;saved=null;busy=false;$('nov-draft-sacuvaj').disabled=true;status('Čuvanje još nije provereno.');}
    function shape(x){return x.ok===true && Number.isSafeInteger(x.version) && x.version>=0 && (!x.saved || (x.saved.fields && Array.isArray(x.saved.jobs)));}
    async function read(restore){
      var g=++gen,user=o.sesija.stanje().korisnik;busy=true;$('nov-draft-sacuvaj').disabled=true;
      var r=await o.api.get('/api/smart-intake/draft',{token:o.sesija.token(),oblik:shape});
      if(g!==gen || user!==o.sesija.stanje().korisnik)return;
      busy=false;
      if(!r.ok){status('Sačuvani prijem nije dostupan. Unos nije potvrđen; pokušajte učitavanje ponovo.');return;}
      version=r.podaci.version;saved=r.podaci.saved;$('nov-draft-sacuvaj').disabled=false;
      status(saved?'Postoji sačuvani prijem. Učitajte ga za nastavak; novi unos ga ne prepisuje dok ne kliknete Sačuvaj.':'Nema sačuvanog prijema. Novi unos još nije sačuvan.');
      if(!restore || !saved)return;
      // Restore only supported raw inputs, never a client/COI/permission decision.
      o.prijem.ocisti();o.rucno.zatvori();await o.tax.ucitaj();
      if(g!==gen || user!==o.sesija.stanje().korisnik)return;
      if(saved.jobs.length)o.prijem.obnoviPrijem(saved.jobs);
      $('nov-tax-postupak').value=saved.fields['nov-tax-postupak']||'';
      $('nov-tax-postupak').dispatchEvent(new Event('change',{bubbles:true}));
      keys.forEach(function(k){$(k).value=saved.fields[k]||'';});
      status('Sačuvani prijem je učitan. Predmet još nije otvoren; proverite podatke pre potvrde.');
    }
    async function save(){
      if(busy || version===null)return;
      var g=++gen,user=o.sesija.stanje().korisnik,at=edit,payload=content();busy=true;$('nov-draft-sacuvaj').disabled=true;status('Čuvanje nije još potvrđeno…');
      var r=await o.api.send('/api/smart-intake/draft',{telo:{expected:version,content:payload},token:o.sesija.token(),oblik:shape});
      if(g!==gen || user!==o.sesija.stanje().korisnik)return;
      busy=false;$('nov-draft-sacuvaj').disabled=false;
      if(!r.ok){version=null;$('nov-draft-sacuvaj').disabled=true;status('Čuvanje NIJE potvrđeno. Učitajte sačuvani prijem da proverite ishod; nemojte slepo ponavljati.');return;}
      version=r.podaci.version;saved=r.podaci.saved;status(at===edit?'Prijem je sačuvan u bazi. Predmet nije otvoren.':'Raniji unos je sačuvan; poslednja izmena NIJE sačuvana.');
    }
    $('nov-draft-sacuvaj').addEventListener('click',save);$('nov-draft-nastavi').addEventListener('click',function(){read(true);});
    o.sesija.naPromenu(reset);
    return {otvori:async function(){reset();$('nov-sacuvani-prijem').hidden=true;var g=gen;
      var r=await o.api.get('/api/smart-intake/capabilities',{token:o.sesija.token()});
      if(g!==gen || !r.ok || !r.podaci || r.podaci.ocr_language_confirmation!==true)return;
      $('nov-sacuvani-prijem').hidden=false;read(false);},zatvori:reset};
  }
  root.VxIntakeDraft=Object.freeze({napravi:napravi});
})(window);
