"""Native PG ledger contract. No Auth/browser/device/provider claim.

Every RPC opens a fresh scoped LOGIN connection. Setup alone is postgres.
The SQL proposal is never loaded by the application or production launcher.
"""
import argparse
import json
import os
import multiprocessing
from pathlib import Path
from uuid import uuid4
import psycopg
from scripts.beni_office_lab.cluster import cluster
from scripts.beni_office_lab.release_qualification import baseline
from scripts.beni_office_lab.release_schema import package
from scripts.beni_office_lab.resources import ROOT, seed
from scripts.beni_office_lab.pg_rpc import PgRpc
from shared.office_instance import OfficeInstance
from shared.office_notices import OfficeNotices


def child_scan(config,instance_id,office_id,pipe):
    """Fresh process, scoped credential via private IPC; never printed."""
    try:
        from shared.office_notice_reconciler import NoticeReconciler
        instance=OfficeInstance.bind(PgRpc(config),instance_id,office_id,'control')
        pipe.send({'count':NoticeReconciler(instance).tick()})
    except Exception as exc:pipe.send({'error_type':type(exc).__name__})
    finally:pipe.close()


def child_lost_notice_reply(config,source_id,instance_id,office_id,pipe):
    """Hold the application RPC reply after its real transaction committed."""
    try:
        class HoldingClient(PgRpc):
            def rpc(self,name,args):
                pending=super().rpc(name,args)
                if name!='beni_office_notice':return pending
                class Held:
                    def execute(self):
                        value=pending.execute()  # Real SQL transaction committed.
                        pipe.send({'boundary':'rpc_reply_held_after_commit'})
                        # Pipe polling does not leave a shared Event lock held
                        # when Windows terminates this waiter.
                        if pipe.poll(30):pipe.recv()
                        return value
                return Held()
        instance=OfficeInstance.bind(HoldingClient(config),instance_id,office_id,'control')
        OfficeNotices(instance).reconcile(source_id)
    finally:pipe.close()


def call(config, action, args):
    with psycopg.connect(**config) as c:
        return c.execute('SELECT public.beni_office_notice(%s,%s::jsonb)',
                         (action,json.dumps(args))).fetchone()[0]


