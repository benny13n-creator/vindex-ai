"""Keep previous lawyer text in the existing per-draft metadata/CAS write."""
import copy

def history(detail,text,rev,sha256):
    saved=copy.deepcopy(detail.get('revision_history') or [])
    if not any(x.get('rev')==rev for x in saved):
        saved.append({'rev':rev,'sha256':sha256,'tekst':text})
    return saved
