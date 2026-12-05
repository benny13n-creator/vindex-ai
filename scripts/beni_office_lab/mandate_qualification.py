"""S02-03 exact SQL qualification. No production target or external services."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from threading import Barrier
from uuid import uuid4
import psycopg
from psycopg import sql
from shared.office_mandates import OfficeMandates
from scripts.beni_office_lab.cluster import cluster
from scripts.beni_office_lab.pg_rpc import PgRpc

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/'migrations/156_beni_office_mandates.sql'


def qualify(runtime):
    data=SOURCE.read_bytes();proof={'criterion':'S02-03','sql_sha256':hashlib.sha256(data).hexdigest(),'sql_bytes':len(data),
        'cloud_configuration':'NOT_VERIFIED','transport':'Native PostgreSQL LOGIN -> exact SQL RPC (not PostgREST/Auth/Storage qualification)'}
    with cluster(runtime) as (admin,db,temp):
        admin.execute('CREATE ROLE anon;CREATE ROLE authenticated;CREATE ROLE service_role BYPASSRLS;CREATE TABLE legacy_existing(id int PRIMARY KEY,value int);INSERT INTO legacy_existing VALUES(1,99)')
        admin.execute(data.decode('utf-8'))
        configs={};instances={}
        for office in ('a','b'):
            instance,firm=uuid4(),uuid4();instances[office]=str(instance)
            admin.execute('INSERT INTO beni_office_instances VALUES(%s,%s)',(instance,firm))
            for kind,group in [('control','beni_office_control'),('worker','beni_office_worker')]:
                role='s02_'+office+'_'+kind;password=secrets.token_urlsafe(24)
                admin.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {} IN ROLE {} NOBYPASSRLS').format(sql.Identifier(role),sql.Literal(password),sql.Identifier(group)))
                admin.execute('INSERT INTO beni_office_credentials VALUES(%s,%s,%s)',(role,instance,kind))
                configs[office+'_'+kind]={**db,'user':role,'password':password}
        client=OfficeMandates(PgRpc(configs['a_control']))
        policy={'operations':['ocr','model'],'destinations':{'ocr':'http://127.0.0.1:20001/ocr','model':'http://127.0.0.1:20001/model'},
                'expires_at':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()}
        args={k:str(uuid4()) for k in ['id','actor_id','matter_id','source_id']}
        args.update(purpose='document_preparation',classification='SYNTHETIC',policy=policy)
        first=client.issue(**args)
        assert first['revision']==1 and first['active'] and first['instance_id']==instances['a']
        assert client.issue(**args)==first
        assert OfficeMandates(PgRpc(configs['b_control'])).status(args['id']) is None
        worker=OfficeMandates(PgRpc(configs['a_worker']))
        assert worker.status(args['id'])==first
        try:worker.revoke(args['id'],1)
        except psycopg.errors.InsufficientPrivilege:pass
        else:raise AssertionError('Worker issued a control mutation')
        path=temp/'readback.json';path.write_text(json.dumps({'database':configs['a_worker'],'id':args['id'],'actor_id':args['actor_id'],'source_id':args['source_id']}),encoding='utf-8')
        p=subprocess.run([sys.executable,'-m','scripts.beni_office_lab.mandate_readback',str(path)],cwd=ROOT,capture_output=True,text=True,timeout=15)
        assert p.returncode==0,'Fresh-process mandate read failed'
        assert json.loads(p.stdout)=={'found':True,'revision':1,'active':True}
        proof['fresh_process_readback']=True
        barrier=Barrier(2)
        def compete(action):
            barrier.wait(timeout=5)
            try:
                result=client.revoke(args['id'],1) if action=='revoke' else client.revise(args['id'],1,{**policy,'expires_at':(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat()})
                return {'outcome':'committed','action':action,'revision':result['revision']}
            except psycopg.DatabaseError as exc:
                assert exc.sqlstate=='PT409'
                return {'outcome':'stale','action':action}
        with ThreadPoolExecutor(max_workers=2) as pool:outcomes=list(pool.map(compete,['revoke','revise']))
        assert sum(x['outcome']=='committed' for x in outcomes)==1
        current=client.status(args['id'])
        if current['active']:current=client.revoke(args['id'],current['revision'])
        assert not current['active']
        assert client.revoke(args['id'],1)==current
        assert client.issue(**args)==current  # replay never revives a revoked mandate
        try:client.revise(args['id'],1,policy)
        except psycopg.DatabaseError as exc:assert exc.sqlstate=='PT409'
        else:raise AssertionError('Stale revision revived')
        events=admin.execute('SELECT revision,operation FROM beni_processing_events ORDER BY revision').fetchall()
        assert len(events)==current['revision'] and [r[0] for r in events]==list(range(1,current['revision']+1))
        assert events[0][1]=='issue' and events[-1][1]=='revoke'
        proof['concurrency']=outcomes;proof['final_active']=False;proof['audit_revisions']=[r[0] for r in events]
        # No direct table escape for either kind, or the historical global worker.
        for role in ['s02_a_control','s02_a_worker','service_role','authenticated','anon']:
            for table in ['beni_processing_mandates','beni_processing_events','beni_office_credentials']:
                assert admin.execute('SELECT has_table_privilege(%s,%s,\'SELECT\')',(role,'public.'+table)).fetchone()[0] is False
        before=admin.execute('SELECT count(*) FROM beni_processing_events').fetchone()[0]
        try:admin.execute(data.decode('utf-8'))
        except psycopg.errors.RaiseException:
            admin.execute('ROLLBACK')
        else:raise AssertionError('Blind schema reapplication was accepted')
        assert admin.execute('SELECT count(*) FROM beni_processing_events').fetchone()[0]==before
        assert admin.execute('SELECT value FROM legacy_existing WHERE id=1').fetchone()[0]==99
        proof['reapplication']='REFUSED_WITHOUT_MUTATION_REQUIRES_MANIFEST_REVIEW'
        proof['existing_data_preserved']=True
    proof.update(outcome='PASS',cleanup=True)
    return proof


def main():
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True);a=p.parse_args()
    result=qualify(a.runtime);Path(a.evidence).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'criterion':'S02-03','outcome':'PASS','cleanup':True}))


if __name__=='__main__':main()
