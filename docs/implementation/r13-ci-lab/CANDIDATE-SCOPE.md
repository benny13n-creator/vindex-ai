# R13.4 baseline CI qualification — no merge or deploy

Base: `779d913d1f1058b1713b4eeefc6eb9dfdc5f9d73`, complete tree
`0df4294c68536a56f0fe9f075fbc73afae856f68`, public `benny13n-creator/vindex-ai`.
Review branch: `codex/r13-4-auth-db-storage-ci`.

This is current public baseline qualification, not a final integrated beta
candidate or qualification of unpublished S04–S12 code. Runtime records the PR
head, base, actual merge-ref checkout and complete tree before execution.

| Candidate path | Caller / DB identity | Objects and authorization | Required evidence |
|---|---|---|---|
| `api.py::predmet_upload_auto_analyze`, POST `/api/predmeti/{id}/upload` | Real GoTrue user; app uses actual service_role | PermissionService/feature_registry, owner predicate, encrypted original in private intake-dokumenti; predmet_dokumenti, usage | Positive HTTP→real DB/Storage, byte readback; failed Storage forbids downstream; overlapping requests and replay |
| `api.py::predmet_dokument_download` | Real user; same app service identity | Matter owner, document owner + matter, tombstone, AES-GCM | Own original works; other tenant/matter/header forgery denied; revoke removes cached access |
| `shared/deps.py`, `shared/permissions.py` | Actual Auth user, service-backed profile reads | Actual SDK verification + existing local JWT fallback; entitlements from versioned SQL | Anonymous/invalid/expired tokens; real refresh revocation distinguished from access-token lifetime |
| `routers/smart_intake.py`, `/api/smart-intake/documents`, `/jobs/{id}` | Actual user and actual queue/worker service identity | enqueue/claim RPC, persistent job + original, actual IntakeWorker | Actual background completion/review, own read and cross-user denial |
| `shared/rag_acl.py::dozvoljeni_predmeti` | Separate test worker derives user via real Auth, queries real PostgREST | Current owned/delegated live matter set | Barrier between identity and original ACL query; revoke then exclude revoked matter while a different allowed matter remains |
| Direct PostgREST / Storage | Real user JWT vs service_role | Source RLS/grants and source private bucket; no invented per-user Storage policy | Own SQL control, foreign row/mutating ID rejected; private object cannot bypass app; service control succeeds |
| Source `deduct_credit` RPC | Actual PostgREST service/user role | Original SECURITY DEFINER function and source EXECUTE restrictions | Service positive first, user denial and unchanged balance |

Allowlist: new `.github/workflows/r13-auth-db-storage-lab.yml`,
`scripts/r13_ci_lab/*.{py,json}`, `docs/implementation/r13-ci-lab/*.md` only.
No application, migration, production configuration, dependency or existing
workflow changes. Public commits start from the public base; private local
snapshot ancestry and evidence directories must not be published.

Source SQL is applied in `schema.py` order, including necessary existing
profile, feature-registry, intake, document and tombstone migrations. Actual
owner/BYPASSRLS/RPC metadata is captured from this lab, never asserted from names.
Complete files are applied except migration 147: its exact section 3 worker RPC
statements are selected without modification. Full-source and executed-section
hashes are both recorded. Unrelated view/V2 portions are not claimed as tested;
they are not replaced with toy definitions to satisfy the migration.
The source-function worker probe is not generalized into all production worker
paths. Production configuration parity remains separately UNKNOWN.

17 expected runtime nodes live in `acceptance.py::EXPECTED`; an empty, skipped,
failed or incomplete set cannot yield LAB_ACCEPTANCE_PASS. Real service results
are separate from unchanged PR90 synthetic SDK regressions.
