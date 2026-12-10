"""Real GoTrue identities + PostgREST roles + Storage HTTP in existing lab.

Setup operator is explicitly privileged. Neither office child inherits it.
Only safe aggregate evidence is exported, never private config/log/body.
"""
import hashlib
import base64
import hmac
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import httpx
import psycopg
from psycopg import sql
from supabase import create_client,ClientOptions
from scripts.beni_office_lab.resources import ROOT,seed,register_and_issue,actor_assertions
from scripts.beni_office_lab.pg_rpc import PgRpc
from scripts.beni_office_lab.ipc import readline


def jwt_key(secret,role,expires_at=None):
    """LAB-issued machine role credential, never a fabricated user login."""
    enc=lambda x:base64.urlsafe_b64encode(json.dumps(x,separators=(',',':')).encode()).rstrip(b'=')
    raw=enc({'alg':'HS256','typ':'JWT'})+b'.'+enc({'role':role,'iss':'supabase','exp':int(time.time())+3600 if expires_at is None else expires_at})
    return (raw+b'.'+base64.urlsafe_b64encode(hmac.new(secret.encode(),raw,hashlib.sha256).digest()).rstrip(b'=')).decode()


def run():
    assert os.environ['R13_CI_LAB']=='1' and os.environ['SUPABASE_URL']=='http://api-gw:8000'
    base=os.environ['SUPABASE_URL'];anon=os.environ['SUPABASE_ANON_KEY'];admin_key=os.environ['SUPABASE_SERVICE_KEY']
    db={'host':'db','dbname':'postgres','user':'postgres','password':os.environ['R13_LAB_DB_PASSWORD'],'connect_timeout':5}
    users={};sessions={};login_count=0
    for label in ('A','B','member'):
        email=secrets.token_hex(12)+'@example.invalid';password=secrets.token_urlsafe(24)+'Aa1!'
        r=httpx.post(base+'/auth/v1/admin/users',headers={'apikey':admin_key,'Authorization':'Bearer '+admin_key},json={'email':email,'password':password,'email_confirm':True},timeout=15)
        assert r.status_code in (200,201),'AUTH_SETUP_STATUS_'+str(r.status_code)
        uid=r.json()['id'];r=httpx.post(base+'/auth/v1/token?grant_type=password',headers={'apikey':anon},json={'email':email,'password':password},timeout=15)
        assert r.status_code==200 and r.json()['user']['id']==uid,'AUTH_LOGIN_FAILED'
        users[label]=uid;sessions[label]=r.json();login_count+=1
    with psycopg.connect(**db,autocommit=True) as c:
        rows=seed(c,db,users)
        for row in rows.values():
            for kind in ('control','worker'):
                role=row[kind]['role']
                # Supported custom-role entry point. Do not modify membership
                # of the reserved Storage administrator (not an app identity).
                # https://supabase.com/docs/guides/storage/schema/custom-roles
                c.execute(sql.SQL('GRANT {} TO authenticator').format(sql.Identifier(role)))
        for label,row in rows.items():
            row['initial_mandate']=register_and_issue(PgRpc(row['control']['database']),row,row.get('member_id'))
            r=httpx.post(base+'/storage/v1/object/intake-dokumenti/'+row['path'],headers={'apikey':admin_key,'Authorization':'Bearer '+admin_key,'Content-Type':'application/octet-stream'},content=row['content'],timeout=15)
            assert r.status_code in (200,201),'STORAGE_SETUP_STATUS_'+str(r.status_code)
        a=rows['A']
        PgRpc(a['control']['database']).rpc('beni_office_resource',{'action':'register','a':{
            'id':a['second_job_id'],'actor_id':a['actor_id'],'matter_id':a['second_matter_id'],'classification':'SYNTHETIC'}}).execute()
        r=httpx.post(base+'/storage/v1/object/intake-dokumenti/'+rows['A']['second_path'],headers={'apikey':admin_key,'Authorization':'Bearer '+admin_key,'Content-Type':'application/octet-stream'},content=b'EXCLUDED SYNTHETIC TEST-02',timeout=15)
        assert r.status_code in (200,201),'EXCLUDED_STORAGE_FIXTURE_FAILED'
        c.execute("NOTIFY pgrst,'reload schema'")
        # Readiness retries only: schema cache reload, never the acceptance calls.
        scoped=jwt_key(os.environ['SUPABASE_JWT_SECRET'],rows['A']['worker']['role'])
        end=time.monotonic()+20
        while True:
            # The historical service_role deliberately has no EXECUTE on the
            # new RPC. It cannot be the oracle for its OpenAPI visibility.
            r=httpx.post(base+'/rest/v1/rpc/beni_office_resource',headers={'apikey':anon,'Authorization':'Bearer '+scoped},json={'action':'identity','a':{}},timeout=5)
            if r.status_code==200 and r.json().get('instance_id')==rows['A']['instance_id']:break
            assert time.monotonic()<end,'REST_SCHEMA_NOT_READY'
            time.sleep(.2)
    # Issuing infrastructure role JWTs is LAB SETUP, not a fake user login.
    # The signing secret is deliberately unavailable in both child environments.
    children=[];proof={}
    try:
        with TemporaryDirectory(prefix='s02-scope-',dir='/tmp') as temp:
            for label,row in rows.items():
                other=rows['B' if label=='A' else 'A']
                def safe(r):
                    names=('instance_id','office_id','actor_id','matter_id','job_id','path','member_id','second_matter_id','second_path')
                    return {**{k:r[k] for k in names if k in r},'content_sha256':hashlib.sha256(r['content']).hexdigest(),'synthetic_marker_b64':base64.b64encode(r['content']).decode()}
                config={'url':base,'anon':anon,'token':jwt_key(os.environ['SUPABASE_JWT_SECRET'],row['worker']['role']),
                        'instance_id':row['instance_id'],'office_id':row['office_id'],'row':safe(row),'other':safe(other)}
                path=Path(temp)/(label+'.json');path.write_text(json.dumps(config));path.chmod(0o600)
                env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED') if k in os.environ}
                p=subprocess.Popen([sys.executable,'-u','-m','scripts.beni_office_lab.resource_probe',str(path)],env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
                children.append((label,p));assert json.loads(readline(p))=={'ready':True},'SCOPED_PROCESS_START'
            assert all(p.poll() is None for _,p in children) and len({p.pid for _,p in children})==2
            for _,p in children:p.stdin.write('go\n');p.stdin.flush()
            for label,p in children:
                stdout,stderr=p.communicate(timeout=40)
                if p.returncode:
                    for line in stderr.splitlines():
                        if line.startswith('S02_PROBE_FAILURE '):print(line,flush=True)
                    raise RuntimeError('SCOPED_RESOURCE_PROBE_FAILED_'+label)
                result=json.loads(stdout);assert result['outcome']=='PASS';proof[label]=result
    finally:
        for _,p in children:
            if p.poll() is None:p.terminate()
            p.wait(timeout=10)
    resources={'criterion':'S02-04','outcome':'PASS','real_auth_logins':login_count,'simultaneous_scoped_processes':2,
            'services':['GoTrue','PostgreSQL','PostgREST','Storage HTTP'],'instances':proof,
            'worker_environment':'one role token + anon API key; no setup/service key/signing secret/other office key',
            'cloud_configuration':'NOT_VERIFIED','fixture':'synthetic','historical_R13_4':'NOT_CLAIMED'}
    print('S02_PHASE_RESULT '+json.dumps(resources),flush=True)
    from scripts.beni_office_lab.delegation_qualification import qualify as qualify_delegation
    from scripts.beni_office_lab.isolation_observer import content_observation,denied_observation
    def delegation_storage(row,allowed):
        response=httpx.get(base+'/storage/v1/object/intake-dokumenti/'+row['path'],headers={
            'apikey':anon,'Authorization':'Bearer '+jwt_key(os.environ['SUPABASE_JWT_SECRET'],row['worker']['role'])},timeout=15)
        if allowed:
            assert response.status_code==200 and response.content==row['content'],'DELEGATE_STORAGE_POSITIVE'
            measured=content_observation(response.content,[row['content']])
        else:measured=denied_observation(response.status_code,response.content,[row['content']])
        return {'storage_status':response.status_code,'http_response_bytes':measured['response_bytes'],'source_marker_bytes':measured['foreign_content_bytes']}
    with psycopg.connect(**db,autocommit=True) as c:delegation=qualify_delegation(c,rows,delegation_storage)
    print('S02_PHASE_RESULT '+json.dumps(delegation),flush=True)
    from shared.office_mandates import OfficeMandates
    for row in rows.values():OfficeMandates(PgRpc(row['control']['database'])).revoke(row['initial_mandate']['id'],1)
    if os.environ.get('VINDEX_S09_ARCHIVE_MODE') in ('A','B'):
        from tests.s09_legacy_service import qualify as qualify_archive
        with psycopg.connect(**db,autocommit=True) as c:
            for session in sessions.values():
                c.execute("INSERT INTO profiles(id,subscription_type) VALUES(%s,'enterprise') ON CONFLICT(id) DO UPDATE SET subscription_type='enterprise'",(session['user']['id'],))
            return qualify_archive(c,db,rows,sessions,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key)
    if os.environ.get('VINDEX_S08_QUALIFICATION')=='1':
        from tests.s08_archive_service import qualify as qualify_s08
        with psycopg.connect(**db,autocommit=True) as c:
            for session in sessions.values():
                c.execute("INSERT INTO profiles(id,subscription_type) VALUES(%s,'enterprise') ON CONFLICT(id) DO UPDATE SET subscription_type='enterprise'",(session['user']['id'],))
            previous=qualify_s08(c,db,rows,sessions,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key)
            if os.environ.get('VINDEX_S09_QUALIFICATION')=='1':
                from tests.s09_archive_service import qualify as qualify_s09
                result=qualify_s09(c,db,rows,sessions,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key)
                from scripts.beni_office_lab.whole_qualification import qualify as recovery
                result['recovery']=recovery(c,db,rows,sessions,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key,s03=True)
                return result
            return previous
    if os.environ.get('VINDEX_S06_QUALIFICATION')=='1':
        from tests.s06_reply_service import qualify as qualify_s06
        with psycopg.connect(**db,autocommit=True) as c:
            for session in sessions.values():
                c.execute("INSERT INTO profiles(id,subscription_type) VALUES(%s,'enterprise') ON CONFLICT(id) DO UPDATE SET subscription_type='enterprise'",(session['user']['id'],))
            return qualify_s06(c,db,rows,sessions,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key)
    if os.environ.get('VINDEX_S04_QUALIFICATION')=='1':
        from scripts.beni_office_lab.s04_qualification import qualify as qualify_s04
        with psycopg.connect(**db,autocommit=True) as c:
            for session in sessions.values():
                c.execute("INSERT INTO profiles(id,subscription_type) VALUES(%s,'enterprise') ON CONFLICT(id) DO UPDATE SET subscription_type='enterprise'",(session['user']['id'],))
            prior=qualify_s04(c,db,rows,sessions,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key)
            if os.environ.get('VINDEX_S05_QUALIFICATION')=='1':
                print('S05_PHASE_RESULT '+json.dumps({'criterion':'S05_S04_REUSED','outcome':prior['outcome']}),flush=True)
                from scripts.beni_office_lab.s05_service_qualification import qualify as qualify_s05
                return qualify_s05(c,db,rows,sessions,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key)
            return prior
    if os.environ.get('VINDEX_S03_QUALIFICATION')=='1':
        from scripts.beni_office_lab.whole_qualification import qualify as qualify_s03
        with psycopg.connect(**db,autocommit=True) as c:
            # Same synthetic normal-user profile fixture as control_qualification;
            # never bypass get_current_user or PermissionService in the API.
            for session in sessions.values():
                c.execute("INSERT INTO profiles(id,subscription_type) VALUES(%s,'enterprise') ON CONFLICT(id) DO UPDATE SET subscription_type='enterprise'",(session['user']['id'],))
            return qualify_s03(c,db,rows,sessions,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key,s03=True)
    from scripts.beni_office_lab.control_qualification import qualify
    with psycopg.connect(**db,autocommit=True) as c:controls=qualify(c,rows,sessions,anon,os.environ['SUPABASE_JWT_SECRET'])
    print('S02_PHASE_RESULT '+json.dumps(controls),flush=True)
    from scripts.beni_office_lab.expiry_qualification import qualify as qualify_expiry
    with psycopg.connect(**db,autocommit=True) as c:expiry=qualify_expiry(c,rows,sessions,anon,os.environ['SUPABASE_JWT_SECRET'])
    print('S02_PHASE_RESULT '+json.dumps(expiry),flush=True)
    from scripts.beni_office_lab.content_qualification import qualify as qualify_content
    with psycopg.connect(**db,autocommit=True) as c:content=qualify_content(c,db,rows,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key)
    print('S02_PHASE_RESULT '+json.dumps(content),flush=True)
    from scripts.beni_office_lab.queue_qualification import exercise
    with TemporaryDirectory(prefix='s02-queue-',dir='/tmp') as temp,psycopg.connect(**db,autocommit=True) as c:
        queue=exercise(c,db,rows,Path(temp),{'url':base,'anon':anon,
            'tokens':{label:{kind:jwt_key(os.environ['SUPABASE_JWT_SECRET'],row[kind]['role']) for kind in ('control','worker')} for label,row in rows.items()}})
    print('S02_PHASE_RESULT '+json.dumps(queue),flush=True)
    from scripts.beni_office_lab.payload_qualification import qualify as qualify_payload
    with psycopg.connect(**db,autocommit=True) as c:payload=qualify_payload(c,db,rows,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key)
    print('S02_PHASE_RESULT '+json.dumps(payload),flush=True)
    from scripts.beni_office_lab.model_qualification import qualify as qualify_model
    with psycopg.connect(**db,autocommit=True) as c:model=qualify_model(c,db,rows,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key)
    print('S02_PHASE_RESULT '+json.dumps(model),flush=True)
    from scripts.beni_office_lab.transfer_crash_qualification import qualify as qualify_crash
    with psycopg.connect(**db,autocommit=True) as c:crash=qualify_crash(c,db,rows,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key,expect_red=False)
    print('S02_PHASE_RESULT '+json.dumps(crash),flush=True)
    from scripts.beni_office_lab.transfer_boundary_qualification import qualify as qualify_transfer
    with psycopg.connect(**db,autocommit=True) as c:transfer=qualify_transfer(c,db,rows,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key)
    print('S02_PHASE_RESULT '+json.dumps(transfer),flush=True)
    from scripts.beni_office_lab.whole_qualification import qualify as qualify_whole
    with psycopg.connect(**db,autocommit=True) as c:whole=qualify_whole(c,db,rows,sessions,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key)
    print('S02_PHASE_RESULT '+json.dumps(whole),flush=True)
    from scripts.beni_office_lab.entrypoint_qualification import qualify as qualify_entrypoint
    with psycopg.connect(**db,autocommit=True) as c:entrypoint=qualify_entrypoint(c,db,rows,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key)
    print('S02_PHASE_RESULT '+json.dumps(entrypoint),flush=True)
    from scripts.beni_office_lab.cloud_qualification import qualify as qualify_cloud
    with psycopg.connect(**db,autocommit=True) as c:cloud=qualify_cloud(c,db,rows,anon,os.environ['SUPABASE_JWT_SECRET'],admin_key)
    print('S02_PHASE_RESULT '+json.dumps(cloud),flush=True)
    return {'criterion':'S02-04+05+06+07+08+09+10+11','outcome':'PASS','resources':resources,'controls':controls,'content':content,'queue':queue,'payload':payload,'model':model,'crash':crash,'transfer':transfer,'whole':whole,'entrypoint':entrypoint,'cloud_policy_transport':cloud}


if __name__=='__main__':
    try:print('S02_SERVICE_RESULT '+json.dumps(run()),flush=True)
    except Exception as exc:
        import traceback
        import re
        frames=[{'file':Path(f.filename).name,'line':f.lineno,'function':f.name} for f in traceback.extract_tb(exc.__traceback__) if 'beni_office_lab' in f.filename or Path(f.filename).name in ('s08_archive_service.py','s09_legacy_service.py','s09_legacy_transports.py')]
        reason=str(exc) if re.fullmatch(r'[A-Z][A-Z0-9_]{1,70}',str(exc)) else None
        print('S02_SERVICE_FAILURE '+json.dumps({'type':type(exc).__name__,'sqlstate':getattr(exc,'sqlstate',None),'controlled_reason':reason,'frames':frames}),flush=True)
        raise SystemExit(1)
