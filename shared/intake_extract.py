# -*- coding: utf-8 -*-
"""
Vindex AI — shared/intake_extract.py

Smart Intake Engine, Faza 1A — Confidence Graph entity extraction (ADR-0005).
Hibridno po polju (ADR-0003): case_number/amount/deadline su strukturisana
polja sa fiksnim formatom u srpskim pravnim dokumentima — regex prvo, uvek
auditabilno. deadline reuse-uje POSTOJEĆI uploaded_doc/deadline_parser.py
(ne piše se nov parser od nule — isti mehanizam koji /api/dokument/rokovi
već koristi). judge/plaintiff/defendant/court/law_cited su slobodan tekst
— ide LLM, sa sopstvenim confidence po polju.

Svaki entitet ima svoju nezavisnu vrednost, čak i kad nije pronađen —
fail-soft (docs/ENGINEERING_PRINCIPLES.md): "rok nije pronađen" je entitet
sa niskim confidence-om koji ide u review queue, nikad tiho izostavljen red.
"""
from __future__ import annotations

from shared.ai_provenance import ProcessingDenied
import logging
import re
import unicodedata
from typing import Optional

from shared.llm_retry import llm_retry
from shared.sentry import capture_exception as _sentry_capture

logger = logging.getLogger("vindex.intake_extract")


@llm_retry
async def _pozovi_extract_api(oai, **kwargs):
    """CELINA 4 (2026-07-24): @llm_retry -- max 3 pokušaja sa exponential
    backoff-om za rate-limit/5xx/timeout/connection greške (nezavisno od
    postojeće 3x JSON-parse retry petlje ispod, koja rešava drugi problem)."""
    from shared.office_execution import current_source
    if current_source() is not None:
        from shared.office_model import call
        return await call(oai,kwargs)
    return await oai.chat.completions.create(**kwargs)

ENTITY_TYPES = (
    "case_number", "judge", "plaintiff", "defendant",
    "court", "deadline", "amount", "law_cited",
)

# Srpski broj predmeta: slovni prefiks (ćirilica ili latinica, 1-3 znaka,
# npr. "П", "Пж", "К", "P", "Pž", "Iv") + opciona tačka/razmak + broj + "/" +
# 2-4 cifre godine. Latinični skup MORA uključiti č/ć/đ/š/ž (Latin Extended-A)
# — srpska latinica ih koristi u prefiksima (npr. "Pž"), obična A-Za-z ih ne
# pokriva. Namerno permisivan raspon dužine broja (sudovi variraju).
_CASE_NUMBER_RE = re.compile(
    r"\b([А-ШЂЖЉЊЋЏA-Za-zČĆĐŠŽčćđšž]{1,3})\.?\s?(\d{1,6}/\d{2,4})\b"
)

# Novčani iznos sa hiljadama-separatorom i valutom (RSD/din/EUR/€/$/USD) —
# valuta je OBAVEZNA u match-u, bez nje je prevelik rizik lažnog pozitiva
# (bilo koji broj bi inače "izgledao" kao iznos).
# BA-01: „dinara“/„динара“ (najčešći oblik u presudama) nije bio prepoznat — `din\.?` + `\b` traži granicu reči
# posle „din“. Duži oblik ide PRE kraćeg. `(?<![\d.,])`: broj ne sme biti rep većeg, pogrešno zapisanog broja
# („350.00,00 dinara“ je davao „00,00 dinara“).
_AMOUNT_RE = re.compile(
    r"(?<![\d.,])\b(\d{1,3}(?:\.\d{3})*(?:,\d{2})?)\s?(РСД|RSD|динара|дин\.?|dinara|din\.?|€|EUR|евра|eura|\$|USD)\b",
    re.IGNORECASE,
)

# AKCIJA 1 (2026-07-24): naziv suda — strukturisan, predvidiv format u
# srpskim pravnim dokumentima, isti razlog za regex-prvo kao case_number/
# amount. Dva oblika: sudovi vezani za grad ("Osnovni sud u Beogradu") i
# nacionalni sudovi bez grada ("Vrhovni kasacioni sud", "Ustavni sud").
# Namerno NE zamenjuje LLM ekstrakciju za "court" -- samo joj prethodi kao
# visoko-pouzdan deterministički kandidat (vidi extract_all_entities).
_COURT_TIP_SA_GRADOM = (
    r"(?:Prvi\s+osnovni|Drugi\s+osnovni|Treći\s+osnovni|Osnovni|Viši|Apelacioni|"
    r"Privredni|Prekršajni)"
)
# Privredni apelacioni sud i Prekršajni apelacioni sud su pojedinačni,
# republički sudovi (sedište Beograd) — u praksi se ne navode sa "u Gradu"
# (za razliku od "Privredni sud u X" / "Prekršajni sud u X", koji jesu
# vezani za grad i ostaju u _COURT_TIP_SA_GRADOM).
_COURT_TIP_BEZ_GRADA = r"(?:Vrhovni\s+kasacioni|Privredni\s+apelacioni|Prekršajni\s+apelacioni|Ustavni|Upravni)"

