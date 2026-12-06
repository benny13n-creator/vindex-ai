# S06/S07 — privatna ručna proba

Ovo je lokalni razvojni kandidat, bez push-a, PR izmena, migracija ili produkcije. Novi trošak i stvarni spoljni pozivi: 0.

## Dopuna — ispravljena dostupnost sačuvanih nacrta

Aktuelna ispravljena proba radi na **http://127.0.0.1:61740/__s067**. Port 61739 čuva prethodno ručno stanje i nije restartovan. Za novu probu iste komande ispod dobijaju `-Port 61740`, npr. `./scripts/s067_manual.ps1 status -Port 61740` ili `stop -Port 61740`. Manifesti su odvojeni po portu; komanda za jedan port ne zaustavlja drugi.

Na portu 61740 namerno je ostavljen nedostupan sintetički izvor. A je sačuvan na reviziji 3 sa 20.000 i napomenom, B na reviziji 1. Oba se otvaraju i posle reload-a, sa upozorenjem i zaključanom izmenom/instrukcijom. Broj dokumenata je `?`, ne lažno 0. Vraćanje izvora bez brisanja nacrta moguće je isključivo postojećom testnom kontrolom:

```powershell
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:61740/__ns2/kvar' -ContentType 'application/json' -Body '{"tabela":"predmet_dokumenti","ukljucen":false}'
```

Zatim osvežiti stranicu. `reset -Port 61740` i stop/start vraćaju ovaj memorijski skup na početak; završiti pregled pre te radnje. Nijedan produkcioni endpoint ne instalira ove testne kontrole. Ispravka backend čitanja je ograničena na već uključen zaštićeni sintetički S07 opseg; pravo na predmet i nacrt se proverava kao ranije. Nema nove šeme ili aktivacije.

## Otvaranje

Na Bennyjevom računaru otvoriti **http://127.0.0.1:61739/__s067** i kliknuti **Uđi u sintetičku sesiju**. Ne unositi produkcionu lozinku ili klijentske podatke. Sesija traje jedan sat; po potrebi ponovo kliknuti isto dugme. Predmet je **S06/S07 — TEST-01, sintetička proba**.

V2 ekran i obične API rute jesu stvarni. Autentikacija i baza u ovoj ručnoj probi su dublovi u memoriji. Prva dva nacrta su sintetički početni redovi, nisu dokaz novog Office prijema ili worker pripreme. Model je kontrolisani lokalni dvojnik, ne stručna ocena teksta. Nema slanja niti pravnog odobravanja.

## S06 — dva nacrta, beleška i instrukcija

1. Izabrati **Opšta lista: B je prvi**. Postoje dva nacrta; noviji B je ispred A.
2. Vratiti se na početnu adresu i otvoriti **Nacrt A (stariji)**. Proveriti oznaku PRIJEM A, reviziju 1 i iznos **18.000 dinara**. Osvežiti stranicu: ostaje A.
3. Otvoriti **Nacrt B (noviji)**. Proveriti PRIJEM B i zaseban nacrt. Osvežavanje ostaje na B. Samo otvaranje ne menja sadržaj.
4. U A dopisati **Advokatska napomena ostaje.** i kliknuti **Sačuvaj**. To pravi reviziju 2 istog nacrta.
5. U instrukciju uneti **Ispravi iznos na 20.000 dinara. Sačuvaj napomenu.** i kliknuti **Pripremi izmenu po instrukciji**. Lokalni dvojnik podržava samo ovu promenu iznosa.
6. Proveriti 20.000, očuvanu napomenu, isti ID i reviziju 3. U poređenju izabrati prethodnu reviziju 2: vidi se promena 18.000 → 20.000. Osvežavanje mora sačuvati rezultat.

Sintetički identitet predmeta završava se sa `0701`; nacrt A sa `0611`, a B sa `0612`. Potpuni identiteti su u lokalnim linkovima i testnim fixture-ima. To nisu produkcijski podaci.

## S07 — potvrda, promena i nedostupan izvor

1. Sa početne stranice otvoriti **S07 — rok i izvor**, odnosno postojeći ekran **Danas**. Pregledati predlog i potvrditi prikazanu reviziju postojećom kontrolom **Potvrdi rok**.
2. U PowerShell-u, iz radnog direktorijuma ispod, izvršiti `./scripts/s067_manual.ps1 text`. Osvežiti V2. Istorijska potvrda ostaje, ali aktuelni izvor traži ponovni pregled; izlazne radnje nisu dozvoljene.
3. Za zaseban slučaj izvršiti `./scripts/s067_manual.ps1 reset`, ponovo potvrditi prikazanu reviziju, pa `./scripts/s067_manual.ps1 unavailable`. Posle osvežavanja izvor mora biti označen nedostupnim, bez tvrdnje da nema posla ili da je spreman za predaju.
4. `./scripts/s067_manual.ps1 status` daje samo sintetičko stanje i rezultate dozvola. Nema spoljnog transporta. ICS i svi pozivaoci podsetnika dodatno su provereni automatizovanim lokalnim testovima; ova proba nije stvarni email/push.

