"""Owned PG17 + canonical invoice HTTP path; explicit Auth/SQL transport doubles.

python -m scripts.output10_lab.invoice --output <new-owned-output-folder>
No adoption of databases, downloads, production configuration or provider calls.
"""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import copy
from datetime import datetime,timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import traceback
from uuid import uuid4
import httpx
import psycopg
from psycopg.types.json import Jsonb
from scripts.s13_finance_lab.owned import OwnedPostgres,free_port
from scripts.s13_finance_lab.runner import clean_env,identity,output_path,stop
from scripts.s13_finance_lab.schema import apply,manifest
from scripts.test_db import pronadji_pg_bin,_exe
from scripts.output10_lab.source import fingerprint

ROOT=Path(__file__).resolve().parents[2]
SQL=['migrations/008_sef_recurring.sql','migrations/043_security_bulletproof.sql',
     'migrations/081_audit_immutable_prev_hash_unique.sql','migrations/104_lambda008_faktura_broj_unique.sql','migrations/114_predmet_tombstone.sql',
     'migrations/174_matter_invoice_atomic.sql']
EXTRA='migrations/175_output10_test_draft_claim.sql'
LEGACY_FIELDS='migrations/178_output10_legacy_invoice_fields.sql'
ATOMIC_RECOVERY='migrations/179_billing_atomic_recovery.sql'
E=json.loads((ROOT/'tests/fixtures/output10/expected.json').read_text(encoding='utf-8'))
CLIENT=E['controls']['client_a_id']

def check(value,label):
    if not value:raise AssertionError(label)

