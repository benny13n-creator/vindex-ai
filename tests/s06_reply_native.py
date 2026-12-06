"""S06 same scoped intake worker -> real N06 SQL -> regular revision writer.

Real native PG roles and original Office SQL156-165. Minimal N06 schema with
the exact152 publisher+row guard; not GoTrue/PostgREST/schema parity or model quality.
Source byte/extraction transport is a double; SDK/model transport uses a local
separate process with a durable content-free witness. No real provider calls.
"""
import argparse,asyncio,json,multiprocessing,os,socket,time
from pathlib import Path
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from uuid import uuid4
from types import SimpleNamespace
import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from scripts.beni_office_lab.cluster import cluster
from scripts.beni_office_lab.release_qualification import baseline
from scripts.beni_office_lab.release_schema import package
from scripts.beni_office_lab.resources import ROOT,seed
from scripts.beni_office_lab.pg_rpc import PgRpc
from shared.office_instance import OfficeInstance
from shared.office_queue import OfficeQueue
from shared.office_mandates import OfficeMandates
from shared.office_reply import Recipe,admit
from tests.s06_reply_witness import run as witness_run

CONTENT='Poštovani, molim potvrdite prijem dokumenta i iznos od 18.000 dinara.'.encode()

def schema(c):
    baseline(c)
    for item in package():c.execute(item['sql'])
    c.execute("ALTER TABLE predmeti ADD COLUMN n06_source_revision bigint NOT NULL DEFAULT 0; ALTER TABLE kancelarije ADD COLUMN IF NOT EXISTS settings jsonb NOT NULL DEFAULT '{}'::jsonb")
    c.execute('''CREATE TABLE staging_memory(id uuid PRIMARY KEY DEFAULT gen_random_uuid(),user_id text,kancelarija_id uuid,predmet_id text,tip text,naziv text,tekst text,status text,confidence_score numeric,quality_detail jsonb,created_at timestamptz DEFAULT now(),is_lawyer_approved boolean DEFAULT false,approved_by text,approved_at timestamptz,pinecone_indexed boolean DEFAULT false,pinecone_namespace text);
      ALTER TABLE staging_memory ENABLE ROW LEVEL SECURITY; ALTER TABLE staging_memory FORCE ROW LEVEL SECURITY;
      GRANT SELECT,UPDATE ON staging_memory TO service_role;GRANT SELECT ON predmeti,kancelarije TO service_role;''')
    original=(ROOT/'migrations/152_n06_pending_publication.sql').read_text(encoding='utf-8')
    c.execute(original[original.index('CREATE FUNCTION public.n06_publish_client_reply_if_current('):original.index('-- R6 native RED:')])
    c.execute(original[original.index('CREATE FUNCTION public.n06_guard_pending_workpack_row()'):])
    proposal=(ROOT/'docs/v2-execution/S06_OFFICE_REPLY_PROPOSAL.sql').read_text(encoding='utf-8')
    # Real PG16+ CREATEROLE leaves an ADMIN-only creator record. It grants
    # neither SET nor INHERIT; temporary grant/revoke must preserve it exactly.
    c.execute('RESET ROLE')
    c.execute('GRANT beni_office_store TO postgres WITH ADMIN TRUE, INHERIT FALSE, SET FALSE')
    c.execute('SET ROLE postgres')
    membership="SELECT admin_option,inherit_option,set_option,grantor FROM pg_auth_members WHERE roleid='beni_office_store'::regrole AND member='postgres'::regrole ORDER BY grantor"
    before_membership=c.execute(membership).fetchall()
    import subprocess
    original_proposal=subprocess.check_output(['git','-c','safe.directory='+str(ROOT),'show','e729a53d9099875d093ab0546221238d37ac7d1f:docs/v2-execution/S06_OFFICE_REPLY_PROPOSAL.sql'],cwd=ROOT).decode()
    try:c.execute(original_proposal)
    except psycopg.Error as exc:
        assert exc.diag.message_primary=='S06_REPLY_PREREQUISITE_REVIEW_REQUIRED';c.execute('ROLLBACK')
    else:raise AssertionError('BASELINE_MEMBERSHIP_REJECTION_NOT_REPRODUCED')
    c.execute('CREATE ROLE s06_unreviewed_default NOLOGIN')
    c.execute('ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO s06_unreviewed_default')
    try:c.execute(proposal)
    except psycopg.Error as exc:
        assert exc.diag.message_primary=='S06_REPLY_DEFAULT_ACL_REVIEW_REQUIRED'
        c.execute('ROLLBACK')
    else:raise AssertionError('UNREVIEWED_DEFAULT_ACL_ACCEPTED')
    assert c.execute("SELECT to_regclass('public.beni_office_replies') IS NULL").fetchone()[0]
    c.execute('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM s06_unreviewed_default')
    c.execute(proposal)
    assert c.execute(membership).fetchall()==before_membership

