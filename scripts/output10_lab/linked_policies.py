"""Owned PG17 canonical RLS + real module guards; NOT GoTrue/PostgREST proof.

python -m scripts.output10_lab.linked_policies --output <outside-source>
Reuse existing native launcher; no existing database, downloads or cloud access.
Auth infrastructure functions and query transport are explicitly LAB doubles.
"""
import argparse,hashlib,json,sys,os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from scripts.s13_finance_lab.owned import OwnedPostgres
from scripts.s13_finance_lab.runner import output_path,clean_env
from scripts.s13_finance_lab.schema import apply,manifest
from scripts.test_db import pronadji_pg_bin
from scripts.output10_lab.source import ROOT,fingerprint

E=json.loads((ROOT/'tests/fixtures/output10/expected.json').read_text(encoding='utf-8'))

class GuardReadDouble:
    """Read-only SQL transport double for the unchanged module guard predicates."""
    def __init__(self,db):self.db=db
    def table(self,name):
        if name not in ('user_roles','klijenti','klijent_dokumenti'):raise ValueError('LINKED_READ_SCOPE')
        client=self
        class Query:
            def __init__(self):self.filters=[];self.columns='*';self.one=False
            def select(self,columns):self.columns=columns;return self
            def eq(self,key,value):self.filters.append((key,value));return self
            def is_(self,key,value):
                if key!='deleted_at' or value!='null':raise ValueError('LINKED_READ_NULL_SCOPE')
                self.filters.append((key,None));return self
            def single(self):self.one=True;return self
            def maybe_single(self):self.one=True;return self
            def execute(self):
                params=[];terms=[]
                for key,value in self.filters:
                    if not key.replace('_','').isalnum():raise ValueError('LINKED_READ_FIELD')
                    terms.append(sql.SQL('{} IS NULL').format(sql.Identifier(key)) if value is None
                      else sql.SQL('{}=%s').format(sql.Identifier(key)))
                    if value is not None:params.append(value)
                columns=sql.SQL(',').join(sql.Identifier(x) for x in self.columns.split(','))
                query=sql.SQL('SELECT {} FROM public.{}').format(columns,sql.Identifier(name))
                if terms:query+=sql.SQL(' WHERE ')+sql.SQL(' AND ').join(terms)
                with psycopg.connect(**client.db,row_factory=dict_row) as conn:
                    conn.execute('SET LOCAL ROLE service_role');rows=conn.execute(query,params).fetchall()
                if self.one:
                    if len(rows)>1:raise ValueError('LINKED_READ_AMBIGUOUS')
                    return SimpleNamespace(data=rows[0] if rows else None)
                return SimpleNamespace(data=rows)
        return Query()

