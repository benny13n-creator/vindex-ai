# NIGHT03 — pripremljeni jedinstveni CI i rollout paket

Ovo je lokalna predaja za odobrenje tačnog konačnog SHA-a; ništa nije pushovano ili izvršeno na Actions-u ovom etapom. Poslednji odobreni CI bd7a144b / abe0b940 je istorijski 10 SUCCESS / 2 FAIL, ne dokaz novog programa.

| Postojeći workflow | Obavezni stvarni poslovi na istom PR merge checkout-u |
|---|---|
| tests.yml | pytest Python 3.11; pytest Python 3.13, sa novim named-JUnit oracle-om |
| production-runtime.yml | production byte compile; import + puni suite 3.11; production build/import/boot i stvarni OCR |
| security.yml | secret-scan (akcija + puni Git opseg); sast-core; sast-full pregled; semgrep-core (original + oba dopunska pravila); semgrep-full pregled; dependency-scan |
| night01-output10.yml | output10-real-services, dva potpuno čista ciklusa + cleanup/verdict |

Ukupno 12. Svi moraju stvarno izvršiti konkretne provere na istom checkout SHA/tree-u i potvrđenim base/head roditeljima. Stari 10 SUCCESS, SKIPPED, lokalni native transport i workflow sa druge grane nisu zamena. Service branch/repo uslov je očuvan: codex/night01-output10-local-20261221 u benny13n-creator/vindex-ai. Ne pushovati lokalnu night03 granu i prihvatiti preskočen posao.

Service fixture daje samo designated synthetic owner-u postojeći minimalni Professional plan i bounded lokalne kredite. Model i Google adapter su deklarisani lokalni dvojnici. GoTrue/PostgREST/PG17/RLS/Storage/OCR/API/V2 moraju zaista raditi. Basic/foreign/revoked/expired/disabled probe, sačuvan nacrt iz ingress-a, identični DOCX bajtovi, jedna faktura posle commit/lost-response/restart/replay, ZIP oracle i nula neželjenog egress-a ostaju obavezni. C1 cleanup pre C2, završni cleanup i svaki named step su deo verdict-a, ne opcioni prilozi.

Lokalni Docker read-only probe nije dobio odgovor u 8 s. Dva nova prava ciklusa zato su NOT_RUN. Pripremljena nepromenjena Ubuntu 24.04 komanda:

Samo naknadno dostupan Docker na Windowsu ne bi kvalifikovao ovaj tok: postojeći preflight zahteva Linux3.11/nonroot, standardni github-hosted Ubuntu24.04 i stvarni potvrđeni PR merge checkout. Te uslove ne simuliramo environment promenljivama. Potreban je odobren tačan novi head i odgovarajući stvarni Ubuntu CI kontekst. Production full-suite je zaseban root container kontekst, za koji je testni bootstrap pripremljen da koristi postojeći OS postgres nalog; stvarna Linux izvršenja ostaju obavezna.

```text
python -m scripts.output10_lab.services preflight --head <approved-head> --base <actual-base>
python -m scripts.output10_lab.services run --head <approved-head> --base <actual-base>
python -m scripts.output10_lab.services cleanup --head <approved-head> --base <actual-base>
python -m scripts.output10_lab.services verdict --head <approved-head> --base <actual-base>
```

Pre budućeg odobrenja: svež main/head/merge ref, review cele delte, public standard runner i nepromenjen $0 budget/Usage blocked; postojeći Render auto-deploy i previews OFF. Nema novih upload/cache koraka. Lokalni trošak 0 ne predstavlja čitanje računa celog GitHub naloga. Bez potvrde zero-cost uslova nema push-a.

## Budući schema/code rollout — nije odobren niti izvršen

1. Identifikovati cilj, vlasnika, stvarnu šemu i backup; uporediti sirove migracije 174–179 i sve zavisnosti. Zaustaviti sve finansijske writer-e, uključujući recurring/stare procese; zabeležiti neizvesne operacije za ciljano čitanje. Ne koristiti OFF kao dokaz da stare ordinary rute ne pišu.
2. Izvršiti nedestruktivan preflight za postojeće orphan/obračunate stavke bez fakture, istorijske numeracije i duplikate. Izuzetke ručno razrešava ovlašćeni operator; nema automatskog brisanja, backfill-a ili izmene izdatih faktura.
3. Dokaz restore-a postoji isključivo na sintetičkom owned klasteru. Za produkciju su potrebni zaseban backup/restore prihvat, odobren schema/code par i eksplicitno odobrenje SQL-a. Ovaj nalog ne daje ništa od toga.
4. Kanonski redosled 174→175→176→177→178→179 uz postojeće preflight uslove; guard179 i svi writer-i moraju biti kompatibilni pre obnove rada. CODE_OFF bez potrebne 179 bezbedno vraća 503 za ordinary/recurring write; to nije puna funkcionalna kompatibilnost i blokira trenutno izdanje bez odgovarajuće odluke.
5. Proveriti očuvane identitete, brojeve, audit, decimalne iznose i idempotentni readback. Rollback vraća samo odobren kompatibilan code/schema par uz zamrznute writer-e; ne uklanja zakonite fakture ili audit. Restore nije brisanje potvrđenih poslovnih efekata i zahteva odluku operatora.

ROUNDING_POLICY_PENDING (0,17 naspram 0,16), Pillow/pypdf security, pravi Gmail grant/readback i Bojanov stručni prihvat ostaju zasebne kapije. Gmail compose nije no-send OAuth pravo; no-send je ograničenje Vindex adaptera. Ne kontaktirati Bojana ili pokretati OAuth iz ovog paketa.
