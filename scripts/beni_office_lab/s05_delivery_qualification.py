"""Native scoped PostgreSQL delivery leases; no push/Auth/browser claim."""
import argparse
import asyncio
import base64
from datetime import datetime,timedelta,timezone
import json
import multiprocessing
import os
from pathlib import Path
from uuid import uuid4
import psycopg
from scripts.beni_office_lab.cluster import cluster
from scripts.beni_office_lab.release_qualification import baseline
from scripts.beni_office_lab.release_schema import package
from scripts.beni_office_lab.resources import ROOT,seed
from scripts.beni_office_lab.s05_notice_qualification import call as notice
from scripts.beni_office_lab.pg_rpc import PgRpc
from shared.office_instance import OfficeInstance
from shared.office_notice_delivery import NoticeDelivery,OfficeNoticeDeliveries,Outcome,TransportResult


def call(config,action,args):
    with psycopg.connect(**config) as c:
        return c.execute('SELECT public.beni_office_notice_delivery(%s,%s::jsonb)',(action,json.dumps(args))).fetchone()[0]


def contender(config,pipe):
    try:
        pipe.send('ready');assert pipe.recv()=='claim'
        pipe.send(call(config,'claim',{}))
    finally:pipe.close()


def qualify(runtime):
    proof={}
    with cluster(runtime) as (c,db,_):
        baseline(c)
        for item in package():c.execute(item['sql'])
        source=(ROOT/'migrations/057_active_orphaned_tables.sql').read_text(encoding='utf-8')
        start=source.index('CREATE TABLE IF NOT EXISTS public.push_subscriptions (')
        c.execute(source[start:source.index('CREATE TABLE IF NOT EXISTS public.uploaded_documents (',start)])
        for name in ('s05_notice_proposal.sql','s05_delivery_proposal.sql'):
            c.execute((ROOT/'scripts/beni_office_lab'/name).read_text(encoding='utf-8'))
        users={k:str(uuid4()) for k in ('A','B','member')}
        for uid in users.values():c.execute('INSERT INTO auth.users VALUES(%s)',(uid,))
        rows=seed(c,db,users);a=rows['A'];ac=a['control']['database'];bc=rows['B']['control']['database']
        for row in rows.values():
            c.execute("INSERT INTO beni_processing_sources(id,instance_id,actor_id,matter_id,storage_path,classification,purpose,content_sha256) SELECT id,%s,%s,%s,storage_path,'SYNTHETIC','document_preparation',content_sha256 FROM intake_jobs WHERE id=%s",
                      (row['instance_id'],row['actor_id'],row['matter_id'],row['job_id']))
        sid=str(uuid4())
        c.execute("INSERT INTO push_subscriptions(id,user_id,endpoint,p256dh,auth) VALUES(%s,%s,'https://web.push.apple.com/SYNTHETIC','SYNTHETIC_P256DH','SYNTHETIC_AUTH')",(sid,a['actor_id']))
        args={'actor_id':a['actor_id'],'matter_id':a['matter_id'],'subscription_id':sid,
              'request_id':str(uuid4()),
              'expires_at':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()}
        device=call(ac,'enroll',args)
        assert call(ac,'enroll',args)==device
        try:call(bc,'enroll',args)
        except psycopg.errors.InsufficientPrivilege:pass
        else:raise AssertionError('FOREIGN_DEVICE_ADMITTED')
        proof['device_owner']='OWN_ENROLL_FOREIGN_DENIED'
        initial_notice=notice(ac,'reconcile',{'source_id':a['job_id']});call(ac,'plan',{});call(ac,'plan',{})
        assert c.execute('SELECT count(*) FROM beni_office_notice_deliveries').fetchone()[0]==1
        proof['planning']='ONE_LOGICAL_DELIVERY'
        ctx=multiprocessing.get_context('spawn');workers=[];pipes=[]
        try:
            for _ in range(2):
                parent,child=ctx.Pipe();p=ctx.Process(target=contender,args=(ac,child));p.start();child.close()
                workers.append(p);pipes.append(parent)
            for pipe in pipes:assert pipe.poll(15) and pipe.recv()=='ready'
            for pipe in pipes:pipe.send('claim')
            results=[]
            for pipe in pipes:assert pipe.poll(15);results.append(pipe.recv())
            for p in workers:p.join(10);assert p.exitcode==0
        finally:
            for p in workers:
                if p.is_alive():p.terminate();p.join(10)
            for pipe in pipes:pipe.close()
        leases=[v for v in results if v is not None];assert len(leases)==1
        lease=leases[0];key={k:lease[k] for k in ('id','generation')}
        proof['two_processes']='ONE_CURRENT_CLAIM'
        # Deterministic DB-time expiry, no sleeping, under the LAB operator.
        c.execute("UPDATE beni_office_notice_deliveries SET lease_until=clock_timestamp()-interval '1 second' WHERE id=%s",(lease['id'],))
        try:call(ac,'begin',key)
        except psycopg.errors.RaiseException as exc:assert exc.sqlstate=='PT409'
        except psycopg.Error as exc:assert exc.sqlstate=='PT409'
        else:raise AssertionError('EXPIRED_OWNER_BEGAN')
        replacement=call(ac,'claim',{});assert replacement['generation']>lease['generation']
        try:call(ac,'begin',key)
        except psycopg.Error as exc:assert exc.sqlstate=='PT409'
        else:raise AssertionError('OLD_GENERATION_BEGAN')
        proof['fencing']='EXPIRED_AND_REPLACED_ATTEMPT_DENIED'
        key={k:replacement[k] for k in ('id','generation')}
        target=call(ac,'begin',key);assert target['endpoint']=='https://web.push.apple.com/SYNTHETIC'
        c.execute("UPDATE beni_office_notice_deliveries SET lease_until=clock_timestamp()-interval '1 second' WHERE id=%s",(lease['id'],))
        assert call(ac,'claim',{}) is None
        assert call(ac,'readback',key)=='unknown'
        assert call(ac,'claim',{}) is None
        proof['crashed_in_flight']='UNKNOWN_NO_RECLAIM'
        status=call(ac,'status',{'notice_id':initial_notice['id'],'actor_id':a['actor_id']})
        assert status['deliveries']==[{'device_id':device['id'],'state':'unknown','device_active':True}]
        assert call(bc,'status',{'notice_id':initial_notice['id'],'actor_id':a['actor_id']}) is None
        assert call(ac,'status',{'notice_id':initial_notice['id'],'actor_id':a['member_id']}) is None
        proof['status_readback']='OWN_UNKNOWN_STATE_NO_FOREIGN_DEVICE_OR_KEYS'
        # A separate fresh device/notice delivery proves the sender is not inert.
        sid2=str(uuid4())
        c.execute("INSERT INTO push_subscriptions(id,user_id,endpoint,p256dh,auth) VALUES(%s,%s,'https://web.push.apple.com/CONTROL','SYNTHETIC_P256DH','SYNTHETIC_AUTH')",(sid2,a['actor_id']))
        second=call(ac,'enroll',{**args,'subscription_id':sid2,'request_id':str(uuid4())});call(ac,'plan',{})
        live=call(ac,'claim',{});key2={k:live[k] for k in ('id','generation')}
        call(ac,'revoke',{'id':second['id'],'actor_id':a['actor_id']})
        assert call(ac,'begin',key2) is None and call(ac,'readback',key2)=='blocked'
        proof['consent_revoked']='BLOCKED_BEFORE_TARGET_RETURN'
        def another_device():
            sid=str(uuid4())
            c.execute("INSERT INTO push_subscriptions(id,user_id,endpoint,p256dh,auth) VALUES(%s,%s,%s,'SYNTHETIC_P256DH','SYNTHETIC_AUTH')",
                      (sid,a['actor_id'],'https://web.push.apple.com/'+sid))
            return call(ac,'enroll',{**args,'subscription_id':sid,'request_id':str(uuid4())})
        another_device()
        for name in ('VINDEX_BENI_OFFICE_ENABLED','VINDEX_BENI_OFFICE_NOTICES_ENABLED','VINDEX_BENI_OFFICE_NOTICE_PUSH_ENABLED'):os.environ[name]='1'
        class LostComplete(PgRpc):
            def rpc(self,name,args):
                pending=super().rpc(name,args)
                if name!='beni_office_notice_delivery' or args['action']!='complete':return pending
                class Lost:
                    def execute(self):pending.execute();raise TimeoutError('SYNTHETIC_COMMIT_REPLY_LOST')
                return Lost()
        instance=OfficeInstance.bind(LostComplete(ac),a['instance_id'],a['office_id'],'control')
        sent=[]
        class Transport:
            async def send(self,target,payload):sent.append(payload);return TransportResult(Outcome.ACCEPTED)
        sender=NoticeDelivery(OfficeNoticeDeliveries(instance),Transport())
        assert asyncio.run(sender.tick())=={'state':'accepted'}
        assert asyncio.run(sender.tick())=={'state':'idle'} and len(sent)==1
        assert c.execute("SELECT count(*) FROM beni_office_notice_deliveries WHERE state='accepted'").fetchone()[0]==1
        proof['lost_complete_reply']='READBACK_ACCEPTED_ONE_LOCAL_SEND_NO_RESEND'
        another_device()
        instance=OfficeInstance.bind(PgRpc(ac),a['instance_id'],a['office_id'],'control')
        limited=[]
        class Limited:
            async def send(self,target,payload):limited.append(payload);return TransportResult(Outcome.RATE_LIMITED)
        sender=NoticeDelivery(OfficeNoticeDeliveries(instance),Limited())
        for i in range(3):
            assert asyncio.run(sender.tick())=={'state':'failed' if i==2 else 'ready'}
            c.execute("UPDATE beni_office_notice_deliveries SET next_at=clock_timestamp()-interval '1 second' WHERE state='ready'")
        assert asyncio.run(sender.tick())=={'state':'idle'} and len(limited)==3
        proof['rate_limit_budget']='THREE_LOCAL_ATTEMPTS_THEN_VISIBLE_FAILED'
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
        public=ec.derive_private_key(1,ec.SECP256R1()).public_key().public_bytes(Encoding.X962,PublicFormat.UncompressedPoint)
        subscription={'actor_id':a['actor_id'],'matter_id':a['matter_id'],'request_id':str(uuid4()),
            'endpoint':'https://web.push.apple.com/REGISTRATION','p256dh':base64.urlsafe_b64encode(public).decode().rstrip('='),
            'auth':base64.urlsafe_b64encode(b'SYNTHETIC_AUTH16').decode().rstrip('='),'expires_at':args['expires_at']}
        # 16-byte synthetic subscription secret, never a real device/key.
        subscription['auth']=base64.urlsafe_b64encode(b'0123456789abcdef').decode().rstrip('=')
        before_subs=c.execute('SELECT count(*) FROM push_subscriptions').fetchone()[0]
        try:call(ac,'subscribe',subscription)
        except psycopg.Error as exc:assert exc.sqlstate=='PT409'
        else:raise AssertionError('DEVICE_BUDGET_UNBOUNDED')
        assert c.execute('SELECT count(*) FROM push_subscriptions').fetchone()[0]==before_subs
        call(ac,'revoke',{'id':device['id'],'actor_id':a['actor_id']})
        registered=call(ac,'subscribe',subscription)
        assert call(ac,'subscribe',subscription)==registered
        call(ac,'revoke',{'id':registered['id'],'actor_id':a['actor_id']})
        assert call(ac,'subscribe',subscription)['active'] is False
        renewed=call(ac,'subscribe',{**subscription,'request_id':str(uuid4())})
        assert renewed['active'] and renewed['revision']==3
        assert call(ac,'subscribe',subscription)==renewed
        try:call(ac,'subscribe',{**subscription,'endpoint':'https://web.push.apple.com/DIFFERENT'})
        except psycopg.Error as exc:assert exc.sqlstate=='PT409'
        else:raise AssertionError('REGISTRATION_REQUEST_REBOUND')
        proof['registration_replay']='STABLE_ID_NO_REPLAY_RENEWAL_OR_REQUEST_REBIND'
        proof['device_budget']='FOURTH_ACTIVE_DEVICE_REJECTED_WITH_TRANSACTION_ROLLBACK'
        from scripts.beni_office_lab.resources import register_and_issue
        from shared.office_queue import OfficeQueue
        mandate=register_and_issue(PgRpc(ac),a)
        OfficeQueue(instance).admit(a['job_id'],mandate['id'],1,a['actor_id'])
        worker=OfficeInstance.bind(PgRpc(a['worker']['database']),a['instance_id'],a['office_id'],'worker')
        work=OfficeQueue(worker).claim();assert work is not None
        OfficeQueue(worker).fail(work,'SYNTHETIC_FAILURE',False)
        stopped=notice(ac,'reconcile',{'source_id':a['job_id']});assert stopped['reason']=='processing_stopped'
        call(ac,'plan',{});attention=call(ac,'claim',{})
        assert attention['notice_id']==stopped['id']
        proof['operational_attention']='CONFIRMED_FAILED_JOB_PRECEDES_NORMAL_RECEIPT_NO_LEGAL_URGENCY_CLAIM'
        qkey={k:attention[k] for k in ('id','generation')}
        assert call(ac,'quarantine',qkey)=='unknown'
        assert call(ac,'readback',qkey)=='unknown'
        next_claim=call(ac,'claim',{})
        assert next_claim is None or next_claim['id']!=attention['id']
        try:call(ac,'quarantine',{**qkey,'generation':qkey['generation']-1})
        except psycopg.Error as exc:assert exc.sqlstate=='PT409'
        else:raise AssertionError('STALE_QUARANTINE_ACCEPTED')
        proof['unconfirmed_commit_quarantine']='DURABLE_UNKNOWN_NO_RECLAIM_STALE_GENERATION_DENIED'
        for role in ('anon','authenticated','service_role','beni_office_control','beni_office_worker'):
            for table in ('beni_office_notice_devices','beni_office_notice_deliveries'):
                assert not c.execute('SELECT has_table_privilege(%s,%s,\'SELECT\')',(role,'public.'+table)).fetchone()[0]
        proof['acl']='NO_DIRECT_CALLER_TABLE_READ'
    return {'outcome':'PASS','checks':proof,'count':len(proof),'local_transport_double_calls':len(sent)+len(limited),'provider_calls':0,
            'scope':'Native PostgreSQL scoped LOGIN/process only; real Auth, API enrollment, transport and phone NOT_RUN'}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True);a=p.parse_args()
    try:result=qualify(a.runtime)
    except Exception as exc:
        Path(a.evidence).write_text(json.dumps({'outcome':'FAIL','type':type(exc).__name__,'sqlstate':getattr(exc,'sqlstate',None)},indent=2)+'\n',encoding='utf-8');raise
    Path(a.evidence).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(result))
