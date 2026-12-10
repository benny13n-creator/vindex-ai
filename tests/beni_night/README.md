# Local-only Beni night proof

Explicit opt-in qualification. `proof_*.py` files deliberately follow the repository native/service harness convention and are NOT collected by the default Test Suite. They require this task-owned runtime (frozen originals, installed native OCR, public tokenizer cache). They do not run against production or read credentials. They are now explicitly invoked by the existing S08 parser workflow in an owned BENI_NIGHT_ROOT with local Tesseract; the executed commit and node list, not discovery alone, determine CI evidence.

From repository root, set PYTHON_DOTENV_DISABLED=1, owned TEMP/TMP, TIKTOKEN_CACHE_DIR, PYTEST_DISABLE_PLUGIN_AUTOLOAD=1, and the evidence path as recorded in BENI_REGISTAR_SPRINTOVA.md.

```powershell
$checks = Get-ChildItem tests/beni_night/proof_*.py | Where-Object { $_.Name -notin @('proof_s09_batch.py','proof_s09_manifest.py') } | ForEach-Object { $_.FullName }
python -X utf8 -m pytest -p tests.beni_night.offline -p pytest_asyncio.plugin -p anyio.pytest_plugin -q @checks
```

Run `proof_s09_manifest.py` first to freeze NEW 500-file inputs, only in a fresh owned runtime. `proof_s09_batch.py::test_calibration_regular_api_worker_and_independent_oracle` precedes the two full nodes. The complete command and original dated file paths are retained in the register/evidence; local-proof-path-map.json maps their names to the explicit opt-in files. Do not overwrite a prior frozen manifest to rerun an oracle against its historical results.

The proof is local Auth/DB/Storage/model doubles except where native OCR or an actual V2/API boundary is explicitly stated. Local Docker remains unavailable. The existing owned CI service launcher now has a separate scoped 500-file/185-receipt/fairness proof and the existing S03 recovery matrix; its actual result must be read separately. That path proves a prepared Office document bound to a matter, not the legacy archive finalizer. The LAB-only rate-window clock preserves quotas and requires a definite 429 with no business write before simulating elapsed waiting; it does not qualify production throughput, Auth/JWT expiry or DB-time behavior. No cloud/paid transport is permitted.

The later `beni-s09-archive.yml` target is a separate actual legacy archive proof:
normal GoTrue/API/worker/native OCR/finalizer/Storage and fresh user readback,
with predeclared physical 500-file corpora and local model/vector transports.
Its LAB-only fairness SQL proposal is not a production migration or activation.
The `client-source` job explicitly runs the named C attachment-question tests
and C/E V2 browser flows; those retain synthetic Auth/DB/model boundaries.
See the dated register and `BENI_S10_LOCAL_TEST.md` for exact candidates,
commands, retained RED results and independent human/production gates.
