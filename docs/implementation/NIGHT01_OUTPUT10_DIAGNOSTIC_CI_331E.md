# PR #135 — diagnostic CI 331e and local startup correction

Current record: 24 December 2026. **NO_GO_RELEASE / SECURITY_BLOCKED.**
Exactly one authorized fast-forward push and one standard pull-request CI round,
all attempt 1; all 12 required jobs terminal: **10 SUCCESS / 2 FAIL**.
Four relevant workflows completed; 14 other branch-restricted workflows were
SKIPPED and are not counted as PASS. No rerun, second push, merge or deploy.

## Identities and pre/postflight

- [Draft PR #135](https://github.com/benny13n-creator/vindex-ai/pull/135), same-repository branch
  codex/night01-output10-local-20261221.
- Approved remote head: 331e0f3e686d93d3447ddb01afb129a31ddb22e5.
- Base and postflight main: 139d5e22003c68c4dc7c7c23b29dc5b20ec605d0.
- Actual GitHub integrated checkout: 10a31841abac2f37e5b6580b5d8d8171a2618ef1.
- Integrated tree: 9f82a168025e83bbc9690d05506c189f8ca0e0d2.
- Parents, in order: 139d5e22003c68c4dc7c7c23b29dc5b20ec605d0, 331e0f3e686d93d3447ddb01afb129a31ddb22e5.
- All 12 job source receipts match that actual integrated source. Regular jobs
  carry before/after receipts; failed service carries actual preflight/source/result
  receipts. No after-execution receipt was invented for the failed service.
- Clean approved checkout checked before push; normal push exit 0. GitHub PR/main/
  merge re-read after the round: unchanged, Draft still true.
- Existing Render vindex-ai srv-d7fvttpj2pic7383bc7g / owner
  tea-d7fvkmn7f7vs73dk4ld0: branch main, autoDeploy no / trigger off,
  previews generation off, pullRequestPreviewsEnabled no. Settings unchanged.
- Public repository / existing standard Ubuntu runner. Actions budget and spend
  re-read before/after: USD 0 / USD 0, Usage blocked. No plan, limit, runner,
  cloud resource or billing change. Additional cost 0 as observed at postflight;
  no future billing guarantee is inferred.

## The authorized round — actual terminal jobs

| Job / actual log | Conclusion | Observed result and limit |
|---|---|---|
| [output10-real-services](https://github.com/benny13n-creator/vindex-ai/actions/runs/51585855793/job/159438940632) | FAILURE | OUTPUT10_APP_NOT_READY; c1 before browser; c2 NOT_RUN; cleanup PASS |
| [Byte-compile on production Python (3.11)](https://github.com/benny13n-creator/vindex-ai/actions/runs/51585855632/job/159438940761) | SUCCESS | Production Python 3.11 byte-compile |
| [Build production image and boot-check it](https://github.com/benny13n-creator/vindex-ai/actions/runs/51585855632/job/159438941226) | SUCCESS | Production image / import / boot + OCR contracts; see exact step log |
| [Import app + full suite on production Python (3.11)](https://github.com/benny13n-creator/vindex-ai/actions/runs/51585855632/job/159438941633) | SUCCESS | 16,478 PASS / 82 SKIP / 2 XFAIL / 13 subtests; 67 OCR preflight PASS |
| [dependency-scan](https://github.com/benny13n-creator/vindex-ai/actions/runs/51585855664/job/159438940276) | FAILURE | Pillow 13.0.0 / CVE-2026-137940; pip-audit exit 1 |
| [semgrep-core](https://github.com/benny13n-creator/vindex-ai/actions/runs/51585855664/job/159438940617) | SUCCESS | Core + both whole-api targeted supplemental rules PASS |
| [secret-scan](https://github.com/benny13n-creator/vindex-ai/actions/runs/51585855664/job/159438940691) | SUCCESS | Action 30 commits + full-range supplement 107 commits, 0 findings |
| [sast-full](https://github.com/benny13n-creator/vindex-ai/actions/runs/51585855664/job/159438940716) | SUCCESS | Informative: 2,097 findings, including 11 HIGH; no new finding identities |
| [semgrep-full](https://github.com/benny13n-creator/vindex-ai/actions/runs/51585855664/job/159438940795) | SUCCESS | Informative: 63 findings, including 15 ERROR; no new finding identities |
| [sast-core](https://github.com/benny13n-creator/vindex-ai/actions/runs/51585855664/job/159438940810) | SUCCESS | Blocking HIGH core PASS |
| [pytest (Python 3.11)](https://github.com/benny13n-creator/vindex-ai/actions/runs/51585855685/job/159438940176) | SUCCESS | 16,362 PASS / 188 SKIP / 2 XFAIL / 13 subtests |
| [pytest (Python 3.13)](https://github.com/benny13n-creator/vindex-ai/actions/runs/51585855685/job/159438940802) | SUCCESS | 16,362 PASS / 188 SKIP / 2 XFAIL / 13 subtests |

SUCCESS of informative scanners is not zero findings. Both reports were downloaded
from this run, ZIP digests matched GitHub artifact metadata, then compared by
finding identity/file/rule/severity to 38bb. No new finding identities; one Bandit
B105 adjacent-code context changed when diagnostics count became 52. No suppression.

Full-suite node inventories reconcile against the prior run: no unexplained lost
nodes, no new parsed skip or changed XFAIL. +52 diagnostics cases actually executed.
The additional PASS on Python 3.11 and production replaces an existing conditional
scale-test skip: unchanged source requires all three prior measurements. Saved
actual execution order explains the transition; it is not an application improvement.
Four required PG-bootstrap nodes actually PASS in all three full-suite runs.
Historical SKIP/XFAIL are retained, not counted as newly qualified functionality.
The production OCR log explicitly reports missing Serbian language packages and
review signals for synthetic examples; test SUCCESS is not complete OCR-language
or legal accuracy acceptance.

## Service failure — preserve the boundary

Observed CI failure: **OUTPUT10_APP_NOT_READY**, phase APP_START_BEFORE_BROWSER,
class ValueError in exported failure envelope. Real PG17.6/bootstrap and synthetic
service fixture completed, then c1 failed to start the app. c2 did not execute.
Initial independent DB readback: A drafts/jobs/documents empty, invoices 0; the
single B draft is an explicit negative-control fixture, not generated output.
There was no positive agents/run request, no after-agent DB readback and no
browser/agent diagnostic evidence. Therefore the earlier 38bb HTTP 503 remains
**UNKNOWN / NOT_REEXECUTED**, not fixed or newly reproduced by this round.
Disabled-entitlement reason/restore protocol was NOT_RUN_REAL_SERVICES; generic
503 is never accepted as its evidence.

All 13 actual exported artifacts are decoded and hash-checked. c1/final cleanup
receipts confirm no own containers, networks, volumes, private cycle directories
or temporary build image remained. The service has no two-cycle PASS.
Word, test Gmail, invoice and complete ZIP in this round: NOT_RUN_DEPENDENCY_STOP.

## Minimal local RED / GREEN correction — not pushed

Tested local program: dadc05bea7367aa2fe17f2a7cc4cc24562434ad9.
Program tree: 173ded979293278673ee3f7fba67f694cd0c4145. Base is approved 331e, separate local branch
codex/night03-output10-startup-local-20261224.

The new LAB factory introduced an unconditional app.add_event_handler call.
On the pinned real FastAPI 0.135.3 / Starlette 1.3.1, FastAPI has no such method:
the same actual make_app call deterministically raises AttributeError at line 45.
RED is preserved on 331e. The CI exported readiness failure, not the inner startup
trace; this locally proven defect is sufficient to prevent start, but that absent
trace is not fabricated and says nothing about the previous agent-503 branch.

One-line correction uses app.router.add_event_handler('shutdown', restore).
The same real-factory/lifespan assertion becomes GREEN: restore is absent before
shutdown and called exactly once at shutdown. External setup doubles are named
for base LAB app construction, ingress, transport barrier, Google and diagnostics
installation. Real FastAPI factory/lifespan is tested; this is not GoTrue/RLS/DB/
worker/browser acceptance and no real provider call was made.

| File | Necessary change |
|---|---|
| scripts/output10_lab/service_app.py | Register diagnostic restoration on supported router lifecycle |
| tests/test_output10_service_startup.py | Actual-factory/lifecycle RED→GREEN regression |
| scripts/output10_lab/check.py | Include regression in local check |
| scripts/output10_lab/named_ci.py | Require its one actual execution in named CI receipt |

Local results on the same clean program:
Python 3.11.15: 212 PASS, exit 0; Python 3.13.12: 212 PASS, exit 0.
Both: 0 FAIL/ERROR/SKIP/XFAIL; source unchanged; temporary test cleanup PASS.
Existing 52 diagnostics, strict model prompt, restore/DB evidence requirements and
negative access checks remain in the 13-module regression set. No production router,
permissions, writer, SQL, dependency, workflow or audit policy was changed.
New local program CI and real-service cycles: NOT_RUN. Full suites above belong
only to the approved integrated 331e source and are not transferred to this program.

## Security and remaining decisions

- dependency-scan FAIL: installed Pillow 13.0.0, CVE-2026-137940, pip-audit 2.10.1.
  Existing two ignore IDs unchanged; three ignored records remain mapped to the
  prior exception policy. python-jose exception expires 2027-01-09, no extension.
- Installed pypdf 7.2.0 is not qualified as universally safe by an absent audit hit;
  the previously open vendor/advisory review remains open.
- Gitleaks 8.30.1 supplement scans all 107 relevant commits, 0 findings.
- Semgrep OSS 1.190.0 supplements: subprocess jQTn54Y (4.086 s) and system-call
  9lT4bG4 (4.044 s), entire api.py, exit 0, no findings/errors/timeouts/skips.
  Rule hashes, loaded rules, file blob and SHA-256 are in CI-VERIFIED.json.
  api.py blob a5e7d3a4c2c04b34835a47fe14b4d7e9e11a69f0,
  SHA-256 66a2b86072a1a401d8ee79ac9db0c1fb0a415c2bd1414eb8c44bc035b65a086e.
  This supplements these identified revisions, not historic rule revision proof.
- ROUNDING_POLICY_PENDING, REAL_GMAIL_NOT_RUN, LAWYER_ACCEPTANCE_NOT_RUN and
  production rollout decisions stay separate. No actual Gmail/grant/send.
- FEATURE_OFF settings unchanged. No production SQL/data, merge, deploy or activation.
  Separate model migration / VAG work is not included in this correction.

## Reproduction and evidence

Outside-repository immutable evidence root for this execution:
night-03/evidence/ci-331e0f3e-20261224 (under the approved local workspace).
Read GITHUB-SOURCE.json, POSTFLIGHT.json, ALL-12-JOBS.json, CI-VERIFIED.json,
INVENTORY-REVIEW.json, SECURITY-DELTA.json, STARTUP-CAUSE.json,
LOCAL-REPAIR-VERIFIED.json, real-services/, startup-red/, local-green-311/,
local-green-313/, logs/ and artifacts/. Exact commands, interpreter/runtime
inventories, JUnit/node IDs and cleanup receipts are retained; FINAL.json and
SHA256.json identify the local documentation checkpoint and evidence hashes.
Earlier REDs and original CI artifacts are retained.

Executed local command wrapper (once per interpreter; no remote operation):
python night-03/evidence/ci-331e0f3e-20261224/run_local_green.py 311
python night-03/evidence/ci-331e0f3e-20261224/run_local_green.py 313
The saved command JSON expands interpreter and qualified offline harness plus all
13 selected modules. The RED uses the same factory assertion against old 331e.
Review-only checks: git diff --check; complete correction diff; unchanged source
receipts for both tested programs. No repeat of the two full suites for docs alone.

Next concrete step: review the final local startup correction SHA/tree recorded
in FINAL.json, then separately authorize one new exact-candidate CI round if
desired. No second push/CI is performed under the exhausted 331e authorization.
Release remains NO_GO until real services and Security plus remaining release
decisions are qualified. NOT_MERGED / NOT_DEPLOYED / NO_ACTIVATION / NO_NEW_COST.