# NAPOMENA: samo tip suda + "sud u" je case-insensitive (?i:...) -- svrha je
# da pokrije SVA-CAPS zaglavlja ("OSNOVNI SUD U BEOGRADU"). Naziv grada MORA
# početi velikim slovom (van dometa (?i:...)) da bi regex ostao selektivan —
# globalni re.IGNORECASE bi ovaj zahtev poništio i dozvolio da bilo koja
# sledeća reč (npr. običan glagol) bude pogrešno pročitana kao deo naziva.
# BA-01: naziv grada (i druga reč, „Novom Sadu“) sme biti samo u ISTOM redu. Sa `\s+` je regex prelazio u sledeći
# red zaglavlja i vraćao „OSNOVNI SUD U BEOGRADU Posl“ sa pouzdanošću 0.90 — iznad praga pregleda. Kad ovde nema
# poklapanja, sud ostaje na LLM ekstrakciji (extract_all_entities), pa promašaj nije gubitak, a izmišljen sud jeste.
_COURT_RE = re.compile(
    rf"\b(?i:{_COURT_TIP_SA_GRADOM}[ \t]+sud[ \t]+u)[ \t]+[A-ZČĆĐŠŽ][a-zčćđšžA-ZČĆĐŠŽ]*(?:[ \t]+[A-ZČĆĐŠŽ][a-zčćđšžA-ZČĆĐŠŽ]*)?"
    rf"|\b(?i:{_COURT_TIP_BEZ_GRADA}\s+sud)\b"
)


def extract_case_number(text: str) -> tuple[Optional[str], float]:
    """Regex, deterministički — visok confidence kad se poklopi (0.95),
    nikad izmišljeno kad se ne poklopi (None, 0.0 — ide u review)."""
    m = _CASE_NUMBER_RE.search(text or "")
    if not m:
        return None, 0.0
    return f"{m.group(1)} {m.group(2)}", 0.95


def extract_amount(text: str) -> tuple[Optional[str], float]:
    m = _AMOUNT_RE.search(text or "")
    if not m:
        return None, 0.0
    return f"{m.group(1)} {m.group(2)}", 0.92


def extract_court(text: str) -> tuple[Optional[str], float]:
    """Regex, deterministički — visok confidence kad se poklopi (0.9).
    Namerno NE zamenjuje LLM ekstrakciju za "court" u extract_all_entities,
    samo joj prethodi kao pouzdaniji kandidat kad se poklopi; sudovi koje
    ovaj (namerno ne-iscrpan) regex ne pokrije i dalje idu preko LLM-a."""
    m = _COURT_RE.search(text or "")
    if not m:
        return None, 0.0
    naziv = re.sub(r"\s+", " ", m.group(0)).strip()
    return naziv, 0.9


