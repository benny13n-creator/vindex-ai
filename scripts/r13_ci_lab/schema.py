"""Ordered authoritative repo SQL, never copied toy RLS/auth definitions."""
from pathlib import Path
import hashlib
import os
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
# Host launcher is invoked by filename, without installing the application.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SOURCES = ['supabase_setup.sql']
LEGACY_PREFIXES = ['018_', '042_', '054_', '060_', '061_', '062_', '063_', '064_', '065_', '069_', '070_', '071_', '073_', '074_',
            '091_', '092_', '093_', '094_', '095_', '103_',
            '105_', '106_', '107_', '108_', '110_', '114_', '128_', '147_']
BENI_PREFIXES = ['014_', '015_', '016_', '018_', '042_', '045_', '054_', '060_', '061_', '062_', '063_', '064_', '065_', '069_', '070_', '071_', '073_', '074_',
            '088_', '090_', '091_', '092_', '093_', '094_', '095_', '103_',
            '105_', '106_', '107_', '108_', '110_', '114_', '128_', '134_', '141_', '147_']
PREFIXES = BENI_PREFIXES if os.environ.get('R13_LAB_SUITE') == 'beni' else LEGACY_PREFIXES
PROJECTION_LABEL = 'LAB_BASELINE_DEPENDENCY: predmeti.case_dna; present in approved M02 shape'
# Exact dependency projection from d5055801:scripts/n07_lab/bootstrap.py, 03.2
# historical catalog evidence. This is not a new production migration.
PROJECTION_SQL = "ALTER TABLE public.predmeti ADD COLUMN case_dna jsonb DEFAULT '{}'::jsonb;"
SPEECH_BUDGET_SOURCE = 'migrations/153_beni_speech_monthly_budget.sql'


def speech_budget_bytes():
    """Exact additive source, separate from the immutable151/152 package."""
    data = (ROOT / SPEECH_BUDGET_SOURCE).read_bytes()
    if data.startswith(b'\xef\xbb\xbf') or b'\r' in data or not data.endswith(b'\n'):
        raise ValueError('Speech budget source must be canonical UTF-8/LF bytes')
    data.decode('utf-8')
    return data


def speech_budget_manifest():
    data = speech_budget_bytes()
    return {'class': 'S17_ADDITIVE_SPEECH_BUDGET_SQL', 'path': SPEECH_BUDGET_SOURCE,
            'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data),
            'order': 'after exact151/152 package; explicit disposable LAB only',
            'selection': 'complete versioned file; no lab replacement function'}


def sources():
    result = [ROOT / p for p in SOURCES]
    for prefix in PREFIXES:
        matches = list((ROOT / 'migrations').glob(prefix + '*.sql'))
        assert len(matches) == 1, ('Authoritative source missing/ambiguous', prefix)
        result += matches
    return result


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
    baseline = [{'path': p.relative_to(ROOT).as_posix(),
             'sha256': hashlib.sha256(p.read_bytes()).hexdigest(),
             'executed_sha256': hashlib.sha256(statement_text(p).encode()).hexdigest(),
             'selection': ('verbatim section 3 worker RPC only' if p.name.startswith('147_') else
                           'verbatim Fix 2 client-link columns only' if p.name.startswith('014_') else
                           'verbatim section 1 office settings/metadata only' if p.name.startswith('045_') else
                           'verbatim events correlation ALTER/index/comment declarations only' if p.name.startswith('090_') else 'complete file')}
            for p in sources()]
    if os.environ.get('R13_LAB_SUITE') == 'beni':
        from scripts.s17_beni_lab.release_schema import manifest as release_manifest
        from scripts.s17_beni_lab.upgrade_schema import baseline_manifest
        baseline.extend(baseline_manifest())
        baseline.append(release_manifest())
        baseline.append(speech_budget_manifest())
    return baseline


def baseline_statements():
    for path in sources():
        yield path.relative_to(ROOT).as_posix(), statement_text(path)
    if os.environ.get('R13_LAB_SUITE') == 'beni':
        # Baseline column is already PRESENT in approved production M02. It
        # is not a release delta, and is separate from exact release bytes.
        yield PROJECTION_LABEL, PROJECTION_SQL
        from scripts.s17_beni_lab.upgrade_schema import baseline_fragments
        for item in baseline_fragments():
            yield item['label'], item['sql']


def statements():
    yield from baseline_statements()
    if os.environ.get('R13_LAB_SUITE') == 'beni':
        from scripts.s17_beni_lab.release_schema import package_bytes
        yield 'S17_EXACT_RELEASE_PACKAGE', package_bytes().decode('utf-8')
        yield SPEECH_BUDGET_SOURCE, speech_budget_bytes().decode('utf-8')


def projection_manifest():
    return {'class': 'LAB_BASELINE_DEPENDENCY', 'label': PROJECTION_LABEL,
            'sha256': hashlib.sha256(PROJECTION_SQL.encode()).hexdigest(),
            'source': 'd505580133d78a484e0c1d691526a2d5b6af14ec:scripts/n07_lab/bootstrap.py',
            'production_parity': 'COLUMN_PRESENT_M02; complete production parity not claimed', 'sql': PROJECTION_SQL}
