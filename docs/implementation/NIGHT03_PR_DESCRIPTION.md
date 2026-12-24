# Pripremljeni opis postojećeg PR135 — nije objavljen

Predloženi naslov: **#10: qualify scan-to-draft LAB access, required PG execution and full security coverage (CODE_OFF)**

## Predloženi tekst

#10 povezuje postojeći V2 predmet sa Word-om sa memoranduma, neposlatim draftom sa istim prilogom, eksplicitno odobrenom fakturom i deklarisanim potpunim izvozom sa originalima. Ova korektivna delta rešava pogrešan sintetički entitlement u servisnom fixture-u, skrivanje PG startup neuspeha preskokom i nepotrebnu Word zavisnost finansijskog browser fixture-a. Ne menja produktnu autorizaciju, RLS, finansijske writere, iznose, dependency pinove ili produkcionu konfiguraciju.

Servisni owner sada dobija minimalni postojeći Professional entitlement, uz obavezne realne HTTP negativne kontrole i redigovan denial/readback dokaz. PG bootstrap mora zaista da uspe ili obori posao. Dopunski Gitleaks izvršava ceo stvarni Git opseg, a oba ranije timeout Semgrep pravila imaju fiksne identitete/hash-eve i obaveznu proveru izvršenja nad celim api.py. Novi named-JUnit korak ne prihvata preskočene ili nedostajuće obavezne testove.

Programski identitet: `6bece5aac1a855d17453f71459fc1dff5935947b`, tree `d1c173b42121cc07775cac4eb4a548bb1a7b8728`, base `139d5e22003c68c4dc7c7c23b29dc5b20ec605d0`. Konačni predajni HEAD i izvršna jednakost su u lokalnom FINAL.json; budući CI mora kvalifikovati novi stvarni GitHub merge checkout, ne ovaj lokalni head-only dokaz.

Lokalna validacija: Gate1 po1044PASS/0SKIP/XFAIL na3.11.15/3.13.12; 4 originalna native PG bootstrap testa po interpreteru; dodatni kontrolisani root/argv preduslovi i fail-closed named oracle;40 native finansijskih API/V2 kontrola,14 invoice faza, synthetic restore i rounding/report proof;11 stvarnih Chromium/protokolnih scenarija. Root fixture koristi postojeći OS postgres nalog u svom svežem privremenom direktorijumu; pravi Linux root test još mora da se izvrši u CI-ju. Oba čista puna3.11/3.13 prolaza imaju po16.127PASS/0FAIL/ERROR/371postojećiSKIP/2XFAIL/13subtestova, exit0 i cleanupPASS. Node inventory potvrđuje iste skip/xfail skupove i nijedan izgubljen test. Detalji su u VINDEX_WAR_ROOM_03_FINAL.md i lokalnom indeksu. Nisu GoTrue/PostgREST prihvat ili validacija modela/Gmaila.

Security: lokalni puni Git range scan i oba pojedinačna api.py skena završavaju bez nalaza; full Semgrep ima63, Bandit2097 nalaza. Novi full-scope nalazi pregledani su pojedinačno i nisu suprimirani. Dependency audit ostaje FAIL zbog stvarnog Pillow CVE-a; dodatni zvanični pypdf advisory takođe blokira tvrdnju da je runtime bezbedan. Nema novog ignore-a ili oslabljenog skenera.

**Release/aktivacija NO_GO.** Novi udaljeni12-job CI i oba realna servisna ciklusa NOT_RUN. Ranijih10SUCCESS/2FAIL važi samo za bd7/abe i ne preuzima se. ROUNDING_POLICY_PENDING, pravi Gmail grant/readback, Bojanov stručni prihvat i produkcioni SQL rollout ostaju zasebne kapije. CODE_OFF bez potrebne179 vraća503 za ordinary/recurring write i ne predstavlja punu kompatibilnost; ne odobravati deploy bez kvalifikovanog code/schema para.

Model migration i VAG-001 su odvojene lokalne grane i nisu deo ovog PR-a. Nema novih plaćenih resursa, stvarnog slanja, produkcionog SQL-a ili aktivacije. PR ostaje Draft. Ovaj tekst se objavljuje tek uz zasebno odobrenje tačnog kandidata i potvrđenih zero-cost uslova.

Završna predaja uklanja samo višak EOF newline-a u10 LAB/test Python i3 Markdown fajla. Oba Pythona potvrđuju identične tokene/AST/kompajlirani kod; prethodni full/Gate1 dokazi čuvaju originalni6be SHA. Fokusirane provere i konačni security delta scan imaju stvarni završni SHA; nema novog punog servisnog PASS-a.