# ─── BLK-1: DATUM ≠ ROK ───────────────────────────────────────────────────────
#
# Dokazano uživo (BOJAN-BETA-FORENSIC-AUDIT-001, 2026-08-24) i reprodukovano
# determinističkim jediničnim testom na HEAD `9a2ce774`: 9 od 14 slučajeva je
# proglašavalo OBIČAN DATUM rokom, sa pouzdanošću 0.90-0.95 — iznad
# `AUTO_ACCEPT_THRESHOLD` (0.90), dakle bez ijednog upozorenja advokatu.
#
# Uzrok NIJE bio prag i NIJE bio regex za datume. Uzrok je bio KRITERIJUM:
# `_kategorija()` traži PRAVNU TEMU ("žalba", "tužba", "isplata") u prozoru od
# ±100 znakova. Tema nije dokaz da je datum rok — "Isplata izvršena
# 12.01.2026." nosi temu `isplata`, a taj datum je prošlost, ne obaveza.
# Povrh toga, stara grana `izabran = znacajan or rokovi[0]` je, kad ništa nije
# kategorisano, uzimala PRVI DATUM U DOKUMENTU — tj. datum dokumenta.
#
# Novi kriterijum traži DOKAZ O ROKU, ne temu:
#   1. neposredno PRE datuma mora stajati eksplicitna rokovna reč
#      ("rok", "roku", "ističe", "najkasnije", ćirilički ekvivalenti);
#   2. između te reči i datuma ne sme biti PROTIV-DOKAZA ("zaključen",
#      "potpisan", "primljeno", "izvršena", "zakazano", "ročište"…), jer takva
#      reč znači da datum pripada NJOJ, a ne rokovnoj reči;
#   3. između te reči i datuma ne sme biti ni novog reda ni DRUGOG datuma —
#      inače se rokovna reč iz prethodne rečenice lepi na sledeći datum
#      ("Rok za žalbu ističe 25.08.2026.\nU Beogradu, dana 05.08.2026.").
#
# Kad dokaza nema, vraća se `(None, 0.0)` — isti oblik koji `extract_all_entities`
# već tretira kao "nije pronađeno" i šalje u review queue. Nema tihe degradacije:
# postojeći, stvarno dokazani rokovi prolaze nepromenjeni (v. regresione testove).

_ROK_MARKER_RE = re.compile(
    r"\brok(?:a|u|om|ovi|ova|ove)?\b"          # rok / roka / roku / rokom / rokovi
    r"|\bрок(?:а|у|ом|ови|ова|ове)?\b"          # ћирилица
    r"|isti[čc]e|isteka|istekne|isteku"
    r"|истиче|истека|истекне|истеку"
    r"|najkasnije|најкасније"
    r"|poslednji\s+dan|последњи\s+дан",
    re.IGNORECASE,
)

# Reči koje datum vezuju za NEKI DRUGI događaj (potpis, prijem, isplata,
# ročište, donošenje). Ako se nađu IZMEĐU rokovne reči i datuma, datum
# pripada njima — ne roku.
_KONTRA_MARKER_RE = re.compile(
    r"zaklju[čc]|закључ"
    r"|potpis|потпис"
    r"|sastavlj|састављ"
    r"|donet|donesen|донет|донесен"
    r"|primljen|prijem|примљен|пријем"
    r"|dostavlj|достављ"
    r"|izvr[šs]en|извршен"
    r"|ispla[ćc]en|upla[ćc]en|pla[ćc]en|исплаћен|уплаћен|плаћен"
    r"|zakazan|заказан"
    r"|ro[čc]i[šs]t|рочишт"
    r"|odr[žz]an|одржан"
    r"|podnet|поднет"
    r"|overen|оверен"
    r"|izdat|издат",
    re.IGNORECASE,
)

_DRUGI_DATUM_RE = re.compile(r"\d{1,2}\.\s?\d{1,2}\.\s?\d{4}")

# Koliko znakova unazad se traži rokovna reč. 90 pokriva tipičnu srpsku
# konstrukciju ("Rok za izjavljivanje žalbe na presudu ističe <datum>") a da
# ne preskoči granicu rečenice — granicu ionako zatvara pravilo 3.
_ROK_DOKAZ_PROZOR = 90


def _ima_dokaz_o_roku(text: str, pozicija: int, kraj: int) -> bool:
    """True samo ako datum/relativni izraz na [pozicija, kraj) ima eksplicitan
    dokaz da je ROK, a ne samo datum. Vidi blok iznad za tri pravila."""
    if pozicija is None:
        return False

    pocetak = max(0, pozicija - _ROK_DOKAZ_PROZOR)
    # Prozor uključuje i sam match: relativni rokovi ("u roku od 15 dana")
    # nose rokovnu reč UNUTAR sopstvenog izraza, ne ispred njega.
    prozor = text[pocetak:kraj]

    poslednji = None
    for m in _ROK_MARKER_RE.finditer(prozor):
        poslednji = m
    if poslednji is None:
        return False

    # Apsolutni offset kraja rokovne reči, pa razmak do samog datuma.
    kraj_markera = pocetak + poslednji.end()
    if kraj_markera >= pozicija:
        # Rokovna reč je UNUTAR izraza (relativni slučaj) — dokaz je direktan.
        return True

    razmak = text[kraj_markera:pozicija]
    if "\n" in razmak:
        return False
    if _KONTRA_MARKER_RE.search(razmak):
        return False
    if _DRUGI_DATUM_RE.search(razmak):
        return False
    return True


