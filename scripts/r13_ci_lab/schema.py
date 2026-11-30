"""Ordered authoritative repo SQL, never copied toy RLS/auth definitions."""
from pathlib import Path
import hashlib

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ['supabase_setup.sql']
PREFIXES = ['018_', '042_', '054_', '060_', '061_', '062_', '063_', '064_', '065_', '069_', '070_', '071_', '073_', '074_',
            '091_', '092_', '093_', '094_', '095_', '103_',
            '105_', '106_', '107_', '108_', '110_', '114_', '128_', '147_']


def sources():
    result = [ROOT / p for p in SOURCES]
    for prefix in PREFIXES:
        matches = list((ROOT / 'migrations').glob(prefix + '*.sql'))
        assert len(matches) == 1, ('Authoritative source missing/ambiguous', prefix)
        result += matches
    return result


def statement_text(path):
    text = path.read_text(encoding='utf-8-sig')
    if path.name.startswith('147_'):
        # Exact existing worker-RPC section, no replacement grants/functions.
        # Other sections require unrelated views and V2 schema outside this lab.
        start = text.index('-- ── 3. Interni worker RPC-ji')
        end = text.index('-- ── 4. V2 provera kontradikcije', start)
        return text[start:end]
    return text


def manifest():
    return [{'path': p.relative_to(ROOT).as_posix(),
             'sha256': hashlib.sha256(p.read_bytes()).hexdigest(),
             'executed_sha256': hashlib.sha256(statement_text(p).encode()).hexdigest(),
             'selection': 'verbatim section 3 worker RPC only' if p.name.startswith('147_') else 'complete file'}
            for p in sources()]
