"""Native cause probe. Real canonical PG, explicit Auth/SQL adapter boundaries."""
import argparse,asyncio,json,os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from scripts.s13_finance_lab.owned import OwnedPostgres
from scripts.s13_finance_lab.runner import clean_env,output_path
from scripts.test_db import pronadji_pg_bin
from scripts.output10_lab.source import ROOT,fingerprint
from scripts.output10_lab.service_schema import schema

def run(output):
    folder=output_path(output)/uuid4().hex;folder.mkdir(parents=True)
    runtime=folder/'runtime';runtime.mkdir()
    cluster=OwnedPostgres(runtime,pronadji_pg_bin(),folder.name)
    result={'source':fingerprint(),'status':'FAIL','checks':[],
      'boundary':'REAL_PG_CANONICAL_SCHEMA_AND_PERMISSIONS; AUTH_IDENTITY_AND_SQL_TRANSPORT_STAND_INS; NOT_REAL_SERVICE_ACCEPTANCE'}
    old=dict(os.environ)
    try:
        result['isolation']=cluster.start();local_env=clean_env();os.environ.clear();os.environ.update(local_env)
        from scripts.output10_lab.network import install
        network=install({cluster.port},folder/'network.json')
        with psycopg.connect(**cluster.db,autocommit=True,row_factory=dict_row) as db:
            db.execute('CREATE ROLE postgres NOLOGIN SUPERUSER; SET ROLE postgres')
            db.execute((ROOT/'scripts/s13_finance_lab/bootstrap.sql').read_text())
            db.execute('CREATE SCHEMA storage; CREATE TABLE storage.buckets(id text PRIMARY KEY,name text NOT NULL,public boolean NOT NULL)')
            result['schema']=[]
            for meta,text in schema():db.execute(text);result['schema'].append(meta)
            db.execute('GRANT ALL ON ALL TABLES IN SCHEMA public TO service_role')
            owner=str(uuid4());email='synthetic-entitlement@example.invalid'
            db.execute('INSERT INTO auth.users(id,email) VALUES(%s,%s)',(owner,email))
            # Exact old fixture payload: id/email, no subscription override.
            db.execute('INSERT INTO profiles(id,email) VALUES(%s,%s) ON CONFLICT(id) DO NOTHING',(owner,email))
            from scripts.s13_finance_lab.pg_transport import Query
            class Reads:
                role='service_role';sub=owner
                def __init__(self):self.db=cluster.db
                def table(self,name):
                    if name not in ('profiles','user_credits','feature_registry','feature_dependencies'):
                        raise ValueError('OUTPUT10_ENTITLEMENT_QUERY_SCOPE')
                    return Query(self,name)
            from shared import deps,feature_registry
            from shared.permissions import PermissionService,effective_tier
            from fastapi import HTTPException
            client=Reads()
            async def attempt(label,expected):
                feature_registry.invalidate()
                try:
                    got=await PermissionService.require('multi_agent')(user={'user_id':owner,'email':email})
                    code=200;detail='ALLOWED_'+got['subscription_type']
                except HTTPException as exc:code=exc.status_code;detail=exc.detail
                assert code==expected,(label,code)
                row=db.execute('SELECT subscription_type,addons,subscription_expires_at,rollout_flags FROM profiles WHERE id=%s',(owner,)).fetchone()
                result['checks'].append({'case':label,'http_equivalent':code,'detail':detail,
                    'profile':row,'effective_tier':effective_tier(row)})
            with patch.object(deps,'_get_supa',lambda:client),patch.object(feature_registry,'_get_supa',lambda:client):
                result['policy']=db.execute("SELECT feature_key,minimum_plan,addon,aktivno,status,feature_type FROM feature_registry WHERE feature_key='multi_agent'").fetchone()
                result['dependencies']=db.execute("SELECT * FROM feature_dependencies WHERE feature_key='multi_agent'").fetchall()
                asyncio.run(attempt('RED_exact_old_fixture',403))
                from scripts.output10_lab.service_access import profile
                values=profile('owner',owner,email)
                db.execute("UPDATE profiles SET subscription_type=%s WHERE id=%s",(values['subscription_type'],owner))
                asyncio.run(attempt('GREEN_minimum_existing_professional',200))
                db.execute("UPDATE profiles SET subscription_type='basic' WHERE id=%s",(owner,))
                asyncio.run(attempt('DENY_revoked',403))
                db.execute("UPDATE profiles SET subscription_type='professional',subscription_expires_at=now()-interval '1 day' WHERE id=%s",(owner,))
                asyncio.run(attempt('DENY_expired',403))
                db.execute("UPDATE profiles SET subscription_expires_at=NULL WHERE id=%s",(owner,))
                db.execute("UPDATE feature_registry SET aktivno=false WHERE feature_key='multi_agent'")
                asyncio.run(attempt('DENY_disabled',503))
                db.execute("UPDATE feature_registry SET aktivno=true WHERE feature_key='multi_agent'")
                asyncio.run(attempt('GREEN_restored',200))
            result['network']=dict(network)
            assert network['unexpected_outbound_attempts']==0
            result['status']='PASS_NATIVE_CAUSE_ONLY'
    finally:
        result['cleanup']=cluster.cleanup();os.environ.clear();os.environ.update(old)
        (folder/'manifest.json').write_text(json.dumps(result,indent=2,default=str)+'\n')
    print(json.dumps({'status':result['status'],'manifest':str(folder/'manifest.json'),'checks':result['checks'],'cleanup':result['cleanup']},default=str))
    return result['status']=='PASS_NATIVE_CAUSE_ONLY'

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True)
    raise SystemExit(0 if run(p.parse_args().output) else 1)