def extract_deadline(text: str) -> tuple[Optional[str], float]:
    """Reuse-uje uploaded_doc/deadline_parser.py::ekstrahuj_rokove — isti
    mehanizam koji /api/dokument/rokovi već koristi, ne nov parser.

    `ekstrahuj_rokove` je KANDIDAT-generator: vraća svaki datum u dokumentu.
    To je ispravno za listu koju advokat pregleda (`/api/dokument/rokovi`), ali
    NIJE odluka. Ova funkcija je odluka — i ona sme da kaže "ovo je rok" samo
    kad za to postoji dokaz (`_ima_dokaz_o_roku`, v. blok iznad).

    Kad više kandidata ima dokaz, bira se prvi koji još nije istekao — rok koji
    tek predstoji je ono što advokatu treba; ako su svi istekli, bira se prvi
    dokazani. Fallback "uzmi prvi datum u dokumentu" je UKLONJEN: on je bio
    korenski uzrok BLK-1."""
    from uploaded_doc.deadline_parser import ekstrahuj_rokove

    izvor = text or ""
    rokovi = ekstrahuj_rokove(izvor)
    if not rokovi:
        return None, 0.0

    dokazani = [
        r for r in rokovi
        if _ima_dokaz_o_roku(izvor, r.get("pozicija"), r.get("kraj"))
    ]
    if not dokazani:
        # Datum(i) postoje, ali nijedan nije dokazan kao rok. Ovo NIJE greška
        # ekstrakcije — to je pošten ishod, i `extract_all_entities` ga već
        # tretira kao "nije pronađeno" (niska pouzdanost → review queue).
        return None, 0.0

    izabran = (
        next((r for r in dokazani if r.get("istekao") is False), None)
        or dokazani[0]
    )

    vrednost = izabran.get("konkretan_datum") or izabran.get("vrednost")
    # Apsolutni datum (regex sa eksplicitnim danom/mesecom/godinom) je
    # pouzdaniji signal nego relativni ("15 dana"), koji zavisi od tačnog
    # datuma dokumenta da bi uopšte bio pretvoren u datum. Bonus od 0.05 nosi
    # svaki DOKAZANI rok — posle ove izmene drugih i nema.
    base = 0.9 if izabran.get("tip") == "apsolutni" else 0.72
    confidence = min(0.97, base + 0.05)
    return vrednost, confidence


# ─── BA-01: OBAVEZA, NE DATUM ─────────────────────────────────────────────────
#
# `extract_deadline` bira JEDAN rok po dokumentu, pa se drugi dokazani rok istog dokumenta tiho gubio. Identitet
# obaveze unutar dokumenta je (datum, dokazna fraza): normalizovan IZVORNI tekst istog reda do datuma (najviše
# `_ROK_DOKAZ_PROZOR` znakova, posle prethodnog datuma u redu). Ista fraza i isti datum = ista obaveza pomenuta dvaput;
# različita fraza = druga obaveza, i kad joj je datum isti. Fraza nikad ne dolazi iz modela.
# BA05: fraza je ranije počinjala od BILO KOJE rokovne reči, pa su „… da plati najkasnije D“ i „Odgovor dostaviti
# najkasnije D“ bile ista fraza („najkasnije“) — druga obaveza je nestajala.
# BA05 kolizija izvora: ni odsecanje do „rok za …“ nije bilo bezbedno — brisalo je subjekat („Za tužioca rok za uplatu
# takse ističe D“ i „Za tuženog …“ = ista fraza), a deo reda POSLE datuma („… ističe D za tuženog“) nije ni ulazio u
# frazu. Fraza je sada ceo red: deo pre datuma (bez strukturne oznake odluke „POUKA O PRAVNOM LEKU:“ — zatvoren spisak
# naslova odeljka, nikad stranka, pa izreka i pouka ostaju jedna obaveza) i deo posle datuma do kraja reda ili sledećeg
# datuma. Isto pominjanje sa drugim uvodom tada daje dva kandidata (vidljivo), nikad gubitak.
# Ugovor: OBLIGATION_IDENTITY_CONTRACT.

_OZNAKA_ODELJKA_RE = re.compile(r"^\W*(?:pouka|поука)(?:\s+(?:o|о)\s+(?:pravnom|правном)\s+(?:leku|lijeku|леку))?\s*:",
                                re.IGNORECASE)

def _normalizuj_frazu(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.replace("đ", "dj").replace("Đ", "Dj"))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^0-9a-zа-яђјљњћџ ]", " ", s).split())


