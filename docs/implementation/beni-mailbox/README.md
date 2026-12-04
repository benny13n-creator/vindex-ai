# Beni mailbox core — integration candidate

Integration base: `bad0b7589f7279baff04b0fdd7b69f71656a4d13` (current main after the approved V8 release). The existing PR100 mailbox source is being integrated while preserving the V8 artwork, motion, TTS controls, PWA/cache contract and prior Storage protections. **No real mailbox is connected by these tests.** Account-link routes and the bounded poll/intake bridge remain disabled by default.

Public synthetic fixture: `founder-mailbox@example.invalid`. Actual account/resource identifiers, credentials and private evidence stay outside Git. Gmail and Microsoft Graph have separate fixed read-only transports; other providers are not silently routed through them.

## Automatic reading of new Gmail Inbox messages

The signed-in owner can enable **Automatsko čitanje Gmaila** in **Podešavanja → Integracije**. A server-side worker checks Gmail approximately every minute while the service is running. The browser can be closed. This feature uses the existing Gmail read-only grant and does not invoke Smart Intake, an AI model, speech, outgoing mail, or Gmail modifications.

The extra service setting `VINDEX_MAILBOX_INBOX_CONNECTION_ID` identifies the one permitted Gmail connection. The account must also match `VINDEX_MAILBOX_CONNECT_ONLY_USER_ID`, with Gmail enabled and the synthetic intake flag `VINDEX_MAILBOX_POLL_ENABLED=0`. Supplying the environment setting only exposes the control. Enabling in the authenticated app records a new consent boundary and Gmail history checkpoint. Existing messages and old messages later moved into Inbox are excluded. Removing the setting stops the monitor on the next deployment.

The monitor reads message additions in Inbox after activation and rechecks eligibility before requesting content. It skips messages that have already left Inbox. Full plain text or text extracted from HTML is shown where a bounded projection can avoid file bytes. Multipart or oversized messages can show a labeled excerpt or only the subject. It never fetches an attachment or renders email HTML. Opening Integracije loads status. Viewing the messages requires a separate click. Previews are encrypted for the owner and available for up to seven days. Pausing removes the subscription and its local previews. A subsequent start uses a fresh checkpoint.

