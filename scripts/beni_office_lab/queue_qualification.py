"""S02-07 actual processes/LOGIN/CAS, externally read queue effects.

This qualifies queue ownership/admission only. It never claims that a parser,
OCR/model or lawyer result ran: that is the dependent08/11 proof.
"""
import argparse
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from uuid import uuid4,UUID
import psycopg
from psycopg import sql
from scripts.beni_office_lab.cluster import cluster
from scripts.beni_office_lab.resources import ROOT,native_baseline,seed
from scripts.beni_office_lab.pg_rpc import PgRpc
from scripts.beni_office_lab.ipc import readline
from shared.office_instance import OfficeInstance
from shared.office_queue import OfficeQueue
from shared.office_mandates import OfficeMandates


def exercise(admin,db,rows,temp,service=None):
    children=[];proof={'criterion':'S02-07','worker_payload':'NOT_CLAIMED_08_NEXT','cloud_configuration':'NOT_VERIFIED'}
    os.environ['VINDEX_BENI_OFFICE_ENABLED']='1'
    def control_client(label):
        if service is None:return PgRpc(rows[label]['control']['database'])
        from supabase import create_client,ClientOptions
        return create_client(service['url'],service['anon'],options=ClientOptions(headers={'Authorization':'Bearer '+service['tokens'][label]['control']},persist_session=False,auto_refresh_token=False))
    def worker_config(label):
        if service is None:return {'database':rows[label]['worker']['database']}
        return {k:service[k] for k in ('url','anon')}|{'token':service['tokens'][label]['worker']}
    try:
        inputs={};controls={}
        for label in ('B','A'):  # B is genuinely older than A.
            row=rows[label];client=control_client(label);controls[label]=OfficeQueue(OfficeInstance.bind(client,row['instance_id'],row['office_id'],'control'))
            if service is not None:
                inputs[label]=row['queue_input'];continue
            actor=row.get('member_id',row['actor_id']);source=str(uuid4());event=str(uuid4())
            data={'source_id':source,'event_id':event,'actor_id':actor,'matter_id':row['matter_id'],
                  'content_sha256':'0'*64,'storage_path':'beni-office/'+row['instance_id']+'/'+str(uuid4()),'classification':'SYNTHETIC'}
            first=controls[label].receive(data);assert first['source_id']==source and first['state']=='received'
            assert controls[label].receive(data)==first
            m=OfficeMandates(client).issue(id=str(uuid4()),actor_id=actor,matter_id=row['matter_id'],source_id=source,purpose='document_preparation',classification='SYNTHETIC',policy={
                'operations':['source_metadata'],'destinations':{'source_metadata':'http://127.0.0.1:20001'},
                'expires_at':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()})
            inputs[label]={'source_id':source,'actor_id':actor,'mandate':m,'data':data}
        def spawn(label,seconds=300):
            row=rows[label];path=temp/(label+'-'+secrets.token_hex(3)+'.json')
            path.write_text(json.dumps({**worker_config(label),'instance_id':row['instance_id'],'office_id':row['office_id'],'lease_seconds':seconds}));path.chmod(0o600)
            p=subprocess.Popen([sys.executable,'-u','-m','scripts.beni_office_lab.queue_probe',str(path)],cwd=ROOT,
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,
                env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED','SYSTEMROOT','WINDIR','TEMP','TMP','PYTHONUTF8') if k in os.environ})
            children.append(p);assert json.loads(readline(p))=={'ready':True};return p
        def command(p,action,**args):
            p.stdin.write(json.dumps({'action':action,**args})+'\n');p.stdin.flush();return json.loads(readline(p))
        def snap(label):
            return admin.execute('SELECT j.status,j.attempts,j.claimed_at,j.next_retry_at,s.lease_role,s.lease_revision,s.lease_until,s.admitted_revision FROM intake_jobs j JOIN beni_processing_sources s ON s.id=j.id WHERE j.id=%s',(inputs[label]['source_id'],)).fetchone()
        a,b=spawn('A'),spawn('B',1)
        assert a.poll() is None and b.poll() is None and a.pid!=b.pid
        if service is None:assert command(a,'claim')=={'ok':True,'result':None}  # issue alone never activates a job.
        for label in ('A','B'):
            value=inputs[label];args=(value['source_id'],value['mandate']['id'],1,value['actor_id'])
            result=controls[label].admit(*args);assert result==controls[label].admit(*args)
        # Existing ordinary queue behavior remains reachable. The legacy
        # broad role must skip all protected jobs despite B being older.
        legacy_password=secrets.token_urlsafe(24)
        if service is None:
            admin.execute(sql.SQL('ALTER ROLE service_role LOGIN PASSWORD {}').format(sql.Literal(legacy_password)))
            admin.execute('GRANT SELECT,UPDATE ON intake_jobs TO service_role')
        else:legacy_password=db['password']
        ordinary=str(uuid4());admin.execute("INSERT INTO intake_jobs(id,content_sha256,storage_path,uploaded_by) VALUES(%s,%s,'legacy-object','legacy')",(ordinary,'f'*64))
        with psycopg.connect(**({**db,'user':'service_role','password':legacy_password} if service is None else db)) as old:
            if service is not None:old.execute('SET ROLE service_role')
            selected=old.execute("SELECT id FROM claim_intake_job('received','preprocessing')").fetchall();assert selected==[(UUID(ordinary),)]
            old.commit()
            before=snap('B')
            try:old.execute('UPDATE intake_jobs SET attempts=attempts+1 WHERE id=%s',(inputs['B']['source_id'],))
            except psycopg.errors.InsufficientPrivilege:old.rollback()
            else:raise AssertionError('Legacy role changed protected job')
            assert snap('B')==before
        b_lease=command(b,'claim')['result'];assert b_lease['source_id']==inputs['B']['source_id']
        before=snap('B')
        assert command(a,'reap')=={'ok':True,'result':0}
        # Two live same-office processes race on the real atomic claim. One
        # wins; the other must see no second executable copy.
        contender=spawn('A')
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        barrier=Barrier(2)
        def race(p):barrier.wait(timeout=5);return p,command(p,'claim')['result']
        with ThreadPoolExecutor(2) as pool:
            futures=[pool.submit(race,p) for p in (a,contender)]
            results=[f.result(timeout=15) for f in futures]
        winners=[(p,value) for p,value in results if value is not None]
        assert len(winners)==1
        a,a_lease=winners[0];assert a_lease['source_id']==inputs['A']['source_id']
        assert command(a,'finish',lease=a_lease)['result']['state']=='awaiting_review'
        assert command(a,'finish',lease=a_lease)['result']['state']=='awaiting_review'
        assert command(a,'finish',lease=b_lease)=={'ok':False,'code':'42501'}
        assert snap('B')==before
        # A new B process reads the persisted admission and reaps only its
        # expired lease. No browser or old process memory is required.
        fresh=spawn('B')
        admin.execute('SELECT pg_sleep_until(%s)',(b_lease['lease_until'],))
        assert command(a,'reap')=={'ok':True,'result':0}
        assert command(fresh,'reap')=={'ok':True,'result':1}
        stale=command(b,'finish',lease=b_lease);assert stale=={'ok':False,'code':'PT409'}
        state=snap('B');assert state[0]=='received' and state[1]==1 and state[3] is not None
        assert command(fresh,'claim')=={'ok':True,'result':None}  # persisted backoff, not reset by restart
        admin.execute('SELECT pg_sleep_until(%s)',(state[3],))
        current=command(fresh,'claim')['result'];assert current['source_id']==b_lease['source_id'] and current['lease_revision']>b_lease['lease_revision']
        assert command(b,'finish',lease=b_lease)=={'ok':False,'code':'PT409'}
        assert command(fresh,'finish',lease=current)['result']['state']=='awaiting_review'
        before=snap('B');assert command(fresh,'disable')=={'ok':False,'code':'OFFICE_DISABLED'};assert snap('B')==before
        assert admin.execute("SELECT count(*) FROM intake_audit_log WHERE intake_job_id=%s AND event_type='office_finish'",(inputs['A']['source_id'],)).fetchone()[0]==1
        proof.update(outcome='PASS',simultaneous_office_processes=2,fresh_same_office_process=True,issue_only_claim=None,
            legacy_claim='ordinary_only',legacy_protected_update='42501',foreign_changes_by_A=0,
            A_state=snap('A')[0],B_state=snap('B')[0],B_attempts=snap('B')[1],stale_finish='PT409',finish_replay_audit_rows=1,
            same_office_concurrent_claim_winners=1,backoff_persisted=True,disabled_claim='OFFICE_DISABLED',lease_seconds={'default':300,'expiry_test_only':1})
    finally:
        for p in children:
            if p.poll() is None:p.terminate()
            p.wait(timeout=10)
    return {**proof,'cleanup':True}


def qualify(runtime):
    with cluster(runtime) as (admin,db,temp):
        native_baseline(admin)
        password=secrets.token_urlsafe(24)
        admin.execute(sql.SQL('CREATE ROLE s02_queue_operator LOGIN CREATEROLE BYPASSRLS PASSWORD {}').format(sql.Literal(password)))
        admin.execute('GRANT USAGE,CREATE ON SCHEMA public,storage TO s02_queue_operator; GRANT USAGE ON SCHEMA auth TO s02_queue_operator; GRANT SELECT ON ALL TABLES IN SCHEMA public TO s02_queue_operator')
        admin.execute('ALTER SCHEMA public OWNER TO s02_queue_operator; ALTER SCHEMA storage OWNER TO s02_queue_operator')
        for schema,table in [('public','intake_jobs'),('public','intake_audit_log'),('storage','objects'),('storage','buckets')]:
            admin.execute(sql.SQL('ALTER TABLE {}.{} OWNER TO s02_queue_operator').format(sql.Identifier(schema),sql.Identifier(table)))
        admin.execute('ALTER FUNCTION claim_intake_job(text,text) OWNER TO s02_queue_operator')
        with psycopg.connect(**{**db,'user':'s02_queue_operator','password':password},autocommit=True) as operator:
            for name in ['156_beni_office_mandates.sql','157_beni_office_resources.sql','158_beni_office_controls.sql','159_beni_office_operation_guard.sql','160_beni_office_intake_queue.sql']:
                operator.execute((ROOT/'migrations'/name).read_text(encoding='utf-8'))
            assert operator.execute("SELECT rolsuper FROM pg_roles WHERE rolname=current_user").fetchone()[0] is False
        users={k:str(uuid4()) for k in ('A','B','member')}
        for uid in users.values():admin.execute('INSERT INTO auth.users VALUES(%s)',(uid,))
        # Fixture creation only, not a release/application grant. Revoke
        # before any tested worker/control operation.
        admin.execute('GRANT INSERT ON kancelarije,predmeti,kancelarija_clanovi,predmet_delegiranja TO s02_queue_operator')
        admin.execute('SET ROLE s02_queue_operator')
        rows=seed(admin,db,users)
        admin.execute('RESET ROLE')
        admin.execute('REVOKE INSERT ON kancelarije,predmeti,kancelarija_clanovi,predmet_delegiranja FROM s02_queue_operator')
        return exercise(admin,db,rows,temp)|{'schema_operator_superuser':False}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True);a=p.parse_args()
    result=qualify(a.runtime);Path(a.evidence).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'criterion':result['criterion'],'outcome':result['outcome'],'cleanup':True}))
