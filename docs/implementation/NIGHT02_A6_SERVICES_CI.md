# A6 — servisni LAB i sledeći CI

Svež read-only probe23.12: Windows, sopstven prazan Docker config i eksplicitni
lokalni pipe; docker version exit1 za0.108s. Server nije dostupan. Nula pokrenutih
resursa, bez tuđe baze, kredencijala, instalacije Docker-a ili promene hosta.
`night-02/evidence/A6-DOCKER.json` čuva rezultat. Oba nova stvarna ciklusa NOT_RUN.

Postojeći launcher i workflow su byte-identični a78.983/983 po interpreteru
uključuje source/origin/checkout/cleanup/verdict negativne ugovore. Nije servisu
zamenjen mock da bi gate postao zelen. Komanda na stvarno odobrenom Ubuntu merge
checkout-u ostaje:

```text
python -m scripts.output10_lab.services preflight --head <approved-head> --base <confirmed-base>
python -m scripts.output10_lab.services run --head <approved-head> --base <confirmed-base>
python -m scripts.output10_lab.services cleanup --head <approved-head> --base <confirmed-base>
python -m scripts.output10_lab.services verdict --head <approved-head> --base <confirmed-base>
```

Cleanup/verdict se izvršavaju i posle FAIL-a; novi c2 samo posle potvrđenog c1
cleanup-a. Launcher proverava stvarni merge ref/SHA/tree, oba roditelja, poreklo,
granu i čist izvor. Nullable event hint nije autoritet. Model i Gmail su imenovani
dvojnici; Auth/PostgREST/PG17.6/RLS/Storage/OCR/V2 su stvarni tek kada se posao izvrši.

Tačna remote review grana mora ostati `codex/night01-output10-local-20261221`.
Lokalna night02 grana nije zamena za taj workflow uslov. Nema preimenovanja radi
skipped posla. Potrebnih12: pytest3.11, pytest3.13; production import/full suite,
build/boot, bytecompile; sast-core/full, semgrep-core/full, secret-scan,
dependency-scan; output10-real-services. Jedan isti GitHub integrisani checkout,
stvarno izvršavanje, oba ciklusa i logovi svih koraka; SKIPPED nije PASS.

CI_NOT_RUN. Poslednji Render/budžet preflight je istorijski; nije ponovo otvaran
jer nema dozvole za push. Pre budućeg odobrenog izvršavanja potvrditi oba OFF,
public standard Ubuntu runner/budžet0 i bez novih artifact/cache troškova. Novi
produkcioni dependency/runtime inventar i bootstrap politika moraju biti stvarno
izvršeni; lokalni setuptools repair nije dokaz promene CI/Docker okruženja.
Security je nezavisno blokiran: ne tražiti još jednu punu CI seriju da potvrdi
već poznati Pillow/pypdf problem dok nema sanacije ili posebnog uskog naloga.