def _dokazna_fraza(text: str, pozicija: int, kraj=None) -> str:
    # Logički red: prelomljen red (nastavak počinje malim slovom) i uvod koji se završava dvotačkom („Za tužioca:“)
    # pripadaju istom navodu — samo ti tekstualni znaci, bez nagađanja smisla.
    p_reda = text.rfind("\n", 0, pozicija) + 1
    while 0 < p_reda > pozicija - _ROK_DOKAZ_PROZOR:
        pret = text[text.rfind("\n", 0, p_reda - 1) + 1:p_reda - 1]
        if not (text[p_reda:pozicija].lstrip()[:1].islower() or pret.rstrip().endswith(":")):
            break
        p_reda -= len(pret) + 1
    pocetak = max(p_reda, pozicija - _ROK_DOKAZ_PROZOR, 0)
    for m in _DRUGI_DATUM_RE.finditer(text, pocetak, pozicija):
        pocetak = m.end()
    pre = _normalizuj_frazu(_OZNAKA_ODELJKA_RE.sub("", text[pocetak:pozicija], count=1))
    kraj = pozicija if kraj is None else kraj
    k_reda = text.find("\n", kraj)
    while 0 <= k_reda < kraj + _ROK_DOKAZ_PROZOR and text[k_reda + 1:k_reda + 41].lstrip(" \t")[:1].islower():
        k_reda = text.find("\n", k_reda + 1)
    granica = min(len(text) if k_reda < 0 else k_reda, kraj + _ROK_DOKAZ_PROZOR)
    sledeci = _DRUGI_DATUM_RE.search(text, kraj, granica)
    posle = _normalizuj_frazu(text[kraj:sledeci.start() if sledeci else granica])
    return f"{pre} | {posle}" if posle else pre


def dokazani_rokovi(text: str) -> list[dict]:
    """Svaka dokazana obaveza dokumenta tačno jednom, redom kojim parser vraća datume (hronološki).

    Isti kriterijum dokaza kao `extract_deadline` (`_ima_dokaz_o_roku`); običan datum se nikad ne vraća."""
    from uploaded_doc.deadline_parser import ekstrahuj_rokove

    izvor = text or ""
    out: list[dict] = []
    vidjeno: set = set()
    for r in ekstrahuj_rokove(izvor, dedup_konteksta=False):
        if not _ima_dokaz_o_roku(izvor, r.get("pozicija"), r.get("kraj")):
            continue
        vrednost = r.get("konkretan_datum") or r.get("vrednost")
        fraza = _dokazna_fraza(izvor, r["pozicija"], r.get("kraj"))
        if (vrednost, fraza) in vidjeno:
            continue
        vidjeno.add((vrednost, fraza))
        out.append({
            "vrednost": vrednost, "konkretan_datum": r.get("konkretan_datum"), "tip": r.get("tip"),
            "istekao": r.get("istekao"), "pozicija": r["pozicija"], "fraza": fraza,
            "confidence": min(0.97, (0.9 if r.get("tip") == "apsolutni" else 0.72) + 0.05),
        })
    return out


_LLM_SYSTEM = """Ti si ekstraktor podataka iz srpskih pravnih dokumenata. Izvuci sledeće entitete iz teksta, ako postoje.

Vrati ISKLJUČIVO validan JSON bez markdown fence-ova:
{
  "judge": {"value": "<ime sudije ili null>", "confidence": <0-1>},
  "plaintiff": {"value": "<ime/naziv tužioca ili null>", "confidence": <0-1>},
  "defendant": {"value": "<ime/naziv tuženog ili null>", "confidence": <0-1>},
  "court": {"value": "<naziv suda ili null>", "confidence": <0-1>},
  "law_cited": {"value": "<naziv zakona/članova ili null>", "confidence": <0-1>}
}

PRAVILA:
1. confidence je TVOJA iskrena procena koliko si siguran — ne izmišljaj visoku sigurnost.
2. value = null AKO entitet nije eksplicitno pomenut u tekstu. NE pretpostavljaj.
3. Jezik: srpska ekavica u eventualnim objašnjenjima (entiteti se prepisuju iz teksta kakvi jesu)."""


_LLM_HEAD_CHARS = 4000
_LLM_TAIL_CHARS = 3000


