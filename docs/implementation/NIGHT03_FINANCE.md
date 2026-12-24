# NIGHT03 — finansije i obnova

Na osnovici e5426ee5 uz tačno sačuvanu proxy patch deltu izvršeno je C-native-corrected: legacy_invoice 40 kontrola PASS, invoice 14 faza PASS, restore PASS_SYNTHETIC_DATABASE_RESTORE, rounding PASS_MEASUREMENT_POLICY_REVIEW_REQUIRED, rounding_reports PASS. Svi koraci exit 0, sopstveni PG/API/browser resursi očišćeni. Stvarni PG17/RLS i stvarni V2 browser; Auth i SQL HTTP transport su deklarisani dvojnici, nije GoTrue/PostgREST servisni PASS.

C-native čuva prvi FAIL: 29 finansijskih kontrola je prošlo, zatim V2_BROWSER_EXIT_BEFORE_RESTART. Kontrolisani C-proxy-RED.json potvrđuje ENOENT na nepostojećem sibling Word fajlu pri startu Node fixture-a. Billing-only proxy sada ne traži taj nepovezani artefakt i eksplicitno vraća 503 za Word/mail izlaze; ne pravi prazni ili izmišljeni DOCX. Stvarni četiri-izlaza servisni tok ne koristi ovaj proxy i nije zamenjen njime. Pozitivni billing V2/restart/isti ID i dodatna Word-503 kontrola prolaze. Nijedan finansijski writer, iznos, numeracija, ACL ili SQL nije promenjen.

Dokazi: night-03/evidence/C-native-corrected, C-proxy-RED.json i C-proxy-test. 0.15 RSD / 10% i dalje daje numeric ordinary/proforma 0.17 naspram float recurring 0.16. NIGHT01_OUTPUT10_ROUNDING_PROPOSAL.md ostaje jedna precizna odluka: odabrati decimalni mode i grupisanje za buduće quote-ove; replay i postojeće fakture se ne preračunavaju. ROUNDING_POLICY_PENDING, bez automatskog stručnog ili poreskog prihvata.

