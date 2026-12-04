"""Explicit S17 Chromium target. Every browser request is fulfilled locally or aborted."""
import json
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright
import pytest

from tests.test_mailbox_routes import HEADERS, MAIL, SELECTION, UID, app_client


@pytest.fixture(scope="module")
def security_middleware():
    # Import the genuine middleware before the function-scoped mailbox auth fixture is installed.
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("OPENAI_API_KEY", "synthetic")
        from api import security_headers
        return security_headers


@pytest.mark.parametrize("signed_in", [True, False], ids=["existing-session", "missing-session"])
def test_google_form_navigation(security_middleware, app_client, signed_in):
    router_client, _, _, provider_calls = app_client
    app = FastAPI()
    app.middleware("http")(security_middleware)
    app.mount("/v2/app/src", StaticFiles(directory=Path(__file__).resolve().parents[1] / "frontend-v2-ng/src"))
    app.mount("/", router_client.app)
    app_origin = "https://vindex.example.invalid"
    google = "https://accounts.google.com"
    callback_path = "/api/mailboxes/gmail/callback"
    complete_path = "/api/mailboxes/gmail/complete"
    code = "synthetic-browser-form-code"
    with TestClient(app, base_url=app_origin) as server, sync_playwright() as playwright:
        begin = server.post("/api/mailboxes/gmail/connect", headers=HEADERS, json={"mailbox": MAIL, "selection": SELECTION})
        assert begin.status_code == 200
        authorization = begin.json()["authorization_url"]
        params = parse_qs(urlsplit(authorization).query)
        assert params["response_mode"] == ["form_post"] and params["redirect_uri"] == [app_origin + callback_path]
        state = params["state"][0]
        # Seed the same localStorage entry read by the actual V2 session module.
        storage = {"cookies": [], "origins": []}
        if signed_in:
            session = {"user": {"id": UID}, "access_token": HEADERS["Authorization"].removeprefix("Bearer ")}
            storage["origins"].append({"origin": app_origin, "localStorage": [
                {"name": "sb-czsxymueizfqrbbgqqob-auth-token", "value": json.dumps(session)}]})
        callbacks, completions, unexpected = [], [], []

        def dispatch(route):
            request = route.request
            if request.url == authorization and request.method == "GET":
                form = (f'<form method="post" action="{app_origin}{callback_path}">'
                        f'<input type="hidden" name="state" value="{escape(state, quote=True)}">'
                        f'<input type="hidden" name="code" value="{code}"><button>Continue</button></form>')
                route.fulfill(content_type="text/html; charset=utf-8", body=form)
                return
            url = urlsplit(request.url)
            allowed = {callback_path: "POST", complete_path: "POST", "/v2/app/src/session.js": "GET",
                       "/v2/app/src/api.js": "GET", "/api/mailboxes/callback.js": "GET"}
            if (url.scheme + "://" + url.netloc != app_origin or url.query or url.fragment
                    or allowed.get(url.path) != request.method):
                # A browser may fetch its default icon; keep even that request in-process.
                if url.path != "/favicon.ico" or url.netloc != urlsplit(app_origin).netloc:
                    unexpected.append("unrecognized browser request")
                route.abort()
                return
            headers = request.all_headers()
            body = request.post_data_buffer
            response = server.request(request.method, url.path, headers=headers, content=body)
            if url.path == callback_path:
                callbacks.append(response.status_code)
                assert request.is_navigation_request() and request.frame.url.startswith(google + "/")
                assert headers.get("origin") in (google, "null")
                assert "authorization" not in headers and "application/x-www-form-urlencoded" in headers["content-type"]
                assert parse_qs(body.decode()) == {"code": [code], "state": [state]}
                assert response.headers["referrer-policy"] == "no-referrer" and response.headers["cache-control"] == "no-store"
                assert "script-src 'self'" in response.headers["content-security-policy"]
                assert state not in response.text and code not in response.text and 'name="vindex-mailbox-receipt"' in response.text
            elif url.path == complete_path:
                completions.append(response.status_code)
                assert headers["authorization"] == HEADERS["Authorization"] and not headers.get("referer")
                receipt = json.loads(body)
                assert set(receipt) == {"receipt"} and receipt["receipt"].startswith("mbx1:")
                assert code not in receipt["receipt"] and state not in receipt["receipt"]
            route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.content)

        # Unknown hosts cannot resolve even if a Chromium background service bypasses page routing.
        browser = playwright.chromium.launch(args=["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND"])
        try:
            context = browser.new_context(storage_state=storage, service_workers="block")
            context.route("**/*", dispatch)
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda _: errors.append("page error"))
            page.goto(authorization)
            page.get_by_role("button", name="Continue").click()
            expect(page.locator("#mailbox-result")).to_contain_text("Nalog je povezan" if signed_in else "Prijava je potrebna")
            assert page.url == app_origin + callback_path
            assert page.locator('meta[name="vindex-mailbox-receipt"]').count() == 0
            assert callbacks == [200] and completions == ([200] if signed_in else []) and not unexpected and not errors
            assert len(provider_calls) == (4 if signed_in else 0)
            rows = server.get("/api/mailboxes/connections", headers=HEADERS).json()["connections"]
            assert len(rows) == int(signed_in)
            if signed_in:
                assert rows[0]["mailbox"] == MAIL and rows[0]["state"] == "ACTIVE" and not rows[0]["sync_started"]
        finally:
            browser.close()