def run(output):
    if (ROOT/'.env').exists():raise ValueError('LINKED_PRIVATE_ENV_REFUSED')
    pg=pronadji_pg_bin()
    if pg is None:raise ValueError('LINKED_EXISTING_PG17_REQUIRED')
    folder=output_path(output)/uuid4().hex;folder.mkdir(parents=True);runtime=folder/'runtime';runtime.mkdir()
    cluster=OwnedPostgres(runtime,pg,folder.name);source=fingerprint()
    old_env=dict(os.environ)
    extra='migrations/013_client_portal_uploads.sql';raw=(ROOT/extra).read_bytes()
    result={'status':'FAIL','source':source,'python':sys.version,'schema':manifest()+[{'path':extra,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}],
      'boundary':'REAL_POSTGRES_ROLES_RLS_MODULE_GUARDS; AUTH_FUNCTION_AND_QUERY_TRANSPORT_DOUBLES; NOT_REAL_SERVICES', 'checks':{}}
    try:
        cluster.start()
        env=clean_env();os.environ.clear();os.environ.update(env)
        from scripts.output10_lab.network import install
        network=install({cluster.port},folder/'network.json')
        with psycopg.connect(**cluster.db) as conn:
            result['postgres']=conn.execute('SHOW server_version').fetchone()[0]
            assert result['postgres'].split('.')[0]=='17'
            apply(conn,cluster.password)
            conn.execute(raw.decode('utf-8'))
            for owner in (E['owner_x'],E['owner_y']):
                conn.execute('INSERT INTO auth.users(id,email) VALUES(%s,%s)',(owner,'synthetic-'+owner[-2:]+'@example.invalid'))
                conn.execute("INSERT INTO user_roles(user_id,rola) VALUES(%s,'advokat')",(owner,))
            for key,uid in (('matter_a',E['owner_x']),('matter_y',E['owner_y'])):
                conn.execute("INSERT INTO predmeti(id,user_id,naziv,tip) VALUES(%s,%s,'SYNTHETIC','parnicno')",(E[key],uid))
            for suffix,uid,mid in (('1',E['owner_x'],E['matter_a']),('2',E['owner_y'],E['matter_y'])):
                cid='00000000-0010-4000-8000-00000000050'+suffix
                conn.execute("INSERT INTO klijenti(id,user_id,ime) VALUES(%s,%s,'SYNTHETIC')",(cid,uid))
                conn.execute("INSERT INTO predmet_klijenti(predmet_id,klijent_id,uloga) VALUES(%s,%s,'stranka')",(mid,cid))
                conn.execute("INSERT INTO klijent_dokumenti(id,klijent_id,predmet_id,storage_key,uploaded_by) VALUES(%s,%s,%s,%s,%s)",
                  ('00000000-0010-4000-8000-00000000081'+suffix,cid,mid,'encrypted_blob_'+suffix,uid))
                conn.execute("INSERT INTO client_portal_uploads(predmet_id,advokat_user_id,token_hash,fajl_naziv) VALUES(%s,%s,'SYNTHETIC UNUSED','dokaz.pdf')",(mid,uid))
        def visible(role,uid,table,mid=None):
            if table not in ('klijent_dokumenti','client_portal_uploads','predmet_klijenti'):raise ValueError('LINKED_TABLE_REFUSED')
            with psycopg.connect(**cluster.db) as conn:
                conn.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
                conn.execute("SELECT set_config('request.jwt.claims',%s,true)",(json.dumps({'sub':uid,'role':role}),))
                query=sql.SQL('SELECT predmet_id::text FROM public.{}').format(sql.Identifier(table))
                rows=conn.execute(query).fetchall()
                return sorted(r[0] for r in rows)
        assert visible('authenticated',E['owner_x'],'client_portal_uploads')==[E['matter_a']]
        assert visible('authenticated',E['owner_y'],'client_portal_uploads')==[E['matter_y']]
        assert visible('anon',None,'client_portal_uploads')==[]
        result['checks']['portal_current_uid_rls']='PASS; authenticated owner A/C separated; real GoTrue enforcement is NOT_RUN'
        assert visible('authenticated',E['owner_x'],'predmet_klijenti')==[E['matter_a']]
        assert visible('authenticated',E['owner_y'],'predmet_klijenti')==[E['matter_y']]
        assert visible('anon',None,'predmet_klijenti')==[]
        result['checks']['case_client_link_owner_rls']='PASS; link metadata only, no client profile disclosure'
        assert visible('authenticated',E['owner_x'],'klijent_dokumenti')==[]
        assert len(visible('service_role',E['owner_x'],'klijent_dokumenti'))==2
        result['checks']['vault_service_only_rls']='PASS; authenticated direct content remains denied'
        from klijenti.router import _archive_original_rights
        from fastapi import HTTPException
        client=GuardReadDouble(cluster.db)
        row={'id':'00000000-0010-4000-8000-000000000811','klijent_id':E['controls']['client_a_id'],'predmet_id':E['matter_a']}
        _archive_original_rights(client,E['owner_x'],[row])
        for fault in ('wrong_owner','role','deleted'):
            uid=E['owner_y'] if fault=='wrong_owner' else E['owner_x']
            with psycopg.connect(**cluster.db) as conn:
                if fault=='role':conn.execute("UPDATE user_roles SET rola='sekretarica' WHERE user_id=%s",(E['owner_x'],))
                if fault=='deleted':
                    conn.execute("UPDATE user_roles SET rola='advokat' WHERE user_id=%s",(E['owner_x'],))
                    conn.execute('UPDATE klijent_dokumenti SET deleted_at=now() WHERE id=%s',(row['id'],))
            try:_archive_original_rights(client,uid,[row])
            except HTTPException as exc:assert exc.status_code in (403,404)
            else:raise AssertionError('LINKED_GUARD_ACCEPTED_'+fault.upper())
            result['checks']['vault_guard_'+fault]='PASS'
        with psycopg.connect(**cluster.db) as conn:
            assert conn.execute("SELECT bool_and(relrowsecurity) FROM pg_class WHERE oid IN ('klijent_dokumenti'::regclass,'client_portal_uploads'::regclass)").fetchone()[0]
            assert conn.execute("SELECT NOT rolbypassrls AND NOT rolsuper FROM pg_roles WHERE rolname='authenticated'").fetchone()[0]
        result['checks']['rls_and_runtime_role']='PASS'
        result['network']=dict(network)
        assert network['unexpected_outbound_attempts']==0
        result['status']='PASS_LOCAL_POLICY_ONLY'
    except BaseException as exc:
        result['failure']={'class':type(exc).__name__,'sqlstate':getattr(exc,'sqlstate',None)}
    finally:
        try:result['cleanup']=cluster.cleanup()
        except Exception as exc:result['cleanup']={'error':type(exc).__name__};result['status']='FAIL'
        os.environ.clear();os.environ.update(old_env)
        result['source_unchanged']=fingerprint()==source
        if not result['source_unchanged']:result['status']='FAIL'
        (folder/'manifest.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'status':result['status'],'manifest':str(folder/'manifest.json'),'checks':result['checks'],'cleanup':result['cleanup'],'failure':result.get('failure')}))
    return 0 if result['status']=='PASS_LOCAL_POLICY_ONLY' else 1

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True)
    raise SystemExit(run(parser.parse_args().output))
