# Lab applicability and explicit release limits

| Boundary | Lab source / actual evidence | Applicability and unknown |
|---|---|---|
| App content | Actual PR execution SHA/tree, source manifests | Only tested public baseline. Unpublished synthetic verticals are not included |
| Auth | Official GoTrue image/config; real admin creation and password login | Lab HS256 JWT, short lifetime; production issuer/signing/JWKS/session setup must be established from approved saved evidence |
| Database/RLS/RPC | Verbatim repository SQL, official Postgres/platform schemas; actual role metadata, positive/negative requests | Source-to-lab proof. Production applied migration set, policies/grants/membership and definer ownership remain UNKNOWN absent saved admissible metadata |
| App/worker identity | Existing `_get_supa` uses service key; actual worker and source-function probe use this same identity | No fictitious separate worker role. No claim that RLS alone confines service_role; actual caller predicates are tested |
| Storage | Source 073 private intake-dokumenti bucket; real encrypted object/readback/restart | No new user object policies invented. Production bucket/object policies/configuration and provider durability remain unproven |
| Queue and context | Actual IntakeWorker/claim API + separate real-Auth/DB RAG ACL barrier probe | Source-function test does not certify every production privileged/background path or instant JWT invalidation |
| AI/vector | Explicit model/vector doubles in CI-only app entry, all containers on internal network | No external retrieval quality, legal quality or provider/egress parity proof |
| Recovery | Restart own Storage with own volume; exact project cleanup; fresh second cycle | Not production DB/Storage backup, restore, key recovery or retention/legal-hold proof |
| Region and processing | Standard GitHub runner, synthetic documents only | Not an EU or confidential production processing boundary |

Already-saved R13 target assessment reports absent current production parity;
the separate current authorization permits creation of this CI lab anyway.
P10 is not edited and Sprint11 remains frozen. No new production SQL, hosted
project/dashboard/secrets inspection or cloud probe is performed.

LAB_OPERATIONAL requires actual ownership/network/readiness. LAB_ACCEPTANCE_PASS
requires the complete expected executed set and cleanup. GATE_13_4_PASS also
requires all relevant current-candidate boundaries and admissible configuration
applicability evidence. Do not promote a laboratory pass into beta GO.

13.5 processor/privacy and 13.6 recovery remain separate unexecuted gates;
13.7–13.10 are not advanced by this package. N07, N12, P production, S3 provider,
legal quality and deployment status are not upgraded.
