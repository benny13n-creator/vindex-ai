"""Offline REST/WAV transport contracts; no Eldrin audio-quality claim."""
import asyncio
import base64
import copy
import io
import json
import socket
import struct
import wave

import httpx
import pytest

from shared.eleven_speech_tts import (
    ENDPOINT, LANGUAGE_CODE, MAX_AUDIO_BYTES, MAX_RESPONSE_BYTES, MAX_TEXT_CHARS, MODEL_ID,
    OUTPUT_FORMAT, SYNTHESIS_URL, VOICE, ElevenSpeechConfig, ElevenSpeechError,
    ElevenSpeechTTS,
    _pronunciation_text,
)


SECRET = "SYNTHETIC-KEY-NEVER-LOG"
TEXT = "Sintetički tekst: čćžšđ. Не шаље се документ. 125.430,50 динара."


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch):
    real_connect = socket.socket.connect

    def forbidden(*args, **kwargs):
        pytest.fail("real network is forbidden in Eleven transport unit tests")

    def guarded_connect(instance, address):
        if instance.family == getattr(socket, "AF_UNIX", -1) or (
            isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1")
        ):
            return real_connect(instance, address)
        forbidden()

    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)


def config(**changes):
    return ElevenSpeechConfig(**{"api_key": SECRET, **changes})


def wav_bytes(*, channels=1, width=2, rate=24000, frames=24):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setnchannels(channels)
        output.setsampwidth(width)
        output.setframerate(rate)
        output.writeframes(b"\0" * (frames * channels * width))
    return buffer.getvalue()


def riff(chunks):
    return b"RIFF" + struct.pack("<I", len(chunks) + 4) + b"WAVE" + chunks


