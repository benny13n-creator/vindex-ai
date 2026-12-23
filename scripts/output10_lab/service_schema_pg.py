"""Owned PG17 schema rehearsal only; explicitly NOT real-service acceptance."""
import argparse,json,os,re
from uuid import uuid4
from pathlib import Path
import psycopg
from scripts.s13_finance_lab.owned import OwnedPostgres
from scripts.s13_finance_lab.runner import output_path,clean_env
from scripts.test_db import pronadji_pg_bin
from scripts.output10_lab.source import ROOT,fingerprint
from scripts.output10_lab.service_schema import schema

def run(output):
    if (ROOT/'.env').exists():raise ValueError('OUTPUT10_PRIVATE_ENV_REFUSED')
    pg=pronadji_pg_bin()
    if pg is None:raise ValueError('OUTPUT10_EXISTING_PG17_REQUIRED')
    folder=output_path(output)/uuid4().hex;folder.mkdir(parents=True)
    runtime=folder/'runtime';runtime.mkdir()
    cluster=OwnedPostgres(runtime,pg,folder.name);source=fingerprint();env=dict(os.environ)
    result={'status':'FAIL','source':source,'schema':[],'boundary':'PG17_SQL_REHEARSAL_ONLY; AUTH_AND_STORAGE_METADATA_INFRASTRUCTURE_DOUBLES; NOT_GOTRUE_POSTGREST_STORAGE_OR_BROWSER'}
    try:
        result['isolation']=cluster.start();local_env=clean_env();os.environ.clear();os.environ.update(local_env)
        from scripts.output10_lab.network import install
        network=install({cluster.port},folder/'network.json')
        with psycopg.connect(**cluster.db,autocommit=True) as conn:
            result['postgres']=conn.execute('SHOW server_version').fetchone()[0]
            assert result['postgres'].split('.')[0]=='17'
            # Native infrastructure stand-in: the owned launcher initializes
            # s13_lab_bootstrap, whereas canonical152 requires postgres-owned
            # Supabase objects. Create that role only in this new cluster and
            # create all rehearsal objects under it; never relax152 preflight.
            conn.execute('CREATE ROLE postgres NOLOGIN SUPERUSER; SET ROLE postgres;')
            result['infrastructure_owner']='postgres NOLOGIN; native metadata stand-in only; disposable owned cluster'
            conn.execute((ROOT/'scripts/s13_finance_lab/bootstrap.sql').read_text(encoding='utf-8'))
            conn.execute('CREATE SCHEMA storage; CREATE TABLE storage.buckets(id text PRIMARY KEY,name text NOT NULL,public boolean NOT NULL);')
            for meta,text in schema():
                result['current_schema']=meta['path'];conn.execute(text);result['schema'].append(meta)
            rows=conn.execute("SELECT table_name,column_name FROM information_schema.columns WHERE table_schema='public' ORDER BY table_name,ordinal_position").fetchall()
            result['catalog']={}
            for table,column in rows:result['catalog'].setdefault(table,[]).append(column)
            from shared.matter_archive import TABLES,ROOT_FIELDS
            from shared.matter_archive_readers import INSTALLED,COLUMNS,SOURCE_RELATIONS,check_columns
            from shared.matter_archive_catalog import EXCLUDED
            expected=json.loads((ROOT/'tests/fixtures/output10/expected.json').read_text(encoding='utf-8'))
            conn.execute('INSERT INTO auth.users(id,email) VALUES(%s,%s)',(expected['owner_x'],'synthetic-schema@example.invalid'))
            conn.execute("INSERT INTO predmeti(id,user_id,naziv) VALUES(%s,%s,'SYNTHETIC SCHEMA')",(expected['matter_a'],expected['owner_x']))
            conn.execute('SET ROLE service_role')
            inventory=conn.execute('SELECT public.matter_archive_catalog(%s,%s)',(expected['owner_x'],expected['matter_a'])).fetchone()[0]
            result['catalog_relation_names']=[r['table'] for r in inventory]
            assert set(result['catalog']['predmeti'])<=set(ROOT_FIELDS)|{'brisanje_zapoceto'}
            for record in inventory:
                table=record['table']
                result['current_policy_table']=table
                assert table in set(TABLES)|INSTALLED|SOURCE_RELATIONS|set(EXCLUDED),('OUTPUT10_SCHEMA_UNCLASSIFIED_RELATION',table)
                if table in TABLES or table in INSTALLED:check_columns(table,record['columns'],TABLES.get(table,COLUMNS.get(table)))
            result['missing_required_relations']=sorted((set(TABLES)|INSTALLED)-{r['table'] for r in inventory})
            assert not result['missing_required_relations']
            result['canonical_catalog_reader_policy']='PASS_ALL_CORE_MODULE_PARENT_ENTITY_COLUMNS'
            result['catalog_relation_count']=len(inventory)
            # Proposal query qualification only, on this exact fresh LAB schema.
            # This neither queries production nor changes its approval status.
            for name in ('metadata_preflight.sql','postconditions.sql'):
                text=(ROOT/'docs/implementation/output10-release'/name).read_text(encoding='utf-8')
                cur=conn.execute(text)
                sets=[]
                while True:
                    if cur.description:sets.append({'columns':[x.name for x in cur.description],'rows':cur.fetchall()})
                    if not cur.nextset():break
                (folder/name.replace('.sql','.json')).write_text(json.dumps(sets,indent=2,default=str)+'\n',encoding='utf-8')
                if name=='postconditions.sql':
                    checks=[row[-1] for item in sets for row in item['rows']]
                    assert len(checks)==33 and all(value is True for value in checks),'OUTPUT10_POSTCONDITIONS_FAILED'
                    result['release_postconditions_33']='PASS_LAB_ONLY'
        result['network']=dict(network);assert network['unexpected_outbound_attempts']==0
        result['status']='PASS_LOCAL_SQL_REHEARSAL_ONLY'
    except BaseException as exc:
        result['failure']={'class':type(exc).__name__,'sqlstate':getattr(exc,'sqlstate',None)}
        if re.fullmatch('[A-Z0-9_]+',str(exc)):result['failure']['code']=str(exc)
        if cluster.failure:
            detail=cluster.failure.get('diagnostic','').lower()
            result['failure']['native_tool']={'name':cluster.failure['tool'],'exit':cluster.failure['exit_code'],
                'reason':'ACCESS_DENIED' if 'permission denied' in detail or 'access is denied' in detail else
                  'PORT_BIND' if 'could not bind' in detail else 'NATIVE_START_FAILURE'}
        if isinstance(exc,psycopg.Error):result['failure']['message']=str(exc.diag.message_primary)[:240]
        elif isinstance(exc,ValueError) and str(exc).replace('_','').isalnum():result['failure']['code']=str(exc)
    finally:
        result['cleanup']=cluster.cleanup();os.environ.clear();os.environ.update(env)
        result['source_unchanged']=source==fingerprint()
        if not result['source_unchanged']:result['status']='FAIL'
        (folder/'manifest.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:result.get(k) for k in ('status','current_schema','failure','cleanup')}|{'manifest':str(folder/'manifest.json')}))
    return 0 if result['status']=='PASS_LOCAL_SQL_REHEARSAL_ONLY' else 1

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True)
    raise SystemExit(run(p.parse_args().output))
