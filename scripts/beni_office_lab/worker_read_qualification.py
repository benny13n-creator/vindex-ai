"""SQL161 role/lease/read proof. Real Storage/OCR is separate service proof."""
import argparse
import json
import os
from pathlib import Path
from uuid import uuid4
import psycopg
from scripts.beni_office_lab.cluster import cluster
from scripts.beni_office_lab.resources import ROOT,native_baseline,seed,register_and_issue
from scripts.beni_office_lab.pg_rpc import PgRpc
from shared.office_instance import OfficeInstance,OfficeDenied
from shared.office_source import OfficeSource
from shared.office_queue import OfficeQueue


def qualify(runtime):
    os.environ['VINDEX_BENI_OFFICE_ENABLED']='1'
    with cluster(runtime) as (c,db,temp):
        native_baseline(c)
        c.execute((ROOT/'migrations/093_intake_job_segments.sql').read_text(encoding='utf-8'))
        for name in ['156_beni_office_mandates.sql','157_beni_office_resources.sql','158_beni_office_controls.sql',
                     '159_beni_office_operation_guard.sql','160_beni_office_intake_queue.sql','161_beni_office_worker_reads.sql']:
            c.execute((ROOT/'migrations'/name).read_text(encoding='utf-8'))
        users={k:str(uuid4()) for k in ('A','B','member')}
        for uid in users.values():c.execute('INSERT INTO auth.users VALUES(%s)',(uid,))
        rows=seed(c,db,users)
        for label,row in rows.items():
            control=PgRpc(row['control']['database']);m=register_and_issue(control,row,row.get('member_id'))
            OfficeQueue(OfficeInstance.bind(control,row['instance_id'],row['office_id'],'control')).admit(row['job_id'],m['id'],1,row.get('member_id',row['actor_id']))
            worker=OfficeInstance.bind(PgRpc(row['worker']['database']),row['instance_id'],row['office_id'],'worker')
            lease=OfficeQueue(worker).claim()
            c.execute("INSERT INTO intake_documents(intake_job_id,document_type,classification_confidence,classification_method) VALUES(%s,'other',0,'heuristic')",(row['job_id'],))
            source=OfficeSource(worker,row['job_id'],m['id'],1,lease_revision=lease['lease_revision'])
            assert source.check('source_metadata','http://127.0.0.1:20001/source_metadata')['id']==row['job_id']
            try:OfficeSource(worker,row['job_id'],m['id'],1).check('source_metadata','http://127.0.0.1:20001/source_metadata')
            except OfficeDenied:pass
            else:raise AssertionError('MISSING_LEASE_READ_ACCEPTED')
            try:OfficeSource(worker,row['job_id'],m['id'],1,lease_revision=lease['lease_revision']+1).check('result_read','http://127.0.0.1:20001/result_read')
            except OfficeDenied:pass
            else:raise AssertionError('STALE_LEASE_READ_ACCEPTED')
        for row in rows.values():
            with psycopg.connect(**row['worker']['database']) as own:
                found=own.execute('SELECT intake_job_id::text FROM intake_documents').fetchall()
                assert found==[(row['job_id'],)]
                try:own.execute("UPDATE intake_documents SET document_type='lawsuit'")
                except psycopg.errors.InsufficientPrivilege:own.rollback()
                else:raise AssertionError('DIRECT_RESULT_MUTATION_ALLOWED')
        c.execute("UPDATE kancelarija_clanovi SET status='odbijen' WHERE user_id=%s",(users['member'],))
        with psycopg.connect(**rows['A']['worker']['database']) as own:
            assert own.execute('SELECT id FROM intake_documents').fetchall()==[]
    return {'criterion':'S02-08_SQL','outcome':'PASS','missing_or_wrong_lease':'DENIED',
        'own_result_rows':1,'foreign_result_rows':0,'direct_result_update':'42501','revoked_member_result_rows':0,
        'transport':'actual PostgreSQL LOGIN; no Auth/Storage/OCR claim','cleanup':True}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True);a=p.parse_args()
    result=qualify(a.runtime);Path(a.evidence).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result))
