# PR135 — 3d413fc6 diagnostic round and OCR-finalization correction

Current checkpoint: 24 December 2026. **NO_GO_RELEASE / SECURITY_BLOCKED.**
Exactly one authorized normal push and one synchronize CI round, all attempt 1,
all 12 jobs terminal: 10 SUCCESS / 2 FAIL.
No rerun, second push, merge, deploy, production SQL, actual Gmail or activation.

## Source identities and actions

[Draft PR135](https://github.com/benny13n-creator/vindex-ai/pull/135) remains on
codex/night01-output10-local-20261221, same head/base repository.
Approved pushed head: 3d413fc6b734c4dac58cc713be6d893aeb7f3649.
Actual base/main: 139d5e22003c68c4dc7c7c23b29dc5b20ec605d0.
Actual integrated GitHub checkout: a7a36fbd85fd1172ba0527aea13ec68708ea05f9.
Tree: c96dc1726e85c833597d5ad1067e23af5a7f931e.
Parents in order: 139d5e22003c68c4dc7c7c23b29dc5b20ec605d0, 3d413fc6b734c4dac58cc713be6d893aeb7f3649.
Actual source receipts for all 12 jobs match those identities, before/after for
regular jobs and actual preflight/result/browser source for failed service.
No old PASS or caller-supplied SHA is substituted for these receipts.

The original checkout was clean and its ancestry/origin checked. PUSH-INTENT and
PUSH.json record one normal fast-forward push, exit 0. No dispatch or rerun.
Render vindex-ai existing srv-d7fvttpj2pic7383bc7g / workspace
tea-d7fvkmn7f7vs73dk4ld0: autoDeploy no, trigger off, previews generation off,
pullRequestPreviewsEnabled no. main-only service and all configuration unchanged.
Public repo, existing standard Ubuntu runner, no larger/new resources. Actions
budget/spend USD0/USD0, Usage blocked, read-only fresh check; no billing changes.
POSTFLIGHT.json records the final fresh PR/main/Render/budget state separately.

## The actual 12 jobs

| Actual job / log | Terminal conclusion |
|---|---|
| [output10-real-services](https://github.com/benny13n-creator/vindex-ai/actions/runs/51592195772/job/159460040921) | FAILURE |
| [Import app + full suite on production Python (3.11)](https://github.com/benny13n-creator/vindex-ai/actions/runs/51592195768/job/159460042088) | SUCCESS |
| [Byte-compile on production Python (3.11)](https://github.com/benny13n-creator/vindex-ai/actions/runs/51592195768/job/159460042396) | SUCCESS |
| [Build production image and boot-check it](https://github.com/benny13n-creator/vindex-ai/actions/runs/51592195768/job/159460042483) | SUCCESS |
| [secret-scan](https://github.com/benny13n-creator/vindex-ai/actions/runs/51592195648/job/159460040661) | SUCCESS |
| [semgrep-full](https://github.com/benny13n-creator/vindex-ai/actions/runs/51592195648/job/159460041009) | SUCCESS |
| [semgrep-core](https://github.com/benny13n-creator/vindex-ai/actions/runs/51592195648/job/159460041047) | SUCCESS |
| [sast-full](https://github.com/benny13n-creator/vindex-ai/actions/runs/51592195648/job/159460041083) | SUCCESS |
| [sast-core](https://github.com/benny13n-creator/vindex-ai/actions/runs/51592195648/job/159460041107) | SUCCESS |
| [dependency-scan](https://github.com/benny13n-creator/vindex-ai/actions/runs/51592195648/job/159460041669) | FAILURE |
| [pytest (Python 3.11)](https://github.com/benny13n-creator/vindex-ai/actions/runs/51592195595/job/159460040709) | SUCCESS |
| [pytest (Python 3.13)](https://github.com/benny13n-creator/vindex-ai/actions/runs/51592195595/job/159460041229) | SUCCESS |

- Python3.11: 16362 PASS / 189 SKIP / 2 XFAIL / 13 subtests; 0 FAIL / 0 ERROR.
- Python3.13: 16363 PASS / 188 SKIP / 2 XFAIL / 13 subtests; 0 FAIL / 0 ERROR.
- Production3.11: 16478 PASS / 83 SKIP / 2 XFAIL / 13 subtests; 0 FAIL / 0 ERROR.
- New startup assertion really executed; all required named/PG bootstrap checks
  in their receipts executed. Existing historical SKIP/XFAIL remain visible.
- Python3.11 and production aggregate scale test changed from PASS to preexisting conditional
  SKIP: same source blob fa0ef0367d3fd0d3bcd95e1664a87dfcfc4adf93.
  Actual3.11 order was sizes100,1000,aggregate,size1; production ran aggregate first.
  Aggregate requires all1/100/1000.
  All three size cases passed; aggregate did not execute and is NOT counted PASS.
  Raw INVENTORY-REVIEW retains REVIEW_REQUIRED there; SCALE-SKIP-TRANSITION documents
  the reviewed cause. No skip or randomization was added/changed. Other inventory
  differences, if any, remain explicitly listed rather than hidden by totals.

## Real service evidence and exact 503

c1 genuinely started the configured LAB app, passed real GoTrue login, the
internal /api/version identity assertion (identity_proven true and commit equal
to actual integrated SHA), and six entitlement/access negatives. This is not the
prior APP_NOT_READY. The exported browser progressed beyond version validation
to REAL_SCAN_TO_SAVED_DRAFT. The configured command is python -m
scripts.output10_lab.service_app and LAB-only server receipts show that instrumentation
actually served requests. Raw Docker Config.Cmd and raw /api/version body were
not exported; SERVICE-VERIFIED identifies this assertion-derived evidence limit.

Real PG17.6, GoTrue, PostgREST, Storage/API/V2/Chromium and real Tesseract5.5.0 with
eng/srp/srp_latn ran in an owned internal c1 cluster. Two physical inputs accepted,
five fields explicitly confirmed, original download/hash checks completed,
same receipt replay returned the same job, invalid input created no job.

Positive agents/run: HTTP503, exact cause **MODEL_SOURCE_CONTEXT_MISSING**.
POLICY, DEPENDENCIES, PROCESSOR, SOURCE_INITIAL, CORRECTIONS and COMPOSITION all
returned OK. MODEL entered then ERROR/CONTEXT_MISSING; STAGING not reached.
Server request ID matches browser receipt. Independent SQL immediately before
and after: two jobs and zero A drafts, one positive attempt. Thus this 503 is
FAIL, not an allowed disabled-mode outcome or a saved-draft PASS.

Disabled negative independently recorded AUTH_FEATURE_DISABLED, equal before/
after business hashes, and entitlement restoration/readback exactly matched.
Basic/revoked/expired were403, foreign matter404; all had zero business change.
C1 fails at OUTPUT10_CANONICAL_DRAFT_HTTP, wrapper
OUTPUT10_BROWSER_ACCEPTANCE_FAILED. C2 NOT_RUN_DEPENDENCY_STOP.
Word / test Gmail / invoice / complete ZIP this round: NOT_RUN_DEPENDENCY_STOP.
All21 exported artifacts preserved/decoded with hashes. c1 and final cleanup PASS:
no own containers/networks/volumes/private directories/build image remained.

## Reproduced cause and minimal local correction

Local tested program: a91093748b49fd7932c21a0e1f20feb1bf4bc0e4; tree 0c5b419656329460eb7b72add6ab8e44c2848a50.
Separate local branch codex/night03-output10-context-local-20261224, based3d413fc6.
NOT_PUSHED / CI_NOT_RUN / REAL_SERVICES_NOT_RUN for the correction.

The worker reads the durable ocr_language and enters selected(eng). The ordinary
finalizer's owned job SELECT omitted that column and re-extracted without the
language context. When additional language packs exist, fallback chooses
srp+srp_latn+eng, independently of the reviewed source's eng policy.
This is a production finalizer defect, not just a model-double discrepancy.

Controlled normal HTTP/worker/finalizer/N06 proof on original router:

- original bytes unchanged;
- observed language contexts [eng, None];
- real native OCR on the same frozen B4 PDF with three installed packs produced a
  different finalization text; case number remained but expected court string was
  absent from the actual composed prompt;
- the same expected continuity/negative oracle gives4FAIL/1PASS on old router.
Native local engine5.5.6 and exact binary/three pack hashes are in LOCAL-OCR-TOOLS.
This corroborates the observed model-source CI branch; no hidden CI prompt text
or unexported original field value is invented. A final real-service rerun of the
fix remains required, especially with CI Tesseract5.5.0.

Correction: only under the existing source-policy flag, SELECT durable ocr_language
and enter the same selected context around asyncio.to_thread(extract). OFF keeps
the previous SELECT and legacy behavior, without requiring the new column.
No language choice from browser memory, auto-detected replacement or model output.
Existing ownership filter, RLS, reviewed values, model-source guard, financial
writer, schema, original bytes and code outside this extraction path stay intact.
No migration, dependency, workflow or production configuration change.

| File | Reason |
|---|---|
| routers/smart_intake.py | Read and preserve durable source language during finalization |
| tests/test_output10_confirmed_context.py | Four HTTP/worker/composition/OFF/missing-invalid-policy cases |
| tests/output10_context/native.py | Explicit real local OCR same-input continuity proof |
| scripts/output10_lab/check.py | Include new four-case regression |
| scripts/output10_lab/named_ci.py | Require four real executions in future CI receipts |

GREEN on same clean tested program: **266PASS each on Python3.11.15/3.13.12**,
exit0, zeroFAIL/ERROR/SKIP/XFAIL, source unchanged, cleanupPASS. Includes the
existing diagnostic/access/scan/launcher/N06/agent/admission/concurrent-finalize
regressions. Native OCR is real; Auth/DB/Storage in these local regressions are
explicit named doubles. Not a new GoTrue/PostgREST/RLS/browser cycle or model
quality validation. A preliminary isolated N06 reader/composer supplied with
worker eng text already passed on old code, so it was not broadly rewritten.
Local fixture-language setup errors and partial-fix REDs remain recorded as such,
not misclassified as initial application failures.

## Security: execution is not zero findings

- dependency-scan FAIL: actual Pillow13.0.0 / CVE-2026-137940, pip-audit2.10.1 exit1.
  Existing two ignore IDs unchanged. Three ignored records retain their prior
  policy/alias mapping; python-jose expiry2027-01-09 unchanged, no extension.
  pypdf7.2.0 presence/absent audit hit does not close prior vendor qualification.
- Full Gitleaks supplement8.30.1: all109 actual relevant commits, exit0/0findings,
  policy unchanged, clean checkout. Action's30 commits alone is not that proof.
- Semgrep OSS1.190.0 pinned supplements over entire415808-byte api.py:
  subprocess jQTn54Y4.750s and system-call9lT4bG4 4.893s, exit0, no
  findings/errors/timeouts/skips, exact loaded-rule hashes/CLI/core/file receipts.
- Ordinary core and full sweeps each retain one system-call timeout in api.py.
  Informative full report has63 findings (15ERROR), Bandit2097 (11HIGH), no new
  finding identities compared to331e. Loaded pinned supplements pass, but are not
  proof of an unrecorded registry-rule revision. Full sweep timeout remains
  explicit, not erased or called a zero-error complete sweep.

## Reproduction and handoff

Evidence root: night-03/evidence/ci-3d413fc6-20261224 in the approved local workspace.
Read FINAL.json/FINAL_REPORT.md/SHA256.json; GITHUB-SOURCE/PREFLIGHT/POSTFLIGHT;
CI-VERIFIED/INVENTORY-REVIEW/SCALE-SKIP-TRANSITION/SECURITY-DELTA/
SECURITY-SUPPLEMENTS/SERVICE-VERIFIED/LOCAL-REPAIR-VERIFIED; logs/, artifacts/,
real-services/, native-original-red/ and local-final-311/313.
All old RED and prior proof directories remain preserved.

Executed wrappers, with exact interpreter/harness/node argv inside command JSON:
python night-03/evidence/ci-3d413fc6-20261224/native_original_red.py
python night-03/evidence/ci-3d413fc6-20261224/local_final.py 311
python night-03/evidence/ci-3d413fc6-20261224/local_final.py 313
Old-source probe restores the exact pending local file in finally; no force reset,
cleanup of unrelated resources or remote rerun. diff --check PASS on final delta.
Docs-only final checkpoint identity and non-doc blob equality to tested program
are recorded in FINAL.json; earlier commit/tree is not used to identify new bytes.

Next concrete step: separately approve the final local correction HEAD/tree in
FINAL.json for a new exact-candidate CI round with both service cycles. No second
push or CI is performed using the exhausted3d413fc6 approval. Pillow remains
release blocker. ROUNDING_POLICY_PENDING, actual Gmail, lawyer acceptance and
production rollout remain separate. NOT_MERGED / NOT_DEPLOYED / NO_ACTIVATION /
NO_PRODUCTION_SQL / NO_NEW_COST.
