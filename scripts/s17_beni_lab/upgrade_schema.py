"""CI-only negative upgrade probes on the existing owned disposable database.

No connection, process, schema bootstrap or SQL execution occurs on import.
The host runner verifies ownership before every supplied native psql call.
Release bytes are passed unchanged to every attempted application.
"""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import os
import re


@dataclass(frozen=True)
class SQLResult:
    returncode: int
    stdout: str
    stderr: str


@dataclass(frozen=True)
class LabContext:
    project: str
    ownership_verified: bool
    internal_network: bool
    applications_started: bool = False
    database_service: str = 'db'
    database_name: str = 'postgres'


FUNCTIONS = (
    'n06_increment_source_revision', 'n06_predmeti_source_revision_before_update',
    'n06_bump_relevant_source_rows', 'n06_publish_client_reply_if_current',
    'n06_guard_pending_workpack_row',
    'n06_approve_client_reply_if_current',
)
TRIGGERS = (
    'n06_predmeti_source_revision_before_update', 'n06_predmet_dokumenti_revision',
    'n06_extracted_entities_revision', 'n06_intake_jobs_revision',
    'n06_intake_documents_revision', 'n06_intake_job_segments_revision',
    'n06_pending_workpack_row',
)
REFERENCE_HOLD = 's17_r6_tekst_sadrzaj_hold'
SENTINEL_ID = '00000000-0000-4000-8000-000000000601'
ROOT = Path(__file__).resolve().parents[2]


def _source(path):
    raw = (ROOT / path).read_bytes()
    text = raw.decode('utf-8-sig').replace('\r\n', '\n')
    if '\r' in text:
        raise RuntimeError('R6 baseline source has unknown line endings: ' + path)
    return raw, text


def _one(pattern, text):
    found = re.findall(pattern, text, re.S)
    if len(found) != 1 or not isinstance(found[0], str):
        raise RuntimeError('R6 baseline source selection is missing or ambiguous')
    return found[0]


def baseline_fragments():
    """Read exact existing source fragments; never apply them or alter release bytes.

    These are declared disposable-lab baseline dependencies. Observation shape
    is known from M02 and133 is recorded by M07, but effective production RPC
    bodies were not read. None is a new production migration decision.
    """
    specs = (
        ('observation_column', 'migrations/124_v2_observation_version.sql',
         r'ALTER TABLE public\.predmeti\s+ADD COLUMN IF NOT EXISTS observation_version INTEGER NOT NULL DEFAULT 0;',
         'a8de8a74bfd6563c0a9b992d0dcfe02afaa606f01e6d1d988dacb15d9cc91de6',
         ['public.predmeti']),
        ('claim_location_column', 'migrations/117_predmet_dokazi_nacin_pronalaska.sql',
         r'ALTER TABLE public\.predmet_dokazi\s+ADD COLUMN IF NOT EXISTS nacin_pronalaska TEXT;',
         'dd5e7bf77a4919344eada1b8643c5ff717a7587b42c1034c1fe6e2a16d8282ef',
         ['public.predmet_dokazi from existing016']),
        ('claim_author_column', 'migrations/135_predmet_dokazi_izvor_tvrdnje.sql',
         r'ALTER TABLE predmet_dokazi\s+ADD COLUMN IF NOT EXISTS izvor_tvrdnje TEXT;',
         '3a045a655743005e4e645c05b3295c69aee39dbed2957e94124df955fdf10704',
         ['public.predmet_dokazi from existing016']),
    )
    fragments = []
    for label, path, pattern, expected, prerequisites in specs:
        raw, text = _source(path)
        selected = _one(pattern, text)
        if hashlib.sha256(selected.encode()).hexdigest() != expected:
            raise RuntimeError('R6 reviewed baseline fragment changed: ' + label)
        fragments.append(_fragment(label, path, raw, selected, prerequisites))
    path = 'migrations/133_fix_source_invalidation_rpc_uuid_contract.sql'
    raw, text = _source(path)
    selected = '\n'.join((
        _one(r'CREATE OR REPLACE FUNCTION public\.invalidate_dokument_relational_and_emit_event\(.*?\$\$;', text),
        _one(r'REVOKE EXECUTE ON FUNCTION public\.invalidate_dokument_relational_and_emit_event\(UUID, UUID, UUID, UUID, TEXT\)\s+FROM PUBLIC, anon, authenticated;', text),
        _one(r'GRANT EXECUTE ON FUNCTION public\.invalidate_dokument_relational_and_emit_event\(UUID, UUID, UUID, UUID, TEXT\)\s+TO service_role;', text),
    ))
    if hashlib.sha256(selected.encode()).hexdigest() != 'f3d5181e573bf2e7ef8db81e953823ad2421f6257b12641b33ac30105c6bf9e2':
        raise RuntimeError('R6 reviewed133 document-only fragment changed')
    fragments.append(_fragment('document_invalidation_rpc', path, raw, selected,
        ['public.predmet_dokumenti(id,predmet_id,user_id) UUID',
         'public.events(id,event_type,user_id,predmet_id,payload,correlation_id)', 'service_role']))
    fragments.append(generic_approval_baseline_fragment())
    return fragments


