"""Actual PostgreSQL result RPC and existing Python writers; no model proof."""
import argparse
import asyncio
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
from uuid import uuid4
from scripts.beni_office_lab.cluster import cluster
from scripts.beni_office_lab.resources import ROOT,native_baseline,seed
from scripts.beni_office_lab.pg_rpc import PgRpc
from shared.office_mandates import OfficeMandates
from shared.office_queue import OfficeQueue
from shared.office_instance import OfficeInstance,OfficeDenied
from shared.office_source import OfficeSource
from shared.office_execution import execution
from shared import intake_documents as documents


def qualify(runtime):
    os.environ['VINDEX_BENI_OFFICE_ENABLED']='1'
    with cluster(runtime) as (c,db,temp):
        native_baseline(c);c.execute((ROOT/'migrations/093_intake_job_segments.sql').read_text(encoding='utf-8'))
        for name in ['156_beni_office_mandates.sql','157_beni_office_resources.sql','158_beni_office_controls.sql',
            '159_beni_office_operation_guard.sql','160_beni_office_intake_queue.sql','161_beni_office_worker_reads.sql','162_beni_office_intake_results.sql','163_beni_office_transfer_outcomes.sql','164_beni_office_result_readback.sql']:
            c.execute((ROOT/'migrations'/name).read_text(encoding='utf-8'))
        users={k:str(uuid4()) for k in ('A','B','member')}
        for uid in users.values():c.execute('INSERT INTO auth.users VALUES(%s)',(uid,))
        rows=seed(c,db,users);proof={}
        for label,row in rows.items():
            control=PgRpc(row['control']['database']);actor=row.get('member_id',row['actor_id'])
            control.rpc('beni_office_resource',{'action':'register','a':{'id':row['job_id'],'actor_id':actor,'matter_id':row['matter_id'],'classification':'SYNTHETIC'}}).execute()
            target='http://127.0.0.1:20001';operations=['source_metadata','result_read','result_write']
            m=OfficeMandates(control).issue(id=str(uuid4()),actor_id=actor,matter_id=row['matter_id'],source_id=row['job_id'],purpose='document_preparation',classification='SYNTHETIC',policy={
                'operations':operations,'destinations':{op:target for op in operations},'expires_at':(datetime.now(timezone.utc)+timedelta(minutes=20)).isoformat()})
            OfficeQueue(OfficeInstance.bind(control,row['instance_id'],row['office_id'],'control')).admit(row['job_id'],m['id'],1,actor)
            worker_client=PgRpc(row['worker']['database']);worker_client.supabase_url=target
            worker=OfficeInstance.bind(worker_client,row['instance_id'],row['office_id'],'worker');lease=OfficeQueue(worker).claim()
            source=OfficeSource(worker,row['job_id'],m['id'],1,lease_revision=lease['lease_revision'])
            async def write():
                with execution(source):
                    did=await documents.create_document(row['job_id'],'other',.5,'heuristic')
                    assert await documents.create_document(row['job_id'],'other',.5,'heuristic')==did
                    entities=[{'entity_type':'case_number','value':'P 1234/2026','confidence':.95,'extraction_method':'regex'}]
                    first=await documents.insert_entities(did,entities);assert await documents.insert_entities(did,entities)==first
                    c.execute("UPDATE extracted_entities SET reviewed=true,corrected_value='P 1234/2026 ADVOKAT' WHERE document_id=%s",(did,))
                    try:await documents.delete_partial_document(did,row['job_id'])
                    except OfficeDenied:pass
                    else:raise AssertionError('LAWYER_EDIT_WAS_DELETED')
                    assert c.execute('SELECT reviewed,corrected_value FROM extracted_entities WHERE document_id=%s',(did,)).fetchall()==[(True,'P 1234/2026 ADVOKAT')]
                    for _ in range(2):await documents.create_review_queue_entry(row['job_id'],did,'classification_uncertain',['document_type'])
                    for _ in range(2):await documents.write_processing_outcome(row['job_id'],'other',None,{'case_number':.95},10,raise_on_error=True)
                    try:await documents.delete_partial_document(did,row['job_id'])
                    except OfficeDenied:pass
                    else:raise AssertionError('FINISHED_RESULT_WAS_DELETED')
                    wrong=OfficeSource(worker,row['job_id'],m['id'],1,lease_revision=lease['lease_revision']+1)
                    with execution(wrong):
                        try:await documents.create_document(row['job_id'],'lawsuit',1,'heuristic')
                        except OfficeDenied:pass
                        else:raise AssertionError('STALE_RESULT_WRITE_ACCEPTED')
            asyncio.run(write())
            counts=[c.execute('SELECT count(*) FROM '+table+' WHERE intake_job_id=%s',(row['job_id'],)).fetchone()[0]
                for table in ('intake_documents','intake_review_queue','intake_processing_outcomes')]
            assert counts==[1,1,1]
            assert c.execute('SELECT count(*) FROM extracted_entities e JOIN intake_documents d ON d.id=e.document_id WHERE intake_job_id=%s',(row['job_id'],)).fetchone()[0]==1
            OfficeQueue(worker).finish(lease,True)
            args={'id':row['job_id'],'actor_id':actor,'matter_id':row['matter_id']}
            read=control.rpc('beni_office_user_result',{'a':args}).execute().data
            assert read['ready_for_review'] and read['document']['id']==c.execute('SELECT result_document_id FROM beni_processing_sources WHERE id=%s',(row['job_id'],)).fetchone()[0].__str__()
            assert read['entities'][0]['corrected_value']=='P 1234/2026 ADVOKAT'
            assert 'lease_revision' not in read and 'storage_path' not in read
            other=rows['B' if label=='A' else 'A']
            foreign=PgRpc(other['control']['database']).rpc('beni_office_user_result',{'a':args}).execute().data
            assert foreign is None
            proof[label]={'documents':1,'entities':1,'review':1,'outcome':1,'replays':'same result','stale_write':'DENIED','finished_delete':'DENIED','lawyer_edit_preserved':True,'user_saved_result_readback':True,'foreign_user_rpc':None}
    return {'criterion':'S02-09+11_SQL','outcome':'PASS','instances':proof,'cleanup':True,'model':'NOT_RUN'}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True);a=p.parse_args()
    result=qualify(a.runtime);Path(a.evidence).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(result))
