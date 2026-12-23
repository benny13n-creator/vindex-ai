# VINDEX — NIGHT WAR ROOM 02, 23.12.2026.

Tri odvojena lokalna paketa su implementirana i pregledana. **NO_GO za izdanje i
aktivaciju.** Nema push-a, novog udaljenog CI-ja, merge-a, deploy-a, produkcionog
SQL-a, stvarnih grantova/spisa/slanja ili dodatnog troška. Nije otvoren novi sprint.
Ovaj izveštaj ne proglašava Bojanov, S14/S16, beta ili produkcioni prihvat.

## Izvor i granica dokaza

Svež GitHub read-only presek na kraju rada: main/base
`139d5e22003c68c4dc7c7c23b29dc5b20ec605d0`; PR #135 ostaje Draft na
`1049495146b5131b12cf7f273ff640508f225f83`, merge
`6d11063201ec92e5da4556af228d335458ca01ee`. Starih 9 SUCCESS / 3 FAIL važi samo
za taj checkout. Novi lokalni rezultati nisu CI, niti rezultat tog starog PR HEAD-a.

| Paket | Testirani program / tree | Osnovica i sopstvena delta |
| --- | --- | --- |
| A — #10 | `8e1fc500` / puni identitet u manifestima A5-311/313 | Od očuvanog a78de2a7, tree8d0673d5; LAB bootstrap, read-only rounding trace, tri guard testa i dokumentacija. Nema nove aplikacione/SQL/workflow promene. |
| B — modeli | `433445a11ee39a3f120a3715a8cede15d41763f0` / `17e53b9db019bdbf6c3bf2791b50da63fbc87bb6` | Od main139d; postojeći registry/SDK i standalone intake/RAG/Fabric adapteri, cost identitet, lifecycle TTS i transcribe, JS/cache, testovi/eval rubrika. Bez #135. |
| C — VAG-001 | `0dd4846d63b66492d1f401afe292f0b9715e63ff` / `87ec30b846daaa83c19f1f5a95b64b1d7a2a41e2` | Od main139d; samo nove dormant foundation/contract datoteke, sopstveni metadata LAB, testovi i dokumentacija. Bez promene postojećih main programskih fajlova, API registracije, B ili #135. |

Završni docs-only review HEAD/tree, branch, base, diff i hash svakog dokaza nalaze
se u trajnom `night-02/FINAL.json`. Nema samoreferentnog SHA u dokumentu; finalni
review commit nije preimenovan u execution SHA. Svi dokumentovani prenosi imaju
proveru jednakosti relevantnog sadržaja. Python profili su 3.11.15 i 3.13.12,
ne produkcioni Linux3.11.18. B/C koriste postojeći lokalni dependency profil sa
pypdf7.2.0 umesto main pina6.21.4; njihove uske provere nisu full-runtime dokaz.

Izuzetak od docs-only posle A execution programa: završni prazni red u jednom
starom canary testu, uz tri MD EOF ispravke. A-EOF-REVIEW.json potvrđuje identične
sve ostale bajtove i AST; 15/15 pogođenih testova ponovo je izvršeno po Pythonu
na6d7bf438. Nema promene aplikacionog ponašanja; FINAL.json to navodi eksplicitno.

## Svih 14 zadataka

