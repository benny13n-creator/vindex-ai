# Beni Eldrin voice correction candidate

The deployed correction at `cbc611f67702a2651856e51d5a4155aa9ee879c9`
failed the founder's next LIVE trial: its response validator rejected the
provider's audio. This candidate corrects the narrow punctuation timing bound
described below and makes playback failures visible at the selected card.
The earlier dialogue evaluation, rollback and release evidence remains
recorded below. It does not qualify this candidate or override the later
failure report. An audible fix and a corrected release remain unverified.
The previous Azure/Google work and native failures remain preserved locally.

## Evaluated voice and limits of that evidence

The founder evaluated the frozen twelve synthetic Serbian samples using the
paid ElevenLabs website, Eldrin `6WwXjDDEMyNmFG95zycZ`, `eleven_v4`, Serbian,
stability 0.5 and similarity 0.75. The two remaining blocks grouped ten short
samples and one long passage without altering their text. Generation 2 was
accepted as understandable and professional in all three prompts. Generation 1
of the initial prompt had poor pronunciation; that result remains recorded.
Individual critical words and numbers in the later blocks were not separately
scored. No deterministic pronunciation claim follows from these reviews.

**Generation 2 is a generated variant, not a voice, model or API selector.**
No retry, seed, second paid synthesis or hidden alternate voice is used to
imitate that label. Account billing, credit usage and approval receipts remain
in private evidence. Evaluation permission does not establish a continuing
production entitlement or usage budget.

A subsequent isolated server probe exercised the real Eleven adapter against
one frozen synthetic status. The operator confirmed audible, understandable
speech and both negations. Its seeded draft and synthetic Auth/store boundary
do not prove the full Beni panel lifecycle or production authorization parity.

A later bounded server API run covered all twelve frozen samples in four
ordered segments. The founder listened to the complete actual output and
confirmed understandable, professional speech, intact critical negations,
names, identifiers, date, times and amounts, and no skipped/repeated content.
Two explicit short replays then verified keyboard pause/resume/stop and active
local-session logout on actual HTMLAudio playback. The total was six calls and
2,351 source characters. This remains a private synthetic Auth/store/saved-draft
shell, separate from real-backend CI and deployed-application listening. The
approved headed Windows in-app browser was tested; phone/PWA sound is not claimed.

## Historical dialogue transport

The earlier evaluations and released implementation used the following
dialogue contract. These statements describe that implementation, which was
subsequently rolled back.

- Existing HTTPX dependency; no new SDK or installation.
- `POST https://api.elevenlabs.io/v1/text-to-dialogue?output_format=wav_24000`.
- Explicit `model_id: eleven_v4`, `language_code: sr`, one `inputs` entry with
  the fixed Eldrin voice and exact authorized text.
- Explicit `settings: {stability: 0.5, similarity: 0.75}`. No effects, external
  context, pronunciation dictionary, SSML, audio URL or client-supplied settings.
- The official API declares WAV 24 kHz as an output option. The isolated server
  probe returned a complete validated WAV through the actual adapter, and the
  operator heard the selected synthetic status. The website evaluation used
  MP3 44.1 kHz/128 kbps; these are separate, limited classes of evidence.
- Return only a complete nonempty PCM16 mono 24 kHz RIFF/WAV, at most 4 MiB.
  Bounded response reading and structural validation reject JSON, HTML,
  compressed or malformed/truncated audio even under HTTP 200.
- At most 2,000 input characters per transport call; existing 400-character
  application segments and 6,000-character selected-text limit are narrower.
  Segments concatenate exactly to the selected text. No transliteration or
  silent truncation. Bracket delimiters are initially unsupported to prevent
  model audio-control tags; the source is rejected, never rewritten.
- Twenty-second provider deadline. No automatic retry, redirect, proxy or
  alternate host/model/provider. An ambiguous failed attempt is not retried.
- Provider errors expose safe classes only. No key, source text, response body
  or provider diagnostic is logged or returned.

