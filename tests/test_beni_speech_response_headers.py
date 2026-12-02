"""Actual app middleware denials; synthetic subprocess, no service/audio proof."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEECH_PATHS = ("/api/beni/speech/prepare", "/api/beni/speech/audio")
NEIGHBOR_PATHS = ("/api/beni", "/api/beni/speech/prepare-extra")
_SYSTEM_ENV = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT",
               "NUMBER_OF_PROCESSORS", "LANG", "LC_ALL")

_PROBE = r'''
import json, socket
import dotenv
# Do not import any local .env credentials in this fresh application process.
dotenv.load_dotenv = lambda *args, **kwargs: False
counts = {"network": 0, "provider": 0, "debit": 0, "store": 0, "handler": 0}
real_connect, real_resolve = socket.socket.connect, socket.getaddrinfo
def blocked(kind):
    def fail(*args, **kwargs):
        counts[kind] += 1
        raise AssertionError("forbidden synthetic probe effect: " + kind)
    return fail
def connect(instance, address):
    if instance.family == getattr(socket, "AF_UNIX", -1) or (
        isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1")
    ):
        return real_connect(instance, address)
    return blocked("network")()
def resolve(host, *args, **kwargs):
    if host in ("localhost", "127.0.0.1", "::1"):
        return real_resolve(host, *args, **kwargs)
    return blocked("network")()
socket.socket.connect, socket.getaddrinfo = connect, resolve

from fastapi.testclient import TestClient
import api
from shared import eleven_speech_tts, beni_speech, audit_immutable
from routers import beni as beni_routes
from shared.usage import UsageService

paths = {getattr(route, "path", "") for route in api.app.routes}
assert {"/api/beni/speech/prepare", "/api/beni/speech/audio"} <= paths
api._USER_API_LIMIT = 0
api._USER_RATE.clear()
api.verify_token_local = lambda token: {"sub": "11111111-1111-4111-8111-111111111111"}
recorded = []
api._anomaly_record = lambda uid, path, ip, is_ai: recorded.append({"path": path, "ai": is_ai})
async def no_audit(*args, **kwargs):
    return None
audit_immutable.log_action = no_audit
# Tripwires prove that the actual early limiter never enters speech/data/debit.
api._get_supa = beni_routes._get_supa = blocked("store")
api._deduct_credit = api._sb_deduct_credit = blocked("debit")
UsageService.consume = blocked("debit")
eleven_speech_tts.ElevenSpeechTTS.synthesize = blocked("provider")
beni_speech.prepare = beni_speech.synthesize = blocked("handler")

body = {"kind": "draft", "reference_id": "22222222-2222-4222-8222-222222222222",
        "expected_revision": 1}
audio = {**body, "expected_text_sha256": "a" * 64,
         "expected_source_fence_sha256": "b" * 64,
         "expected_policy_revision": "synthetic-v1", "segment_index": 0}
out = {"responses": {}}
client = TestClient(api.app, follow_redirects=False)
try:
    for path in ("/api/beni/speech/prepare", "/api/beni/speech/audio",
                 "/api/beni", "/api/beni/speech/prepare-extra"):
        response = client.post(path, json=audio if path.endswith("/audio") else body,
                               headers={"Authorization": "Bearer SYNTHETIC-LOCAL-TOKEN",
                                        "Origin": "http://localhost"})
        out["responses"][path] = {"status": response.status_code, "headers": dict(response.headers),
                                  "body": response.json()}
    response = client.get("/app")
    out["app"] = {"status": response.status_code, "csp": response.headers.get("content-security-policy", "")}
finally:
    client.close()
out["counts"], out["recorded"] = counts, recorded
print("SPEECH_HEADERS_PROBE=" + json.dumps(out, ensure_ascii=True))
'''


@pytest.fixture(scope="module")
def actual_app_probe(tmp_path_factory):
    child = tmp_path_factory.mktemp("speech-header-subprocess")
    env = {key: os.environ[key] for key in _SYSTEM_ENV if key in os.environ}
    env.update({key: str(child) for key in ("TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA")})
    env.update({
        "SUPABASE_URL": "https://fake.supabase.co", "SUPABASE_ANON_KEY": "fake-anon-key",
        "SUPABASE_SERVICE_KEY": "fake-service-key", "SUPABASE_JWT_SECRET": "synthetic-jwt-secret-longer-than-32-chars",
        "OPENAI_API_KEY": "sk-fake", "PINECONE_API_KEY": "fake-pinecone", "PINECONE_HOST": "https://fake.pinecone.io",
        "FIELD_ENCRYPTION_KEY": "a" * 64, "FOUNDER_EMAILS": "synthetic@example.invalid",
        "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHON_DOTENV_DISABLED": "1",
        "VINDEX_V2_NG_PRIMARY_ENABLED": "1",
    })
    result = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", _PROBE], cwd=ROOT, env=env,
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    lines = [line for line in result.stdout.splitlines() if line.startswith("SPEECH_HEADERS_PROBE=")]
    assert result.returncode == 0 and len(lines) == 1, f"isolated app probe failed ({result.returncode}): {result.stderr[-3000:]}"
    return json.loads(lines[0].split("=", 1)[1])


@pytest.mark.parametrize("path", SPEECH_PATHS)
def test_actual_user_limit_denial_never_caches_speech(path, actual_app_probe):
    response = actual_app_probe["responses"][path]
    assert response["status"] == 429
    assert "no-store" in response["headers"]["cache-control"].split(", ")
    assert response["headers"]["pragma"] == "no-cache"
    assert "authorization" in {value.strip().lower() for value in response["headers"]["vary"].split(",")}
    assert "Previše zahteva" in response["body"]["greska"]


@pytest.mark.parametrize("path", NEIGHBOR_PATHS)
def test_speech_cache_scope_does_not_expand_to_neighbor_api(path, actual_app_probe):
    response = actual_app_probe["responses"][path]
    assert response["status"] == 429
    assert "cache-control" not in response["headers"]
    assert "pragma" not in response["headers"]
    assert "authorization" not in {value.strip().lower() for value in response["headers"].get("vary", "").split(",")}


def test_rate_denial_has_no_speech_provider_store_or_debit_effect(actual_app_probe):
    assert actual_app_probe["counts"] == {"network": 0, "provider": 0, "debit": 0, "store": 0, "handler": 0}
    assert actual_app_probe["recorded"] == [{"path": path, "ai": False} for path in (*SPEECH_PATHS, *NEIGHBOR_PATHS)]


def test_actual_app_csp_allows_same_origin_blob_audio_without_provider_connections(actual_app_probe):
    assert actual_app_probe["app"]["status"] == 200
    csp = {tokens[0]: tokens[1:] for part in actual_app_probe["app"]["csp"].split(";") if (tokens := part.split())}
    assert set(csp["media-src"]) == {"'self'", "blob:"}
    assert all("speech.microsoft.com" not in source and "cognitiveservices.azure.com" not in source
               and "texttospeech.googleapis.com" not in source and "elevenlabs.io" not in source and source != "*" for source in csp["connect-src"] )