Migration `155_beni_gmail_inbox.sql` adds two service-only tables and a narrow RPC. The worker stores its lease, cursor and encrypted previews transactionally. It resumes from its stored checkpoint after a restart, backs off on temporary failures, and stops for owner action if Google can no longer serve that checkpoint or requires a new grant. A fresh Google authorization, account change or disconnect ends the previous monitoring subscription. An external Google project in Testing has a seven-day refresh-token lifetime with the Gmail scope. [Google OAuth token expiration](https://developers.google.com/identity/protocols/oauth2#expiration)

For release verification, use an isolated PostgreSQL database, the existing two-cycle native qualification with a simulated Google transport, and the V2 browser checks. On the running service, confirm the exact deployed commit, the owner's explicit activation, and advancing check timestamps. To verify a real arrival, use a separately authorized synthetic email sent after activation and match its individual hashed Gmail ID to an encrypted receipt. Keep private message contents and account identifiers out of release evidence.

The original CONNECT_ONLY and synthetic intake qualification records below describe the earlier release.

## Source and boundaries

| Source | Implemented contract | Evidence boundary |
|---|---|---|
| `shared/mailbox_security.py` | AES-256-GCM context-bound token envelopes; one-use user/Bearer/provider-bound OAuth state and PKCE S256; fixed endpoints; exact expected-account and selection checks | Offline OAuth/crypto tests; provider consent is not exercised |
| `shared/mailbox_readers.py` | Gmail profile/history/raw MIME and Graph folder delta/raw MIME; bounded me-only HTTPS requests; no redirects, send/write or full-history fallback | Explicit provider transport doubles |
| `shared/mailbox_repository.py` | Supabase/PostgREST RPC acknowledgments, conditional versions, one-use state, leases, credential CAS, receipt/cursor transaction and revoke | Earlier native Auth/PostgreSQL/PostgREST proof plus offline malformed/unknown-outcome tests; final integrated-head qualification pending |
| `shared/mailbox_runtime.py`, `routers/mailboxes.py`, `api.py` | Explicit enablement; fresh Auth SDK verification and existing capability; sanitized connect/callback/status/refresh/disconnect | Native lab authentication is real; OAuth/provider responses remain doubles |
| `shared/mailbox_ingress.py`, intake upload/worker and `email_ingress_context` | Expiring exact synthetic admission, durable link before enqueue, marked-job authorization before OCR/model, existing Storage/job/finalize/S15/Beni lineage | Earlier native pipeline proof uses real Auth/DB/Storage and declared MIME/model/vector doubles |
| `src/podesavanja-mailboxes.js` and existing Integracije section | Session-bound owner status, explicit consent link, configured-provider controls, local disconnect and honest UNKNOWN freshness | Actual V2 DOM with loopback HTTP doubles; no real OAuth claim |
| `scripts/beni_mailbox_lab/*` and existing launcher mode | Nine native nodes in two clean disposable-lab cycles, including actual login/roles/CAS/leases/cursor/restart and mail-to-pending-draft lineage | Earlier intermediate candidate passed; the newly added guarded-recovery assertion still needs final native execution |
| `migrations/154_beni_mailbox_connections.sql` | Four server-only tables and one whitelisted repository RPC; one transaction, refusing preflight and effective ACL/RLS checks | **PROPOSED / UNAPPLIED in production**; lab execution does not apply production schema |

The old Calendar `integracije` table and its plaintext-token semantics are not reused. No new workflow store, voice provider, N07 capability or billing mechanism is introduced.

## Calling and storage contract

The HTTP layer constructs `ServerActor` from current server-authenticated identity and the freshly verified Bearer fingerprint, never browser identity fields. This is a token binding, not an invented stable server session ID; Bearer rotation during consent requires a new link attempt. Each service operation requires its current authorizer to return exactly `True`.

`begin(actor,provider,expected_mailbox,selection)` persists a state hash and encrypted PKCE verifier. Callback consumes that exact user/session/provider-bound state once, exchanges at the fixed token endpoint, verifies account/scopes/selection, rechecks authority and commits encrypted credentials. Missing refresh token, unexpected account, changed state/session, revoke or unknown persistence outcome fails closed.

The Gmail pilot requests `openid`, `email` and `https://www.googleapis.com/auth/gmail.readonly`. It checks the Google subject and verified address through OpenID Connect UserInfo, matches the address to the expected mailbox and Gmail profile, records the current historyId as its starting point and resolves the selected existing user label through `users/me/labels`. Missing/ambiguous/system labels fail. No label or Inbox default is created. Microsoft requires a canonical folder ID, rejects well-known aliases and requests delegated `Mail.Read` plus `openid email offline_access`; fixed Graph OIDC UserInfo must confirm sub/email.

Token envelopes are `mbx1:<configured-key-id>:<base64url>`. `TokenCipher` receives an explicit map of32-byte keys; only the separate runtime loader reads approved server configuration. AAD binds actor, connection/state hash, provider and credential kind. Plaintext/legacy/unknown-key/tampered/cross-binding input fails. Plaintext is bounded to20,000 UTF-8 bytes; no automatic key-rotation claim is made.

`MailboxRepository(supa)` calls only `beni_mailbox_repository(text,jsonb)` and never creates schema. Reconsent preserves the prior selection/cursor. Mutations require exact owner/version and, where relevant, an unexpired lease; receipt fingerprints are immutable per connection/occurrence. Receipt acknowledgment and cursor publication are atomic. Timeout/cancel/unknown acknowledgment is not rollback and must not cause blind provider replay.

SQL154 is exactly25,181 bytes, SHA-256 `fc9d80b4935837438d05a88351836219cd30d85cbe926bcf2f3e6a1a9437501b`. It uses one transaction, lock_timeout5s and statement_timeout60s. There is no startup auto-migration, generic db push or alternate SQL source;151/152/153 are not repeated. Production application needs the exact approved manifest, current preflight and release GO.

## Application integration

`install_routes(app)` registers routes only when `VINDEX_MAILBOX_ENABLED=1`. For the single-account pilot, set `VINDEX_MAILBOX_CONNECT_ONLY_USER_ID` to the confirmed Vindex user's canonical Supabase UUID. Each protected operation checks the fresh Supabase identity against this setting and enforces the existing `multi_agent` permission. A missing or invalid UUID denies access. Keep the UUID in private server configuration. Keep `VINDEX_MAILBOX_POLL_ENABLED=0` for CONNECT_ONLY.

Gmail requests an authorization code with PKCE S256 and `response_mode=form_post`. Register the exact HTTPS callback on the Vindex origin used for sign-in. Google submits the response fields in the body of a form POST. Keep callback and completion bodies out of proxy and application telemetry. The public receiver rejects query parameters, duplicate fields, unexpected credential fields and oversized forms. It returns a short-lived encrypted receipt bound to the pilot and the configured callback address. Microsoft keeps its existing query-mode callback. [Google’s authorization endpoint reference](https://developers.google.com/identity/openid-connect/reference#authorization-endpoint) and [OAuth 2.0 Form Post Response Mode](https://openid.net/specs/oauth-v2-form-post-response-mode-1_0.html).

The browser removes the receipt from the document and submits it once in the body of an authenticated POST to `/api/mailboxes/gmail/complete`. Completion requires the same Vindex user and bearer that initiated the connection, consumes the OAuth state and uses its PKCE verifier. The limited account and label checks run before storing credentials. Under CONNECT_ONLY the poller stays disabled and the connection is saved with processing disabled. After returning to **Integracije**, use **Osveži veze** to check the saved connection. A saved active connection and a successful Google return must be verified separately from synthetic test results.

Explicit refresh makes one provider attempt under a DB lease, verifies scopes and commits rotated credentials by CAS. Ambiguous refresh requires reconciliation; it is not retried blindly. Disconnect removes owned local credentials and reports `provider_grant_revoked:false`, without claiming to revoke Google/Microsoft account consent.

Server configuration is explicit: `VINDEX_MAILBOX_ENABLED`, per-provider `VINDEX_MAILBOX_GMAIL_ENABLED` / `VINDEX_MAILBOX_MICROSOFT_ENABLED`, their `CLIENT_ID`, `CLIENT_SECRET`, `REDIRECT_URI`, plus private `VINDEX_MAILBOX_TOKEN_KEYS_JSON` / `VINDEX_MAILBOX_TOKEN_ACTIVE_KEY_ID`. Endpoints cannot be supplied by users. No environment dump or actual secret is part of public evidence.

### One founder-initiated Gmail test message

The operator may set `VINDEX_MAILBOX_SINGLE_TEST_CONNECTION_ID` to the one approved, existing Gmail connection. The application verifies the current Supabase account and confirmed address, the pilot user ID, connection ownership, exact identity and Gmail scopes, selected user label and disabled poller. Leaving the setting unset keeps CONNECT_ONLY behavior. No schema change is required.

In **Podešavanja → Integracije → Jedna testna poruka**, the signed-in owner can view the exact subject before composing the sample. Send a short plain-text email from the linked Gmail account to that same address, use the supplied subject, omit attachments and apply the existing **Vindex-Test** label to the sent message. Opening the instructions reads stored connection status. The **Pročitaj jednu testnu poruku** button initiates the Gmail lookup. It checks the label, self-sent envelope, exact subject and MIME structure before reserving one content request. Missing or ambiguous candidates leave the trial available.

The server records one spent marker in the existing connection cursor using its database lease and version check. It requires a positive database acknowledgment before requesting content. A lost response after reservation can consume the trial. Repeated clicks, credential updates and reconnecting the same account preserve the marker. The response displays the subject and plain text for the current owner. Mail contents do not enter the database, intake, model, speech, or a background job.

The poller uses the existing FastAPI lifecycle and DB lease/checkpoint, one bounded page per explicit connection. `VINDEX_MAILBOX_POLL_ENABLED=1` additionally requires an exact expiring `VINDEX_MAILBOX_SYNTHETIC_ADMISSIONS` entry binding actor, connection, selection, occurrence, raw MIME SHA-256, existing matter, SYNTHETIC classification, processor destinations and S15 preparation choice. Unknown policy denies body fetch and checkpoint advancement.

Admitted multipart/plain-text MIME with supported attachments reuses existing encrypted Smart Intake Storage, receipt/job lineage, current owner/matter checks, finalize, confirmed preparation rules and Beni hooks. The message body is untrusted context, not an instruction authority. The durable link precedes enqueue of the marked `uid:mailbox:v1:receipt` job; missing/revoked links never fall back to an unguarded legacy job. Pending/review jobs do not finalize or advance the cursor; lost replies replay the same receipt/job.

Linking always stores `allow_processing:false` and starts no body read, OCR/model/vector/TTS or preparation. Marked-job and finalize boundaries explicitly check processor policy. The existing synthetic P candidate accepts only approved local/loopback destinations: **production cloud-mail preparation remains denied**. A read grant is not external-processing consent.

## Containment and new final qualification

Containment keeps the marked-job guard while mailbox/poll flags are OFF, preserving all new rows/jobs. An older UI-only build is not a compatible mailbox rollback. No DROP/delete, disabled guard/RLS or unguarded old worker is an approved recovery shortcut. Sync authorization inherits the SDK HTTP timeout (observed local default120s per phase), not the async repository5s wait; SQL lock timeout is3s and no global client timeout changes.

The new LAB-only guarded-recovery check is inside node09's acknowledged real-worker pre-download barrier. It uses the real pending marked app job, checks that the second account receives HTTP 403, then invokes the decorated worker with mailbox/poll flags OFF and expects typed `MAILBOX_NOT_CONFIGURED` before Storage/OCR/model entry. Independent job/link/receipt/document/source snapshots must remain unchanged and flags must be restored. This new assertion is **NOT_YET_NATIVE_VERIFIED** until the final candidate runs; it is not a tick/pause/retry test or a full application rollback claim.

## Executed evidence and remaining gates

- Local integrated contracts:232 mailbox Python PASS;242 targeted Python PASS in total;190 combined JavaScript PASS. These executed sets have no required FAIL/ERROR/SKIP/XFAIL. Their mocks do not prove real provider consent or speech/mail quality.
- Intermediate candidate `54f` passed14 actual browser scenarios and two clean native cycles of nine nodes each. Native Auth/PostgreSQL/PostgREST/Storage are real; OAuth/MIME/model/vector boundaries are explicit doubles. These receipts remain valid for their tested content and do not automatically qualify the newly changed final LAB files.
- V8 engineering and founder-approved appearance evidence remain preserved. The integrated final commit still requires its own exact-head CI, native guarded-recovery execution, affected UI collection and cleanup receipts. No unchanged-source claim spans the new LAB delta.
- Original RED results and earlier receipts remain preserved. Public proof contains no private mail, credentials, live provider content, full environment or private evidence archive.

Repository tests: [OAuth/crypto](../../../tests/test_mailbox_security.py), [read transports](../../../tests/test_mailbox_readers.py), [repository](../../../tests/test_mailbox_repository.py), [routes](../../../tests/test_mailbox_routes.py), [worker/policy/containment](../../../tests/test_mailbox_ingress.py), [lab/schema contracts](../../../tests/test_mailbox_lab_static.py), [callback](../../../tests/mailbox-callback.test.mjs), [native acceptance](../../../scripts/beni_mailbox_lab/acceptance.py).

A concrete CONNECT_ONLY approval is already recorded privately. Actual Google resource/configuration readiness, current operator/compatible recovery, production drift/preflight and final CI/release GO remain to be confirmed before mutation. The approved connection scope keeps polling OFF and does not grant real mail-body/model processing. No production SQL154 application, mailbox deployment or real OAuth/mail success is claimed here.

## Open functionality

- Automatic token refresh and controlled unattended recovery/backoff are OPEN. Expired access tokens return `MAILBOX_REFRESH_REQUIRED`; history404/delta404/410 fail checkpoint-expired without full-sync fallback. This is not24/7 mailbox reliability.
- Persistent cloud-mail processor policy across saved sources and later task resume is OPEN and needs its own exact data/processor/retention/cost authorization. Worker-local context alone does not close it.
- Outside-browser notifications and AI instruction-based draft revision are OPEN. Foreground Beni notices, manual rev/hash edits and task clarification are separate existing capabilities.
- Gmail arrival handling is restricted to `messagesAdded` already bearing the selected label. Later `labelsAdded`, backfill and body-only mail are not implemented processing triggers. Folder/label filters do not narrow OAuth scopes; Graph initial delta requires an explicit aware UTC cutoff.
- Real Gmail/Graph consent, a deliberately admitted synthetic arrival while the browser is closed, revoke/recovery and source→intake→task→Beni proof remain NOT_RUN against a real provider. Other providers are not implemented.

Status: **INTEGRATED_CANDIDATE_PENDING_FINAL_QUALIFICATION — REAL_OAUTH_MAIL_NOT_RUN — PRODUCTION_SCHEMA154_UNAPPLIED**. Native intermediate proof is preserved separately from final-candidate proof. No BENI_COMPLETE, beta/P GO, N07 or historical R13.4 claim follows from this package.

## Primary contracts and consent boundaries

- [Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes), [history](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.history/list), [raw message](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/get), [profile](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users/getProfile).
- [Google web OAuth](https://developers.google.com/identity/protocols/oauth2/web-server), [token best practices](https://developers.google.com/identity/protocols/oauth2/resources/best-practices), [OAuth security BCP](https://www.rfc-editor.org/rfc/rfc9700.html).
- [Graph delta](https://learn.microsoft.com/en-us/graph/delta-query-messages), [Graph MIME](https://learn.microsoft.com/en-us/graph/api/message-get?view=graph-rest-1.0), [Microsoft PKCE](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow), [OIDC UserInfo](https://learn.microsoft.com/en-us/entra/identity-platform/userinfo).

Testing/demo access and consent do not confer broader production processing, commercial redistribution or provider licensing rights. Required provider scope/verification and licensing decisions remain separate; no new account, paid resource or license is created by these tests.
