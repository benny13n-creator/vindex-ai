"""Actual LOGIN/RLS proof; explicitly NOT the HTTP Storage/Auth proof."""
import argparse
import hashlib
import json
from pathlib import Path
from uuid import uuid4
import psycopg
from scripts.beni_office_lab.cluster import cluster
from scripts.beni_office_lab.resources import ROOT,native_baseline,seed,register_and_issue,actor_assertions
from scripts.beni_office_lab.pg_rpc import PgRpc


def qualify(runtime):
    proof={'criterion':'S02-04_NATIVE_PG_PARTIAL','http_storage':'NOT_RUN','cloud_configuration':'NOT_VERIFIED'}
    with cluster(runtime) as (admin,db,temp):
        native_baseline(admin)
        for name in ['156_beni_office_mandates.sql','157_beni_office_resources.sql']:
            admin.execute((ROOT/'migrations'/name).read_text(encoding='utf-8'))
        users={key:str(uuid4()) for key in ('A','B','member')}
        for uid in users.values():admin.execute('INSERT INTO auth.users VALUES(%s)',(uid,))
        rows=seed(admin,db,users)
        controls={o:PgRpc(r['control']['database']) for o,r in rows.items()}
        workers={o:PgRpc(r['worker']['database']) for o,r in rows.items()}
        for o,r in rows.items():register_and_issue(controls[o],r,r.get('member_id'))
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
