"""Synthetic backup/restore rehearsal on one newly owned PG17 cluster.

Restores to a second NEW database in that same disposable cluster. It does not
prove host disaster recovery or production backup availability. No target/DSN
argument exists and no pre-existing DB can be adopted.
"""
import argparse,hashlib,json,os,secrets,subprocess,traceback,sys
from pathlib import Path
from uuid import uuid4
import psycopg
from psycopg.types.json import Jsonb
from scripts.s13_finance_lab.owned import OwnedPostgres
from scripts.s13_finance_lab.runner import output_path,clean_env
from scripts.test_db import pronadji_pg_bin,_exe
from scripts.output10_lab.source import ROOT,fingerprint
from scripts.output10_lab.legacy_invoice import U,M
from scripts.output10_lab.service_schema import schema

SNAPSHOT="""SELECT jsonb_build_object(
 'invoices',(SELECT coalesce(jsonb_agg(to_jsonb(f) ORDER BY id),'[]') FROM fakture f),
 'entries',(SELECT coalesce(jsonb_agg(to_jsonb(e) ORDER BY id),'[]') FROM billing_entries e),
 'functions',(SELECT jsonb_agg(jsonb_build_object('name',proname,'source_md5',md5(prosrc),'owner',pg_get_userbyid(proowner),'acl',proacl::text) ORDER BY proname) FROM pg_proc WHERE proname IN ('billing_invoice_atomic','billing_invoice_convert','billing_recurring_atomic','billing_atomic_guard','matter_invoice_atomic')),
 'rls',(SELECT jsonb_agg(jsonb_build_object('table',relname,'enabled',relrowsecurity) ORDER BY relname) FROM pg_class WHERE oid IN('public.fakture'::regclass,'public.billing_entries'::regclass)))"""

