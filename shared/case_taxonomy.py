"""Explicit matter data, never an authorization/delegation policy.

Legacy tip is preserved; no historical classification is inferred from it.
"""
from fastapi import HTTPException
import json
from pathlib import Path

_OPTIONS=json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
PROCEDURES={p['value']:(p['label'],{r['value']:r['label'] for r in p['roles']}) for p in _OPTIONS['procedures']}
FIELDS={'postupak':40,'oblast':100,'zahtev':160,'faza':100,'nasa_stranka_ime':300,'nasa_stranka_uloga':40}


def options():
    from shared.intake_provenance import enabled
    if not enabled():return {"version":1,"enabled":False,"procedures":[]}
    return json.loads(json.dumps(_OPTIONS))


def validate(body, existing=None):
    from shared.intake_provenance import enabled
    if any(k in body for k in FIELDS if k != "oblast") and not enabled():
        raise HTTPException(404,"Podaci postupka trenutno nisu dostupni.")
    changes={}
    for key,limit in FIELDS.items():
        if key not in body:continue
        value=body[key]
        if value is not None:
            if not isinstance(value,str) or len(value)>limit or any(ord(c)<32 for c in value) or '<' in value or '>' in value:
                raise HTTPException(422,'Podatak o postupku ili stranci nije ispravan.')
            value=value.strip() or None
        changes[key]=value
    if not changes:return {}
    state={**(existing or {}),**changes}
    proc=state.get('postupak');role=state.get('nasa_stranka_uloga');name=state.get('nasa_stranka_ime')
    if proc is not None and proc not in PROCEDURES:
        raise HTTPException(422,'Izaberite podržan postupak ili ostavite neodređeno.')
    if bool(name)!=bool(role) or (role and (proc not in PROCEDURES or role not in PROCEDURES[proc][1])):
        raise HTTPException(422,'Ime i uloga naše stranke moraju biti zajedno navedeni za izabrani postupak.')
    return changes
