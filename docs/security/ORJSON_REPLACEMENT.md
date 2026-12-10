# JSON dependency replacement — 10 December 2026 (UTC)

The S11 PR #129 dependency audit resolved upstream `orjson 3.13.0` and
reported PYSEC-2026-4403, 4404, 4405 and 4406. These map to
CVE-2026-111182, CVE-2026-111186, CVE-2026-111189 and CVE-2026-120506.
There is no fixed upstream release in the reviewed disclosure. A downgrade
is not a remedy: the affected ranges include earlier releases required by
our existing SDK dependencies. This does not establish production exploitation.

Primary evidence:

- [CERT/CC VU#691395](https://kb.cert.org/vuls/id/691395)
- [OSV PYSEC-2026-4403](https://api.osv.dev/v1/vulns/PYSEC-2026-4403)
- [OSV PYSEC-2026-4404](https://api.osv.dev/v1/vulns/PYSEC-2026-4404)
- [OSV PYSEC-2026-4405](https://api.osv.dev/v1/vulns/PYSEC-2026-4405)
- [OSV PYSEC-2026-4406](https://api.osv.dev/v1/vulns/PYSEC-2026-4406)
- [Trail of Bits' meteorjson migration instructions](https://github.com/trailofbits/meteorjson#readme)

## Installation contract

Use a disposable build/test environment:

```sh
python scripts/install_dependencies.py -r requirements.txt -r requirements-dev.txt
python scripts/verify_json_backend.py
```

The installer uses pinned `uv 0.13.14` to omit the upstream native engine
from installation, including transitive SDK requirements. The sole installation
override is recorded in `requirements-excluded-native.txt`. It installs the
reviewed `meteorjson 3.13.0` and `meteorjson-orjson 0.1.0` compatibility extra.
The official startup adapter serves existing SDK imports, including Pinecone,
without editing third-party packages or forging upstream distribution metadata.

The installer removes an already-installed upstream distribution from the
disposable environment. A fresh Python process then requires its absence,
checks exact replacement versions and verifies both JSON function bindings
and a synthetic Unicode roundtrip. Any mismatch aborts installation. No
application request installs packages or changes the import mechanism.

This explicit resolver override means unmodified SDK metadata still declares
the removed distribution. A generic `pip check` can therefore report missing
`orjson`; do not describe that as a clean metadata check. Actual compatibility
must be proven with the installed backend, SDK binding tests, affected
regressions and the production-image CI. Do not reinstall upstream orjson
to silence that metadata diagnostic.

## Scanner contract

`dependency-scan` installs the same runtime into a fresh isolated venv and
runs `pip_audit --local --strict` over **all installed packages**. It does
not resolve the old native dependency again from the original SDK metadata.
The installation override file is never passed to the scanner. There are
no new ignored advisories or excluded installed packages. The two existing
reviewed exceptions and their expiry guard remain unchanged.

Adding meteorjson while retaining upstream orjson is not acceptable. A
successful scan alone does not prove the correct engine was imported, so
the fresh-process verifier and SDK binding tests are required as well.

## Bounds and follow-up

The fork maintains the orjson 3.13.0 API and is a temporary migration aid.
The publisher's stated maintenance window ends **31 May 2027**. Before then,
the owner must qualify a maintained long-term JSON path or a verified fixed
upstream release. No automatic fallback to the vulnerable engine is allowed.
This is a local serialization-library replacement, not a model/provider,
data-processor, database, billing or infrastructure migration.

Private execution records and the canonical sprint register distinguish
local qualification, remote CI, merge and deployment. None is implied by
this document. Real provider calls and client records are unnecessary for
this validation; controlled transports and synthetic payloads are used.
