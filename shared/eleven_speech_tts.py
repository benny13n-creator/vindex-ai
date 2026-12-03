"""Bounded, explicit Eleven v4/Eldrin transport for authorized source text.

Construction is inert. No model/voice fallback, automatic retry or Generation 2
selector exists. The caller owns authorization, source selection and budgets.
Provider diagnostics, source text and credentials never enter public errors.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import struct
from dataclasses import dataclass, field
from typing import Mapping

import httpx


ENDPOINT = "https://api.elevenlabs.io"
VOICE = "6WwXjDDEMyNmFG95zycZ"
MODEL_ID = "eleven_v4"
LANGUAGE_CODE = "sr"
OUTPUT_FORMAT = "wav_24000"
SYNTHESIS_URL = ENDPOINT + "/v1/text-to-dialogue?output_format=" + OUTPUT_FORMAT
MAX_TEXT_CHARS = 2000
MAX_AUDIO_BYTES = 4 * 1024 * 1024
OVERALL_TIMEOUT_SECONDS = 20.0
_AUDIO_TAG = re.compile(r"\[[^\[\]]+\]")
_WAV_MEDIA = frozenset(("audio/wav", "audio/x-wav", "application/octet-stream"))


class ElevenSpeechError(Exception):
    """Safe classification only; no key, input, provider body or exception."""

    def __init__(self, code: str, status: int | None = None):
        self.code = code
        self.status = status
        super().__init__(code)


@dataclass(frozen=True)
class ElevenSpeechConfig:
    api_key: str = field(default="", repr=False)
    endpoint: str = ENDPOINT
    voice: str = VOICE
    model: str = MODEL_ID
    language: str = LANGUAGE_CODE
    output_format: str = OUTPUT_FORMAT

    def __post_init__(self) -> None:
        if (
            not isinstance(self.api_key, str)
            or len(self.api_key) > 4096
            or not self.api_key.isascii()
            or any(ord(c) <= 32 or ord(c) == 127 for c in self.api_key)
            or self.endpoint != ENDPOINT
            or self.voice != VOICE
            or self.model != MODEL_ID
            or self.language != LANGUAGE_CODE
            or self.output_format != OUTPUT_FORMAT
        ):
            raise ElevenSpeechError("configuration")

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "ElevenSpeechConfig":
        # Only this secret is environment-configurable. Every request target and
        # output-affecting provider choice remains fixed and independently checked.
        env = os.environ if environ is None else environ
        return cls(api_key=env.get("ELEVENLABS_API_KEY", ""))


def _request_body(text: str, locale: str) -> bytes:
    if (
        locale != LANGUAGE_CODE
        or not isinstance(text, str)
        or not text.strip()
        or len(text) > MAX_TEXT_CHARS
    ):
        raise ElevenSpeechError("invalid_input")
    for character in text:
        value = ord(character)
        if not (
            value in (9, 10, 13)
            or 0x20 <= value <= 0x7E
            or 0xA0 <= value <= 0xD7FF
            or 0xE000 <= value <= 0xFFFD
            or 0x10000 <= value <= 0x10FFFF
        ):
            raise ElevenSpeechError("invalid_input")
    # Bracketed spans can be model instructions, even in a plain text field.
    # Refuse this unsupported input rather than deleting or rewriting content.
    if _AUDIO_TAG.search(text):
        raise ElevenSpeechError("unsupported_input")
    return json.dumps({
        "model_id": MODEL_ID,
        "language_code": LANGUAGE_CODE,
        "inputs": [{"text": text, "voice_id": VOICE}],
        "settings": {"stability": 0.5, "similarity": 0.75},
    }, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _validate_wav(data: bytes) -> None:
    """Require a complete, nonempty PCM16 mono 24 kHz RIFF/WAV container."""
    if (
        len(data) < 44
        or len(data) > MAX_AUDIO_BYTES
        or data[:4] != b"RIFF"
        or data[8:12] != b"WAVE"
        or int.from_bytes(data[4:8], "little") + 8 != len(data)
    ):
        raise ElevenSpeechError("invalid_audio", 200)
    position = 12
    formats = 0
    payloads = 0
    while position < len(data):
        if position + 8 > len(data):
            raise ElevenSpeechError("invalid_audio", 200)
        kind = data[position:position + 4]
        size = int.from_bytes(data[position + 4:position + 8], "little")
        start = position + 8
        end = start + size
        padded_end = end + (size & 1)
        if padded_end > len(data):
            raise ElevenSpeechError("invalid_audio", 200)
        if kind == b"fmt ":
            formats += 1
            if size not in (16, 18) or (size == 18 and data[start + 16:start + 18] != b"\0\0"):
                raise ElevenSpeechError("invalid_audio", 200)
            audio_format, channels, rate, byte_rate, alignment, bits = struct.unpack_from(
                "<HHIIHH", data, start
            )
            if (audio_format, channels, rate, byte_rate, alignment, bits) != (1, 1, 24000, 48000, 2, 16):
                raise ElevenSpeechError("invalid_audio", 200)
        elif kind == b"data":
            payloads += 1
            if formats != 1 or size == 0 or size % 2:
                raise ElevenSpeechError("invalid_audio", 200)
        position = padded_end
    if formats != 1 or payloads != 1:
        raise ElevenSpeechError("invalid_audio", 200)


class ElevenSpeechTTS:
    def __init__(self, config: ElevenSpeechConfig, transport: httpx.AsyncBaseTransport | None = None):
        if not isinstance(config, ElevenSpeechConfig):
            raise ElevenSpeechError("configuration")
        self._config = config
        self._transport = transport

    def ensure_configured(self) -> None:
        """Inert preflight before reserving the application's character budget."""
        if not self._config.api_key:
            raise ElevenSpeechError("configuration")

    async def synthesize(self, text: str, locale: str = LANGUAGE_CODE) -> bytes:
        self.ensure_configured()
        body = _request_body(text, locale)
        headers = {
            "xi-api-key": self._config.api_key,
            "User-Agent": "Vindex-Beni-TTS/1",
            "Content-Type": "application/json",
            "Accept": "audio/wav",
            "Accept-Encoding": "identity",
        }
        try:
            async with asyncio.timeout(OVERALL_TIMEOUT_SECONDS):
                transport = self._transport
                if transport is None:
                    transport = httpx.AsyncHTTPTransport(retries=0, trust_env=False)
                async with httpx.AsyncClient(
                    transport=transport,
                    timeout=httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0),
                    limits=httpx.Limits(max_connections=1, max_keepalive_connections=0),
                    trust_env=False,
                    follow_redirects=False,
                ) as client:
                    async with client.stream("POST", SYNTHESIS_URL, headers=headers, content=body) as response:
                        status = response.status_code
                        if status == 401:
                            raise ElevenSpeechError("authentication", status)
                        if status == 402:
                            raise ElevenSpeechError("payment_required", status)
                        if status == 403:
                            raise ElevenSpeechError("authorization", status)
                        if status == 429:
                            raise ElevenSpeechError("throttled", status)
                        if status in (400, 415, 422):
                            raise ElevenSpeechError("invalid_request", status)
                        if status != 200:
                            raise ElevenSpeechError("unavailable", status)
                        media = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                        if media not in _WAV_MEDIA:
                            raise ElevenSpeechError("invalid_response", status)
                        if response.headers.get("Content-Encoding", "identity").lower() not in ("", "identity"):
                            raise ElevenSpeechError("invalid_response", status)
                        declared = response.headers.get("Content-Length")
                        if declared is not None:
                            if not declared.isascii() or not declared.isdecimal():
                                raise ElevenSpeechError("invalid_response", status)
                            if len(declared) > 10 or int(declared) > MAX_AUDIO_BYTES:
                                raise ElevenSpeechError("response_too_large", status)
                        data = bytearray()
                        async for chunk in response.aiter_raw(chunk_size=65536):
                            if len(data) + len(chunk) > MAX_AUDIO_BYTES:
                                raise ElevenSpeechError("response_too_large", status)
                            data.extend(chunk)
                        if declared is not None and int(declared) != len(data):
                            raise ElevenSpeechError("invalid_response", status)
                        audio = bytes(data)
                        _validate_wav(audio)
                        return audio
        except ElevenSpeechError:
            raise
        except (httpx.TimeoutException, TimeoutError):
            failure = "timeout"
        except Exception:
            # Transport/parser failures may contain request headers or input.
            # Classify after their context is discarded. CancelledError remains
            # a BaseException and propagates to close the stream immediately.
            failure = "unavailable"
        raise ElevenSpeechError(failure)