Promena izvora koristi samo postojeću testnu kontrolu u `tests/s07_source_server.py`. Nema produkcione rute ili novog produktnog dugmeta za kvar. `reset` briše **samo ovaj memorijski testni skup**, uključujući unetu sintetičku belešku, i vraća oba nacrta na reviziju 1. Pre resetovanja završiti ličnu proveru.

## Ponovno pokretanje i zaustavljanje

Provereno na postojećem Bennyjevom Windows/Python okruženju sa već instaliranim zavisnostima repozitorijuma i postojećim tokenizer cache-om. Ništa se ne instalira automatski. Ne pokretati u produkcionom okruženju.

```powershell
Set-Location -LiteralPath 'C:/Users/Benny/.codex/visualizations/2026/12/05/01a2450f-30b6-7152-baa2-d30098692158/beni-s05/s06-s07-local'
./scripts/s067_manual.ps1 start
```

Znak uspeha je `READY http://127.0.0.1:61739/__s067`. Ako server već radi, koristiti `status`; pre ponovnog starta koristiti `stop`. Server sluša isključivo 127.0.0.1, bez javnog tunela. Telefon ne može otvoriti PC localhost. Prikaz od 390 px nije test fizičkog iPhone-a niti S05 dostave.

```powershell
./scripts/s067_manual.ps1 status
./scripts/s067_manual.ps1 text
./scripts/s067_manual.ps1 unavailable
./scripts/s067_manual.ps1 reset
./scripts/s067_manual.ps1 stop
```

`stop` proverava manifest, PID, vreme početka i Python izvršnu datoteku, pa zaustavlja samo sopstveni testni server. Manifest i privatni logovi su u susednom `s06-s07-runtime/manual`. Memorijske izmene ne preživljavaju stop/restart. Kod, fixture-i, dokazi i komanda ostaju dostupni posle agentske sesije.

## Granice dokaza

- Automatizovano je izvršeno baš otvaranje ove lokalne adrese, ulazak, A/B/reload, beleška, instrukcija, revizije/diff i promena izvora; početno stanje je zatim vraćeno na reviziju 1. Bennyjev ručni prihvat ostaje **NOT_RUN**.
- S06 raniji stvarni `workers.office_intake`/GoTrue/PostgreSQL/PostgREST/Storage dokaz posle jednog `prepare` ostaje nasleđen iz S06 kandidata. Novi kompletan servisni tok je **BLOCKED / NOT_RUN**: ovde nema raspoloživog Docker/Podman runtime-a. Nije zamenjen ovom memorijskom probom. Pokretač postoji u `tests/s06_reply_service.py` i originalnom S06 workflow-u, uz njegove postojeće preduslove.
- Nova native PostgreSQL proba koristi stvarne LOGIN/RLS uloge i kanonski audit writer, ali minimalne sintetičke tabele. To nije GoTrue/PostgREST ili produkcijska šema. Nijedan migracioni fajl nije primenjen.
- CI na starim PR glavama ostaje zaseban. Na novoj lokalnoj grani CI nije pokrenut niti je promenjen branch gate. Produkciona kvalifikacija, stvarni odobreni model, stručni pregled, aktivacija i safe-stop zahtevaju zaseban prihvat. FD2/FD6, N07, Gmail, P i S05 fizički prijem ostaju otvoreni.

## Gitleaks — samo referenca za ljudski pregled

Istorijski nalaz: `dc5566cd89e7bb13a0fcbe901bc0d7a47514860c:.github/workflows/beni-s06.yml:generic-api-key:29`.

[Pregled odgovarajućeg reda](https://github.com/benny13n-creator/vindex-ai/blob/dc5566cd89e7bb13a0fcbe901bc0d7a47514860c/.github/workflows/beni-s06.yml#L29). Vrednost nije prepisana u ovaj izveštaj. Kontekst je sintetički CI fixture; to ne zamenjuje odluku čoveka. `.gitleaksignore` zahteva da čovek pročita vrednost u tom commitu i potvrdi da nije kredencijal. Status: **HUMAN_REVIEW_PENDING**. Skener, istorija i `.gitleaksignore` nisu menjani radi zelenog build-a.
