"""Owned PG17 + ordinary invoice recovery, explicit native transport/Auth doubles.

python -m scripts.output10_lab.legacy_invoice --output <owned outside source>
Never adopts a database, calls a provider, installs software or changes production.
"""
import argparse,asyncio,base64,copy,hashlib,json,os,secrets,subprocess,sys,threading,time,traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import UUID,uuid4,uuid5
import httpx,psycopg
from psycopg.types.json import Jsonb
from scripts.s13_finance_lab.owned import OwnedPostgres,free_port
from scripts.s13_finance_lab.schema import apply,manifest
from scripts.s13_finance_lab.runner import clean_env,output_path,stop
from scripts.test_db import pronadji_pg_bin
from scripts.output10_lab.source import ROOT,fingerprint

SQL=('008_sef_recurring.sql','043_security_bulletproof.sql','081_audit_immutable_prev_hash_unique.sql',
 '104_lambda008_faktura_broj_unique.sql','114_predmet_tombstone.sql','174_matter_invoice_atomic.sql',
 '178_output10_legacy_invoice_fields.sql','179_billing_atomic_recovery.sql')
E=json.loads((ROOT/'tests/fixtures/output10/expected.json').read_text())
EXPECT=json.loads((ROOT/'tests/fixtures/output10/finance_recovery_expected.json').read_text())
U=E['owner_x'];M=E['matter_a'];V=E['owner_y'];N=E['matter_y'];B=E['matter_b']

def need(value,code):
    if not value:raise AssertionError(code)

