"""Regression checks for the production middleware and mailbox telemetry boundary."""
import asyncio
import os
from pathlib import Path
import subprocess
import sys

from fastapi import Request, Response

from shared.sentry import exclude_mailbox_events, sample_without_mailboxes


def test_production_headers_and_early_query_removal(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic")
    from api import security_headers

    async def get(path, query=b"example=synthetic"):
        request = Request({"type": "http", "method": "GET", "scheme": "https", "path": path,
                           "root_path": "", "headers": [], "query_string": query})
        async def complete(req):
            return Response(req.scope["query_string"], headers={
                "seen-query": str(req.scope.get("mailbox_callback_had_query"))
            })
        return await security_headers(request, complete)

    for path in ("/api/mailboxes/gmail/callback", "/api/mailboxes/microsoft/callback", "/api/mailboxes/gmail/complete",
                 "/api/mailboxes/connections/00000000-0000-4000-8000-000000000001/test-message"):
        response = asyncio.run(get(path))
        assert response.headers["seen-query"] == "True"
        assert asyncio.run(get(path, b"")).headers["seen-query"] == "False"
        assert response.body == b""
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert response.headers["x-frame-options"] == "DENY"
        assert "report-uri" not in response.headers["content-security-policy"]
    for suffix in ("inbox-auto", "inbox-auto/messages"):
        protected = asyncio.run(get("/api/mailboxes/connections/00000000-0000-4000-8000-000000000001/" + suffix))
        assert protected.headers["cache-control"] == "no-store"
        assert protected.headers["referrer-policy"] == "no-referrer"
        assert protected.headers["pragma"] == "no-cache"
        assert protected.headers["x-frame-options"] == "DENY"
        assert "report-uri" not in protected.headers["content-security-policy"]
    ordinary = asyncio.run(get("/api/version"))
    assert ordinary.body == b"example=synthetic"
    assert ordinary.headers["seen-query"] == "None"
    assert ordinary.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_production_sentry_options_and_normal_sampling(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic")
    import api
    import sentry_sdk

    configured = {}
    monkeypatch.setenv("SENTRY_DSN", "https://public@example.invalid/1")
    monkeypatch.setattr("sentry_sdk.integrations.starlette.StarletteIntegration.__init__",
                        lambda self, **options: None)
    monkeypatch.setattr(sentry_sdk, "init", lambda **options: configured.update(options))
    api._setup_sentry()
    assert configured["before_send"] is exclude_mailbox_events
    assert configured["traces_sampler"] is sample_without_mailboxes
    assert sample_without_mailboxes({}) == 0.05
    assert sample_without_mailboxes({"parent_sampled": False}) == 0
    assert sample_without_mailboxes({"parent_sampled": True}) == 1
    assert sample_without_mailboxes({"asgi_scope": {"path": "/api/mailboxes/gmail/callback"},
                                    "parent_sampled": True}) == 0
    ordinary = {"request": {"url": "https://example.invalid/api/version"}}
    assert exclude_mailbox_events(ordinary, {}) is ordinary


def test_recorded_sentry_envelopes():
    # SDK integrations monkey-patch Starlette process-wide. Exercise them in isolation.
    root = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, "-m", "tests.test_mailbox_callback_privacy"], cwd=root,
                   env={**os.environ, "SENTRY_DSN": ""}, check=True, timeout=45)


def _exercise_sentry_transport():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import sentry_sdk
    from sentry_sdk.integrations.fastapi import FastApiIntegration
    from sentry_sdk.integrations.starlette import StarletteIntegration
    from sentry_sdk.transport import Transport

    pending = []
    class LocalTransport(Transport):
        def capture_envelope(self, envelope):
            pending.append(envelope)

    # Select ordinary requests deterministically while using the production mailbox decision.
    def sampler(context):
        return sample_without_mailboxes({**context, "parent_sampled": True})

    canary = "synthetic-private-mailbox-field"
    sentry_sdk.init(dsn="https://public@example.invalid/1", transport=LocalTransport(),
                         auto_enabling_integrations=False,
                         integrations=[StarletteIntegration(), FastApiIntegration()],
                         traces_sampler=sampler, before_send=exclude_mailbox_events)
    app = FastAPI()

    @app.post("/api/mailboxes/{provider}/callback")
    async def callback(provider: str, request: Request):
        # Exercise both the ASGI request and explicit error-event attachment.
        sentry_sdk.capture_message((await request.body()).decode())
        return {"ok": True}

    @app.post("/api/mailboxes/gmail/complete")
    async def complete(body: dict):
        sentry_sdk.capture_message(body["receipt"])
        return {"ok": True}

    @app.get("/control")
    async def control():
        sentry_sdk.capture_message("public-control")
        return {"ok": True}

    with TestClient(app) as client:
        assert client.post("/api/mailboxes/gmail/callback", data={"code": canary}).is_success
        assert client.post("/api/mailboxes/gmail/complete", json={"receipt": canary}).is_success
        sentry_sdk.flush()
        assert not any(item.type in {"event", "transaction", "span", "span_v2"}
                       for e in pending for item in e.items)
        assert client.get("/control").is_success
        sentry_sdk.flush()

    bodies = [item.get_bytes() for e in pending for item in e.items]
    assert any(b"public-control" in body for body in bodies)
    assert all(canary.encode() not in body for body in bodies)


if __name__ == "__main__":
    _exercise_sentry_transport()
