# Night 01 D1 — priprema migracije, bez promene aktivnog modela

Početni commit `182bcc92`. Obavezna zamena GPT-4o/mini NIJE ovim završena.
Nijedna serverska vrednost, provajder, glas/avatar ili aktivan model nisu menjani.

## Statički popis i njegova granica

`python scripts/night01_model_inventory.py --output docs/implementation/NIGHT01_MODEL_INVENTORY.json`
čita samo verzionisani/neignorisan aplikacioni Python iz ovog repoa, AST bez
importovanja aplikacije ili čitanja env-a/tajni. Izvršeno: 81 izvorni fajl,
177 mesta sa model argumentom, 139 gpt4o binding hints, 163 literal reference,
0 parse errors. Svaki red nosi fajl/liniju/source hash, pozivaoca, statički
SDK/ulaz/slike/response-format/token/timeout/exception podatak ili izričito
nerazrešeno stanje. Literal model reference nije dokaz fizičkog poziva;
dinamički aliases/importi/**kwargs nisu potpun runtime graf. Ostala mesta
ostaju u inventaru za narednu kvalifikaciju, nisu masovno prepisana.

Pročitani centralni SDK adapter (`shared/ai_client.py`): Async/Sync OpenAI mogu
biti preusmereni na Azure kad su obe postojeće reference prisutne. Bez njih
ostaje standardni OpenAI. Postoji i istorijski fallback na standardni OpenAI
pri neuspešnom Azure patch-u; nije menjan niti kvalifikovan kao odobrena
poverljiva putanja. Aktivna konfiguracija nije čitana. P/cloud gate ostaje otvoren.
Centralni guard timeout default 60 s važi samo na zaista obuhvaćenom SDK putu;
nije produkcioni dokaz samo zato što se konstanta nalazi u kodu.

## Uska implementirana konfiguracija

| Namena | Pozivalac / SDK | Ulaz / izlaz | Timeout, greške i fallback |
| --- | --- | --- | --- |
| intake_classification | shared/intake_classify.classify_llm / AsyncOpenAI → postojeći _pozovi_classify_api | tekst do 3000 znakova; JSON object document_type/confidence; nema slike; max_tokens 100 | isti centralni guard; postojeći llm_retry 3 transportna pokušaja i 3 parse pokušaja. Nejasan običan rezultat ostaje other/nizak confidence; Office ProcessingDenied propagira. Nije dokaz idempotentnosti stvarnog provajdera. |
| intake_entities | shared/intake_extract.extract_free_text_entities / AsyncOpenAI → postojeći _pozovi_extract_api | tekst: postojeći head4000/tail3000; JSON object 5 slobodnih polja; nema slike; max_tokens 400 | isti postojeći retry/guard, parse3; missing values ostaju null/0, Office ProcessingDenied propagira. Role provere u extract_all_entities ostaju. |

`VINDEX_MODEL_INTAKE_CLASSIFICATION` i `VINDEX_MODEL_INTAKE_ENTITIES` su samo
serverske reference, oba default-a ostaju `gpt-4o-mini`. Ne dodaju URL ni novi
SDK/transport. Request/document ih ne određuje. Neispravna konfiguracija se
zaustavlja pre SDK konstruktora. Postojeće Office/policy provere u pozivanom
writer-u ostaju iste. Namerno nije uveden fallback na drugi ID/provajder.

## Izvršenje i budući kvalitet/trošak

`python ../run_offline_checks.py --analytics-double -q tests/test_night01_model_purpose.py tests/test_intake_classify.py tests/test_intake_extract.py tests/test_office_model.py tests/test_night01_summons.py tests/test_night01_original_duplicate.py --tb=short`:
40 PASS, exit 0, mreža 0 (a443c5575283499791c7a08899dc28cc).
Početni D1-RED.txt: obe namene ignorišu posebnu konfiguraciju, 2 FAIL.
Završni D1-regression.txt: defaults očuvani, svaka namena prima svoj eksplicitni
lokalni ID, 5 neispravnih vrednosti ne stvaraju SDK; Office regression ostaje.
Model adapter je eksplicitni lokalni dvojnik. Nije validacija stvarnog modela.

`tests/fixtures/night01/model_qualification.json` je nezavisan sintetički paket:
poziv uz tužbu, stranke/iznos, nepoznata dostava i kompletna dozvoljena uska
zamena iznosa. Sadrži unapred očekivane ishode i mere po fizičkom pokušaju.
A4 holdout se ne koristi za podešavanje pravila. Novi model, njegove slike/
structured output, pravna ocena, stvarni tokeni, cene i vreme su NOT_RUN / NIJE
MERENO. Budžet u ovom nalogu: nula stvarnih/plaćenih poziva; nikakva naknadna
kvalifikacija nije unapred odobrena. Nema tvrdnje o uštedi ili ceni.
