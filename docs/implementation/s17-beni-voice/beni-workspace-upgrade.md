# Beni workspace upgrade

The existing Living Sheet remains the single identity in the authenticated shell and panel. Its vector is larger (52 px launcher, 56 px header), with clearer oval eyes, paper fold and a small red tie. Front-only features disappear together in the working back pose. The tie does not signal urgency.

The panel uses one header, three existing scope controls, a scrollable decision list and a docked audio transport. Play, pause, stop, close, refresh and source controls use local SVGs with accessible names and visible keyboard focus. Workflow decisions retain text labels. Opening the panel does not save editor text or mark an item read.

## Automatic operational review

The existing backend remains responsible for task/source events and durable `beni_projection` updates. The UI quietly reads the existing permission-checked `/api/beni` scope every 30 seconds while an authenticated, online tab is visible. This is a foreground refresh interval, not a deadline, mailbox SLA or hosted monitoring guarantee.

An unchanged read preserves the current card DOM, focus, scroll and valid playback. A changed authorized version updates the same list. The closed launcher gives a quiet, text-based indication after an established baseline; it does not open the panel or play audio. Initial load, reload, read-state alone, incomplete reads and unknown authorization do not claim new work or completeness.

If the existing API explicitly reports `REFRESH_REQUIRED`, one bounded call to the existing `/api/beni/reconcile` repairs the derived view for that observed state when audio is inactive. It does not run a business job, model, approval, send or debit. A lost/failed response is not blindly replayed. Manual refresh remains available.

Request generations, captured actor/token/route and cancellation discard old responses. Unknown access clears prior content and stops playback. Hidden/offline tabs stop their refresh; restoration starts with a fresh authorized read and no audio autoplay. Memory-only notification receipts are bounded to 1,000 identities and contain only IDs and version numbers.

## Preserved boundaries

The existing ElevenLabs adapter, processor grants, monthly cap, saved-text/revision checks and native audio controller remain in place. Icon controls do not widen cloud-processing permission. No provider call is needed for the UI regression fixture; its synthetic tone tests controls only.

Real Gmail and Microsoft mailbox integration is a separate source candidate. The UI truthfully states that a real mailbox is not connected. This upgrade does not add mailbox consent, credentials, source migrations, a scheduler, external notifications or a new assistant engine. No N07, billing, deadline, global palette or Vindex logo changes are included.

## Verification

Run the explicit identity, state, refresh and audio Node tests, plus the existing C/E/K, context, keyboard, motion, responsive and audio application browser scenarios. The additional upgrade scenario checks actual app rendering and controlled refresh behavior. Browser media doubles and synthetic Auth/Storage are identified separately from target-backend qualification and real Serbian audio acceptance.
