# A2 — zavisnosti i LAB bootstrap, 23.12.2026.

**SECURITY_RELEASE BLOCKED.** Pinovi nisu menjani. Zvanični PyPI poslednji
Pillow je 13.0.0, pypdf 7.4.2. Pillow advisory GHSA-rr9w-vmjp-9cg9 navodi fix
13.1.0; issue10276 planira 02.01.2027, ali plan nije objavljen wheel.
pypdf GHSA-rvrg-hgq3-7xhv navodi >=7.4.1 za jedan problem; nezavisni
CVE-2026-156183 obuhvata <=7.4.2. Zato ni 7.2.0 ni puko podizanje na7.4.2
ne daju bezbednosni PASS. PyPI vulnerabilities za poslednji pypdf je prazan:
to je neslaganje pokrivenosti baza, ne dokaz odsustva ranjivosti.

Izvori: [Pillow](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9),
[plan](https://github.com/python-pillow/Pillow/issues/10276),
[pypdf vendor](https://github.com/py-pdf/pypdf/security/advisories/GHSA-rvrg-hgq3-7xhv),
[CVE](https://raw.githubusercontent.com/CVEProject/cvelistV5/main/cves/2026/156xxx/CVE-2026-156183.json).
Javni JSON, UTC, SHA-256 i dostupni wheel metadata sačuvani u night-02/evidence/A2-PUBLISHER.json.

Setuptools79.0.1 potiče iz lokalnog3.11 venv bootstrap-a, nije requirements pin.
Dockerfile ne pinuje setuptools; stvarni novi produkcioni image nije napravljen,
pa njegovu instaliranu verziju ne tvrdimo. GHSA-xmj3-9gf7-h52w navodi prvi fix
84.1.0. Zvanični stabilni unyanked py3-none-any wheel zahteva Python>=3.10;
hash `5231689c6ac8156cd155cfb98c3fd6fb252c3e7e9bd3d78b64d3c55f132624c9`.

Minimalna verzionisana dopuna za postojeći disposable LAB:

```text
<owned-venv-python> -m scripts.output10_lab.bootstrap --disposable-venv <exact-owned-venv>
```

Izvršava se posle postojećeg install_dependencies.py, koji obezbeđuje certifi;
ne menja njegov zvanični index/orjson izuzetak/verifier. Bootstrap odbija globalni
interpreter, drugi target i odsustvo pyvenv.cfg. Nema produkcione promene.
Na stvarnim3.11.15/3.13.12 potvrđen setuptools84.1.0, import/distribution inventar;
3/3 nove guard provere prolaze po interpreteru, exit0. Prvi pokušaj pytest-a
ima3 ERROR zbog nedozvoljenog host temp-a; sačuvan, zatim ista očekivanja sa
eksplicitnim sopstvenim --basetemp prolaze. Nema skip/xfail ili izmene assertion-a.

Ponovljeni pip-audit2.10.1 --local --strict nad celim instaliranim profilima,
sa istim dvama odobrenim ignore ID-jevima, oba exit1: Pillow ostaje, setuptools
nalaz uklonjen. Tri ignorisana nalaza jednog python-jose paketa ostaju vidljiva
u raw JSON-u; nema novih ignore ID-jeva. Novi CVE pypdf ostaje ručno eksplicitna
blokada i kad ga ova baza ne prijavi. To nije puni produkcioni audit.

Nastavak posle zvaničnog fixed izdanja: sačuvati version JSON/wheel SHA/tag fix,
unyanked/Requires-Python i kompatibilne3.11/3.13/Linux wheel-ove; koristiti postojeći
installer u novom owned venv-u, proveriti jedinstveni import/provider, kompletan
inventory/pip check/backend verifier; zatim postojeći980+ paket, OCR/real-service
cikluse, parity i puni nepromenjeni audit. Ne preuzimati exploit fixture, ne
prihvatati samo odsustvo CVE-a. Trenutno BLOCKED_UPSTREAM_FIXED_RELEASE_UNAVAILABLE.
