# S13 / N5–N6 — trajni acceptance režim stvarnih servisa

Ovo dopunjuje, ne ponavlja niti preimenuje prethodni [PASS_LOCAL](BENI_S13_LAB.md).
Stari `python scripts/test_db.py s13` ostaje nepromenjen: PostgreSQL/RLS sa
Auth/transport zamenama. Novi režim traži stvarni servisni/browser dokaz.
Priprema komande, offline testovi i pripremljen workflow nisu acceptance PASS.

## Jedna komanda i preduslovi

Iz korena čistog, pregledanog GitHub **PR merge checkout-a**:

```bash
python scripts/r13_ci_lab/runner.py s13-acceptance
```

Namenjeno postojećem standardnom `ubuntu-24.04` GitHub-hosted runneru, ne produkciji
ili proizvoljnom localhost-u. Python 3.11, Git sa oba roditelja i merge ref-om,
Docker/Compose i postojeći launcher dependency `PyYAML==6.0.3` moraju biti dostupni.
Nema novog Python paketa u produkcionim zahtevima. Pinned Playwright iz postojećeg
`requirements-browser.txt` instalira se u zaseban venv TEST slike.

Pripremljeni `.github/workflows/s13-acceptance.yml` bira samo isti izvorni/odredišni
javni repo i `codex/s13-real-services-acceptance-local` prema `main`. Runner ponovo
proverava event metapodatke, stvarni Git HEAD/tree, merge ref, dva tačna roditelja,
prisutne Git objekte i čist checkout. `merge_commit_sha` event hint se ne koristi
kao zamena za Git dokaz. Pogrešan host, fork, privatni repo, druga grana, dirty
checkout, nedostajući objekat ili privatna env/ambient credential konfiguracija
prekidaju rad pre podizanja servisa. Nije dozvoljeno lažno postaviti CI promenljive
na lokalnom računaru da bi se ovo zaobišlo.

## Stvarni servisni put

Reuses `r13_ci_lab` isključivo kao postojeći kontejnerski launcher. Ovo ne otvara
R13.4 dijagnozu niti prihvata njegove istorijske gate-ove.

1. Javni izvori official Supabase Compose-a proveravaju se prema postojećem
   `sources.json` (commit `33b35d8bc181dcccec62165fdf9d8e2e9a74a4ed`, SHA-256 svakog
   preuzetog fajla). Build/pull završavaju pre izvršavanja na internoj mreži.
2. Svež imenovan `s13accept-<run>-<attempt>-lab-c1` projekat ima nove PG volumene,
   stvarni GoTrue, PostgREST, PostgreSQL/RLS, gateway i postojeći Storage dependency.
   Nema objavljenih portova. Svi kontejneri dele samo svoju `internal: true` mrežu
   sa vlasničkim labelama. Tagovi se razrešavaju i zamrzavaju na actual image ID.
3. Jedna transakcija primenjuje postojeće kanonske fajlove: `supabase_setup.sql`,
   migracije 002, 003, 015, 016, 018, 042, 045, 088, 134, uz samo postojeći verbatim
   Fix2 segment 014 za client-link kolone. Manifest beleži redosled, raw byte/hash
   i hash izvršenog segmenta. Nema nove produkcione migracije niti menjanja fajlova.
   **Ne koristi se** `s13_finance_lab/bootstrap.sql`; Auth šemu pravi pravi GoTrue.
4. Setup kreira dva sintetička korisnika kroz GoTrue admin API, role `advokat`,
   profile i jedan sintetički predmet kroz PostgREST. Setup service-role ključ
   ostaje privatan; ne ide u browser. Ne pravi se unapred rad ili stavka naplate.
5. LAB-only ekran `/__s13/login` stvarno šalje credentials sa browsera u GoTrue
   password token endpoint. Samo dobijena GoTrue sesija čuva se pod postojećim
   kanonskim storage ključem koji neizmenjeni V2 već čita. Nema ručno potpisanog
   korisničkog JWT-a, init-script session injection-a ili auth override-a.
   Ovo kvalifikuje GoTrue prijavu za probu, ne produkcioni legacy login/TOS UI.
