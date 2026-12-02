/* Instalacija Vindex web-aplikacije iz primarnog V2 prikaza. */
(function () {
  "use strict";

  var dugme = document.getElementById("install-app-btn");
  var dijalog = document.getElementById("install-app-dialog");
  var zatvori = document.getElementById("install-app-close");
  var potvrdi = document.getElementById("install-app-confirm");
  var ponuda = document.getElementById("install-app-native");
  var uputstvo = document.getElementById("install-app-instructions");
  if (!dugme || !dijalog || !zatvori || !potvrdi || !ponuda || !uputstvo) return;

  var odlozeniDogadjaj = null;
  var instalacijaUToku = false;
  var instalirano = false;
  function samostalnaAplikacija() {
    return instalirano || window.matchMedia("(display-mode: standalone)").matches ||
      window.matchMedia("(display-mode: window-controls-overlay)").matches ||
      window.navigator.standalone === true;
  }
  if (samostalnaAplikacija()) dugme.hidden = true;

  function tekstUputstva() {
    var ua = navigator.userAgent || "";
    var platforma = navigator.platform || "";
    var ios = /iPad|iPhone|iPod/i.test(ua) || (platforma === "MacIntel" && navigator.maxTouchPoints > 1);
    if (ios) return "Na iPhone-u ili iPad-u otvorite stranicu u Safari-ju, dodirnite Podeli (Share), pa „Add to Home Screen“ („Dodaj na početni ekran“).";
    if (/Android/i.test(ua)) return "Na Android uređaju u Chrome-u otvorite meni ⋮ i izaberite „Install app“ ili „Add to Home screen“.";
    if (/Macintosh|Mac OS X/i.test(ua) && /Safari/i.test(ua) && !/Chrome|Chromium|Edg/i.test(ua)) {
      return "Na Mac računaru u Safari-ju otvorite meni Podeli (Share) i izaberite „Add to Dock“, ako je ta opcija dostupna.";
    }
    if (/Edg\//i.test(ua)) return "U Edge-u otvorite meni ⋯ → Apps („Aplikacije“) → Install this site as an app („Instaliraj ovaj sajt kao aplikaciju“).";
    if (/Chrome|Chromium/i.test(ua)) return "U Chrome-u otvorite meni ⋮ → Cast, save, and share („Prebacivanje, čuvanje i deljenje“) → Install page as app („Instaliraj stranicu kao aplikaciju“). Ako je prikazana ikona instalacije desno u adresnoj traci, možete izabrati i nju.";
    return "Ako pregledač ne nudi instalaciju, otvorite Vindex u običnom Chrome ili Edge prozoru. U Chrome-u izaberite ⋮ → Cast, save, and share → Install page as app; u Edge-u ⋯ → Apps → Install this site as an app.";
  }

  function otvori() {
    if (samostalnaAplikacija()) return;
    uputstvo.textContent = tekstUputstva();
    if (typeof dijalog.showModal === "function") {
      if (!dijalog.open) dijalog.showModal();
    } else {
      dijalog.setAttribute("open", "");
    }
  }

  function zatvoriDijalog() {
    if (typeof dijalog.close === "function" && dijalog.open) dijalog.close();
    else dijalog.removeAttribute("open");
  }

  async function pokreniInstalaciju() {
    if (instalacijaUToku || samostalnaAplikacija()) return;
    if (!odlozeniDogadjaj) { otvori(); return; }
    var instalacija = odlozeniDogadjaj;
    // A browser offer is single-use. Consume it before any asynchronous work.
    odlozeniDogadjaj = null;
    ponuda.hidden = true;
    instalacijaUToku = true;
    potvrdi.disabled = true;
    dugme.disabled = true;
    dugme.setAttribute("aria-busy", "true");
    try {
      // This must remain in the user's click handler, before the first await.
      await instalacija.prompt();
      var izbor = await instalacija.userChoice;
      if (izbor && izbor.outcome === "accepted") zatvoriDijalog();
      else {
        otvori();
        uputstvo.textContent = "Instalacija nije završena. " + tekstUputstva();
      }
    } catch (greska) {
      otvori();
      uputstvo.textContent = "Pregledač nije pokrenuo instalaciju. " + tekstUputstva();
    } finally {
      instalacijaUToku = false;
      potvrdi.disabled = false;
      dugme.disabled = false;
      dugme.removeAttribute("aria-busy");
    }
  }

  dugme.addEventListener("click", pokreniInstalaciju);
  potvrdi.addEventListener("click", pokreniInstalaciju);
  zatvori.addEventListener("click", zatvoriDijalog);
  dijalog.addEventListener("click", function (dogadjaj) {
    if (dogadjaj.target === dijalog) zatvoriDijalog();
  });

  window.addEventListener("beforeinstallprompt", function (dogadjaj) {
    dogadjaj.preventDefault();
    if (samostalnaAplikacija()) return;
    odlozeniDogadjaj = dogadjaj;
    ponuda.hidden = false;
  });

  window.addEventListener("appinstalled", function () {
    instalirano = true;
    odlozeniDogadjaj = null;
    ponuda.hidden = true;
    dugme.hidden = true;
    zatvoriDijalog();
  });

  try {
    var parametri = new URLSearchParams(window.location.search);
    // A link may open instructions, never automatically invoke installation.
    if (parametri.get("instaliraj") === "1") otvori();
  } catch (greska) {}
})();
