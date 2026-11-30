# Bounded public CI publication / zero new spend

Authorization: founder's user-supplied R13.4 AUTHORIZED_EXECUTION_ORDER, dated
2026-11-29, delivered 2026-11-30. It authorizes this synthetic CI stack, test SQL,
review branch/PR and cleanup. It forbids merge, deployment, hosted projects,
production connections/data/secrets and paid capacity. No digital signature or
separate platform approval is claimed.

The repository is public. New job: standard GitHub-hosted `ubuntu-24.04`, one
Python 3.11 job, 45-minute bound, two sequential disposable cycles. GitHub's
current billing documentation makes standard hosted runner execution free in
public repositories and excludes job logs/summaries from artifact storage.
No larger/self-hosted runner, new Actions cache, upload-artifact, Packages upload,
custom image storage or cloud resource is used by this workflow. Images and
temporary local build layers exist only on the ephemeral runner.

Reference: https://docs.github.com/en/billing/concepts/product-billing/github-actions

Workflow token is `contents: read`, no OIDC/environment/repo secrets. Checkout
credentials are not persisted. Actions are pinned to observed official commit
IDs. Only same-repository PR events from the exact review branch run the lab;
no pull_request_target, privileged fork checkout or workflow_dispatch dependency.

Existing tests/security/runtime workflows remain unchanged. Existing cron jobs
are scheduled/manual rather than review-branch deploy triggers. Existing V2
workflow is push-scoped to its named feature/release branches. Read-only Render
configuration inspection on preparation confirmed main-only autodeploy and
preview generation off / pullRequestPreviewsEnabled=no. No Render setting was
changed. This branch is never merged; no commit-message trick or [skip ci] is
used to substitute for trigger verification.

Before public ref creation, check the exact file allowlist and source hashes.
Publish only those blobs on the actual public ancestry. Local evidence/raw
handoffs, .env, keys, metadata snapshots and historical sprint trees stay local.

Runtime images come from the versioned official Supabase Docker definition at
`sources.json`'s immutable upstream commit. Downloaded source bytes must match
their SHA-256; pulled image tags are frozen to observed immutable local image
IDs before execution and their actual RepoDigests recorded. The chosen official
container path uses no CLI/host installation. CLI v3 changelog was reviewed;
no obsolete CLI command was assumed to work. Docker/Compose commands are checked
via --help in CI. The production Python base is resolved to its actual digest;
only the existing pytest-asyncio dev pin is added as test tooling.