## Current correction candidate

The current adapter targets
`POST https://api.elevenlabs.io/v1/text-to-speech/6WwXjDDEMyNmFG95zycZ/with-timestamps?output_format=wav_24000`.
It fixes a single Eldrin voice in the path, `model_id: eleven_v4`,
`language_code: sr` and
`voice_settings: {stability: 0.5, similarity_boost: 0.75}`.
A bounded real-provider diagnosis on the CBC release returned HTTP200, a valid
10.56-second WAV and all134 sent characters. The old alignment guard rejected
only its final-period end timestamp, which extended80ms past the PCM. This is
a response-validation defect, separate from authorization and audible quality.

The candidate expects a JSON response containing canonical `audio_base64` and
the original `alignment` arrays. It bounds the response to 6 MiB, decodes at
most 4 MiB of complete PCM16 mono 24 kHz WAV, and requires the alignment to
cover every character of the exact sent text with coherent finite timings.
Every start, lexical end and non-final end keeps the PCM-duration bound. Only
the final Unicode punctuation end may extend up to100ms when its start is
inside the WAV; a letter, number, whitespace, symbol or combining mark does
not qualify. Every lexical token still requires a positive timed span. This
bounded tail-metadata exception does not shorten or rewrite any audio/text.
Normalized alignment cannot replace missing original coverage. These checks
validate provider metadata and the audio container. They cannot establish
audible words, negations, numbers, completeness or pronunciation, even when
every metadata check passes.

One explicit prototype rule maps only complete ASCII case variants of
`Kalibracija` to `/kalibrat͡sija/` in the provider request. The saved source,
displayed text and authorization fingerprints retain the original text. The
frozen 130-source-character sample becomes 134 sent characters. The monthly
application reservation still counts the 130 source characters, while provider
usage may follow its own billing rules. The rule neither generalizes to other
lexemes nor establishes correct Serbian pronunciation. Its IPA interpretation
and returned alignment require the same real-provider probe.

The current offline tests use synthetic PCM and alignment arrays to exercise
the adapter and app controls. The prior listening results apply to the
historical dialogue path. Actual fixed-adapter acceptance and human listening
are recorded separately; offline tests do not prove either sound quality or
LIVE delivery. The existing voice status is focused/scrolled into the panel
viewport after an explicit read, so a provider failure is visible instead of
remaining above the clicked card. Authorization, source checks, the monthly
source-character ceiling, privacy boundaries and the N07 hold are unchanged.

## Authorization and processor policy

The browser sends only the item/draft ID, expected revision, then the returned
text/source/policy fingerprints and segment index. The existing authenticated
actor, permission service and matter access remain authoritative. Server-side
resolution loads the current exact text and source revision, validates the
processor grant and checks again before and after provider execution. A changed
session, right, source, policy or revision discards the audio.

Reading permission alone does not authorize cloud processing. Startup remains
inert and default-deny. The server requires:

- Existing Beni enabled.
- `VINDEX_BENI_ELEVEN_TTS_ENABLED=1`.
- Private server-only `ELEVENLABS_API_KEY`.
- `VINDEX_BENI_ELEVEN_TTS_SYNTHETIC_GRANTS`: reviewed JSON records binding the
  exact user, matter, item/draft, revision, text SHA-256, policy revision,
  `classification: SYNTHETIC`, `processor: elevenlabs`, `locale: sr`.

Unknown/malformed policy fails before egress. Azure or Google flags/grants
cannot authorize ElevenLabs. The stricter processing mode continues to reject
this cloud path. No new RBAC, global feature framework, table or migration is
introduced by the processor grant itself. The monthly budget below has its
own isolated schema proposal. Speech does not create work, mark read, approve, send, index or
debit Vindex credits. ElevenLabs usage would consume its own provider credits.

## Application-wide monthly character ceiling

The schema proposal language below records the original preparation. The
separately approved exact migration 153 was applied for the earlier release.
This correction introduces no schema or budget-contract change.

