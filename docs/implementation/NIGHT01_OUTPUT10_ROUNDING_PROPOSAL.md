# #10 — ROUNDING_POLICY_PENDING, predlog za stručni pregled

Ovo je tehnički predlog, ne odobrena računovodstvena/poreska politika, migracija ili implementacija novog poslovnog kalkulatora. Nijedna stara faktura ili aplikaciona funkcija nije menjana ovom etapom. Osnova je 0e72f594 / program ec1eae9c; poslovni blobovi ostaju isti i posle LAB korekcije b93d2f83.

## Tačan mehanizam i pozivaoci

| Putanja | Računanje / pozivalac | Kontekst |
|---|---|---|
| Ordinary i proforma | routers/billing.py:678–697 → shared/billing_invoice.py:78–85 → billing_invoice_atomic; migrations/179_billing_atomic_recovery.sql:98–100 | Sabira sačuvane NUMERIC(12,2) stavke u numeric, zatim base=round(sum,2); vat=round(base*rate/100,2); total=base+vat. is_proforma menja numeraciju/tip, ne ovu matematiku. |
| #10 | matter_invoice_atomic u174:148 i efektivna kasnija definicija u179:399 | Ista numeric formula; postojeće posebne provere pozitivne osnovice, odobrenja, prava i rate ostaju zasebne. |
| Recurring | routers/recurring.py:325/394 → shared/billing_recurring.py:22–28 → routers/recurring.py:104–121 → billing_recurring_atomic,179:224–231 | neto=float(template.iznos_rsd); stopa=float(...); vat=round(neto*stopa/100,2); base=round(neto,2); total=round(neto+vat,2). SQL proverava izvor/veze/snapshot i čuva taj trusted quote; ne preračunava vat. |
| Konverzija proforme | shared/billing_invoice.py:103–113 → billing_invoice_convert,179:134–160 | Menja broj/tip/datume/status; sačuvani novčani iznosi se ne računaju ponovo. |
| Stari main ordinary | main 139d5e22:routers/billing.py::faktura_create | sum(float(entry)); round(base*rate/100,2); total=base+vat. Nije ponovo izvršen neatomarni writer; poredi se njegov izvorni algoritam. |
| PDF/V2/izveštaj | _generate_pdf i postojeći reader-i | Prikazuju sačuvane iznose; ne smeju postati novi autoritativni VAT kalkulator. N6 CSV prikazuje neto radne stavke, client report bruto fakture. |

Python round nad float-om nije Decimal.quantize. Za najbliže tačno predstavljivo izjednačenje bira se parna vrednost, ali ovde je ulaz već binarno pomeren. Na oba postojeća interpretera ambient Decimal context je prec=28 / ROUND_HALF_EVEN; recurring ga ne koristi. Decimal(str(body.pdv_stopa)) u shared/billing_invoice.py:24 samo prenosi stopu kao decimalni string; ne zaokružuje porez i ne bira ovu razliku.

Za osnovicu 0.15 i stopu 10, trenutni float izraz daje tačno:
`0.01499999999999999944488848768742172978818416595458984375`.
Zato vraća 0.01, a exact numeric 0.015 vraća 0.02. Za 0.45/10% float je 0.04499999999999999833466546306226518936455249786376953125 i vraća 0.04. Kod zbirne float osnovice 0.05+0.10 porez je 0.0150000000000000029143354396410359186120331287384033203125, pa stari ordinary daje 0.02 dok recurring template 0.15 daje 0.01. Nije pronađena nova poreska stavka ili popust koji bi objasnili razliku.

