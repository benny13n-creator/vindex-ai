"""Owned real PostgreSQL legacy queue counterexample; not an Auth/OCR proof."""
import argparse
import json
import secrets
import subprocess,sys,hashlib,re,traceback
from pathlib import Path
from uuid import uuid4
import psycopg
from psycopg import sql
from scripts.beni_office_lab.cluster import cluster
from scripts.beni_office_lab.resources import native_baseline, ROOT
from scripts.beni_office_lab.ipc import readline


def setup(c):
    native_baseline(c)
    for name in ('156_beni_office_mandates.sql','157_beni_office_resources.sql',
                 '158_beni_office_controls.sql','159_beni_office_operation_guard.sql',
                 '160_beni_office_intake_queue.sql'):
        c.execute((ROOT/'migrations'/name).read_text(encoding='utf-8'))


def order_probe(c, runtime, by_office=False):
    owners={label:str(uuid4()) for label in ('A','B')}
    offices={label:str(uuid4()) for label in ('A','B')};second_A=str(uuid4())
    jobs=[]
    for i,label in enumerate(['A']*20+['B']):
        jid=str(uuid4());jobs.append(jid)
        c.execute("""INSERT INTO intake_jobs(id,uploaded_by,kancelarija_id,content_sha256,storage_path,created_at)
            VALUES(%s,%s,%s,%s,%s,now()-interval '1 hour'+make_interval(secs=>%s))""",
            (jid,second_A if by_office and label=='A' and i%2 else owners[label],offices[label] if by_office else None,'a'*64,owners[label]+'/receipt/'+str(uuid4()),i))
    order=[];pending_at_b=None
    for _ in jobs:
        row=runtime.execute("SELECT id::text,uploaded_by,kancelarija_id FROM public.claim_intake_job('received','preprocessing')").fetchone()
        assert row is not None,'S09_CLAIM_POSITIVE_CONTROL_FAILED'
        label=next(k for k in owners if (offices[k]==row[2] if by_office else owners[k]==row[1]));order.append(label)
        if label=='B':
            field='kancelarija_id' if by_office else 'uploaded_by'
            pending_at_b=c.execute(sql.SQL("SELECT count(*) FROM intake_jobs WHERE id=ANY(%s::uuid[]) AND {}=%s AND status='received' AND(next_retry_at IS NULL OR next_retry_at<=now())").format(sql.Identifier(field)),(jobs,offices['A'] if by_office else owners['A'])).fetchone()[0]
    assert len(order)==21 and order.count('A')==20 and order.count('B')==1
    return {'claim_order':order,'B_position':order.index('B')+1,'eligible_A_at_B_claim':pending_at_b,
            'outcome':'PASS' if pending_at_b>0 else 'FAIL_COUNTEREXAMPLE',
            'actual_claims':21,'tenant_key':'office shared by two uploaders' if by_office else 'solo uploader fallback','source':'actual canonical RPC with LOGIN inheriting only service_role EXECUTE; no process-local queue',
            'payload_processing':'NOT_CLAIMED_NATIVE_QUEUE_ONLY'}


def baseline(runtime):
    with cluster(runtime) as (c,db,temp):
        setup(c)
        password=secrets.token_urlsafe(24)
        c.execute(sql.SQL('CREATE ROLE s09_legacy_runtime LOGIN NOBYPASSRLS PASSWORD {} IN ROLE service_role').format(sql.Literal(password)))
        with psycopg.connect(**{**db,'user':'s09_legacy_runtime','password':password},autocommit=True) as caller:
            assert caller.execute("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user").fetchone()==(False,False)
            result=order_probe(c,caller)
        result.update(criterion='S09_LEGACY_FAIRNESS_BASELINE',schema_files_unchanged=True,production_used=False)
    return {**result,'owned_cluster_stopped':True}


def function_state(c):
    return c.execute("SELECT md5(prosrc),proowner::regrole::text,proconfig,proacl::text FROM pg_proc WHERE oid='public.claim_intake_job(text,text)'::regprocedure").fetchone()


