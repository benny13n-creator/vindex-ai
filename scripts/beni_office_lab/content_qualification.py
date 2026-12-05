"""S02-06: no filename/body before current mandate, real HTTP and PG roles."""
from datetime import datetime,timedelta,timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
import httpx
from scripts.beni_office_lab.content_proxy import witness
from scripts.beni_office_lab.ipc import readline
from scripts.beni_office_lab.pg_rpc import PgRpc
from scripts.beni_office_lab.resource_service import jwt_key
from shared.office_mandates import OfficeMandates


def qualify(c,db,rows,anon,secret,admin_key):
    def setup(row,origin,name,classification='SYNTHETIC',expired=False):
        jid=str(uuid4());path='beni-office/'+row['instance_id']+'/'+str(uuid4())
        actor=row.get('member_id',row['actor_id']);matter=row['matter_id'];filename='source-'+secrets.token_hex(8)+'.txt'
        content=('Izmišljeni ulaz '+secrets.token_hex(16)).encode();digest=hashlib.sha256(content).hexdigest()
        c.execute("INSERT INTO intake_jobs(id,content_sha256,storage_path,uploaded_by,kancelarija_id,predmet_id,original_filename,mime_type) VALUES(%s,%s,%s,%s,%s,%s,%s,'text/plain')",
                  (jid,digest,path,actor,row['office_id'],matter,filename))
        client=PgRpc(row['control']['database'])
        client.rpc('beni_office_resource',{'action':'register','a':{'id':jid,'actor_id':actor,'matter_id':matter,'classification':classification}}).execute()
        expiry=c.execute("SELECT clock_timestamp()+interval '10 seconds'").fetchone()[0] if expired else datetime.now(timezone.utc)+timedelta(hours=1)
        mandate=OfficeMandates(client).issue(id=str(uuid4()),actor_id=actor,matter_id=matter,source_id=jid,purpose='document_preparation',classification='SYNTHETIC',policy={
            'operations':['source_metadata','source_bytes'],'destinations':{'source_metadata':origin,'source_bytes':origin},
            'expires_at':expiry.isoformat()})
        r=httpx.post('http://api-gw:8000/storage/v1/object/intake-dokumenti/'+path,headers={'apikey':admin_key,'Authorization':'Bearer '+admin_key,'Content-Type':'application/octet-stream'},content=content,timeout=15)
        assert r.status_code in (200,201),'CONTENT_FIXTURE_UPLOAD_FAILED'
        if expired:
            # A deterministic clock barrier, not a sleep-race or table rewrite:
            # enter the test only AFTER the exact database expiry is reached.
            c.execute('SELECT pg_sleep_until(%s)',(expiry,))
            assert c.execute('SELECT clock_timestamp()>=%s',(expiry,)).fetchone()[0]
        return {'source_id':jid,'mandate_id':mandate['id'],'revision':1,
                'filename_sha256':hashlib.sha256(filename.encode()).hexdigest(),'content_sha256':digest}
    children=[];proof={}
    try:
        with TemporaryDirectory(prefix='s02-content-',dir='/tmp') as temp,witness() as (origin,snapshot):
            cases={o:{'allowed':setup(r,origin,'allowed')} for o,r in rows.items()}
            a=rows['A']
            cases['A'].update(unknown=setup(a,origin,'unknown','UNKNOWN'),formal=setup(a,origin,'formal','FORMALLY_CLASSIFIED'),
                expired=setup(a,origin,'expired',expired=True))
            cases['A']['purpose']={**cases['A']['allowed'],'purpose':'mailbox_read'}
            cases['A']['disabled']={**cases['A']['allowed'],'disabled':True}
            cases['A']['other']=cases['B']['allowed'];cases['B']['other']=cases['A']['allowed']
            for label,row in rows.items():
                config={'url':origin,'anon':anon,'token':jwt_key(secret,row['worker']['role']),
                    'instance_id':row['instance_id'],'office_id':row['office_id'],'cases':cases[label]}
                path=Path(temp)/(label+'.json');path.write_text(json.dumps(config));path.chmod(0o600)
                env={k:os.environ[k] for k in ('PATH','PYTHONPATH','PYTHONUNBUFFERED') if k in os.environ}
                p=subprocess.Popen([sys.executable,'-u','-m','scripts.beni_office_lab.content_probe',str(path)],env=env,
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
                children.append((label,p));assert json.loads(readline(p))=={'ready':True}
            def attempt(label,key,allowed=False):
                before=snapshot();p=dict(children)[label]
                p.stdin.write(json.dumps({'case':key})+'\n');p.stdin.flush();result=json.loads(readline(p))
                assert result['outcome']==('allowed' if allowed else 'denied'),'FIRST_CONTENT_GATE_FAILED'
                after=snapshot();delta={k:after[k]-before[k] for k in before}
                if allowed:assert delta['object_reads']==1 and delta['filename_reads']==1 and delta['content_bytes']==result['bytes']>0
                else:assert all(v==0 for v in delta.values()),'DENIED_CONTENT_WAS_READ'
                proof[label+'/'+key]=delta
            assert all(v==0 for v in snapshot().values())
            for key in ('unknown','formal','expired','purpose','disabled','other'):attempt('A',key)
            attempt('B','other')
            # Actual repository privilege fault, not a fake authorization reply.
            c.execute('REVOKE EXECUTE ON FUNCTION beni_office_operation(jsonb) FROM beni_office_worker')
            try:attempt('A','allowed')
            finally:c.execute('GRANT EXECUTE ON FUNCTION beni_office_operation(jsonb) TO beni_office_worker')
            proof['repository_check_unavailable']=proof.pop('A/allowed')
            attempt('A','allowed',True);attempt('B','allowed',True)
    finally:
        for _,p in children:
            if p.poll() is None:p.terminate()
            p.wait(timeout=10)
    return {'criterion':'S02-06','outcome':'PASS','observer':'external forwarding witness; actual PostgreSQL/PostgREST/Storage responses',
            'cases':proof,'expiry_fixture':'issued through normal control RPC; exact DB clock expiry barrier, no table UPDATE grant',
            'wrong_purpose':'unsupported constructor purpose rejected; source DB CHECK remains unchanged',
            'repository_outage_scope':'new operation RPC EXECUTE temporarily unavailable, not a physical DB outage',
            'worker_pipeline':'first-content adapter only; intake worker/queue integration follows07/08',
            'cloud_configuration':'NOT_VERIFIED','cleanup':True}