def run(output,browser_python=None):
    need(not (ROOT/'.env').exists(),'BILLING_LAB_PRIVATE_ENV_REFUSED')
    folder=output_path(output)/uuid4().hex;folder.mkdir(parents=True);runtime=folder/'runtime';runtime.mkdir()
    cluster=OwnedPostgres(runtime,pronadji_pg_bin(),folder.name);source=fingerprint();old_env=dict(os.environ);env=clean_env()
    state={'status':'FAIL','source':source,'checks':{},'boundary':'REAL_OWNED_PG17_RLS_API; SYNTHETIC_AUTH_NATIVE_SQL_TRANSPORT; NOT_GOTRUE_POSTGREST',
      'expectation_sha256':hashlib.sha256((ROOT/'tests/fixtures/output10/finance_recovery_expected.json').read_bytes()).hexdigest(),
      'schema':manifest()+[{'path':'migrations/'+p,'sha256':hashlib.sha256((ROOT/'migrations'/p).read_bytes()).hexdigest()} for p in SQL]}
    checks=state['checks'];app=None;client=None;logs=[];futures=[];phase='START'
    def save():(folder/'manifest.json').write_text(json.dumps(state,indent=2,default=str)+'\n',encoding='utf-8')
    def observe(ids):
        with psycopg.connect(**cluster.db) as c:
            entries=c.execute('SELECT id::text,obracunato,faktura_id::text FROM billing_entries WHERE id=ANY(%s::uuid[]) ORDER BY id',(ids,)).fetchall()
            invoices=c.execute('SELECT id::text,broj_fakture,iznos_bez_pdv::text,pdv_iznos::text,iznos_sa_pdv::text,status FROM fakture WHERE id IN (SELECT faktura_id FROM billing_entries WHERE id=ANY(%s::uuid[]))',(ids,)).fetchall()
            broken=c.execute('SELECT count(*) FROM billing_entries WHERE obracunato AND faktura_id IS NULL').fetchone()[0]
            audits=c.execute("SELECT count(*) FROM audit_immutable WHERE action='faktura_create' AND resource_id IN (SELECT faktura_id::text FROM billing_entries WHERE id=ANY(%s::uuid[]))",(ids,)).fetchone()[0]
            return {'entries':entries,'invoices':invoices,'broken':broken,'audit_count':audits}
    def seed(label,amounts=None,actor=U,mid=M):
        ids=[str(uuid5(UUID(folder.name),label+':'+str(i))) for i in range(len(amounts or EXPECT['ordinary']['amounts']))]
        with psycopg.connect(**cluster.db,autocommit=True) as c:
            for eid,amount in zip(ids,amounts or EXPECT['ordinary']['amounts']):
                c.execute("INSERT INTO billing_entries(id,user_id,predmet_id,opis,iznos_rsd) VALUES(%s,%s,%s,'SYNTHETIC recovery',%s)",(eid,actor,mid,Decimal(amount)))
        return ids
    def body(ids,**extra):return {'predmet_id':M,'entry_ids':sorted(ids),'klijent_naziv':'SYNTHETIC recovery',
      'klijent_adresa':None,'klijent_pib':None,'pdv_stopa':'20','napomena':None,'is_proforma':False,'datum_dospeca':'2030-04-09',**extra}
    def rpc(ids,key=None,*,data=None,actor=U,role='service_role',readonly=False):
        with psycopg.connect(**cluster.db,application_name='billing-'+folder.name) as c:
            c.execute('SET LOCAL ROLE '+role)
            return c.execute('SELECT billing_invoice_atomic(%s,%s,%s,%s)',(actor,key or str(uuid4()),Jsonb(data or body(ids)),readonly)).fetchone()[0]
    def denied(call,code):
        try:call()
        except psycopg.Error as exc:need(code in str(exc),'BILLING_EXPECTED_DENIAL_'+code);return
        raise AssertionError('BILLING_UNEXPECTED_SUCCESS_'+code)
    try:
        os.environ.clear();os.environ.update(env);state['isolation']=cluster.start();password=secrets.token_urlsafe(32)
        phase='SCHEMA'
        with psycopg.connect(**cluster.db,autocommit=True) as c:
            apply(c,password)
            for name in SQL[:-1]:c.execute((ROOT/'migrations'/name).read_text(encoding='utf-8'))
            for uid in (U,V):c.execute('INSERT INTO auth.users(id,email) VALUES(%s,%s)',(uid,uid+'@example.invalid'))
            for mid,uid in ((M,U),(B,U),(N,V)):c.execute("INSERT INTO predmeti(id,user_id,naziv,tip) VALUES(%s,%s,'SYNTHETIC recovery','parnicno')",(mid,uid))
            # Deliberate dirty fixture before179; the failed preflight must
            # preserve it and leave all new columns/functions absent.
            bad=str(uuid4());c.execute("INSERT INTO billing_entries(id,user_id,predmet_id,opis,iznos_rsd,obracunato) VALUES(%s,%s,%s,'SYNTHETIC bad fixture',1,true)",(bad,U,M))
            migration=(ROOT/'migrations'/SQL[-1]).read_text(encoding='utf-8')
            try:c.execute(migration)
            except psycopg.errors.RaiseException as exc:
                need('BILLING_ATOMIC_EXISTING_INCONSISTENCY_REVIEW_REQUIRED' in str(exc),'PREFLIGHT_WRONG_REASON');c.execute('ROLLBACK')
            else:raise AssertionError('DIRTY_HISTORY_ACCEPTED')
            need(c.execute('SELECT obracunato,faktura_id FROM billing_entries WHERE id=%s',(bad,)).fetchone()==(True,None),'DIRTY_HISTORY_CHANGED')
            need(c.execute("SELECT to_regprocedure('public.billing_invoice_atomic(uuid,uuid,jsonb,boolean)')").fetchone()[0] is None,'PARTIAL_DDL')
            checks['inconsistent_history_refused_preserved_no_partial_ddl']='PASS'
            c.execute('DELETE FROM billing_entries WHERE id=%s',(bad,)) # only our known negative fixture, before179
            for fault in ('public_execute','grant_option'):
                c.execute('GRANT EXECUTE ON FUNCTION matter_invoice_atomic(uuid,jsonb,boolean) TO '+('PUBLIC' if fault=='public_execute' else 'service_role WITH GRANT OPTION'))
                before=c.execute("SELECT md5(prosrc) FROM pg_proc WHERE oid='matter_invoice_atomic(uuid,jsonb,boolean)'::regprocedure").fetchone()[0]
                try:c.execute(migration)
                except psycopg.errors.RaiseException as exc:need('PREDECESSOR_DRIFT' in str(exc),'ACL_PREFLIGHT_REASON');c.execute('ROLLBACK')
                else:raise AssertionError('UNKNOWN_ACL_ADOPTED')
                need(c.execute("SELECT md5(prosrc) FROM pg_proc WHERE oid='matter_invoice_atomic(uuid,jsonb,boolean)'::regprocedure").fetchone()[0]==before,'FUNCTION_CHANGED_ON_REJECTION')
                c.execute('REVOKE '+('ALL' if fault=='public_execute' else 'GRANT OPTION FOR EXECUTE')+' ON FUNCTION matter_invoice_atomic(uuid,jsonb,boolean) FROM '+('PUBLIC' if fault=='public_execute' else 'service_role'))
                checks[fault+'_refused_before_ddl']='PASS'
            historical=str(uuid4())
            c.execute('SET ROLE service_role') # existing pre179 backend writer contract
            c.execute("INSERT INTO fakture(id,user_id,predmet_id,broj_fakture,klijent_naziv,iznos_bez_pdv,pdv_iznos,iznos_sa_pdv,status) VALUES(%s,%s,%s,'1900/0001','SYNTHETIC historical entryless',10,0,10,'nacrt')",(historical,U,M))
            c.execute('RESET ROLE')
            old_header=c.execute('SELECT to_jsonb(f) FROM fakture f WHERE id=%s',(historical,)).fetchone()[0]
            c.execute(migration)
            current_header=c.execute('SELECT to_jsonb(f) FROM fakture f WHERE id=%s',(historical,)).fetchone()[0]
            need(all(current_header[k]==v for k,v in old_header.items()),'HISTORICAL_ENTRYLESS_MODIFIED')
            state['historical_entryless']={'id':historical,'original_columns_preserved':True,'source_classification':'UNPROVEN_LEGACY_ROW_NOT_BACKFILLED'}
            checks['existing_entryless_header_preserved_without_invented_provenance']='PASS'
            need(c.execute("SELECT has_function_privilege('anon','billing_invoice_atomic(uuid,uuid,jsonb,boolean)','EXECUTE'),has_function_privilege('authenticated','billing_invoice_atomic(uuid,uuid,jsonb,boolean)','EXECUTE'),has_function_privilege('service_role','billing_invoice_atomic(uuid,uuid,jsonb,boolean)','EXECUTE')").fetchone()==(False,False,True),'RPC_ACL')
            checks['canonical_schema_and_effective_acl']='PASS'
        phase='POSITIVE_REPLAY';ids=seed('ordinary');key=str(uuid4());first=rpc(ids,key);row=first['faktura']
        need(first['stavke']==2 and row['status']=='nacrt','FIRST_ORDINARY_STATE')
        for field,expected in (('iznos_bez_pdv','2000.75'),('pdv_iznos','400.15'),('iznos_sa_pdv','2400.90')):
            need(Decimal(str(row[field]))==Decimal(expected),'EXACT_'+field)
        second=rpc(ids,key);need(second['replay'] and second['faktura']['id']==row['id'] and second['faktura']['broj_fakture']==row['broj_fakture'],'REOPEN_REPLAY')
        state['first_invoice']={k:row[k] for k in ('id','broj_fakture','iznos_sa_pdv','status')}
        checks['ordinary_decimal_commit_reopened_connection_same_id_number']='PASS'
        denied(lambda:rpc(ids,key,data=body(ids,napomena='CHANGED')),'KEY_CONFLICT')
        denied(lambda:rpc(ids,str(uuid4())),'ENTRIES_BILLED');checks['same_key_changed_body_and_other_key_same_entries_no_duplicate']='PASS'
        for fault in ('missing','duplicate','foreign','other_case'):
            bad_ids=seed('bad-'+fault,actor=V if fault=='foreign' else U,mid=B if fault=='other_case' else M)
            if fault=='missing':bad_ids[0]=str(uuid4())
            if fault=='duplicate':bad_ids=[bad_ids[0],bad_ids[0]]
            before=observe(bad_ids)
            denied(lambda:rpc(bad_ids),{'missing':'ENTRIES_NOT_FOUND','duplicate':'ENTRIES_INVALID','foreign':'ENTRIES_NOT_FOUND','other_case':'CASE_MISMATCH'}[fault])
            need(observe(bad_ids)==before,'BAD_SET_PARTIAL_EFFECT')
            checks['bad_'+fault+'_no_effect']='PASS'
        denied(lambda:rpc(seed('role-probe'),role='authenticated'),'permission denied')
        foreign_ids=seed('foreign-case')
        denied(lambda:rpc(foreign_ids,data=body(foreign_ids,predmet_id=N)),'CASE_DENIED')
        checks['backend_only_and_cross_owner_case_denied']='PASS'
        with psycopg.connect(**cluster.db) as c:
            c.execute('SET LOCAL ROLE authenticated');c.execute("SELECT set_config('request.jwt.claims',%s,true)",(json.dumps({'role':'authenticated','sub':V}),))
            need(c.execute('SELECT count(*) FROM fakture WHERE user_id=%s',(U,)).fetchone()[0]==0,'CROSS_TENANT_RLS')
        checks['actual_authenticated_rls_foreign_finance_hidden']='PASS'
        phase='PARALLEL'
        def parallel(sets,keys):
            barrier=threading.Barrier(2,timeout=10)
            def call(n):
                barrier.wait()
                try:return {'value':rpc(sets[n],keys[n])}
                except psycopg.Error as exc:return {'error':str(exc).splitlines()[0],'sqlstate':exc.sqlstate}
            with psycopg.connect(**cluster.db) as holding:
                holding.execute("SELECT pg_advisory_xact_lock(hashtextextended('output10-invoice:'||%s,0))",(U,))
                pool=ThreadPoolExecutor(max_workers=2);pending=[pool.submit(call,n) for n in (0,1)]
                try:
                    deadline=time.monotonic()+10
                    with psycopg.connect(**cluster.db,autocommit=True) as observer:
                        while True:
                            contenders=observer.execute("SELECT count(*) FROM pg_stat_activity WHERE application_name=%s AND wait_event='advisory'",('billing-'+folder.name,)).fetchone()[0]
                            if contenders==2:break
                            need(time.monotonic()<deadline,'TWO_DATABASE_CONTENDERS_NOT_OBSERVED');threading.Event().wait(.01)
                finally:holding.rollback()
                try:return [f.result(timeout=15) for f in pending]
                finally:pool.shutdown(wait=True,cancel_futures=True)
        for kind in ('same_key','other_keys','overlap'):
            current=seed('parallel-'+kind,['100.00','200.00','300.00'] if kind=='overlap' else None)
            sets=[current[:2],current[1:]] if kind=='overlap' else [current,current]
            keys=[str(uuid4()),str(uuid4())]
            if kind=='same_key':keys[1]=keys[0]
            results=parallel(sets,keys);success=[r['value'] for r in results if 'value' in r]
            need(len(success)==(2 if kind=='same_key' else 1),'PARALLEL_RESULT_'+kind)
            actual=observe(current);need(len(actual['invoices'])==1 and sum(r[1] for r in actual['entries'])==2 and actual['broken']==0,'PARALLEL_PARTIAL_'+kind)
            if kind=='same_key':need(success[0]['faktura']['id']==success[1]['faktura']['id'],'PARALLEL_SAME_KEY_ID')
            checks['parallel_'+kind]='PASS';state.setdefault('parallel',{})[kind]={'results':results,'observed':actual}
        phase='PROFORMA'
        numbers=[]
        for n in (1,2):
            prof_ids=seed('proforma-'+str(n),['100.00'])
            prof=rpc(prof_ids,data=body(prof_ids,is_proforma=True,pdv_stopa='0'))
            need(prof['faktura']['is_proforma'] and prof['faktura']['status']=='nacrt' and prof['faktura']['broj_fakture'].startswith('PRF-'),'PROFORMA_CONTRACT')
            numbers.append(prof['faktura']['broj_fakture'])
        need(numbers[0]!=numbers[1],'PROFORMA_SEQUENCE_DUPLICATE');checks['two_distinct_proformas_preserve_prefix_status']='PASS'
        with psycopg.connect(**cluster.db) as c:
            c.execute('SET LOCAL ROLE service_role')
            converted=c.execute('SELECT billing_invoice_convert(%s,%s)',(U,prof['faktura']['id'])).fetchone()[0]
        need(converted['faktura_id']==prof['faktura']['id'] and not converted['novi_broj'].startswith('PRF-'),'CONVERT_ID')
        checks['proforma_conversion_same_id_shared_number_lock']='PASS'
        # A converted document still reserves its original PRF number. The
        # current header alone no longer contains the highest PRF suffix.
        next_ids=seed('proforma-after-conversion',['100.00'])
        next_prof=rpc(next_ids,data=body(next_ids,is_proforma=True,pdv_stopa='0'))
        state['proforma_number_history']={'issued_before_conversion':numbers,
          'converted_id':converted['faktura_id'],'converted_number':converted['novi_broj'],
          'next_id':next_prof['faktura']['id'],'next_number':next_prof['faktura']['broj_fakture']}
        need(next_prof['faktura']['broj_fakture'] not in numbers,'PROFORMA_HISTORICAL_NUMBER_REUSED')
        checks['converted_proforma_original_number_remains_reserved']='PASS'
        phase='MIXED_OUTPUT10'
        cid=E['controls']['client_a_id'];office=E['office_x']
        with psycopg.connect(**cluster.db,autocommit=True) as c:
            c.execute("INSERT INTO kancelarije(id,admin_uid,naziv) VALUES(%s,%s,'SYNTHETIC recovery office')",(office,U))
            c.execute("INSERT INTO klijenti(id,user_id,ime,adresa) VALUES(%s,%s,'SYNTHETIC recovery','SYNTHETIC address')",(cid,U))
            c.execute("INSERT INTO predmet_klijenti(predmet_id,klijent_id,uloga) VALUES(%s,%s,'stranka')",(M,cid))
            c.execute("INSERT INTO sef_podesavanja(user_id,api_key,seller_naziv,seller_pib,seller_adresa,seller_mesto) VALUES(%s,'SYNTHETIC UNUSED','SYNTHETIC','123456789','SYNTHETIC','SYNTHETIC')",(U,))
        mixed=seed('mixed-output10');extra={'client_id':cid,'tax_basis':'SYNTHETIC ONLY','datum_fakture':date.today().isoformat(),
          'explicit_approval':True,'key':str(uuid4()),'expected_fingerprint':None}
        newbody={k:v for k,v in body(mixed).items() if k not in ('is_proforma','klijent_pib')};newbody.update(extra)
        def new_rpc(approve):
            with psycopg.connect(**cluster.db,application_name='billing-'+folder.name) as c:
                c.execute('SET LOCAL ROLE service_role')
                return c.execute('SELECT matter_invoice_atomic(%s,%s,%s)',(U,Jsonb(newbody),approve)).fetchone()[0]
        newbody['expected_fingerprint']=new_rpc(False)['fingerprint']
        barrier=threading.Barrier(2,timeout=10)
        def mixed_call(kind):
            barrier.wait()
            try:return {'value':new_rpc(True) if kind else rpc(mixed)}
            except psycopg.Error as exc:return {'error':str(exc).splitlines()[0]}
        with psycopg.connect(**cluster.db) as holding:
            holding.execute("SELECT pg_advisory_xact_lock(hashtextextended('output10-invoice:'||%s,0))",(U,))
            pool=ThreadPoolExecutor(max_workers=2);pending=[pool.submit(mixed_call,n) for n in (0,1)]
            try:
                with psycopg.connect(**cluster.db,autocommit=True) as observer:
                    deadline=time.monotonic()+10
                    while observer.execute("SELECT count(*) FROM pg_stat_activity WHERE application_name=%s AND wait_event='advisory'",('billing-'+folder.name,)).fetchone()[0]!=2:
                        need(time.monotonic()<deadline,'MIXED_TWO_DATABASE_CONTENDERS');threading.Event().wait(.01)
            finally:holding.rollback()
            try:mixed_results=[f.result(timeout=15) for f in pending]
            finally:pool.shutdown(wait=True,cancel_futures=True)
        need(sum('value' in r for r in mixed_results)==1 and len(observe(mixed)['invoices'])==1,'MIXED_WRITER_DOUBLE_EFFECT')
        checks['ordinary_and_output10_same_items_two_db_contenders_one_effect']='PASS'
        state['mixed_writer']={'results':mixed_results,'observed':observe(mixed),'db_contenders':2}
        phase='OLD_WRITER'
        for action in ('insert','link','delete'):
            def old_write():
                with psycopg.connect(**cluster.db) as c:
                    c.execute('SET LOCAL ROLE service_role')
                    if action=='insert':c.execute("INSERT INTO fakture(user_id,predmet_id,broj_fakture,klijent_naziv) VALUES(%s,%s,'SYNTHETIC-OLD-WRITER','SYNTHETIC')",(U,M))
                    elif action=='link':c.execute('UPDATE billing_entries SET faktura_id=NULL,obracunato=false WHERE id=%s',(ids[0],))
                    else:c.execute('DELETE FROM fakture WHERE id=%s',(row['id'],))
            denied(old_write,'BILLING_ATOMIC_');need(observe(ids)['broken']==0,'OLD_WRITER_CORRUPTION')
            checks['stale_old_'+action+'_denied_no_effect']='PASS'
        phase='ROLLBACK'
        half=seed('half-cent',amounts=EXPECT['half_cent']['amounts'])
        half_result=rpc(half,data=body(half,pdv_stopa=EXPECT['half_cent']['rate']))
        need(Decimal(str(half_result['faktura']['pdv_iznos']))==Decimal(EXPECT['half_cent']['canonical_sql174_vat']),'CANONICAL_HALF_CENT_CHANGED')
        need(Decimal(str(round(.15*10/100,2)))==Decimal(EXPECT['half_cent']['legacy_python_float_vat']),'LEGACY_HALF_CENT_DIFFERENCE_NOT_REPRODUCED')
        state['rounding_review']={**EXPECT['half_cent'],'actual_sql_vat':str(half_result['faktura']['pdv_iznos'])}
        checks['half_cent_canonical_sql174_difference_explicit_business_review']='PASS'
        from scripts.output10_lab.pg import Client
        runtime_db={**cluster.db,'user':'s13_lab_runtime','password':password}
        pending=seed('rollback');before=observe(pending)
        def interrupt(value):raise TimeoutError('SYNTHETIC before COMMIT')
        native=Client(runtime_db,before_commit=interrupt)
        try:native.rpc('billing_invoice_atomic',{'p_actor':U,'p_key':str(uuid4()),'p_body':body(pending),'p_readonly':False}).execute()
        except TimeoutError:pass
        else:raise AssertionError('BEFORE_COMMIT_FAULT_NOT_EXECUTED')
        need(observe(pending)==before,'ROLLBACK_PARTIAL_EFFECT');checks['before_commit_exception_full_rollback']='PASS'
        # LAB-only triggers hold the actual statement after header INSERT or
        # during entry linking. The observer sees no partial commit. Only the
        # independently identified backend of this owned cluster is stopped.
        phase='DATABASE_PROCESS_CUTS'
        for stage,target_table in (('header','fakture'),('link','billing_entries')):
            cut_ids=seed('pg-cut-'+stage);cut_key=str(uuid4());lock_part=1 if stage=='header' else 2
            with psycopg.connect(**cluster.db,autocommit=True) as c:
                c.execute("""CREATE FUNCTION synthetic_billing_cut() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN
                 IF (TG_TABLE_NAME='fakture' AND to_jsonb(NEW)->>'billing_request_key'=TG_ARGV[0])
                   OR (TG_TABLE_NAME='billing_entries' AND to_jsonb(NEW)->>'id'=TG_ARGV[0]) THEN
                    PERFORM pg_advisory_xact_lock(918273,TG_ARGV[1]::integer);
                 END IF; RETURN NEW; END $$""")
                from psycopg import sql
                c.execute(sql.SQL('CREATE TRIGGER zz_synthetic_billing_cut AFTER {} ON {} FOR EACH ROW EXECUTE FUNCTION synthetic_billing_cut({},{})').format(
                  sql.SQL('INSERT' if stage=='header' else 'UPDATE'),sql.Identifier(target_table),sql.Literal(cut_key if stage=='header' else cut_ids[0]),sql.Literal(str(lock_part))))
            holding=psycopg.connect(**cluster.db);holding.execute('SELECT pg_advisory_xact_lock(918273,%s)',(lock_part,))
            pool=ThreadPoolExecutor(max_workers=1);future=pool.submit(rpc,cut_ids,cut_key)
            try:
                with psycopg.connect(**cluster.db,autocommit=True) as observer:
                    deadline=time.monotonic()+10
                    while True:
                        waiting=observer.execute("SELECT a.pid,a.application_name,a.usename FROM pg_locks l JOIN pg_stat_activity a ON a.pid=l.pid WHERE NOT l.granted AND l.locktype='advisory' AND l.classid=918273 AND l.objid=%s AND a.application_name=%s",(lock_part,'billing-'+folder.name)).fetchall()
                        if waiting:break
                        if future.done():
                            # Surface the actual SQL failure instead of misreporting
                            # a broken LAB trigger as a scheduling timeout.
                            future.result(timeout=0)
                            raise AssertionError('PG_CUT_COMPLETED_WITHOUT_BARRIER')
                        need(time.monotonic()<deadline,'PG_CUT_NOT_REACHED');threading.Event().wait(.01)
                    need(len(waiting)==1 and waiting[0][2]=='s13_lab_bootstrap','PG_CUT_BACKEND_OWNERSHIP')
                    observed=observe(cut_ids);need(observed['invoices']==[] and all(not r[1] and r[2] is None for r in observed['entries']) and observed['audit_count']==0,'PARTIAL_STATE_VISIBLE')
                    need(observer.execute('SELECT pg_terminate_backend(%s)',(waiting[0][0],)).fetchone()[0] is True,'OWNED_PG_BACKEND_NOT_STOPPED')
                try:future.result(timeout=10)
                except psycopg.Error:pass
                else:raise AssertionError('PG_CUT_DID_NOT_INTERRUPT')
            finally:
                holding.rollback();holding.close();pool.shutdown(wait=True,cancel_futures=True)
                with psycopg.connect(**cluster.db,autocommit=True) as c:
                    c.execute('DROP TRIGGER zz_synthetic_billing_cut ON '+target_table);c.execute('DROP FUNCTION synthetic_billing_cut()')
            recovered=rpc(cut_ids,cut_key)
            need(len(observe(cut_ids)['invoices'])==1 and recovered['stavke']==2,'PG_CUT_RECOVERY')
            checks['actual_pg_backend_cut_'+stage+'_rollback_then_one_recovery']='PASS'
            state.setdefault('db_process_barriers',{})[stage]={'backend_scope_verified':True,'observed_before_cut':observed,'recovered_id':recovered['faktura']['id']}
        phase='HTTP_PROCESS';env['TIKTOKEN_CACHE_DIR']=str(ROOT.parents[1]/'beni-s08-s10-night-20261207/runtime/public-tokenizer')
        env.update(FIELD_ENCRYPTION_KEY=base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
          SUPABASE_JWT_SECRET=secrets.token_urlsafe(48),SUPABASE_ANON_KEY='SYNTHETIC_LOCAL_DISABLED')
        need((Path(env['TIKTOKEN_CACHE_DIR'])/'9b5ad71b2ce5302211f9c61530b329a4922fc6a4').is_file(),'EXISTING_CACHE_REQUIRED')
        cfg={'scope':'OUTPUT10_SYNTHETIC_OWNED','runtime_db':runtime_db,'port':free_port(),'outputs_enabled':'0',
          'users':{'SYNTHETIC-X':U,'SYNTHETIC-Y':V},'hold_after_commit':False,'hold_before_commit':False}
        config_path=runtime/'app.json';headers={'Authorization':'Bearer SYNTHETIC-X'}
        client=httpx.Client(base_url='http://127.0.0.1:'+str(cfg['port']),trust_env=False,timeout=8)
        def launch():
            nonlocal app
            config_path.write_text(json.dumps(cfg));config_path.chmod(0o600)
            log=(runtime/('api-'+uuid4().hex+'.log')).open('wb');logs.append(log)
            code="import json,runpy,site,sys;sys.path[:]=json.loads(sys.argv.pop(1));[site.addsitedir(p) for p in list(sys.path) if p.endswith('site-packages')];runpy.run_module('scripts.output10_lab.app',run_name='__main__')"
            app=subprocess.Popen([getattr(sys,'_base_executable',sys.executable),'-c',code,json.dumps(sys.path),str(config_path)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
            until=time.monotonic()+35
            while time.monotonic()<until:
                need(app.poll() is None,'API_START_EXIT')
                try:
                    r=client.get('/__output10/observation',headers=headers)
                    if r.status_code==200:need(r.json()['pid']==app.pid,'API_PROCESS_ID');return
                except httpx.HTTPError:pass
                time.sleep(.05) # bounded startup observation only
            raise AssertionError('API_START_TIMEOUT')
        def wait_file(path):
            deadline=time.monotonic()+25
            while time.monotonic()<deadline:
                if path.exists():return json.loads(path.read_text())
                need(app.poll() is None,'API_EXIT_BEFORE_BARRIER');threading.Event().wait(.02)
            raise AssertionError('API_BARRIER_NOT_REACHED')
        for cut in ('before_commit','after_commit'):
            current=seed('http-'+cut);key=str(uuid4());request=body(current);request['pdv_stopa']=20;request['request_key']=key
            marker=runtime/('uncommitted.json' if cut=='before_commit' else 'committed.json');marker.unlink(missing_ok=True)
            cfg['hold_before_commit']=cut=='before_commit';cfg['hold_after_commit']=cut=='after_commit';launch()
            pool=ThreadPoolExecutor(max_workers=1)
            future=pool.submit(client.post,'/billing/faktura',headers=headers,json=request)
            captured=wait_file(marker);actual=observe(current);before_visibility=copy.deepcopy(actual)
            need(len(actual['invoices'])==(0 if cut=='before_commit' else 1),'INDEPENDENT_COMMIT_VISIBILITY')
            if cut=='after_commit':need(actual['invoices'][0][0]==captured['id'],'COMMIT_ID_FROM_INDEPENDENT_CONNECTION')
            need(actual['audit_count']==0,'AUDIT_MUST_BE_PENDING_AT_COMMIT_BARRIER')
            need(stop(app),'EXACT_API_PROCESS_NOT_STOPPED');app=None
            try:future.result(timeout=12)
            except httpx.HTTPError:pass
            pool.shutdown(wait=True,cancel_futures=True)
            cfg['hold_before_commit']=cfg['hold_after_commit']=False;launch()
            replay=client.post('/billing/faktura',headers=headers,json=request);need(replay.status_code==200,'HTTP_REPLAY_FAILED')
            saved=replay.json()['faktura'];actual=observe(current)
            need(len(actual['invoices'])==1 and len({r[2] for r in actual['entries']})==1 and actual['broken']==0,'HTTP_REPLAY_PARTIAL_EFFECT')
            if cut=='after_commit':need(saved['id']==captured['id'],'HTTP_REPLAY_NEW_ID')
            read=client.get('/billing/faktura',headers=headers);need(read.status_code==200,'READ_RECONCILIATION_FAILED')
            with psycopg.connect(**cluster.db) as c:
                count=c.execute("SELECT count(*) FROM audit_immutable WHERE user_id=%s AND action='faktura_create' AND resource_id=%s",(U,saved['id'])).fetchone()[0]
                need(count==1,'CANONICAL_AUDIT_NOT_EXACTLY_ONE')
            with ThreadPoolExecutor(max_workers=2) as replay_pool:
                replies=list(replay_pool.map(lambda _:client.post('/billing/faktura',headers=headers,json=request),range(2)))
            need(all(r.status_code==200 and r.json()['faktura']['id']==saved['id'] for r in replies),'PARALLEL_REPLAY_CHANGED')
            need(observe(current)['audit_count']==1,'PARALLEL_REPLAY_DUPLICATE_AUDIT')
            checks['process_'+cut+'_restart_replay_audit_once']='PASS'
            state.setdefault('process_barriers',{})[cut]={'captured':captured,'observer_before_kill':before_visibility,'saved_id':saved['id'],'saved_number':saved['broj_fakture'],'audit_count':count}
            need(stop(app),'API_STOP_AFTER_CASE');app=None
        if browser_python:
            phase='V2_BROWSER'
            native_ids=[E['billing']['entry_1'],E['billing']['entry_2']]
            with psycopg.connect(**cluster.db,autocommit=True) as c:
                for eid,amount in zip(native_ids,EXPECT['ordinary']['amounts']):
                    c.execute("INSERT INTO billing_entries(id,user_id,predmet_id,opis,iznos_rsd) VALUES(%s,%s,%s,'SYNTHETIC browser ordinary',%s)",(eid,U,B,Decimal(amount)))
            launch();browser_dir=folder/'browser';browser_dir.mkdir();blog=(folder/'browser.log').open('wb')
            browser=None
            try:
                browser=subprocess.Popen([browser_python,'-X','utf8','tests/billing_atomic_browser.py','--api',str(client.base_url),'--output',str(browser_dir)],cwd=ROOT,env=env,stdout=blog,stderr=subprocess.STDOUT)
                deadline=time.monotonic()+65
                while not (browser_dir/'browser-ready-restart.json').exists():
                    need(browser.poll() is None,'V2_BROWSER_EXIT_BEFORE_RESTART');need(time.monotonic()<deadline,'V2_BROWSER_START_TIMEOUT');threading.Event().wait(.02)
                first=json.loads((browser_dir/'browser-ready-restart.json').read_text());observed=observe(native_ids)
                state['browser_before_restart']={'ipc':first,'observer':observed};save()
                need(len(observed['invoices'])==1 and observed['invoices'][0][0]==first['id'],'V2_OBSERVER_NOT_SAME_INVOICE')
                need(stop(app),'V2_API_STOP');app=None;launch()
                (browser_dir/'api-restarted.json').write_text(json.dumps({'restarted':True,'pid':app.pid}))
                need(browser.wait(timeout=60)==0,'V2_BROWSER_FAILED')
                proof=json.loads((browser_dir/'browser.json').read_text());final=observe(native_ids)
                need(proof['status']=='PASS' and proof['invoice_id']==first['id'] and final['invoices']==observed['invoices']
                  and final['audit_count']==1 and final['broken']==0,'V2_FINAL_DB_MISMATCH')
                state['browser']={'proof':proof,'independent_pg':final};checks['actual_v2_ordinary_refresh_api_restart_same_id_intent_audit']='PASS'
            finally:
                if browser and browser.poll() is None:
                    (browser_dir/'parent-abort').write_text('OWNED_PARENT_ABORT')
                    try:browser.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        if sys.platform=='win32':
                            # Popen still holds this live process handle. Only
                            # its exact owned test tree is terminated on failure.
                            subprocess.run(['taskkill','/PID',str(browser.pid),'/T','/F'],capture_output=True,timeout=10)
                        stop(browser)
                state['browser_process_cleanup']={'stopped':browser is None or browser.poll() is not None}
                blog.close();need(stop(app),'V2_API_FINAL_STOP');app=None
        phase='RECURRING'
        from scripts.output10_lab.recurring_probe import probe
        def restart_recurring():
            nonlocal app
            need(stop(app),'RECURRING_API_STOP');app=None;launch()
        restart_recurring()
        state['recurring']={}
        state['recurring']=probe(cluster.db,client,headers,cfg,restart_recurring,folder,U,M,V,state['recurring'])
        checks.update(state['recurring']['checks']);need(stop(app),'RECURRING_FINAL_STOP');app=None
        phase='FINAL_INTEGRITY'
        with psycopg.connect(**cluster.db) as c:
            need(c.execute('SELECT count(*) FROM billing_entries WHERE obracunato IS DISTINCT FROM (faktura_id IS NOT NULL)').fetchone()[0]==0,'FINAL_LINK_INVARIANT')
            need(c.execute('SELECT count(*) FROM fakture f WHERE id<>%s AND recurring_template_id IS NULL AND NOT EXISTS(SELECT FROM billing_entries e WHERE e.faktura_id=f.id)',(historical,)).fetchone()[0]==0,'FINAL_ORPHAN_INVOICE')
            need(c.execute('SELECT count(*) FROM fakture WHERE id=%s',(historical,)).fetchone()[0]==1,'HISTORICAL_HEADER_LOST')
        checks['global_final_no_orphans_or_billed_without_invoice']='PASS'
        state['status']='PASS_LOCAL_PG_ATOMIC_SCOPED'
    except BaseException as exc:
        state['failure']={'phase':phase,'class':type(exc).__name__,'sqlstate':getattr(exc,'sqlstate',None),
          'assertion':str(exc) if isinstance(exc,AssertionError) else None,
          'location':[{'file':Path(x.filename).name,'line':x.lineno} for x in traceback.extract_tb(exc.__traceback__)[-3:]]}
    finally:
        if client:client.close()
        state['cleanup']={'api_stopped':stop(app)}
        for log in logs:log.close()
        state['cleanup']['postgres']=cluster.cleanup()
        for name in ('app.json','committed.json','uncommitted.json','claim.json'):(runtime/name).unlink(missing_ok=True)
        os.environ.clear();os.environ.update(old_env);state['source_unchanged']=source==fingerprint()
        if not state['source_unchanged']:state['status']='FAIL'
        save()
    print(json.dumps({'status':state['status'],'checks':len(checks),'failure':state.get('failure'),'manifest':str(folder/'manifest.json'),'cleanup':state['cleanup']}))
    return 0 if state['status']=='PASS_LOCAL_PG_ATOMIC_SCOPED' else 1

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True);parser.add_argument('--browser-python')
    args=parser.parse_args();raise SystemExit(run(args.output,args.browser_python))
