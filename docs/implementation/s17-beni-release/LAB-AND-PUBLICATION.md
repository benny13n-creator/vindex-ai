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

The original433 qualification SQL manifest included the existing laboratory prerequisites plus
the exact014 Fix2 client-link columns,015,016 Evidence Vault/source classification, the exact045 section1 needed for office settings,088 staging,141 existing
staging lockdown, and151 Beni projection. Full source and executed-section
hashes are recorded. Unrelated045 monitoring/task/profitability objects are not
created. The existing unmodified N07 source-decision SQL proposal is applied
only to this disposable lab so the existing N06 publication path can execute.
Its SHA-256 is `23a7831f8ceb09428868afb7242af4253e156cc77a5f3c6d2a809631f1bbef00`;
this did not change its approval contract or establish N07 release readiness.
`predmeti.case_dna` is the exact old03.2 catalog dependency projection from
`d5055801:scripts/n07_lab/bootstrap.py`, explicitly recorded as
LAB_DEPENDENCY_PROJECTION with production parity UNKNOWN. No startup
auto-migration or production DDL was introduced.

The connected release continuation replaces that historical bootstrap with
`scripts/s17_beni_lab/release_schema.py`. It builds one transaction from exact
UTF-8 LF files151 and152, with catalog preflight and postconditions. The
historical N07 proposal remains unchanged and is no longer a bootstrap source.
No approval function is installed by the release. Baseline `case_dna` is
separate from the release delta and its presence is proven by approved M02
metadata; complete production parity is not inferred from that column.

Building the package does not apply it. The builder refuses partial/existing
Beni/source objects, unexpected prerequisite types/owners/RLS/privileges, and
unreviewed existing source/staging triggers. The sole permitted baseline
timestamp trigger must match the qualified timestamp-only source body.
M01-M07 did not capture non-N06 trigger definitions; a passing local source
contract is not production compatibility or production DDL authorization.
The operator must use the exact package bytes/hash, not generic `db push` or
the full old N07 proposal. Runtime acceptance is recorded separately from
these source contracts.

New client-reply approval is explicitly unavailable on the server in this
release. The server capability is false independently of any installed RPC;
pending requests are rejected before source/approval effects. Exact historical
approved-revision idempotent reads, history and unrelated existing approvals
remain intact. The editor consumes that capability while retaining pending
review, editing and DOCX. Future N07 unit contracts opt in only through an
explicit test-only context; it is not a runtime flag or account permission.

Native acceptance13 has a separately labeled compatibility setup: after
applying the exact release bundle it installs only the pinned historical
approval RPC in the disposable database, proves that RPC is executable, and
checks that the real authenticated application still denies new approval
without changing staging or invoking approval/audit/vector effects. It then
removes that test object. That setup is not bootstrap or production DDL and
does not qualify N07 as released.

The R4 native probe reproduced a separate source-protocol defect: an accepted
foreign-owned case-document row stayed out of owner reads but incremented
the claimed matter revision, falsely staled a valid draft and rejected pending
publication. The revised152 changes only the new source-influence trigger.
It matches the existing reader's verified matter/document owner and exact
job-owner/document/segment chain, including the single-document fallback.
OLD and NEW graph sides preserve legitimate removal/move invalidation;
distinct affected matters are incremented once per material row change.
The existing direct-row RLS policy and historical13.4 result are not repaired
or relabeled by this correction. Native14 retains the recorded failing oracle;
native15 covers legitimate source transitions and existing delegated READ.

Native16 uses two real application-produced C r3 snapshots and actual source
uploads for the transaction-order controls. It retains the publication RPC's
own uncommitted parent lock, observes source waits through scoped laboratory
`pg_blocking_pids`, and checks committed-before rejection, published-before
later staleness, rollback, owner loss, two serialized source changes, a real
lock-timeout abort and a distinct successful no-lock command. SQL component
sessions use the actual `service_role`; their setup session and read-only lock
observer remain explicitly identified as laboratory postgres, not production
app identities. No task/Beni card is seeded and no application retry is added.

