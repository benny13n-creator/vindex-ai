# -*- coding: utf-8 -*-
"""
Website Premium Positioning (founder, 2026-11-01) — ugovori javnog sajta.

  1. Nula oznaka verzije proizvoda na svemu što posetilac vidi ili čuje: tekst, naslov,
     meta/OG opisi, alt, aria-label. Tehničke adrese asseta (/v2/site/…) i interni
     `data-status` nisu korisnički tekst i ne mere se.
  2. Nema internih naziva projekta, sprintova, zahteva, migracija ni CI statistike.
  3. MIR (Miroslav): nijedna nepotvrđena sposobnost se ne prikazuje kao dostupna —
     nacrt iz spisa (MIR-03: kontrola C3B_CONTROLLED_DRAFTING_READY i READY_FOR_FOUNDER_PRODUCTION_APPROVAL,
     ali puštanje, dostupnost korisniku i prihvatanje nisu dokazani, a kvalitet AI teksta ima materijalna
     ograničenja), korporativni rad (MIR-04 BLOCKED_REQUIREMENTS_DETAIL),
     samostalna/pozadinska AI obrada (MIR-05 BLOCKED_AUTHORITY).
  4. Email podsetnici: isporuka nije potvrđena (LIVE_EMAIL_DELIVERY_NOT_VERIFIED), a
     podešavanje i slanje postoje u kodu — sajt ne tvrdi ni „šalje“ ni „ne šalje“.
  5. Nema apsolutnih garancija ishoda ni tačnosti.
Dokaz tvrdnji: docs/website-v2/07_PREMIUM_POSITIONING_RELEASE.md.
"""
import html as _html
import os
import re
import sys

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import api  # noqa: E402

STRANICE = ["/", "/kako-radi", "/funkcionalnosti", "/za-advokate", "/bezbednost", "/beta"]


@pytest.fixture(scope="module")
def k():
    return TestClient(api.app)


def _povrsine(telo: str) -> str:
    """Sve što posetilac vidi ili čuje: vidljiv tekst + title + meta/OG opisi + alt + aria-label + title atributi."""
    bez = re.sub(r"<!--.*?-->|<script.*?</script>|<style.*?</style>", " ", telo, flags=re.S)
    atributi = [a for a in re.findall(r'\s(?:alt|aria-label|title|content|placeholder)="([^"]*)"', bez)
                if not re.match(r"(https?:)?/", a)]   # adrese (og:image, canonical) nisu tekst za posetioca
    tekst = re.sub(r"<[^>]+>", " ", bez)
    return _html.unescape(re.sub(r"\s+", " ", tekst + " " + " ".join(atributi)))


OZNAKE_VERZIJE = [r"\bV\s?2\b", r"\bV\s?3\b", r"version\s*2", r"verzij[aeiu]\s*2", r"legacy", r"klasičn",
                  r"stara aplikacija", r"nova aplikacija", r"stari interfejs", r"novi interfejs", r"nova generacija",
                  r"next[- ]gen", r"preview"]
INTERNO = [r"\bMIR-?0\d", r"Miroslav", r"\bBojan", r"\bsprint", r"migracij", r"\bCI\b", r"\bPR #", r"pytest",
           r"\bOCR001\b", r"\bNS0\d\d", r"\bVCR0", r"feature flag", r"\bstaging\b", r"\bbackend\b", r"\bendpoint"]


@pytest.mark.parametrize("ruta", STRANICE)
def test_nema_oznake_verzije_proizvoda(k, ruta):
    t = _povrsine(k.get(ruta).text)
    nadjeno = [rx for rx in OZNAKE_VERZIJE if re.search(rx, t, re.I)]
    assert not nadjeno, f"{ruta}: oznaka verzije {nadjeno}"


