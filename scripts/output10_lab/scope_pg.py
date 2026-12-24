"""Owned native PG17 discovery proof; Auth functions are LAB doubles.

python -m scripts.output10_lab.scope_pg --output <outside-source>
No existing DB adoption, GoTrue claim, provider, network source or prod SQL.
"""
import argparse
import hashlib
import json
import os
from uuid import uuid4
from pathlib import Path
import psycopg
from psycopg.types.json import Jsonb
from scripts.s13_finance_lab.owned import OwnedPostgres
from scripts.s13_finance_lab.schema import apply,manifest
from scripts.s13_finance_lab.runner import clean_env,output_path
from scripts.test_db import pronadji_pg_bin
from scripts.output10_lab.source import ROOT,fingerprint

FILES=('migrations/046_firm_memory.sql','migrations/047_trust_graph_workflow.sql',
       'migrations/073_intake_foundations.sql','migrations/074_intake_phase1a.sql',
       'migrations/043_security_bulletproof.sql','migrations/081_audit_immutable_prev_hash_unique.sql',
       'migrations/114_predmet_tombstone.sql','migrations/175_output10_test_draft_claim.sql')
DELTA='migrations/176_output10_case_relation_closure.sql'
E=json.loads((ROOT/'tests/fixtures/output10/expected.json').read_text(encoding='utf-8'))
STORAGE_METADATA_DOUBLE='''CREATE SCHEMA storage;
CREATE TABLE storage.buckets(id text PRIMARY KEY,name text NOT NULL,public boolean NOT NULL);'''

