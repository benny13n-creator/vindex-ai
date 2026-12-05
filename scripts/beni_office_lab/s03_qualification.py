"""S03 actual API/process/DB proof; expected events predate application changes."""
import copy
import json
from pathlib import Path
from threading import Event
import psycopg
from scripts.beni_office_lab.ipc import readline


def reconcile(expected, observed):
    """Compare exact independent identities and reason sets, not just counts."""
    assert set(expected)==set(observed), 'S03_EVENT_SET_MISMATCH'
    for key,want in expected.items():
        assert observed[key]==want, 'S03_RESULT_IDENTITY_MISMATCH'


def exercise(c,db_config,rows,fixtures,manifests,request,read,receive,prepare,worker,done,success,received,settings,gates):
    expected_manifest=json.loads(Path(__file__).with_name('s03_manifest.json').read_text())
    assert len(expected_manifest['accepted'])==4 and len(expected_manifest['rejected'])==2
    accepted={};seen={};expected={};proof={}
    def emit(step,data):
        proof[step]=data
        print('S03_PHASE_RESULT '+json.dumps({'step':step,**data}),flush=True)
    def tick(p):p.stdin.write('{"tick":true}\n');p.stdin.flush()
    def db(f):
        # This is a fresh independent connection, not the worker RPC session.
        with psycopg.connect(**db_config,autocommit=True) as observer:
            return observer.execute("SELECT j.status,s.lease_revision,s.lease_until,clock_timestamp(),s.result_document_id,s.result_outcome_id,(SELECT count(*) FROM intake_documents WHERE intake_job_id=j.id),(SELECT count(*) FROM intake_processing_outcomes WHERE intake_job_id=j.id) FROM intake_jobs j JOIN beni_processing_sources s ON s.id=j.id WHERE j.id=%s",(f['data']['source_id'],)).fetchone()
    # Step02: ordinary receive -> explicit mandate/prepare once -> actual
    # worker -> authenticated user GET, before testing crash boundaries.
    for event,label,name in [('A/E1','A','positive'),('A/E2','A','new_delivery'),('B/E1','B','positive'),('A/E3','A','terminal')]:
        f=receive(label,name);accepted[event]=f;prepare(label,f)
        if event=='A/E3':settings[label]['mode']='invalid'
        p=worker(label);tick(p);done(p);settings[label]['mode']='normal'
        value=read(label,f);assert value.status_code==200
        value=value.json()
        result=success(label,f) if event!='A/E3' else value
        if event=='A/E3':assert value['state']=='failed' and not value['ready_for_review'] and value['document'] is None
        expected[event]={'source':f['data']['source_id'],'matter':f['data']['matter_id'],'state':'failed' if event=='A/E3' else 'awaiting_review','document':None if event=='A/E3' else str(db(f)[4])}
        seen[event]={'source':result['source_id'],'matter':result['matter_id'],'state':result['state'],'document':result['document']['id'] if result['document'] else None}
    reconcile(expected,seen)
    assert len(set(v['source'] for v in seen.values()))==4
    assert len(set(v['document'] for v in seen.values() if v['document']))==3
    # Deliberately missing and duplicated effects must fail this same oracle.
    for mutated in (dict(list(seen.items())[1:]),{**seen,'duplicate':seen['A/E1']}):
        try:reconcile(expected,mutated)
        except AssertionError:pass
        else:raise AssertionError('S03_ORACLE_FALSE_GREEN')
    emit('02',{'outcome':'PASS','accepted':4,'business_results':3,'terminal_failures':1,'ordinary_user_read':True,'oracle_missing_duplicate_rejected':True,'external_paid_calls':0})
    # Step03: response is genuinely withheld AFTER the upstream transaction.
    # Do not change program before preserving this unmodified-code outcome.
    f=receive('A','commit_lost');prepare('A',f)
    gate=gates['A'];gate.update(path='/rest/v1/rpc/beni_office_result',action='outcome',source_id=f['data']['source_id'],entered=Event(),release=Event(),drop=True)
    p=worker('A');tick(p)
    assert gate['entered'].wait(60),'S03_COMMIT_BARRIER_NOT_REACHED'
    committed=db(f)
    assert committed[0] not in ('completed','awaiting_review') and committed[4] and committed[5] and committed[6:]==(1,1),'S03_COMMIT_NOT_INDEPENDENTLY_VISIBLE'
    waiting=read('A',f).json();assert not waiting['ready_for_review'],'S03_FALSE_READY_BEFORE_FINISH'
    before_calls=len(received['A']);gate['release'].set();done(p);gate.clear()
    after=db(f)
    # No manual prepare/admit/reissue after this point. A fresh periodic
    # process must find/reconcile the already committed result by itself.
    fresh=worker('A',True)
    assert json.loads(readline(fresh,20))=={'tick_finished':False}
    fresh.kill();fresh.wait(timeout=10)
    replay=request('A','POST','/api/beni/office/sources/'+f['ref']+'/receive');assert replay.status_code==200
    result=read('A',f).json()
    unchanged_calls=len(received['A'])==before_calls
    passed=result['ready_for_review'] and result['document']['id']==str(committed[4]) and unchanged_calls
    emit('03',{'outcome':'PASS' if passed else 'RED','boundary':'actual outcome commit before HTTP response','independent_commit_visible':True,'pre_finish_not_ready':True,'state_after_lost_response':after[0],'fresh_process':True,'same_delivery_replayed':True,'same_document_retained':db(f)[4]==committed[4],'additional_processor_calls':len(received['A'])-before_calls,'required_recovery_pass':passed,'external_paid_calls':0})
    assert not passed,'S03_BASELINE_ALREADY_PASSES_REVIEW_EXPECTATION'
    return {'criterion':'S03_BASELINE','outcome':'RED_PRESERVED','step02':'PASS','step03':'RED','remaining_steps':'NOT_RUN','production_actions':0,'external_paid_calls':0}
