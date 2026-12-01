# S17 existing Beni target-backend qualification

This package reuses the stable R13 laboratory from commit
`e2b4f3e9767d7c7e5a574eb4a80e529660304a3f`. It does not copy the dirty
PR93 document-parent correction or migration148. Historical R13.4 failure and
its original17-node acceptance remain preserved, byte-identical, and are not
relabeled as a S17 pass. The current S17 workflow explicitly selects the Beni
suite and new review branch; its outcome is separate from GATE_13_4.

The runner uses the same pinned official Supabase source/compose, real GoTrue,
PostgreSQL, PostgREST, private Storage and gateway. Only external model/vector
responses are controlled. Production code is the exact checkout used to build
the image; dependency overrides, fake Auth/DB/permissions and SQLite are absent
from this path. The app/worker use their existing service-role client; a masked
synthetic postgres password is exposed only to the isolated acceptance driver
for explicit laboratory setup/catalog/concurrency observations, never treated
as the production app identity.

The source SQL manifest includes the existing laboratory prerequisites plus
015,016 Evidence Vault/source classification, the exact045 section1 needed for office settings,088 staging,141 existing
staging lockdown, and151 Beni projection. Full source and executed-section
hashes are recorded. Unrelated045 monitoring/task/profitability objects are not
created. The existing unmodified N07 source-decision SQL proposal is applied
only to this disposable lab so the existing N06 publication path can execute.
Its SHA-256 is `23a7831f8ceb09428868afb7242af4253e156cc77a5f3c6d2a809631f1bbef00`;
this does not change its approval contract or establish N07 release readiness.
`predmeti.case_dna` is the exact old03.2 catalog dependency projection from
`d5055801:scripts/n07_lab/bootstrap.py`, explicitly recorded as
LAB_DEPENDENCY_PROJECTION with production parity UNKNOWN. No startup
auto-migration or production DDL is introduced.

The native intake RED on head a65231255bc23152fc029ecb1c65a0e924798105
demonstrated two omitted existing dependencies:016 supplies
predmet_dokumenti.klasifikovan_at used by finalize, and090 supplies
events.correlation_id used by durable events. The Beni lab now executes016
unchanged and only090's exact events ALTER/index/comment declarations, with
full-file and executed-section hashes. The unrelated audit/forensics objects
are not substituted or added, and no application assertion or authorization
is changed to conceal the failure.

Only the S17 lab sets `VINDEX_BENI_ENABLED=1` and
`VINDEX_V2_NG_PRIMARY_ENABLED=1`. Its real test-user JWT lifetime is3600 seconds
to support bounded UI barriers; the legacy lab default remains60. These are
declared laboratory configuration differences, not production settings.
All containers remain on the owned internal network. Published ports bind
only loopback:54321 gateway,55434 database and58017 app. No network-policy
fallback is allowed if a published endpoint is unavailable.

Native acceptance runs in an owned one-shot driver so API/DB restart does not
kill the driver. The finite control protocol permits only own storage/db
stop/start/restart, API restart, REST stop/start/restart and max-row cap2/restore,
or revoking/restoring INSERT solely on new public.beni_projection. Actual
container start time/PID and restored configuration are recorded. These are
fault barriers and observations, not new application retry/workflow features.

The later native run passed nodes01–10, including DB/API restart and disk
read-before-replay, then real GoTrue password login returned500 with
SQLSTATE57P01 (`terminating connection due to administrator command`). The
controlled S17 DB restart/start now restarts that one existing owned Auth
container once, records its actual before/after identity, and waits for Auth
health plus a native Auth database read before acknowledging recovery. The
PostgREST read barrier remains. There is no password-login retry, user-token
replacement, fake Auth or production recovery/HA claim; subsequent acceptance
still requires real login to succeed normally.

After native acceptance, the existing isolated Playwright runtime exercises the
real application through its loopback port with a fresh real login. The session
file stays only in the private owned control directory. JSON/JUnit summaries
and only the three named synthetic UI PNGs are exported through bounded job-log
records, with hashes; no credentials, control directory, raw service environment
or business documents are published. Browser captures are implementation
evidence, not a native voice proof. Voice remains excluded and VOICE_BLOCKED.
The three explicitly named synthetic C/E/K DOCX exports are likewise copied
to the evidence result directory and exported as bounded `S17_DOCX` log records;
their XML/text/hash assertions remain in native acceptance. No other control
file or document is selected by a wildcard.

The PR-triggered workflow uses a standard public ubuntu-24.04 GitHub-hosted
runner, read-only repository token, no secrets, no Actions caches/artifact
uploads, no hosted projects and no added paid capacity. Download/build occurs
before the internal-network test phase. Ownership labels, exact project paths,
cleanup on failure, unchanged failure exit and explicit two fresh cycles are
retained. The tested node list must actually run; static launcher checks alone
are only READY_FOR_CI, not target-backend verification.

Production schema history, signing/configuration parity and any necessary DDL
remain UNKNOWN until a separately authorized concrete review. A lab pass does
not authorize production DDL or a dependent runtime merge/deploy, does not
close N07/R13.4/P/N12, and does not prove BENI_COMPLETE or native speech.

The browser binary directory has its own unique run/attempt path beneath RUNNER_TEMP and an external ownership marker written before installation. Cleanup removes only that exact directory after browser exit; no shared HOME/browser cache is targeted.

After a later12-node native PASS, host UI verification correctly refused a
root-produced0600 session file. That denied file is neither re-read through a
different mechanism nor made more permissive. In the next disposable lab,
only the one-shot acceptance producer runs as the current runner's numeric
UID:GID, after checking ownership of its existing control parent. The newly
created session retains0600 and belongs to its intended host consumer. The
API container's OS identity, DB roles, Auth checks and host ACLs are unchanged;
the producer identity and parent owner are recorded without session content.
