"""Ordered authoritative repo SQL, never copied toy RLS/auth definitions."""
from pathlib import Path
import hashlib
import os
import re

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ['supabase_setup.sql']
LEGACY_PREFIXES = ['018_', '042_', '054_', '060_', '061_', '062_', '063_', '064_', '065_', '069_', '070_', '071_', '073_', '074_',
            '091_', '092_', '093_', '094_', '095_', '103_',
            '105_', '106_', '107_', '108_', '110_', '114_', '128_', '147_']
BENI_PREFIXES = ['014_', '015_', '016_', '018_', '042_', '045_', '054_', '060_', '061_', '062_', '063_', '064_', '065_', '069_', '070_', '071_', '073_', '074_',
            '088_', '090_', '091_', '092_', '093_', '094_', '095_', '103_',
            '105_', '106_', '107_', '108_', '110_', '114_', '128_', '141_', '147_', '151_']
PREFIXES = BENI_PREFIXES if os.environ.get('R13_LAB_SUITE') == 'beni' else LEGACY_PREFIXES
PROPOSAL = 'docs/implementation/n07/proposed_n07_atomic_source_decisions.sql'
PROJECTION_LABEL = 'LAB_DEPENDENCY_PROJECTION: predmeti.case_dna; production parity UNKNOWN'
# Exact dependency projection from d5055801:scripts/n07_lab/bootstrap.py, 03.2
# historical catalog evidence. This is not a new production migration.
PROJECTION_SQL = "ALTER TABLE public.predmeti ADD COLUMN case_dna jsonb DEFAULT '{}'::jsonb;"


def sources():
    result = [ROOT / p for p in SOURCES]
    for prefix in PREFIXES:
        matches = list((ROOT / 'migrations').glob(prefix + '*.sql'))
        assert len(matches) == 1, ('Authoritative source missing/ambiguous', prefix)
        result += matches
    return result + ([ROOT / PROPOSAL] if os.environ.get('R13_LAB_SUITE') == 'beni' else [])


def statement_text(path):
    text = path.read_text(encoding='utf-8-sig')
    if path.name.startswith('014_'):
        # Full V2 case GET selects these existing client-link columns even
        # with no linked rows. Reuse Fix 2 only; Fix 1 changes an RLS policy.
        start = text.index('ALTER TABLE public.predmet_klijenti', text.index('-- Fix 2:'))
        selected = text[start:]
        assert selected.count('ALTER TABLE') == 1 and selected.rstrip().endswith('now();')
        return selected
    if path.name.startswith('090_'):
        # Native intake finalize emits correlation_id on durable events.
        # Execute its existing exact events declarations, without pulling
        # unrelated audit/forensics prerequisites into this bounded lab.
        patterns = [r'ALTER TABLE public\.events\s+ADD COLUMN IF NOT EXISTS correlation_id TEXT;',
                    r'CREATE INDEX IF NOT EXISTS idx_events_correlation_id\s+ON public\.events \(correlation_id\);',
                    r"COMMENT ON COLUMN public\.events\.correlation_id IS\s+(?:'[^']*'\s*)+;"]
        matches = [re.findall(pattern, text) for pattern in patterns]
        assert all(len(found) == 1 for found in matches), 'Existing090 events declaration missing/ambiguous'
        return '\n'.join(found[0] for found in matches)
    if path.name.startswith('045_'):
        # Beni uses kancelarije.settings. Do not bring unrelated monitoring,
        # task or profitability tables/views into this dependency bootstrap.
        start = text.index('ALTER TABLE kancelarije')
        end = text.index('-- ─── 2. AI Corrections', start)
        return text[start:end]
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
             'selection': ('verbatim section 3 worker RPC only' if p.name.startswith('147_') else
                           'verbatim Fix 2 client-link columns only' if p.name.startswith('014_') else
                           'verbatim section 1 office settings/metadata only' if p.name.startswith('045_') else
                           'verbatim events correlation ALTER/index/comment declarations only' if p.name.startswith('090_') else 'complete file')}
            for p in sources()]


def statements():
    for path in sources():
        if path.relative_to(ROOT).as_posix() == PROPOSAL:
            yield PROJECTION_LABEL, PROJECTION_SQL
        yield path.relative_to(ROOT).as_posix(), statement_text(path)


def projection_manifest():
    return {'class': 'LAB_DEPENDENCY_PROJECTION', 'label': PROJECTION_LABEL,
            'sha256': hashlib.sha256(PROJECTION_SQL.encode()).hexdigest(),
            'source': 'd505580133d78a484e0c1d691526a2d5b6af14ec:scripts/n07_lab/bootstrap.py',
            'production_parity': 'UNKNOWN', 'sql': PROJECTION_SQL}
