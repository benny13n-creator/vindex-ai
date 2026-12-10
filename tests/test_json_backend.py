"""Actual installed JSON engine + SDK import compatibility, no service calls."""
import importlib
import importlib.metadata
import json
import sys
from types import SimpleNamespace

import pytest

from scripts.verify_json_backend import verify


def test_actual_backend_is_verified_and_upstream_distribution_absent():
    verify()
    with pytest.raises(importlib.metadata.PackageNotFoundError):
        importlib.metadata.distribution('orjson')


def test_retained_upstream_distribution_is_rejected(monkeypatch):
    original = importlib.metadata.distribution
    monkeypatch.setattr(importlib.metadata, 'distribution',
        lambda name: object() if name == 'orjson' else original(name))
    with pytest.raises(RuntimeError, match='UPSTREAM_ORJSON_MUST_NOT_BE_INSTALLED'):
        verify()


def test_wrong_function_binding_is_rejected(monkeypatch):
    import meteorjson
    monkeypatch.setitem(sys.modules, 'orjson', SimpleNamespace(
        dumps=lambda *args, **kwargs: b'{}', loads=meteorjson.loads))
    with pytest.raises(RuntimeError, match='JSON_COMPATIBILITY_BACKEND_MISMATCH'):
        verify()


@pytest.mark.parametrize('module, attribute', [
    ('pinecone.openapi_support.deserializer', 'orjson'),
    ('pinecone.openapi_support.api_client_utils', 'orjson'),
    ('pinecone.openapi_support.rest_urllib3', 'orjson'),
    ('langsmith.client', '_orjson'),
])
def test_existing_sdk_serializers_bind_to_patched_engine(module, attribute):
    import meteorjson
    sdk = importlib.import_module(module)
    engine = getattr(sdk, attribute)
    assert engine.loads is meteorjson.loads
    assert engine.dumps is meteorjson.dumps


def test_roundtrip_preserves_synthetic_payload_and_unicode_keys():
    import orjson
    for index in range(256):
        expected = {'član_' + str(index): 'SYNTHETIC iznos 20.000 dinara',
                    'amount': 20000, 'source': ['A', 'B'], 'approved': False}
        encoded = orjson.dumps(expected)
        assert isinstance(encoded, bytes)
        assert orjson.loads(encoded) == json.loads(encoded) == expected


@pytest.mark.parametrize('payload', [b'\xff', b'{"unfinished":', b'[1,]'])
def test_invalid_json_is_rejected(payload):
    import orjson
    with pytest.raises(orjson.JSONDecodeError):
        orjson.loads(payload)


def test_installer_rejects_an_extra_exclusion_before_any_subprocess(tmp_path, monkeypatch):
    from scripts import install_dependencies as installer
    (tmp_path/'requirements-excluded-native.txt').write_text('orjson\npinecone\n', encoding='utf-8')
    monkeypatch.setattr(installer, 'ROOT', tmp_path)
    calls = []
    monkeypatch.setattr(installer.subprocess, 'run', lambda *a, **k: calls.append((a, k)))
    with pytest.raises(RuntimeError, match='UNREVIEWED_DEPENDENCY_EXCLUSION'):
        installer.main([])
    assert calls == []


def test_installer_removes_old_engine_and_verifies_fresh_process(tmp_path, monkeypatch):
    from scripts import install_dependencies as installer
    (tmp_path/'requirements-excluded-native.txt').write_text('# reviewed replacement\norjson\n', encoding='utf-8')
    monkeypatch.setattr(installer, 'ROOT', tmp_path)
    monkeypatch.setattr(installer.importlib.metadata, 'version', lambda name: installer.UV_VERSION)
    calls = []
    monkeypatch.setattr(installer.subprocess, 'run', lambda command, **kwargs: calls.append((command, kwargs)))
    installer.main(['-r', 'requirements.txt'])
    assert len(calls) == 3
    assert calls[0][0][-2:] == [sys.executable, 'orjson']
    assert 'uninstall' in calls[0][0]
    assert '--exclude' in calls[1][0] and calls[1][0][-2:] == ['-r', 'requirements.txt']
    assert calls[2][0] == [sys.executable, str(tmp_path/'scripts/verify_json_backend.py')]
    assert all(options == {'check': True} for _, options in calls)


def test_langsmith_actual_serializer_preserves_synthetic_payload():
    from langsmith.client import _dumps_json
    payload = {'text': 'SYNTHETIC čćšđž', 'amount': 20000, 'approved': False}
    assert json.loads(_dumps_json(payload)) == payload