def run(output,different_keys=False):
    if (ROOT/'.env').exists():raise RuntimeError('OUTPUT10_ENV_FILE_REFUSED')
    pg=pronadji_pg_bin();check(pg is not None,'OUTPUT10_PG_REQUIRED')
    version=subprocess.check_output([str(pg/_exe('pg_ctl')),'--version'],text=True).strip()
    check('17.' in version,'OUTPUT10_PG17_REQUIRED')
    output=output_path(output);output.mkdir(exist_ok=True,parents=True)
    run_id=uuid4().hex;folder=output/run_id;folder.mkdir();runtime=folder/'runtime';runtime.mkdir()
    state={'run_id':run_id,'source':identity(),'python':sys.version,'postgres':version,
      'execution_source':fingerprint(),
      'boundary':'REAL_PG_RLS; SYNTHETIC_AUTH_AND_NATIVE_SQL_TRANSPORT; NOT_GOTRUE_POSTGREST',
      'started':datetime.now(timezone.utc).isoformat(),'phases':{},'status':'RUNNING',
      'simultaneous_first_keys':'DIFFERENT' if different_keys else 'SAME',
      'schema':manifest()+[{'path':p,'sha256':hashlib.sha256((ROOT/p).read_bytes()).hexdigest(),'bytes':len((ROOT/p).read_bytes())} for p in SQL+[EXTRA,LEGACY_FIELDS,ATOMIC_RECOVERY]]}
    state['source']['working_files']={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in
      SQL+['routers/billing.py','routers/billing_reports.py','shared/matter_invoice.py','shared/audit_immutable.py',
           'shared/matter_output_docx.py','scripts/output10_lab/app.py','scripts/output10_lab/pg.py',
           'scripts/output10_lab/network.py','scripts/output10_lab/invoice.py']}
    def save():
        (folder/'manifest.json').write_text(json.dumps(state,indent=2,default=str)+'\n',encoding='utf-8')
    save();old_env=dict(os.environ);env=clean_env();cluster=OwnedPostgres(runtime,pg,run_id)
    app=None;logs=[];client=None;phase='ISOLATION'
    try:
        os.environ.clear();os.environ.update(env)
        env['FIELD_ENCRYPTION_KEY']=base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
        env['SUPABASE_JWT_SECRET']=secrets.token_urlsafe(48)
        env['SUPABASE_ANON_KEY']='SYNTHETIC_LOCAL_DISABLED'
        phase='DEPENDENCIES'
        dependency=subprocess.run([sys.executable,'-m','scripts.output10_lab.dependencies','--output',str(folder/'dependency-network.json')],
                                  cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=45)
        (folder/'dependency.log').write_bytes(dependency.stdout)
        check(dependency.returncode==0 and b'OUTPUT10_API_OFFLINE_IMPORT_OK' in dependency.stdout,'OFFLINE_API_DEPENDENCIES')
        state['phases']['offline_import_before_database']='PASS';phase='ISOLATION'
        state['isolation']=cluster.start();save()
        phase='SCHEMA';password=secrets.token_urlsafe(30)
        with psycopg.connect(**cluster.db,autocommit=True) as conn:
            apply(conn,password)
            conn.execute('INSERT INTO auth.users(id,email) VALUES(%s,%s)',(E['controls']['legacy_owner'],'synthetic-legacy@example.invalid'))
            conn.execute('INSERT INTO predmeti(id,user_id,naziv,tip) VALUES(%s,%s,%s,%s)',(E['controls']['legacy_case'],E['controls']['legacy_owner'],'SYNTHETIC legacy preserved','parnicno'))
            conn.execute("INSERT INTO fakture(id,user_id,predmet_id,broj_fakture,datum_fakture,klijent_naziv,iznos_bez_pdv,iznos_sa_pdv) VALUES(%s,%s,%s,'2020/0001','2020-01-01','SYNTHETIC legacy',%s,%s)",
                         (E['controls']['legacy_invoice'],E['controls']['legacy_owner'],E['controls']['legacy_case'],E['controls']['legacy_base_rsd'],E['controls']['legacy_base_rsd']))
            legacy_before=conn.execute('SELECT to_jsonb(f) FROM fakture f WHERE id=%s',(E['controls']['legacy_invoice'],)).fetchone()[0]
            for name in SQL[:2]:conn.execute((ROOT/name).read_text(encoding='utf-8'))
            try:conn.execute((ROOT/SQL[-1]).read_text(encoding='utf-8'))
            except psycopg.errors.UndefinedColumn:
                conn.execute('ROLLBACK')
                check(conn.execute("SELECT count(*) FROM information_schema.columns WHERE table_schema='public' AND table_name='fakture' AND column_name='output10_key'").fetchone()[0]==0,'PREFLIGHT_NO_PARTIAL_DDL')
                state['phases']['predecessor_missing_fail_closed']='PASS'
            else:raise AssertionError('MISSING_114_MUST_REFUSE')
            for name in SQL[2:]:conn.execute((ROOT/name).read_text(encoding='utf-8'))
            conn.execute((ROOT/EXTRA).read_text(encoding='utf-8'))
            conn.execute((ROOT/LEGACY_FIELDS).read_text(encoding='utf-8'))
            # Coherent historical fixture, before179; never a production repair.
            conn.execute("INSERT INTO billing_entries(user_id,predmet_id,opis,iznos_rsd,obracunato,faktura_id) VALUES(%s,%s,'SYNTHETIC legacy linked',%s,true,%s)",
              (E['controls']['legacy_owner'],E['controls']['legacy_case'],E['controls']['legacy_base_rsd'],E['controls']['legacy_invoice']))
            conn.execute((ROOT/ATOMIC_RECOVERY).read_text(encoding='utf-8'))
            legacy_after=conn.execute("SELECT to_jsonb(f)-'output10_key'-'output10_request'-'output10_snapshot'-'is_proforma'-'datum_dospeca'-'billing_request_key'-'billing_request'-'billing_snapshot'-'recurring_template_id'-'recurring_period' FROM fakture f WHERE id=%s",(E['controls']['legacy_invoice'],)).fetchone()[0]
            check(legacy_before==legacy_after,'EXISTING_INVOICE_PRESERVED')
            check(conn.execute('SELECT is_proforma,datum_dospeca,recurring_template_id,recurring_period FROM fakture WHERE id=%s',(E['controls']['legacy_invoice'],)).fetchone()==(None,None,None,None),'UNKNOWN_LEGACY_FIELDS_NOT_INVENTED')
            state['phases']['legacy_invoice_preserved']='PASS'
            acl=conn.execute("SELECT has_function_privilege('anon','public.matter_invoice_atomic(uuid,jsonb,boolean)','EXECUTE'),has_function_privilege('authenticated','public.matter_invoice_atomic(uuid,jsonb,boolean)','EXECUTE'),has_function_privilege('service_role','public.matter_invoice_atomic(uuid,jsonb,boolean)','EXECUTE')").fetchone()
            check(acl==(False,False,True),'RPC_EFFECTIVE_ACL')
            state['rpc_effective_acl']={'anon_execute':acl[0],'authenticated_execute':acl[1],'backend_execute':acl[2]}
            with conn.transaction():
                for uid in (E['owner_x'],E['owner_y'],E['reader_x']):
                    conn.execute('INSERT INTO auth.users(id,email) VALUES(%s,%s)',(uid,uid+'@example.invalid'))
                for mid,uid,label in ((E['matter_a'],E['owner_x'],'A'),(E['matter_b'],E['owner_x'],'B'),(E['matter_y'],E['owner_y'],'Y')):
                    conn.execute('INSERT INTO predmeti(id,user_id,naziv,tip) VALUES(%s,%s,%s,%s)',(mid,uid,'SYNTHETIC '+label,'parnicno'))
                conn.execute('INSERT INTO kancelarije(id,naziv,admin_uid) VALUES(%s,%s,%s)',(E['office_x'],'SYNTHETIC OFFICE X',E['owner_x']))
                conn.execute('INSERT INTO kancelarije(id,naziv,admin_uid) VALUES(%s,%s,%s)',(E['office_y'],'SYNTHETIC OFFICE Y',E['owner_y']))
                conn.execute('INSERT INTO kancelarija_clanovi(kancelarija_id,email,user_id,uloga,status,invited_by) VALUES(%s,%s,%s,%s,%s,%s)',
                             (E['office_x'],'synthetic-reader@example.invalid',E['reader_x'],'citanje','aktivan',E['owner_x']))
                conn.execute('INSERT INTO predmeti(id,user_id,naziv,tip) VALUES(%s,%s,%s,%s)',
                             (E['controls']['limited_owned_case'],E['reader_x'],'SYNTHETIC READ WITHOUT FINANCE','parnicno'))
                conn.execute('INSERT INTO klijenti(id,user_id,ime,adresa) VALUES(%s,%s,%s,%s)',(CLIENT,E['owner_x'],E['client_a'],'SYNTHETIC client address'))
                conn.execute('INSERT INTO predmet_klijenti(predmet_id,klijent_id,uloga) VALUES(%s,%s,%s)',(E['matter_a'],CLIENT,'stranka'))
                for cid,mid,uid,label in ((E['controls']['client_b_id'],E['matter_b'],E['owner_x'],E['client_b']),
                                         (E['controls']['client_y_id'],E['matter_y'],E['owner_y'],E['controls']['client_y_name'])):
                    conn.execute('INSERT INTO klijenti(id,user_id,ime,adresa) VALUES(%s,%s,%s,%s)',(cid,uid,label,'SYNTHETIC separate address'))
                    conn.execute('INSERT INTO predmet_klijenti(predmet_id,klijent_id,uloga) VALUES(%s,%s,%s)',(mid,cid,'stranka'))
                conn.execute('INSERT INTO sef_podesavanja(user_id,api_key,seller_pib,seller_naziv,seller_adresa,seller_mesto) VALUES(%s,%s,%s,%s,%s,%s)',
                             (E['owner_x'],'SYNTHETIC_UNUSED','123456789','SYNTHETIC OFFICE X','Test ulica 10','SYNTHETIC CITY'))
                conn.execute('INSERT INTO sef_podesavanja(user_id,api_key,seller_pib,seller_naziv,seller_adresa,seller_mesto) VALUES(%s,%s,%s,%s,%s,%s)',
                             (E['owner_y'],'SYNTHETIC_UNUSED','987654321','SYNTHETIC OFFICE Y','Test ulica Y','SYNTHETIC CITY'))
                for n in (1,2):
                    conn.execute('INSERT INTO billing_entries(id,user_id,predmet_id,opis,iznos_rsd,datum) VALUES(%s,%s,%s,%s,%s,%s)',
                      (E['billing']['entry_'+str(n)],E['owner_x'],E['matter_a'],'SYNTHETIC previously approved N5 work '+str(n),E['billing']['entry_'+str(n)+'_rsd'],'2030-03-10'))
                for key,uid,mid in (('b',E['owner_x'],E['matter_b']),('y',E['owner_y'],E['matter_y'])):
                    conn.execute('INSERT INTO billing_entries(id,user_id,predmet_id,opis,iznos_rsd,datum) VALUES(%s,%s,%s,%s,%s,%s)',
                                 (E['controls']['entry_'+key+'_id'],uid,mid,'SYNTHETIC separate '+key,E['controls']['entry_'+key+'_rsd'],'2030-03-10'))
        state['phases']['schema']='PASS';save()
        with psycopg.connect(**cluster.db) as conn:
            with conn.transaction(force_rollback=True):
                conn.execute('SET LOCAL ROLE service_role')
                catalog=conn.execute('SELECT matter_archive_catalog(%s,%s)',(E['owner_x'],E['matter_a'])).fetchone()[0]
                check(any(x['table']=='fakture' and x['rls'] for x in catalog),'REAL_CASE_CATALOG')
                try:
                    with conn.transaction():conn.execute('SELECT matter_archive_catalog(%s,%s)',(E['owner_y'],E['matter_a']))
                except psycopg.errors.InsufficientPrivilege:pass
                else:raise AssertionError('CATALOG_FOREIGN_OWNER_DENIED')
                # Direct DB constraint probe, not a fabricated provider/audit
                # event. Both inserts roll back; no invalid hash enters history.
                statement="INSERT INTO audit_immutable(user_id,action,resource_type,resource_id,prev_hash,entry_hash) VALUES(%s,'matter_test_draft_attempt','matter_test_draft','SYNTHETIC-CONSTRAINT',%s,%s)"
                conn.execute(statement,(E['owner_x'],'b'*64,'c'*64))
                try:
                    with conn.transaction():conn.execute(statement,(E['owner_x'],'d'*64,'e'*64))
                except psycopg.errors.UniqueViolation as exc:
                    check(exc.diag.constraint_name=='audit_output10_test_draft_once','EXACT_DRAFT_CLAIM_CONSTRAINT')
                else:raise AssertionError('DUPLICATE_DRAFT_CLAIM_REFUSED')
        state['phases']['catalog_owner_and_claim_constraint']='PASS_DB_CONSTRAINT_ONLY';save()
        runtime_db={**cluster.db,'user':'s13_lab_runtime','password':password}
        config={'scope':'OUTPUT10_SYNTHETIC_OWNED','runtime_db':runtime_db,'port':free_port(),
                'users':{'SYNTHETIC-X':E['owner_x'],'SYNTHETIC-Y':E['owner_y'],'SYNTHETIC-READER':E['reader_x'],
                         'SYNTHETIC-LEGACY':E['controls']['legacy_owner']},
                'hold_after_commit':True}
        config_path=runtime/'app.json';config_path.write_text(json.dumps(config));config_path.chmod(0o600)
        client=httpx.Client(base_url='http://127.0.0.1:'+str(config['port']),trust_env=False,timeout=15)
        headers={'Authorization':'Bearer SYNTHETIC-X'}
        def launch():
            nonlocal app
            logfile=(runtime/('app-'+uuid4().hex+'.log')).open('wb');logs.append(logfile)
            code="import json,runpy,site,sys;sys.path[:]=json.loads(sys.argv.pop(1));[site.addsitedir(p) for p in list(sys.path) if p.endswith('site-packages')];runpy.run_module('scripts.output10_lab.app',run_name='__main__')"
            app=subprocess.Popen([getattr(sys,'_base_executable',sys.executable),'-c',code,json.dumps(sys.path),str(config_path)],
                                 cwd=ROOT,env=env,stdout=logfile,stderr=subprocess.STDOUT)
            until=time.monotonic()+30
            while time.monotonic()<until:
                if app.poll() is not None:raise RuntimeError('OUTPUT10_APP_START_EXIT')
                try:
                    r=client.get('/__output10/observation',headers=headers)
                    if r.status_code==200:
                        check(r.json()['pid']==app.pid,'OUTPUT10_APP_PID');return
                except httpx.HTTPError:pass
                time.sleep(.05)  # bounded readiness, never retrying a business write
            raise RuntimeError('OUTPUT10_APP_START_TIMEOUT')
        def select_canary(uid):
            nonlocal app
            check(uid in config['users'].values(),'LAB_KNOWN_CANARY_ONLY')
            check(stop(app),'CANARY_RECONFIGURE_APP_STOPPED');app=None
            config['canary_uid']=uid;config_path.write_text(json.dumps(config));launch()
        def observed():
            with psycopg.connect(**cluster.db,autocommit=True) as conn:
                conn.execute('SET default_transaction_read_only=on')
                invoices=conn.execute('SELECT id::text,broj_fakture,iznos_bez_pdv,pdv_iznos,iznos_sa_pdv,status FROM fakture WHERE predmet_id=%s ORDER BY id',(E['matter_a'],)).fetchall()
                foreign_invoices=conn.execute('SELECT id::text,broj_fakture,iznos_bez_pdv,iznos_sa_pdv,status FROM fakture WHERE predmet_id<>%s ORDER BY id',(E['matter_a'],)).fetchall()
                entries=conn.execute('SELECT id::text,faktura_id::text,obracunato FROM billing_entries WHERE predmet_id=%s ORDER BY id',(E['matter_a'],)).fetchall()
                foreign=conn.execute('SELECT id::text,faktura_id::text,obracunato,iznos_rsd FROM billing_entries WHERE predmet_id<>%s ORDER BY id',(E['matter_a'],)).fetchall()
                now=conn.execute('SELECT clock_timestamp()').fetchone()[0].isoformat()
            return {'invoices':invoices,'entries':entries,'foreign_ledger':foreign,'foreign_invoices':foreign_invoices,'database_time':now}
        def response(r,status,label):
            check(r.status_code==status,label+'_HTTP_'+str(r.status_code));return r.json()
        phase='HTTP_PREVIEW';launch()
        body={'predmet_id':E['matter_a'],'entry_ids':[E['billing']['entry_1'],E['billing']['entry_2']],
              'klijent_naziv':E['client_a'],'pdv_stopa':20,'datum_dospeca':'2030-04-09',
              'output10':{'client_id':CLIENT,'tax_basis':'SYNTHETIC FIXTURE ONLY, NOT TAX ADVICE','invoice_date':'2030-03-10'}}
        response(client.post('/billing/faktura',headers=headers,json=body),409,'NO_APPROVAL')
        preview=response(client.post('/billing/faktura/pregled',headers=headers,json=body),200,'PREVIEW')
        check(not observed()['invoices'],'PREVIEW_NO_INVOICE_OR_NUMBER')
        for key,expected in (('base_rsd','2000.75'),('vat_rsd','400.15'),('total_rsd','2400.90')):
            check(Decimal(str(preview['preview'][key]))==Decimal(expected),'DECIMAL_'+key)
        check('api_key' not in json.dumps(preview),'NO_SECRET_IN_PREVIEW')
        approval=copy.deepcopy(body);approval['output10'].update(explicit_approval=True,key=str(uuid4()),expected_fingerprint=preview['fingerprint'])
        foreign_before=observed()['foreign_ledger']
        foreign_invoices_before=observed()['foreign_invoices']
        y=copy.deepcopy(body);y.update(predmet_id=E['matter_y'],entry_ids=[E['controls']['entry_y_id']],klijent_naziv=E['controls']['client_y_name'],pdv_stopa=0)
        y['output10']['client_id']=E['controls']['client_y_id']
        response(client.post('/billing/faktura/pregled',headers={'Authorization':'Bearer SYNTHETIC-Y'},json=y),404,'Y_OUTSIDE_X_CANARY')
        select_canary(E['owner_y'])
        yp=response(client.post('/billing/faktura/pregled',headers={'Authorization':'Bearer SYNTHETIC-Y'},json=y),200,'Y_POSITIVE_PREVIEW')
        check(Decimal(str(yp['preview']['total_rsd']))==Decimal(E['controls']['entry_y_rsd']) and yp['preview']['issuer']['name']=='SYNTHETIC OFFICE Y','Y_IS_NOT_X')
        select_canary(E['owner_x'])
        state['phases']['preview_no_approval']='PASS';save()
        phase='NEGATIVE_BEFORE_APPROVAL'
        for label,change in [('wrong_client',{'klijent_naziv':E['client_b']}),('mixed_case',{'predmet_id':E['matter_b']}),
                             ('mixed_entries',{'entry_ids':[E['billing']['entry_1'],E['controls']['entry_b_id']]}),
                             ('unapproved_work',{'entry_ids':[E['billing']['unapproved_work']]})]:
            request={**copy.deepcopy(approval),**change}
            response(client.post('/billing/faktura',headers=headers,json=request),409,label)
        for who in ('SYNTHETIC-Y','SYNTHETIC-READER'):
            response(client.post('/billing/faktura',headers={'Authorization':'Bearer '+who},json=approval),404,who)
        limited=copy.deepcopy(approval);limited['predmet_id']=E['controls']['limited_owned_case']
        select_canary(E['reader_x'])
        response(client.post('/billing/faktura',headers={'Authorization':'Bearer SYNTHETIC-READER'},json=limited),403,'CASE_ACCESS_IS_NOT_FINANCE_WRITE')
        select_canary(E['owner_x'])
        check(not observed()['invoices'],'NEGATIVES_NO_INVOICE')
        state['phases']['negative_before_approval']='PASS';save()
        phase='STALE_PREVIEW_AND_TRANSACTION_ROLLBACK'
        with psycopg.connect(**cluster.db,autocommit=True) as conn:
            conn.execute('UPDATE klijenti SET adresa=%s,azurirano=clock_timestamp() WHERE id=%s',('SYNTHETIC changed address',CLIENT))
        response(client.post('/billing/faktura',headers=headers,json=approval),409,'STALE_CLIENT_PREVIEW')
        with psycopg.connect(**cluster.db,autocommit=True) as conn:
            conn.execute('UPDATE klijenti SET adresa=%s,azurirano=clock_timestamp() WHERE id=%s',('SYNTHETIC client address',CLIENT))
        fresh=response(client.post('/billing/faktura/pregled',headers=headers,json=body),200,'FRESH_PREVIEW')
        check(fresh['fingerprint']!=preview['fingerprint'],'CANONICAL_REVISION_IN_FINGERPRINT')
        approval['output10']['expected_fingerprint']=fresh['fingerprint']
        with psycopg.connect(**cluster.db,autocommit=True) as conn:
            conn.execute("CREATE FUNCTION public.output10_lab_abort() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'SYNTHETIC_AFTER_INSERT_BEFORE_LINK'; END $$")
            conn.execute('CREATE TRIGGER output10_lab_abort AFTER INSERT ON public.fakture FOR EACH ROW EXECUTE FUNCTION public.output10_lab_abort()')
        response(client.post('/billing/faktura',headers=headers,json=approval),503,'ROLLBACK_AFTER_INSERT')
        rollback=observed();check(not rollback['invoices'] and all(x[1] is None and not x[2] for x in rollback['entries']),'ATOMIC_ROLLBACK_NO_PARTIAL_RESULT')
        with psycopg.connect(**cluster.db,autocommit=True) as conn:
            conn.execute('DROP TRIGGER output10_lab_abort ON public.fakture')
            conn.execute('DROP FUNCTION public.output10_lab_abort()')
        state['phases']['stale_preview']='PASS';state['phases']['after_insert_rollback']='PASS';state['rollback_readback']=rollback;save()
        phase='COMMIT_REPLY_LOSS'
        other=copy.deepcopy(approval)
        if different_keys:other['output10']['key']=str(uuid4())
        config['barrier_keys']=[approval['output10']['key'],other['output10']['key']]
        config_path.write_text(json.dumps(config))
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending=[pool.submit(client.post,'/billing/faktura',headers=headers,json=request) for request in (approval,other)]
            ready=runtime/'committed.json';until=time.monotonic()+20
            while not ready.exists() and time.monotonic()<until:
                if all(f.done() for f in pending):raise RuntimeError('OUTPUT10_REPLY_HOLD_NOT_REACHED')
                time.sleep(.02)  # controlled commit barrier, not a business retry
            check(ready.exists(),'COMMIT_BARRIER_REACHED')
            committed=json.loads(ready.read_text());at_commit=observed()
            if committed['key']==other['output10']['key']:approval=other
            state['first_claim_barrier']=json.loads((runtime/'claim.json').read_text())
            check(state['first_claim_barrier']['arrivals']==2,'BOTH_REAL_DB_ATTEMPTS_RELEASED')
            check(len(at_commit['invoices'])==1 and len(at_commit['entries'])==2,'COMMIT_INDEPENDENT_VISIBLE')
            check(all(x[1]==committed['id'] and x[2] for x in at_commit['entries']),'COMMIT_ENTRIES_LINKED')
            state['commit_before_reply']={**at_commit,'api_pid':app.pid};save()
            state['network_before_kill']=response(client.get('/__output10/observation',headers=headers),200,'PRE_KILL_NETWORK')['network']
            check(state['network_before_kill']['unexpected_outbound_attempts']==0,'PRE_KILL_NO_EGRESS')
            check(stop(app),'OWN_APP_STOPPED_BEFORE_REPLY')
            lost=0;received=[]
            for future in pending:
                try:received.append(future.result(timeout=10).status_code)
                except httpx.HTTPError:lost+=1
            check(lost>=1,'REPLY_MUST_BE_LOST')
            state['physical_replies']={'lost':lost,'received_statuses':received}
            check(all(s in ((409,) if different_keys else (200,)) for s in received),'COMPETING_REPLY_STATUS')
        old_pid=app.pid;config['hold_after_commit']=False;config['barrier_keys']=[];config_path.write_text(json.dumps(config));launch()
        check(app.pid!=old_pid,'FRESH_PROCESS')
        replay=response(client.post('/billing/faktura',headers=headers,json=approval),200,'REPLAY_AFTER_RESTART')
        check(replay['faktura']['id']==committed['id'] and replay['replay'],'SAME_INVOICE_AFTER_RESTART')
        check(replay.get('audit_confirmed') is True,'CANONICAL_AUDIT_RECONCILED')
        after=observed();check(after['invoices']==at_commit['invoices'] and after['entries']==at_commit['entries'],'NO_DUPLICATE_OR_ORPHAN')
        check(after['foreign_ledger']==foreign_before,'B_AND_Y_LEDGER_UNCHANGED')
        check(after['foreign_invoices']==foreign_invoices_before,'OTHER_INVOICES_PRESERVED')
        state['phases']['commit_reply_loss_restart']='PASS';state['after_restart']=after;save()
        phase='CONCURRENCY'
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies=list(pool.map(lambda _:client.post('/billing/faktura',headers=headers,json=approval),range(2)))
        check(all(r.status_code==200 and r.json()['faktura']['id']==committed['id'] for r in replies),'CONCURRENT_SAME_KEY')
        conflict=copy.deepcopy(approval);conflict['napomena']='changed body'
        response(client.post('/billing/faktura',headers=headers,json=conflict),409,'SAME_KEY_DIFFERENT_BODY')
        conflict=copy.deepcopy(approval);conflict['output10']['key']=str(uuid4())
        response(client.post('/billing/faktura',headers=headers,json=conflict),409,'DIFFERENT_KEY_SAME_ENTRIES')
        check(observed()['invoices']==at_commit['invoices'],'CONCURRENT_ONE_INVOICE')
        with psycopg.connect(**cluster.db,autocommit=True) as conn:
            count=conn.execute("SELECT count(*) FROM audit_immutable WHERE action='matter_invoice_approved' AND resource_id=%s",(committed['id'],)).fetchone()[0]
            check(count==1,'ONE_CANONICAL_APPROVAL_AUDIT')
            state['approval_audit_count']=count
        choices=response(client.get('/billing/predmet/'+E['matter_a']+'/izdavanje',headers=headers),200,'CONTEXT_AFTER_RESTART')
        check(len(choices['invoices'])==1 and choices['invoices'][0]['id']==committed['id'],'CONTEXT_SAME_INVOICE')
        state['phases']['concurrency']='PASS';save()
        phase='READBACK_PDF_REPORT_RLS'
        invoice=after['invoices'][0];check(invoice[2:]==(Decimal('2000.75'),Decimal('400.15'),Decimal('2400.90'),'izdata'),'PERSISTENT_AMOUNT_STATUS')
        pdf=client.get('/billing/faktura/'+committed['id']+'/pdf',headers=headers)
        check(pdf.status_code==200 and pdf.content.startswith(b'%PDF-'),'PDF_ROUTE')
        (folder/'invoice.pdf').write_bytes(pdf.content)
        import fitz
        with fitz.open(stream=pdf.content,filetype='pdf') as doc:pdf_text='\n'.join(page.get_text() for page in doc)
        for expected in ('2.400,90 RSD',E['matter_a'],E['client_a'],committed['id'],invoice[1],'izdata'):
            check(expected in pdf_text,'PDF_CONTENT_'+expected)
        report=client.get('/billing/report/faktura/'+committed['id']+'.csv',headers=headers,params={'predmet_id':E['matter_a']})
        check(report.status_code==200,'REPORT_ROUTE');(folder/'report.csv').write_bytes(report.content)
        check('2400.9' in report.text or '2.400,90' in report.text,'REPORT_SAME_AMOUNT')
        with psycopg.connect(**runtime_db) as conn:
            conn.execute('SET LOCAL ROLE authenticated')
            conn.execute("SELECT set_config('request.jwt.claims',%s,true)",(json.dumps({'role':'authenticated','sub':E['owner_y']}),))
            check(conn.execute('SELECT count(*) FROM fakture').fetchone()[0]==0,'REAL_RLS_HIDES_X_FROM_Y')
            try:
                with conn.transaction():conn.execute('SELECT matter_invoice_atomic(%s,%s,true)',(E['owner_x'],Jsonb({})))
            except psycopg.errors.InsufficientPrivilege:pass
            else:raise AssertionError('AUTHENTICATED_CANNOT_CALL_BACKEND_RPC')
        with psycopg.connect(**runtime_db) as conn:
            conn.execute('SET LOCAL ROLE authenticated')
            conn.execute("SELECT set_config('request.jwt.claims',%s,true)",(json.dumps({'role':'authenticated','sub':E['reader_x']}),))
            check(conn.execute('SELECT count(*) FROM predmeti WHERE id=%s',(E['controls']['limited_owned_case'],)).fetchone()[0]==1,'READER_HAS_REAL_RLS_CASE_READ')
            try:
                with conn.transaction():
                    conn.execute("INSERT INTO fakture(user_id,predmet_id,broj_fakture,klijent_naziv) VALUES(%s,%s,'SYNTHETIC-DENIED','SYNTHETIC')",
                                 (E['reader_x'],E['controls']['limited_owned_case']))
            except psycopg.errors.RaiseException:pass
            else:raise AssertionError('NO_AUTHENTICATED_DIRECT_INVOICE_BYPASS')
        with psycopg.connect(**runtime_db) as conn:
            conn.execute('SET LOCAL ROLE authenticated')
            conn.execute("SELECT set_config('request.jwt.claims',%s,true)",(json.dumps({'role':'authenticated','sub':E['owner_x']}),))
            for statement in ('UPDATE fakture SET output10_snapshot=\'{}\'::jsonb WHERE id=%s',
                              'UPDATE billing_entries SET iznos_rsd=1 WHERE faktura_id=%s'):
                try:
                    with conn.transaction():conn.execute(statement,(committed['id'],))
                except psycopg.errors.RaiseException:pass
                else:raise AssertionError('ISSUED_SNAPSHOT_AND_ENTRIES_IMMUTABLE')
        state['phases']['readback_pdf_report_rls']='PASS'
        # A separate ordinary legacy case/actor after the #10 assertions above.
        # Stop only this app, retain PG, then prove OFF preserves both the issued
        # #10 snapshot and the normal server writer under SQL174's global guards.
        phase='SAFE_STOP_AND_LEGACY_WRITER'
        check(stop(app),'SAFE_STOP_APP_STOPPED');app=None
        config['outputs_enabled']='0';config['hold_after_commit']=False
        config_path.write_text(json.dumps(config));launch()
        denied=client.post('/billing/faktura/pregled',headers=headers,json=body)
        check(denied.status_code==404,'SAFE_STOP_NEW_APPROVAL_DENIED')
        with psycopg.connect(**cluster.db,autocommit=True) as conn:
            saved=conn.execute('SELECT id::text,broj_fakture,iznos_sa_pdv::text FROM fakture WHERE id=%s',(committed['id'],)).fetchone()
            check(saved==(committed['id'],invoice[1],'2400.90'),'SAFE_STOP_ISSUED_RECORD_PRESERVED')
            legacy_entry='00000000-0010-4000-8000-000000009703'
            conn.execute("INSERT INTO billing_entries(id,user_id,predmet_id,opis,iznos_rsd,datum) VALUES(%s,%s,%s,'SYNTHETIC ordinary legacy work',1200.50,'2030-03-10')",
                         (legacy_entry,E['controls']['legacy_owner'],E['controls']['legacy_case']))
        state['phases']['safe_stop_preserves_issued_record']='PASS'
        plain={'predmet_id':E['controls']['legacy_case'],'entry_ids':[legacy_entry],
            'klijent_naziv':'SYNTHETIC ordinary legacy client','pdv_stopa':0,'datum_dospeca':'2030-04-09'}
        old=response(client.post('/billing/faktura',headers={'Authorization':'Bearer SYNTHETIC-LEGACY'},json=plain),200,'LEGACY_AFTER_SQL174')
        legacy_id=old['faktura']['id']
        with psycopg.connect(**cluster.db,autocommit=True) as conn:
            actual=conn.execute('SELECT user_id::text,predmet_id::text,iznos_sa_pdv::text,status,output10_key FROM fakture WHERE id=%s',(legacy_id,)).fetchone()
            check(actual==(E['controls']['legacy_owner'],E['controls']['legacy_case'],'1200.50','nacrt',None),'LEGACY_REAL_PG_INVOICE')
            linked=conn.execute('SELECT faktura_id::text,obracunato FROM billing_entries WHERE id=%s',(legacy_entry,)).fetchone()
            check(linked==(legacy_id,True),'LEGACY_REAL_PG_ENTRY_LINK')
        state['phases']['ordinary_writer_after174_and_off']='PASS'
        state['network_observation']=response(client.get('/__output10/observation',headers=headers),200,'NETWORK')['network']
        check(state['network_observation']['unexpected_outbound_attempts']==0,'NO_EXTERNAL_ATTEMPTS')
        state['status']='PASS_LOCAL_PG_SCOPED'
    except BaseException as exc:
        state['status']='FAIL';state['failure']={'phase':phase,'class':type(exc).__name__,'sqlstate':getattr(exc,'sqlstate',None),
          'assertion':str(exc) if isinstance(exc,AssertionError) else None,
          'location':[{'file':Path(t.filename).name,'line':t.lineno,'function':t.name} for t in traceback.extract_tb(exc.__traceback__)[-4:]]}
        if cluster.failure:state['native_failure']=cluster.failure
    finally:
        if client:client.close()
        state['cleanup']={'api_stopped':stop(app)}
        for log in logs:log.close()
        try:state['cleanup']['postgres']=cluster.cleanup()
        except BaseException as exc:state['cleanup']['error']=type(exc).__name__;state['status']='FAIL'
        # Preserve logs privately; erase only generated credentials after child stop.
        for name in ('app.json','committed.json','claim.json'):(runtime/name).unlink(missing_ok=True)
        os.environ.clear();os.environ.update(old_env)
        state['source_unchanged_during_run']=fingerprint()==state['execution_source']
        if not state['source_unchanged_during_run']:
            state['status']='FAIL';state['failure']={'phase':'SOURCE_CHANGED_DURING_EXECUTION'}
        save()
    print(json.dumps({'status':state['status'],'manifest':str(folder/'manifest.json'),'phases':state['phases'],
                      'failure':state.get('failure'),'cleanup':state['cleanup']}))
    return 0 if state['status']=='PASS_LOCAL_PG_SCOPED' else 1

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True);parser.add_argument('--different-keys',action='store_true')
    args=parser.parse_args();raise SystemExit(run(args.output,args.different_keys))