def _fragment(label, path, raw, selected, prerequisites):
    selections = {
        'observation_column': '124 observation_version column ALTER only; no V2 RPC',
        'claim_location_column': '117 nullable nacin_pronalaska column ALTER only',
        'claim_author_column': '135 nullable izvor_tvrdnje column ALTER only',
        'document_invalidation_rpc': '133 UUID document function and its exact ACL only; no other RPC or overload drop',
        'generic_approval_finish_only': '140 two nullable promotion columns, finalizer function and its ACL only; no retry RPC or index',
    }
    return {'class': 'LAB_BASELINE_EXISTING_SOURCE_NOT_RELEASE_DDL',
        'label': 'LAB_BASELINE_R6_' + label.upper(), 'path': path,
        'sha256': hashlib.sha256(raw).hexdigest(),
        'executed_sha256': hashlib.sha256(selected.encode()).hexdigest(),
        'bytes': len(selected.encode()), 'selection': selections[label],
        'prerequisites': prerequisites, 'sql': selected,
        'production_parity': 'Source baseline only; not an effective production definition claim'}


def generic_approval_baseline_fragment():
    """Declared existing140 finish-only prerequisite for the old-app positive.

    Old generic approval needs these nullable columns and its existing finalizer
    even below the indexing threshold. Retry RPC/index and new N07 approval are
    excluded. This is baseline source, never part of151+152 release SQL.
    """
    path = 'migrations/140_ns4_oporavak_promocije_nacrta.sql'
    raw, text = _source(path)
    selected = '\n'.join((
        _one(r'ALTER TABLE public\.staging_memory\s+ADD COLUMN IF NOT EXISTS promocija_token\s+uuid,\s+ADD COLUMN IF NOT EXISTS promocija_preuzeta_at\s+timestamptz;', text),
        _one(r'CREATE OR REPLACE FUNCTION public\.zavrsi_promociju_nacrta\(.*?\$\$;', text),
        _one(r'REVOKE ALL ON FUNCTION public\.zavrsi_promociju_nacrta\(uuid, uuid, boolean\) FROM PUBLIC, anon, authenticated;', text),
        _one(r'GRANT EXECUTE ON FUNCTION public\.zavrsi_promociju_nacrta\(uuid, uuid, boolean\) TO service_role;', text),
    ))
    if hashlib.sha256(selected.encode()).hexdigest() != '911357eb6a5f14ea00d79a940aaedd5020b1088b3b9fa9a22eb895e42471c619':
        raise RuntimeError('R6 reviewed140 finish-only fragment changed')
    return _fragment('generic_approval_finish_only', path, raw, selected,
        ['public.staging_memory existing pending/approval/indexing fields', 'service_role'])


def baseline_manifest():
    return [{k: v for k, v in item.items() if k != 'sql'} for item in baseline_fragments()]


def _literal(value):
    return "'" + value.replace("'", "''") + "'"


