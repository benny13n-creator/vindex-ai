"""Owned PG17 qualification of SQL177 only; no Auth/provider/HTTP substitution claim.

python -m scripts.output10_lab.gmail_claim --output <owned outside-source directory>
Canonical schema + roles/RLS/index/function; transport and Auth infrastructure
are the existing explicitly named native-LAB doubles, not GoTrue/PostgREST.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import secrets
import threading
from uuid import uuid4
import psycopg
from psycopg import sql
from scripts.s13_finance_lab.owned import OwnedPostgres
from scripts.s13_finance_lab.runner import output_path
from scripts.s13_finance_lab.schema import apply,manifest
from scripts.test_db import pronadji_pg_bin
from scripts.output10_lab.source import ROOT,fingerprint

FILES=('migrations/043_security_bulletproof.sql','migrations/081_audit_immutable_prev_hash_unique.sql',
       'migrations/114_predmet_tombstone.sql','migrations/177_output10_gmail_draft_claim.sql',
       'migrations/178_output10_legacy_invoice_fields.sql')
E=json.loads((ROOT/'tests/fixtures/output10/expected.json').read_text())
OWNER=E['owner_x'];MATTER=E['matter_a'];RID=MATTER+'/00000000-0010-4000-8000-000000009702'

def run(output):
    if (ROOT/'.env').exists():raise ValueError('OUTPUT10_ENV_FILE_REFUSED')
    folder=output_path(output)/uuid4().hex;folder.mkdir(parents=True)
    runtime=folder/'runtime';runtime.mkdir()
    cluster=OwnedPostgres(runtime,pronadji_pg_bin(),folder.name)
    source=fingerprint()
    result={'status':'FAIL','source':source,'boundary':'REAL_PG17_ROLES_RLS_INDEX; NOT_GOTRUE_POSTGREST_GMAIL',
        'schema':manifest()+[{'path':p,'bytes':len(raw:=(ROOT/p).read_bytes()),'sha256':hashlib.sha256(raw).hexdigest()} for p in FILES],
        'checks':{},'provider_calls':0}
    checks=result['checks']
    def ready(conn,actor=OWNER,mid=MATTER):
        with conn.transaction():
            conn.execute('SET LOCAL ROLE service_role')
            return conn.execute('SELECT matter_gmail_draft_ready(%s,%s)',(actor,mid)).fetchone()[0]
    def count(conn):
        return conn.execute("SELECT count(*) FROM audit_immutable WHERE resource_type='matter_gmail_draft'").fetchone()[0]
    def insert(conn,action='matter_gmail_draft_attempt',resource='matter_gmail_draft',rid=RID):
        with conn.transaction():
            conn.execute('SET LOCAL ROLE service_role')
            conn.execute('INSERT INTO audit_immutable(user_id,action,resource_type,resource_id,prev_hash,entry_hash) VALUES(%s,%s,%s,%s,%s,%s)',
                (OWNER,action,resource,rid,hashlib.sha256(uuid4().bytes).hexdigest(),hashlib.sha256(uuid4().bytes).hexdigest()))
    try:
        cluster.start()
        with psycopg.connect(**cluster.db,autocommit=True) as conn:
            result['postgres']=conn.execute('SHOW server_version').fetchone()[0]
            assert result['postgres'].startswith('17.')
            apply(conn,secrets.token_urlsafe(32))
            for name in FILES[:-2]:conn.execute((ROOT/name).read_text(encoding='utf-8'))
            conn.execute('INSERT INTO auth.users(id,email) VALUES(%s,%s)',(OWNER,'synthetic-gmail-owner@example.invalid'))
            conn.execute("INSERT INTO predmeti(id,user_id,naziv,tip) VALUES(%s,%s,'SYNTHETIC GMAIL CLAIM','parnicno')",(MATTER,OWNER))
            assert conn.execute("SELECT to_regprocedure('public.matter_gmail_draft_ready(uuid,uuid)')").fetchone()[0] is None
            checks['before177_no_admission']='PASS'
            conn.execute((ROOT/FILES[-2]).read_text(encoding='utf-8'))
            assert ready(conn) is True and count(conn)==0
            checks['canonical177_service_role_admission']='PASS'
            for role in ('authenticated','anon'):
                try:
                    with conn.transaction():
                        conn.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                        conn.execute('SELECT matter_gmail_draft_ready(%s,%s)',(OWNER,MATTER))
                except psycopg.errors.InsufficientPrivilege:pass
                else:raise AssertionError('UNPRIVILEGED_RPC_NOT_DENIED')
            checks['authenticated_anon_rpc_denied']='PASS'
            try:ready(conn,E['owner_y'])
            except psycopg.errors.InsufficientPrivilege:pass
            else:raise AssertionError('FOREIGN_CASE_ADMISSION')
            checks['foreign_case_denied']='PASS'
            baseline=conn.execute("SELECT pg_get_indexdef('audit_output10_gmail_draft_once'::regclass),obj_description('audit_output10_gmail_draft_once'::regclass,'pg_class')").fetchone()
            barrier=threading.Barrier(2,timeout=8)
            def concurrent(_):
                with psycopg.connect(**cluster.db,autocommit=True) as independent:
                    pid=independent.execute('SELECT pg_backend_pid()').fetchone()[0]
                    barrier.wait()
                    try:insert(independent);outcome='COMMITTED'
                    except psycopg.errors.UniqueViolation:outcome='DUPLICATE_DENIED'
                    return pid,outcome
            with ThreadPoolExecutor(max_workers=2) as pool:arrivals=list(pool.map(concurrent,(1,2)))
            assert len({pid for pid,status in arrivals})==2
            assert sorted(status for pid,status in arrivals)==['COMMITTED','DUPLICATE_DENIED'] and count(conn)==1
            checks['two_independent_sessions_one_durable_claim']='PASS'
            with psycopg.connect(**cluster.db,autocommit=True) as reopened:
                try:insert(reopened)
                except psycopg.errors.UniqueViolation:pass
                else:raise AssertionError('REPLAY_DUPLICATED')
                assert count(reopened)==1
            checks['reopened_connection_replay_does_not_duplicate']='PASS'
            insert(conn,'matter_gmail_draft_created');insert(conn,'matter_gmail_draft_result')
            assert count(conn)==3
            checks['attempt_created_result_each_once']='PASS'
            insert(conn,resource='ordinary_audit');insert(conn,resource='ordinary_audit')
            checks['other_audit_resource_not_blocked']='PASS'
            before=count(conn)
            # Keep the original independent baseline; never regenerate it from
            # the altered index. Mutations are transaction-local to this LAB.
            for mutation in ('missing_index','wrong_predicate','missing_anchor'):
                with conn.transaction(force_rollback=True):
                    if mutation=='missing_anchor':
                        conn.execute('COMMENT ON INDEX audit_output10_gmail_draft_once IS NULL')
                    else:
                        conn.execute('DROP INDEX audit_output10_gmail_draft_once')
                        if mutation=='wrong_predicate':
                            conn.execute("CREATE UNIQUE INDEX audit_output10_gmail_draft_once ON audit_immutable(user_id,action,resource_id) WHERE resource_type='wrong'")
                            conn.execute(sql.SQL('COMMENT ON INDEX audit_output10_gmail_draft_once IS {}').format(sql.Literal(baseline[1])))
                    assert ready(conn) is False and count(conn)==before
                assert ready(conn) is True
                assert conn.execute("SELECT pg_get_indexdef('audit_output10_gmail_draft_once'::regclass),obj_description('audit_output10_gmail_draft_once'::regclass,'pg_class')").fetchone()==baseline
                checks[mutation+'_denied_without_audit_effect']='PASS'
            assert count(conn)==3
            # SQL178 repairs the versioned ordinary-API schema, without guessing
            # historical proforma or due dates. All faults remain LAB-only.
            old=conn.execute("INSERT INTO fakture(user_id,predmet_id,broj_fakture,klijent_naziv,iznos_sa_pdv) VALUES(%s,%s,'SYNTHETIC-OLD','SYNTHETIC',300.25) RETURNING to_jsonb(fakture)",(OWNER,MATTER)).fetchone()[0]
            legacy=(ROOT/FILES[-1]).read_text(encoding='utf-8')
            conn.execute('ALTER TABLE fakture ADD COLUMN is_proforma text')
            try:conn.execute(legacy)
            except psycopg.errors.RaiseException:conn.execute('ROLLBACK')
            else:raise AssertionError('LEGACY_WRONG_TYPE_ACCEPTED')
            assert conn.execute("SELECT count(*) FROM pg_attribute WHERE attrelid='fakture'::regclass AND attname='datum_dospeca' AND NOT attisdropped").fetchone()[0]==0
            assert conn.execute("SELECT atttypid::regtype::text FROM pg_attribute WHERE attrelid='fakture'::regclass AND attname='is_proforma' AND NOT attisdropped").fetchone()[0]=='text'
            checks['legacy_wrong_type_stops_before_next_ddl']='PASS'
            conn.execute('ALTER TABLE fakture DROP COLUMN is_proforma')
            conn.execute(legacy)
            saved=conn.execute("SELECT to_jsonb(f)-'is_proforma'-'datum_dospeca',is_proforma,datum_dospeca FROM fakture f WHERE id=%s",(old['id'],)).fetchone()
            assert saved==(old,None,None)
            checks['legacy_historical_values_preserved_unknown_fields_null']='PASS'
            conn.execute(legacy)
            assert conn.execute('SELECT count(*) FROM fakture').fetchone()[0]==1
            checks['legacy_compatible_reapply_no_data_effect']='PASS'
            conn.execute('ALTER TABLE fakture ALTER COLUMN is_proforma SET DEFAULT false')
            try:conn.execute(legacy)
            except psycopg.errors.RaiseException:conn.execute('ROLLBACK')
            else:raise AssertionError('LEGACY_UNKNOWN_DEFAULT_ACCEPTED')
            assert conn.execute("SELECT count(*) FROM pg_attrdef WHERE adrelid='fakture'::regclass").fetchone()[0]>0
            conn.execute('ALTER TABLE fakture ALTER COLUMN is_proforma DROP DEFAULT')
            assert conn.execute('SELECT is_proforma,datum_dospeca FROM fakture').fetchone()==(None,None)
            checks['legacy_default_drift_rejected_no_backfill']='PASS'
            result['status']='PASS_LOCAL_PG_INDEX_SCOPE'
    except BaseException as exc:
        result['failure']={'class':type(exc).__name__,'sqlstate':getattr(exc,'sqlstate',None),
            'assertion':str(exc) if isinstance(exc,AssertionError) else None}
    finally:
        try:result['cleanup']=cluster.cleanup()
        except BaseException as exc:result['cleanup']={'status':'FAIL','class':type(exc).__name__};result['status']='FAIL'
        result['source_unchanged']=source==fingerprint()
        if not result['source_unchanged']:result['status']='FAIL'
        (folder/'manifest.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'status':result['status'],'manifest':str(folder/'manifest.json'),
                     'checks':checks,'failure':result.get('failure'),'cleanup':result['cleanup']}))
    return 0 if result['status']=='PASS_LOCAL_PG_INDEX_SCOPE' else 1

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True)
    raise SystemExit(run(p.parse_args().output))
