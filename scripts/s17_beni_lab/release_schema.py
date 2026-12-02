"""Exact, opt-in S17 release SQL. Building never connects or applies DDL.

The lab and a separately authorized operator consume the same UTF-8 bytes.
Historical N07 approval SQL is deliberately not a package dependency.
"""
from pathlib import Path
import hashlib
import json
import re

ROOT = Path(__file__).resolve().parents[2]
FILES = (
    'migrations/151_beni_operational_projection.sql',
    'migrations/152_n06_pending_publication.sql',
)

# No replacing an unknown existing object. One transaction also protects
# against a failed source preflight after151. No migration-history guessing.
STORE_PREFLIGHT = """DO $s17_store_preflight$
DECLARE name text;
BEGIN
 IF current_user <> 'postgres' THEN
  RAISE EXCEPTION 'S17_PREFLIGHT: reviewed postgres migration operator required';
 END IF;
 FOREACH name IN ARRAY ARRAY['anon','authenticated','service_role'] LOOP
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=name) THEN
   RAISE EXCEPTION 'S17_PREFLIGHT: required role missing: %',name;
  END IF;
 END LOOP;
 IF to_regclass('public.beni_projection') IS NOT NULL
    OR to_regclass('public.beni_projection_user_items') IS NOT NULL
    OR to_regclass('public.beni_projection_item_business_key') IS NOT NULL THEN
  RAISE EXCEPTION 'S17_PREFLIGHT: Beni store is not the reviewed absent state';
 END IF;
 FOREACH name IN ARRAY ARRAY['auth.users','public.predmeti','public.staging_memory'] LOOP
  IF NOT EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid=to_regclass(name)
                 AND attname='id' AND atttypid='uuid'::regtype AND NOT attisdropped) THEN
   RAISE EXCEPTION 'S17_PREFLIGHT: required UUID source key missing: %',name;
  END IF;
 END LOOP;
 -- Existing production M05 covered n06_* only. Refuse unknown interactions,
 -- rather than replacing them. The one allowed baseline trigger/function
 -- is the exact timestamp-only implementation from supabase_setup.sql.
 IF EXISTS (
  SELECT 1 FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
   JOIN pg_namespace n ON n.oid=c.relnamespace
   JOIN pg_proc p ON p.oid=t.tgfoid JOIN pg_namespace pn ON pn.oid=p.pronamespace
   WHERE n.nspname='public' AND c.relname IN
    ('predmeti','predmet_dokumenti','intake_jobs','intake_documents',
     'intake_job_segments','extracted_entities','staging_memory') AND NOT t.tgisinternal
    AND NOT (c.relname='predmeti' AND t.tgname='update_predmeti_updated_at'
      AND t.tgtype=19 AND t.tgenabled='O' AND t.tgnargs=0
      AND t.tgqual IS NULL AND cardinality(t.tgattr::smallint[])=0
      AND pn.nspname='public' AND p.proname='update_updated_at_column'
      AND p.pronargs=0 AND p.prorettype='trigger'::regtype AND NOT p.prosecdef
      AND p.proconfig IS NULL
      AND p.proowner='postgres'::regrole
      AND (SELECT lanname FROM pg_language WHERE oid=p.prolang)='plpgsql'
      AND lower(regexp_replace(p.prosrc,'[[:space:]]','','g'))='beginnew.updated_at=now();returnnew;end;'
      AND has_function_privilege('service_role',p.oid,'EXECUTE'))
 ) THEN
  RAISE EXCEPTION 'S17_PREFLIGHT: unreviewed existing source/staging trigger or function definition; no DDL applied';
 END IF;
END
$s17_store_preflight$;
"""

