# -*- coding: utf-8 -*-
"""Kanonski čitalački ugovor za domen ROKOVA.

BETA-DEADLINE-DOMAIN-001.

ZAŠTO POSTOJI

Trinaest mesta u produkcionom kodu čitalo je tabelu `rokovi`. Ta tabela **ne
postoji** u produkciji (`GET /rest/v1/rokovi` → `404 / PGRST205`) i nikada nije
ni napravljena — nijedna migracija je ne kreira.

Presudan strukturni nalaz nije to što tabele nema, nego to što **nema nijednog
pisca**: nula `INSERT`/`UPDATE`/`UPSERT`/`DELETE` nad `rokovi` u celom repou.
Da je tabela sutra napravljena, ostala bi trajno prazna i svih trinaest upita
vratilo bi nula redova. Dakle ovo nije šema koja nedostaje — ovo je čitalačka
polovina ugovora čija druga polovina nikada nije napisana, dok je domenski
objekat u međuvremenu dobio stvarnog vlasnika.

KO JE STVARNI VLASNIK — mereno, ne pretpostavljeno

    predmet_hronologija   10 pisaca   (rokovi_lanac, intake, case_dna,
                                       predmeti_close, copilot, learning, api)
    rocista                3 pisca
    zadaci                 5+ pisaca
    rokovi                 0 pisaca

Svaka stvarna putanja kojom rok ulazi u sistem — ZPP lanac procesnih rokova,
Intake Wizard, Genome, zatvaranje predmeta — piše u `predmet_hronologija`.

ZAŠTO ROČIŠTA NISU OVDE

`rocista` je zaseban domenski objekat, ne sinonim. Šest mesta dohvata `rocista`
i `rokovi` u ISTOM `asyncio.gather`-u i prikazuje ih u odvojenim sekcijama
(„ROČIŠTA DANAS" vs „HITNI ROKOVI"). Spajanje bi svaki rok prikazalo i kao
ročište — dvostruko brojanje na ekranu koji advokat koristi da ne propusti dan.
Isto važi za `zadaci`: `zadaci.py` dohvata obe u istom `gather`-u i ispisuje ih
kao dve odvojene stavke, a izolacija im je različita (`zadaci` je
per-kancelarija, hronologija je per-user).

ŠTA JE ROK — pravilo koje se NE izmišlja ovde

Dva postojeća produkciona čitaoca već primenjuju isti kriterijum:

    routers/dashboard.py:89   predmet_hronologija .eq(user_id) .gte(datum_iso) .lte(datum_iso)
    routers/kalendar.py:76    isto

Red hronologije čiji `datum_iso` pada u traženi (budući) prozor JESTE
predstojeća obaveza. Ovaj modul tu zatečenu semantiku formalizuje, ne menja.

PRAZNO NIJE ISTO ŠTO I NEUSPEH

Cela poenta ovog sloja. Trinaest zatečenih mesta radilo je `except: return []`,
`except: pass` ili je puštalo 500 — pa je advokat na ekranu dobijao „nemate
hitnih rokova" iz upita koji nikada nije uspeo. Zato ovde nijedna putanja ne
vraća praznu listu na grešku: `Rezultat.uspeh` je jedini nosilac te razlike, a
`zahtevaj()` neuspeh pretvara u HTTP grešku.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import time
import weakref
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
from typing import Optional

from fastapi import HTTPException

logger = logging.getLogger("vindex.rokovi")

# Kanonski vlasnik domena. Jedno mesto, da se ime tabele ne prepisuje po kodu.
TABELA = "predmet_hronologija"

# Kolone koje tabela STVARNO ima (mereno nad produkcijom preko PostgREST
# OpenAPI korena, pre migracije 127): akter, created_at, datum, datum_iso,
# dogadjaj, dokument_naziv, id, predmet_id, user_id, vaznost.
# `datum` je TEXT i slobodnog je oblika; `datum_iso` je DATE i jedino je ono
# uporedivo. Zato se filtrira i sortira isključivo po `datum_iso`.
#
# `izvor` dodat u SELECT (Wave 3 V1 beta acceptance, 2026-09-20, P0 nalaz):
# migracija 127 je dodala kolonu i sve pisce popunjava (routers/smart_intake.py,
# routers/case_dna.py -- IZVOR_AI_AUTONOMOUS na svakom AI-samostalnom upisu),
# ali OVAJ citac je pisan pre te migracije i nikad nije azuriran da je stvarno
# selektuje. Posledica: `Rok`/`kao_dict()` nisu mogli da nose provenijenciju
# ni do jednog citaoca, ukljucujuci routers/dashboard.py's "Hitni rokovi" --
# jedini ekran koji advokat svakodnevno gleda. Rezultat: AI-samostalan,
# nikad-ljudski-vidjen rok se tamo prikazivao vizuelno i funkcionalno
# identicno potvrdjenom. Izvrsni gejt (shared/rokovi.py::sme_pokrenuti_obavezu)
# ovo NIKAD nije koristio kao dozvolu (FAZA 6.4.1 je to zabranila) i ostaje
# nepromenjen; ovo je iskljucivo popravka VIDLJIVOSTI istine na ekranu.
_KOLONE = "id, predmet_id, dogadjaj, datum_iso, vaznost, akter, izvor"

# Podrazumevani prozor: koliko unapred „predstojeći rok" uopšte znači.
PROZOR_DANA = 7

# Gornja granica koju baza sme da vrati u jednom pozivu.
_MAX_LIMIT = 200


class Stanje(str, Enum):
    """Ishodi koje pozivalac mora umeti da razlikuje.

    `PRAZNO` postoji odvojeno od `OK` namerno: pozivalac koji ispisuje „nema
    rokova" mora moći da dokaže da je upit izvršen.
    """

    OK = "ok"                       # upit izvršen, ima redova
    PRAZNO = "prazno"               # upit izvršen, nema redova — legitimno prazno
    NEUSPEH = "neuspeh"             # upit NIJE izvršen; ne zna se ima li rokova
    NEDOZVOLJENO = "nedozvoljeno"   # subjekt nije vlasnikov
    NEISPRAVAN_SUBJEKT = "neispravan_subjekt"   # nema user_id / predmet_id
    NEISPRAVAN_PODATAK = "neispravan_podatak"   # red iz baze ne zadovoljava ugovor


# Vrednosti koje `vaznost` sme da ima — CHECK ograničenje u produkciji.
# Mereno na 52 reda: kritičan 17, važan 13, informativan 22.
VAZNOST_DOZVOLJENE = ("kritičan", "važan", "informativan")

_VAZNOST_RANG = {"kritičan": 0, "važan": 1, "informativan": 2}


def normalizuj_vaznost(vrednost: Optional[str]) -> str:
    """Bilo koji rečnik važnosti → vrednost koju CHECK u bazi STVARNO dozvoljava.

    ZAŠTO POSTOJI

    `supabase_setup.sql:415` glasi:

        vaznost TEXT NOT NULL DEFAULT 'informativan'
                CHECK (vaznost IN ('kritičan','važan','informativan'))

    a četiri pisca kanonske tabele upisuju vrednosti van tog skupa:

        routers/intake.py:282            "bitan"
        routers/predmeti_close.py:189    "kljucan"
        routers/rocista.py:398           "bitan"
        routers/ugovor_zastupanja.py:336 "kljucan"

    Svaki od njih pada na 23514 i svaki tu grešku guta u `logger.warning`. To
    je isti kvar koji je BETA-P1-DEADLINE-TRUTH zatvorio u `rokovi_lanac.py`,
    ponovljen na četiri mesta.

    ZAŠTO SE NE UVODI NOVI REČNIK

    Projekat već ima kanonsku skalu — `shared/attention_priority.py`. Ona
    `bitan` i `važan` oboje vodi u HIGH, a `kljucan` i `kritičan` u CRITICAL.
    Značenje pisaca je dakle nedvosmisleno i ovde se ne izmišlja: samo se
    prevodi u vrednosti koje baza prihvata.

    ZAOKRUŽUJE SE NAVIŠE, NIKAD NANIŽE

    MEDIUM ide u `važan`, ne u `informativan`. Baza nema srednju vrednost, a
    tiho snižavanje roka je gore od precenjivanja: precenjen rok advokat vidi i
    odbaci, potcenjen ne vidi.
    """
    from shared.attention_priority import (CRITICAL, HIGH, INFORMATIONAL, LOW,
                                           VAZNOST_TO_CANONICAL, to_canonical)

    if vrednost in VAZNOST_DOZVOLJENE:
        return vrednost                      # već kanonski za bazu

    kanonski = to_canonical(vrednost, VAZNOST_TO_CANONICAL)
    if kanonski == CRITICAL:
        return "kritičan"
    if kanonski in (LOW, INFORMATIONAL):
        return "informativan"
    # HIGH i MEDIUM
    if kanonski != HIGH:
        logger.info("[ROKOVI] vaznost %r → 'važan' (zaokruženo naviše)", vrednost)
    return "važan"


@dataclass(frozen=True)
class Rok:
    """Normalizovan rok. Nosi ISKLJUČIVO ono što u bazi stvarno postoji.

    Namerno NEMA polja `tip`, `status` ni `opis`: `predmet_hronologija` te
    kolone nema. `prekoracen` i `dana_do` nisu podaci iz baze nego izvedene
    vrednosti nad `datum` — računaju se ovde jednom, da ih trinaest pozivalaca
    ne bi računalo na trinaest načina.
    """

    izvor_id: str
    predmet_id: str
    naslov: str
    datum: date
    vaznost: str
    akter: str = ""
    dana_do: int = 0
    prekoracen: bool = False
    izvor: str = ""

    @property
    def kljuc_sortiranja(self) -> tuple:
        """Prvo po datumu, pa po važnosti — kritičan pre informativnog."""
        return (self.datum, _VAZNOST_RANG.get(self.vaznost, 9), self.naslov)

    def kao_dict(self) -> dict:
        return {
            "id":          self.izvor_id,
            "predmet_id":  self.predmet_id,
            "naziv":       self.naslov,
            "datum":       self.datum.isoformat(),
            "vaznost":     self.vaznost,
            "akter":       self.akter,
            "dana_do":     self.dana_do,
            "prekoracen":  self.prekoracen,
            "izvor":       self.izvor,
        }


@dataclass(frozen=True)
class Rezultat:
    """Ishod čitanja. `rokovi` je prazna lista i kad je upit pao — zato se
    prazna lista NIKAD ne sme čitati bez `uspeh`."""

    stanje: Stanje
    rokovi: list = field(default_factory=list)
    razlog: str = ""

    @property
    def uspeh(self) -> bool:
        return self.stanje in (Stanje.OK, Stanje.PRAZNO)

    def kao_dict(self) -> dict:
        return {
            "uspeh":   self.uspeh,
            "stanje":  self.stanje.value,
            "rokovi":  [r.kao_dict() for r in self.rokovi],
            "razlog":  self.razlog,
        }


def _neuspeh(stanje: Stanje, razlog: str) -> Rezultat:
    return Rezultat(stanje=stanje, rokovi=[], razlog=razlog)


def _u_rok(red: dict, danas: date) -> Optional[Rok]:
    """Jedan red baze → `Rok`. Vraća `None` ako red ne zadovoljava ugovor.

    Neispravan red se PRESKAČE, ne popravlja: red bez `datum_iso` ili bez
    `predmet_id` nije rok koji se sme prikazati kao rok.
    """
    sirovi_datum = red.get("datum_iso")
    predmet_id = red.get("predmet_id")
    if not sirovi_datum or not predmet_id:
        return None
    try:
        d = date.fromisoformat(str(sirovi_datum)[:10])
    except (ValueError, TypeError):
        return None

    naslov = (red.get("dogadjaj") or "").strip() or "Rok"
    vaznost = red.get("vaznost") or "informativan"
    if vaznost not in VAZNOST_DOZVOLJENE:
        # Nepoznata vrednost se ne preslikava u „informativan" -- to bi tiho
        # snizilo kritičan rok. Prolazi kakva jeste; rangiranje je degradira
        # na dno, a pozivalac vidi istinu.
        logger.warning("[ROKOVI] nepoznata vaznost %r na redu %s",
                       vaznost, red.get("id"))

    return Rok(
        izvor_id=str(red.get("id") or ""),
        predmet_id=str(predmet_id),
        naslov=naslov[:300],
        datum=d,
        vaznost=vaznost,
        akter=(red.get("akter") or "")[:200],
        dana_do=(d - danas).days,
        prekoracen=d < danas,
        izvor=(red.get("izvor") or "")[:50],
    )


async def _izvrsi(supa, gradi_upit) -> Rezultat:
    """Zajedničko telo: izvrši, normalizuj, nikad ne pretvori grešku u prazno."""
    danas = date.today()
    try:
        odgovor = await asyncio.to_thread(lambda: gradi_upit().execute())
    except Exception as e:
        # Ovde je bila rupa svih trinaest pozivalaca. Greška IZLAZI kao stanje,
        # ne kao prazna lista.
        logger.error("[ROKOVI] upit nije izvršen: %s", e)
        return _neuspeh(Stanje.NEUSPEH, "Rokovi nisu dohvaćeni: %s" % e)

    redovi = getattr(odgovor, "data", None)
    if redovi is None:
        redovi = []
    if not isinstance(redovi, list):
        return _neuspeh(Stanje.NEISPRAVAN_PODATAK,
                        "Neočekivan oblik odgovora baze.")

    rokovi = [r for r in (_u_rok(x, danas) for x in redovi) if r is not None]
    odbaceno = len(redovi) - len(rokovi)
    if odbaceno:
        logger.warning("[ROKOVI] %d red(ova) ne zadovoljava ugovor, preskočeno", odbaceno)

    rokovi.sort(key=lambda r: r.kljuc_sortiranja)
    return Rezultat(stanje=Stanje.OK if rokovi else Stanje.PRAZNO, rokovi=rokovi)


async def rokovi_za_korisnika(
    supa,
    user_id: str,
    *,
    od: Optional[date] = None,
    do: Optional[date] = None,
    limit: int = 100,
) -> Rezultat:
    """Svi rokovi jednog advokata u zadatom prozoru.

    `od` podrazumevano danas, `do` podrazumevano `od + PROZOR_DANA`. Za
    propuštene rokove pozivalac šalje `od` u prošlost.
    """
    if not user_id:
        return _neuspeh(Stanje.NEISPRAVAN_SUBJEKT, "Nedostaje korisnik.")

    _od = od or date.today()
    _do = do if do is not None else _od + timedelta(days=PROZOR_DANA)
    if _do < _od:
        return _neuspeh(Stanje.NEISPRAVAN_SUBJEKT, "Prozor se završava pre početka.")

    _limit = max(1, min(int(limit or 1), _MAX_LIMIT))

    def _upit():
        return (supa.table(TABELA)
                .select(_KOLONE)
                .eq("user_id", user_id)
                .gte("datum_iso", _od.isoformat())
                .lte("datum_iso", _do.isoformat())
                .order("datum_iso")
                .limit(_limit))

    return await _izvrsi(supa, _upit)


async def rokovi_za_predmet(
    supa,
    user_id: str,
    predmet_id: str,
    *,
    od: Optional[date] = None,
    do: Optional[date] = None,
    limit: int = 50,
) -> Rezultat:
    """Rokovi jednog predmeta.

    `user_id` filter se NE izostavlja iako je `predmet_id` uži: backend radi sa
    `service_role` ključem, pa je RLS zaobiđen i ovaj filter je jedina brana
    između kancelarija (isto obrazloženje kao u `shared/ownership.py`).
    """
    if not user_id:
        return _neuspeh(Stanje.NEISPRAVAN_SUBJEKT, "Nedostaje korisnik.")
    if not predmet_id:
        return _neuspeh(Stanje.NEISPRAVAN_SUBJEKT, "Nedostaje predmet.")

    _od = od or date.today()
    _do = do if do is not None else _od + timedelta(days=PROZOR_DANA)
    if _do < _od:
        return _neuspeh(Stanje.NEISPRAVAN_SUBJEKT, "Prozor se završava pre početka.")

    _limit = max(1, min(int(limit or 1), _MAX_LIMIT))

    def _upit():
        return (supa.table(TABELA)
                .select(_KOLONE)
                .eq("user_id", user_id)
                .eq("predmet_id", predmet_id)
                .gte("datum_iso", _od.isoformat())
                .lte("datum_iso", _do.isoformat())
                .order("datum_iso")
                .limit(_limit))

    return await _izvrsi(supa, _upit)


async def rok_po_id(supa, user_id: str, rok_id: str) -> Rezultat:
    """Jedan rok po identifikatoru, ograničen na vlasnika.

    `NEDOZVOLJENO` i „ne postoji" se namerno NE razlikuju prema pozivaocu —
    razlika bi bila proročište za nabrajanje tuđih redova (ista odluka kao
    404-umesto-403 u `shared/ownership.py`).
    """
    if not user_id:
        return _neuspeh(Stanje.NEISPRAVAN_SUBJEKT, "Nedostaje korisnik.")
    if not rok_id:
        return _neuspeh(Stanje.NEISPRAVAN_SUBJEKT, "Nedostaje identifikator roka.")

    def _upit():
        return (supa.table(TABELA)
                .select(_KOLONE)
                .eq("id", rok_id)
                .eq("user_id", user_id)
                .limit(1))

    rez = await _izvrsi(supa, _upit)
    if rez.stanje is Stanje.PRAZNO:
        return _neuspeh(Stanje.NEDOZVOLJENO, "Rok nije pronađen.")
    return rez


def zahtevaj(rez: Rezultat) -> list:
    """Rezultat → lista rokova, ili HTTP greška. Nikad tiho prazno.

    Pozivaoci koji su ranije radili `except: return []` koriste ovo: neuspeh
    prestaje da bude nevidljiv, a legitimno prazno i dalje prolazi.
    """
    if rez.stanje is Stanje.NEUSPEH:
        raise HTTPException(
            status_code=503,
            detail="Rokovi trenutno nisu dostupni. Odsustvo rezultata NE znači "
                   "da rokova nema — pokušajte ponovo.",
        )
    if rez.stanje is Stanje.NEISPRAVAN_PODATAK:
        raise HTTPException(status_code=503, detail="Neispravan odgovor baze za rokove.")
    if rez.stanje is Stanje.NEDOZVOLJENO:
        raise HTTPException(status_code=404, detail="Rok nije pronađen.")
    if rez.stanje is Stanje.NEISPRAVAN_SUBJEKT:
        raise HTTPException(status_code=400, detail=rez.razlog or "Neispravan zahtev.")
    return rez.rokovi

# ═══════════════════════════════════════════════════════════════════════════
# FAZA 6.2 — GRANICA IZMEĐU AI OPAŽANJA I IZVRŠIVE OBAVEZE (INV-2)
#
# FAZA 6.1 je UŽIVO dokazala kvar: Genome je upisao tri roka sa
# `vaznost="kritičan"`, a `_ACTIONABLE_VAZNOST = ["kritičan", "važan"]` — pa su
# sva tri bila podobna za email/SMS podsetnik i notifikaciju BEZ IJEDNE ljudske
# potvrde. Da je `korisnik_email_notif` bio uključen, advokat bi dobio opomenu
# za rok koji nikad nije video ni potvrdio.
#
# `vaznost` je AI PROCENA TEŽINE. Ona NIJE potvrda i NIJE ovlašćenje.
# Zato se ovde ne dira ni jedna postojeća `vaznost` vrednost niti njena
# semantika — uvodi se NEZAVISNA dimenzija: poreklo + potvrda.
#
# Poreklo se ne izmišlja: `akter` je POSTOJEĆE kanonsko polje koje oba AI
# proizvođača već popunjavaju svojim potpisom (izmereno na živoj bazi).
# Ljudski unos i ZPP lanac nose druge vrednosti i ovim se NE menjaju.
# ═══════════════════════════════════════════════════════════════════════════

# ── PROVENIJENCIJA SADRŽAJA (migracija 127) ─────────────────────────────────
# `izvor` odgovara na pitanje KAKO je sadržaj zapisa nastao. To je ČETVRTA,
# nezavisna osa — ne meša se ni sa jednom od ostale tri:
#
#   `akter`   KO je izvršio radnju (stranka u događaju)
#   `izvor`   KAKO je sadržaj nastao                    <- ovde
#   potvrda   DA LI je čovek odobrio izvršivu upotrebu  (audit_immutable)
#   `vaznost` KOLIKO je događaj važan
#
# FAZA 6.2.1 je dokazala šta se dešava kad jedno polje nosi dva značenja:
# `api.py::predmet_upload_auto_analyze` upisuje LLM tekst u `akter`, pa je
# AI rok stizao do kapije kao „Poslodavac DOO Sever" i prolazio kao ljudski.
IZVOR_AI_AUTONOMOUS = "AI_AUTONOMOUS"   # model proizveo sadržaj, čovek ga nije video pre upisa
IZVOR_AI_ASSISTED   = "AI_ASSISTED"     # čovek dao/video vrednost, model je samo strukturirao
IZVOR_HUMAN_DIRECT  = "HUMAN_DIRECT"    # čovek uneo sadržaj rukom
IZVOR_DETERMINISTIC = "DETERMINISTIC"   # statički katalog u kodu, čovek izabrao
IZVOR_SYSTEM        = "SYSTEM"          # posledica lifecycle događaja, nije opažanje
IZVOR_LEGACY        = "LEGACY_UNKNOWN"  # nastalo pre ugovora, poreklo nedokazivo

#: Isti skup koji drži `CHECK` iz migracije 127. Držati usklađeno.
IZVOR_DOZVOLJENI: tuple = (
    IZVOR_AI_AUTONOMOUS, IZVOR_AI_ASSISTED, IZVOR_HUMAN_DIRECT,
    IZVOR_DETERMINISTIC, IZVOR_SYSTEM, IZVOR_LEGACY,
)

# FAZA 6.4.2 — UKLONJENO: `IZVOR_SME_BEZ_POTVRDE` i `IZVOR_TRAZI_POTVRDU`.
#
# FAZA 6.4.1 je dokazala da je taj koncept BIO ista greška koju su faze 6.1–6.3
# razotkrile kod `akter`: polje koje opisuje POREKLO počelo je da odlučuje o
# OVLAŠĆENJU. Izmereno: 4 od 6 klasa (`AI_ASSISTED`, `HUMAN_DIRECT`,
# `DETERMINISTIC`, `SYSTEM`) prolazile su kapiju nepotvrđene.
#
# Provenijencija ostaje — ali isključivo kao podatak za audit, objašnjenje i
# buduću politiku. NIJEDNA njena vrednost više ne proizvodi `ALLOW`.
#
# Namerno NE postoji zamenska lista „bezbednih izvora". Svaka takva lista je
# isti oblik greške; jedini način da je budući developer ne uvede je da je
# pojam ne postoji.

#: Potpisi u `predmet_hronologija.akter` koje upisuju AI proizvođači.
#: `Genome (AI)`   — routers/case_dna.py::_sync_rokovi_to_hronologija
#: `Pipeline (AI)` — services/case_pipeline.py
#: Vrednost se poredi DOSLOVNO: nepoznat akter NIJE AI (fail-open za ljudski
#: unos je ispravan — ljudski rok nikad nije bio gejtovan i ne postaje sada).
AI_AKTERI: tuple = ("Genome (AI)", "Pipeline (AI)")


def je_ai_poreklo(akter: Optional[str]) -> bool:
    """ZASTARELO ZA BEZBEDNOST — ne koristiti kao provenijenciju.

    Zadržano samo za prikaz i za regresione testove koji dokumentuju zašto je
    `akter` bio pogrešan izbor (FAZA 6.2.1). Kanonsko poreklo je `izvor`.

    Da li je ovaj red hronologije proizveo AI, a ne čovek?

    Namerno DOSLOVNO poređenje, bez `startswith`/`in`: labav test bi svrstao
    ljudski unos „Pipeline (AI) je pogrešio" u AI poreklo i tiho ugasio
    korisnikov sopstveni rok."""
    return (akter or "") in AI_AKTERI


# ═══════════════════════════════════════════════════════════════════════════
# FAZA 6.5 — JEDNA POLITIKA, VISE POTROSACA
#
# Do 6.4.2 je postojala samo odluka „sme li ovo da POKRENE akciju". FAZA 6.4.3
# je izmerila da to nije dovoljno: 36 od 43 modula koji dodiruju rokove
# OTKRIVAJU podatak umesto da izvrsavaju akciju, a klijentski portal je
# nepotvrdjen AI rok pokazivao trecem licu.
#
# Zato postoji JEDNA funkcija sa cetiri vrste potrosaca. Svaki kanal pita istu
# stvar i dobija odgovor po istom pravilu — nema `email politike`, `portal
# politike` i `izvoz politike` koje se vremenom raziđu.
# ═══════════════════════════════════════════════════════════════════════════

#: Ko trazi pristup roku.
POTROSAC_INTERNI = "INTERNAL"        # ovlascen advokat u svojoj kancelariji
POTROSAC_KLIJENT = "CLIENT"          # trece lice (klijentski portal)
POTROSAC_IZVOZ_SPOLJA = "EXPORT_EXTERNAL"   # sadrzaj napusta advokatov prostor
POTROSAC_AKCIJA = "ACTION"           # email/SMS/Viber/WhatsApp/kalendar

POTROSACI: tuple = (POTROSAC_INTERNI, POTROSAC_KLIJENT,
                    POTROSAC_IZVOZ_SPOLJA, POTROSAC_AKCIJA)


def sme_pristupiti(red: dict, odluke_mapa: Optional[dict] = None,
                   *, potrosac: str = POTROSAC_AKCIJA) -> bool:
    """Kanonska odluka: sme li OVAJ potrosac da dobije OVAJ rok?

    Ulaz je stanje odluke nad tacnim `red["id"]`. U opt-in S07 opsegu
    spoljni potrosac dodatno proverava aktuelnu vezu odluke i izvora.
    Poreklo, akter i vaznost nikada sami ne daju ovlascenje.

    Politika po potrosacu:

        stanje          INTERNAL   CLIENT   EXPORT_EXTERNAL   ACTION
        UNCONFIRMED     vidi       NE       NE                NE
        CONFIRMED       vidi       vidi     vidi              sme
        REJECTED        vidi       NE       NE                NE

    `INTERNAL` namerno vidi sve: advokat mora videti kandidata da bi ga uopste
    mogao potvrditi ili odbiti, a odbijen rok mora ostati u istoriji.
    ODBIJEN NIJE OBRISAN.

    Nepoznat potrosac je fail-closed — bolje da nova povrsina ne vidi nista
    nego da tiho dobije sve.
    """
    from shared.rok_potvrda import (
        STANJE_ODBIJEN, STANJE_POTVRDJEN, stanje_roka,
    )
    rid = red.get("id")
    if not rid:
        # Bez identiteta se red ne moze dovesti u vezu ni sa jednom odlukom.
        return potrosac == POTROSAC_INTERNI
    stanje = stanje_roka(rid, odluke_mapa)
    if potrosac == POTROSAC_INTERNI:
        return True
    if potrosac in (POTROSAC_KLIJENT, POTROSAC_IZVOZ_SPOLJA, POTROSAC_AKCIJA):
        if stanje != STANJE_POTVRDJEN:return False
        from shared.rok_source_approval import execution_current
        return execution_current(red)
    return False        # nepoznat potrosac -> nista


def filtriraj_za(redovi: Optional[list], odluke_mapa: Optional[dict] = None,
                 *, potrosac: str = POTROSAC_AKCIJA) -> list:
    """Primena `sme_pristupiti` na listu."""
    return [r for r in (redovi or [])
            if sme_pristupiti(r, odluke_mapa, potrosac=potrosac)]


def sme_pokrenuti_obavezu(red: dict, potvrdjeni_ids: Optional[set] = None) -> bool:
    """JEDINA odluka o tome sme li se rok pretvoriti u izvršivu posledicu
    (email, SMS, Viber, WhatsApp, notifikacija, kalendar).

    Ulaz je ISKLJUČIVO stanje ovlašćenja. Ni `izvor`, ni `akter`, ni `vaznost`
    ne učestvuju — i to nije previd nego cela poenta:

        `akter`   KO je izvršio radnju        -> nikad nije bio ovlašćenje
        `izvor`   KAKO je sadržaj nastao      -> opis porekla, ne dozvola
        `vaznost` KOLIKO je važno             -> prioritet, ne dozvola
        potvrda   DA LI je čovek odobrio      -> JEDINO ovlašćenje

    FAZA 6.2 je gejtovala po `akter` i to je palo (6.2.1: model je upisivao ime
    stranke u to polje). FAZA 6.4 je gejtovala po `izvor` i to je palo (6.4.1:
    4/6 klasa je prolazilo nepotvrđeno). Zajednički uzrok oba pada je isti —
    atribut koji OPISUJE zapis dobio je moć da ga ODOBRI.

    Zato ovde nema nijedne grane po sadržaju reda. Nepotvrđeno je zabranjeno,
    bez izuzetka i bez obzira na to ko ga je napisao i koliko je hitno.

    POSLEDICA KOJU TREBA ZNATI: dok ne postoji površina kojom advokat potvrđuje
    rok, ova funkcija vraća `False` za svaki rok. To je namerno stanje —
    fail-closed — a ne kvar.
    """
    # FAZA 6.5: jedan vlasnik odluke. Ova funkcija je ACTION slucaj opste
    # politike `sme_pristupiti` — zadrzana je zato sto 7 izlaznih kanala vec
    # prosledjuje SKUP potvrdjenih id-eva, a ne mapu odluka. Prevod je ovde,
    # na jednom mestu, umesto u sedam poziva.
    from shared.rok_potvrda import STANJE_POTVRDJEN
    mapa = {str(x): STANJE_POTVRDJEN for x in (potvrdjeni_ids or set())}
    return sme_pristupiti(red, mapa, potrosac=POTROSAC_AKCIJA)


def filtriraj_izvrsive(redovi: Optional[list], potvrdjeni_ids: Optional[set] = None) -> list:
    """Primena `sme_pokrenuti_obavezu` na listu redova hronologije."""
    return [r for r in (redovi or []) if sme_pokrenuti_obavezu(r, potvrdjeni_ids)]


# ── QA-01 B4 — legacy brojači „hitnih rokova“ ──────────────────────────────
# `/api/predmeti/dashboard`, `/api/predmeti/{id}/workspace` i `/api/portfolio`
# brojali su kao hitan SVAKI red sa `vaznost=="kritičan"`. Genome je tu vrednost
# upisivao u kodu za svaki AI predlog, pa je nepotvrđen predlog izgledao kao
# potvrđen kritičan rok. Pravilo ispod je SAMO PRIKAZ — ništa ne ovlašćuje i ne
# dira `sme_pokrenuti_obavezu`.
#
# `izvor`/`akter` ovde samo ODUZIMAJU: AI predlog mora imati ljudsku potvrdu iz
# lanca odluka da bi bio hitan. Ljudski unos (ročište, rok koji je advokat sam
# uneo) ostaje kakav je bio — da se postojeća obaveza ne bi sakrila.

#: Izvori za koje je `vaznost` procena modela, ne advokata.
IZVORI_AI_PREDLOGA: tuple = (IZVOR_AI_AUTONOMOUS, IZVOR_AI_ASSISTED)


def je_ai_predlog(red: Optional[dict]) -> bool:
    """Red čiju važnost je procenio model. `akter` pokriva redove pre migracije 127."""
    return bool(red) and ((red.get("izvor") or "") in IZVORI_AI_PREDLOGA
                          or je_ai_poreklo(red.get("akter")))


def je_hitan_za_prikaz(red: Optional[dict], odluke_mapa: Optional[dict] = None,
                       *, odluke_dostupne: bool = True) -> bool:
    """Sme li legacy prikaz da broji ovaj red kao HITAN rok?

    - samo `vaznost=="kritičan"` (nepromenjen kriterijum);
    - odbijen rok nikad (odluka iz lanca);
    - AI predlog samo kad je čovek potvrdio. Ako lanac odluka nije pročitan,
      AI predlog se NE broji (stanje se ne zna), a pozivalac to mora reći.
    """
    if not red or red.get("vaznost") != "kritičan":
        return False
    from shared.rok_potvrda import STANJE_ODBIJEN, STANJE_POTVRDJEN, stanje_roka
    rid = red.get("id")
    stanje = stanje_roka(rid, odluke_mapa) if (rid and odluke_dostupne) else None
    if stanje == STANJE_ODBIJEN:
        return False
    if je_ai_predlog(red):
        return stanje == STANJE_POTVRDJEN
    return True


def odluke_za_hitne(redovi: Optional[list]) -> tuple:
    """Jedno čitanje lanca odluka za kritične redove legacy prikaza.

    Vraća `(odluke_mapa, odluke_dostupne)`. Čita se STROGO: pad nije „niko nije
    odlučio“, nego `odluke_dostupne=False`.
    """
    ids = [str(r["id"]) for r in (redovi or [])
           if r.get("id") and r.get("vaznost") == "kritičan"]
    if not ids:
        return {}, True
    from shared.rok_potvrda import odluke
    try:
        return odluke(ids, True), True
    except Exception as exc:
        logger.error("[ROKOVI] lanac odluka za hitne rokove nije pročitan: %s", exc)
        return {}, False


# ════════════════════════════════════════════════════════════════════════════
# Z016.2 — MINIMALNI UGOVOR ROKA: VRSTA i STANJE (migracija 129)
# ════════════════════════════════════════════════════════════════════════════
#
# Tri signala, tri odvojene uloge. Nijedan ne sme preuzeti tuđu — to je greška
# koju su FAZE 6.1–6.4.1 već platile dvaput (`akter`, pa `izvor`):
#
#     izvor    KAKO je red nastao       provenijencija (migracija 127)
#     vrsta    ŠTA red jeste            migracija 129
#     stanje   GDE je u životnom ciklusu migracija 129
#
# `vrsta` je jedini dozvoljen odgovor na pitanje „je li ovo rok". Pogađanje po
# tekstu (`_klasifikuj_dogadjaj` sa catch-all granom) i po `akter` je zabranjeno
# i pokriveno testom.

VRSTA_ROK      = "rok"        # obaveza sa rokom
VRSTA_ROCISTE  = "rociste"    # zakazano ročište
VRSTA_ZADATAK  = "zadatak"    # zadatak kancelarije
VRSTA_DOGADJAJ = "dogadjaj"   # istorijska činjenica predmeta — NIJE obaveza

#: Isti skup koji drži CHECK iz migracije 129. Držati usklađeno.
VRSTE_DOZVOLJENE: tuple = (VRSTA_ROK, VRSTA_ROCISTE, VRSTA_ZADATAK, VRSTA_DOGADJAJ)

STANJE_KANDIDAT  = "kandidat"    # predložen, čovek se nije izjasnio
STANJE_POTVRDJEN = "potvrdjen"   # čovek potvrdio
STANJE_ODBIJEN   = "odbijen"     # čovek odbio; NIJE obrisan
STANJE_IZVRSEN   = "izvrsen"     # obaveza izvršena
STANJE_OTKAZAN   = "otkazan"     # obaveza otkazana

STANJA_DOZVOLJENA: tuple = (STANJE_KANDIDAT, STANJE_POTVRDJEN, STANJE_ODBIJEN,
                            STANJE_IZVRSEN, STANJE_OTKAZAN)

#: Stanja koja su razrešena — rok koji je u njima NE traži više pažnju i ne
#: sme se pojaviti na aktivnom ekranu Danas.
STANJA_RAZRESENA: frozenset = frozenset({STANJE_ODBIJEN, STANJE_IZVRSEN, STANJE_OTKAZAN})

#: Prevod stanja odluke (audit trag) u domensko stanje. Postoji zato što su
#: legacy redovi bez `stanje` i dalje čitljivi kroz model potvrde.
_ODLUKA_U_STANJE = {
    "CONFIRMED": STANJE_POTVRDJEN,
    "REJECTED": STANJE_ODBIJEN,
    "UNCONFIRMED": STANJE_KANDIDAT,
}


def je_rok(red: Optional[dict]) -> bool:
    """Je li ovaj red rok — po IZJAVI, ne po pogađanju.

    `NULL` vrsta znači „nije izjavljeno" i vraća `False`: fail-closed. Zatečeni
    red se ne proglašava rokom retroaktivno.
    """
    return bool(red) and (red.get("vrsta") or "").strip().lower() == VRSTA_ROK


#: Stanja koja audit lanac NE MOZE da izrazi — za njih nema ni akcije ni
#: znacenja u `audit_immutable`. Samo ona imaju prednost nad odlukom.
STANJA_SAMO_KOLONA: frozenset = frozenset({STANJE_IZVRSEN, STANJE_OTKAZAN})


def stanje_zapisa(red: Optional[dict], odluke_mapa: Optional[dict] = None) -> Optional[str]:
    """Domensko stanje reda.

    PODELA ODGOVORNOSTI, i ona nije proizvoljna:

      `izvrsen` / `otkazan`   -> kolona `stanje` (migracija 129). Audit lanac ih
                                 ne moze izraziti; za njih tamo nema akcije.
      `potvrdjen` / `odbijen` -> audit lanac, gde ih je FAZA 6.5 namerno
                                 smestila. Ruta odluke SME SAMO DA CITA
                                 hronologiju — to je strukturno zakljucano
                                 (`test_ruta_odluke_ne_menja_rok`), pa potvrda
                                 ovde ne sme postati upis u red.

    Kolona se cita i za ostala stanja, ali TEK ako odluke nema — tako pisac koji
    upise `kandidat` ne moze pregaziti kasniju potvrdu.
    """
    if not red:
        return None
    s = (red.get("stanje") or "").strip().lower()
    if s in STANJA_SAMO_KOLONA:
        return s
    rid = red.get("id")
    if rid:
        from shared.rok_potvrda import stanje_roka
        iz_odluke = _ODLUKA_U_STANJE.get(stanje_roka(rid, odluke_mapa))
        if iz_odluke and iz_odluke != STANJE_KANDIDAT:
            return iz_odluke
    if s in STANJA_DOZVOLJENA:
        return s
    return STANJE_KANDIDAT if rid else None


def je_razresen(red: Optional[dict], odluke_mapa: Optional[dict] = None) -> bool:
    """Razrešen rok ne ulazi u aktivni Danas — ni odbijen, ni izvršen, ni otkazan."""
    return stanje_zapisa(red, odluke_mapa) in STANJA_RAZRESENA


# ── Upisna strana ───────────────────────────────────────────────────────────
#
# Pisci ne smeju pasti ako migracija 129 još nije pokrenuta: `INSERT` sa
# nepostojećom kolonom vraća 42703 i oborio bi stvaranje roka u produkciji.
# Zato se sposobnost šeme proverava jednom po procesu i kešira.

_KOLONE_129: Optional[bool] = None
# NS2-A2 pregled 2 (N1): posle neodredjene sonde nova sonda tek posle pauze — sonda je sinhron poziv iz async
# rukovaoca, pa bi za vreme ispada baze SVAKI zahtev ponovo blokirao radnika (do 2x istek klijenta).
_PAUZA_NEODREDJENE_SONDE_S = 30.0
_NEODREDJENA_SONDA_DO = 0.0


def _nedostaje_kolona_129(exc: Exception) -> bool:
    """Samo IZRICIT odgovor baze da kolona ne postoji (Postgres 42703 / PostgREST PGRST204) dokazuje da 129 nije
    primenjena. Istek upita, pad veze ili 5xx NISU dokaz — isto pravilo kao `routers/smart_intake._nedostaje_kolona`."""
    m = str(exc)
    return "42703" in m or "PGRST204" in m or ("does not exist" in m.lower() and ("vrsta" in m or "stanje" in m))


AKTER_GENOME = "Genome (AI)"


def treba_proveriti_genome_izvor(red: dict) -> bool:
    """Predlog Genome-a sa nazivom izvora, bez dostupne veze sa dokumentom."""
    return red.get("akter") == AKTER_GENOME and bool(red.get("dokument_naziv")) and not red.get("dokument_id")


def izvor_povucen(red: dict, nazivi_dokumenata_predmeta) -> bool:
    """MIR001 TASK-07 — signal povučenog izvora za imenovan predlog Genome-a.

    Genome čuva naziv iz razrešenog dokumenta. Brisanje postavlja FK na NULL.
    Signal postoji kada nedostaju veza i istoimeni dokument u predmetu.
    Ime samo ne dokazuje identitet ili verziju. Pravilo je ograničeno na Genome.
    Smart Intake može čuvati dokument_id kada je izvor jednoznačno razrešen.
    """
    return treba_proveriti_genome_izvor(red) and red["dokument_naziv"] not in nazivi_dokumenata_predmeta


# ── BA-01: identitet kandidata (DEADLINE_IDENTITY_CONTRACT) ──────────────────
#
# Dva pisca predlažu rok iz istog dokumenta: Smart Intake (deterministički, red bez `dokument_id`, sa imenom fajla) i
# Genome (model, `dokument_id` iz DOK-NN). Identitet NIJE tekst modela (preformulacija je pravila nov red na svako
# osvežavanje) ni sam datum (dve obaveze istog dana). Klasa = isti izvorni dokument + isti datum; koliko kandidata
# klasa sme da ima određuje dokaz iz teksta dokumenta (broj različitih dokaznih fraza). Postojeći red se nikad ne
# menja ni briše — odluka advokata ostaje na svom `id`.

_ZAKLJUCAVANJA_KANDIDATA: "weakref.WeakValueDictionary[str, asyncio.Lock]" = weakref.WeakValueDictionary()


def zakljucavanje_kandidata(predmet_id: str) -> asyncio.Lock:
    """Jedno zaključavanje po predmetu za OBA pisca (čitanje klase → upis). Važi unutar procesa; produkcija radi sa
    jednim procesom (`/health` `workers: 1`). Između procesa nema baze-garancije bez UNIQUE indeksa (migracija)."""
    z = _ZAKLJUCAVANJA_KANDIDATA.get(predmet_id)
    if z is None:
        z = asyncio.Lock()
        _ZAKLJUCAVANJA_KANDIDATA[predmet_id] = z
    return z


def je_kandidat_klase(red: dict, datum_iso: str) -> bool:
    """Red koji se broji u klasu roka: datum se poklapa, a vrsta je rok ili nije izjavljena (zatečeni redovi)."""
    return (red.get("datum_iso") or "")[:10] == datum_iso and (red.get("vrsta") or VRSTA_ROK) == VRSTA_ROK


def pripada_dokumentu(red: dict, dokument_id: str, naziv_fajla: Optional[str], ime_jednoznacno: bool) -> bool:
    """`dokument_id` je dokaz. Bez njega (Smart Intake red) samo ime fajla — i to samo kad je u predmetu jednoznačno."""
    if red.get("dokument_id"):
        return str(red["dokument_id"]) == str(dokument_id)
    return bool(naziv_fajla) and ime_jednoznacno and red.get("dokument_naziv") == naziv_fajla


# ── BA05: identitet obaveze (OBLIGATION_IDENTITY_CONTRACT, migracija 144) ──────────────────────────────────────────
#
# Brojanje redova klase nije identitet: red ne zna KOJU obavezu predstavlja, pa je postojeći red „pokrivao“ drugu
# obavezu istog datuma (B2), a dve parafraze iste obaveze su „punile“ klasu (B1); ime fajla nije dokument (A).
# Ključ = sadržaj izvornog dokumenta (heš teksta, isti kao `predmet_dokumenti.content_sha256`) + datum + dokazna
# fraza iz TEKSTA dokumenta. Tekst modela i naslov reda nikad nisu deo ključa. Baza ga čini jedinstvenim po predmetu
# (delimičan UNIQUE indeks iz 144) — važi i između procesa; NULL = zatečen red ili identitet nepoznat.

KLJUC_VERZIJA = "BA05v2"     # v2: fraza = ceo red oko datuma (subjekat pre i posle datuma), ne od „rok za“


def kljuc_obaveze(izvor_dokumenta: str, datum_iso: str, fraza: str) -> str:
    """`fraza` je prazna kad tekst dokumenta taj datum ne navodi kao rok (tvrdnja modela ili ispravka advokata)."""
    return hashlib.sha256(f"{KLJUC_VERZIJA}|{izvor_dokumenta}|{datum_iso}|{fraza}".encode("utf-8")).hexdigest()


def obaveze_po_datumu(tekst: Optional[str]) -> dict:
    """`{datum_iso: [(fraza, citat), ...]}` — svaka dokazana obaveza teksta jednom, redom teksta. `citat` je red
    izvornog teksta u kom je obaveza (prikaz kada model ne može da se veže za tačno jednu obavezu)."""
    from shared.intake_extract import dokazani_rokovi
    t = tekst or ""
    out: dict = {}
    for o in dokazani_rokovi(t):
        if not o.get("konkretan_datum"):
            continue
        dd, mm, gg = o["konkretan_datum"].split(".")[:3]
        lista = out.setdefault(f"{gg}-{mm}-{dd}", [])
        if any(f == o["fraza"] for f, _ in lista):
            continue
        p = o["pozicija"]
        kraj = t.find("\n", p)
        lista.append((o["fraza"], " ".join(t[t.rfind("\n", 0, p) + 1:len(t) if kraj < 0 else kraj].split())[:160]))
    return out


def pokriva_zateceni(postojeci, datum_iso: str, dokument_id, naziv_fajla: Optional[str], ime_jednoznacno: bool) -> bool:
    """Zatečen red (bez ključa) istog dokumenta i datuma pokriva obavezu SAMO kad tekst tog datuma dokazuje najviše
    jednu obavezu (pozivalac to proverava) — tada je jasno koju predstavlja. Red se ne menja; odluka ostaje na njemu."""
    return any(not x.get("obaveza_kljuc") and je_kandidat_klase(x, datum_iso)
               and pripada_dokumentu(x, dokument_id, naziv_fajla, ime_jednoznacno) for x in (postojeci or []))


def nedostaje_kljuc_obaveze(exc: Exception) -> bool:
    """Samo izričit odgovor baze (42703 / PGRST204) da kolona iz 144 ne postoji."""
    m = str(exc)
    return ("42703" in m or "PGRST204" in m or "does not exist" in m.lower()) and "obaveza_kljuc" in m


def je_sukob_kljuca(exc: Exception) -> bool:
    """23505 NAD indeksom ključa obaveze (`uq_hronologija_obaveza_kljuc`): isti ključ je u međuvremenu upisao drugi
    pisac/proces — obaveza postoji, ne ponavlja se. Kršenje bilo kog drugog jedinstvenog ograničenja nije ovaj slučaj."""
    m = str(exc)
    return ("23505" in m or "duplicate key" in m.lower()) and "obaveza_kljuc" in m


# ── BA05: rokovi iz izvora (produkcioni defekt P7714/2026) ──────────────────────────────────────────────────────────
#
# Smart Intake OCR rok namerno ne upisuje (pouzdanost ispod praga), a Genome sync obilazi samo (dokument, datum) koje
# model navede — kad ga model izostavi, obaveza dokazana u tekstu nije nigde postajala kandidat. Usklađivanje radi
# NEZAVISNO od modela, nad prihvaćenim dokumentima (stvarni `predmet_dokumenti.id`, nikad ime fajla): svaka obaveza
# koju parser (`obaveze_po_datumu`) prepozna u tekstu postaje NEPOTVRĐEN kandidat sa ključem iz 144. Prepoznavanje u
# tekstu nije pravna provera — kandidat nikad nije izvršiv bez potvrde advokata; OCR čitanje stoji u nazivu. Datum koji
# je advokat u pregledu ispravio (`extracted_entities.corrected_value`) se ne vraća kao kandidat. Pad čitanja ili
# upisa se podiže (posledica ostaje nezavršena i ponavlja se), nikad „nula kandidata“.

def _iso_iz_vrednosti(v) -> Optional[str]:
    """`dd.mm.gggg` (kako ga čuva ekstrakcija) ili ISO `gggg-mm-dd`; sve ostalo → None."""
    t = str(v or "").strip().rstrip(".")
    try:
        if len(t) >= 10 and t[4] == "-":
            return date.fromisoformat(t[:10]).isoformat()
        dd, mm, gg = t.split(".")[:3]
        return date(int(gg), int(mm), int(dd)).isoformat()
    except (ValueError, TypeError, IndexError):
        return None


async def _citaj_u_delovima(upit, vrednosti, n: int = 100) -> list:
    """`in_` lista u delovima od `n`: stotine UUID-a u jednom URL-u bi gateway odbio, a odgovor preko podrazumevanog
    limita (1000 redova) bi bio tiho skraćen. `upit(deo)` vraća neizvršen upit."""
    redovi: list = []
    vrednosti = list(vrednosti)
    for i in range(0, len(vrednosti), n):
        r = await asyncio.to_thread(lambda d=vrednosti[i:i + n]: upit(d).execute())
        redovi.extend(r.data or [])
    return redovi


def naslov_roka_iz_izvora(citat: str, ocr: Optional[bool]) -> str:
    oznaka = "" if ocr is False else (" (OCR, proveriti)" if ocr else " (čitanje nepoznato, proveriti)")
    return f"Rok iz dokumenta{oznaka}: {citat}"[:200]


async def uskladi_rokove_iz_izvora(supa, predmet_id: str, uid: str, *, dokument_ids=(), intake_job_ids=()) -> dict:
    """Ishod po obavezi: `kreirano` / `postoji` (ključ ili zatečen red istog dokumenta) / `ispravljeno` (advokat je
    ispravio taj datum) i po dokumentu: `bez_signala` (tekst ne navodi nijedan rok) / `bez_teksta` /
    `obrisano` (traženi dokument je obrisan iz predmeta, ili je predmet obrisan) / `nije_pronadjeno` (traženi
    dokument nije u ovom predmetu ovog korisnika, a dokaza brisanja nema — pozivalac to ne sme da prijavi kao uspeh)."""
    ishod: dict = {"kreirano": [], "postoji": [], "ispravljeno": [], "bez_signala": [], "bez_teksta": [],
                   "obrisano": [], "nije_pronadjeno": []}
    ids = sorted({str(x) for x in dokument_ids if x})
    poslovi = sorted({str(x) for x in intake_job_ids if x})
    if not ids and not poslovi:
        ishod["bez_identiteta_dokumenta"] = True
        return ishod
    kol = "id,naziv_fajla,content_sha256,tekst_sadrzaj,source_intake_job_id,source_intake_job_segment_id"
    dokumenti: dict = {}
    for polje, vrednosti, n in (("id", ids, 100), ("source_intake_job_id", poslovi, 20)):
        for d in await _citaj_u_delovima(lambda v, p=polje: supa.table("predmet_dokumenti").select(kol)
                                         .eq("predmet_id", predmet_id).eq("user_id", uid).in_(p, v), vrednosti, n):
            dokumenti[d["id"]] = d
    nepronadjeni = [x for x in ids if x not in dokumenti]
    if nepronadjeni:
        # Događaj nosi id dokumenta tek POSLE potvrđenog upisa, pa je nestanak dokaziv samo brisanjem: brisanje
        # dokumenta u istoj transakciji upisuje SourceInvalidated sa determinističkim id-jem (migracije 130/137), a
        # brisanje predmeta ga prvo označava (`brisanje_zapoceto`, 114) ili ga više nema. Dokaz brisanja dokumenta se
        # traži u granicama ovog korisnika i predmeta; predmet DRUGOG vlasnika nije dokaz ničega. Bez dokaza
        # (privremeno nevidljiv, tuđi ili pogrešan id) dokument ostaje `nije_pronadjeno`.
        from services.event_bus import _source_invalidation_event_id
        dokaz_brisanja = {_source_invalidation_event_id("dokument", x): x for x in nepronadjeni}
        dokazi = await _citaj_u_delovima(lambda v: supa.table("events").select("id").eq("event_type", "SourceInvalidated")
                                         .eq("user_id", uid).eq("predmet_id", predmet_id).in_("id", v),
                                         sorted(dokaz_brisanja))
        obrisani = {dokaz_brisanja[x["id"]] for x in dokazi if x.get("id") in dokaz_brisanja}
        if len(obrisani) < len(nepronadjeni):
            r = await asyncio.to_thread(lambda: supa.table("predmeti").select("id,brisanje_zapoceto")
                                        .eq("id", predmet_id).eq("user_id", uid).execute())
            if r.data:
                predmet_obrisan = bool(r.data[0].get("brisanje_zapoceto"))
            else:                                       # samo postojanje (id), bez ijednog podatka tuđeg predmeta
                r = await asyncio.to_thread(lambda: supa.table("predmeti").select("id").eq("id", predmet_id).execute())
                predmet_obrisan = not r.data
            if predmet_obrisan:
                obrisani = set(nepronadjeni)
        ishod["obrisano"] = [x for x in nepronadjeni if x in obrisani]
        ishod["nije_pronadjeno"] = [x for x in nepronadjeni if x not in obrisani]
    # Zatečen red bez ključa (pre 144) i bez `dokument_id` pokriva obavezu samo po pravilu Smart Intake-a: ime fajla je
    # u predmetu jednoznačno tek kad svi dokumenti tog imena imaju isti sadržaj.
    r = await asyncio.to_thread(lambda: supa.table("predmet_dokumenti").select("id,naziv_fajla,content_sha256")
                                .eq("predmet_id", predmet_id).execute())
    sadrzaj_po_imenu: dict = {}
    for x in (r.data or []):
        sadrzaj_po_imenu.setdefault(x.get("naziv_fajla"), set()).add(x.get("content_sha256"))

    # OCR i ispravke advokata po PRIJEMU tog dokumenta (segment → prijem; posao bez segmenata ima jedan prijem).
    # Dokument bez jednoznačnog prijema: čitanje nepoznato, ispravka se ne pripisuje (nikad drugi dokument posla).
    prijem_dok: dict = {}
    ocr_prijema: dict = {}
    ispravljeno_prijema: dict = {}
    poslovi_dok = sorted({d["source_intake_job_id"] for d in dokumenti.values() if d.get("source_intake_job_id")})
    if poslovi_dok:
        prijemi_posla: dict = {}
        for x in await _citaj_u_delovima(lambda v: supa.table("intake_documents").select("id,intake_job_id,ocr_used")
                                         .in_("intake_job_id", v), poslovi_dok, 20):
            prijemi_posla.setdefault(x["intake_job_id"], []).append(x["id"])
            ocr_prijema[x["id"]] = bool(x.get("ocr_used"))
        segmenti = sorted({d["source_intake_job_segment_id"] for d in dokumenti.values()
                           if d.get("source_intake_job_segment_id")})
        prijem_segmenta = {x["id"]: x.get("document_id") for x in await _citaj_u_delovima(
            lambda v: supa.table("intake_job_segments").select("id,document_id").in_("id", v), segmenti)}
        for did, d in dokumenti.items():
            if d.get("source_intake_job_segment_id"):
                prijem_dok[did] = prijem_segmenta.get(d["source_intake_job_segment_id"])
            elif len(prijemi_posla.get(d.get("source_intake_job_id"), [])) == 1:
                prijem_dok[did] = prijemi_posla[d["source_intake_job_id"]][0]
        prijemi = sorted({p for p in prijem_dok.values() if p})
        if prijemi:
            for e in await _citaj_u_delovima(lambda v: supa.table("extracted_entities")
                                             .select("document_id,entity_type,value,corrected_value")
                                             .eq("entity_type", "deadline").in_("document_id", v), prijemi, 20):
                if e.get("entity_type") != "deadline" or e.get("corrected_value") in (None, ""):
                    continue
                stari, novi = _iso_iz_vrednosti(e.get("value")), _iso_iz_vrednosti(e.get("corrected_value"))
                if stari and stari != novi:
                    ispravljeno_prijema.setdefault(e["document_id"], set()).add(stari)

    async with zakljucavanje_kandidata(predmet_id):
        _kolone = "id,dogadjaj,datum_iso,dokument_id,dokument_naziv,akter,vrsta"
        bez_kljuca = False
        try:
            r = await asyncio.to_thread(lambda: supa.table("predmet_hronologija").select(_kolone + ",obaveza_kljuc")
                                        .eq("predmet_id", predmet_id).execute())
        except Exception as exc:
            if not nedostaje_kljuc_obaveze(exc):
                raise
            logger.error("[ROKOVI] migracija 144 nije primenjena — rokovi iz izvora bez identiteta obaveze: %s", exc)
            bez_kljuca = True
            r = await asyncio.to_thread(lambda: supa.table("predmet_hronologija").select(_kolone)
                                        .eq("predmet_id", predmet_id).execute())
        postojeci = list(r.data or [])
        kljucevi = {x["obaveza_kljuc"] for x in postojeci if x.get("obaveza_kljuc")}

        for did, d in sorted(dokumenti.items()):
            tekst = d.get("tekst_sadrzaj") or ""
            if not tekst.strip():
                ishod["bez_teksta"].append(did)
                continue
            po_datumu = obaveze_po_datumu(tekst)
            if not po_datumu:
                ishod["bez_signala"].append(did)
                continue
            izvor = d.get("content_sha256") or f"dokument:{did}"
            prijem = prijem_dok.get(did)
            ocr = ocr_prijema.get(prijem) if prijem in ocr_prijema else None
            for datum, fraze in po_datumu.items():
                # Advokat je ispravio pročitan datum — ali samo kad tekst tog datuma navodi JEDNU obavezu, jasno je na
                # koju se ispravka odnosi; inače se obaveze upisuju (moguć duplikat, nikad gubitak druge obaveze).
                if len(fraze) == 1 and datum in ispravljeno_prijema.get(prijem, ()):
                    ishod["ispravljeno"].append((did, datum))
                    continue
                ime = d.get("naziv_fajla")
                ime_jednoznacno = bool(d.get("content_sha256")) and sadrzaj_po_imenu.get(ime) == {d.get("content_sha256")}
                if len(fraze) <= 1 and pokriva_zateceni(postojeci, datum, did, ime, ime_jednoznacno):
                    ishod["postoji"].append((did, datum))
                    continue
                for fraza, citat in fraze:
                    kl = kljuc_obaveze(izvor, datum, fraza)
                    naslov = naslov_roka_iz_izvora(citat, ocr)
                    if bez_kljuca:      # 144 nije primenjena: isti naslov iz izvora i isti datum (mogući duplikat, ne gubitak)
                        vec = (naslov, datum) in {(x.get("dogadjaj"), (x.get("datum_iso") or "")[:10]) for x in postojeci}
                    else:
                        vec = kl in kljucevi
                    if vec:
                        ishod["postoji"].append(kl if not bez_kljuca else (did, datum))
                        continue
                    red = {
                        "predmet_id": predmet_id, "user_id": uid, "dogadjaj": naslov, "datum": datum, "datum_iso": datum,
                        # isti potpis i poreklo kao Smart Intake rok: mašinski pročitano iz dokumenta, čovek nije video
                        "vaznost": "važan", "akter": "Smart Intake", "izvor": IZVOR_AI_AUTONOMOUS,
                        "dokument_id": did, "dokument_naziv": d.get("naziv_fajla") or None,
                        **oznake(vrsta=VRSTA_ROK, supa=supa),
                        **({} if bez_kljuca else {"obaveza_kljuc": kl}),
                    }
                    try:
                        res = await asyncio.to_thread(lambda red=red: supa.table("predmet_hronologija").insert(red).execute())
                    except Exception as exc:
                        if not bez_kljuca and je_sukob_kljuca(exc):
                            kljucevi.add(kl)          # drugi pisac/proces je upisao istu obavezu
                            ishod["postoji"].append(kl)
                            continue
                        raise
                    if not (res.data or []):
                        raise RuntimeError(f"rok iz izvora nije potvrđen upisom: predmet={predmet_id} dokument={did}")
                    kljucevi.add(kl)
                    postojeci.append(res.data[0])
                    ishod["kreirano"].append(kl if not bez_kljuca else (did, datum))
    return ishod


def _sema_ima_129(supa) -> bool:
    """Da li `predmet_hronologija` ima `vrsta`/`stanje` (migracija 129).

    NS2-A2 (F1): ranije je SVAKI izuzetak sonde trajno (do restarta procesa) kesirao `False` — jedan istek upita
    gasio je u tom procesu kapiju potvrde (409), pisci su prestajali da upisuju `vrsta` (nov rok nevidljiv u V2), a
    kandidati su gubili `vrsta`. Sada se kesira SAMO dokazan odgovor: uspeh → True, izricito „kolona ne postoji" →
    False. Neodredjen ishod (posle jednog ponovnog pokusaja) se NE kesira i vraca `True` samo za taj poziv:
      * kapija potvrde ostaje UKLJUCENA (red koji nije rok se nikad ne potvrdjuje);
      * pisac upisuje `vrsta` — ako 129 zaista nema, upis pada izricito (42703) umesto da tiho izgubi oznaku;
      * citaoci traze `vrsta` — ako 129 nema, upit pada i to se kaze (503), ne vraca se lista bez oznake.
    Sledeci poziv ponovo proverava semu, pa se stanje pre migracije 129 i dalje prepoznaje i kesira.
    """
    global _KOLONE_129, _NEODREDJENA_SONDA_DO
    if _KOLONE_129 is not None:
        return _KOLONE_129
    if time.monotonic() < _NEODREDJENA_SONDA_DO:
        return True                     # u pauzi posle neodredjene sonde: isto znacenje kao neodredjen ishod
    for _pokusaj in range(2):
        try:
            supa.table("predmet_hronologija").select("vrsta, stanje").limit(1).execute()
            _KOLONE_129 = True
            return True
        except Exception as exc:
            if _nedostaje_kolona_129(exc):
                logger.info("[ROKOVI] migracija 129 nije primenjena — `vrsta`/`stanje` se ne upisuju")
                _KOLONE_129 = False
                return False
            _greska = exc
    _NEODREDJENA_SONDA_DO = time.monotonic() + _PAUZA_NEODREDJENE_SONDE_S
    logger.warning("[ROKOVI] sema 129 nije proverena (%s) — ne kesira se; ovaj poziv podrazumeva kolone", _greska)
    return True


def _resetuj_sondu() -> None:
    """Samo za testove."""
    global _KOLONE_129, _NEODREDJENA_SONDA_DO
    _KOLONE_129 = None
    _NEODREDJENA_SONDA_DO = 0.0


def oznake(*, vrsta: str, stanje: Optional[str] = None, supa=None) -> dict:
    """Fragment za `**` unutar `insert({...})`.

    Postoji zato sto omotavanje celog recnika (`insert(oznaci({...}))`) menja
    OBLIK poziva, a dva testa iz B8 mere bas taj oblik da bi dokazala da se
    `dokument_id` stvarno upisuje. Fragment cuva `insert({` doslovno.
    """
    if vrsta not in VRSTE_DOZVOLJENE:
        raise ValueError(f"nepoznata vrsta zapisa: {vrsta!r}")
    if stanje is not None and stanje not in STANJA_DOZVOLJENA:
        raise ValueError(f"nepoznato stanje: {stanje!r}")
    if supa is None or not _sema_ima_129(supa):
        return {}
    out = {"vrsta": vrsta}
    if stanje is not None:
        out["stanje"] = stanje
    return out


def oznaci(red: dict, *, vrsta: str, stanje: Optional[str] = None, supa=None) -> dict:
    """Dodaje eksplicitnu `vrsta`/`stanje` semantiku redu pre upisa.

    Kada migracija 129 nije primenjena, red se vraća NEIZMENJEN — pisac i dalje
    radi, a čitalac ostaje fail-closed. To je jedini način da se ugovor uvede
    bez prozora u kom stvaranje roka puca.
    """
    if vrsta not in VRSTE_DOZVOLJENE:
        raise ValueError(f"nepoznata vrsta zapisa: {vrsta!r}")
    if stanje is not None and stanje not in STANJA_DOZVOLJENA:
        raise ValueError(f"nepoznato stanje: {stanje!r}")
    if supa is None or not _sema_ima_129(supa):
        return red
    red["vrsta"] = vrsta
    if stanje is not None:
        red["stanje"] = stanje
    return red
