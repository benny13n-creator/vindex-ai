# NIGHT03 — bezbednosne kapije i ponovljiva pokrivenost

Provera 24.12.2026 UTC: zvanični PyPI ima Pillow 13.0.0; vendor GHSA-rr9w-vmjp-9cg9 navodi fix 13.1.0, a release plan je 02.01.2027. Najava nije objavljen kompatibilan wheel. Status ostaje BLOCKED_UPSTREAM_FIXED_RELEASE_UNAVAILABLE. Nema promene pin-a, forka, audit scope-a ili izuzetka.

Svež read-only pregled 24.12.2026 u08:47–08:49UTC sačuvan je u D-final-upstream-verified. [Vendor pypdf GHSA-rvrg-hgq3-7xhv](https://github.com/py-pdf/pypdf/security/advisories/GHSA-rvrg-hgq3-7xhv) navodi affected<7.4.1 i patched>=7.4.1, bez CVE identifikatora. [Centralni GHSA-vqxw-h576-rg95/CVE-2026-156183](https://github.com/advisories/GHSA-vqxw-h576-rg95) je neproveren (github_reviewed_at=null), bez strukturisanog package range-a; njegov opis tvrdi pogođenost do7.4.2 i referencira taj vendor advisory. Ne pretpostavljamo da su dve tvrdnje ekvivalentne ili da imaju isti patched range. Instalirani7.2.0 jeste ispod vendor ispravke; poslednji PyPI7.4.2 ne može biti kvalifikovan kao potpuno bezbedan dok se ova razlika ne razjasni. **PYPDF_ADVISORY_MAPPING_AND_PATCH_QUALIFICATION_UNRESOLVED**, ne tvrdnja da nijedan vendor fix ne postoji. Raw vendor/central JSON, UTC i SHA-256 sačuvani su u pypdf-mapping.json; pinovi nisu menjani.

Oba postojeća izolovana okruženja 3.11.15/3.13.12 auditirana su kao stvarno instalirana, sa pip-audit 2.10.1, --local --strict i samo dva postojeća odobrena ID-a. Oba exit 1 zbog Pillow; tri ignorisana zapisa ostaju u JSON-u i razjašnjena su ispod. Setuptools 84.1.0 je zatečen u ovim owned venv-ovima. pip check zasebno prijavljuje poznati pinecone zahtev za odsutnim native orjson; postojeći meteorjson backend verifier prolazi. To nije sakriven pip-check PASS. Jose validator prolazi samo do 09.01.2027; nema produženja. Detaljni nepoverljivi izvori, UTC, paketi, audit JSON i hash-evi su night-03/evidence/D-*.

Zaseban svež Windows3.11 venv sa samo kanonskim requirements.txt i auditorom je stvarno instaliran. Prvi RED je otkrio i stari ensurepip pip24.0; ispravljen je samo taj disposable bootstrap na zvanični26.3.1 uz PyPI metadata/wheel hash i --require-hashes. Stari audit ostaje u D-production311, novi u D-production311-corrected. Oba celokupna inventara ostaju u auditu: dev+runtime179 distribucija; production-requirements+auditor160. Pet nevezanih tranzitivnih verzija razlikuje se posle nove rezolucije i eksplicitno je popisano, bez menjanja requirements-a ili tvrdnje o Linux/Docker parity-ju. Offline app import prolazi tek uz eksplicitni verifikovani CA i postojeću IANA tzdata projekciju umesto nedostajuće Windows OS zoneinfo baze; to nije Docker boot ili HTTP start.

Stvarni dodatni audit bez ijednog ignore-a razjašnjava tri ignorisana zapisa: auditor2.10.1 vraća dva jednaka ecdsa/PYSEC-2026-1325 zapisa (CVE-2024-23342/GHSA-wj6h-64fc-37mp) i jedan python-jose/PYSEC-2026-4298 (CVE-2026-85394/GHSA-3qf3-8w2g-rqmx). To su tri records/ dva postojeća odobrena ID-a, ne tri nova izuzetka; izraz „in1package” u sažetku odnosi se na preostali Pillow nalaz. Raw JSON i alias-map su sačuvani, bez izmene auditor-a. Svež javni PyPI metadata inventar179/179 odgovora bez greške dopunjuje vendor advisory pregled, ali nije zamena za pip-audit niti dokaz da pypdf nema ranjivost koju feed još ne prijavljuje.

## Potpuni Git opseg

Novi full_secret_scan.py dopunjuje postojeću Gitleaks akciju, ne zamenjuje je. Akcija je u prethodnom poslu skenirala samo prvi API page: 30 od 96 commitova. Dopunska komanda čita stvarni base..head preko Git-a, bez paginacije, uključuje merge razlike i čuva celu listu commitova. Zahteva čist checkout, tačan stvarni PR merge ref, SHA/tree/roditelje i za #135 postojeće poreklo/granu. Nullable event merge_commit_sha se ne koristi kao autoritet. Postojeća pravila i pojedinačni izuzeci ostaju nepromenjeni. Binarni Gitleaks 8.30.1 vezan je za zvanične hash-eve.

Lokalno, na čistom kandidatu:

```text
python -m scripts.output10_lab.full_secret_scan --base 139d5e22003c68c4dc7c7c23b29dc5b20ec605d0 --head <actual-HEAD> --gitleaks <verified-binary> --output <outside-checkout/new-directory>
```

## Oba Semgrep timeout pravila

targeted_semgrep.py izvršava zasebno oba cela pravila nad celim api.py, jednom, sa 30 s po pravilu i konačnim spoljnim limitom. OSS 1.190.0 je poslednja stvarno zabeležena CI verzija, sada eksplicitno pinovana radi ponovljivosti; originalne core/full komande, severity, scope i globalni limiti nisu suženi. Metadata u security/output10-semgrep-pins.json vezuje ID, reviziju jQTn54Y/9lT4bG4, sirovi SHA-256 i SHA-256 stvarno učitanog objekta. Tela licenciranih pravila se ne verzionišu niti upload-uju. Ovo ne dokazuje identitet istorijske registry revizije.

Prolaz zahteva exit 0, obe konkretne izvršene rule ID vrednosti, ceo broj bajtova api.py, OSS engine, pozitivno vreme rada i nula findings/errors/skipped_rules. Sam zbir 0 findings nije dokaz. Originalni sken ostaje obavezan; dopunski sken ne pretvara njegov pad u uspeh.

Nakon dokazane kvalifikacije PATH-a, lokalni standardni vendor console/OSS1.190.0 zaista je završio oba pravila, svako jednom u kvalifikovanom procesu, nad svih415808 bajtova api.py: oba exit0/0findings/0errors/0skip, bez timeout-a. E-versioned-qualified/manifest.json čuva aktuelni program6be/treeD1, native hash, SHA/tree/blob, konfiguraciju i sirovi JSON; subprocess6,315s i system-call6,236s, oba exit0. Raniji neuspešni startup/engine/version pokušaji su zadržani. Ovo je dopunski lokalni dokaz aktuelnih pinovanih pravila, ne istorijske registry revizije ili novi GitHub CI. Novi verzionisani runner je stvarno izvršen na čistom6be checkpoint-u, ne samo unit testiran.

```text
python -m scripts.output10_lab.targeted_semgrep --output <outside-checkout/new-directory>
```

Obe komande upisuju manifest i mašinski čitljiv rezultat. Windows test mora imati LF working bytes identične Git blob-u; ne menja se produkcioni fajl radi skenera. Aktuelni izvršeni rezultati i konačni kandidat navedeni su u VINDEX_WAR_ROOM_03_FINAL.md i FINAL.json; udaljeni CI ostaje NOT_RUN.

## Obavezno izvršavanje u CI

Pregled je uhvatio još jedan stvarni runner defekt pre push-a: Semgrep1.190.0 odbija `python -m semgrep` sa exit2 bez skeniranja. Originalni E-targeted log i dve nove RED regresije su sačuvani. Helper sada zahteva stvarni instalirani console executable iz istog Python okruženja; i verziju i scan poziva preko njega. Native console fallback je zatim zatečen kako bira globalni1.171.0; ta proba je pravilno odbijena. Poseban PATH RED potvrđuje uzrok. Owned scripts/core putanje zato prethode globalnom PATH-u, uz zasebnu metadata/CLI/core proveru. Core1.190.0, oba originalna pravila, hash-evi i svi limiti ostaju isti. Nedostajući executable ili druga verzija je izričit FAIL. Početna Windows certificate-store i RPC inicijalizacija ostaju sačuvani negativni dokazi; neuspešna inicijalizacija nije skeniranje ili pokrivenost.

named_ci.py iz JUnit-a tekućeg posla zahteva sva četiri PG node-a, sve nove kontrolne module i u production suite-u kritični Bojan node. Missing/duplicate/skipped/failure/error je FAIL. Nema novog SKIP/XFAIL, retries ili continue-on-error u ovim obaveznim koracima. Novi full-range i oba targeted skena su blokirajući koraci u postojećim poslovima; broj redovnih poslova ostaje 12. Postojeći informativni full skeneri ne postaju tvrdnja o nula nalaza.

Referentni izvori: [Pillow vendor](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9), [release plan](https://github.com/python-pillow/Pillow/issues/10276), [PyPI Pillow](https://pypi.org/pypi/Pillow/json), [PyPI pypdf](https://pypi.org/pypi/pypdf/json), [pypdf advisory](https://github.com/advisories/GHSA-vqxw-h576-rg95).