def test_generator_nikad_ne_objavljuje_klasicni_prikaz():
    """Odbrana i na nivou generatora, ne samo podataka: LEGACY_ONLY nije javni status i nema javnu oznaku."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
    import gradi_sajt
    assert "LEGACY_ONLY" not in gradi_sajt.JAVNI_STATUSI
    assert gradi_sajt.registar()["statusi"]["LEGACY_ONLY"]["javno"] is None


def test_poruke_forme_nemaju_oznaku_verzije(k):
    js = re.sub(r"/\*.*?\*/", " ", k.get("/v2/site/sajt.js").text, flags=re.S)   # komentari nisu poruke
    poruke = " ".join(re.findall(r'"([^"]{12,})"', js))
    assert not [rx for rx in OZNAKE_VERZIJE if re.search(rx, poruke, re.I)]


@pytest.mark.parametrize("ruta", STRANICE)
def test_nema_internih_naziva_ni_statistike(k, ruta):
    t = _povrsine(k.get(ruta).text)
    nadjeno = [rx for rx in INTERNO if re.search(rx, t, re.I)]
    assert not nadjeno, f"{ruta}: interni pojmovi {nadjeno}"


@pytest.mark.parametrize("ruta", STRANICE)
def test_miroslav_sposobnosti_nisu_oglasene_kao_dostupne(k, ruta):
    t = _povrsine(k.get(ruta).text).lower()
    for rx in (r"iz spisa", r"na osnovu (celog )?spisa", r"spreman za (sud|podnošenje)", r"gotov podnesak za",
               r"korporativ", r"ugovorni tim", r"due diligence", r"svakog jutra analizir", r"automatski analizir",
               r"u pozadini", r"samostaln[aio] (pripremа|priprema|analizira|radi)", r"autonomn", r"umesto vas"):
        assert not re.search(rx, t), f"{ruta}: {rx}"
    # Nacrt je uvek polazna tačka koju overava advokat, gde god se pominje.
    if "nacrt podneska" in t:
        assert "polazn" in _povrsine(k.get("/kako-radi").text).lower()


@pytest.mark.parametrize("ruta", STRANICE)
def test_podsetnici_se_ne_tvrde_ni_poricu(k, ruta):
    t = _povrsine(k.get(ruta).text).lower()
    assert "podsetni" not in t, f"{ruta}: tvrdnja o podsetnicima bez potvrđene isporuke"


@pytest.mark.parametrize("ruta", STRANICE)
def test_nema_apsolutnih_garancija(k, ruta):
    t = _povrsine(k.get(ruta).text).lower()
    for rx in (r"garan(t|cij)", r"uvek tačn", r"potpuno tačn", r"bez greš", r"nikad(a)? ne propust", r"sve rokove",
               r"automatski (šalje|prati|upisuje|potvrđuje)", r"enterprise", r"revolucion", r"sudu spreman",
               r"zamenjuje (advokat|pravn)"):
        assert not re.search(rx, t), f"{ruta}: {rx}"


@pytest.mark.parametrize("ruta", STRANICE)
def test_poreklo_se_ne_tvrdi_univerzalno(k, ruta):
    """Prihvatanje PR #65: poreklo je dokazano za podatke i tvrdnje izdvojene iz dokumenata, a stavka analize
    može nositi klasu UNKNOWN (shared/genome_contract.py:61,197; analiza-predmeta.js „Poreklo nepoznato“).
    Ručni unosi (beleške, zadaci) nemaju dokument kao izvor. Zato bez „svaki podatak / svaka stavka“."""
    t = _povrsine(k.get(ruta).text).lower()
    for rx in (r"svak[ia] podat", r"svak[aeu] stavk[aeu] (analize )?(nosi|sa) porekl", r"svaku stavku sa porekl",
               r"porekl\w* svake stavke", r"odluka uvek", r"svaki dobija samo"):
        assert not re.search(rx, t), f"{ruta}: {rx}"
    if ruta == "/funkcionalnosti":
        assert "poreklo nije zabeleženo" in t                       # neprovereno poreklo se kaže


def test_granice_iz_nezavisnog_pregleda_ostaju_vidljive(k):
    """Nalazi adversarijalnog pregleda (2026-11-01), dokazani u kodu:
    - relativni rok (teče od dostavljanja) se ne preračunava u datum (uploaded_doc/deadline_parser.py, N03-FD3);
    - oznaka „bez izvora“ u nacrtu je samoprovera modela koja propušta opštepoznate članove (shared/drafting_grounding.py);
    - anonimizacija ne gasi prijavu na nalog (routers/gdpr.py menja samo profil; frontend-v2-ng/index.html to i kaže);
    - odobren nacrt ne ulazi uvek u znanje kancelarije (frontend-v2-ng/src/nacrt-predmeta.js);
    - kalkulator ne računa duži rok za štetu iz krivičnog dela (zastarelost.py, čl. 377)."""
    za = _povrsine(k.get("/za-advokate").text)
    assert "ne preračunava sam" in za and "teče od dostavljanja" in za
    assert "krivičnim delom" in za and "krivičnim delom" in _povrsine(k.get("/kako-radi").text)
    for ruta in STRANICE:
        t = _povrsine(k.get(ruta).text)
        assert "nije potkrepljen izvorom" not in t, ruta           # tvrdnja o potpunom označavanju
        assert not re.search(r"odobren nacrt postaje", t, re.I), ruta
    assert "ne gasi prijavu na nalog" in _povrsine(k.get("/bezbednost").text)
    assert "nije našao izvor" in _povrsine(k.get("/funkcionalnosti").text)


def test_pocetna_predstavlja_odobreni_tok_i_vodi_u_katalog(k):
    """Početna uvodi Vindex, a namenski opis Benija pripada samo stranici /beni."""
    t = k.get("/").text
    main = re.search(r"<main\b[^>]*>(.*?)</main>", t, re.S).group(1)
    sekcije = re.findall(r'<section\b[^>]*aria-labelledby="([^"]+)"', main)
    assert sekcije == [
        "naslov", "zamisao-naslov", "tok-naslov", "prostor-naslov", "odgovornost-naslov", "zavrsetak-naslov",
    ]
    assert 'id="beni-demo"' not in main
    assert "Beni je AI saradnik u Vindexu" not in main
    beni = k.get("/beni")
    assert beni.status_code == 200
    assert "Beni je AI saradnik u Vindexu" in _povrsine(beni.text)
    assert len(re.findall(r'<figure class="snimak', t)) == 2
    assert 'class="stavka' not in t
    assert 'href="/funkcionalnosti">Pogledajte sve funkcionalnosti' in t
    assert 'href="/beta"' not in t
    assert 'href="/app"' in t


def test_za_advokate_je_jedan_tok_jednog_predmeta(k):
    t = k.get("/za-advokate").text
    koraci = re.findall(r'<li class="prica__korak">', t)
    assert 5 <= len(koraci) <= 8
    vidljivo = _povrsine(t)
    assert "U predmetu naknade štete" in vidljivo
    assert "Primer je prikazan sa fiktivnim podacima." in vidljivo
    for rx in (r"dobi(li|o) (smo )?spor", r"presuda u korist", r"uštede?l", r"sati manje", r"\d+\s*%"):
        assert not re.search(rx, vidljivo, re.I), rx            # bez izmišljenog ishoda