class Chunks(httpx.AsyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks
        self.reads = 0
        self.closed = False

    async def __aiter__(self):
        for chunk in self.chunks:
            self.reads += 1
            yield chunk

    async def aclose(self):
        self.closed = True


def timestamp_payload(audio, text=TEXT):
    # Synthetic provider metadata; never a transcription or spoken-quality proof.
    try:
        with wave.open(io.BytesIO(audio), "rb") as source:
            duration = source.getnframes() / source.getframerate()
    except (wave.Error, EOFError):
        duration = 1.0  # Invalid WAV is rejected before alignment inspection.
    count = len(text)
    return {
        "audio_base64": base64.b64encode(audio).decode("ascii"),
        "alignment": {"characters": list(text),
                      "character_start_times_seconds": [duration * i / count for i in range(count)],
                      "character_end_times_seconds": [duration * (i + 1) / count for i in range(count)]},
    }


def envelope(audio, text=TEXT):
    return json.dumps(timestamp_payload(audio, text), ensure_ascii=False).encode("utf-8")


def response(content=None, *, status=200, media="application/json", headers=None, stream=None, text=TEXT, raw=False):
    values = httpx.Headers({"Content-Type": media, **(headers or {})}, encoding="utf-8")
    body = content or b""
    if status == 200 and stream is None and not raw:
        body = envelope(body, text)
    return httpx.Response(status, headers=values, stream=stream or Chunks([body]))


def adapter_with_body(body, **response_options):
    return ElevenSpeechTTS(config(), httpx.MockTransport(lambda _: response(body, **response_options)))


def test_fixed_server_configuration_and_secret_repr(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", SECRET)
    value = ElevenSpeechConfig.from_env()
    assert value == config() and SECRET not in repr(value)
    assert (value.endpoint, value.voice, value.model, value.language, value.output_format) == (
        "https://api.elevenlabs.io", "6WwXjDDEMyNmFG95zycZ", "eleven_v4", "sr", "wav_24000"
    )
    assert ElevenSpeechConfig.from_env({"ELEVENLABS_API_KEY": SECRET}) == value
    assert ElevenSpeechConfig.from_env({}).api_key == ""


@pytest.mark.parametrize("changes", [
    {"api_key": None}, {"api_key": " "}, {"api_key": "x\r\nInjected: yes"},
    {"api_key": "x\x7fy"}, {"api_key": "ključ"}, {"api_key": "x" * 4097},
    {"api_key": " leading"}, {"api_key": "trailing "},
    {"endpoint": ENDPOINT + "/"}, {"endpoint": ENDPOINT + "@elsewhere.invalid"},
    {"endpoint": ENDPOINT + "/?key=" + SECRET}, {"endpoint": "http://api.elevenlabs.io"},
    {"endpoint": "https://api.eu.residency.elevenlabs.io"},
    {"voice": "Generation2"}, {"voice": "6WwXjDDEMyNmFG95zycZ "},
    {"model": "eleven_v3"}, {"model": "eleven_v4_turbo"},
    {"language": "sr-RS"}, {"language": "sr-Latn-RS"},
    {"output_format": "mp3_44100_128"}, {"output_format": "wav_44100"},
], ids=["null-key", "blank-key", "header-injection", "del-key", "unicode-key", "long-key",
        "leading-space", "trailing-space", "trailing-slash", "host-injection", "query-key", "http",
        "other-region", "variant-not-voice", "changed-voice", "v3", "turbo", "locale", "latin-locale",
        "mp3", "other-rate"])
def test_invalid_configuration_fails_closed_without_leaking(changes):
    with pytest.raises(ElevenSpeechError) as caught:
        config(**changes)
    assert caught.value.code == "configuration" and caught.value.status is None
    assert SECRET not in str(caught.value) + repr(caught.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("env", [{}, {"AZURE_SPEECH_KEY": SECRET}, {"GOOGLE_TTS_API_KEY": SECRET}])
async def test_missing_key_and_other_provider_credentials_never_connect(env):
    def forbidden(_):
        pytest.fail("missing key reached transport")

    value = ElevenSpeechConfig.from_env(env)
    with pytest.raises(ElevenSpeechError, match="^configuration$"):
        await ElevenSpeechTTS(value, httpx.MockTransport(forbidden)).synthesize(TEXT)


@pytest.mark.asyncio
@pytest.mark.parametrize("text", [TEXT, "  Ђорђе\n\nŽeljka.\t09:05.  ", "Literal & <not-a-command>."])
async def test_exact_single_speaker_v4_serbian_request_preserves_literal_text(text):
    calls = []
    audio = wav_bytes()

    def handler(request):
        calls.append(request)
        assert request.method == "POST" and str(request.url) == SYNTHESIS_URL
        assert request.url.host == "api.elevenlabs.io"
        assert dict(request.url.params) == {"output_format": "wav_24000"}
        assert request.headers["xi-api-key"] == SECRET
        assert "Authorization" not in request.headers
        assert request.headers["Content-Type"] == "application/json"
        assert request.headers["Accept"] == "application/json"
        assert request.headers["Accept-Encoding"] == "identity"
        assert request.extensions["timeout"] == {"connect": 5.0, "read": 10.0, "write": 5.0, "pool": 5.0}
        assert json.loads(request.content) == {
            "model_id": MODEL_ID, "language_code": LANGUAGE_CODE,
            "text": text,
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
        }
        assert request.url.path == "/v1/text-to-speech/" + VOICE + "/with-timestamps"
        return response(audio, media="application/json; charset=utf-8", text=text)

    adapter = ElevenSpeechTTS(config(), httpx.MockTransport(handler))
    assert calls == []
    assert await adapter.synthesize(text) == audio
    assert len(calls) == 1  # No fallback, preflight, retry, seed or variant lookup.


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["a" * 2000, "Ђ" * 2000, "🙂" * 2000])
async def test_limit_counts_unicode_codepoints_not_utf8_bytes_or_utf16(text):
    assert len(text) == MAX_TEXT_CHARS
    calls = []

    def handler(request):
        calls.append(request)
        assert json.loads(request.content)["text"] == text
        return response(wav_bytes(), text=text)

    assert await ElevenSpeechTTS(config(), httpx.MockTransport(handler)).synthesize(text)
    assert len(calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("text,locale", [
    ("", "sr"), (" \n\t\r", "sr"), (None, "sr"), (True, "sr"),
    ("a" * 2001, "sr"), ("🙂" * 2001, "sr"), ("x\0y", "sr"),
    ("x\x08y", "sr"), ("x\x7fy", "sr"), ("x\x85y", "sr"),
    ("x\ud800y", "sr"), ("x\udfffy", "sr"), ("x\ufffey", "sr"),
    ("text", "sr-RS"), ("text", "sr-Latn-RS"), ("text", "SR"), ("text", None),
], ids=["empty", "whitespace", "null", "boolean", "long-ascii", "long-unicode", "nul", "backspace",
        "del", "c1-control", "high-surrogate", "low-surrogate", "noncharacter", "locale", "latin-locale", "case", "null-locale"])
async def test_invalid_input_never_reaches_transport(text, locale):
    def forbidden(_):
        pytest.fail("invalid input reached transport")

    with pytest.raises(ElevenSpeechError) as caught:
        await ElevenSpeechTTS(config(), httpx.MockTransport(forbidden)).synthesize(text, locale)
    assert caught.value.code == "invalid_input" and caught.value.__context__ is None


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["[whispering] Tekst.", "Tekst [sigh] kraj.", "[pause]", "Prilog [1].", "[[laughing]]", "[\nwhispering\n]"])
async def test_bracketed_audio_instructions_are_unsupported_without_rewriting(text):
    def forbidden(_):
        pytest.fail("bracketed instruction reached transport")

    with pytest.raises(ElevenSpeechError, match="^unsupported_input$") as caught:
        await ElevenSpeechTTS(config(), httpx.MockTransport(forbidden)).synthesize(text)
    assert text not in str(caught.value) + repr(caught.value)


@pytest.mark.asyncio
async def test_default_client_policy_disables_proxy_redirect_and_retry(monkeypatch):
    transports, clients = [], []
    real_client = httpx.AsyncClient

    def transport(**kwargs):
        transports.append(kwargs)
        return httpx.MockTransport(lambda _: response(wav_bytes()))

    class Client(real_client):
        def __init__(self, **kwargs):
            clients.append(kwargs)
            super().__init__(**kwargs)

    monkeypatch.setattr(httpx, "AsyncHTTPTransport", transport)
    monkeypatch.setattr(httpx, "AsyncClient", Client)
    await ElevenSpeechTTS(config()).synthesize(TEXT)
    assert transports == [{"retries": 0, "trust_env": False}]
    assert len(clients) == 1 and clients[0]["trust_env"] is False
    assert clients[0]["follow_redirects"] is False
    assert clients[0]["limits"].max_connections == 1
    assert clients[0]["limits"].max_keepalive_connections == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("status,code", [
    (400, "invalid_request"), (401, "authentication"), (402, "payment_required"),
    (403, "authorization"), (404, "unavailable"), (415, "invalid_request"),
    (422, "invalid_request"), (429, "throttled"), (500, "unavailable"),
    (502, "unavailable"), (503, "unavailable"), (302, "unavailable"),
    (201, "unavailable"), (204, "unavailable"), (206, "unavailable"),
])
async def test_failure_status_is_one_attempt_without_reading_body_or_key_leak(status, code, caplog):
    stream, calls = Chunks([(SECRET + TEXT).encode()]), []

    def handler(request):
        calls.append(request)
        return response(status=status, stream=stream, headers={"Location": "https://elsewhere.invalid", "Retry-After": "1"})

    with pytest.raises(ElevenSpeechError) as caught:
        await ElevenSpeechTTS(config(), httpx.MockTransport(handler)).synthesize(TEXT)
    error = caught.value
    assert error.code == code and error.status == status and len(calls) == 1
    assert stream.reads == 0 and stream.closed
    assert set(vars(error)) == {"code", "status"}
    assert error.__context__ is None and error.__cause__ is None
    assert SECRET not in str(error) + repr(error) + caplog.text
    assert TEXT not in str(error) + repr(error) + caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,code", [
    (httpx.ConnectTimeout, "timeout"), (httpx.ReadTimeout, "timeout"),
    (httpx.WriteTimeout, "timeout"), (httpx.PoolTimeout, "timeout"),
    (httpx.ConnectError, "unavailable"), (httpx.ReadError, "unavailable"),
    (httpx.RemoteProtocolError, "unavailable"), (RuntimeError, "unavailable"),
])
async def test_transport_failure_discards_sensitive_context_and_never_retries(kind, code, caplog):
    calls = []

    def handler(request):
        calls.append(request)
        if issubclass(kind, httpx.HTTPError):
            raise kind(SECRET + TEXT, request=request)
        raise kind(SECRET + TEXT)

    with pytest.raises(ElevenSpeechError) as caught:
        await ElevenSpeechTTS(config(), httpx.MockTransport(handler)).synthesize(TEXT)
    error = caught.value
    assert error.code == code and error.status is None and len(calls) == 1
    assert error.__context__ is None and error.__cause__ is None
    assert SECRET not in str(error) + repr(error) + caplog.text
    assert TEXT not in str(error) + repr(error) + caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("media,headers,code", [
    ("text/html", {}, "invalid_response"), ("audio/wav", {}, "invalid_response"),
    ("audio/mpeg", {}, "invalid_response"), ("", {}, "invalid_response"),
    ("application/json", {"Content-Encoding": "gzip"}, "invalid_response"),
    ("application/json", {"Content-Length": "-1"}, "invalid_response"),
    ("application/json", {"Content-Length": "garbage"}, "invalid_response"),
    ("application/json", {"Content-Length": "٤"}, "invalid_response"),
    ("application/json", {"Content-Length": "1, 1"}, "invalid_response"),
    ("application/json", {"Content-Length": str(MAX_RESPONSE_BYTES + 1)}, "response_too_large"),
    ("application/json", {"Content-Length": "9" * 5000}, "response_too_large"),
], ids=["html", "json", "mp3", "missing-type", "gzip", "negative-length", "garbage-length", "unicode-length", "duplicate-length", "large-length", "huge-length"])
async def test_bad_headers_fail_before_reading_audio(media, headers, code):
    stream = Chunks([wav_bytes()])
    with pytest.raises(ElevenSpeechError) as caught:
        await ElevenSpeechTTS(config(), httpx.MockTransport(lambda _: response(media=media, headers=headers, stream=stream))).synthesize(TEXT)
    assert caught.value.code == code and stream.reads == 0 and stream.closed


