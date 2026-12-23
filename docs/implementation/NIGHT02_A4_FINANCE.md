# A4 — sačuvani identitet i otvorena računovodstvena odluka

50 izvršnih/testnih fajlova u A3-A5-TRANSFER.json jednaki su prethodnom kandidatu.
Fixture vraća ID stvarno objavljenog kataloga; validacija završava pre update
stabilnog rečnika. Nema dodavanja reda u assertion. Prethodni main/RED/GREEN,
replay i rollback važe na istom fixture-u. Native40/40 i14 finansijskih faza ostaju
imenovani dokazi svog execution SHA-a; Auth/SQL transport su dvojnici. Ordinary,
PRF, konverzija, recurring i #10 dele dokazano SQL zaključavanje/numeraciju.

Rounding izvorni mehanizam i osam ranijih graničnih slučajeva su u
[prethodnom predlogu](NIGHT01_OUTPUT10_ROUNDING_PROPOSAL.md). Nova read-only komanda
`python -m scripts.output10_lab.rounding_review --output <owned-json>` izvršava
stvarnu AST funkciju recurring kalkulatora i nezavisni Decimal model (prec38),
bez aplikacionog importa, finansijskih upisa ili promene globalnog context-a.

| Neto / stopa | Numeric zbir HALF_UP net/VAT/gross=payable | Recurring float | Alternativa |
| --- | --- | --- | --- |
| 0.05 /10% |0.05/0.01/0.06|0.05/0.01/0.06|HALF_EVEN zbir:0.05/0.00/0.05|
| 0.15 /10% |0.15/0.02/0.17|0.15/0.01/0.16|HALF_EVEN zbir:0.15/0.02/0.17|
| 0.05+0.05 /10% |0.10/0.01/0.11|0.10/0.01/0.11|HALF_UP po stavci:0.10/0.02/0.12|
| 0.45 /10% |0.45/0.05/0.50|0.45/0.04/0.49|HALF_EVEN zbir:0.45/0.04/0.49|
| 100+12.34 /10% |112.34/11.23/123.57|isto|Poreski tretman troška nije utvrđen ovim primerom.|
| 0.15 /0% |0.15/0.00/0.15|isto|Nema popusta u postojećem API-ju.|
| 2000.75 /20% |2000.75/400.15/2400.90|isto|Nema dokaza stručne valjanosti stope.|

Ordinary/proforma/#10 koriste numeric round jednom na zbiru; recurring Python
float round. Konverzija zadržava već sačuvane iznose. PDF/izveštaj prikazuju zapis,
nisu alternativni kalkulatori. API ordinary stopa0–100 nije dokaz poreske
dozvoljenosti svake stope. Različite poreske grupe/popust nisu novi izmišljeni input.

**Jedino pitanje za ovlašćenog računovođu:** Da li budući ordinary/proforma/
recurring obračun zaokružuje osnovicu i PDV na dve decimale po pojedinačnoj stavci
ili jednom po zbiru iste stope, kojim pravilom za tačnu polovinu (HALF_UP ili
HALF_EVEN), i kako se pre tog koraka uključuju odobreni troškovi/popusti?

Dok odgovor ne postoji: PASS_READONLY_TECHNICAL_TRACE, ROUNDING_POLICY_PENDING;
nijedna alternativa nije izabrana, nijedna stara faktura nije menjana.
