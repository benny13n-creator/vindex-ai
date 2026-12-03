"""Offline REST/WAV transport contracts; no Eldrin audio-quality claim."""
import asyncio
import io
import json
import socket
import struct
import wave

import httpx
import pytest

from shared.eleven_speech_tts import (
    ENDPOINT, LANGUAGE_CODE, MAX_AUDIO_BYTES, MAX_TEXT_CHARS, MODEL_ID,
    OUTPUT_FORMAT, SYNTHESIS_URL, VOICE, ElevenSpeechConfig, ElevenSpeechError,
    ElevenSpeechTTS,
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


def response(content=None, *, status=200, media="audio/wav", headers=None, stream=None):
    values = httpx.Headers({"Content-Type": media, **(headers or {})}, encoding="utf-8")
    return httpx.Response(status, headers=values, stream=stream or Chunks([content or b""]))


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
        assert request.headers["Accept"] == "audio/wav"
        assert request.headers["Accept-Encoding"] == "identity"
        assert request.extensions["timeout"] == {"connect": 5.0, "read": 10.0, "write": 5.0, "pool": 5.0}
        assert json.loads(request.content) == {
            "model_id": MODEL_ID, "language_code": LANGUAGE_CODE,
            "inputs": [{"text": text, "voice_id": VOICE}],
            "settings": {"stability": 0.5, "similarity": 0.75},
        }
        return response(audio, media="audio/wav; charset=binary")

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
        assert json.loads(request.content)["inputs"][0]["text"] == text
        return response(wav_bytes())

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
    ("text/html", {}, "invalid_response"), ("application/json", {}, "invalid_response"),
    ("audio/mpeg", {}, "invalid_response"), ("", {}, "invalid_response"),
    ("audio/wav", {"Content-Encoding": "gzip"}, "invalid_response"),
    ("audio/wav", {"Content-Length": "-1"}, "invalid_response"),
    ("audio/wav", {"Content-Length": "garbage"}, "invalid_response"),
    ("audio/wav", {"Content-Length": "٤"}, "invalid_response"),
    ("audio/wav", {"Content-Length": "1, 1"}, "invalid_response"),
    ("audio/wav", {"Content-Length": str(MAX_AUDIO_BYTES + 1)}, "response_too_large"),
    ("audio/wav", {"Content-Length": "9" * 5000}, "response_too_large"),
], ids=["html", "json", "mp3", "missing-type", "gzip", "negative-length", "garbage-length", "unicode-length", "duplicate-length", "large-length", "huge-length"])
async def test_bad_headers_fail_before_reading_audio(media, headers, code):
    stream = Chunks([wav_bytes()])
    with pytest.raises(ElevenSpeechError) as caught:
        await ElevenSpeechTTS(config(), httpx.MockTransport(lambda _: response(media=media, headers=headers, stream=stream))).synthesize(TEXT)
    assert caught.value.code == code and stream.reads == 0 and stream.closed


@pytest.mark.asyncio
@pytest.mark.parametrize("media", ["audio/wav", "audio/x-wav", "application/octet-stream"])
async def test_declared_binary_media_still_requires_and_preserves_exact_valid_wav(media):
    audio = wav_bytes()
    assert await adapter_with_body(audio, media=media).synthesize(TEXT) == audio
    with pytest.raises(ElevenSpeechError, match="^invalid_audio$"):
        await adapter_with_body(b'{"audioContent":"not-raw-wav"}', media=media).synthesize(TEXT)


@pytest.mark.asyncio
async def test_mismatched_length_is_not_a_complete_response():
    audio = wav_bytes()
    stream = Chunks([audio])
    with pytest.raises(ElevenSpeechError, match="^invalid_response$"):
        await ElevenSpeechTTS(config(), httpx.MockTransport(lambda _: response(stream=stream, headers={"Content-Length": str(len(audio) + 1)}))).synthesize(TEXT)
    assert stream.closed


@pytest.mark.asyncio
async def test_stream_cap_stops_before_an_unbounded_read():
    stream = Chunks([b"x" * 65536] * (MAX_AUDIO_BYTES // 65536 + 2))
    with pytest.raises(ElevenSpeechError, match="^response_too_large$"):
        await ElevenSpeechTTS(config(), httpx.MockTransport(lambda _: response(stream=stream))).synthesize(TEXT)
    assert stream.reads == MAX_AUDIO_BYTES // 65536 + 1 and stream.closed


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
        calls.append(json.loads(request.content)["inputs"][0]["text"])
        if len(calls) == 2:
            entered.set()
        await release.wait()
        return response(wav_bytes())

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
