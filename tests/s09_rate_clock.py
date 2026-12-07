"""LAB-only rate-window clock. Limits, Auth/JWT and database time stay intact."""
import os
from pathlib import Path
import time


class RateClock:
    def __init__(self,path):self.path=Path(path)
    def time(self):
        offset=float(self.path.read_text())
        if not 0<=offset<=604800:raise ValueError('S09_RATE_CLOCK_INVALID')
        return time.time()+offset
    def __getattr__(self,name):return getattr(time,name)


def install(path):
    assert os.environ.get('R13_CI_LAB')=='1' and os.environ.get('SUPABASE_URL')=='http://api-gw:8000'
    path=Path(path)
    assert path.is_absolute() and path.parent.parent==Path('/tmp') and path.parent.name.startswith('s08-archive-')
    assert not path.is_symlink() and path.stat().st_uid==os.getuid()
    import limits.storage.memory as memory
    clock=RateClock(path)
    memory.time=clock  # module-local alias, never mutate Python's global time module
    return clock
