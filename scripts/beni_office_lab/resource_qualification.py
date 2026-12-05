"""Actual LOGIN/RLS proof; explicitly NOT the HTTP Storage/Auth proof."""
import argparse
import hashlib
import json
from pathlib import Path
from uuid import uuid4
import psycopg
from psycopg import sql
import secrets
from scripts.beni_office_lab.cluster import cluster
from scripts.beni_office_lab.resources import ROOT,native_baseline,seed,register_and_issue,actor_assertions
from scripts.beni_office_lab.pg_rpc import PgRpc


def qualify(runtime):
    proof={'criterion':'S02-04_NATIVE_PG_PARTIAL','http_storage':'NOT_RUN','cloud_configuration':'NOT_VERIFIED'}
    with cluster(runtime) as (admin,db,temp):
        native_baseline(admin)
        # Match the relevant hosted operator constraint: CREATEROLE and
        # BYPASSRLS, but NOT SUPERUSER. Superuser bootstrap is setup only.
        password=secrets.token_urlsafe(24)
        admin.execute(sql.SQL('CREATE ROLE s02_schema_operator LOGIN CREATEROLE BYPASSRLS PASSWORD {}').format(sql.Literal(password)))
        admin.execute('GRANT USAGE,CREATE ON SCHEMA public,storage TO s02_schema_operator; GRANT USAGE ON SCHEMA auth TO s02_schema_operator; GRANT SELECT ON ALL TABLES IN SCHEMA public TO s02_schema_operator')
        admin.execute('ALTER SCHEMA public OWNER TO s02_schema_operator')
        admin.execute('ALTER SCHEMA storage OWNER TO s02_schema_operator')
        for schema,table in [('public','intake_jobs'),('storage','objects'),('storage','buckets')]:
            admin.execute(sql.SQL('ALTER TABLE {}.{} OWNER TO s02_schema_operator').format(sql.Identifier(schema),sql.Identifier(table)))
        with psycopg.connect(**{**db,'user':'s02_schema_operator','password':password},autocommit=True) as operator:
            for name in ['156_beni_office_mandates.sql','157_beni_office_resources.sql','158_beni_office_controls.sql','159_beni_office_operation_guard.sql']:
                operator.execute((ROOT/'migrations'/name).read_text(encoding='utf-8'))
            assert operator.execute("SELECT rolsuper FROM pg_roles WHERE rolname=current_user").fetchone()[0] is False
            # PG17 retains creator ADMIN OPTION independently of runtime
            # inheritance/SET ROLE. Assert the effective temporary powers
            # were removed, not that a CREATEROLE operator lost administration.
            assert operator.execute("SELECT pg_has_role(current_user,'beni_office_store','USAGE'),pg_has_role(current_user,'beni_office_store','SET')").fetchone()==(False,False)
        proof['schema_operator_superuser']=False
        users={key:str(uuid4()) for key in ('A','B','member')}
        for uid in users.values():admin.execute('INSERT INTO auth.users VALUES(%s)',(uid,))
        rows=seed(admin,db,users)
        controls={o:PgRpc(r['control']['database']) for o,r in rows.items()}
        workers={o:PgRpc(r['worker']['database']) for o,r in rows.items()}
        for o,r in rows.items():r['mandate']=register_and_issue(controls[o],r,r.get('member_id'))
        for o,r in rows.items():
            args={'source_id':r['job_id'],'mandate_id':r['mandate']['id'],'revision':1,'operation':'source_metadata','destination':'http://127.0.0.1:20001/source_metadata'}
            assert workers[o].rpc('beni_office_operation',{'a':args}).execute().data['id']==r['job_id']
            try:workers[o].rpc('beni_office_operation',{'a':{**args,'revision':2}}).execute()
            except psycopg.errors.InsufficientPrivilege:pass
            else:raise AssertionError('Unconfirmed revision reached source metadata')
        for o,r in rows.items():
            args=json.dumps({'id':r['job_id'],'matter_id':r['matter_id'],'actor_id':r.get('member_id',r['actor_id'])})
            with psycopg.connect(**r['control']['database']) as c:
                summary=c.execute('SELECT beni_office_source_control(%s::jsonb)',(args,)).fetchone()[0]
                assert summary['classification']=='SYNTHETIC' and set(summary)=={'id','matter_id','actor_id','classification','purpose'}
            with psycopg.connect(**r['worker']['database']) as c:
                try:c.execute('SELECT beni_office_source_control(%s::jsonb)',(args,))
                except psycopg.errors.InsufficientPrivilege:c.rollback()
                else:raise AssertionError('Worker reached the source control interface')
        actor_assertions(workers,rows)
        for r in rows.values():admin.execute("INSERT INTO storage.objects(bucket_id,name) VALUES('intake-dokumenti',%s)",(r['path'],))
        admin.execute("INSERT INTO storage.objects(bucket_id,name) VALUES('intake-dokumenti',%s)",(rows['A']['second_path'],))
        for o,r in rows.items():
            other=rows['B' if o=='A' else 'A']
            with psycopg.connect(**r['worker']['database']) as c:
                assert c.execute('SELECT id FROM intake_jobs').fetchall()==[(uuid4_from(r['job_id']),)]
                own=c.execute('SELECT name FROM storage.objects').fetchall()
                assert own==[(r['path'],)]
                assert c.execute('SELECT name FROM storage.objects WHERE name=%s',(other['path'],)).fetchall()==[]
                try:c.execute('UPDATE intake_jobs SET attempts=attempts+1 WHERE id=%s',(other['job_id'],))
                except psycopg.errors.InsufficientPrivilege:c.rollback()
                else:raise AssertionError('Unscoped queue mutation allowed')
                try:c.execute('SET ROLE '+other['worker']['role'])
                except psycopg.errors.InsufficientPrivilege:c.rollback()
                else:raise AssertionError('Other office role assumed')
        # Confirmed membership loss is denied; a missing authority table is an
        # actual database error, never interpreted as a solo account.
        admin.execute("UPDATE kancelarija_clanovi SET status='odbijen' WHERE user_id=%s",(users['member'],))
        assert workers['A'].rpc('beni_office_resource',{'action':'actor_access','a':{'actor_id':users['member'],'matter_id':rows['A']['matter_id']}}).execute().data is False
        with psycopg.connect(**rows['A']['worker']['database']) as c:
            assert c.execute('SELECT id FROM intake_jobs').fetchall()==[]
            assert c.execute('SELECT name FROM storage.objects').fetchall()==[]
        admin.execute('ALTER TABLE kancelarija_clanovi RENAME TO unavailable_members')
        try:workers['A'].rpc('beni_office_resource',{'action':'actor_access','a':{'actor_id':users['member'],'matter_id':rows['A']['matter_id']}}).execute()
        except psycopg.errors.UndefinedTable:pass
        else:raise AssertionError('Unavailable membership failed open')
        proof.update(actor_owner=True,actor_delegate=True,restricted_member_denied=True,cross_office_read_rows=0,
            cross_office_updates=0,cross_role_assumption=False,revoked_member_rows=0,unavailable_membership='ERROR_CLOSED')
    return {**proof,'outcome':'PASS_PARTIAL','cleanup':True}


def uuid4_from(value):
    from uuid import UUID
    return UUID(value)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True);a=p.parse_args()
    result=qualify(a.runtime);Path(a.evidence).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'criterion':result['criterion'],'outcome':result['outcome'],'cleanup':True}))