@pytest.mark.asyncio
@pytest.mark.parametrize("media", ["application/json", "application/json; charset=utf-8"])
async def test_timestamp_json_still_requires_and_preserves_exact_valid_wav(media):
    audio = wav_bytes()
    assert await adapter_with_body(audio, media=media).synthesize(TEXT) == audio
    with pytest.raises(ElevenSpeechError, match="^invalid_response$"):
        await adapter_with_body(b'{"audioContent":"not-raw-wav"}', media=media, raw=True).synthesize(TEXT)


@pytest.mark.asyncio
async def test_mismatched_length_is_not_a_complete_response():
    audio = wav_bytes()
    body = envelope(audio)
    stream = Chunks([body])
    with pytest.raises(ElevenSpeechError, match="^invalid_response$"):
        await ElevenSpeechTTS(config(), httpx.MockTransport(lambda _: response(stream=stream, headers={"Content-Length": str(len(body) + 1)}))).synthesize(TEXT)
    assert stream.closed


@pytest.mark.asyncio
async def test_stream_cap_stops_before_an_unbounded_read():
    stream = Chunks([b"x" * 65536] * (MAX_RESPONSE_BYTES // 65536 + 2))
    with pytest.raises(ElevenSpeechError, match="^response_too_large$"):
        await ElevenSpeechTTS(config(), httpx.MockTransport(lambda _: response(stream=stream))).synthesize(TEXT)
    assert stream.reads == MAX_RESPONSE_BYTES // 65536 + 1 and stream.closed


@pytest.mark.asyncio
async def test_exact_audio_cap_is_accepted():
    audio = wav_bytes(frames=(MAX_AUDIO_BYTES - 44) // 2)
    assert len(audio) == MAX_AUDIO_BYTES
    assert await adapter_with_body(audio).synthesize(TEXT) == audio


@pytest.mark.asyncio
@pytest.mark.parametrize("audio", [
    b"", b"RIFF" + b"\0" * 40, b'{"audioContent":"UklGRg=="}', b"ID3not-wav",
    wav_bytes()[:-1], wav_bytes() + b"junk", wav_bytes(channels=2),
    wav_bytes(width=1), wav_bytes(width=3), wav_bytes(rate=16000),
    wav_bytes(rate=44100), wav_bytes(rate=48000), wav_bytes(frames=0),
    wav_bytes()[:20] + struct.pack("<H", 3) + wav_bytes()[22:],
    wav_bytes()[:28] + struct.pack("<I", 1) + wav_bytes()[32:],
    wav_bytes()[:32] + struct.pack("<H", 1) + wav_bytes()[34:],
    wav_bytes()[:4] + struct.pack("<I", 999999) + wav_bytes()[8:],
    riff(wav_bytes()[36:] + wav_bytes()[12:36]),
    riff(wav_bytes()[12:36] * 2 + wav_bytes()[36:]),
    riff(wav_bytes()[12:36] + wav_bytes()[36:] * 2),
    riff(wav_bytes()[12:36]), riff(wav_bytes()[36:]),
    riff(wav_bytes()[12:36] + b"data\x01\0\0\0\0\0"),
    riff(wav_bytes()[12:] + b"JUNK\x01\0\0\0x"),
    riff(b"fmt " + struct.pack("<I", 17) + wav_bytes()[20:36] + b"\0\0" + wav_bytes()[36:]),
    riff(b"fmt " + struct.pack("<I", 18) + wav_bytes()[20:36] + b"\x01\0" + wav_bytes()[36:]),
], ids=["empty", "fake-riff", "base64-json", "mp3", "truncated", "trailing-junk", "stereo", "pcm8", "pcm24",
        "16khz", "44khz", "48khz", "empty-data", "float-format", "bad-byte-rate", "bad-alignment",
        "bad-riff-size", "data-before-format", "duplicate-format", "duplicate-data", "missing-data", "missing-format",
        "odd-data", "missing-padding", "bad-format-size", "bad-format-extension"])
async def test_complete_pcm16_mono_24000_wav_is_required(audio):
    with pytest.raises(ElevenSpeechError) as caught:
        await adapter_with_body(audio).synthesize(TEXT)
    assert caught.value.code == "invalid_audio" and caught.value.status == 200
    assert caught.value.__context__ is None


@pytest.mark.asyncio
async def test_valid_extension_and_padded_metadata_chunks_are_preserved():
    original = wav_bytes()
    chunks = b"JUNK\x01\0\0\0x\0" + b"fmt " + struct.pack("<I", 18) + original[20:36] + b"\0\0" + original[36:]
    audio = riff(chunks)
    assert await adapter_with_body(audio).synthesize(TEXT) == audio


class Waiting(httpx.AsyncByteStream):
    def __init__(self):
        self.started = asyncio.Event()
        self.closed = False

    async def __aiter__(self):
        self.started.set()
        await asyncio.Event().wait()
        yield b"unreachable"

    async def aclose(self):
        self.closed = True


@pytest.mark.asyncio
async def test_cancellation_propagates_and_closes_stream():
    stream, calls = Waiting(), []

    def handler(request):
        calls.append(request)
        return response(stream=stream)

    task = asyncio.create_task(ElevenSpeechTTS(config(), httpx.MockTransport(handler)).synthesize(TEXT))
    await asyncio.wait_for(stream.started.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert stream.closed and len(calls) == 1


@pytest.mark.asyncio
async def test_overall_deadline_bounds_never_ending_stream(monkeypatch):
    monkeypatch.setattr("shared.eleven_speech_tts.OVERALL_TIMEOUT_SECONDS", 0.02)
    stream = Waiting()
    with pytest.raises(ElevenSpeechError) as caught:
        await ElevenSpeechTTS(config(), httpx.MockTransport(lambda _: response(stream=stream))).synthesize(TEXT)
    assert caught.value.code == "timeout" and stream.closed
    assert caught.value.__context__ is None and caught.value.__cause__ is None


@pytest.mark.asyncio
async def test_concurrent_explicit_requests_remain_separate_single_attempts():
    entered, release = asyncio.Event(), asyncio.Event()
    calls = []

    async def handler(request):
        sent = json.loads(request.content)["text"]
        calls.append(sent)
        if len(calls) == 2:
            entered.set()
        await release.wait()
        return response(wav_bytes(), text=sent)

    adapter = ElevenSpeechTTS(config(), httpx.MockTransport(handler))
    tasks = [asyncio.create_task(adapter.synthesize(text)) for text in ("Prvi tekst.", "Други текст.")]
    try:
        await asyncio.wait_for(entered.wait(), 1)
        assert calls == ["Prvi tekst.", "Други текст."]
        release.set()
        results = await asyncio.gather(*tasks)
        assert results == [wav_bytes(), wav_bytes()] and len(calls) == 2
    finally:
        release.set()
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.parametrize("word", ["Kalibracija", "kalibracija", "KALIBRACIJA", "kAlIbRaCiJa"])
def test_only_complete_approved_lexeme_has_explicit_pronunciation_candidate(word):
    original = "Rok nije potvrđen. " + word + ", 09:05. Документ није послат."
    sent = _pronunciation_text(original)
    assert sent == "Rok nije potvrđen. /kalibrat͡sija/, 09:05. Документ није послат."
    assert original == "Rok nije potvrđen. " + word + ", 09:05. Документ није послат."


@pytest.mark.parametrize("text", [
    "kalibracije", "kalibracijama", "prekalibracija", "Kalibracija2",
    "_Kalibracija", "Kalibracija_", "Калибрација", "Kalİbracija",
    "Kalibracija\u0301", "\u0301Kalibracija", "ŽKalibracija", "KalibracijaŽ",
    "P1234/2026, 042-B. 125.430,50 dinara. Нема измене чињеница.",
])
def test_pronunciation_candidate_never_generalizes_or_transliterates(text):
    assert _pronunciation_text(text) == text


@pytest.mark.asyncio
async def test_mapped_sent_text_requires_its_own_full_original_alignment():
    original = "Kalibracija. Rok nije potvrđen. Dokument nije poslat."
    sent = "/kalibrat͡sija/. Rok nije potvrđen. Dokument nije poslat."
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        assert body["text"] == sent
        assert set(body) == {"text", "model_id", "language_code", "voice_settings"}
        return response(wav_bytes(), text=sent)

    assert await ElevenSpeechTTS(config(), httpx.MockTransport(handler)).synthesize(original) == wav_bytes()
    assert len(calls) == 1 and original == "Kalibracija. Rok nije potvrđen. Dokument nije poslat."
    # The provider's normalized text must not replace full SENT-text coverage.
    wrong = timestamp_payload(wav_bytes(), original)
    wrong["normalized_alignment"] = timestamp_payload(wav_bytes(), sent)["alignment"]
    with pytest.raises(ElevenSpeechError, match="^invalid_alignment$"):
        await adapter_with_body(json.dumps(wrong).encode(), raw=True).synthesize(original)


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [b"", b"{", b"null", b"[]", b"\xff", b'{"audio_base64":"a","audio_base64":"b","alignment":{}}', b'{"audio_base64":"","alignment":NaN}'])
async def test_malformed_or_ambiguous_timestamp_json_fails_closed(body, caplog):
    with pytest.raises(ElevenSpeechError, match="^invalid_response$") as caught:
        await adapter_with_body(body, raw=True).synthesize(TEXT)
    assert caught.value.__context__ is None and caught.value.__cause__ is None
    assert TEXT not in caplog.text and SECRET not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("encoded", [None, 1, [], "not-base64", "YW Jj", "YWJj\n", "YWJj_", "é", "YQ===="])
async def test_audio_base64_is_strict_not_a_redirect_or_arbitrary_payload(encoded):
    payload = timestamp_payload(wav_bytes())
    payload["audio_base64"] = encoded
    with pytest.raises(ElevenSpeechError, match="^invalid_response$"):
        await adapter_with_body(json.dumps(payload).encode(), raw=True).synthesize(TEXT)


@pytest.mark.asyncio
async def test_encoded_audio_cap_is_checked_before_decoding():
    payload = {"audio_base64": "A" * ((((MAX_AUDIO_BYTES + 2) // 3) * 4) + 4), "alignment": None}
    with pytest.raises(ElevenSpeechError, match="^response_too_large$"):
        await adapter_with_body(json.dumps(payload).encode(), raw=True).synthesize(TEXT)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [
    "missing", "null", "characters_only", "missing_tail", "duplicate_tail", "changed_word",
    "normalized_only", "short_starts", "short_ends", "wrong_char_type", "multi_char_entry",
    "negative", "backwards_pair", "backwards_starts", "backwards_ends", "outside_wav",
    "boolean", "string", "infinity", "nan", "huge_integer", "all_zero",
])
async def test_full_sent_text_and_coherent_audio_bound_alignment_are_required(case):
    payload = timestamp_payload(wav_bytes(frames=24000))
    good = copy.deepcopy(payload["alignment"])
    alignment = payload["alignment"]
    starts, ends = alignment["character_start_times_seconds"], alignment["character_end_times_seconds"]
    if case == "missing": del payload["alignment"]
    elif case == "null": payload["alignment"] = None
    elif case == "characters_only": payload["alignment"] = {"characters": list(TEXT)}
    elif case == "missing_tail":
        for key in alignment: alignment[key] = alignment[key][:-1]
    elif case == "duplicate_tail":
        for key in alignment: alignment[key].append(alignment[key][-1])
    elif case == "changed_word": alignment["characters"][0] = "X"
    elif case == "normalized_only": payload["normalized_alignment"] = payload.pop("alignment")
    elif case == "short_starts": starts.pop()
    elif case == "short_ends": ends.pop()
    elif case == "wrong_char_type": alignment["characters"][0] = 1
    elif case == "multi_char_entry": alignment["characters"] = [TEXT]; starts[:] = [0]; ends[:] = [1]
    elif case == "negative": starts[0] = -0.1
    elif case == "backwards_pair": starts[0] = 0.5
    elif case == "backwards_starts": starts[-1] = 0
    elif case == "backwards_ends": ends[-1] = ends[-2] / 2
    elif case == "outside_wav": ends[-2] = ends[-1] = 1.01  # A lexical end remains strictly bounded.
    elif case == "boolean": starts[0] = False
    elif case == "string": starts[0] = "0"
    elif case == "infinity": ends[-1] = float("inf")
    elif case == "nan": starts[0] = float("nan")
    elif case == "huge_integer": ends[-1] = 10 ** 1000
    elif case == "all_zero": starts[:] = [0] * len(TEXT); ends[:] = [0] * len(TEXT)
    payload["normalized_alignment"] = good  # Never a fallback for invalid original coverage.
    expected = "invalid_response" if case in {"missing", "normalized_only", "infinity", "nan"} else "invalid_alignment"
    with pytest.raises(ElevenSpeechError, match="^" + expected + "$") as caught:
        await adapter_with_body(json.dumps(payload).encode(), raw=True).synthesize(TEXT)
    assert caught.value.status == 200 and caught.value.__context__ is None


@pytest.mark.asyncio
async def test_missing_tail_is_rejected_even_when_wav_is_structurally_complete():
    text = "Nacrt je spreman. Rok nije potvrđen. Dokument nije poslat."
    payload = timestamp_payload(wav_bytes(frames=24000), "Nacrt je spreman.")
    with pytest.raises(ElevenSpeechError, match="^invalid_alignment$"):
        await adapter_with_body(json.dumps(payload).encode(), raw=True).synthesize(text)


@pytest.mark.asyncio
async def test_expanded_ipa_text_over_transport_limit_never_reaches_http():
    original = "Kalibracija " * 166
    assert len(original) == 1992 <= MAX_TEXT_CHARS < len(_pronunciation_text(original))
    calls = []

    def forbidden(request):
        sent = json.loads(request.content)["text"]
        calls.append(sent)
        return response(wav_bytes(), text=sent)

    with pytest.raises(ElevenSpeechError, match="^invalid_input$"):
        await ElevenSpeechTTS(config(), httpx.MockTransport(forbidden)).synthesize(original)
    assert calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("text", [
    "Nacrt je spreman. Rok nije potvrđen. Dokument nije poslat.",
    "Налог 1234 није послат. Износ је 125.430,50 динара.",
])
async def test_echoed_full_text_with_only_first_word_timed_does_not_cover_tail(text):
    payload = timestamp_payload(wav_bytes(frames=24000), text)
    alignment = payload["alignment"]
    first_word = text.index(" ")
    alignment["character_start_times_seconds"] = [0.1 * i / first_word if i < first_word else 0.1 for i in range(len(text))]
    alignment["character_end_times_seconds"] = [0.1 * (i + 1) / first_word if i < first_word else 0.1 for i in range(len(text))]
    assert "".join(alignment["characters"]) == text  # Full echo alone is insufficient.
    with pytest.raises(ElevenSpeechError, match="^invalid_alignment$"):
        await adapter_with_body(json.dumps(payload).encode(), raw=True).synthesize(text)


@pytest.mark.asyncio
async def test_token_coverage_allows_blended_character_timings_and_zero_duration_punctuation():
    text = "Nacrt 1234 није послат."
    payload = timestamp_payload(wav_bytes(frames=24000), text)
    alignment = payload["alignment"]
    # At least one positive span in every letter/number token, not every letter.
    starts, ends, position, in_token = [], [], 0.0, False
    for character in text:
        lexical = character.isalnum()
        starts.append(position)
        if lexical and not in_token:
            position += 0.1
        ends.append(position)
        in_token = lexical
    alignment["character_start_times_seconds"] = starts
    alignment["character_end_times_seconds"] = ends
    assert await adapter_with_body(json.dumps(payload).encode(), raw=True).synthesize(text) == wav_bytes(frames=24000)


@pytest.mark.asyncio
@pytest.mark.parametrize("tail_seconds", [0.01, 0.08, 0.1])
async def test_observed_final_period_tail_with_complete_134_char_alignment(tail_seconds):
    # Frozen synthetic reproduction of actual CBC metadata: PCM10.56s,134
    # submitted chars, last period ends10.64s. This is not an actual audio file.
    original = ('KALIBRACIJA Otkaz ugovora o radu — Petrović protiv DOO Sever\n\n'
                'Potrebna je dopuna zadatka.\n\nPostojeći posao čeka konkretan podatak.')
    sent = ('/kalibrat͡sija/ Otkaz ugovora o radu — Petrović protiv DOO Sever\n\n'
            'Potrebna je dopuna zadatka.\n\nPostojeći posao čeka konkretan podatak.')
    assert len(original) == 130 and len(sent) == 134 and sent[-1] == '.'
    audio = wav_bytes(frames=253440)
    payload = timestamp_payload(audio, sent)
    alignment = payload['alignment']
    alignment['character_end_times_seconds'][-1] = 10.56 + tail_seconds
    assert all(start <= 10.56 for start in alignment['character_start_times_seconds'])
    assert all(end <= 10.56 for end in alignment['character_end_times_seconds'][:-1])
    assert await adapter_with_body(json.dumps(payload).encode(), raw=True).synthesize(original) == audio


@pytest.mark.asyncio
@pytest.mark.parametrize("text,index,overrun,start_overrun", [
    ('Nacrt', -1, 0.08, False),
    ('Nacrt 1234', -1, 0.08, False),
    ('Nacrt ', -1, 0.08, False),
    ('Nacrt🙂', -1, 0.08, False),
    ('Nacrt\u0301', -1, 0.08, False),
    ('Nacrt. Dalje.', 5, 0.08, False),
    ('Nacrt.', -1, 0.100001, False),
    ('Nacrt.', -1, 0.08, True),
])
async def test_final_punctuation_exception_never_relaxes_other_audio_bounds(text, index, overrun, start_overrun):
    payload = timestamp_payload(wav_bytes(frames=24000), text)
    alignment = payload['alignment']
    alignment['character_end_times_seconds'][index] = 1 + overrun
    if start_overrun:
        alignment['character_start_times_seconds'][index] = 1.01
    with pytest.raises(ElevenSpeechError, match='^invalid_alignment$'):
        await adapter_with_body(json.dumps(payload).encode(), raw=True).synthesize(text)
