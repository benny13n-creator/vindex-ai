# NIGHT03 — komande i preduslovi

Ne ponavljati kompletne suite ili native probe bez promene relevantnog ulaza. Ovo su komande korišćene za kvalifikaciju i buduću reprodukciju. Samo postojeći lokalni projektni Python3.11/3.13, Node/Chromium i postojeći PostgreSQL17 binarni fajlovi; bez produkcionog `.env`, kredencijala ili neidentifikovane baze. Svaki `--output` je novi prazan direktorijum van checkout-a. Manifesti beleže stvarni Git SHA/tree/patch i cleanup.

## Fokusirani paket i stvarni native PG

Iz korena izolovanog checkout-a, u kvalifikovanom projektnom okruženju:

```text
python -X utf8 -B -m scripts.output10_lab.check --output <new-outside-dir> --tokenizer-cache <existing-public-tokenizer-cache>
python -X utf8 -B -m scripts.output10_lab.entitlement_pg --output <new-outside-dir>
python -X utf8 -B -m scripts.output10_lab.legacy_invoice --output <new-outside-dir> --browser-python <existing-browser-python>
python -X utf8 -B -m scripts.output10_lab.invoice --output <new-outside-dir>
python -X utf8 -B -m scripts.output10_lab.restore --output <new-outside-dir>
python -X utf8 -B -m scripts.output10_lab.rounding --output <new-outside-dir>
```

Ne koristiti `python -m scripts.output10_lab.rounding_reports` kao test: nema CLI i exit0 ne znači izvršenje. Stvarna provera izveštaja je embedded korak poslednje komande i mora imati manifest.reports sa sačuvanim identitetima i iznosima. Native Auth i SQL HTTP adapteri su dvojnici, ne GoTrue/PostgREST.

## Puni lokalni prolaz koji je stvarno izvršen

Postojeći izolovani `qualification_v3.py` je sačuvan u `night-01-scan-intake/output10-evidence/finance-integration-20261223`, SHA-256 `c5ddd49c831a2e0a6468061bd101509e2dd4633381d43afcb1602b7ec4206197`. Poziv sa čistim LF checkout-om6be; prethodni37d puni prolazi čuvaju se odvojeno i nisu ponovljeni bez razloga (novi root-bootstrap preduslov zahteva novu kvalifikaciju):

```text
<qualified-python> -X utf8 -B <saved-qualification_v3.py> --root <night-03/a-qualified-root> --out <new-outside-dir> --full-lab
```

Harness beleži stvarni izvršni identitet, tačan pytest argv, seed1354654572, runtime packages, guard i zaseban JUnit/nodes/result/cleanup. Čuva dva sopstvena privremena klastera na55432/55433; ne izvršavati dva ovakva prolaza paralelno. Potrebni postojeći testni binarni fajlovi, loopback i pravo pokretanja sopstvenog initdb-a; nedostupnost nije dozvola za produkcionu bazu. Network guard nije globalni OS firewall i njegova granica je u result.json. Startup `-X utf8` je obavezan na ovom Windows hostu; kasno menjanje PYTHONUTF8 u već pokrenutom procesu ne popravlja default codec.

Potvrda obaveznih izvršenih node-ova nad istim JUnit-om:

```text
python -X utf8 -B -m scripts.output10_lab.named_ci <actual-current-job-junit.xml>
```

`--production` se dodaje samo u stvarnom production-runtime poslu koji ima pravi OCR preduslov; lokalni standardni PASS nije zamena za taj node.

## Bezbednosna pokrivenost

```text
python -X utf8 -B -m scripts.output10_lab.full_secret_scan --base 139d5e22003c68c4dc7c7c23b29dc5b20ec605d0 --head <actual-full-head> --gitleaks <hash-verified-8.30.1-binary> --output <new-outside-dir>
python -X utf8 -B -m scripts.output10_lab.targeted_semgrep --output <new-outside-dir>
python -m pip_audit --local --strict --ignore-vuln PYSEC-2026-1325 --ignore-vuln CVE-2026-85394 --format=json --output=<new-outside-file>
python security/izuzeci_ranjivosti.py
```

Poslednja dva ID-a su postojeći tačno ograničeni izuzeci, nisu novo odobrenje ili način zatvaranja Pillow/pypdf kapije. Auditor2.10.1 i sva stvarno instalirana okruženja ostaju u obuhvatu. Samo zvanični indeksi/artefakti; default instalacija preko postojećeg scripts/install_dependencies.py, bez native orjson-a ili skrivanja Pillow-a. Supplemental Semgrep zahteva postojeći provereni1.190.0 i cela dva pinovana pravila; bez menjanja timeout-a ili istorijske provenance tvrdnje.

## Pravi servisni ciklusi — još NOT_RUN na novom kandidatu

Tačan budući Ubuntu posao i source/cost preflight su u [NIGHT03_CI_HANDOFF.md](NIGHT03_CI_HANDOFF.md). Ne pokretati udaljeno bez odobrenja konačnog SHA-a. Oba ciklusa moraju imati svoj GoTrue/PostgREST/PG/RLS/Storage/API/OCR/V2, sačuvani rezultat svakog named koraka i cleanup; standardni model/vector/Google adapteri ostaju izričite LAB zamene. Compose OAuth no-send nije obećanje da Google scope zabranjuje slanje.

Za kratku ručnu fixture probu koristiti aktuelnu komandu iz [Bojanovog vodiča](NIGHT01_OUTPUT10_BOJAN_GUIDE.md), bez odgovora iz kontrolne rubrike. Nema stvarnog Gmaila ili automatskog stručnog prihvata.
