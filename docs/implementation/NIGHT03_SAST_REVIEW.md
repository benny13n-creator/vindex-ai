# NIGHT03 — pregled stvarno izvršene SAST delte

24.12.2026 UTC, aktuelni program6bece5aac1a855d17453f71459fc1dff5935947b, tree d1c173b42121cc07775cac4eb4a548bb1a7b8728. Novi full izveštaji su E-root-sast/semgrep.json i E-root-bandit-ci-scope/report.json; E-QUALIFIED-SAST.json poredi stvarne identitete pogodaka sa37d. Ispod je očuvan prvobitni pregled37d prema bd7; nije preimenovan u novo izvršavanje.

## Semgrep

OSS 1.190.0, isti native engine i isti zamrznuti tekući zvanični `p/security-audit` i `p/python` paketi za obe strane, ceo postojeći full scope sa istim exclusions. Serijski lokalni raspored `-j 1` ne menja pravila, severity ili timeout. Baseline 61 nalaz / 2.651 fajl / exit 0; kandidat 63 / 2.663 / exit 0; oba bez grešaka. Precizno poređenje koristi stvarne Git bajtove pogodaka, ne redigovani `lines` placeholder: dva nova, nijedan nestao. Aktuelni kandidatski zbir je 15 ERROR i 48 WARNING. Tela pravila nisu verzionisana ili uploadovana; privatne privremene konfiguracije su uklonjene. Identiteti, revizije i hash-evi ostaju u manifestu. Ovo ne dokazuje istorijsku reviziju registry paketa.

| Novi nalaz | Pregled stvarnog toka | Odluka |
|---|---|---|
| ERROR `dangerous-subprocess-use-tainted-env-args`, `scripts/output10_lab/full_secret_scan.py:76`, `command` | `subprocess.run` dobija listu argv bez shell-a. Zvanični izvršni fajl mora proći fiksni content hash i verziju. Base/head su puna 40-hex SHA imena sa proverom Git objekata; CI dodatno proverava stvarni checkout, PR merge ref, roditelje i poreklo. Lokalni override je odbijen u CI. Izlaz je apsolutan i van izvora; workflow daje sopstveni RUNNER_TEMP. Nema sadržaja spisa ili modela u argumentima. | Pregledan nalaz ograničenog LAB alata, bez dokazane command injection putanje u ovom ugovoru. Nalaz ostaje vidljiv; nema suppressions ili promene pravila. `shlex.quote` nije korekcija argv poziva bez shell-a. |
| WARNING `dynamic-urllib-use-detected`, `scripts/output10_lab/targeted_semgrep.py:62` | URL dolazi samo iz pregledanog verzionisanog pin fajla sa zvaničnim HTTPS odredištem. Nema korisničkog URL ulaza; proveravaju se konačno poreklo, sirovi SHA-256, loaded rule SHA-256, ID i revizija. Nije produktni endpoint za preuzimanje proizvoljnog URL-a. | Pregledan LAB download, bez dokazane proizvoljne lokalne datoteke/SSRF u deklarisanom toku. Nalaz ostaje vidljiv, bez allowlist-a za skener. |

Odvojeno izvršeni dopunski scan nad **celim api.py (415.808 bajtova)** završio je oba ranije timeout pravila, revizije jQTn54Y i 9lT4bG4: po jedan kvalifikovan scan, limit 30 s, exit 0, nula findings/errors/skipped, 6,315 s i 6,236 s na6be. `E-versioned-qualified/manifest.json` vezuje stvarni SHA/tree/blob, pravila i native engine. Raniji module-entrypoint, pogrešan globalni PATH fallback, certificate/RPC startup FAIL-ovi ostaju sačuvani; nisu proglašeni pokrivenošću. Supplemental PASS ne briše raniji CI timeout i ne zamenjuje sledeći core CI.

## Bandit

Bandit 1.9.4, ceo postojeći full scope: 2.097 nalaza (2.018 LOW / 68 MEDIUM / 11 HIGH), bez tool grešaka. Prethodni CI je imao 2.073. Pregledana delta je +24: 23 LOW i jedan MEDIUM B310 na kontrolisanom rule download-u; nula novih HIGH. Jedanaest postojećih HIGH ostaje otvoreno u informativnom izveštaju, bez tvrdnje da su svi otklonjeni. Postojeći HIGH/HIGH-confidence blokirajući kriterijum nije menjan.

Izvedeni pregled stvarno izvršenih full izveštaja za 316 postojećih core putanja nalazi nula Semgrep ERROR i nula Bandit HIGH/HIGH-confidence u tom scope-u. To je lokalni pregled tih izveštaja, **nije izvršen novi GitHub core posao**. Svi postojeći core/full poslovi ostaju obavezni pri sledećem odobrenom krugu. Dependency audit i upstream Pillow/pypdf blokade time nisu sanirani.

## Aktuelni6be — zasebni izvršni dokazi

Semgrep OSS1.190.0 ponovo je stvarno analizirao ceo isti full scope:2.663fajla/63nalaza/0grešaka/exit0,177,970s. Poređenje Git bajtova svih pogodaka sa37d daje isti skup, bez novih ili nestalih Semgrep nalaza. Zamrznuti zvanični config SHA-256 ostaju ad8026f1e25f3150466cd2c1c0097dac8e0c099c5118d7dcd0eed28cbc0e4bcf i fe02c5825aed72db1cfd630f1c58c58e11ce12ab95fcaf92c98c90c81d908b76.

Prvi kombinovani wrapper ostao je FAIL jer izabrani app311venv nema Bandit modul. To nije neuspeh prethodno završenog Semgrep procesa. Postojeći Bandit1.9.4 pokrenut je zasebno. Prva zasebna komanda imala je pogrešan Windows oblik exclusions i obuhvatila i testove:29.659nalaza,0toolgrešaka,exit1; ceo širi izveštaj ostaje u E-root-bandit, nije zamenjen. Korekcija koristi native dot-relative putanje istih workflow exclusions, bez menjanja workflow-a ili scope-a: E-root-bandit-ci-scope ima2.097nalaza/2.018LOW/68MEDIUM/11HIGH/0toolgrešaka/exit1 zbog informativnih nalaza.

Tačno jedan stari B105 LOW pogodak u named_ci.py ima nov okolni code context jer je zahtevani broj PG-contract testova1→5. Isti rule/file/severity/confidence/issue ostaje vidljiv; E-QUALIFIED-SAST.json čuva oba konteksta i proverava samo ovu konkretnu zamenu. Nema novog HIGH ili drugog nerazjašnjenog pogodka; ne tvrdi se da se svi raw izveštaji podudaraju bajt-po-bajt.

Core scope readback aktuelnih punih izveštaja: Semgrep ERROR0, Bandit HIGH/HIGH-confidence0. To je lokalni izveštaj, ne nov remote core CI ili nula globalnih nalaza. Završni predajni commit dobija zasebni supplemental scan svih celih promenjenih Markdown i EOF-only Python fajlova sa istim paketima, uz poređenje stvarnih pogodaka sa6be; njegov stvarni ishod i source vezuje FINAL.json.
