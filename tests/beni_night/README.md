# Local-only Beni night proof

Explicit opt-in qualification. `proof_*.py` files deliberately follow the repository native/service harness convention and are NOT collected by the default Test Suite. They require this task-owned runtime (frozen originals, installed native OCR, public tokenizer cache). They do not run against production or read credentials. This is not a required-test skip or a claim that remote CI executed them.

From repository root, set PYTHON_DOTENV_DISABLED=1, owned TEMP/TMP, TIKTOKEN_CACHE_DIR, PYTEST_DISABLE_PLUGIN_AUTOLOAD=1, and the evidence path as recorded in BENI_REGISTAR_SPRINTOVA.md.

```powershell
$checks = Get-ChildItem tests/beni_night/proof_*.py | Where-Object { $_.Name -notin @('proof_s09_batch.py','proof_s09_manifest.py') } | ForEach-Object { $_.FullName }
python -X utf8 -m pytest -p tests.beni_night.offline -p pytest_asyncio.plugin -p anyio.pytest_plugin -q @checks
```

Run `proof_s09_manifest.py` first to freeze NEW 500-file inputs, only in a fresh owned runtime. `proof_s09_batch.py::test_calibration_regular_api_worker_and_independent_oracle` precedes the two full nodes. The complete command and original dated file paths are retained in the register/evidence; local-proof-path-map.json maps their names to the explicit opt-in files. Do not overwrite a prior frozen manifest to rerun an oracle against its historical results.

The proof is local Auth/DB/Storage/model doubles except where native OCR or an actual V2/API boundary is explicitly stated. Full durable 185-commit crash recovery and scoped office fairness remain BLOCKED by the unavailable existing service launcher. No cloud/paid transport is permitted.