The native intake RED on head a65231255bc23152fc029ecb1c65a0e924798105
demonstrated two omitted existing dependencies:016 supplies
predmet_dokumenti.klasifikovan_at used by finalize, and090 supplies
events.correlation_id used by durable events. The Beni lab now executes016
unchanged and only090's exact events ALTER/index/comment declarations, with
full-file and executed-section hashes. The unrelated audit/forensics objects
are not substituted or added, and no application assertion or authorization
is changed to conceal the failure.

The internal browser then reached real Beni cards but full V2 case loading
failed. A bounded review of that GET's uncaught six-table gather found only
three absent required columns: predmet_klijenti.uloga_klijenta, napomena and
kreirano. The lab selects the existing014 Fix2 ALTER verbatim and excludes its
Fix1 RLS changes. All other gather filters/order columns are already in the
base schema; delegation is covered by054. Optional linked-client enrichment
is caught separately and is not exercised by these unlinked synthetic cases.
This is a laboratory dependency correction, not an application, permission or
production-schema change. Native acceptance checks full case GET before UI.

Only the S17 lab sets `VINDEX_BENI_ENABLED=1` and
`VINDEX_V2_NG_PRIMARY_ENABLED=1`. Its real test-user JWT lifetime is3600 seconds
to support bounded UI barriers; the legacy lab default remains60. These are
declared laboratory configuration differences, not production settings.
All containers remain on the owned internal network. Published ports bind
only loopback:54321 gateway and55434 database. The browser client runs inside the existing owned app TEST container on its own loopback8000. No network-policy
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

After native acceptance, the same pinned Playwright1.60/Chromium installation, moved into a separate venv in the generated existing TEST image, exercises the
real application at container loopback8000 with a fresh real login. The session
file stays only in the private owned control directory. JSON/JUnit summaries
and only the three named synthetic UI PNGs plus the named failure capture are exported through bounded job-log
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

The unchanged MockTransport Storage regressions run in a separate child
with inert synthetic URL/keys and the existing production-DB guard enabled.
They do not inherit the real lab API's SDK credentials, bypass that guard,
or change the running native application environment. The existing N09
network plugin remains enabled; temporary pytest paths are owned children
of the control directory. Their result is explicitly synthetic transport
regression evidence, separate from real-service acceptance. Missing JUnit
remains a failure with the child diagnostics preserved.

The bounded native forged-parent probe also checks the existing matter
workspace reached by a Beni action, before its synthetic foreign row is
removed. Its RED exposed a service-client document query scoped only to the
claimed parent. That one query now also uses the verified matter owner's
user_id, matching the existing source-read contract and preserving active
delegation. Owner/delegate positive controls and the native negative probe
remain mandatory. No INSERT/RLS policy is changed: the historical13.4 direct
authenticated forged INSERT finding remains open even if this linked read
path is contained. A derived-list-only pass is not sufficient.

Production schema history, signing/configuration parity and any necessary DDL
remain UNKNOWN until a separately authorized concrete review. A lab pass does
not authorize production DDL or a dependent runtime merge/deploy, does not
close N07/R13.4/P/N12, and does not prove BENI_COMPLETE or native speech.

The generated TEST Dockerfile installs the existing pinned browser requirements into /opt/vindex-s17-browser and Chromium into /opt/vindex-s17-browser-binaries during the already separate download/build phase. The production Dockerfile/requirements are unchanged. Native-workflow host browser installation is removed, not retained as a fallback. The existing owned app container executes this client as the same numeric UID:GID as the private session producer. Browser profiles/output remain in its owned control directory and are removed with the project; venv/binaries are removed with its tagged TEST image. No shared host HOME/browser cache is targeted.

After a later12-node native PASS, host UI verification correctly refused a
root-produced0600 session file. That denied file is neither re-read through a
different mechanism nor made more permissive. In the next disposable lab,
only the one-shot acceptance producer runs as the current runner's numeric
UID:GID, after checking ownership of its existing control parent. The newly
created session retains0600 and belongs to its intended browser consumer. The
API container's OS identity, DB roles, Auth checks and host ACLs are unchanged;
the producer identity and parent owner are recorded without session content.