class Client(PgRpc):
    supabase_url='http://127.0.0.1:20001'

def fixture(c,rows,label,*,reply=True):
    import hashlib
    row=dict(rows[label]);source=str(uuid4());row['job_id']=source
    row['path']='beni-office/'+row['instance_id']+'/'+source
    control=Client(row['control']['database']);ref=str(uuid4())
    instruction={'purpose':'odgovor_klijentu','task':'Potvrdi prijem poruke i sačuvaj interni nacrt; ništa ne šalji.','matter_ids':[row['matter_id']],'triggers':['manual'],'expert_action':'pregled','source_scope':'CURRENT_MATTER_REVIEWED','stop':'S14_MISSING_INPUT_OR_CHANGED_CONTEXT'}
    from shared.preparation_rules import fingerprint
    rule={'id':ref,'version':1,'reviewer_id':row['actor_id'],'sha256':fingerprint({'instruction':instruction,'reviewer_id':row['actor_id'],'version':1}),'state':'ACTIVE','confirmed_by':row['actor_id'],
          'confirmed_at':(datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat(),'instruction':instruction}
    settings=c.execute('SELECT settings FROM kancelarije WHERE id=%s',(row['office_id'],)).fetchone()[0]
    bank=settings.get('preparation_rules',{'revision':0,'items':[]})
    settings['preparation_rules']={'revision':bank['revision']+1,'items':[*bank['items'],rule]}
    c.execute('UPDATE kancelarije SET settings=%s WHERE id=%s',(Jsonb(settings),row['office_id']))
    row['rule_id']=ref
    queue=OfficeQueue(OfficeInstance.bind(control,row['instance_id'],row['office_id'],'control'))
    received=queue.receive({'source_id':source,'event_id':str(uuid4()),'actor_id':row['actor_id'],'matter_id':row['matter_id'],
        'content_sha256':hashlib.sha256(CONTENT).hexdigest(),'storage_path':row['path'],'classification':'SYNTHETIC','mime_type':'text/plain'})
    assert received['source_id']==source
    operations=['source_metadata','source_bytes','decrypt','ocr','model','result_read','result_write']
    policy={'operations':operations,'destinations':{x:control.supabase_url for x in operations},'expires_at':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()}
    policy['destinations'].update(model=os.environ['VINDEX_BENI_DRAFT_INSTRUCTION_LAB_ENDPOINT'],decrypt='local:aes256gcm',ocr='local:tesseract')
    mandate=OfficeMandates(control).issue(id=str(uuid4()),actor_id=row['actor_id'],matter_id=row['matter_id'],source_id=source,purpose='document_preparation',classification='SYNTHETIC',policy=policy)
    row['mandate']=mandate
    recipe=Recipe(source_role='REGISTERED_SYNTHETIC_CLIENT_MESSAGE',rule_id=ref,rule_version=1,rule_sha256=rule['sha256'])
    instance=OfficeInstance.bind(control,row['instance_id'],row['office_id'],'control')
    if reply:admit(instance,source,mandate['id'],1,row['actor_id'],recipe)
    else:OfficeQueue(instance).admit(source,mandate['id'],1,row['actor_id'])
    return row

def worker(row,pipe=None,hold=False,baseline_revision=None):
    # Warm imports precede the lease. No model request or startup lifecycle.
    # Import the ordinary web module with the feature OFF. Runtime below is
    # explicitly bound to the real scoped LOGIN, never the fake web key.
    with patch.dict(os.environ,{'VINDEX_BENI_OFFICE_ENABLED':'0'}):
        import api
    from shared.intake_worker import IntakeWorker
    import shared.office_instance as instances
    from shared import intake_documents
    from shared.office_execution import current_source
    class ScopedClient(Client):
        def rpc(self,name,values):
            pending=super().rpc(name,values)
            if hold is not True or name!='beni_office_reply' or values.get('action')!='complete':return pending
            class Holding:
                def execute(self):
                    result=pending.execute()
                    pipe.send({'boundary':'N06_AND_LINK_COMMITTED_REPLY_HELD','staging_id':result.data['staging_id']})
                    if pipe.poll(30):pipe.recv()
                    raise ConnectionError('SYNTHETIC_REPLY_LOST')
            return Holding()
    client=ScopedClient(row['worker']['database'])
    instance=OfficeInstance.bind(client,row['instance_id'],row['office_id'],'worker')
    class LabWorker(IntakeWorker):
        async def _process(self,job):
            # Intake payload transport is an explicit double. All writes are
            # the real existing fenced RPCs under this exact worker LOGIN.
            await intake_documents.create_document(job['id'],'other',1.0,'heuristic')
            await intake_documents.write_processing_outcome(job['id'],'other',1.0,{},1,raise_on_error=True)
            return False
        async def _download_and_decrypt(self,path):
            assert path==row['path'];current_source().check('source_bytes',instance.resource_origin)
            return CONTENT
        @staticmethod
        def _extract_text(path):return Path(path).read_text(encoding='utf-8'),False,False,None,1.0
    if baseline_revision:
        import subprocess,ast,textwrap
        raw=subprocess.check_output(['git','-c','safe.directory='+str(ROOT),'show',baseline_revision+':shared/intake_worker.py'],cwd=ROOT).decode('utf-8')
        tree=ast.parse(raw);cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='IntakeWorker')
        method=next(n for n in cls.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='_tick_office')
        namespace=vars(__import__('shared.intake_worker',fromlist=['IntakeWorker'])).copy()
        exec(compile(textwrap.dedent('\n'.join(raw.splitlines()[method.lineno-1:method.end_lineno])),'baseline-_tick_office','exec'),namespace)
        LabWorker._tick_office=namespace['_tick_office']
    with patch.object(instances,'runtime_instance',lambda:instance):
        async def recover():
            worker=LabWorker();deadline=time.monotonic()+45
            from shared import office_reply
            generate=office_reply.generate
            async def held(*args):
                if hold=='before_model':
                    pipe.send({'boundary':'BEGIN_COMMITTED_NO_MODEL_RESERVATION'});await asyncio.Event().wait()
                result=await generate(*args)
                if hold=='after_model':
                    pipe.send({'boundary':'MODEL_KNOWN_NO_PUBLICATION'});await asyncio.Event().wait()
                return result
            while True:
                with patch.object(office_reply,'generate',held):value=await worker._tick()
                if value or hold:return value
                assert time.monotonic()<deadline,'RECOVERY_NO_WORK_WITHIN_POLICY_WINDOW'
                await asyncio.sleep(.2)
        value=asyncio.run(recover())
    if pipe:pipe.send({'done':value})
    return value