def _guard(context, release_bytes, expected_sha256):
    if not isinstance(context, LabContext) or context.ownership_verified is not True:
        raise RuntimeError('R6 requires the owned laboratory context')
    if (os.getenv('GITHUB_ACTIONS') != 'true'
            or os.getenv('GITHUB_REPOSITORY') != 'benny13n-creator/vindex-ai'
            or os.getenv('R13_LAB_SUITE') != 'beni'):
        raise RuntimeError('R6 is restricted to the existing GitHub Beni lab')
    run, attempt = os.getenv('GITHUB_RUN_ID', ''), os.getenv('GITHUB_RUN_ATTEMPT', '')
    if not run.isdigit() or not attempt.isdigit() or not re.fullmatch(
            'r134-' + run + '-' + attempt + r'-lab-c[12]', context.project):
        raise RuntimeError('R6 project does not match this owned run')
    if (context.internal_network is not True or context.applications_started is not False
            or context.database_service != 'db' or context.database_name != 'postgres'):
        raise RuntimeError('R6 requires the owned internal db before application startup')
    if os.getenv('SUPABASE_URL', '') not in ('', 'http://api-gw:8000'):
        raise RuntimeError('R6 refuses a host configured with another Supabase target')
    if (not isinstance(release_bytes, bytes) or not isinstance(expected_sha256, str)
            or not re.fullmatch(r'[0-9a-f]{64}', expected_sha256)):
        raise RuntimeError('R6 requires exact release bytes and their reviewed SHA-256')
    from scripts.s17_beni_lab.release_schema import package_bytes
    if (release_bytes != package_bytes()
            or hashlib.sha256(release_bytes).hexdigest() != expected_sha256):
        raise RuntimeError('R6 release bytes changed from the reviewed bundle')


def _run(execute_sql, context, statement):
    # The runner's execute_sql must call its real project/network verifier on
    # every invocation. No connection/DSN may be supplied to this helper.
    if context.ownership_verified is not True or context.internal_network is not True:
        raise RuntimeError('R6 owned target verification is missing')
    result = execute_sql(statement)
    if not isinstance(result, SQLResult):
        raise TypeError('R6 executor must return SQLResult, including expected SQL failures')
    if type(result.returncode) is not int or not isinstance(result.stdout, str) or not isinstance(result.stderr, str):
        raise TypeError('R6 SQLResult is incomplete')
    return result


def _checked(execute_sql, context, statement):
    result = _run(execute_sql, context, statement)
    if result.returncode:
        raise RuntimeError('R6 own fixture/catalog operation failed: ' + result.stderr[-1200:])
    return result.stdout


def _probe(execute_sql, context, expression, label):
    output = _checked(execute_sql, context,
        "SELECT json_build_object('probe', " + _literal(label) + ", 'data', " + expression + ")::text;")
    values = []
    for line in output.splitlines():
        try:
            value = json.loads(line.strip())
        except (ValueError, TypeError):
            continue
        if isinstance(value, dict) and value.get('probe') == label:
            values.append(value['data'])
    if len(values) != 1:
        raise RuntimeError('R6 native catalog result is not uniquely acknowledged')
    return values[0]


