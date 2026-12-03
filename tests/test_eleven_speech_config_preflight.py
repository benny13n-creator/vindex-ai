"""An absent credential must fail before a persistent character reservation."""
import httpx
import pytest

from shared.eleven_speech_tts import ElevenSpeechConfig, ElevenSpeechError, ElevenSpeechTTS


def test_configuration_preflight_is_inert(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("configuration preflight must not create a provider client")

    monkeypatch.setattr(httpx, "AsyncClient", forbidden)
    adapter = ElevenSpeechTTS(ElevenSpeechConfig(api_key="SYNTHETIC"))
    assert adapter.ensure_configured() is None


def test_missing_key_preflight_is_a_safe_configuration_failure(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("missing credential must not reach the provider")

    monkeypatch.setattr(httpx, "AsyncClient", forbidden)
    adapter = ElevenSpeechTTS(ElevenSpeechConfig())
    with pytest.raises(ElevenSpeechError) as caught:
        adapter.ensure_configured()
    assert caught.value.code == "configuration"
    assert caught.value.status is None
    assert str(caught.value) == "configuration"