def qualify(runtime,evidence):
    evidence=Path(evidence);evidence.mkdir(parents=True,exist_ok=True);ctx=multiprocessing.get_context('spawn')
    parent,child=ctx.Pipe();witness=ctx.Process(target=witness_run,args=(child,str(evidence/'model-witness.json')));witness.start()
    try:
        assert parent.poll(15);port=parent.recv();os.environ['VINDEX_BENI_DRAFT_INSTRUCTION_LAB_ENDPOINT']='http://127.0.0.1:'+str(port)+'/v1'
        os.environ['VINDEX_BENI_OFFICE_ENABLED']='1';os.environ['VINDEX_BENI_OFFICE_REPLY_ENABLED']='1';os.environ['VINDEX_BENI_OFFICE_LEASE_SECONDS']='10'
        with cluster(runtime,bootstrap_user='s06_lab_bootstrap') as (c,db,_):
            c.execute(sql.SQL('CREATE ROLE postgres LOGIN SUPERUSER CREATEROLE CREATEDB PASSWORD {}').format(sql.Literal(db['password'])))
            c.execute('SET ROLE postgres');schema(c)
            users={x:str(uuid4()) for x in ('A','B','member')}
            for uid in users.values():c.execute('INSERT INTO auth.users VALUES(%s)',(uid,))
            rows=seed(c,db,users)
            c.execute('RESET ROLE')
            # Do not let native SUPERUSER mask bridge ownership/RLS errors.
            # This separate synthetic setup/observer role stays outside every
            # application process. Bridge functions remain owned by postgres.
            c.execute('ALTER ROLE postgres NOSUPERUSER NOBYPASSRLS')
            assert c.execute("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname='postgres'").fetchone()==(False,False)
            baseline_row=fixture(c,rows,'A',reply=False);before=ctx.Process(target=worker,args=(baseline_row,None,False,'9078b67e5ab6a694499fcbbadd6935f088fac713'));before.start()
            try:
                before.join(40);assert before.exitcode==0,'BASELINE_WORKER_FAILED'
                assert c.execute('SELECT status FROM intake_jobs WHERE id=%s',(baseline_row['job_id'],)).fetchone()[0]=='completed'
                assert c.execute('SELECT count(*) FROM staging_memory').fetchone()[0]==0
                baseline_proof={'criterion':'automatic first N06 draft','outcome':'FAIL','base':'9078b67e5ab6a694499fcbbadd6935f088fac713',
                    'executed':'exact original _tick_office; source/intake transport double','intake_completed':True,'N06_results':0,'model_calls':0}
                (evidence/'baseline-red.json').write_text(json.dumps(baseline_proof,indent=2),encoding='utf-8')
            finally:
                if before.is_alive():before.terminate();before.join(10)
            legacy_row=fixture(c,rows,'A');legacy=ctx.Process(target=worker,args=(legacy_row,None,False,'9078b67e5ab6a694499fcbbadd6935f088fac713'));legacy.start()
            try:
                legacy.join(40);assert legacy.exitcode==0
                assert c.execute('SELECT status FROM intake_jobs WHERE id=%s',(legacy_row['job_id'],)).fetchone()[0]=='failed'
                assert c.execute('SELECT count(*) FROM staging_memory').fetchone()[0]==0
            finally:
                if legacy.is_alive():legacy.terminate();legacy.join(10)
            row=fixture(c,rows,'A')
            parent,child=ctx.Pipe();first=ctx.Process(target=worker,args=(row,child,True));first.start()
            try:
                assert parent.poll(45),'FIRST_WORKER_NO_COMMIT';signal=parent.recv();assert signal.get('boundary')=='N06_AND_LINK_COMMITTED_REPLY_HELD',signal
                sid=signal['staging_id'];observed=c.execute('SELECT state,staging_id FROM beni_office_replies WHERE source_id=%s',(row['job_id'],)).fetchone()
                assert observed==('DONE',__import__('uuid').UUID(sid))
                assert c.execute('SELECT count(*) FROM staging_memory').fetchone()[0]==1
                at=c.execute('SELECT clock_timestamp()').fetchone()[0].isoformat()
            finally:
                if first.is_alive():first.terminate()
                first.join(10);assert not first.is_alive()
            deadline=time.monotonic()+15
            while not c.execute('SELECT clock_timestamp()>lease_until FROM beni_processing_sources WHERE id=%s',(row['job_id'],)).fetchone()[0]:
                assert time.monotonic()<deadline;time.sleep(.1)
            queue=OfficeQueue(OfficeInstance.bind(Client(row['worker']['database']),row['instance_id'],row['office_id'],'worker'));queue.reap()
            parent,child=ctx.Pipe();second=ctx.Process(target=worker,args=(row,child,False));second.start()
            try:assert parent.poll(55);signal=parent.recv();assert signal=={'done':True},signal;second.join(10);assert second.exitcode==0
            finally:
                if second.is_alive():second.terminate();second.join(10)
            assert c.execute('SELECT count(*) FROM staging_memory').fetchone()[0]==1
            calls=json.loads((evidence/'model-witness.json').read_text(encoding='utf-8'));assert calls['calls']==1 and calls['registered_origin']
            assert c.execute('SELECT status FROM intake_jobs WHERE id=%s',(row['job_id'],)).fetchone()[0]=='completed'
            with patch.dict(os.environ,{'VINDEX_BENI_OFFICE_ENABLED':'0'}):
                from tests.s06_reply_http import qualify as qualify_http
                http=qualify_http(c,db,row,sid,rows['B']['actor_id'])
            calls=json.loads((evidence/'model-witness.json').read_text(encoding='utf-8'));assert calls['calls']==2
            from tests.s06_reply_boundaries import qualify as qualify_boundaries
            boundaries=qualify_boundaries(c,db,row,rows['B'],sid)
            assert json.loads((evidence/'model-witness.json').read_text(encoding='utf-8'))['calls']==2
            crash={}
            for mode in ('before_model','after_model'):
                extra=fixture(c,rows,'A');parent,child=ctx.Pipe();process=ctx.Process(target=worker,args=(extra,child,mode))
                before_calls=json.loads((evidence/'model-witness.json').read_text())['calls']
                before_results=c.execute('SELECT count(*) FROM staging_memory').fetchone()[0]
                process.start()
                try:
                    assert parent.poll(45);signal=parent.recv();assert 'boundary' in signal
                    state=c.execute('SELECT state,staging_id FROM beni_office_replies WHERE source_id=%s',(extra['job_id'],)).fetchone()
                    assert state==('IN_FLIGHT',None)
                finally:
                    if process.is_alive():process.terminate()
                    process.join(10)
                deadline=time.monotonic()+15
                while not c.execute('SELECT clock_timestamp()>lease_until FROM beni_processing_sources WHERE id=%s',(extra['job_id'],)).fetchone()[0]:
                    assert time.monotonic()<deadline;time.sleep(.1)
                queue.reap();parent,child=ctx.Pipe();recovered=ctx.Process(target=worker,args=(extra,child,False));recovered.start()
                try:
                    assert parent.poll(55);assert parent.recv()=={'done':True};recovered.join(10);assert recovered.exitcode==0
                finally:
                    if recovered.is_alive():recovered.terminate();recovered.join(10)
                expected='DONE' if mode=='before_model' else 'UNKNOWN'
                assert c.execute('SELECT state FROM beni_office_replies WHERE source_id=%s',(extra['job_id'],)).fetchone()[0]==expected
                new_calls=json.loads((evidence/'model-witness.json').read_text())['calls']-before_calls
                new_results=c.execute('SELECT count(*) FROM staging_memory').fetchone()[0]-before_results
                assert new_calls==1 and new_results==(1 if mode=='before_model' else 0)
                crash[mode]={'outcome':expected,'physical_model_double_calls':new_calls,'new_results':new_results,'restart_resends':0}
            return {'outcome':'PASS','normal_office_queue_receipt_and_admission':True,'scoped_worker_processes':6,'bridge_owner_superuser':False,'bridge_owner_bypassrls':False,'independent_N06_commit_before_reply_loss':at,'central_N06_results':1,'model_double_physical_calls':4,'real_provider_calls':0,'http':http,'boundaries':boundaries,'crash':crash,'source_and_intake_transport':'DOUBLE','auth':'NOT_CLAIMED_NATIVE_PG','schema':'original Office SQL + exact N06 publisher/guard with minimal N06 fixture'}
    finally:
        if witness.is_alive():witness.terminate()
        witness.join(10)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True);a=p.parse_args()
    try:result=qualify(a.runtime,a.evidence)
    except Exception as exc:
        Path(a.evidence).mkdir(parents=True,exist_ok=True);(Path(a.evidence)/'failure.json').write_text(json.dumps({'type':type(exc).__name__,'sqlstate':getattr(exc,'sqlstate',None)}),encoding='utf-8');raise
    (Path(a.evidence)/'proof.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