def qualify(runtime, apply_proposal=True):
    checks={}
    with cluster(runtime) as (c,db,_):
        baseline(c)
        for item in package(): c.execute(item['sql'])
        users={k:str(uuid4()) for k in ('A','B','member')}
        for uid in users.values(): c.execute('INSERT INTO auth.users VALUES(%s)',(uid,))
        rows=seed(c,db,users)
        for row in rows.values():
            c.execute("INSERT INTO beni_processing_sources(id,instance_id,actor_id,matter_id,storage_path,classification,purpose,content_sha256) SELECT id,%s,%s,%s,storage_path,'SYNTHETIC','document_preparation',content_sha256 FROM intake_jobs WHERE id=%s",
                      (row['instance_id'],row['actor_id'],row['matter_id'],row['job_id']))
        if apply_proposal:
            c.execute((ROOT/'scripts/beni_office_lab/s05_notice_proposal.sql').read_text(encoding='utf-8'))
            c.execute((ROOT/'scripts/beni_office_lab/s05_watchdog_proposal.sql').read_text(encoding='utf-8'))
        a,b=rows['A'],rows['B']; ac=a['control']['database']; bc=b['control']['database']
        if apply_proposal:
            def watch(config,action):return PgRpc(config).rpc('beni_office_notice_watch',{'action':action}).execute().data
            assert all(v['state']=='unknown' for v in watch(ac,'status').values())
            seen=watch(ac,'pulse');assert seen['mailbox']['state']=='recent' and seen['intake']['state']=='unknown'
            assert watch(a['worker']['database'],'pulse')['intake']['state']=='recent'
            c.execute("UPDATE beni_office_notice_pulses SET last_cycle_at=clock_timestamp()-interval '301 seconds' WHERE instance_id=%s AND component='intake'",(a['instance_id'],))
            assert watch(ac,'status')['intake']['state']=='stale'
            assert all(v['state']=='unknown' for v in watch(bc,'status').values())
            checks['independent_activity_observer']='CONTROL_OBSERVES_WORKER_STALE_B_UNKNOWN_NO_SOURCE_FRESHNESS_CLAIM'
        before=c.execute('SELECT id,status,attempts FROM intake_jobs ORDER BY id').fetchall()
        if apply_proposal:
            for key in ('VINDEX_BENI_OFFICE_ENABLED','VINDEX_BENI_OFFICE_NOTICES_ENABLED'):os.environ[key]='1'
            ctx=multiprocessing.get_context('spawn');parent,child=ctx.Pipe(duplex=True)
            process=ctx.Process(target=child_lost_notice_reply,args=(ac,a['job_id'],a['instance_id'],a['office_id'],child))
            try:
                process.start();child.close()
                assert parent.poll(15) and parent.recv()=={'boundary':'rpc_reply_held_after_commit'}
                committed=c.execute('SELECT id FROM beni_office_notices WHERE source_id=%s',(a['job_id'],)).fetchall()
                assert len(committed)==1,'INDEPENDENT_OBSERVER_MISSING_COMMIT'
                process.terminate();process.join(10);assert not process.is_alive()
            finally:
                if process.is_alive():process.terminate();process.join(10)
                parent.close();child.close()
            checks['committed_notice_reply_lost']='INDEPENDENT_COMMIT_OBSERVED_PROCESS_TERMINATED'
        notice=call(ac,'reconcile',{'source_id':a['job_id']})
        if apply_proposal:assert notice['id']==str(committed[0][0])
        assert notice['reason']=='received' and notice['delivered'] is False
        # A fresh connection cannot rely on any process memory.
        again=call(ac,'reconcile',{'source_id':a['job_id']})
        assert again==notice
        assert c.execute('SELECT count(*) FROM beni_office_notices').fetchone()[0]==1
        checks['replay_fresh_connection']='SAME_ID_ONE_ROW'
        resolved=call(ac,'resolve',{'id':notice['id'],'actor_id':a['actor_id']})
        assert resolved['result']['source_id']==a['job_id']
        assert not resolved['result']['ready_for_review']
        checks['authoritative_received']='NOT_FALSE_READY'
        assert call(bc,'resolve',{'id':notice['id'],'actor_id':a['actor_id']}) is None
        assert call(bc,'reconcile',{'source_id':a['job_id']}) is None
        assert call(ac,'resolve',{'id':notice['id'],'actor_id':a['member_id']}) is None
        own_b=call(bc,'reconcile',{'source_id':b['job_id']})
        assert own_b['id']!=notice['id']
        checks['cross_office_and_actor']='DENIED_WITH_OWN_POSITIVE_CONTROL'
        for key in ('VINDEX_BENI_OFFICE_ENABLED','VINDEX_BENI_OFFICE_NOTICES_ENABLED'):
            os.environ[key]='1'
        instance=OfficeInstance.bind(PgRpc(ac),a['instance_id'],a['office_id'],'control')
        page=OfficeNotices(instance).scan()
        assert page['next'] is None and page['notices']==[notice]
        assert OfficeNotices(instance).resolve(notice['id'],a['actor_id'])==resolved
        assert c.execute('SELECT count(*) FROM beni_office_notices').fetchone()[0]==2
        checks['scoped_scan_and_python_adapter']='ONE_PAGE_SAME_NOTICE_NO_EXTRA_ROWS'
        context=multiprocessing.get_context('spawn')
        for _ in range(2):
            parent,child=context.Pipe(duplex=False)
            process=context.Process(target=child_scan,args=(ac,a['instance_id'],a['office_id'],child))
            try:
                process.start();child.close()
                assert parent.poll(15),'FRESH_RECONCILER_NO_REPLY'
                assert parent.recv()=={'count':1}
                process.join(10);assert process.exitcode==0
            finally:
                if process.is_alive():process.terminate();process.join(10)
                parent.close();child.close()
            assert c.execute('SELECT count(*) FROM beni_office_notices').fetchone()[0]==2
        checks['repeated_process_restart']='TWO_FRESH_PROCESSES_SAME_PERSISTED_ROWS'
        try: call(a['worker']['database'],'reconcile',{'source_id':a['job_id']})
        except psycopg.errors.InsufficientPrivilege: pass
        else: raise AssertionError('WORKER_CAN_ISSUE_NOTICE')
        checks['worker_boundary']='NO_EXECUTE'
        # Saved receipt does not entitle a former owner after access loss.
        c.execute('UPDATE predmeti SET brisanje_zapoceto=clock_timestamp() WHERE id=%s',(a['matter_id'],))
        assert call(ac,'resolve',{'id':notice['id'],'actor_id':a['actor_id']}) is None
        assert call(ac,'reconcile',{'source_id':a['job_id']}) is None
        checks['tombstone']='CURRENT_READ_AND_RECONCILE_DENIED'
        assert c.execute('SELECT id,status,attempts FROM intake_jobs ORDER BY id').fetchall()==before
        checks['business_jobs']='EXACTLY_UNCHANGED'
        for role in ('anon','authenticated','service_role','beni_office_control','beni_office_worker'):
            assert not c.execute("SELECT has_table_privilege(%s,'public.beni_office_notices','SELECT')",(role,)).fetchone()[0]
        checks['table_acl']='NO_DIRECT_RUNTIME_OR_PUBLIC_READ'
        assert c.execute("SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE oid='public.beni_office_notices'::regclass").fetchone()[0]
        checks['rls']='ENABLED_AND_FORCED'
    return {'outcome':'PASS','checks':checks,'count':len(checks),'provider_calls':0,
            'scope':'Native PostgreSQL LOGIN roles only; Auth/API/browser/push and automatic reconciliation NOT_RUN'}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True)
    p.add_argument('--baseline',action='store_true');a=p.parse_args()
    try: result=qualify(a.runtime,not a.baseline)
    except Exception as exc:
        result={'outcome':'FAIL','error_type':type(exc).__name__,'sqlstate':getattr(exc,'sqlstate',None)}
        Path(a.evidence).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');raise
    Path(a.evidence).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result))
