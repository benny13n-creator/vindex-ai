"""Exact canonical schema for disposable #10 official-service cycles only.

The established B4 bootstrap stays intact. Complete audit090 is applied after
043/081; full045 restores the task/correction objects intentionally excluded by
the narrower B4 baseline. No SQL is a production/startup action.
"""
import hashlib
import os
from pathlib import Path
from scripts.output10_lab.source import ROOT

PREFIXES=('003_','005_','006_','008_','009_','013_','021_','026_','036_','037_','038_','040_',
 '043_','046_','047_','052_','053_','057_','058_','076_','081_','082_','086_',
 '090_','098_','099_','104_','119_','126_','127_','129_','136_','142_','151_','152_',
 '174_','175_','176_','177_','178_','179_')

def raw_file(prefix):
    paths=list((ROOT/'migrations').glob(prefix+'*.sql'))
    if len(paths)!=1:raise ValueError('OUTPUT10_CANONICAL_SCHEMA_AMBIGUOUS')
    path=paths[0];raw=path.read_bytes();text=raw.decode('utf-8-sig')
    return {'path':path.relative_to(ROOT).as_posix(),'bytes':len(raw),
      'sha256':hashlib.sha256(raw).hexdigest(),
      'executed_sha256':hashlib.sha256(text.encode()).hexdigest(),
      'selection':'complete canonical file; disposable LAB only'},text

def schema():
    from scripts.night01_b4.contract import schema as existing
    # Same explicit, process-local read-only safe-directory contract as source
    # fingerprints. Never alter a user's global/repository Git configuration.
    old={k:v for k,v in os.environ.items() if k.startswith('GIT_CONFIG_')}
    try:
        for key in old:os.environ.pop(key,None)
        os.environ.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,
          GIT_CONFIG_COUNT='1',GIT_CONFIG_KEY_0='safe.directory',GIT_CONFIG_VALUE_0=str(ROOT))
        base=list(existing())
    finally:
        for key in list(os.environ):
            if key.startswith('GIT_CONFIG_'):os.environ.pop(key,None)
        os.environ.update(old)
    seen=set()
    for meta,text in base:
        if Path(meta['path']).name.startswith('045_'):
            # Full045 depends on billing003, and its policies are not safe to
            # execute twice. Select the complete existing source here once.
            item,body=raw_file('003_');yield item,body;seen.add('003_')
            yield raw_file('045_');seen.add('045_')
        else:yield meta,text
    for prefix in PREFIXES:
        if prefix not in seen:yield raw_file(prefix)