def _catalog(execute_sql, context):
    functions = ','.join(_literal(x) for x in FUNCTIONS)
    triggers = ','.join(_literal(x) for x in TRIGGERS)
    expression = """json_build_object(
      'database',current_database(),'operator',current_user,
      'relations',(SELECT COALESCE(json_agg(json_build_object(
        'name',c.relname,'oid',c.oid,'kind',c.relkind,'owner',c.relowner::regrole::text,
        'rls',c.relrowsecurity,'acl',c.relacl::text) ORDER BY c.relname),'[]'::json)
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public'
        AND c.relname IN ('predmeti','predmet_dokumenti','staging_memory','intake_jobs',
          'intake_documents','intake_job_segments','extracted_entities',
          'beni_projection','beni_projection_user_items','beni_projection_item_business_key')),
      'fixture_columns',(SELECT COALESCE(json_agg(json_build_object(
        'table',c.relname,'column',a.attname,'number',a.attnum,'type',a.atttypid::regtype::text,
        'not_null',a.attnotnull,'comment',col_description(c.oid,a.attnum)) ORDER BY c.relname,a.attnum),'[]'::json)
        FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public'
        AND a.attnum>0 AND NOT a.attisdropped AND (
          c.relname='beni_projection' OR
          (c.relname='predmeti' AND a.attname='n06_source_revision') OR
          (c.relname='predmet_dokumenti' AND a.attname IN ('tekst_sadrzaj','s17_r6_tekst_sadrzaj_hold')))),
      'constraints',(SELECT COALESCE(json_agg(json_build_object(
        'name',c.conname,'relation',c.conrelid::regclass::text,'definition',pg_get_constraintdef(c.oid))
        ORDER BY c.conname),'[]'::json) FROM pg_constraint c
        WHERE c.conrelid=to_regclass('public.beni_projection') OR
          (c.conrelid='public.predmeti'::regclass AND c.conname='predmeti_n06_source_revision_nonnegative')),
      'functions',(SELECT COALESCE(json_agg(json_build_object(
        'name',p.proname,'oid',p.oid,'signature',p.oid::regprocedure::text,
        'owner',p.proowner::regrole::text,'acl',p.proacl::text,'definition',pg_get_functiondef(p.oid))
        ORDER BY p.proname,p.oid),'[]'::json) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE n.nspname='public' AND p.proname IN (""" + functions + """)),
      'new_triggers',(SELECT COALESCE(json_agg(json_build_object(
        'name',t.tgname,'relation',t.tgrelid::regclass::text,'definition',pg_get_triggerdef(t.oid),'enabled',t.tgenabled)
        ORDER BY t.tgname),'[]'::json) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND NOT t.tgisinternal
        AND t.tgname IN (""" + triggers + ")) )"
    value = _probe(execute_sql, context, expression, 's17_r6_catalog')
    if value.get('database') != 'postgres' or value.get('operator') != 'postgres':
        raise RuntimeError('R6 native operator/database identity mismatch')
    return value


def _absent_release(catalog):
    return (not any(x['name'].startswith('beni_projection') for x in catalog['relations'])
            and not any(x['column'] == 'n06_source_revision' for x in catalog['fixture_columns'])
            and not catalog['functions'] and not catalog['new_triggers'] and not catalog['constraints'])


