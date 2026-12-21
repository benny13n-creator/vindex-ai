# NIGHT-01 D2 — pripremljeni slučajevi i zatečeno ponašanje

D2 je **priprema testova i snimak postojećeg ponašanja**, prema izvornom
osnivačevom nalogu, ne implementacija nove funkcionalne faze #9–10. Osnovica
je main `9a79394e94a0d9bdb61b8d5c578ae05d4dbe5b7c`, tree
`314383e8932234ffec0910e65de79d46ee105867`. Prethodna radna kopija/grana i svi
RED dokazi ostaju očuvani. Rad je u `night-01-scan-intake/d2-repository`, grana
`codex/night01-d2-local-20261221`. Završni SHA/tree i otisci testiranih fajlova
su u sestrinskom `evidence/D2-LOCAL-PACKAGE.json`.

B4 je prethodno zatvoren stvarnim CI servisnim tokom
[50861309286](https://github.com/benny13n-creator/vindex-ai/actions/runs/50861309286),
uz cleanup. PR133/main imaju isti programski tree. To nije dokaz da novi D2
finansijski/Gmail/arhivski tok koristi te stvarne servise. Njegov kod/šema i
raniji S12/S13 prihvati nisu menjani ili ponavljani.

## Nezavisni ulaz i putanja

`tests/fixtures/night01/d2_expectations.json` prethodi izvršenju i nije generisan
iz izlaza aplikacije: isti sintetički predmet, original.txt, sačuvan nacrt,
memorandum, stari/novi datum ročišta i eksplicitan iznos 1200.50 RSD/0% PDV.
Poseban predmet istog vlasnika i tuđ predmet imaju nezavisne identitete.
Sačuvan nacrt je početno stanje za test izvoza, ne tvrdnja da ga je izradio model.

`tests/night01_d2_probe.py` poziva postojeći `api.app` preko TestClient ASGI
transporta. Auth/Supabase/Storage su postojeći `postavi_solo` dvojnici.
Ne poziva interne writer-e umesto HTTP ruta i ne mockuje kalendarski loader:

| Granica | Postojeća putanja | Opaženi ishod |
| --- | --- | --- |
| Odlaganje | POST/PATCH/GET `/api/rocista`, GET `/api/kalendar/pregled`; `email_notif._dogadjaji` | Stari red ostaje odložen i ima prethodnu/novu audit odluku; jedan novi zakazan red u istom predmetu; podsetnički izvor bira samo novi. Kalendar prikazuje i označenu istoriju. |
| Word na memorandumu | POST `/api/staging/{id}/docx`, `drafting._firma_za_zaglavlje` | HTTP200; sačuvan tekst i centriran memorandum na početku tela DOCX-a. To je postojeći raspored proizvoda, ne nužno `word/header*.xml`. Sam izvoz ne menja nacrt niti stvara naplatu. |
| Obračun/faktura | POST `/billing/entries`, POST `/billing/faktura`, GET `/billing/faktura/{id}/pdf` | Eksplicitni sintetički upis, jedna stavka/jedna faktura **nacrt**, 1200.50 RSD, isti predmet. Iznos proverava Decimal nad redom i stvarni tekst PDF-a. Nema izdavanja, plaćanja, SEF-a ni slanja. |
| Gmail nacrt/prilog | Inventar stvarnih mailbox ruta i `shared/mailbox_security.py:GMAIL_SCOPE` | NOT_RUN. Nije pronađen writer nacrta/priloga; postojeći grant je `gmail.readonly`. Ne traži se širi scope niti otvara pravi Gmail. |
| Ceo spis/originali | GET `/api/export/complete`, stvarni ZIP sadržaj | FAIL za budući #10: 9 metadata/README članova, originalnih bajtova nema. Prisutan je i drugi predmet istog vlasnika. Postojeći GDPR izvoz nije izvoz jednog spisa. Tuđ korisnik nije uključen; original u Storage dvojniku nije promenjen. |

## Replay i restart — odvojene tvrdnje

Tri sveža Python procesa čitaju JSON snapshot **testnog repository dvojnika**.
Isti draft/entry/invoice/hearing identiteti, tekst, napomene i iznos ostaju.
To dokazuje prekid procesne memorije ovog harness-a, **ne PostgreSQL crash,
GoTrue/PostgREST, stvarni korisnički browser ili produkcionu trajnost**.

V2 `api.js::send` šalje Idempotency-Key. Taj postojeći middleware za ročište,
stavku i fakturu ostaje stvaran; samo njegov repository transport je dvojnik.
Ponavljanje istog ključa vraća HTTP200/idempotent-replayed=true i isti ID,
uključujući svež proces i deterministički sat +60 sekundi. Ponovljena faktura
bez ključa dobija postojeći HTTP409 i ostaje jedan nacrt. Nema promene politike.

Odvojena **legacy proba bez ključa** nakon +60 sekundi pravi dva zakazana
ročišta. `routers/rocista.py` dokumentovano koristi prozor od 30 sekundi za tu
putanju; dokaz nije tvrdnja da regularni V2 mrežni replay duplira ročište.
Nije prećutno uveden novi poslovni ključ niti popravljena funkcionalna faza.

Posle svakog procesa sačuvani su report.json, synthetic-state.json, DOCX, PDF i
trenutni ZIP. Nikakvi produkcioni tokeni/pristupi nisu korišćeni. Fiksni ključ
enkripcije u child harness-u je javni sintetički fixture, radi istog replay-a
posle restarta; ne menja enkripcioni kod ili produkcioni ključ.

## Provere i statusi

- Novi baseline paket: 8 testova, bez SKIP/XFAIL. Šest negativnih kontrola
  hvata nedostajući/dupliran zapis, pogrešan predmet/iznos/status i izmenjen nacrt.
- Pogođeni postojeći regresioni moduli: audit ročišta, raspored podsetnika,
  N5 i integritet izvoza; zajedno sa prvim D2 paketom **59 PASS**, exit0.
  Poslednja dopuna razdvaja keyed V2 od unkeyed legacy replay-a i dobija novi
  ciljani dokaz. Konačni log/izvršni identitet vodi isti privatni manifest.
- Poseban strogi `tests/night01_d2_assess.py` čuva FAIL/NOT_RUN/BLOCKED za
  nezatvorene zahteve i vraća **exit1**. Zeleni test karakterizacije nije
  zelen prihvat #9–10. Nema required skip/xfail niti slabljenja starih testova.
- Pokušaji fixture-a sa ne-UUID identitetom, date/set JSON serijalizacijom i
  pogrešnim merenjem Word zaglavlja su sačuvani. Nisu proglašeni produkcionim
  kvarovima; popravljena je samo sonda. Kalendarski interval proverava stvarni
  javni query alias `do`, uz tačno očekivane obe granice intervala.

### Ponovljive lokalne komande

Preduslovi: postojeći Python3.11 sa repozitorijumskim zavisnostima i postojeći
javni tokenizer cache. Bez pip/npm preuzimanja. Ovaj Windows host nema potvrđen
Docker/GoTrue/PostgREST target; ne bira se nepoznata baza.

U ovom worktree-u, postojeći sesijski offline wrapper (kopija ranije odobrenog
wrapper-a sa promenjenom samo putanjom repository-ja):

```powershell
$env:NIGHT01_D2_EVIDENCE = Join-Path (Resolve-Path ../evidence).Path 'D2-NOVO-IZVRSENJE'
& 'C:/Users/Benny/miniconda3/envs/vindex_py311/python.exe' -X utf8 ../run_d2_offline_checks.py --analytics-double -q tests/test_night01_d2.py --tb=short
& 'C:/Users/Benny/miniconda3/envs/vindex_py311/python.exe' -X utf8 -m tests.night01_d2_assess $env:NIGHT01_D2_EVIDENCE
```

Koristi nov direktorijum; postojeći se odbija, ne resetuje. Druga komanda
očekivano vraća exit1 dok su kanonske praznine otvorene. Na podržanom Linux
testnom hostu ista nova baterija koristi `python -m pytest -p
tests.beni_night.offline -q tests/test_night01_d2.py`, uz postojeći cache.
To nije odobrenje CI-ja niti tvrdnja da je Linux D2 sada izvršen.

## Šta ostaje otvoreno

| Stavka | Status / najmanji naredni rad |
| --- | --- |
| Jedinstven pregled obaveza sa izabranim vremenom podsetnika | NOT_RUN za pun #9. Proveren je odabrani kalendarski/podsetnički izvor i postojeći pragovi; dnevni cron 08:00 UTC nije lični izbor vremena niti dokaz dostave. Potreban uski ugovor na postojećoj listi. |
| Gmail nacrt sa prilogom | NOT_RUN / writer nije pronađen. Zaseban obuhvat prava i kontrolisanog draft upisa, bez slanja; CONNECT_ONLY/readonly nisu odobrenje za to. |
| Ceo spis sa originalima | FAIL. Zasebna nadogradnja postojećeg export domena: jedan predmet, potpun manifest originala, aktuelna prava i provereni bajtovi. GDPR metadata ugovor sačuvati. |
| Legacy ponavljanje nakon prozora | FAIL_SCOPED bez ključa. Definisati prihvatljiv zahtev/event identitet; V2 isti ključ već prolazi. Ne spajati stvarno novi događaj po datumu/sadržaju. |
| Celovit novi servisni/browser D2 | BLOCKED lokalno: nema potvrđenog Docker/GoTrue/PostgREST targeta. Postojeći Ubuntu B4 LAB je kandidat za buduće posebno odobreno proširenje, bez novih resursa. |
| Model/pravnik/P/poverljivi spisi | NOT_RUN; ranije tvrde granice sačuvane. |

**D2_PREPARATION_PASS_LOCAL_SCOPED**: popis i baseline postoje. **#9/#10 nisu
prihvaćeni u celini**, nema release/aktivacionog GO. D2 ne otvara novi sprint.
Nema promene poslovnog koda, šeme, workflow-a, konfiguracije ili naplate.
Nema push-a, udaljenog CI-ja, merge-a, deploy-a, novih servisa ili dodatnog troška.