def simultaneous(c,db,temp):
    jid=str(uuid4())
    c.execute("INSERT INTO intake_jobs(id,uploaded_by,content_sha256,storage_path) VALUES(%s,%s,%s,%s)",(jid,str(uuid4()),'b'*64,'s09/concurrent/'+jid))
    path=temp/'claim-config.json';path.write_text(json.dumps(db),encoding='utf-8');path.chmod(0o600)
    children=[]
    try:
        for _ in range(2):
            p=subprocess.Popen([sys.executable,'-m','tests.s09_claim_probe',str(path)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            children.append(p);assert json.loads(readline(p))['ready']
        for p in children:p.stdin.write('{"action":"claim"}\n');p.stdin.flush()
        answers=[json.loads(readline(p)) for p in children]
        assert [a['id'] for a in answers].count(jid)==1 and [a['id'] for a in answers].count(None)==1,'S09_CONCURRENT_DOUBLE_CLAIM'
        assert len({a['pid'] for a in answers})==2
        assert c.execute('SELECT status FROM intake_jobs WHERE id=%s',(jid,)).fetchone()[0]=='received'
        for p in children:p.stdin.write('{"action":"commit"}\n');p.stdin.flush();assert json.loads(readline(p))['committed']
        assert c.execute('SELECT status FROM intake_jobs WHERE id=%s',(jid,)).fetchone()[0]=='preprocessing'
        return {'processes':2,'winners':1,'ids':[a['id'] for a in answers],'pids':[a['pid'] for a in answers],'independent_observer_before_commit':'received','after_commit':'preprocessing'}
    finally:
        for p in children:
            if p.poll() is None:
                p.stdin.write('{"action":"exit"}\n');p.stdin.flush()
            p.wait(timeout=10)


def qualify(runtime):
    with cluster(runtime) as (c,db,temp):
        setup(c);password=secrets.token_urlsafe(24)
        c.execute(sql.SQL('CREATE ROLE s09_legacy_runtime LOGIN NOBYPASSRLS PASSWORD {} IN ROLE service_role').format(sql.Literal(password)))
        credentials={**db,'user':'s09_legacy_runtime','password':password}
        with psycopg.connect(**credentials,autocommit=True) as caller:
            before=function_state(c);original=c.execute("SELECT pg_get_functiondef('public.claim_intake_job(text,text)'::regprocedure)").fetchone()[0]
            old=order_probe(c,caller);assert old['outcome']=='FAIL_COUNTEREXAMPLE'
            raw=(ROOT/'docs/v2-execution/S09_INTAKE_FAIRNESS_PROPOSAL.sql').read_bytes();proposal=raw.decode()
            negative=[]
            for grant,restore in (("GRANT EXECUTE ON FUNCTION public.claim_intake_job(text,text) TO PUBLIC","REVOKE EXECUTE ON FUNCTION public.claim_intake_job(text,text) FROM PUBLIC"),
                                  ("GRANT EXECUTE ON FUNCTION public.claim_intake_job(text,text) TO service_role WITH GRANT OPTION","REVOKE GRANT OPTION FOR EXECUTE ON FUNCTION public.claim_intake_job(text,text) FROM service_role")):
                c.execute(grant);drift=function_state(c)
                try:c.execute(proposal)
                except psycopg.Error as exc:
                    c.execute('ROLLBACK');assert str(exc).splitlines()[0]=='S09_CLAIM_AUTH_REVIEW'
                else:raise AssertionError('S09_UNKNOWN_ACL_ACCEPTED')
                assert function_state(c)==drift,'S09_REJECTED_DDL_CHANGED_FUNCTION'
                c.execute(restore);assert function_state(c)==before
                negative.append({'rejected_before_ddl':True,'body_owner_config_acl_unchanged':True})
            rows_before=c.execute('SELECT id,status,attempts,claimed_at FROM intake_jobs ORDER BY id').fetchall()
            c.execute(proposal)
            after=function_state(c);assert after[0]!=before[0] and after[1:]==before[1:]
            assert c.execute('SELECT id,status,attempts,claimed_at FROM intake_jobs ORDER BY id').fetchall()==rows_before
            fair=order_probe(c,caller);assert fair['outcome']=='PASS' and fair['B_position']==2
            office_fair=order_probe(c,caller,by_office=True);assert office_fair['outcome']=='PASS' and office_fair['B_position']==2
            concurrency=simultaneous(c,credentials,temp)
            control=str(uuid4())
            c.execute("INSERT INTO intake_jobs(id,uploaded_by,content_sha256,storage_path,attempts,next_retry_at) VALUES(%s,%s,%s,%s,2,now()+interval '1 hour')",(control,str(uuid4()),'c'*64,'s09/retry/'+control))
            assert caller.execute("SELECT id FROM public.claim_intake_job('received','preprocessing')").fetchone() is None
            c.execute("UPDATE intake_jobs SET next_retry_at=now()-interval '1 second' WHERE id=%s",(control,))
            assert caller.execute("SELECT id::text,attempts FROM public.claim_intake_job('received','preprocessing')").fetchone()==(control,2)
            # Real non-worker role cannot acquire a job through this RPC.
            auth_password=secrets.token_urlsafe(24)
            c.execute(sql.SQL('CREATE ROLE s09_auth LOGIN NOBYPASSRLS PASSWORD {} IN ROLE authenticated').format(sql.Literal(auth_password)))
            with psycopg.connect(**{**db,'user':'s09_auth','password':auth_password},autocommit=True) as other:
                try:other.execute("SELECT * FROM public.claim_intake_job('received','preprocessing')")
                except psycopg.errors.InsufficientPrivilege:pass
                else:raise AssertionError('S09_AUTHENTICATED_CLAIM_ALLOWED')
            # Restoring the known predecessor preserves rows but restores its
            # unfair order. This is NOT a qualified production fairness rollback.
            state=c.execute('SELECT id,status,attempts,claimed_at FROM intake_jobs ORDER BY id').fetchall()
            c.execute(original);assert function_state(c)==before
            assert c.execute('SELECT id,status,attempts,claimed_at FROM intake_jobs ORDER BY id').fetchall()==state
            restored=order_probe(c,caller);assert restored['outcome']=='FAIL_COUNTEREXAMPLE'
            result={'criterion':'S09_FAIRNESS_NATIVE','outcome':'PASS','baseline':old,'fair':fair,'office_fair':office_fair,'concurrency':concurrency,
                    'ACL_negatives':negative,'backoff_blocks_claim':True,'attempts_preserved':2,'authenticated_rpc':'42501',
                    'preexisting_rows_preserved':len(rows_before),'restoration_preserves_rows_but_not_fairness':restored,
                    'proposal_sha256':hashlib.sha256(raw).hexdigest(),'proposal_bytes':len(raw),'predecessor_body_md5':before[0],
                    'candidate_body_md5':after[0],'owner_acl_config_unchanged':True,'production_applied':False,
                    'payload_processing':'NOT_CLAIMED_NATIVE_QUEUE_ONLY; actual full worker/API proof is separate'}
    return {**result,'owned_cluster_stopped':True}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True);p.add_argument('--proposal',action='store_true');args=p.parse_args()
    try:result=(qualify if args.proposal else baseline)(args.runtime)
    except Exception as exc:
        reason=str(exc).splitlines()[0]
        print(json.dumps({'criterion':'S09_NATIVE_FAILURE','type':type(exc).__name__,'sqlstate':getattr(exc,'sqlstate',None),
              'controlled_reason':reason if re.fullmatch('[A-Z][A-Z0-9_]{1,70}',reason) else None,
              'frames':[{'file':Path(f.filename).name,'line':f.lineno,'function':f.name} for f in traceback.extract_tb(exc.__traceback__)]}))
        raise SystemExit(1)
    Path(args.evidence).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result))
    raise SystemExit(0 if result['outcome']=='PASS' else 1)