def run(output):
    if (ROOT/'.env').exists():raise ValueError('OUTPUT10_SCOPE_PRIVATE_ENV_REFUSED')
    bindir=pronadji_pg_bin()
    if bindir is None:raise ValueError('OUTPUT10_SCOPE_EXISTING_PG17_REQUIRED')
    folder=output_path(output)/uuid4().hex;folder.mkdir(parents=True)
    runtime=folder/'runtime';runtime.mkdir()
    cluster=OwnedPostgres(runtime,bindir,folder.name);source=fingerprint()
    result={'status':'FAIL','source':source,'schema':manifest()+[
        {'path':p,'bytes':len((ROOT/p).read_bytes()),'sha256':hashlib.sha256((ROOT/p).read_bytes()).hexdigest()}
        for p in FILES+(DELTA,)]+[{'kind':'LAB_STORAGE_BUCKET_METADATA_DOUBLE',
        'sha256':hashlib.sha256(STORAGE_METADATA_DOUBLE.encode()).hexdigest()}],
        'checks':{},'boundary':'REAL_PG17_CATALOG_AND_ACL; AUTH_FUNCTION_AND_STORAGE_BUCKET_METADATA_DOUBLES; NOT_GOTRUE_POSTGREST_STORAGE_OR_WHOLE_CASE_ACCEPTANCE'}
    old=dict(os.environ)
    try:
        result['isolation']=cluster.start()
        env=clean_env();os.environ.clear();os.environ.update(env)
        from scripts.output10_lab.network import install
        network=install({cluster.port},folder/'network.json')
        with psycopg.connect(**cluster.db) as conn:
            result['postgres']=conn.execute('SHOW server_version').fetchone()[0]
            assert result['postgres'].split('.')[0]=='17'
            apply(conn,cluster.password)
            # This is a native catalog/ACL proof. The canonical 073 bucket
            # declaration needs infrastructure metadata, not a fake Storage
            # transport pretending to prove an original download.
            conn.execute(STORAGE_METADATA_DOUBLE)
            for path in FILES:conn.execute((ROOT/path).read_text(encoding='utf-8'))
            conn.execute('INSERT INTO auth.users(id,email) VALUES(%s,%s)',(E['owner_x'],'synthetic-scope@example.invalid'))
            conn.execute("INSERT INTO predmeti(id,user_id,naziv,tip) VALUES(%s,%s,'SYNTHETIC SCOPE','parnicno')",(E['matter_a'],E['owner_x']))
            conn.execute("INSERT INTO kancelarije(id,admin_uid,naziv) VALUES(%s,%s,'SYNTHETIC OFFICE')",(E['office_x'],E['owner_x']))
            workflow='00000000-0010-4000-8000-000000006211'
            conn.execute("INSERT INTO workflow_instances(id,kancelarija_id,predmet_id,naziv,kreirao_uid) VALUES(%s,%s,%s,'SYNTHETIC FLOW',%s)",
                         (workflow,E['office_x'],E['matter_a'],E['owner_x']))
            conn.execute("INSERT INTO workflow_steps(workflow_id,kancelarija_id,step_idx,naziv) VALUES(%s,%s,0,'SYNTHETIC STEP')",(workflow,E['office_x']))
            conn.execute("INSERT INTO memory_entries(kancelarija_id,user_id,entity_type,entity_id,tip,sadrzaj) VALUES(%s,%s,'predmet',%s,'napomena','SYNTHETIC MEMORY')",
                         (E['office_x'],E['owner_x'],E['matter_a']))
        def inventory(actor):
            with psycopg.connect(**cluster.db) as conn:
                conn.execute('SET LOCAL ROLE service_role')
                return conn.execute('SELECT public.matter_archive_catalog(%s,%s)',(actor,E['matter_a'])).fetchone()[0]
        before=inventory(E['owner_x']);names={r['table'] for r in before}
        assert 'workflow_instances' in names and not {'workflow_steps','memory_entries'}&names
        with psycopg.connect(**cluster.db) as conn:
            independent=conn.execute("SELECT (SELECT count(*) FROM workflow_steps WHERE workflow_id=%s),(SELECT count(*) FROM memory_entries WHERE entity_type='predmet' AND entity_id=%s)",
                                     (workflow,E['matter_a'])).fetchone()
        assert independent==(1,1)
        result['red']={'old_175_hides_nonempty':['workflow_steps','memory_entries'],
                       'independent_scoped_counts':list(independent),'status':'REPRODUCED',
                       'old_catalog_tables':sorted(names)}
        raw=(ROOT/DELTA).read_text(encoding='utf-8')
        for fault in ('PUBLIC_EXECUTE','SERVICE_GRANT_OPTION','NULL_DEFAULT_ACL'):
            with psycopg.connect(**cluster.db) as conn:
                acl=conn.execute("SELECT proacl::text,md5(prosrc) FROM pg_proc WHERE oid='public.matter_archive_catalog(uuid,uuid)'::regprocedure").fetchone()
                if fault=='PUBLIC_EXECUTE':conn.execute('GRANT EXECUTE ON FUNCTION public.matter_archive_catalog(uuid,uuid) TO PUBLIC')
                elif fault=='SERVICE_GRANT_OPTION':conn.execute('GRANT EXECUTE ON FUNCTION public.matter_archive_catalog(uuid,uuid) TO service_role WITH GRANT OPTION')
                else:conn.execute("UPDATE pg_proc SET proacl=NULL WHERE oid='public.matter_archive_catalog(uuid,uuid)'::regprocedure")
            try:
                with psycopg.connect(**cluster.db) as conn:conn.execute(raw)
            except psycopg.Error as exc:
                assert exc.sqlstate=='P0001' and 'OUTPUT10_CATALOG_ACL_DRIFT' in str(exc)
            else:raise AssertionError('OUTPUT10_SCOPE_ACL_DRIFT_ACCEPTED')
            with psycopg.connect(**cluster.db) as conn:
                assert conn.execute("SELECT md5(prosrc) FROM pg_proc WHERE oid='public.matter_archive_catalog(uuid,uuid)'::regprocedure").fetchone()[0]==acl[1]
                # Restore only the exact owned-LAB ACL mutation. No application
                # data or function definition was changed by the rejected SQL.
                conn.execute("UPDATE pg_proc SET proacl=%s::aclitem[] WHERE oid='public.matter_archive_catalog(uuid,uuid)'::regprocedure",(acl[0],))
            result['checks'][fault]='PASS_REJECTED_WITH_FUNCTION_UNCHANGED'
        with psycopg.connect(**cluster.db) as conn:conn.execute(raw)
        after=inventory(E['owner_x']);names={r['table'] for r in after}
        assert {'workflow_steps','memory_entries','intake_audit_log','intake_documents','extracted_entities','intake_review_queue','intake_processing_outcomes'}<=names
        assert all(r['relation_closure_version']==2 for r in after)
        result['catalog_after_176']=after
        result['checks']['known_parent_and_entity_relations']='PASS'
        # Real SQL projection of canonical human decisions, including metadata
        # stored by older callers as a JSONB string. No audit chain claim here.
        with psycopg.connect(**cluster.db) as conn:
            for i,(action,resource,metadata) in enumerate((
                ('rociste_brisanje_zahtev','removed-hearing',{'predmet_id':E['matter_a'],'napomena':'SYNTHETIC kept'}),
                ('rok_potvrdjen','saved-deadline',json.dumps({'source_binding_v1':{'row':{'predmet_id':E['matter_a']}}})),
                ('rociste_izmena','foreign-hearing',{'predmet_id':E['matter_b'],'napomena':'SYNTHETIC FOREIGN'}),
                ('data_export',E['matter_a'],{'predmet_id':E['matter_a']}),
            )):
                conn.execute('INSERT INTO audit_immutable(user_id,action,resource_type,resource_id,metadata,prev_hash,entry_hash) VALUES(%s,%s,%s,%s,%s,%s,%s)',
                    (E['owner_x'],action,'rociste',resource,Jsonb(metadata),str(i).zfill(64),str(i+1).zfill(64)))
        def decisions(role,actor,refs):
            with psycopg.connect(**cluster.db) as conn:
                conn.execute('SET LOCAL ROLE '+role)
                return conn.execute('SELECT public.matter_archive_decisions(%s,%s,%s)',(actor,E['matter_a'],Jsonb(refs))).fetchone()[0]
        projection=decisions('service_role',E['owner_x'],{})
        assert projection['count']==2 and len(projection['rows'])==2
        assert {r['action'] for r in projection['rows']}=={'rociste_brisanje_zahtev','rok_potvrdjen'}
        assert all(isinstance(r['metadata'],dict) and 'prev_hash' not in r and 'ip_hash' not in r for r in projection['rows'])
        assert 'SYNTHETIC FOREIGN' not in json.dumps(projection)
        result['checks']['case_decision_object_and_string_metadata']='PASS'
        for role,actor in (('authenticated',E['owner_x']),('service_role',E['owner_y'])):
            try:decisions(role,actor,{})
            except psycopg.Error as exc:assert exc.sqlstate=='42501'
            else:raise AssertionError('OUTPUT10_AUDIT_UNAUTHORIZED_READ')
            result['checks']['audit_denied_'+role]='PASS'
        try:decisions('service_role',E['owner_x'],{'arbitrary_private_table':[]})
        except psycopg.Error as exc:assert exc.sqlstate=='22023'
        else:raise AssertionError('OUTPUT10_ARBITRARY_AUDIT_SCOPE_ACCEPTED')
        result['checks']['audit_refs_allowlist']='PASS'
        with psycopg.connect(**cluster.db) as conn:
            acls=conn.execute("SELECT p.proname,a.grantee::regrole::text,a.privilege_type,a.is_grantable FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a WHERE p.oid IN ('public.output10_audit_metadata(jsonb)'::regprocedure,'public.matter_archive_decisions(uuid,uuid,jsonb)'::regprocedure)").fetchall()
        assert all(str(row[1]) not in ('-','public','anon','authenticated') and row[2]=='EXECUTE' for row in acls)
        assert {row[0] for row in acls if row[1]=='service_role'}=={'output10_audit_metadata','matter_archive_decisions'}
        result['checks']['audit_backend_only_effective_acl']='PASS'
        # Independent new type, outside the frozen matrix, with neither a
        # direct case column nor a known table name. FK closure must reveal it.
        with psycopg.connect(**cluster.db) as conn:
            conn.execute('CREATE TABLE public.synthetic_new_step_notes(id uuid PRIMARY KEY, step_ref uuid REFERENCES public.workflow_steps(id), note text)')
        assert 'synthetic_new_step_notes' in {r['table'] for r in inventory(E['owner_x'])}
        result['checks']['unknown_recursive_child_discovery']='PASS'
        for role,actor in (('authenticated',E['owner_x']),('service_role',E['owner_y'])):
            try:
                with psycopg.connect(**cluster.db) as conn:
                    conn.execute('SET LOCAL ROLE '+role)
                    conn.execute('SELECT public.matter_archive_catalog(%s,%s)',(actor,E['matter_a']))
            except psycopg.Error as exc:assert exc.sqlstate=='42501'
            else:raise AssertionError('OUTPUT10_SCOPE_UNAUTHORIZED_CATALOG_ACCESS')
            result['checks']['denied_'+role]='PASS'
        result['network']=dict(network)
        assert network['unexpected_outbound_attempts']==0
        result['status']='PASS_LOCAL_CATALOG_ONLY'
    except BaseException as exc:
        result['failure']={'class':type(exc).__name__,'sqlstate':getattr(exc,'sqlstate',None)}
        if isinstance(exc,psycopg.Error):
            # A canonical SQL/schema diagnostic is content-free in this owned
            # synthetic cluster. Never include params/DSN/password/server log.
            result['failure']['message']=str(exc.diag.message_primary)[:240]
    finally:
        try:result['cleanup']=cluster.cleanup()
        except Exception as exc:result['cleanup']={'error':type(exc).__name__};result['status']='FAIL'
        os.environ.clear();os.environ.update(old)
        result['source_unchanged']=fingerprint()==source
        if not result['source_unchanged']:result['status']='FAIL'
        (folder/'manifest.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'status':result['status'],'manifest':str(folder/'manifest.json'),
                      'checks':result['checks'],'failure':result.get('failure'),'cleanup':result.get('cleanup')}))
    return 0 if result['status']=='PASS_LOCAL_CATALOG_ONLY' else 1

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True)
    raise SystemExit(run(p.parse_args().output))