6. Neizmenjena `api.app` montirana je kao ASGI subapp: njeni stvarni middleware-i,
   handlers, Auth i SDK/PostgREST transport ostaju. Montirani lifespan nije
   pokrenut: nema legacy worker-a, cron-a, model warming-a niti autonomnog toka.
   Spoljni mrežni pokušaj aplikacije ili browsera obara probu. S13 envelope dopušta
   samo čitanje izabranih ekrana i postojeće task/create/status i billing-entry POST.
   Invoice/send/Gmail/model/push rute nisu dozvoljene. Model nije zamenjen dvojnikom;
   modelskog poziva u ovom scenariju uopšte ne sme biti.

Svi aplikacioni upisi idu kroz normalni API i stvarni PostgREST. Native psql koristi
se samo za bootstrap i **nezavisan read-only posmatrač**, ne kao API transport.
RLS se zasebno proverava sa stvarnim GoTrue owner i foreign sesijama preko PostgREST-a.
API zadržava postojeći server service-role ugovor sa proverom vlasnika; taj pristup
nije predstavljen kao korisnička RLS provera. Manifest čuva stvarne role i politike.

## Jedan browser scenario, strogo redom

| Kapija | Očekivanje i nezavisan dokaz |
|---|---|
| GoTrue prijava | Stvarni token response; njegov user odgovara sintetičkom advokatu. Token se ne izvozi. |
| Rad | Na V2 `Rad na predmetu` kreira zadatak i označava ga završenim. PG čita isti predmet i status. |
| Pre odobrenja | API/UI i read-only PG: 0 billing entries, 0 faktura. Sam obavljen rad ne pravi naplatu. |
| Izričito odobrenje | Na V2 `Naplata` unosi 1.200,50 RSD i klikće postojeće `Upiši stavku`. To je odluka u ovoj probi, ne novi approval workflow. Jedan POST/200; PG potvrđuje jedan ID, predmet, owner, NUMERIC iznos, `obracunato=false`, `faktura_id=null`. |
| Refresh | UI i API ponovo čitaju isti ID/iznos; PG potvrđuje celu istu stavku. |
| Replay iste radnje | Browser ponavlja tačno telo i Idempotency-Key prvog UI upisa, pre i posle restarta. Oba odgovora moraju imati `idempotent-replayed=true`, isti ID i neizmenjen jedan PG zapis. Ključ i Bearer ostaju samo u memoriji; dokaz sadrži otisak ključa. |
| Restart aplikacije | Kontroler menja samo app kontejner. Menja se app process identity; PG, GoTrue i REST identities ostaju. Baza se ne resetuje. Ponovno otvaranje prikazuje istu jednu stavku. |
| Izveštaj | Postojeći V2 CSV download za tekuću godinu: isti naziv predmeta, opis sa work ID-jem, 1200.50 RSD i nefakturisan status; nema plaćanja/fakture. Datum je stvarni dan probe, ne stari fixture datum 2030. |
| RLS kontrola | Owner GoTrue sesija vidi isti matter/entry kroz PostgREST; drugi sintetički advokat vidi 0 istih redova. |
| Zatvaranje | Tri fizička billing POST-a (prvi upis + dva replay-a), jedna PG stavka, 0 invoices, 0 stvarnih spoljnih poziva. |

Dorada završnog prihvata: tri fizička POST-a moraju proizvesti jednu poslovnu
stavku. Prvi scenario bez replay-a sačuvan je u istorijskom dokazu. Nije dodata nova ljudska
odluka niti promenjena politika obračuna. Završna kontrola sada razlikuje
FINAL_READBACK, EGRESS_AUDIT i PHYSICAL_REQUEST_COUNTS; brojači i sanitizovani
denial call-site zapisi čuvaju se pre assertions i u failure izvozu.

Guard normalizuje samo reprezentaciju istog dozvoljenog odredišta (ASCII bytes
host i numerički tekst porta); host, port i IP opseg nisu prošireni. Lokalna
negativna kontrola i dalje odbija tuđ host, HTTPS/443, drugi loopback port i
neispravne tipove. Istorijski CI nije izvezao denial zapise, pa njegovo tačno
poreklo ostaje UNKNOWN; dokazan je lokalni mehanizam lažnog odbijanja istog cilja.

Na odstupanje se staje. Nema automatskog rerun-a scenarija ili popravljanja baze.
Screenshot pre čišćenja čuva zatečeno stanje osim login ekrana koji može sadržati
credentials. Nova čista proba koristi novi run/attempt, ne postojeću bazu.