The previous host UI client received connection-refused despite a configured published port and successful native internal API probes. Its RED remains evidence. The selected test-only correction is a single explicit client placement inside the existing owned TEST container, using the unchanged loopback fence and browser assertions; there is no runtime fallback, additional network, service or image family, proxy/tunnel or sandbox/capability change. Playwright lists Debian12/13 as supported: https://playwright.dev/python/docs/intro . This does not upgrade production configuration parity.

R6 upgrade qualification archives the exact PR base main and verifies its
dependency files against the candidate image. Only the owned app container
switches code; Auth, PostgreSQL, PostgREST and Storage remain the same real
services. Imported application file paths and hashes identify the code used
in A (old app/baseline), B (old app/release SQL), C (candidate/release SQL)
and D (old app again with retained release SQL). D records both attempted
mutations and independent persisted readback before asserting safety. These
are executable probes, not an assertion that rollback is already qualified.

The five `LAB_BASELINE_R6_*` source fragments are explicitly selected existing
column/RPC dependencies for old common paths. Their full-source and executed
fragment hashes are separate from the exact151+152 release bundle. Effective
production RPC bodies have not been established by those source selections.
Four precommitted missing/partial/wrong-definition fixtures must reject that
unchanged release bundle without changing their native catalog or sentinel
readback. Only exact owned fixture cleanup is allowed; an unexpected result
stops the cycle and retains the failure.

R6 then reproduced an old-app rollback failure: generic editing erased a new
client-reply draft's source/history metadata, and generic approval marked a
separate new draft approved. The additive152 delta therefore includes one
record-invariant trigger for the three new C/E/K workpack types. It preserves
their identity, source metadata, saved text/hash/revision and ordered history;
it holds new approval/indexing unavailable even under the old app. Existing
generic types take the unchanged path. Existing rejection remains allowed,
and a terminal workpack stays readable with exact no-op updates only.

This trigger is not an approval RPC or a replacement authorization system.
Native candidate edits, existing rejection, post-upgrade generic approval and
old-app C/E/K write denial must execute against the same exact release bytes.
The rollback RED is retained; source implementation alone is not a GREEN.

The immutable old779 app does not implement the new-family export contract:
its generic filename header fails for the expert title containing `š`.
That observed HTTP500 is retained as
`OLD_ROLLBACK_NEW_FAMILY_EXPORT_UNSUPPORTED`, never an export PASS. D still
executes that probe, records the actual route's encoding exception without
changing its handler/response, and requires unchanged persisted text/history.
It verifies held C/E/K records and the old common paths, not new-feature
parity. The supported candidate must independently pass all three complete
r3 DOCX/XML exports. Any rollback runbook must disclose this old-app
limitation and preserve the held records for a qualified app to resume.

R7 adds one same-task UI journey from the actual confirmed-rule manual intake:
its saved delivery relationship, question, pending result and derived review
item remain linked through source selection, two UI saves, reload/compare and
the UI Word download. Identical input bytes can reuse an existing source;
the existing server finalize journal must then prove the new delivery link.
The test never rewrites that source's older lineage or seeds a Beni card.
The two named connected screenshots and one named UI DOCX per cycle are
explicit evidence exports; private session/control files remain excluded.
Source/test readiness does not replace execution of this new journey.

The diagnosed connected continuation failed closed with HTTP503 at the
existing durable idempotency boundary. Source inspection also confirmed this
lab baseline omitted the existing V2 mutation-idempotency table. The
browser's existing Idempotency-Key remains enabled. The Beni lab now executes
the complete authoritative migration134 as a baseline prerequisite, with its
existing server-only privileges and encrypted response contract unchanged.
It is separately hashed in the baseline manifest, not added to the151/152
release SQL delta. The actual failed response and unchanged WAITING_INPUT
parent are retained; source inclusion alone is not a connected runtime PASS.

The next run completed the continuation and both UI saves, but the new raw
HTTP-body/download byte comparison failed. The actual UI Word file is a valid
ZIP and contains the exact saved r3 text with both edits; the captured response
body had not been retained. Keep that RED. The harness now retains the exact
same-response binary separately as a diagnostic and compares the downloaded
entity bytes strictly. Gzip decoding is allowed only with both the explicit
gzip Content-Encoding and matching magic; unknown formats, decompression
errors and differing entity bytes fail. All Word/XML assertions remain. This
is a test-capture hypothesis until the actual two byte sequences prove it,
not a product fix or a semantic-only replacement for byte equality.

