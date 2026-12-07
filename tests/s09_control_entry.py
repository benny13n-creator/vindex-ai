"""Owned LAB manifest loader: avoids exec's 128KiB per-variable limit."""
import json
import os
from pathlib import Path

assert os.environ.get('R13_CI_LAB')=='1'
assert os.environ.get('SUPABASE_URL')=='http://api-gw:8000'
assert os.environ.get('VINDEX_BENI_OFFICE_KIND')=='control'
path=Path(os.environ['S09_LAB_SOURCE_MANIFEST'])
assert path.is_absolute() and path.parent.parent==Path('/tmp') and path.parent.name.startswith('s08-archive-')
assert not path.is_symlink() and path.stat().st_size<1000000
data=json.loads(path.read_text())
assert isinstance(data,dict)
os.environ['VINDEX_BENI_OFFICE_SYNTHETIC_SOURCES']=json.dumps(data)
clock=None
if os.environ.get('S09_LAB_RATE_CLOCK'):
    from tests.s09_rate_clock import install
    clock=install(os.environ['S09_LAB_RATE_CLOCK'])
from api import app
if clock is not None:
    import api
    api._time=clock