PostgreSQL [numeric round](https://www.postgresql.org/docs/17/functions-math.html) za izjednačenje bira udaljavanje od nule. Na pozitivnim ovim primerima to odgovara Decimal ROUND_HALF_UP, ne opštoj tvrdnji da je svaki float razlaz samo HALF_EVEN.

## Jedna predložena kanonska funkcija, bez paralelnih računanja

Predlog za odobrenje je **TOTAL_NUMERIC_HALF_UP_V1**, jer zadržava već dokazanu numeric matematiku lokalnog SQL kandidata ordinary/proforma/#10 i uklanja binarnu razliku recurring-a. Nije izabrana niti uključena kao poslovna politika. Alternativa HALF_EVEN je isključivo prikazana za stručni pregled; ne predlaže se različit mode po writer-u.

Minimalni budući ugovor:
`billing_totals_v1(approved_amounts numeric[], approved_rate numeric) -> (base_rsd numeric, vat_rsd numeric, total_rsd numeric, calculation_version text)`.

Skica jezgra, **neprimenjeni tekst**:

```sql
-- Caller validates/locks the authoritative source and its existing rights.
WITH basis AS (
  SELECT round(sum(amount), 2) AS base
  FROM unnest(approved_amounts) AS amount
), taxed AS (
  SELECT base, round(base * approved_rate / 100, 2) AS vat FROM basis
)
SELECT base, vat, base + vat, 'TOTAL_NUMERIC_HALF_UP_V1'::text
FROM taxed;
```

- Samo postojeći transakcioni writer-i zovu ovu čistu funkciju nad zaključanim kanonskim izvorom: ordinary/proforma nad izabranim sačuvanim stavkama, recurring nad jednom sačuvanom template osnovicom, #10 nad svojim dozvoljenim skupom. Ne uvodi se novi writer, tarifa, pravo ili direktan klijentski quote.
- Zadržati postojeće caller provere: finite vrednosti, potpun neprazan skup, pripadnost/prava, granice iznosa/rate i posebne #10 uslove. Ne izjednačavati njihove različite admission ugovore usput.
- To je VAT jednom na zbiru jedne postojeće grupe sa jednom odobrenom stopom. Izbor obračuna po stavci, više poreskih grupa, refundacija troška ili popust nisu ovim izmišljeni ili odobreni.
- Funkcija se verzioniše u novoj pregledanoj neprimenjenoj migraciji tek posle odluke i provere zauzetih brojeva; ne prepisivati174/179. Predložena je INVOKER/pure numeric funkcija sa minimalnim ACL-om, bez tabela i globalnog RBAC proširenja.
- UI preview i konačni upis čitaju isti server quote/verziju; ne računaju VAT ponovo u JS/Pythonu. Izvor/policy revizija u snapshot-u sprečava odobravanje zastarelog pregleda.
- Proforma konverzija i tačan replay zadržavaju ranije sačuvane iznose. Nema masovnog preračunavanja, backfill-a, izmene starih faktura ili novog izdanja pod starom namerom.

Privatni poredbni Decimal model koristi explicit localcontext(prec=38, rounding=...) i quantize 0.01. Prec38 je dovoljan za ovih osam zamrznutih primera; nije novi globalni context ili tvrdnja o svim neograničenim ulazima. Model proverava postojeći oracle i stvarnu AST funkciju _build_faktura_row bez import-a provajdera. Ne zamenjuje autoritativni PG.

## Granične vrednosti: porez / ukupno RSD

| Osnovica/stopa | Postojeći numeric ordinary/proforma | Postojeći recurring | Predlog HALF_UP | Poređenje exact HALF_EVEN |
|---|---|---|---|---|
|2000.75/20%|400.15/2400.90|400.15/2400.90|400.15/2400.90|400.15/2400.90|
|0.15/10%|0.02/0.17|0.01/0.16|0.02/0.17|0.02/0.17|
|0.45/10%|0.05/0.50|0.04/0.49|0.05/0.50|0.04/0.49|
|0.05+0.10/10%|0.02/0.17|0.01/0.16|0.02/0.17|0.02/0.17|
|0.15/0%|0.00/0.15|0.00/0.15|0.00/0.15|0.00/0.15|
|100+12.34/10%|11.23/123.57|11.23/123.57|11.23/123.57|11.23/123.57|
|0.01/50%|0.01/0.02|0.01/0.02|0.01/0.02|0.00/0.01|
|99999.99+0.01/20%|20000.00/120000.00|20000.00/120000.00|20000.00/120000.00|20000.00/120000.00|

FLOAT nije prihvatljiva oznaka računovodstvene politike: isti decimalni zbir može dati različit binarni međurezultat zbog grupisanja. Potrebna stručna odluka obuhvata tačan mode, grupisanje poreske osnovice, troškove/popuste ako se kasnije uvode i pravilo buduće primene. Predlog sam nije dokaz pravne/poreske valjanosti.

Dokazi su ROUNDING-TRACE-311.json i ROUNDING-TRACE-313.json u privatnom final-service-gate-20261223: verzije, exact binary vrednosti, trenutni context, stvarni source blobovi/linije i osam slučajeva. Obe komande exit 0 znače izvršeno poređenje, **ne PASS politike**. Trajni iznosi/PDF/report/V2 proba iz prethodne etape ostaje očuvana na svojim izvorima; nije ponavljana.

**ROUNDING_POLICY_PENDING.** Nema poslovne izmene, poreskog saveta ili finansijskog upisa u ovoj etapi.