That capture run proved the actual Playwright attachment body is empty while
the UI download is a valid nonempty Word file. There were no gzip bytes to
decode, so gzip is not the explanation. The existing CI-only route observer
now hashes the actual completed DOCX entity before outer content-coding and
forwards every original ASGI message unchanged. It records only the exact
result ID, status, MIME, byte count and SHA-256 after successful forwarding.
The browser requires exactly one such witness for its fresh result/single
export and exact equality with the actual downloaded file. An empty CDP
capture is explicitly unavailable; a nonempty capture must also pass the
strict entity comparison. Missing/duplicate/failed server witnesses fail.
This observer is not a production route, permission adapter or generated
response. Full ZIP/XML/saved-r3 assertions and every earlier RED remain.

The affected accessibility scenario also exposed an unsynchronized
precondition: reopening the native panel starts a scope read, while the test
waited only for dialog visibility before requiring idle during its isolated
urgent render. Keep that failure. Two locator waits now require both trigger
and header to finish the real read in idle before that component-only probe.
Unknown, failed or active-work states cannot satisfy those selectors. Removing
only these waits/comments restores the entire previous test source exactly;
every assertion and all application sources remain unchanged. No timer sleep,
business retry or state fixture was added. Execution must confirm the result.

The next accessibility attempt failed earlier at its visible-keyboard-focus
check, before reaching that read barrier; its focused element was not logged.
The trigger is appended at the end of the page's normal tab order. The probe
now takes the in-document reverse/forward round trip: Shift+Tab to an existing
preceding page control, then Tab back. It additionally requires that middle
control to be inside the document and retains the original trigger identity
and :focus-visible assertion. Safe tag/ID/focus metadata is logged before the
assertions. No test DOM control, application change or timer sleep is added;
the earlier browser-boundary explanation remains source-supported, not an
invented observation of the previous failure. Actual execution is required.


R9 qualifies a separate immutable recovery application snapshot after the
complete current-candidate browser journey, on the same retained native
schema, records, Auth and Storage. Snapshot21b659606c0f08ebdb371ad495e8c2e33992a3d5
(tree450763d5249523cd782f1fad9d091b4fdbeced2e) contains exact main779 plus
only the linked workspace's verified case-owner document filter, an early
new-client-reply approval denial, and a raw-request guard that rejects newer
preparation/continuation intent before legacy agent/model routing. Old request
models ignore these new fields; cached clients must never turn a continuation
into an unrelated legacy job. The ordinary old request contract is preserved.

Original A/B/D compatibility probes remain separate. Earlier two-file snapshot
f28344ee13f0df90c2ae6c07300fe3075102e963 is retained as an explicitly unqualified
baseline observation, not a passing recovery or XFAIL. Its actual HTTP status,
state and external-double effects are recorded; RED requires an observed wrong
successful protocol, state mutation or effect, rather than assuming a source
finding was executed. Missing evidence or diagnostic exceptions fail normally.
Mandatory guarded R9 requires409 before effects for actual cached continuation,
new preparation and partial continuation intent, and the historical intake
positive control remains separate.

R9 also requires actual owner and active-delegate reads while a foreign-owned
forged parent row still exists, observed revocation, early new-N07409 with
unchanged native row/audit/effects, preserved actual browser r3/history and Beni
personal read-state, and the unrelated generic approval positive control. It
restores the current candidate in finally and verifies imported source identity.

Recovery retains all151/152 tables, counters, source triggers and the staging
record guard. Beni deactivation disables only the derived projection; it does
not disable C/E/K preparation. No disabled-source-trigger freshness regime is
qualified, no whole-database or backup recovery is claimed, and the legacy
expert Unicode-filename export limitation remains explicit. A source-trigger
or guard incident requires a safe service stop and a separately reviewed repair;
this test does not invent an automatic SQL repair or production operator path.
Static archive protocol checks are not native recovery evidence. Runtime R9
PASS requires its actual per-cycle receipt on the exact candidate, and a lab
rescue artifact is not proof that Render has a retained rollback build.