def _kljucne_sekcije(text: str) -> str:
    """AKCIJA 1 (2026-07-24): bira ključne delove dugačkog dokumenta za LLM
    ekstrakciju umesto slepog uzimanja prvih 4000 znakova. Sudija je u
    srpskim sudskim odlukama gotovo uvek u potpisnom bloku na KRAJU
    dokumenta ("Sudija: ...", "Predsednik veća: ..."), koji je čisto
    head-only rezanje potpuno propuštalo kod dokumenata dužih od par
    strana -- polje "judge" je vraćalo null iako je podatak fizički
    postojao u dokumentu. Šalje početak (zaglavlje, stranke, sud) i kraj
    (potpis, pravna pouka); kraći dokumenti idu u celosti bez izmena."""
    text = text or ""
    if len(text) <= _LLM_HEAD_CHARS + _LLM_TAIL_CHARS:
        return text
    head = text[:_LLM_HEAD_CHARS]
    tail = text[-_LLM_TAIL_CHARS:]
    izostavljeno = len(text) - _LLM_HEAD_CHARS - _LLM_TAIL_CHARS
    return f"{head}\n\n[... isečeno {izostavljeno} znakova iz sredine dokumenta ...]\n\n{tail}"


async def extract_free_text_entities(text: str) -> dict:
    """LLM ekstrakcija za slobodan tekst — judge/plaintiff/defendant/court/
    law_cited. Vraća {entity_type: (value, confidence)} za svih 5 —
    uključujući null vrednosti sa niskim confidence-om ako LLM samo ne
    zna, nikad izostavljeno."""
    import json
    import os
    from openai import AsyncOpenAI

    free_text_types = ("judge", "plaintiff", "defendant", "court", "law_cited")
    fallback = {t: (None, 0.0) for t in free_text_types}

    from shared.model_purpose import model_for
    selected_model=model_for("intake_entities")
    oai = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY", ""))
    excerpt = _kljucne_sekcije(text)

    for attempt in range(3):
        try:
            r = await _pozovi_extract_api(
                oai,
                model=selected_model,
                messages=[
                    {"role": "system", "content": _LLM_SYSTEM},
                    {"role": "user", "content": excerpt},
                ],
                temperature=0.1,
                max_tokens=400,
                response_format={"type": "json_object"},
            )
            raw = (r.choices[0].message.content or "{}").strip()
            parsed = json.loads(raw)
            result = {}
            for t in free_text_types:
                field = parsed.get(t) or {}
                value = field.get("value")
                confidence = float(field.get("confidence", 0.0)) if value else 0.0
                result[t] = (value, max(0.0, min(1.0, confidence)))
            return result
        except (json.JSONDecodeError, ValueError, TypeError) as e:
            from shared.office_execution import current_source
            if current_source() is not None:raise ProcessingDenied('OFFICE_MODEL_FORMAT_UNCONFIRMED') from None
            logger.warning("[INTAKE_EXTRACT] parse greška (pokušaj %d/3): %s", attempt + 1, e)
        except ProcessingDenied:raise
        except Exception as e:
            _sentry_capture(e)
            logger.error("[INTAKE_EXTRACT] OpenAI greška: %s", e)
            return fallback
    logger.error("[INTAKE_EXTRACT] LLM ekstrakcija neuspešna posle 3 pokušaja.")
    return fallback


