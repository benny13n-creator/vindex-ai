# #10 financial integration — local corrective checkpoint

Input: documentation HEAD e18bd48e / tree54cff12f; tested program ac57d81d / tree7992a8e0. Main read-only check23 December2026 remains139d5e22. Previous835 targeted passes,29 PG/API/V2 controls,14 finance phases and11 browser regressions remain historical. The original recurring RED and full248 FAIL/260 ERROR are retained, not replaced.

## Contract and smallest implementation

The existing explicit `POST /billing/recurring/{id}/generisi` was the remaining direct invoice writer. No automatic recurring scheduler was found; the API's scheduled `reap_orphan_fakture` is a separate read-only anomaly review. Do not describe the new route as an activated scheduler.

`shared/billing_recurring.py` preserves `_build_faktura_row`, its Python rounding, draft status, RSD, note and existing response fields. The HTTP client cannot supply money. The backend-only `billing_recurring_atomic` checks/locks the exact template, client, owner, current matter and office where present, then commits source-checked quote, invoice number/header, typed entryless snapshot and next schedule together. Ordinary, proforma conversion and#10 share the same actor advisory lock. There are no invented billing_entries, compensating deletes, grants or trigger exemptions.

Event identity is owner + stable template ID + due period; a bound template retains its matter/office provenance. A stale source/revision or another key for an already saved period conflicts. Same key/intent reads the original after restart. Unknown response permits one read, never a second blind write. The saved snapshot remains the durable outbox for the existing idempotent immutable audit writer. An inactive template cannot create another invoice.

The ordinary UI persists pending recurring intent before HTTP. A lost reply survives refresh even if the server now displays the next period. Only confirmed success or an explicit source-stale denial resolves that pending pointer. The following intentional click may then create the next period. Legacy clients without period/key have one stable first-intent key and get an explicit409 on replay; they cannot silently advance the schedule again.

## Schema and rollout boundary

179 is an **unapplied review/LAB proposal**. The e18 version is preserved in Git and the private historical manifest.174–178 are unchanged. The revised179 adds one INVOKER/service-only recurring RPC and two nullable source columns with a unique owner/template/period index and explicit complete snapshot constraint. It preserves historical entryless headers without guessing their provenance or backfilling them. It still refuses broken billed/ref/owner/matter links and duplicate business audit. Historical entryless records require operator classification, not automatic repair.

No production schema compatibility claim follows from CODE_OFF. Missing179 means invoice writes stop safely. Future rollout requires independently confirmed target/schema, backup+restore and operator, a write-drain maintenance window, reviewed raw174–179 prefixes and exact postconditions, then the compatible application. Old processes must not keep writing while179 is installed. Failure beforeCOMMIT rolls the proposal back; uncertain migration acknowledgement requires catalog readback. AfterCOMMIT use safe-stop/forward recovery; never remove guards, drop financial rows, recycle numbers or restore an older writer into active financial traffic. Existing retention/account deletion policy and the prior ordinary half-cent rounding difference remain separate review conditions.

## Evidence commands

```text
python -m scripts.output10_lab.legacy_invoice --output <owned-evidence>
python -m scripts.output10_lab.recurring_browser --output <new-owned-evidence>
python -m scripts.output10_lab.check --output <owned-evidence> --tokenizer-cache <existing-cache>
python -m scripts.output10_lab.service_schema_pg --output <owned-evidence>
```

The native command uses real newly owned PG17/RLS/API and explicit synthetic Auth/native SQL transport doubles. It is not GoTrue/PostgREST. The browser intent test uses real Chromium and the existing JS function with named session/HTTP doubles. The123 local unit/admission checks passed with no skip/xfail before the final source freeze. Preliminary native runs exposed and preserved a text/UUID comparison error, a fixture using the wrong pre179 role, a mistaken comma-decimal PDF expectation (the unchanged renderer uses`:,.2f`), and a source-fingerprint failure when an unrelated file changed during execution. None is a final-candidate PASS.

The existing Ubuntu real-service launcher now requires the recurring OFF create/restart/replay/foreign/readback step too, alongside both complete#10 cycles. Workflow branch/origin/actual merge-ref guards are unchanged. Local Windows has no Docker; no remote execution is authorized. Both real-service cycles remain NOT_RUN until actually executed, never inferred from unit verdict inputs.

## Full-suite diagnosis and external gates

Private `finance-integration-20261223/OLD-508-INVENTORY.json` lists every old248 failure and260 error with node and trace. A separate detached main and identical offline Python3.11 harness are used for comparison. Owned venv fixes the broken Windows CA-root lookup without disabling certificate checks; canonical test clusters live only in a fresh short-path workspace TEMP. Reserved fake hosts and the canonical cold-start fixture's invalid Pinecone key receive named negative transports, never successful service results or external connections. Calibration on untouched main executed49 PASS. Full main/final results are pending and must be recorded separately; no global Auth/DB success doubles are installed.

Fresh public PyPI/vendor checks23 December show13.0.0 remains latest, fixed13.1.0 release/tag JSON404 and no fixed wheels. Documentation browsing still labels13.1.0 unreleased; the metadata collector's documentation request failed and is recorded separately. No dependency pin, ignore or scanner change. Real Gmail remains BLOCKED without the specifically approved user/client/consent grant; local issuer/create/read evidence does not prove that grant. No real send, production call, push, CI, merge, deploy or activation occurred.

Decision at this checkpoint: **NO_GO; qualification in progress**. Final SHA-linked results and one current approval packet will supersede this status explicitly; S12/S13 historical boundaries remain unchanged.
