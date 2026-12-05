"""Durable transfer states/limits under actual native LOGIN roles. No model."""
import argparse
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
from uuid import uuid4
from scripts.beni_office_lab.cluster import cluster
from scripts.beni_office_lab.resources import ROOT,native_baseline,seed
from scripts.beni_office_lab.pg_rpc import PgRpc
from shared.office_mandates import OfficeMandates
from shared.office_instance import OfficeInstance,OfficeDenied
from shared.office_source import OfficeSource
from shared.office_queue import OfficeQueue
from shared.office_attempt import OfficeAttempt
from shared.ai_provenance import ProcessingDenied


def qualify(runtime):
    os.environ['VINDEX_BENI_OFFICE_ENABLED']='1'
    target='http://127.0.0.1:20001'
    with cluster(runtime) as (c,db,temp):
        native_baseline(c);c.execute((ROOT/'migrations/093_intake_job_segments.sql').read_text(encoding='utf-8'))
        for name in ['156_beni_office_mandates.sql','157_beni_office_resources.sql','158_beni_office_controls.sql','159_beni_office_operation_guard.sql',
            '160_beni_office_intake_queue.sql','161_beni_office_worker_reads.sql','162_beni_office_intake_results.sql','163_beni_office_transfer_outcomes.sql']:
            c.execute((ROOT/'migrations'/name).read_text(encoding='utf-8'))
        users={k:str(uuid4()) for k in ('A','B','member')}
        for uid in users.values():c.execute('INSERT INTO auth.users VALUES(%s)',(uid,))
        rows=seed(c,db,users);sources={};queues={}
        for label,row in rows.items():
            client=PgRpc(row['control']['database']);actor=row.get('member_id',row['actor_id'])
            client.rpc('beni_office_resource',{'action':'register','a':{'id':row['job_id'],'actor_id':actor,'matter_id':row['matter_id'],'classification':'SYNTHETIC'}}).execute()
            operations=['source_metadata','model','result_read','result_write']
            m=OfficeMandates(client).issue(id=str(uuid4()),actor_id=actor,matter_id=row['matter_id'],source_id=row['job_id'],purpose='document_preparation',classification='SYNTHETIC',policy={
                'operations':operations,'destinations':{op:target for op in operations},'expires_at':(datetime.now(timezone.utc)+timedelta(minutes=20)).isoformat()})
            OfficeQueue(OfficeInstance.bind(client,row['instance_id'],row['office_id'],'control')).admit(row['job_id'],m['id'],1,actor)
            worker=OfficeInstance.bind(PgRpc(row['worker']['database']),row['instance_id'],row['office_id'],'worker')
            queue=OfficeQueue(worker,300 if label=='A' else 5);queues[label]=queue
            if label=='B':
                later=(worker,row['job_id'],m['id']);continue
            lease=queue.claim()
            sources[label]=OfficeSource(worker,row['job_id'],m['id'],1,lease_revision=lease['lease_revision']);queues[label]=queue
        source=sources['A'];attempt=OfficeAttempt(source,target)
        assert attempt.reserve()['state']=='IN_FLIGHT'
        assert attempt.reserve()['attempts']==1
        try:OfficeAttempt(source,target).reserve()
        except ProcessingDenied:pass
        else:raise AssertionError('PENDING_REQUEST_RESERVED_TWICE')
        try:source.check('result_write',target)
        except OfficeDenied:pass
        else:raise AssertionError('PENDING_RESULT_PUBLICATION_ALLOWED')
        assert attempt.settle('KNOWN')['state']=='KNOWN'
        assert attempt.settle('KNOWN')['attempts']==1
        assert c.execute("SELECT count(*) FROM intake_audit_log WHERE intake_job_id=%s AND event_type='office_model_attempt'",(source.source_id,)).fetchone()[0]==2
        for _ in range(4):
            another=OfficeAttempt(source,target);another.reserve();another.settle('KNOWN')
        try:OfficeAttempt(source,target).reserve()
        except ProcessingDenied:pass
        else:raise AssertionError('MODEL_ATTEMPT_LIMIT_RESET')
        assert c.execute('SELECT provider_attempts FROM beni_processing_sources WHERE id=%s',(source.source_id,)).fetchone()[0]==5
        lease=queues['B'].claim()
        sources['B']=OfficeSource(later[0],later[1],later[2],1,lease_revision=lease['lease_revision'])
        pending=OfficeAttempt(sources['B'],target);pending.reserve()
        until=c.execute('SELECT lease_until FROM beni_processing_sources WHERE id=%s',(sources['B'].source_id,)).fetchone()[0]
        c.execute('SELECT pg_sleep_until(%s)',(until,))
        assert queues['B'].reap()==1 and queues['B'].claim() is None
        assert c.execute('SELECT status,last_error,next_retry_at FROM intake_jobs WHERE id=%s',(sources['B'].source_id,)).fetchone()==('failed','OFFICE_PROVIDER_OUTCOME_UNKNOWN',None)
        assert c.execute('SELECT provider_state,provider_attempts FROM beni_processing_sources WHERE id=%s',(sources['B'].source_id,)).fetchone()==('UNKNOWN',1)
    return {'criterion':'S02-10_SQL','outcome':'PASS','pending_second_reservation':'DENIED','pending_publication':'DENIED',
        'idempotent_reserve_settle_audit_rows':2,'persistent_attempt_limit':5,'expired_pending':'failed UNKNOWN, no retry',
        'actual_provider':'NOT_RUN','cleanup':True}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True);a=p.parse_args()
    result=qualify(a.runtime);Path(a.evidence).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(result))