def run_negative_preflights(execute_sql, context, release_bytes, expected_sha256):
    """Run once before phase A; return native proof or raise before A may start.

    Every fixture is committed before attempting the unchanged release bundle.
    Only a failed intended preflight followed by identical native readback is
    accepted. Cleanup addresses only the exact fixture created in that case.
    """
    _guard(context, release_bytes, expected_sha256)
    baseline = _catalog(execute_sql, context)
    if not _absent_release(baseline):
        raise RuntimeError('R6 requires the reviewed pre-release absent-object baseline')
    reference = [x for x in baseline['fixture_columns'] if x['column'] == 'tekst_sadrzaj']
    if len(reference) != 1 or reference[0]['type'] != 'text':
        raise RuntimeError('R6 required reference column is not the owned text baseline')
    marker = 'S17_R6_' + context.project
    cases = (
        ('missing_source_column',
         'ALTER TABLE public.predmet_dokumenti RENAME COLUMN tekst_sadrzaj TO ' + REFERENCE_HOLD + ';',
         'ALTER TABLE public.predmet_dokumenti RENAME COLUMN ' + REFERENCE_HOLD + ' TO tekst_sadrzaj;',
         '152 prerequisite column missing or wrong type'),
        ('wrong_beni_store',
         'CREATE TABLE public.beni_projection (id uuid PRIMARY KEY, sentinel text NOT NULL);\n'
         'ALTER TABLE public.beni_projection ENABLE ROW LEVEL SECURITY;\n'
         'INSERT INTO public.beni_projection VALUES (' + _literal(SENTINEL_ID) + '::uuid,' + _literal(marker) + ');',
         'DROP TABLE public.beni_projection;',
         'S17_PREFLIGHT: Beni store is not the reviewed absent state'),
        ('wrong_source_revision_column',
         'ALTER TABLE public.predmeti ADD COLUMN n06_source_revision text;\n'
         'COMMENT ON COLUMN public.predmeti.n06_source_revision IS ' + _literal(marker) + ';',
         'ALTER TABLE public.predmeti DROP COLUMN n06_source_revision;',
         '152 requires n06_source_revision to be absent'),
        ('wrong_publication_function',
         'CREATE FUNCTION public.n06_publish_client_reply_if_current(uuid,uuid,bigint,jsonb) '
         'RETURNS text LANGUAGE sql IMMUTABLE AS $s17_r6_fixture$ SELECT '
         + _literal(marker) + '::text $s17_r6_fixture$;',
         'DROP FUNCTION public.n06_publish_client_reply_if_current(uuid,uuid,bigint,jsonb);',
         '152 requires new function names to be absent'),
    )
    proof = []
    for name, create_fixture, remove_fixture, expected_error in cases:
        _guard(context, release_bytes, expected_sha256)
        before_fixture = _catalog(execute_sql, context)
        if before_fixture != baseline:
            raise RuntimeError('R6 baseline changed before fixture: ' + name)
        _checked(execute_sql, context, 'BEGIN;\n' + create_fixture + '\nCOMMIT;')
        committed = _catalog(execute_sql, context)
        sentinel_before = None
        if name == 'wrong_beni_store':
            sentinel_before = _probe(execute_sql, context,
                "(SELECT json_agg(json_build_object('id',id,'sentinel',sentinel) ORDER BY id) FROM public.beni_projection)",
                's17_r6_sentinel')
            if sentinel_before != [{'id': SENTINEL_ID, 'sentinel': marker}]:
                raise RuntimeError('R6 own precommitted sentinel was not acknowledged')
        attempt = _run(execute_sql, context, release_bytes.decode('utf-8'))
        after = _catalog(execute_sql, context)
        sentinel_after = sentinel_before
        if name == 'wrong_beni_store':
            sentinel_after = _probe(execute_sql, context,
                "(SELECT json_agg(json_build_object('id',id,'sentinel',sentinel) ORDER BY id) FROM public.beni_projection)",
                's17_r6_sentinel')
        unchanged = committed == after and sentinel_before == sentinel_after
        # A changed or unexpectedly successful fixture is never force-cleaned.
        # The runner still owns full disposable-project cleanup on failure.
        if attempt.returncode == 0 or not unchanged:
            raise RuntimeError('R6 bundle did not preserve the precommitted fixture: ' + name)
        _checked(execute_sql, context, 'BEGIN;\n' + remove_fixture + '\nCOMMIT;')
        restored = _catalog(execute_sql, context)
        if restored != baseline or not _absent_release(restored):
            raise RuntimeError('R6 own fixture cleanup did not restore baseline: ' + name)
        if expected_error not in attempt.stderr:
            raise RuntimeError('R6 rejected for an unintended reason: ' + name + ': ' + attempt.stderr[-1200:])
        proof.append({'case': name, 'intended_preflight_rejected': True,
            'release_sha256': expected_sha256, 'release_bytes_unchanged': True,
            'precommitted_fixture_preserved': True, 'sentinel_row_preserved': name == 'wrong_beni_store',
            'no_release_partial_objects': True, 'fixture_cleanup_restored_baseline': True,
            'catalog_before_attempt': committed, 'catalog_after_rejection': after,
            'expected_error_marker': expected_error, 'native_exit': attempt.returncode})
    return {'class': 'REAL_OWNED_LAB_NEGATIVE_UPGRADE_PREFLIGHTS',
        'project': context.project, 'release_sha256': expected_sha256,
        'cases': proof, 'all_fixture_cleanup_verified': True,
        'baseline_before': baseline, 'baseline_after': _catalog(execute_sql, context),
        'production_scope': 'NONE; no production connection or DDL authorization'}