## Manifest, dokazi i čišćenje

`$RUNNER_TEMP/vindex-s13-acceptance-<run>-<attempt>/results/` sadrži source HEAD/tree,
head/base, schema manifest, official source lock, stvarne image IDs/digests, installed
pakete/browser verziju, role/RLS, fixture provenance, browser phase rezultate,
before/after readback i restart identities. `s13-browser/` čuva before-approval,
approved i restarted PNG, failure PNG kada je bezbedan, CSV i `browser.json`.
Sesije i jednokratne lozinke su samo u private control fajlu mode 0600, nikad u
izvozu. Producer/consumer rade pod istim runner UID-om; API identitet se ne menja.

`finally` čisti tačno označene kontejnere, mrežu, volumene, private control i
sopstvenu TEST sliku, i proverava odsustvo preostalih resursa. Ne radi global prune.
Cleanup neuspeh obara rezultat, čak i ako je browser prošao. Za prekid/SIGTERM radi
finally; workflow ima i `if: always()` safety net:

```bash
python scripts/r13_ci_lab/runner.py s13-cleanup
```

SIGKILL/gubitak cele runner mašine nije dokazano graceful čišćenje; platforma tada
uništava ephemeral runner, ali zasebna potvrda tog slučaja nije deo ovog prihvata.
Drugi cleanup ne prepisuje acceptance PASS u logu: svako izvršavanje ima svoj izlazni
rezultat; merodavan je acceptance posao i njegov prvi uspešan scenario + cleanup.

Izvozi se samo allowlist sintetičkih dokaza kao `S13_EVIDENCE` JSON/base64 linije u
job logu (ime, SHA-256, index/total, sadržaj). Ne izvoze se private config, tokeni,
raw service logovi ili HAR. Nema `upload-artifact`, cache-a, image push-a ili novog
storage servisa. Za preuzeti dokaz proveriti zbir segmenata i SHA-256.

## Trošak i granice prihvata

Read-only potvrda repozitorijuma: `private=false`, `visibility=public`. Predloženi
workflow koristi standardni `ubuntu-24.04`, ne larger runner. Prema
[GitHub billing dokumentaciji](https://docs.github.com/en/billing/concepts/product-billing/github-actions),
standardni runneri javnih repo-a su besplatni; logovi/job summary ne troše artifact
storage kvotu. Pripremljeni posao ne uploaduje artifacts/cache i ne koristi nov
servis. Za taj konkretan dizajn **dodatna runner/evidence naplata: 0 USD**.
Aktuelno stanje privatnog billing budžeta nije ponovo očitano: **UNKNOWN**; raniji
$0 block se ne menja. Promena vidljivosti repo-a odbija se pre rada. Nedostupna
kvota/platformska zabrana znači BLOCKED, ne odobrenje za povećanje limita.

Pripremljen je jedan budući CI posao `S13 N5 N6 real services acceptance /
s13-real-services`. Ovaj nalog ga ne pokreće. Pre budućeg merge-a ostaju važeći
Test Suite 3.11/3.13, Runtime Parity i Security na istom integrisanom kandidatu;
stari branch-gated S12/S13 servisni poslovi nisu novi GoTrue/browser dokaz.

**Trenutno: acceptance NOT_RUN.** Lokalni offline testovi kvalifikuju samo launcher,
admission, kontroler, proveru iznosa/identiteta i cleanup/export granice.
Nema produkcione aktivacije, stručnog prihvata, stvarne naplate ili spoljne dostave.

## Dopuna posle prvih izvršavanja

Prvi run `49032565357` i drugi `49036291193` ostaju FAIL, sa uspešnim cleanup-om.
Drugi potvrđuje stvarni replay istog zahteva pre/posle restarta bez duplikata,
ali odbija tri pokušaja HTTPS izlaza na završnoj mrežnoj kapiji. Nije acceptance PASS.
Dokazi i granice zabeleženi su u kanonskom registru.

Generisana TEST slika sada priprema isti hash-locked tokenizer asset kao postojeći
launcher (`sources.json`), pre izolovanog runtime-a. Runtime prvo proverava prisustvo
i SHA-256 keša. Nema runtime preuzimanja niti slabljenja DENIED=0 kapije. Poslovni
Dockerfile, Auth/PostgREST put i produkciona konfiguracija nisu menjani.
