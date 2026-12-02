# Beni Eldrin voice: local integration candidate

This continues S17 on main `9769f2e1cd2ab6ab3d324e119188e9f3dcb98cfa`.
It prepares one reference-only server speech path. No production activation,
new purchase, credential provisioning, migration or deployment is performed.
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

## Fixed server transport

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
introduced. Speech does not create work, mark read, approve, send, index or
debit Vindex credits. ElevenLabs usage would consume its own provider credits.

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
in chat, Git, public CI or evidence. The single-sample API probe does not close
native pause/resume/context tests or the target-backend and deployed-app gates.
Do not enable access to real records or deploy on this preparation alone.
Production processing, spending limits, configuration,
review/CI and real deployed-app listening need their concrete release scope.
No changes to schema 151/152, N07 hold, billing, P or prior release acceptance.

Official contract references checked during preparation:

- https://elevenlabs.io/docs/api-reference/text-to-dialogue/convert.md
- https://elevenlabs.io/docs/overview/capabilities/text-to-dialogue
- https://elevenlabs.io/docs/eleven-api/resources/errors
- https://elevenlabs.io/docs/overview/administration/workspaces/api-keys
- https://elevenlabs.io/docs/eleven-api/resources/zero-retention-mode
- https://elevenlabs.io/docs/help-center/legal/is-my-data-used-to-improve-eleven-labs-ai-models
- https://elevenlabs.io/docs/overview/administration/data-residency
