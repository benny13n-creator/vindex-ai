# NIGHT03 — bezbednosne kapije i ponovljiva pokrivenost

Provera 24.12.2026 UTC: zvanični PyPI ima Pillow 13.0.0; vendor GHSA-rr9w-vmjp-9cg9 navodi fix 13.1.0, a release plan je 02.01.2027. Najava nije objavljen kompatibilan wheel. Status ostaje BLOCKED_UPSTREAM_FIXED_RELEASE_UNAVAILABLE. Nema promene pin-a, forka, audit scope-a ili izuzetka.

Zvanični pypdf inventar je zaseban: poslednja stabilna verzija 7.4.2 rešava neke ranije nalaze, ali CVE-2026-156183 / GHSA-vqxw-h576-rg95 i dalje obuhvata izdanje kroz 7.4.2 bez potvrđenog patched paketa. Instalirani 7.2.0 nije proglašen bezbednim zato što pip-audit trenutno prikazuje samo Pillow. Nema kvalifikovane bezbedne zamene; dependency kapija je BLOCKED.

Oba postojeća izolovana okruženja 3.11.15/3.13.12 auditirana su kao stvarno instalirana, sa pip-audit 2.10.1, --local --strict i samo dva postojeća odobrena ID-a. Oba exit 1 zbog Pillow; tri ignorisana aliasa u jednom paketu ostaju u JSON-u. Setuptools 84.1.0 je zatečen u ovim owned venv-ovima. pip check zasebno prijavljuje poznati pinecone zahtev za odsutnim native orjson; postojeći meteorjson backend verifier prolazi. To nije sakriven pip-check PASS. Jose validator prolazi samo do 09.01.2027; nema produženja. Detaljni nepoverljivi izvori, UTC, paketi, audit JSON i hash-evi su night-03/evidence/D-*.

## Potpuni Git opseg

Novi full_secret_scan.py dopunjuje postojeću Gitleaks akciju, ne zamenjuje je. Akcija je u prethodnom poslu skenirala samo prvi API page: 30 od 96 commitova. Dopunska komanda čita stvarni base..head preko Git-a, bez paginacije, uključuje merge razlike i čuva celu listu commitova. Zahteva čist checkout, tačan stvarni PR merge ref, SHA/tree/roditelje i za #135 postojeće poreklo/granu. Nullable event merge_commit_sha se ne koristi kao autoritet. Postojeća pravila i pojedinačni izuzeci ostaju nepromenjeni. Binarni Gitleaks 8.30.1 vezan je za zvanične hash-eve.

Lokalno, na čistom kandidatu:

```text
python -m scripts.output10_lab.full_secret_scan --base 139d5e22003c68c4dc7c7c23b29dc5b20ec605d0 --head <actual-HEAD> --gitleaks <verified-binary> --output <outside-checkout/new-directory>
```

## Oba Semgrep timeout pravila

targeted_semgrep.py izvršava zasebno oba cela pravila nad celim api.py, jednom, sa 30 s po pravilu i konačnim spoljnim limitom. OSS 1.190.0 je poslednja stvarno zabeležena CI verzija, sada eksplicitno pinovana radi ponovljivosti; originalne core/full komande, severity, scope i globalni limiti nisu suženi. Metadata u security/output10-semgrep-pins.json vezuje ID, reviziju jQTn54Y/9lT4bG4, sirovi SHA-256 i SHA-256 stvarno učitanog objekta. Tela licenciranih pravila se ne verzionišu niti upload-uju. Ovo ne dokazuje identitet istorijske registry revizije.

Prolaz zahteva exit 0, obe konkretne izvršene rule ID vrednosti, ceo broj bajtova api.py, OSS engine, pozitivno vreme rada i nula findings/errors/skipped_rules. Sam zbir 0 findings nije dokaz. Originalni sken ostaje obavezan; dopunski sken ne pretvara njegov pad u uspeh.

```text
python -m scripts.output10_lab.targeted_semgrep --output <outside-checkout/new-directory>
```

Obe komande upisuju manifest i mašinski čitljiv rezultat. Windows test mora imati LF working bytes identične Git blob-u; ne menja se produkcioni fajl radi skenera. Aktuelni izvršeni rezultati i konačni kandidat se unose u VINDEX_WAR_ROOM_03_FINAL.md tek nakon stvarne provere. Do tada nisu PASS.

## Obavezno izvršavanje u CI

named_ci.py iz JUnit-a tekućeg posla zahteva sva četiri PG node-a, sve nove kontrolne module i u production suite-u kritični Bojan node. Missing/duplicate/skipped/failure/error je FAIL. Nema novog SKIP/XFAIL, retries ili continue-on-error u ovim obaveznim koracima. Novi full-range i oba targeted skena su blokirajući koraci u postojećim poslovima; broj redovnih poslova ostaje 12. Postojeći informativni full skeneri ne postaju tvrdnja o nula nalaza.

Referentni izvori: [Pillow vendor](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9), [release plan](https://github.com/python-pillow/Pillow/issues/10276), [PyPI Pillow](https://pypi.org/pypi/Pillow/json), [PyPI pypdf](https://pypi.org/pypi/pypdf/json), [pypdf advisory](https://github.com/advisories/GHSA-vqxw-h576-rg95).
