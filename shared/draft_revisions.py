"""Keep previous lawyer text in the existing per-draft metadata/CAS write."""
import copy
import json
import os
from uuid import UUID


def available(matter_id):
    """Explicit server-selected canary scope, in addition to current read rights.

    This capability grants no matter or draft permission. Missing/malformed
    scope never turns a global flag into an all-user activation.
    """
    if os.environ.get('VINDEX_BENI_DRAFT_REVISIONS_ENABLED') != '1':
        return False
    try:
        scope = json.loads(os.environ.get('VINDEX_BENI_DRAFT_REVISIONS_MATTERS', '[]'))
        if not isinstance(scope, list) or not 1 <= len(scope) <= 50:
            return False
        if any(not isinstance(value, str) or str(UUID(value)) != value for value in scope):
            return False
        return isinstance(matter_id, str) and matter_id in scope
    except (TypeError, ValueError):
        return False

def history(detail,text,rev,sha256):
    saved=copy.deepcopy(detail.get('revision_history') or [])
    if not any(x.get('rev')==rev for x in saved):
        saved.append({'rev':rev,'sha256':sha256,'tekst':text})
    return saved


def compare(revisions,base_rev,target_rev):
    """Compare exact stored text; reject ambiguous or corrupt history.

    No provider, persistence, approval, inferred revision or source mutation.
    Caller must independently verify current matter and draft read permission.
    """
    import difflib
    import hashlib
    if type(base_rev) is not int or type(target_rev) is not int or min(base_rev,target_rev)<1:
        raise ValueError('DRAFT_REVISION_UNCONFIRMED')
    if not isinstance(revisions,list) or len(revisions)>1000:
        raise ValueError('DRAFT_HISTORY_UNCONFIRMED')
    selected={}
    for row in revisions:
        if not isinstance(row,dict) or type(row.get('rev')) is not int:
            raise ValueError('DRAFT_HISTORY_UNCONFIRMED')
        if row['rev'] not in (base_rev,target_rev):continue
        text=row.get('tekst')
        if row['rev'] in selected or not isinstance(text,str) or len(text)>100000:
            raise ValueError('DRAFT_HISTORY_UNCONFIRMED')
        if hashlib.sha256(text.encode('utf-8')).hexdigest()!=row.get('sha256'):
            raise ValueError('DRAFT_HISTORY_UNCONFIRMED')
        selected[row['rev']]={k:row[k] for k in ('rev','sha256','tekst')}
    if base_rev not in selected or target_rev not in selected:
        raise ValueError('DRAFT_REVISION_UNAVAILABLE')
    a,b=selected[base_rev],selected[target_rev]
    difference=''.join(difflib.unified_diff(a['tekst'].splitlines(keepends=True),b['tekst'].splitlines(keepends=True),
        fromfile='rev-'+str(base_rev),tofile='rev-'+str(target_rev)))
    return {'base':a,'target':b,'diff':difference,'approved':False,'sent':False}
