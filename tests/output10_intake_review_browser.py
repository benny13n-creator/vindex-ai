"""Actual V2/Chromium regression; local HTTP/Auth/job doubles, not a service PASS.

Run: OUTPUT10_EVIDENCE=<owned directory> python tests/output10_intake_review_browser.py
No external host, OCR, model, database or production session is used.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.output10_lab.source import fingerprint

def main():
    out = Path(os.environ["OUTPUT10_EVIDENCE"])
    out.mkdir(parents=True, exist_ok=True)
    proof = {"status": "FAIL", "source": fingerprint(), "scenarios": [],
             "boundary": "REAL_V2_CHROMIUM_WITH_HTTP_AUTH_DB_DOUBLES"}
    server = None
    try:
        server = subprocess.Popen(
            ["node", "--input-type=module", "-e",
             "import {start} from './frontend-v2-ng/tests/fixtures/night01-intake.mjs';"
             "const f=await start();console.log(JSON.stringify({port:f.port,matter:f.matters[0].id}));"
             "process.on('SIGTERM',async()=>{await f.zatvori();process.exit(0);});"],
            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        info = json.loads(server.stdout.readline())
        base = "http://127.0.0.1:" + str(info["port"])
        blocked = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                for name, selected, denied, linked, width in [
                    ("selected-desktop", True, False, False, 1440),
                    ("unassigned-desktop", False, False, False, 1440),
                    ("selected-review-denied", True, True, False, 1440),
                    ("already-attached", True, False, True, 1440),
                    ("selected-mobile", True, False, False, 390)]:
                    state = {"status": "completed" if linked else "awaiting_review",
                             "attached": linked, "reviews": 0, "finalizes": 0, "job": None}
                    original = ("SYNTHETIC SELECTED MATTER SOURCE " + name).encode()
                    original_hash = hashlib.sha256(original).hexdigest()
                    ctx = browser.new_context(viewport={"width": width, "height": 900})
                    page = ctx.new_page()
                    errors = []
                    page.on("pageerror", lambda e: errors.append(type(e).__name__))
                    def only_local(route):
                        if route.request.url.startswith(base + "/"):
                            return route.continue_()
                        blocked.append("EXTERNAL_REQUEST_BLOCKED")
                        route.abort()
                    ctx.route("**/*", only_local)
                    legacy = os.environ.get("OUTPUT10_REVIEW_LEGACY")
                    if legacy:
                        proof["legacy_frontend_sha256"] = hashlib.sha256(Path(legacy).read_bytes()).hexdigest()
                        ctx.route("**/src/prijem-predmeta.js", lambda r: r.fulfill(
                            path=legacy, content_type="text/javascript"))
                    def intake(route):
                        request = route.request
                        path = request.url.split(base)[1]
                        if "/jobs/" not in path:
                            return route.continue_()
                        jid = path.split("/")[4]
                        state["job"] = jid
                        if path.endswith("/review/resolve"):
                            state["reviews"] += 1
                            if denied:
                                return route.fulfill(status=403, json={"detail": "SYNTHETIC_REVIEW_DENIED"})
                            assert state["status"] == "awaiting_review"
                            state["status"] = "completed"
                            return route.fulfill(json={"ok": True, "review_resolved_now": True,
                                                       "job_status_advanced": True, "already_finalized": False})
                        if path.endswith("/finalize"):
                            state["finalizes"] += 1
                            assert state["status"] == "completed", "FINALIZE_BEFORE_HUMAN_REVIEW"
                            assert request.post_data_json["predmet_id"] == info["matter"]
                            state["attached"] = True
                            return route.fulfill(json={"ok": True, "predmet_id": info["matter"],
                                                       "prikacivanje": "POTPUNO", "dokumenata_ukupno": 1,
                                                       "dokumenata_povezano": 1})
                        assert request.method == "GET" and path.endswith(jid), "UNEXPECTED_JOB_ROUTE"
                        response = route.fetch()
                        assert response.status == 200
                        body = response.json()
                        body["job"].update(
                            status=state["status"],
                            predmet_id=info["matter"] if selected or state["attached"] else None,
                            prikacivanje="PRIKACENO" if state["attached"] else "NIJE_PRIKACENO")
                        return route.fulfill(response=response, json=body)
                    ctx.route("**/api/smart-intake/**", intake)
                    ctx.add_init_script("""if(!sessionStorage.getItem('init')){
                        sessionStorage.setItem('init','1');
                        localStorage.setItem('sb-czsxymueizfqrbbgqqob-auth-token',
                        JSON.stringify({access_token:'night01-local-synthetic-only',
                        refresh_token:'synthetic',expires_at:2000000000,user:{id:'syntheticA'}}));}""")
                    try:
                        page.goto(base + "/?rezim=live#/predmeti/" + info["matter"] + "/prijem")
                        page.set_input_files("#pd-fajlovi", {"name": name + ".txt",
                                             "mimeType": "text/plain", "buffer": original})
                        page.locator("#pd-otpremi").click()
                        page.locator(".intake__value[data-polje=case_number]").wait_for()
                        review = page.get_by_role("button", name="Potvrđujem pregled", exact=True)
                        attach = page.get_by_role("button", name="Prikači ovom predmetu", exact=True)
                        if linked:
                            assert review.count() == attach.count() == 0
                            assert state["reviews"] == state["finalizes"] == 0
                        else:
                            # RED on the original frontend: selected matter is a destination,
                            # not evidence that review/finalization has already happened.
                            assert review.count() == 1, "REVIEW_HIDDEN_FOR_SELECTED_MATTER"
                            assert attach.count() == 0, "ATTACH_AVAILABLE_BEFORE_REVIEW"
                            review.click()
                            if denied:
                                page.get_by_text("Ništa nije promenjeno.", exact=False).wait_for()
                                assert state["status"] == "awaiting_review"
                                assert state["reviews"] == 1 and state["finalizes"] == 0
                                assert attach.count() == 0
                            else:
                                attach.wait_for()
                                assert state["reviews"] == 1 and state["finalizes"] == 0
                                attach.click()
                                page.get_by_text("Prikačeno ovom predmetu.", exact=True).wait_for()
                                assert state["reviews"] == state["finalizes"] == 1
                                jid = state["job"]
                                page.screenshot(path=str(out / (name + "-attached.png")), full_page=True)
                                page.reload()
                                # Completed jobs leave the pending-recovery list. Read the same
                                # persisted job through the authenticated browser HTTP contract.
                                saved = page.evaluate("""async (id) => {
                                    const r=await fetch('/api/smart-intake/jobs/'+id,
                                      {headers:{Authorization:'Bearer night01-local-synthetic-only'}});
                                    if(!r.ok)throw Error('JOB_READBACK_FAILED');return r.json();
                                }""", jid)
                                assert saved["job"]["id"] == jid
                                assert saved["job"]["predmet_id"] == info["matter"]
                                assert saved["job"]["status"] == "completed"
                                assert saved["job"]["prikacivanje"] == "PRIKACENO"
                                assert state["job"] == jid
                                assert state["reviews"] == state["finalizes"] == 1
                                assert review.count() == attach.count() == 0
                        assert hashlib.sha256(original).hexdigest() == original_hash
                        assert not blocked and not errors
                        page.screenshot(path=str(out / (name + ".png")), full_page=True)
                        proof["scenarios"].append({**state, "job_status": state["status"], "name": name, "status": "PASS",
                            "matter": info["matter"], "original_sha256": original_hash,
                            "js_errors": errors, "external_attempts": len(blocked)})
                    except BaseException as exc:
                        page.screenshot(path=str(out / (name + "-FAIL.png")), full_page=True)
                        proof["failure"] = {"scenario": name, "class": type(exc).__name__,
                            "assertion": str(exc) if isinstance(exc, AssertionError) else "BROWSER_STEP_FAILED",
                            "state": state}
                        raise
                    finally:
                        ctx.close()
            finally:
                browser.close()
                proof["chromium_closed"] = True
        proof["status"] = "PASS"
    finally:
        if server:
            server.terminate()
            try:
                server.communicate(timeout=8)
            except subprocess.TimeoutExpired:
                server.kill()
                server.communicate(timeout=5)
            proof["fixture_stopped"] = server.poll() is not None
        (out / "result.json").write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
    print("PASS: 5 V2 intake review scenarios; local HTTP/Auth/job doubles; 0 external calls.")
if __name__ == "__main__":
    main()

