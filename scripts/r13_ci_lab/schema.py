"""Ordered authoritative repo SQL, never copied toy RLS/auth definitions."""
from pathlib import Path
import hashlib

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ['supabase_setup.sql']
PREFIXES = ['018_', '042_', '054_', '060_', '061_', '062_', '063_', '064_', '065_', '069_', '070_', '071_', '073_', '074_',
            '091_', '092_', '093_', '094_', '095_', '103_',
            '105_', '106_', '107_', '108_', '110_', '114_', '128_']


def sources():
    result = [ROOT / p for p in SOURCES]
    for prefix in PREFIXES:
        matches = list((ROOT / 'migrations').glob(prefix + '*.sql'))
        assert len(matches) == 1, ('Authoritative source missing/ambiguous', prefix)
        result += matches
    return result


def manifest():
    return [{'path': p.relative_to(ROOT).as_posix(),
             'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for p in sources()]