# OCR001 (C2) — procesna uloga stranke mora biti NAVEDENA u tekstu, ne pogođena. Dokazano u QA testu: dostavnica
# („Прималац: Пример Инвест Тест д.о.о.“) dala je istu firmu kao `plaintiff`; jedini izvor tog polja je model
# (`extract_free_text_entities`), bez ikakve provere. Primalac, pošiljalac, adresat, tužilac, tuženi i klijent nisu
# zamenljive uloge. Vrednost modela se zadržava SAMO ako se ime pojavljuje odmah posle oznake te uloge u samom tekstu
# (latinica ili ćirilica, padeži); inače se uloga NE tvrdi (vrednost None, pouzdanost 0 → pregled).
_ULOGA_OZNAKA = {
    "plaintiff": re.compile(r"\b(?:tu[žz]ioc\w*|tu[žz]ilac|tu[žz]ilj\w*|tu[žz]itelj\w*|тужиоц\w*|тужилац|тужиљ\w*|тужитељ\w*)", re.IGNORECASE),
    "defendant": re.compile(r"\b(?:tu[žz]en\w*|тужен\w*)", re.IGNORECASE),
}
_ULOGA_PROZOR = 160          # znakova posle oznake uloge u kojima ime mora da počne (isti red ili sledeći)
# N06: prozor se zatvara i kod oznake DRUGE, nezamenljive uloge (primalac, pošiljalac, adresat, klijent, dostavljač,
# punomoćnik, zastupnik). Bez toga je prozor od 160 znakova prelazio u sledeći red: „Tuženi: Jovan Jovanović\nPrimalac:
# Primer Invest Test doo“ potvrđivao je PRIMAOCA kao tuženog kad ga je model tako označio.
_DRUGE_ULOGE = (
    r"\b(?:prima(?:lac|oc\w*)|прима(?:лац|оц\w*)|po[šs]ilja(?:lac|oc\w*)|пошиља(?:лац|оц\w*)|adresat\w*|адресат\w*"
    r"|klijent\w*|клијент\w*|dostavlja[čc]\w*|достављач\w*|punomo[ćc]nik\w*|пуномоћник\w*|zastupnik\w*|заступник\w*)"
)
_GRANICA_ULOGA = re.compile(
    "|".join(r.pattern for r in _ULOGA_OZNAKA.values()) + r"|\bprotiv\b|\bпротив\b|" + _DRUGE_ULOGE, re.IGNORECASE,
)
_CIR_LAT = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ђ": "dj", "е": "e", "ж": "z", "з": "z", "и": "i", "ј": "j",
    "к": "k", "л": "l", "љ": "lj", "м": "m", "н": "n", "њ": "nj", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
    "ћ": "c", "у": "u", "ф": "f", "х": "h", "ц": "c", "ч": "c", "џ": "dz", "ш": "s",
    "č": "c", "ć": "c", "đ": "dj", "š": "s", "ž": "z",
})


def _sravni(t: str) -> str:
    return (t or "").lower().translate(_CIR_LAT)


# Nepostojano „a“: Aleksandar → Aleksandra, Petar → Petra, Novac → Novca. Reč koja se završava na suglasnik + „a“ +
# suglasnik u padežu gubi to „a“, pa osnova bez poslednjeg slova („aleksanda“) ne odgovara tekstu.
_NEPOSTOJANO_A = re.compile(r"[bcčćdđfghjklmnprsštvzž]a[bcčćdđfghjklmnprsštvzž]$")


def _osnove_reci(r: str) -> tuple:
    """(osnova, osnova bez nepostojanog „a“ ili None) jedne reči imena: cela reč bez poslednjeg slova i, ako reč ima
    nepostojano „a“, i oblik bez njega (aleksandar → aleksandr). Nijedna osnova nije kraća od N06 poređenja — nema
    povratka na 4 slova."""
    osnova = re.compile(re.escape(r[:max(4, len(r) - 1)]))
    nepostojano = None
    if len(r) >= 5 and _NEPOSTOJANO_A.search(r):
        # Samo cela reč sa padežnim nastavkom: „petr“ ne sme da pogodi „Petrović“.
        nepostojano = re.compile(r"(?<!\w)" + re.escape(r[:-2] + r[-1]) + r"(?:a|u|om|em)(?!\w)")  # samo muški kosi padež jednine; -e/-i/-ima su ženski/množinski oblici
    return osnova, nepostojano


# Oblik bez nepostojanog „a“ postoji samo u KOSOM padežu muškog imena (Aleksandra, Petru, Lazarom), pa se prihvata
# samo posle oznake uloge u muškom kosom padežu („tužioca“, „tuženog“, „tuženom“…). Posle nominativa („Tužilac:“,
# „Tužilja:“, „Tuženi:“) ili ženske oznake („tužilje“, „tuženoj“) „Petra“ je žensko ime Petra, ne Petar — recenzija:
# „Tužilja: Petra Ilić“ je potvrđivala model-vrednost „Petar Ilić“. Nepoznat oblik oznake → bez nepostojanog „a“.
_MUSKI_KOSI_PADEZ = re.compile(r"(?:tuzioc(?:a|u|em|om)|tuzitelj(?:a|u|em|om)|tuzen(?:og|oga|om|ome|omu))")


