"""Exact local execution identity, including dirty and untracked test code."""
import hashlib
import os
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[2]

def fingerprint():
    def git(*args):
        # Some application/test imports leave an incomplete per-process Git
        # configuration. Isolate this read-only identity command, not the repo.
        env={k:v for k,v in os.environ.items() if not k.startswith('GIT_CONFIG_')}
        env.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull)
        return subprocess.check_output(['git','-c','safe.directory='+str(ROOT),*args],cwd=ROOT,env=env)
    untracked={}
    for raw in git('ls-files','--others','--exclude-standard','-z').split(b'\x00'):
        if not raw:continue
        relative=raw.decode('utf-8');path=ROOT/relative
        if path.is_symlink() or not path.is_file():raise ValueError('OUTPUT10_SOURCE_LINK_REFUSED')
        untracked[relative]=hashlib.sha256(path.read_bytes()).hexdigest()
    return {'head':git('rev-parse','HEAD').decode().strip(),
            'tree':git('rev-parse','HEAD^{tree}').decode().strip(),
            'tracked_patch_sha256':hashlib.sha256(git('diff','--binary','--no-ext-diff','HEAD')).hexdigest(),
            'untracked_sha256':untracked}
