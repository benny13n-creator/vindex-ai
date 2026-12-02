"""Source-function worker probe, not a replacement production worker.
Real Auth derives actor; real candidate RAG ACL queries real PostgREST/DB after
a deterministic barrier. No vector/model output is involved in this probe.
"""
from pathlib import Path
import json
import time
from shared.deps import _verify_token, _get_supa
from shared.rag_acl import dozvoljeni_predmeti

p = Path('/lab/control')
token = json.loads((p / 'acl-input.json').read_text())['token']
user = _verify_token(token)
assert user and user['sub']
(p / 'acl-entered').touch()
until = time.monotonic() + 30
while not (p / 'acl-release').exists():
    if time.monotonic() > until: raise TimeoutError('ACL barrier timeout')
    time.sleep(.05)
allowed = dozvoljeni_predmeti(_get_supa(), user['sub'])
(p / 'acl-output.json').write_text(json.dumps({'allowed': allowed, 'actor': user['sub'],
    'class': 'SOURCE_FUNCTION_REAL_AUTH_DB', 'production_privileged_parity': 'UNKNOWN'}))