def run(output):
    if (ROOT/'.env').exists():raise ValueError('RESTORE_PRIVATE_ENV_REFUSED')
    folder=output_path(output)/uuid4().hex;folder.mkdir(parents=True);runtime=folder/'runtime';runtime.mkdir()
    cluster=OwnedPostgres(runtime,pronadji_pg_bin(),folder.name);source=fingerprint();old=dict(os.environ)
    result={'status':'FAIL','source':source,'python':sys.version.split()[0],'scope':'REAL_NEW_OWNED_PG17_BACKUP_RESTORE_NEW_DATABASE_SAME_CLUSTER; NOT_HOST_DISASTER_RECOVERY_OR_PRODUCTION_APPROVAL'}
    backup=runtime/'synthetic.dump'
    try:
        result['isolation']=cluster.start();prepared=clean_env();os.environ.clear();os.environ.update(prepared)
        from scripts.output10_lab.network import install
        network=install({cluster.port},folder/'network.json')
        with psycopg.connect(**cluster.db,autocommit=True) as c:
            result['postgres']=c.execute('SHOW server_version').fetchone()[0]
            if result['postgres'].split('.')[0]!='17':raise ValueError('RESTORE_PG17_REQUIRED')
            # Exactly the existing service_schema_pg native rehearsal setup;
            # these are named infrastructure stand-ins, not real Auth/Storage.
            c.execute('CREATE ROLE postgres NOLOGIN SUPERUSER; SET ROLE postgres;')
            c.execute((ROOT/'scripts/s13_finance_lab/bootstrap.sql').read_text(encoding='utf-8'))
            c.execute('CREATE SCHEMA storage; CREATE TABLE storage.buckets(id text PRIMARY KEY,name text NOT NULL,public boolean NOT NULL);')
            result['schema']=[]
            for meta,text in schema():c.execute(text);result['schema'].append(meta)
            c.execute('INSERT INTO auth.users(id,email) VALUES(%s,%s)',(U,'restore@example.invalid'))
            c.execute("INSERT INTO predmeti(id,user_id,naziv,tip) VALUES(%s,%s,'SYNTHETIC RESTORE','parnicno')",(M,U))
            eid=str(uuid4());c.execute("INSERT INTO billing_entries(id,user_id,predmet_id,opis,iznos_rsd) VALUES(%s,%s,%s,'SYNTHETIC approved work',10.05)",(eid,U,M))
        body={'predmet_id':M,'entry_ids':[eid],'klijent_naziv':'SYNTHETIC RESTORE','klijent_adresa':None,'klijent_pib':None,
              'pdv_stopa':'10','napomena':None,'is_proforma':False,'datum_dospeca':'2030-04-09'}
        key=str(uuid4())
        with psycopg.connect(**cluster.db) as c:
            c.execute('SET LOCAL ROLE service_role')
            first=c.execute('SELECT billing_invoice_atomic(%s,%s,%s,false)',(U,key,Jsonb(body))).fetchone()[0]
        with psycopg.connect(**cluster.db) as c:before=c.execute(SNAPSHOT).fetchone()[0]
        need=lambda ok,code:None if ok else (_ for _ in ()).throw(AssertionError(code))
        need(len(before['invoices'])==1 and before['entries'][0]['faktura_id']==first['faktura']['id'],'RESTORE_SOURCE_NOT_COMMITTED')
        env={k:v for k,v in os.environ.items() if not k.startswith('PG')}
        env.update(PGHOST='127.0.0.1',PGPORT=str(cluster.port),PGUSER=cluster.db['user'],PGPASSWORD=cluster.password)
        def tool(name,args):
            cluster.check_owner()
            p=subprocess.run([str(cluster.bin/_exe(name)),*args],env=env,capture_output=True,timeout=60)
            result.setdefault('tools',[]).append({'name':name,'exit':p.returncode,'stdout_bytes':len(p.stdout),'stderr_bytes':len(p.stderr)})
            need(p.returncode==0,'RESTORE_'+name.upper()+'_FAILED')
        def postconditions(db):
            with psycopg.connect(**db) as c:
                anchor=c.execute("SELECT current_setting('search_path'),pg_get_indexdef('public.audit_output10_gmail_draft_once'::regclass),obj_description('public.audit_output10_gmail_draft_once'::regclass,'pg_class')").fetchone()
                result.setdefault('gmail_anchor_observations',[]).append({'search_path':anchor[0],'index_definition':anchor[1],'comment':anchor[2],
                    'computed':'output10-gmail-v1:'+hashlib.sha256(anchor[1].encode()).hexdigest()})
                cur=c.execute((ROOT/'docs/implementation/output10-release/postconditions.sql').read_text(encoding='utf-8'))
                checks=[];observations=[]
                while True:
                    if cur.description:
                        rows=cur.fetchall();checks.extend(row[-1] for row in rows)
                        observations.extend({'name':row[0],'ok':row[-1]} for row in rows)
                    if not cur.nextset():break
            result.setdefault('postcondition_observations',[]).append(observations)
            need(len(checks)==33 and all(x is True for x in checks),'RESTORE_33_POSTCONDITIONS_FAILED')
            return len(checks)
        result['postconditions_before']=postconditions(cluster.db)
        tool('pg_dump',['-d','postgres','--format=custom','--file',str(backup)])
        backup.chmod(0o600);result['backup']={'bytes':backup.stat().st_size,'sha256':hashlib.sha256(backup.read_bytes()).hexdigest(),'exported':False}
        name='restore_'+folder.name
        with psycopg.connect(**cluster.db,autocommit=True) as c:
            need(c.execute('SELECT count(*) FROM pg_database WHERE datname=%s',(name,)).fetchone()[0]==0,'RESTORE_DATABASE_ALREADY_EXISTS')
            c.execute('CREATE DATABASE '+name) # fixed prefix plus generated hex, never input
        tool('pg_restore',['-d',name,'--single-transaction','--exit-on-error',str(backup)])
        db={**cluster.db,'dbname':name}
        with psycopg.connect(**db) as c:after=c.execute(SNAPSHOT).fetchone()[0]
        need(after==before,'RESTORE_DATA_CATALOG_ACL_RLS_DIFFERENCE')
        # A logical restore can rewrite the predicate's varchar[] -> text[]
        # cast spelling. Retain that RED, refuse any unknown form, then
        # restore ONLY the exact reviewed canonical index in this new DB.
        from scripts.output10_lab.restore_anchor import recover
        old_anchor=result['gmail_anchor_observations'][0]
        original={'definition':old_anchor['index_definition'],'comment':old_anchor['comment']}
        with psycopg.connect(**db) as c:
            # Actual negative control: unknown restored predicate must remain
            # unchanged when recovery refuses it; rollback restores the probe.
            c.execute('SET LOCAL ROLE postgres')
            c.execute('DROP INDEX public.audit_output10_gmail_draft_once')
            c.execute("CREATE UNIQUE INDEX audit_output10_gmail_draft_once ON public.audit_immutable(user_id,action,resource_id) WHERE action='SYNTHETIC_UNKNOWN'")
            from psycopg import sql
            c.execute(sql.SQL('COMMENT ON INDEX public.audit_output10_gmail_draft_once IS {}').format(sql.Literal(original['comment'])))
            c.execute('RESET ROLE')
            before_unknown=c.execute("SELECT pg_get_indexdef('public.audit_output10_gmail_draft_once'::regclass)").fetchone()[0]
            try:recover(c,original,name,cluster.home/'data')
            except ValueError as exc:
                need(str(exc)=='RESTORE_ANCHOR_UNKNOWN_INDEX_REFUSED','RESTORE_WRONG_NEGATIVE_REASON')
            else:raise AssertionError('RESTORE_UNKNOWN_INDEX_ACCEPTED')
            need(c.execute("SELECT pg_get_indexdef('public.audit_output10_gmail_draft_once'::regclass)").fetchone()[0]==before_unknown,'RESTORE_UNKNOWN_INDEX_MODIFIED')
            c.rollback()
        result['unknown_index_refused_before_recovery_ddl']=True
        with psycopg.connect(**db) as c:result['known_index_recovery']=recover(c,original,name,cluster.home/'data')
        result['postconditions_after']=postconditions(db)
        rls=[]
        for actor,wanted in ((U,1),('00000000-0010-4000-8000-000000000013',0)):
            with psycopg.connect(**db) as c:
                c.execute('SET LOCAL ROLE authenticated')
                c.execute("SELECT set_config('request.jwt.claims',%s,true)",(json.dumps({'role':'authenticated','sub':actor}),))
                count=c.execute('SELECT count(*) FROM fakture WHERE id=%s',(first['faktura']['id'],)).fetchone()[0]
                need(count==wanted,'RESTORE_RLS_DIFFERENCE');rls.append({'role':'authenticated','actor':'owner' if actor==U else 'foreign','rows':count})
        result['restored_rls']=rls
        with psycopg.connect(**db) as c:
            c.execute('SET LOCAL ROLE service_role')
            replay=c.execute('SELECT billing_invoice_atomic(%s,%s,%s,false)',(U,key,Jsonb(body))).fetchone()[0]
        need(replay['replay'] is True and replay['faktura']['id']==first['faktura']['id'] and replay['faktura']['broj_fakture']==first['faktura']['broj_fakture'],'RESTORE_REPLAY_DUPLICATE')
        result.update(status='PASS_SYNTHETIC_DATABASE_RESTORE',invoice={'id':first['faktura']['id'],'number':first['faktura']['broj_fakture'],
          'amounts':[str(first['faktura'][k]) for k in ('iznos_bez_pdv','pdv_iznos','iznos_sa_pdv')]},
          same_data_functions_acl_rls=True,same_id_number_after_restore_replay=True,
          audit_boundary='Immutable financial snapshot/outbox preserved; hash-chain publication may still be pending, not invented as completed')
        result['network']=network;need(network['unexpected_outbound_attempts']==0,'RESTORE_EGRESS')
    except BaseException as exc:
        result['failure']={'class':type(exc).__name__,'code':str(exc) if str(exc).replace('_','').isalnum() else 'RESTORE_EXECUTION_FAILED','sqlstate':getattr(exc,'sqlstate',None)}
        result['failure']['locations']=[{'file':Path(x.filename).name,'line':x.lineno} for x in traceback.extract_tb(exc.__traceback__)]
        if isinstance(exc,FileNotFoundError):result['failure']['missing_basename']=Path(exc.filename).name if exc.filename else None
    finally:
        backup.unlink(missing_ok=True);result['private_backup_removed']=not backup.exists()
        result['cleanup']=cluster.cleanup();os.environ.clear();os.environ.update(old)
        result['source_unchanged']=source==fingerprint()
        if not result['source_unchanged']:result['status']='FAIL'
        (folder/'manifest.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'status':result['status'],'failure':result.get('failure'),'manifest':str(folder/'manifest.json')}))
    return 0 if result['status'].startswith('PASS_') else 1

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);raise SystemExit(run(p.parse_args().output))