The founder requested a maximum of **300,000 source characters per calendar
month**, shared by all Beni speech users. The database derives the month in
`Europe/Berlin`. Every code point, including spaces and line breaks, counts.
This is not an LLM-token count or a provider-credit conversion.

`migrations/153_beni_speech_monthly_budget.sql` is a separate additive proposal,
not a production migration approval. It stores only a month and an aggregate
reserved-character count, with no actor, matter, text or audio. Only the
intended server role may execute its bounded reservation RPC; clients cannot
read, reset or write the table. It changes neither 151/152 nor Vindex billing.

The actual service reserves each exact segment atomically before synthesis,
after source/permission/processor/configuration checks, then checks the current
source and rights again after the database wait. Parallel workers share the
same ceiling. An exhausted budget blocks synthesis; missing/unknown storage
fails closed. There is no memory fallback, automatic retry or automatic refund
of an ambiguous reservation. Provider failures and stopped playback do not
return reserved capacity: the ceiling bounds attempted preparation, not only
words the listener finished hearing. Reservation time determines the month.
Previous-month totals remain intact; a new month gets its own aggregate.

Provider-key credit caps are a separate financial safeguard. Their conversion
and billing-cycle reset are not presented as an application character counter.
Raising a ceiling does not buy credits, renew a cancelled plan or enable top-up.
The new schema must be explicitly approved and applied before speech activation;
there is no startup migration or silent no-budget execution path.

## Playback and privacy

Reuse the Beni panel, Living Sheet and Pročitaj/Pauza/Nastavi/Zaustavi controls.
Speaking follows actual HTMLAudio playback events. Generation IDs reject late
responses. Resume, each segment and bounded freshness polling recheck context.
The polling interval is five seconds with a five-second verification deadline;
this is not an instantaneous remote-revocation guarantee.

Stop releases the current Blob/object URL and cancels pending requests on panel
close, hidden/pagehide, logout, session/user or relevant context/revision change,
and observed permission uncertainty. Returning does not autoplay. Only the
current audio is retained in memory. Success and error responses are no-store;
the service worker cannot cache these POST responses. No browser key, direct
provider connection, microphone, transcript archive or public audio link.

The application does not persist the response, but standard ElevenLabs service
retains history. Training opt-out was saved and verified for future workspace
submissions; it is not deletion or zero retention. Standard service is not ZRM
or an EU residency guarantee. Confidential records and P acceptance remain
outside the scope.

## Qualification and activation still required

Local tests use the actual adapter/service/handlers with provider transport
doubled. Browser audio uses a synthetic tone, synthetic Auth/store/model and the
real app routes. Those tests prove controls and protocol, not real sound,
production authorization parity or the ElevenLabs API entitlement. Existing
Auth/PostgreSQL/Storage lab wiring is prepared for CI; unexecuted lab/CI work
does not receive PASS.

Any further server evaluation requires a privately provisioned scoped,
expiring synthesis key with a verified credit cap and no top-up. Never send it
in chat, Git, public CI or evidence. Native corpus/pause/resume/stop/local-logout
proof is separate from real-backend, active-context and deployed-app gates.
Do not enable access to real records or deploy on this preparation alone.
Production processing, spending limits, configuration,
review/CI and real deployed-app listening need their concrete release scope.
No changes to schema 151/152, N07 hold, billing, P or prior release acceptance.

Historical contract references checked during the dialogue preparation:

- https://elevenlabs.io/docs/api-reference/text-to-dialogue/convert.md
- https://elevenlabs.io/docs/overview/capabilities/text-to-dialogue
- https://elevenlabs.io/docs/eleven-api/resources/errors
- https://elevenlabs.io/docs/overview/administration/workspaces/api-keys
- https://elevenlabs.io/docs/eleven-api/resources/zero-retention-mode
- https://elevenlabs.io/docs/help-center/legal/is-my-data-used-to-improve-eleven-labs-ai-models
- https://elevenlabs.io/docs/overview/administration/data-residency
