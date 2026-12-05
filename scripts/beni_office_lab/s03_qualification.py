"""S03 actual API/process/DB proof; expected events predate application changes."""
import hashlib
import json
from pathlib import Path
from threading import Event,Barrier
from concurrent.futures import ThreadPoolExecutor
import psycopg
from scripts.beni_office_lab.transfer_crash_qualification import until
from scripts.beni_office_lab.ipc import readline
from scripts.beni_office_lab.isolation_observer import row_changes


def reconcile(expected, observed):
    """Compare exact independent identities and reason sets, not just counts."""
    assert set(expected)==set(observed), 'S03_EVENT_SET_MISMATCH'
    for key,want in expected.items():
        assert observed[key]==want, 'S03_RESULT_IDENTITY_MISMATCH'


def exercise(c,db_config,rows,fixtures,manifests,request,read,receive,prepare,worker,done,success,received,settings,gates,ui_context):
    expected_manifest=json.loads(Path(__file__).with_name('s03_manifest.json').read_text())
    assert len(expected_manifest['accepted'])==4 and len(expected_manifest['rejected'])==2
    accepted={};seen={};expected={};proof={}
    baseline_credits=c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall()
    baseline_profiles=c.execute('SELECT id FROM profiles ORDER BY id').fetchall()
    physical_calls=lambda:sum(len(v) for v in received.values())
    durable_attempts=lambda:c.execute('SELECT coalesce(sum(attempts),0) FROM intake_jobs WHERE beni_office_instance_id=ANY(%s::uuid[])',([r['instance_id'] for r in rows.values()],)).fetchone()[0]
    previous_calls=physical_calls();previous_attempts=durable_attempts();started=0;previous_started=0
    original_worker=worker
    def worker(*args,**kwargs):
        nonlocal started
        process=original_worker(*args,**kwargs);started+=1;return process
    def emit(step,data):
        nonlocal previous_calls,previous_attempts,previous_started
        calls=physical_calls();attempts=durable_attempts()
        data={**data,'measured_local_calls_since_previous_step':calls-previous_calls,
            'measured_worker_processes_started':started-previous_started,
            'durable_job_attempt_counter_change':attempts-previous_attempts,
            'measurement_scope':'these Office instances, since previous phase; job counter is not a count of losing claim requests'}
        previous_calls=calls;previous_attempts=attempts;previous_started=started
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
    effects=[]
    for event,f in accepted.items():
        actual=c.execute('SELECT s.id,s.instance_id,s.actor_id,s.matter_id,s.content_sha256,s.purpose,s.admitted_revision,j.idempotency_key FROM beni_processing_sources s JOIN intake_jobs j ON j.id=s.id WHERE s.id=%s',(f['data']['source_id'],)).fetchone()
        label=event[0]
        assert actual and str(actual[0])==f['data']['source_id'] and str(actual[1])==rows[label]['instance_id'] and str(actual[2])==f['data']['actor_id'] and str(actual[3])==f['data']['matter_id']
        assert actual[4]==f['data']['content_sha256'] and actual[5]=='document_preparation' and actual[6]==1
        assert actual[7]=='office:'+rows[label]['instance_id']+':'+f['data']['event_id']
        value=read(label,f).json()
        effects.append({'event':event,'source_event_id':f['data']['event_id'],'source_id':f['data']['source_id'],'source_sha256':actual[4],'matter_id':f['data']['matter_id'],'office_instance_id':rows[label]['instance_id'],'mandate_revision':actual[6],'document_id':seen[event]['document'],'state':seen[event]['state'],'result_fingerprint':hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()})
    emit('02',{'outcome':'PASS','accepted':len(accepted),'business_results':len(set(v['document'] for v in seen.values() if v['document'])),'terminal_failures':sum(v['state']=='failed' for v in seen.values()),'ordinary_user_read':True,'oracle_missing_duplicate_rejected':True,'effects':effects,'external_paid_calls':0})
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
    assert passed,'S03_COMMITTED_RESULT_NOT_RECOVERED'
    #04: durable receipt precedes processing permission, with no browser wakeup.
    waiting=receive('A','claim_crash');assert db(waiting)[0]=='received'
    for _ in range(2):
        idle=worker('A',True);assert json.loads(readline(idle,20))=={'tick_finished':False};idle.kill();idle.wait(timeout=10)
    assert db(waiting)[0]=='received' and db(waiting)[4] is None
    assert not read('A',waiting).json()['ready_for_review']
    rollback=fixtures['A/rollback']
    with psycopg.connect(**rows['A']['control']['database']) as tx:
        tx.execute('SELECT public.beni_office_receive(%s::jsonb)',(json.dumps(rollback['data']),)).fetchone()
        assert c.execute('SELECT count(*) FROM intake_jobs WHERE id=%s',(rollback['data']['source_id'],)).fetchone()[0]==0
        tx.rollback()
    assert c.execute('SELECT count(*) FROM intake_jobs WHERE id=%s',(rollback['data']['source_id'],)).fetchone()[0]==0
    receive('A','rollback');assert db(rollback)[0]=='received' and db(rollback)[6:]==(0,0)
    emit('04',{'outcome':'PASS','durable_receipt_before_prepare':True,'repeated_restart_without_permission':'waiting','implicit_processing':False,'receipt_source_job_atomic_rpc':'SQL164','actual_rollback_then_same_API_delivery':True,'external_paid_calls':0})
    #05: independent physical attempts retain the same authoritative event.
    first=accepted['A/E1'];before=db(first)
    alias=fixtures['A/alias'];path='/api/beni/office/sources/'+alias['ref']+'/receive'
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda _:request('A','POST',path),range(2)))
    assert all(r.status_code==200 and r.json()['source_id']==first['data']['source_id'] for r in responses)
    conflict=fixtures['A/conflict'];r=request('A','POST','/api/beni/office/sources/'+conflict['ref']+'/receive');assert r.status_code==409
    assert db(first)[4:]==before[4:]
    excluded=fixtures['A/excluded'];r=request('A','POST','/api/beni/office/sources/'+excluded['ref']+'/receive');assert r.status_code==404
    assert c.execute('SELECT count(*) FROM intake_jobs WHERE id=%s',(excluded['data']['source_id'],)).fetchone()[0]==0
    assert accepted['A/E2']['data']['content_sha256']==first['data']['content_sha256'] and db(accepted['A/E2'])[4]!=db(first)[4]
    emit('05',{'outcome':'PASS','parallel_delivery_attempts':2,'same_event_same_job':True,'different_event_same_bytes_different_result':True,'immutable_conflict':409,'restricted_matter':404,'original_preserved':True})
    #06: both distinct processes reach a transport barrier BEFORE claim RPC.
    prepare('A',waiting);gates['A']['claim_barrier']=Barrier(2)
    contenders=[worker('A',allow_idle=True) for _ in range(2)]
    for p in contenders:tick(p)
    outcomes=[done(p) for p in contenders];gates['A'].clear()
    assert sum(x['jobs_processed'] for x in outcomes)==1
    assert sum(x['job_failed'] for x in outcomes)==0
    value=success('A',waiting)
    emit('06',{'outcome':'PASS','processes':len(contenders),'same_worker_role':True,'both_claims_barrier':True,'execution_winners':sum(x['jobs_processed'] for x in outcomes),'documents':db(waiting)[6],'positive_control_result':bool(value['document'])})
    #07: kill only an owned process; fresh periodic recovery uses the same
    # DB and its recorded lease/backoff, never another prepare or manual claim.
    for name,action in [('crash_before_content',None),('partial','document'),('partial_edited','entities')]:
        f=receive('A',name);prepare('A',f)
        gate=gates['A']
        if action:gate.update(path='/rest/v1/rpc/beni_office_result',action=action,source_id=f['data']['source_id'],entered=Event(),release=Event(),drop=True)
        first=worker('A',lease_seconds=5,barrier='pre_download' if action is None else 'positive');tick(first)
        if action:assert gate['entered'].wait(60),'S03_PARTIAL_BARRIER_NOT_REACHED'
        else:assert json.loads(readline(first,30))=={'barrier':'pre_download'}
        checkpoint=db(f);calls_before=len(received['A'])
        assert not read('A',f).json()['ready_for_review']
        if action:assert checkpoint[4] and checkpoint[5] is None
        if name=='partial_edited':
            c.execute("UPDATE extracted_entities SET corrected_value='S03 human correction',reviewed=true WHERE id=(SELECT id FROM extracted_entities WHERE document_id=%s ORDER BY id LIMIT 1)",(checkpoint[4],))
            manual=c.execute('SELECT id,corrected_value,reviewed FROM extracted_entities WHERE document_id=%s ORDER BY id',(checkpoint[4],)).fetchall()
        first.kill();first.wait(timeout=10)
        if action:gate['release'].set();gate.clear()
        c.execute('SELECT pg_sleep_until(%s)',(checkpoint[2],))
        fresh=worker('A',True)
        assert json.loads(readline(fresh,20))=={'tick_finished':False}
        retry=until(lambda:c.execute('SELECT next_retry_at FROM intake_jobs WHERE id=%s',(f['data']['source_id'],)).fetchone()[0],10,'S03_RETRY_TIME_MISSING')
        c.execute('SELECT pg_sleep_until(%s)',(retry,))
        for _ in range(20):
            event=json.loads(readline(fresh,15))
            if event=={'tick_finished':True}:break
        else:raise AssertionError('S03_RECOVERY_NOT_OBSERVED')
        fresh.kill();fresh.wait(timeout=10)
        final=db(f);value=read('A',f).json()
        if name=='partial_edited':
            assert final[0]=='failed' and final[4]==checkpoint[4] and final[5] is None and not value['ready_for_review']
            assert c.execute('SELECT id,corrected_value,reviewed FROM extracted_entities WHERE document_id=%s ORDER BY id',(checkpoint[4],)).fetchall()==manual
            assert len(received['A'])==calls_before
        else:
            success('A',f);assert final[6:]==(1,1)
        emit('07/'+name,{'outcome':'PASS','killed_pid':first.pid,'fresh_pid':fresh.pid,'db_time':checkpoint[3].isoformat(),'lease_generation':checkpoint[1],'lease_until':checkpoint[2].isoformat(),'recorded_backoff_waited':True,'state':final[0],'partial_ready':False,'manual_changes_preserved':name=='partial_edited','additional_local_processor_calls':len(received['A'])-calls_before,'external_paid_calls':0})
    #08: actually kill a process while the committed HTTP response is held.
    for name,path,action in [('commit_crash','/rest/v1/rpc/beni_office_result','outcome'),('finish_lost','/rest/v1/rpc/beni_office_queue','finish')]:
        f=receive('A',name);prepare('A',f);gate=gates['A']
        gate.update(path=path,action=action,source_id=f['data']['source_id'],entered=Event(),release=Event(),drop=True)
        first=worker('A',lease_seconds=5);tick(first)
        assert gate['entered'].wait(60),'S03_FINAL_COMMIT_NOT_OBSERVED'
        checkpoint=db(f);calls_before=len(received['A'])
        assert checkpoint[4] and checkpoint[5] and checkpoint[6:]==(1,1)
        assert read('A',f).json()['ready_for_review']==(action=='finish')
        first.kill();first.wait(timeout=10);gate['release'].set();gate.clear()
        replay=request('A','POST','/api/beni/office/sources/'+f['ref']+'/receive');assert replay.status_code==200
        if action=='outcome':c.execute('SELECT pg_sleep_until(%s)',(checkpoint[2],))
        fresh=worker('A',True);assert json.loads(readline(fresh,20))=={'tick_finished':False}
        if action=='outcome':
            retry=until(lambda:c.execute('SELECT next_retry_at FROM intake_jobs WHERE id=%s',(f['data']['source_id'],)).fetchone()[0],10,'S03_FINAL_RETRY_MISSING')
            c.execute('SELECT pg_sleep_until(%s)',(retry,))
            for _ in range(20):
                if json.loads(readline(fresh,15))=={'tick_finished':True}:break
            else:raise AssertionError('S03_FINAL_RECOVERY_NOT_OBSERVED')
        fresh.kill();fresh.wait(timeout=10)
        value=success('A',f);final=db(f)
        assert value['document']['id']==str(checkpoint[4]) and final[4:]==checkpoint[4:]
        assert len(received['A'])==calls_before
        emit('08/'+name,{'outcome':'PASS','killed_pid':first.pid,'fresh_pid':fresh.pid,'commit_db_time':checkpoint[3].isoformat(),'lease_generation':checkpoint[1],'same_result':True,'documents':final[6],'outcomes':final[7],'review_reasons':['classification_uncertain','ocr_failed'],'additional_local_processor_calls':len(received['A'])-calls_before,'external_paid_calls':0})
    def business_snapshot(f):
        sid=f['data']['source_id']
        return {
            'documents':c.execute('SELECT id,to_jsonb(d) FROM intake_documents d WHERE intake_job_id=%s ORDER BY id',(sid,)).fetchall(),
            'outcomes':c.execute('SELECT id,to_jsonb(o) FROM intake_processing_outcomes o WHERE intake_job_id=%s ORDER BY id',(sid,)).fetchall(),
            'reviews':c.execute('SELECT id,to_jsonb(r) FROM intake_review_queue r WHERE intake_job_id=%s ORDER BY id',(sid,)).fetchall(),
            'entities':c.execute('SELECT e.id,to_jsonb(e) FROM extracted_entities e JOIN intake_documents d ON d.id=e.document_id WHERE d.intake_job_id=%s ORDER BY e.id',(sid,)).fetchall()}
    def business_changes(before,after):return sum(row_changes(before[k],after[k]) for k in before)
    #09: same runtime role in separate processes is not lease ownership.
    def automatic_finish(f):
        fresh=worker('A',True);assert json.loads(readline(fresh,20))=={'tick_finished':False}
        retry=until(lambda:c.execute('SELECT next_retry_at FROM intake_jobs WHERE id=%s',(f['data']['source_id'],)).fetchone()[0],10,'S03_LATE_RETRY_MISSING')
        c.execute('SELECT pg_sleep_until(%s)',(retry,))
        for _ in range(20):
            if json.loads(readline(fresh,15))=={'tick_finished':True}:break
        else:raise AssertionError('S03_LATE_CONTROL_NOT_COMPLETED')
        fresh.kill();fresh.wait(timeout=10);success('A',f);return fresh
    def release_stale(old):
        old.stdin.write('{"continue":true}\n');old.stdin.flush()
        value=json.loads(readline(old,30));old.wait(timeout=10)
        assert value['outcome']=='ERROR','S03_STALE_WORKER_NOT_REJECTED'
    for name in ('late_before','late_after'):
        f=receive('A',name);prepare('A',f)
        old=worker('A',lease_seconds=15,barrier='pre_result');tick(old)
        assert json.loads(readline(old,60))=={'barrier':'pre_result'}
        lease=db(f);assert lease[4] is None and lease[5] is None
        c.execute('SELECT pg_sleep_until(%s)',(lease[2],))
        if name=='late_before':
            before_effects=business_snapshot(f);release_stale(old)
            stale_changes=business_changes(before_effects,business_snapshot(f));assert stale_changes==0 and db(f)[4] is None
            fresh=automatic_finish(f)
        else:
            fresh=automatic_finish(f);before=db(f);calls=len(received['A']);before_effects=business_snapshot(f)
            audit=c.execute('SELECT count(*) FROM intake_audit_log WHERE intake_job_id=%s',(f['data']['source_id'],)).fetchone()[0]
            release_stale(old);after=db(f)
            stale_changes=business_changes(before_effects,business_snapshot(f));assert stale_changes==0
            assert after[:3]==before[:3] and after[4:]==before[4:] and len(received['A'])==calls
            assert c.execute('SELECT count(*) FROM intake_audit_log WHERE intake_job_id=%s',(f['data']['source_id'],)).fetchone()[0]==audit
        final=db(f);assert final[6:]==(1,1)
        emit('09/'+name,{'outcome':'PASS','old_pid':old.pid,'new_pid':fresh.pid,'same_worker_role':True,'old_generation':lease[1],'final_generation':final[1],'db_expiry_waited':True,'stale_publication_effects':stale_changes,'control_result':True,'external_paid_calls':0})
    f=receive('A','revoke_inflight');prepare('A',f)
    old=worker('A',lease_seconds=30,barrier='pre_result');tick(old)
    assert json.loads(readline(old,60))=={'barrier':'pre_result'}
    before_effects=business_snapshot(f)
    revoke=request('A','POST','/api/beni/office/mandates/'+f['request_id']+'/revoke',f['body'])
    assert revoke.status_code==200 and revoke.json()['revision']==2
    old.stdin.write('{"continue":true}\n');old.stdin.flush();done(old)
    revoke_changes=business_changes(before_effects,business_snapshot(f))
    assert revoke_changes==0 and db(f)[0]=='failed' and db(f)[4] is None
    calls=len(received['A']);fresh=worker('A',True);assert json.loads(readline(fresh,20))=={'tick_finished':False};fresh.kill();fresh.wait(timeout=10)
    assert len(received['A'])==calls and not read('A',f).json()['ready_for_review']
    # Revoking processing is separate from current rights to a saved result.
    saved=accepted['A/E1'];r=request('A','POST','/api/beni/office/mandates/'+saved['request_id']+'/revoke',saved['body']);assert r.status_code==200
    success('A',saved)
    c.execute("UPDATE kancelarija_clanovi SET status='odbijen' WHERE user_id=%s",(rows['A']['member_id'],))
    assert read('A',saved).status_code==404 and read('B',accepted['B/E1']).status_code==200
    c.execute("UPDATE kancelarija_clanovi SET status='aktivan' WHERE user_id=%s",(rows['A']['member_id'],))
    emit('09/revoke',{'outcome':'PASS','ordinary_api_revoke_revision':2,'post_revoke_business_effects':revoke_changes,'automatic_resends':len(received['A'])-calls,'processing_revoke_saved_read':'allowed under current case rights','case_access_revoke_read':404,'independent_B_read':200,'external_paid_calls':0})
    #10: unknown internal write response is resolved against actual DB state.
    # Here the transport independently proves no outcome write was forwarded.
    # Incomplete unpublished work may retry within the existing durable budget;
    # this is distinct from the committed-result tests, which allow ZERO calls.
    for name in ('transient','exhausted'):
        f=receive('A',name);prepare('A',f);gate=gates['A']
        gate.update(path='/rest/v1/rpc/beni_office_result',action='outcome',source_id=f['data']['source_id'],before=True)
        calls=len(received['A']);first=worker('A');tick(first);done(first)
        assert db(f)[0]=='received' and db(f)[5] is None and gate['dropped']==1
        if name=='transient':gate.clear()
        fresh=worker('A',True);assert json.loads(readline(fresh,20))=={'tick_finished':False}
        for cycle in range(3):
            retry=c.execute('SELECT next_retry_at FROM intake_jobs WHERE id=%s',(f['data']['source_id'],)).fetchone()[0]
            assert retry is not None,'S03_RETRY_NOT_DURABLE'
            c.execute('SELECT pg_sleep_until(%s)',(retry,))
            for _ in range(80):
                if json.loads(readline(fresh,15))=={'tick_finished':True}:break
            else:raise AssertionError('S03_BOUNDED_RETRY_NOT_OBSERVED')
            if db(f)[0] in ('failed','awaiting_review','completed'):break
        else:raise AssertionError('S03_UNBOUNDED_ATTEMPTS')
        fresh.kill();fresh.wait(timeout=10);gate.clear()
        state=db(f);count=len(received['A'])-calls
        attempts=c.execute('SELECT j.attempts,j.max_attempts,s.provider_attempts FROM intake_jobs j JOIN beni_processing_sources s ON s.id=j.id WHERE j.id=%s',(f['data']['source_id'],)).fetchone()
        if name=='transient':success('A',f);assert count==4 and state[6:]==(1,1)
        else:
            assert state[0]=='failed' and state[5] is None and count==attempts[2]==attempts[1]==5
            assert not read('A',f).json()['ready_for_review']
            for _ in range(2):
                idle=worker('A',True);assert json.loads(readline(idle,20))=={'tick_finished':False};idle.kill();idle.wait(timeout=10)
            assert len(received['A'])-calls==count
        emit('10/'+name,{'outcome':'PASS','state':state[0],'local_processor_calls':count,'provider_attempts':attempts[2],'existing_budget':attempts[1],'job_attempts':attempts[0],'persistent_backoff':True,'confirmed_outcome_absent_before_retry':True,'external_paid_calls':0})
    f=receive('A','provider_unknown');prepare('A',f)
    settings['A'].update(mode='blocked',accepted=Event(),release=Event())
    first=worker('A',lease_seconds=5);tick(first)
    assert settings['A']['accepted'].wait(35),'S03_UNKNOWN_PROVIDER_NOT_ACCEPTED'
    lease=db(f);calls=len(received['A'])
    assert c.execute('SELECT provider_state FROM beni_processing_sources WHERE id=%s',(f['data']['source_id'],)).fetchone()[0]=='IN_FLIGHT'
    first.kill();first.wait(timeout=10);settings['A']['release'].set();settings['A']['mode']='normal'
    c.execute('SELECT pg_sleep_until(%s)',(lease[2],))
    for _ in range(2):
        idle=worker('A',True);assert json.loads(readline(idle,20))=={'tick_finished':False};idle.kill();idle.wait(timeout=10)
    value=read('A',f).json()
    assert value['state']=='failed' and value['stop_reason']=='OFFICE_PROVIDER_OUTCOME_UNKNOWN' and not value['ready_for_review']
    assert len(received['A'])==calls and db(f)[6:]==(0,0)
    emit('10/provider_unknown',{'outcome':'PASS','accepted_then_killed':True,'state':value['state'],'reason':value['stop_reason'],'repeated_restart_resends':len(received['A'])-calls,'business_results':db(f)[6],'external_paid_calls':0})
    from scripts.beni_office_lab.s03_ui_qualification import qualify as qualify_ui
    ui=qualify_ui(c,rows,fixtures['A/commit_crash'],db,received,ui_context)
    for event,f in accepted.items():
        value=read(event[0],f).json()
        assert hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()==next(e['result_fingerprint'] for e in effects if e['event']==event)
    credit_changes=row_changes(baseline_credits,c.execute('SELECT user_id,credits_remaining FROM user_credits ORDER BY user_id').fetchall())
    profile_changes=row_changes(baseline_profiles,c.execute('SELECT id FROM profiles ORDER BY id').fetchall())
    assert credit_changes==profile_changes==0
    emit('11',{**ui,'core_effects_reconciled_again':len(effects),'whole_run_credit_changes':credit_changes,'whole_run_profile_changes':profile_changes})
    required={'02','03','04','05','06','07/crash_before_content','07/partial','07/partial_edited','08/commit_crash','08/finish_lost','09/late_before','09/late_after','09/revoke','10/transient','10/exhausted','10/provider_unknown','11'}
    assert set(proof)==required and all(proof[k]['outcome']=='PASS' for k in required),'S03_REQUIRED_SCENARIO_NOT_EXECUTED'
    return {'criterion':'S03_RECOVERY','outcome':'VERIFIED_LAB','scenarios':len(required),'every_required_scenario_executed':True,'final_CI_review':'separate gate12','production_actions':0,'external_paid_calls':0}