| ID | Rezultat | Izvršenje i dokaz, u night-02/evidence ako nije drugačije navedeno |
| --- | --- | --- |
|1 / A1|PASS — rekonstrukcija|NIGHT01_OUTPUT10_CI_RECOVERY.md:12 linkova/starih ishoda, isti merge6d110632. FINAL-REMOTE.json potvrđuje da nije promenjen.|
|2 / A2|PASS lokalni bootstrap; BLOCKED Security|Zvanični hash-pin setuptools84.1.0, po3 guard testa; oba puna instalirana audita exit1. A2-PUBLISHER.json, runtime311/313, A2-audit*.log i NIGHT02_DEPENDENCIES.md.|
|3 / A3|PASS_LOCAL komponente; stvarni tok NOT_RUN|A3-A5-TRANSFER.json:50 byte-identičnih fajlova; očuvani2RED/2GREEN browser barijere i4 review scenarija. Tačan stari scheduling nepoznat; nema direktnog upisa pregleda.|
|4 / A4|PASS_LOCAL tehnički; politika OPEN|A4-rounding-311/313.json:10 readonly slučajeva, stvarna recurring AST funkcija, Decimal alternative. Native40/40 očuvan na svom SHA-u. Jedno pitanje računovođi u NIGHT02_A4_FINANCE.md; nijedna politika nije usvojena.|
|5 / A5|PASS_LOCAL deklarisani oracle; povezani servisi NOT_RUN|Po983 PASS,0 SKIP/XFAIL, unchanged source, unexpected outbound0 u A5-311/313 manifestima. Četiri komponente i73 JSON/95ID/4originala oracle; nema tvrdnje da ručni/service fixture ima sve kategorije neprazne.|
|6 / A6|BLOCKED lokalni Docker; novi CI/ciklusi NOT_RUN|A6-DOCKER.json:eksplicitni lokalni pipe, daemon nedostupan,0resursa. Postojeći launcher i12-job mapa očuvani; Ubuntu tok još mora stvarno proći.|
|7 / A7|PASS priprema; NO_GO izdanje|RELEASE_MATRIX_A.md, existing output10-release runbook/preflight/33postuslova; relevantni restore/SQL nepromenjeni, stari33/33pre/posle dokaz očuvan. Odvojeni slepi vodič i kontrolna rubrika, ljudski prihvat NOT_RUN.|
|8 / B1|PASS_STATIC_INVENTORY|B1-INVENTORY.json i B14-INVENTORY.json:102 SDK/wrapper granice, početno174 a završno195 referenci. Dynamic izrazi i rawRealtime su označeni, ne predstavljeni kao opažen runtime.|
|9 / B2|PASS_LOCAL ugovor; stvarni modeli NOT_RUN|B2-RED.log, B14-worker-RED/GREEN.log, B14-final-311/313:po211 PASS. Stvarni SDK serialization u lokalni HTTP MockTransport; prompt/response guard i canonical scope ostaju.6 nezavisnih eval slučajeva kvalifikuju rubriku, ne model.|
|10 / B3|PASS_LOCAL TTS fallback/transcribe; rawRealtime BLOCKED|B3-browser/result.json i text-only.png:fetch1/audio0/speech0, vidljiva poruka/sačuvan tekst, browser zatvoren. Cutoff06.01.2027; transcribe novi wire, bez whisper fallback-a. V2 ElevenLabs transport nepromenjen; novi realtime/glas nisu preslušani niti kvalifikovani.|
|11 / C1|PASS_LOCAL_FOUNDATION|Typed katalog5 read operacija, defaultOFF pre bilo kog porta, postojeći PermissionService, ograničen grant, revizija/rok i provera pre/posle čitanja. Auth/reader portovi sintetički; nema javnog transporta ili Dot konektora.|
|12 / C2|PASS_LOCAL_PG_METADATA; stvarni servisni Auth NOT_RUN|C14-pg/aa72aaeae65f4d579d48e4fcdd6db0dd/manifest.json:22 kontrole naPG17.9, novi proces, istiID,1operacija/2istorijske odluke,0poslovnih efekata, cleanupPASS. HumanController nije agent alat; odluka je preparation-only.|
|13 / C3|PASS offline ugovor/inventar; pgvector BLOCKED|C3-DATAFLOW.json:221 statički I/O kandidat;12 offline manifest kontrola. U stvarnom ownedPG kataloški upit nije našao vector extension. VAG001_DATAFLOW_MIGRATION.md čuva ponovljiv budući LAB ugovor; nema Pinecone pristupa/migracije/otkazivanja.|
|14|PASS_LOCAL završna revizija u navedenom obimu|FINAL-CHECKS-11/13.json:compile/diff/source provere i manifesti. Po72 C testa sa RAG ACL/Office regresijama. Puni suite/realni servisi/remote Security/CI na novim kandidatima NOT_RUN.|

## Šta je popravljeno i kako je pokušano obaranje

A: setuptools79 lokalni bootstrap zamenjen je zvaničnim stabilnim84.1.0 wheel-om
sa SHA-256 zahtevom, samo u eksplicitno odabranim owned venv-ovima. Globalni
interpreter, pogrešan target i odsustvo pyvenv.cfg odbijeni. App installer, scanner,
ignore ID-jevi, SQL i poslovna politika nisu menjani. Prethodni ingress/finansijski
fixture RED/GREEN očuvan je po byte-jednakosti; nije dodat novi lažni rezultat.

B: nema globalnog string replace-a. Postojeći registry i guard pripremaju stvarni
wire, uz tačne podržane modele/parametre. Nepoznat ID, dupli token budget, Sol
none, nekompatibilno sampling/reasoning i Terra/Sol Chat tools odbijeni. Prompt
guard ima prethodni prioritet. Nova kontrola našla je2 stvarna worker propusta
(max_tokens bez SDK bootstrap-a); ispravljeni su postojeći callback-ovi. Main RAG
i Fabric imaju isti ugovor. Model ne može dati pravo ili potvrditi pravnu istinu.
Cena je planning bound, ne odobren trošak: za18k/4k Standard text Luna0.0342USD
sa9pokušaja; intake JSON3*outer3*SDK3 daje27 i0.1026USD. Slike/audio/alati/drugi
retry profili nisu time kvalifikovani. Realni API pozivi i trošak su0.