POSTCONDITIONS = """DO $s17_postconditions$
DECLARE service_oid oid := (SELECT oid FROM pg_roles WHERE rolname='service_role');
BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_class WHERE oid='public.beni_projection'::regclass
                AND relrowsecurity AND relowner='postgres'::regrole) THEN
  RAISE EXCEPTION 'S17_POSTCONDITION: Beni owner/RLS mismatch';
 END IF;
 IF EXISTS (SELECT 1 FROM pg_class c,
             LATERAL aclexplode(COALESCE(c.relacl,acldefault('r',c.relowner))) a
             WHERE c.oid='public.beni_projection'::regclass
               AND (a.grantee NOT IN (c.relowner,service_oid)
                    OR (a.grantee=service_oid AND
                        (a.privilege_type NOT IN ('SELECT','INSERT','UPDATE','DELETE') OR a.is_grantable)))) THEN
  RAISE EXCEPTION 'S17_POSTCONDITION: unexpected Beni default/table grants';
 END IF;
 IF EXISTS (SELECT 1 FROM pg_policy WHERE polrelid='public.beni_projection'::regclass) THEN
  RAISE EXCEPTION 'S17_POSTCONDITION: unexpected direct-user Beni policy';
 END IF;
 IF EXISTS (SELECT 1 FROM (VALUES ('SELECT'),('INSERT'),('UPDATE'),('DELETE')) required(privilege)
             WHERE NOT has_table_privilege('service_role','public.beni_projection',required.privilege)) THEN
  RAISE EXCEPTION 'S17_POSTCONDITION: app repository privileges unavailable';
 END IF;
 IF EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace,
             LATERAL aclexplode(COALESCE(p.proacl,acldefault('f',p.proowner))) a
             WHERE n.nspname='public' AND p.proname IN
              ('n06_increment_source_revision','n06_predmeti_source_revision_before_update',
               'n06_bump_relevant_source_rows','n06_publish_client_reply_if_current',
               'n06_guard_pending_workpack_row')
               AND (p.proowner<>'postgres'::regrole OR
                    a.grantee NOT IN (p.proowner,CASE WHEN p.proname='n06_publish_client_reply_if_current'
                                                     THEN service_oid ELSE p.proowner END) OR a.is_grantable)) THEN
  RAISE EXCEPTION 'S17_POSTCONDITION: unexpected source function owner/default grants';
 END IF;
 IF NOT EXISTS (
  SELECT 1 FROM pg_trigger t JOIN pg_proc p ON p.oid=t.tgfoid
   JOIN pg_namespace n ON n.oid=p.pronamespace
   WHERE t.tgrelid='public.staging_memory'::regclass
     AND t.tgname='n06_pending_workpack_row' AND NOT t.tgisinternal
     AND t.tgtype=23 AND t.tgenabled='O' AND t.tgnargs=0
     AND t.tgqual IS NULL AND cardinality(t.tgattr::smallint[])=0
     AND n.nspname='public' AND p.proname='n06_guard_pending_workpack_row'
     AND p.pronargs=0 AND p.prorettype='trigger'::regtype AND NOT p.prosecdef
     AND p.proowner='postgres'::regrole
     AND p.proconfig=ARRAY['search_path=pg_catalog, public']::text[]
     AND (SELECT lanname FROM pg_language WHERE oid=p.prolang)='plpgsql'
 ) THEN
  RAISE EXCEPTION 'S17_POSTCONDITION: workpack record invariant trigger mismatch';
 END IF;
 IF to_regprocedure('public.n06_approve_client_reply_if_current(uuid,uuid,bigint,integer,text,text,timestamptz)') IS NOT NULL THEN
  RAISE EXCEPTION 'S17_POSTCONDITION: unreviewed N07 approval installation';
 END IF;
END
$s17_postconditions$;
NOTIFY pgrst, 'reload schema';
"""


def file_bytes(path):
    data = (ROOT / path).read_bytes()
    if b'\r' in data or data.startswith(b'\xef\xbb\xbf') or not data.endswith(b'\n'):
        raise ValueError('Release SQL must be UTF-8 LF with final newline: ' + path)
    data.decode('utf-8')
    return data


def package_bytes():
    chunks = [b'-- S17 publication-only release; production application requires exact approval.\n',
              b"BEGIN;\nSET LOCAL lock_timeout = '5s';\nSET LOCAL statement_timeout = '60s';\n",
              STORE_PREFLIGHT.encode('utf-8')]
    for path in FILES:
        data = file_bytes(path)
        if re.search(rb'(?im)^\s*(BEGIN|COMMIT|ROLLBACK)\s*;', data):
            raise ValueError('Package owns transaction boundaries: ' + path)
        if re.search(rb'(?is)(CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION|GRANT\s+[^;]*|REVOKE\s+[^;]*)\s+[^;]*n06_approve_client_reply_if_current', data):
            raise ValueError('N07 approval DDL cannot enter S17 release')
        chunks += [('\n-- SOURCE: ' + path + '\n').encode('utf-8'), data]
    chunks += [POSTCONDITIONS.encode('utf-8'), b'COMMIT;\n']
    return b''.join(chunks)


def manifest():
    data = package_bytes()
    return {'class': 'S17_EXACT_PUBLICATION_ONLY_RELEASE_SQL',
            'files': [{'path': path, 'bytes': len(file_bytes(path)),
                       'sha256': hashlib.sha256(file_bytes(path)).hexdigest()} for path in FILES],
            'package_sha256': hashlib.sha256(data).hexdigest(), 'package_bytes': len(data),
            'transaction': 'single BEGIN/COMMIT; any failed preflight/postcondition rolls back all DDL',
            'lock_timeout': '5s', 'statement_timeout': '60s',
            'application': 'not applied by builder, startup, generic db push or metadata authorization',
            'approval_rpc': 'EXCLUDED', 'production_status': 'NOT_APPLIED'}


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.write_bytes(package_bytes())
    print(json.dumps(manifest(), indent=2))