def uloga_navedena_u_tekstu(text: str, entity_type: str, value: Optional[str]) -> bool:
    """True samo ako tekst EKSPLICITNO dodeljuje `entity_type` ulogu imenu `value`: posle oznake uloge („Tužilac:“,
    „tuženog“, „Тужилац“…) u narednih `_ULOGA_PROZOR` znakova (do sledeće oznake uloge ili „protiv“) pojavljuje se
    SVAKA značajna reč imena (poređenje po prvih 4 slova, bez obzira na pismo i padež). Nepoznata uloga ili prazna
    vrednost → False. Strogo namerno: izostavljena uloga ide na pregled, pogrešna uloga bi tiho ušla u predmet."""
    oznaka = _ULOGA_OZNAKA.get(entity_type)
    if not oznaka or not value or not text:
        return False
    # N06: poređenje po celoj reči bez POSLEDNJEG slova (padežni nastavak: Petrović → Petrovića, Marko → Marka), ne
    # po prva 4 slova — sa 4 slova je „Jovan Petrović“ iz modela potvrđivan za „Petrovski“ ili OCR-ovo „Petrovlć“.
    reci = [_osnove_reci(r) for r in re.findall(r"\w+", _sravni(value)) if len(r) >= 3 and r not in ("doo", "ad", "iz")]
    if not reci:
        return False
    for m in oznaka.finditer(text):
        kraj = m.end() + _ULOGA_PROZOR
        # Prozor se završava kod sledeće oznake bilo koje uloge ili kod „protiv“: „Tužilac: A protiv tuženog B“ ne sme
        # da potvrdi B kao tužioca.
        granica = _GRANICA_ULOGA.search(text, m.end())
        if granica and granica.start() < kraj:
            kraj = granica.start()
        prozor = _sravni(text[m.end(): kraj])
        kosi = _MUSKI_KOSI_PADEZ.fullmatch(_sravni(m.group(0))) is not None
        if all(osnova.search(prozor) or (kosi and nepostojano is not None and nepostojano.search(prozor))
               for osnova, nepostojano in reci):
            return True
    return False


async def extract_all_entities(text: str) -> list[dict]:
    """Glavna ulazna tačka — vraća listu {entity_type, value, confidence,
    extraction_method} za svih 8 tipova iz ENTITY_TYPES. Regex polja se
    izvlače sinhrono/lokalno, slobodan tekst preko jednog LLM poziva
    (ne 5 zasebnih — jeftinije i konzistentnije)."""
    entities: list[dict] = []

    case_number, cn_conf = extract_case_number(text)
    entities.append({"entity_type": "case_number", "value": case_number, "confidence": cn_conf, "extraction_method": "regex"})

    amount, amt_conf = extract_amount(text)
    entities.append({"entity_type": "amount", "value": amount, "confidence": amt_conf, "extraction_method": "regex"})

    deadline, dl_conf = extract_deadline(text)
    entities.append({"entity_type": "deadline", "value": deadline, "confidence": dl_conf, "extraction_method": "regex"})
    # BA-01: svaka DRUGA dokazana obaveza sa konkretnim datumom je zaseban `deadline` entitet (zaseban kandidat,
    # zasebna ispravka). Prvi entitet ostaje isti izbor kao ranije; relativni rok bez datuma se ne dodaje.
    ostale = dokazani_rokovi(text)
    izabrani = next((i for i, o in enumerate(ostale) if o["vrednost"] == deadline), None) if deadline else None
    for i, o in enumerate(ostale):
        if i != izabrani and o.get("konkretan_datum"):
            entities.append({"entity_type": "deadline", "value": o["konkretan_datum"], "confidence": o["confidence"],
                             "extraction_method": "regex"})

    # AKCIJA 1 (2026-07-24): regex kandidat za sud se traži PRE LLM poziva;
    # kad se poklopi, deterministički je pouzdaniji od slobodnog LLM teksta
    # (isti princip kao case_number/amount/deadline), pa se koristi umesto
    # LLM-ovog "court" polja. Kad regex ne pronađe ništa, LLM ostaje jedini
    # izvor za taj entitet — regex ovde namerno nije iscrpan.
    court_regex, court_conf = extract_court(text)

    free_text = await extract_free_text_entities(text)
    for entity_type, (value, confidence) in free_text.items():
        if entity_type in _ULOGA_OZNAKA and value and not uloga_navedena_u_tekstu(text, entity_type, value):
            logger.info("[INTAKE_EXTRACT] %s iz modela odbačen: uloga nije navedena u tekstu dokumenta", entity_type)
            value, confidence = None, 0.0
        if entity_type == "court" and court_regex:
            entities.append({"entity_type": "court", "value": court_regex, "confidence": court_conf, "extraction_method": "regex"})
        else:
            entities.append({"entity_type": entity_type, "value": value, "confidence": confidence, "extraction_method": "llm"})

    return entities
