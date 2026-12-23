# A3 — ljudski pregled prijema

Programski ingress, UI, worker, dva browser reproduktora i testni fixture su
byte-identični a78de2a7. `night-02/evidence/transfer_a.py` proverava stvarne blobove
i sačuvane manifest reference; rezultat A3-A5-TRANSFER.json nije novo izvršavanje.
Prethodni kontrolisani2 RED/2 GREEN i četiri review browser scenarija ostaju
važeći za iste ulaze. Nema razloga za još jednu implementaciju ili duži timeout.

Potvrda koristi browser POST odgovor + tačnu entity vrednost + odvojeni pozitivan
marker + normalni GET sa corrected=true/CONFIRMED ili CORRECTED. Negacija nije
potvrda. await review kontrole pokriva kasno renderovanje; odbijen review nema
finalize. Originalni upload nije unapred vezan za predmet; veza nastaje pri
kanonskoj finalizaciji. Desktop/mobile, reopen i već prikačen posao su kontrolisani.

PASS_LOCAL za opisane barijere; Auth/HTTP/DB/OCR su imenovani dvojnici. Cela nova
sken→worker→real GoTrue/PostgREST→pregled putanja ostaje NOT_RUN na ovom kandidatu.
Istorijski HTTP200 za correction nije nezavisni trajni DB dokaz. Nema API prečice,
promene produkcionog UI-ja ni samostalnog odobrenja od strane radnika.