C: napad je pokazao da sam broj grant revizije nije dovoljan identitet. Journal
i provere sada vezuju i tačan grantID, pa novi grant iste revizije ne nasleđuje
staro odobrenje. Agent, tuđa kancelarija/predmet, stara revizija/sadržaj, expiry,
opoziv i nepotpuna stranica ne dobijaju rezultat/poslovni efekat. DefaultOFF i
nedostajuća external entitlement politika blokiraju bez founder prečice. Journal
je samo novi lokalni pripremni metadata namespace, nikad finansijski/CaseActions
writer. Prod Auth/RLS bindings još ne postoje u ovom obimu.

Sačuvani neuspešni pokušaji nisu obrisani: inicijalni missing-contract RED;
Windows temp/Git kontekst i blocked DB transport pri model regresijama; Git
SKIP-ovi kasnije stvarno izvršeni; prvi sandbox initdbFAIL sa cleanup-om. Nisu
prikazani kao PASS. Dozvole nisu proširene globalnim Git/TLS/RLS izuzecima.

## Kapije koje ostaju otvorene

- **Security:** Pillow13.1.0 nije objavljen. Poslednji pypdf7.4.2 obuhvaćen je
  nezavisnim CVE-2026-156183, iako PyPI/pip-audit još ne prijavljuju sve iste
  advisory-je. Nema bezbednosnog ignore-a, downgrade-a ili neproverenog forka.
- **A servisi/CI:** novi GoTrue/PostgREST/PG17.6/RLS/Storage/OCR/V2 ciklusi1/2 i
  Production Runtime Parity nisu izvršeni. Starih9/12 nije dokaz novog kandidata.
- **Finansijska politika/rollout:**0.15RSD/10% i dalje0.17 numeric naspram0.16
  recurring. Odluka računovođe otvorena. CODE_OFF bez179 za ordinary/recurring
  upis daje503; nije dovoljan za bezmigraciono funkcionalno izdanje. Produkcioni
  target/backup/restore/SQL rollout nisu odobreni ili izvršeni.
- **Gmail/ljudi:** nema stvarnog odobrenog write granta/readback-a; compose scope
  može slati, Vindexov no-send je aplikaciona kontrola. REAL_GMAIL_NOT_RUN,
  LAWYER_ACCEPTANCE_NOT_RUN, vizuelni DOCX/audio prihvat NOT_RUN.
- **B:** stvarni account access/kvalitet modela, Azure deployment, regionalni
  ugovori i rawRealtime protokol nisu kvalifikovani. Novi text-only režim nije
  tvrdnja da svaki Beni glas prestaje istog dana.
- **C:** production canonical/Auth/delegation bindings, Dot i poslovno izvršenje
  NOT_RUN. vector(3072) storage nije isto što i ANN index(limit2000 za vector).
  Halfvec/nov model/dimenzije nisu izabrani. Jurisdikcija, procesori, retencija i
  stvarno brisanje/restore podataka zahtevaju posebne dokaze.

## Šta se može ponoviti

Iz odgovarajućeg worktree-a, uz postojeće lokalne zavisnosti i bez instalacije:

```text
# A: postojeći offline guard, novi output izvan izvornog stabla
python -m scripts.output10_lab.check --output <owned-out> --tokenizer-cache <existing-cache>
# A: čisto readonly računanje
python -m scripts.output10_lab.rounding_review --output <owned-json>
# B: frozen contract testovi; mrežu zaključati postojećim tests.beni_night.offline runnerom
python -m pytest -q tests/test_night02_model_contract.py tests/test_night02_speech_contract.py
# B: stvarni Chromium, imenovani lokalni HTTP/session/audio dvojnici
python tests/night02_speech_browser.py --output <owned-out>
# C: stvarni owned PG metadata, svež proces i cleanup
python -m scripts.vag001_lab --output <owned-out>
```

Tačne izvršene komande, Pythoni, source pre/posle, node ID-jevi u JUnit i exit
kodovi su u odgovarajućim logovima/manifestima. Za reproduciranje Windows procesa
koristiti PYTHONUTF8=1, sopstveni --basetemp i command-local Git trust. Ne koristiti
produkcioni .env, stare portove ili neidentifikovan DSN. Nijedna sesija na61739/
61740/61741 nije resetovana ili menjana. Nema novog javnog tunela ili živog LAB URL-a.

## Sledeća odluka

Pripremljen je jedan objedinjeni paket `night-02/NEXT_APPROVAL.md`, sa tačnim
završnim A SHA/tree i stvarnim ograničenjima. Bez tog posebnog odobrenja nema
push-a/CI-ja. Jedan budući standardni PR krug obuhvata12poslova i oba ciklusa na
istom potvrđenom GitHub merge checkout-u; Security se ne preskače i njegov FAIL
blokira izdanje. Ne preporučuje se ponavljanje pune serije samo da ponovo potvrdi
poznate zavisnosti. Funkcionalna servisna kvalifikacija i release odluka ostaju
razdvojene. B/C se ne mešaju u #135. Nema sledećeg sprinta ili aktivacije.
