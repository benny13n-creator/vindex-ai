# #135 — final service 503 recovery, 24.12.2026

**LOCAL_DIAGNOSTIC_QUALIFIED; SERVICE_CAUSE_UNKNOWN; RELEASE_NO_GO.**
Ovo nije dokaz da je stvarni servisni 503 popravljen. Kandidat priprema tacan
uzrocni trag za sledeci zasebno odobreni CI. Nema produkcione korekcije na osnovu
pretpostavke. Prethodne sekcije WAR_ROOM_03 i release paketa su istorijski dokazi.

## Identitet i sacuvani RED

Read-only GitHub provera: PR135 ostaje Draft, head
`38bbfdceef6e4f64917f3a4ffbbfe01550ee26c1`, base/main
`139d5e22003c68c4dc7c7c23b29dc5b20ec605d0`, merge checkout
`07f273c80aaa3110583cd0149955b72d43783314`, tree
`854a423eea59a6493ebdc17f05a1c4f5c2256469`. Roditelji su base/head.
Poslednji odobreni CI ostaje 10 SUCCESS / 2 FAIL na tom izvoru, ne na ovoj izmeni.

Stvarni [servisni FAIL](https://github.com/benny13n-creator/vindex-ai/actions/runs/51558724918/job/159348332120)
je ponovo dekodiran iz sacuvanog kompletnog loga. SHA-256 loga
`c85e2a141982f906d59a99707eadb3b1e8920e68310a4e61f554c037a2e68279`;
svih 19 dekodiranih artefakata ima iste bajtove i otiske kao prvobitna evidencija.
`BASELINE.json` i `baseline/` cuvaju ta poredenja bez novog CI-ja/reseta.

- Intake202, korekcije/review/finalize200 i svih pet potvrda prosli su.
- Pozitivan V2 `POST /api/agents/run` dao je503 u REAL_SCAN_TO_SAVED_DRAFT,
  assertion OUTPUT10_CANONICAL_DRAFT_HTTP. Nije prethodni entitlement403.
- Stari server rediguje 5xx detalj. Nema sacuvanog unutrasnjeg razloga, prompta
  niti nezavisnog DB preseka nakon tog poziva. Ne moze se tvrditi da nacrt nije
  upisan, da je rollback potvrdjen ili da je modelski dvojnik sigurno pozvan.
- Disabled kontrola je imala503/REDACTED_OTHER i nepotvrdjeno `restored:true`.
  To nije dokaz tacnog razloga niti stvarne obnove prava.
- Ciklus1 nije zavrsen, ciklus2 NOT_RUN; own cleanup je PASS. Word, Gmail-test,
  faktura i ZIP nisu dostignuti u ovom izvrsavanju. Stari kompletni ciklusi se
  ne predstavljaju kao novi scan-to-draft prihvat.

Lokalni programski checkpoint posle korekcije:
`d534e21d6f00f3d4d88a71fe2bf64dfa80fd98a7`, tree
`444f327eaec78362674db9338a010f5c97115839`. Konacni HEAD dodaje samo ovu evidenciju;
njegov SHA/tree i jednakost svih ostalih Git blobova su u spoljasnjem FINAL.json.
Izolovana grana: `codex/night03-output10-503-local-20261224`. Nije pushovana.

## Dokazani lokalni kvar i minimalna LAB korekcija

Isti novi assertion nad starim helperom: `test_unrelated_503_cannot_pass_disabled_control`
**FAIL**, DID NOT RAISE ValueError. Stari helper prihvata503 i kada njegova
allowlisted serverska oznaka kaze MODEL_CALL_FAILED. RED ima source/dirty-patch/
untracked-test otisak i originalni trag; nije obrisan. Posle korekcije isti
assertion je PASS u oba konacna prolaza. To zatvara defekt prihvatne kontrole,
a ne retroaktivno nepoznati produkcioni/CI uzrok.

Promene su ogranicene na sest postojecih LAB fajlova, novi LAB witness i dva
testna fajla. Produkcioni router, PermissionService, AI/provenance, N06 writer,
workflow, SQL i dependencies ostaju identicni38bb.

| Fajl | Korekcija |
|---|---|
|scripts/output10_lab/service_diagnostics.py|LAB-only finite oznake stvarnih raise lokacija i izvrsenih faza; call-through wrapperi, request-local ContextVar, privatni bounded JSONL, usaglasavanje server/browser/SQL dokaza|
|scripts/output10_lab/service_app.py|Instalacija samo u postojecem izolovanom launcheru posle eksplicitnog modelskog dvojnika; originalni HTTP handler i redakcija ostaju; shutdown vraca wrapper-e|
|scripts/output10_lab/service_access.py|Disabled mora imati AUTH_FEATURE_DISABLED i request ID; snapshot pre/posle svakog odbijanja, stvarni PostgREST readback prava pre/posle vracanja; CLI readback bez tajni|
|scripts/output10_lab/service_ingress.py|Jedan isti stvarni V2 klik; pre status assertion-a cuva nezavisan DB presek, ID/reviziju i hash-eve, ili UNKNOWN; nema slepog retry-a|
|scripts/output10_lab/services.py|Read-only entitlement kontrola, obavezno usaglasavanje witness-a u oba ciklusa, allowlisted kopiranje i dekodiranje dokaza cak i posle FAIL-a; postojece own cleanup ostaje|
|scripts/output10_lab/check.py, named_ci.py|Nova provera je ukljucena; zahtevano52 stvarno izvrsena diagnostic node-a, nijedan SKIP nije PASS|
|tests/test_output10_service_access.py, test_output10_service_diagnostics.py|Isti poslovni uslovi; kontrolisani RED/GREEN, source-site/HTTP redakcija, request/thread izolacija, povratak originalnih callable-a, los restore i nesaglasni dokazi|

Nema Auth/DB zamene u stvarnom launcheru, novih dependency_overrides, produktne
dijagnosticke rute ili logovanja prompta, dokumenta, detalja izuzetka, identiteta
korisnika, zaglavlja ili kredencijala. JSONL sadrzi samo request UUID, HTTP,
finite cause i stage/result enum-e. Izvorni HTTP handler dobija isti izuzetak i
vraca isti redigovani odgovor. Nepoznata lokacija ostaje UNKNOWN. Kvar zapisivanja
ne menja503 u uspeh: daje DIAGNOSTIC_UNAVAILABLE i kapija ne moze proci.

## Razdvojene503 grane

| Stvarna lokacija na38bb | Allowlisted oznaka | Granica |
|---|---|---|
|shared/permissions.py, kill-switch|AUTH_FEATURE_DISABLED|Isti stvarni dependency, bez founder precice|
|shared/permissions.py, zavisnosti|AUTH_DEPENDENCY_DISABLED|Policy/dependency pozivi imaju odvojene ENTER/OK/ERROR faze|
|multi_agent.py1501|BACKGROUND_CONTEXT_MISSING|Nema zaobilazenja BackgroundTasks uslova|
|multi_agent.py1510|PROCESSOR_SCOPE_DENIED|Ne menja procesorsku granicu|
|multi_agent.py1436/1448|SOURCE_INITIAL_READ_FAILED / MATTER_LOOKUP_FAILED|Razlikuje pocetno citanje od nedostupne provere vlasnistva|
|multi_agent.py1582|CORRECTION_PROVENANCE_UNAVAILABLE|Snapshot pouzdanosti nije zamenjen fixture potvrdom|
|multi_agent.py1642|RETRIEVAL_SCOPE_DENIED|Nema nove retrieval dozvole|
|multi_agent.py1755|MODEL_CALL_FAILED|Faze razlikuju da li je model wrapper uopste dostignut; SDK constructor/odgovor nisu automatski optuzeni|
|isti site + tacan assertion eksplicitnog dvojnika|MODEL_SOURCE_CONTEXT_MISSING|Usavrsena oznaka samo uz stvarni ERROR/CONTEXT_MISSING; oba obavezna prompt uslova ostaju neizmenjena|
|multi_agent.py1830/1847|SOURCE_RECHECK_FAILED / STYLE_RECHECK_FAILED|Ponovna provera ostaje obavezna|
|multi_agent.py1881/1921|SOURCE_SNAPSHOT_MISSING / STAGING_NOT_CONFIRMED|Izgubljena potvrda nije dokaz odsustva trajnog rezultata|

Strogi dvojnik i dalje zahteva i `P 123/26` i `Osnovni sud u Beogradu` u stvarnom
promptu. Nisu dodati brojevi/sud/tekst u prompt ili fixture radi prolaza. Hipoteze
o izgubljenom potvrdenom polju, policy citanju, procesorskom opsegu, N06 poreklu,
SDK/dvojniku, recheck-u i persist-u ostaju otvorene za stvarni FAIL dok witness
ne identifikuje izvrsenu granu. AST raise-site test nije reprodukcija celog CI-ja.

## Izvrseno i granice dokaza

| Provera | Ishod na programu d534e21d |
|---|---|
|Python3.11.15, seed1354654572, ciljani12 modula|211 PASS,0FAIL/ERROR/SKIP/XFAIL, exit0;52 diagnostic node-a i stvarne susedne N06/agents aplikacione putanje sa imenovanim testnim dvojnicima|
|Python3.13.12, isti skup/seed|211 PASS, isti cvorovi i granice, exit0|
|Source bookends / own temp cleanup|Cist isti SHA/tree, prazan patch, bez untracked; oba cleanupPASS|
|Odlazni pozivi u tim procesima|0 external DNS/TCP pokusaja i0 permitted external; lokalni ASGI/loopback i namerne negativne fake-DNS kontrole nisu stvarni provajderi|
|Stvarni GoTrue/PostgREST/Storage/API/V2 ciklusi|BLOCKED/NOT_RUN na novom programu; Windows, ogranicen docker server-version read8s timeout i izvan sandbox-a; WSL list prazan. Nije pokrenut daemon niti novo okruzenje|
|Puni suite/Production Runtime Parity/novi udaljeni CI|NOT_RUN; starih12 terminalnih rezultata ostaje na07f273c8|
|Pravi Gmail i advokatski prihvat|LIVE_GMAIL_NOT_RUN / LAWYER_ACCEPTANCE_NOT_RUN|

Izvrsene komande i JUnit/node/runtime/network manifesti su u
`night-03/evidence/service-503-recovery-20261224/final-311` i `final-313`.
`run_qualification.py 311` / `313` pokrecu navedeni postojeci izolovani harness;
`qualification_dirty.py` je odvojeno identifikovao RED sa nekomitovanim testom.
Harnes pre-start pokusaji i kasniji jedan pogresno pripremljen AST test ostaju
u istoriji; nisu proglaseni aplikacionim FAIL-om ili prepisani GREEN logom.

## Sacuvane nezavisne kapije i security

PG bootstrap, SQL174-179, Gitleaks helper/policy i oba fiksirana Semgrep pravila
nisu menjani. Blob jednakost vezuje ih za prethodni CI dokaz: cetiri nova PG
node-a stvarno PASS, Gitleaks punih105 commitova0findings, oba cela api.py skena
exit0 bez timeout-a/preskoka. Za konacni novi Git range mora se izvrsiti novi
secret scan; starih105 nije dokaz dodatnih commitova. Buduci12-job krug mora
potvrditi stvarni merge ref/tree/roditelje i isto izvrsenje pre/posle rada.

Sveze javne PyPI/vendor/centralne JSON provere sa UTC/hash manifestom:
Pillow poslednji13.0.0,13.1.0 nije objavljen; vendor navodi buduci13.1.0,
centralni advisory nema first_patched_version. **SECURITY_BLOCKED**.
[Pillow advisory](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9),
[PyPI](https://pypi.org/pypi/Pillow/json).

pypdf pin7.2.0 je ispod [vendor fixa7.4.1](https://github.com/py-pdf/pypdf/security/advisories/GHSA-rvrg-hgq3-7xhv).
PyPI trenutno7.4.2; zasebni [centralni CVE-2026-156183](https://github.com/advisories/GHSA-vqxw-h576-rg95)
je jos unreviewed i opisuje through7.4.2, bez strukturiranog package/fix zapisa.
Odsustvo nalaza u prethodnom feed-u nije dokaz bezbednosti; mapping/patch i
kompatibilnost moraju biti kvalifikovani. Ovde nema pin izmene ili novog izuzetka.
Postojeci audit policy/expiry ostaju nepromenjeni. ROUNDING_POLICY_PENDING,
code/schema rollout174-179 i restore/produkcioni prihvat ostaju zasebni.

## Odvojeni nastavci, bez mesanja u #135

- Model grana: osvezen izvrseni AST inventar,80 fajlova/177 argument-mesta/
  164 literala/0parseerrors; program identican prethodno testiranom433445a1.
  Zvanični API rokovi/protokoli ponovo procitani; bez stvarnih model/audio poziva.
- VAG grana: novi read-only preflight,45 PASS po interpreteru; stvarni ownPG17.9
  manifest daje BLOCKED_VECTOR_EXTENSION_UNAVAILABLE,0upisa/bez LAB seme,
  cleanupPASS. Stvarni Dot i vector/RLS/search ostaju NOT_RUN/BLOCKED.
  Njihovi konacni SHA/tree su odvojeni u FINAL.json i nisu deo ove delte.

## Jedan sledeci korak

Pregledati i zasebno odobriti tacan novi dokumentovani HEAD za push na
**postojecu** PR135 granu i jedan dijagnosticki standardni12-job krug. Postojeci
workflow/guard ostaju neizmenjeni: Test Suite3.11/3.13, tri Production Runtime
posla, sest Security poslova, output10-real-services sa dva fresh ciklusa i
always own cleanup.52 imenovana diagnostic testa moraju stvarno proci; disabled
oznaka, obnovljena prava, server/browser ID i nezavisni sačuvani nacrt su obavezni.
Ne izvrsavati rucno sa izmisjenim GitHub event-om ili drugim checkout-om.

Ovo jos nije zahtev za merge/deploy. Nov CI nije odobren/pokrenut ovom etapom.
Tek stvarna cause/phase evidencija dozvoljava minimalnu korekciju dokazanog
poslovnog uzroka i nastavak Word/EML/faktura/ZIP oba ciklusa.

**NOT_PUSHED / REMOTE_CI_NOT_RUN / NOT_MERGED / NOT_DEPLOYED /
NO_ACTIVATION / NO_PRODUCTION_SQL / NO_NEW_COST.**
