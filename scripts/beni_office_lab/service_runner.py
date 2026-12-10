"""Narrow S02 service test, reusing the existing owned Supabase launcher.

No production settings, paid services, public artifacts, historical suite or
provider transports. One disposable cycle; exact resources cleaned on failure.
"""
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts/r13_ci_lab'))
from scripts.r13_ci_lab import runner as lab
from scripts.r13_ci_lab.schema import baseline_statements


def schema_sql(s,name,text,*,operator="postgres"):
    """DDL-only diagnostic, before fixture content/credentials are created.

    Keep the real psql transport failure as well as SQL ERROR; a disconnected
    server is not necessarily an ERROR line and must not be treated as PASS.
    """
    lab.verify(s)
    p=lab.compose(s,'exec','-T','db','psql','-U',operator,'-d','postgres','-v','ON_ERROR_STOP=1','--echo-errors','-q',data=text,check=False)
    if p.returncode:
        lab.save('s02-ddl-failure.json',{'source':name,'exit':p.returncode,
            'ddl_only_diagnostic':lab.sanitized((p.stdout+p.stderr)[-3500:])})
        # This phase precedes any synthetic document/user/token fixture.
        lab.startup_diagnostics(s)
        raise RuntimeError('S02_SCHEMA_DDL_FAILED')


def run():
    checkout=None
    if os.environ.get('R13_S09_ARCHIVE') is not None:
        from scripts.beni_office_lab.ci_identity import s09_source,s09_checkout
        s09_source()
        checkout=s09_checkout(ROOT)
    lab.preflight()
    s05=os.environ.get('R13_S05')=='1'
    s06=os.environ.get('R13_S06')=='1'
    s08=os.environ.get('R13_S08')=='1'
    archive_mode=os.environ.get('R13_S09_ARCHIVE')
    assert archive_mode in (None,'A','B'),'S09_ARCHIVE_INVALID_MODE'
    s09_archive=archive_mode is not None
    calibration=os.environ.get('R13_S09_ARCHIVE_CALIBRATION')
    assert calibration in (None,'1') and (calibration is None or s09_archive),'S09_INVALID_CALIBRATION'
    if s09_archive:
        assert os.environ.get('GITHUB_HEAD_REF') in ('codex/beni-s09-archive-closure-20261207','codex/beni-s09-s10-review-local-20261210'),'S09_ARCHIVE_APPROVED_SOURCE_REQUIRED'
        assert not s08 and not s05 and not s06 and all(os.environ.get(k)!='1' for k in ('R13_S03','R13_S04','R13_S09')),'S09_ARCHIVE_NO_OTHER_ACTIVATION'
    if s08:
        assert os.environ.get('GITHUB_HEAD_REF')=='codex/beni-office-sprint-08','S08_APPROVED_SOURCE_REQUIRED'
        assert not s05 and not s06 and os.environ.get('R13_S04')!='1','S08_NO_OTHER_ACTIVATION'
    browser_lab=s06 or os.environ.get('R13_S03')=='1' or os.environ.get('R13_S04')=='1'
    if s06:
        assert os.environ.get('GITHUB_HEAD_REF')=='codex/beni-office-sprint-06','S06_APPROVED_SOURCE_REQUIRED'
        assert not s05 and os.environ.get('R13_S04')!='1','S06_NO_MAILBOX_OR_PUSH_ACTIVATION'
    if s05:
        assert os.environ.get('GITHUB_HEAD_REF')=='codex/beni-office-sprint-05','S05_APPROVED_SOURCE_REQUIRED'
        assert os.environ.get('R13_S04')=='1','S05_REQUIRES_S04_BASELINE'
    # Replace inherited historical-suite inventory with this execution's
    # actual SQL list. No151/152/153 or historical acceptance is run here.
    sources=[(label,text) for label,text in baseline_statements()]
    source=json.loads((lab.RESULTS/'source.json').read_text(encoding='utf-8'))
    if not isinstance(source,dict):raise ValueError('S09_CI_CHECKOUT_SOURCE_INVALID')
    if checkout and any(source.get(k)!=checkout[k] for k in ('execution_sha','tree')):
        raise ValueError('S09_CI_CHECKOUT_PREFLIGHT_DRIFT')
    source.update({'execution_sha':os.environ['GITHUB_SHA'],'head_sha':os.environ['R13_HEAD_SHA'],
        'base_sha':os.environ['R13_BASE_SHA'],'suite':'S09 actual legacy archive' if s09_archive else 'S08 source archive' if s08 else 'S06 Office first draft and instruction' if s06 else (('S04 scoped mailbox admission' if os.environ.get('R13_S04')=='1' else 'S03 durable recovery') if (os.environ.get('R13_S03')=='1' or os.environ.get('R13_S04')=='1') else 'S02 resources only'),
        'bootstrap':[{'source':label,'sha256':hashlib.sha256(text.encode()).hexdigest()} for label,text in sources],
        'release_files':['156_beni_office_mandates.sql','157_beni_office_resources.sql','158_beni_office_controls.sql','159_beni_office_operation_guard.sql','160_beni_office_intake_queue.sql','161_beni_office_worker_reads.sql','162_beni_office_intake_results.sql','163_beni_office_transfer_outcomes.sql','164_beni_office_result_readback.sql','165_beni_office_delegation_provenance.sql'],
        'new_spend':0,'historical_13_4':'NOT_CLAIMED','cloud_configuration':'NOT_VERIFIED'})
    if checkout:source.update(checkout)
    lab.save('source.json',source)
    if os.environ.get('R13_S04')=='1':
        lab.save('S04-additive-schema.json',{'files':[
            {'path':'migrations/'+name,'bytes':len((ROOT/'migrations'/name).read_bytes()),
             'sha256':hashlib.sha256((ROOT/'migrations'/name).read_bytes()).hexdigest()}
            for name in ('154_beni_mailbox_connections.sql','166_beni_office_mailbox_admission.sql')],
            'old156_165_unchanged':True,'production_applied':False})
    upstream=lab.download()
    lab.run(['docker','pull','python:3.11-slim'],timeout=240)
    ref=json.loads(lab.run(['docker','image','inspect','python:3.11-slim']).stdout)[0]['RepoDigests'][0]
    dockerfile=lab.BASE/'Dockerfile.s02';text=(ROOT/'Dockerfile').read_text()
    pin=next(p for p in (ROOT/'requirements-dev.txt').read_text().splitlines() if p.startswith('psycopg[binary]=='))
    dockerfile.write_text(text.replace('FROM python:3.11-slim\n','FROM '+ref+'\n',1)+"\nRUN pip install --no-cache-dir '"+pin+"'\n"+
        'ENV TIKTOKEN_CACHE_DIR=/opt/vindex-r13-tokenizer\n'+
        'RUN python -c "import json,tiktoken; from tiktoken.load import read_file_cached; '+
        "s=json.load(open('scripts/r13_ci_lab/sources.json'))['tokenizer']; "+
        "read_file_cached(s['url'],s['sha256']); tiktoken.get_encoding(s['name'])"+'"\n')
    if browser_lab:
        # Reuse the existing pinned browser in a separate TEST-image venv.
        # Production Dockerfile/dependencies and host installs stay unchanged.
        with dockerfile.open('a') as file:
            file.write('\nRUN python -m venv /opt/vindex-s17-browser && '
                       '/opt/vindex-s17-browser/bin/python -m pip install --no-cache-dir -r /app/requirements-browser.txt && '
                       'PLAYWRIGHT_BROWSERS_PATH=/opt/vindex-s17-browser-binaries '
                       '/opt/vindex-s17-browser/bin/python -m playwright install --with-deps chromium\n')
    lab.run(['docker','build','-f',str(dockerfile),'-t',lab.app_tag(),'--label','vindex.r13.run='+os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT'],'.'],timeout=1200)
    s=lab.prepare(1,upstream)
    try:
        lab.compose(s,'pull','--quiet','db','auth','rest','storage','api-gw',timeout=600)
        conf=json.loads(Path(s['compose']).read_text())
        for svc in conf['services'].values():
            svc['image']=json.loads(lab.run(['docker','image','inspect',svc['image']]).stdout)[0]['Id']
        Path(s['compose']).write_text(json.dumps(conf))
        lab.compose(s,'up','-d','--pull','never','db','auth','rest','storage','api-gw',timeout=300)
        lab.verify(s);lab.ready(s)
        for label,sql in baseline_statements():
            try:lab.sql(s,sql)
            except Exception:
                lab.save('s02-bootstrap-source.json',{'source':label});raise
        if os.environ.get('R13_S04')=='1':
            schema_sql(s,'154_beni_mailbox_connections.sql',(ROOT/'migrations/154_beni_mailbox_connections.sql').read_text())
        for name in ('156_beni_office_mandates.sql','157_beni_office_resources.sql','158_beni_office_controls.sql','159_beni_office_operation_guard.sql','160_beni_office_intake_queue.sql','161_beni_office_worker_reads.sql','162_beni_office_intake_results.sql','163_beni_office_transfer_outcomes.sql','164_beni_office_result_readback.sql','165_beni_office_delegation_provenance.sql'):
            data=(ROOT/'migrations'/name).read_bytes();schema_sql(s,name,data.decode())
            lab.save('s02-'+name+'.json',{'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)})
        if s09_archive:
            raw=(ROOT/'docs/v2-execution/S09_INTAKE_FAIRNESS_PROPOSAL.sql').read_bytes()
            query="SELECT jsonb_build_object('body',md5(prosrc),'owner',proowner::regrole::text,'config',proconfig,'acl',proacl::text) FROM pg_proc WHERE oid='public.claim_intake_job(text,text)'::regprocedure"
            def claim_state():
                return json.loads(lab.compose(s,'exec','-T','db','psql','-U','postgres','-d','postgres','-At','-c',query).stdout.strip())
            before=claim_state()
            schema_sql(s,'S09-owned-ACL-negative','GRANT EXECUTE ON FUNCTION public.claim_intake_job(text,text) TO PUBLIC;')
            drift=claim_state()
            rejected=lab.compose(s,'exec','-T','db','psql','-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1','-q',data=raw.decode(),check=False)
            assert rejected.returncode!=0 and 'S09_CLAIM_AUTH_REVIEW' in rejected.stderr,'S09_ACL_DRIFT_NOT_REJECTED'
            assert claim_state()==drift,'S09_REJECTED_DDL_CHANGED_FUNCTION'
            schema_sql(s,'S09-owned-ACL-restore','REVOKE EXECUTE ON FUNCTION public.claim_intake_job(text,text) FROM PUBLIC;')
            assert claim_state()==before,'S09_ACL_RESTORE_MISMATCH'
            schema_sql(s,'S09_INTAKE_FAIRNESS_PROPOSAL.sql',raw.decode())
            after=claim_state()
            assert after['body']=='849bf89bb8af131c56badf9892ac2013' and {k:v for k,v in after.items() if k!='body'}=={k:v for k,v in before.items() if k!='body'}
            lab.save('S09-fairness-proposal.json',{'outcome':'PASS','sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'predecessor':before,'candidate':after,'extra_public_execute_rejected_before_ddl':True,'production_applied':False})
        if s08:
            raw=(ROOT/'docs/v2-execution/S08_DOCUMENT_PROVENANCE_PROPOSAL.sql').read_bytes()
            # Owned LAB drift only. A weakened effective ACL must reject before
            # the additive column/function writes; no production query or grant.
            # Only the existing privileged LAB setup operator introduces/restores
            # this deliberate drift. Actual proposal still runs as postgres;
            # scoped API/worker identities and rights remain unchanged.
            probe="SELECT jsonb_build_object('column_present',EXISTS(SELECT FROM pg_attribute WHERE attrelid='public.intake_documents'::regclass AND attname='source_provenance' AND NOT attisdropped),'body_md5',(SELECT md5(prosrc) FROM pg_proc WHERE oid='public.beni_office_receive(jsonb)'::regprocedure))"
            before=json.loads(lab.compose(s,'exec','-T','db','psql','-U','postgres','-d','postgres','-At','-c',probe).stdout.strip())
            schema_sql(s,'S08-owned-ACL-negative',"GRANT EXECUTE ON FUNCTION public.beni_office_receive(jsonb) TO PUBLIC;",operator='supabase_admin')
            rejected=lab.compose(s,'exec','-T','db','psql','-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1','-q',data=raw.decode(),check=False)
            after=json.loads(lab.compose(s,'exec','-T','db','psql','-U','postgres','-d','postgres','-At','-c',probe).stdout.strip())
            assert rejected.returncode!=0 and 'S08_FUNCTION_AUTH_REQUIRES_REVIEW' in rejected.stderr,'S08_ACL_DRIFT_NOT_REJECTED'
            assert before==after and not after['column_present'],'S08_REJECTED_PREFLIGHT_CHANGED_SCHEMA'
            schema_sql(s,'S08-owned-ACL-restoration',"REVOKE EXECUTE ON FUNCTION public.beni_office_receive(jsonb) FROM PUBLIC;",operator='supabase_admin')
            lab.save('S08-preflight-negative.json',{'outcome':'PASS','extra_public_execute_rejected':True,'column_absent_after_rejection':True,'function_body_unchanged':True,'scope':'owned disposable LAB only'})
            schema_sql(s,'S08_DOCUMENT_PROVENANCE_PROPOSAL.sql',raw.decode())
            lab.save('S08-schema.json',{'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'production_applied':False,'prior_migrations_unchanged':True})
        if s06:
            original=(ROOT/'migrations/152_n06_pending_publication.sql').read_text()
            # Exact existing N06 publisher/guard, explicitly projected LAB
            # dependency. No claim to full152/source-trigger parity.
            fragments=["ALTER TABLE public.predmeti ADD COLUMN n06_source_revision bigint NOT NULL DEFAULT 0;",
                original[original.index('CREATE FUNCTION public.n06_publish_client_reply_if_current('):original.index('-- R6 native RED:')],
                original[original.index('CREATE FUNCTION public.n06_guard_pending_workpack_row()'):]]
            for index,text in enumerate(fragments):
                schema_sql(s,'S06-existing-N06-fragment-'+str(index),text)
            preflight=lab.compose(s,'exec','-T','db','psql','-U','postgres','-d','postgres','-At','-c',
                "SELECT jsonb_build_object('operator_is_postgres',current_user='postgres','membership_rows',(SELECT count(*) FROM pg_auth_members WHERE roleid='beni_office_store'::regrole AND member=current_user::regrole),'membership_is_admin_only',NOT EXISTS(SELECT FROM pg_auth_members m WHERE roleid='beni_office_store'::regrole AND member=current_user::regrole AND (m.admin_option AND m.grantor<>current_user::regrole AND to_jsonb(m)->>'inherit_option'='false' AND to_jsonb(m)->>'set_option'='false') IS NOT TRUE),'new_table_absent',to_regclass('public.beni_office_replies') IS NULL,'publisher_present',to_regprocedure('public.n06_publish_client_reply_if_current(uuid,uuid,bigint,jsonb)') IS NOT NULL,'operation_present',to_regprocedure('public.beni_office_operation(jsonb)') IS NOT NULL,'revision_column',EXISTS(SELECT FROM pg_attribute WHERE attrelid='public.predmeti'::regclass AND attname='n06_source_revision' AND NOT attisdropped),'settings_column',EXISTS(SELECT FROM pg_attribute WHERE attrelid='public.kancelarije'::regclass AND attname='settings' AND NOT attisdropped))")
            lab.save('S06-before-proposal.json',json.loads(preflight.stdout.strip()))
            raw=(ROOT/'docs/v2-execution/S06_OFFICE_REPLY_PROPOSAL.sql').read_bytes()
            schema_sql(s,'S06_OFFICE_REPLY_PROPOSAL.sql',raw.decode())
            lab.save('S06-schema.json',{'path':'docs/v2-execution/S06_OFFICE_REPLY_PROPOSAL.sql','sha256':hashlib.sha256(raw).hexdigest(),
                'bytes':len(raw),'owner':'postgres closed bridge; explicit metadata rights, no application membership/key',
                'production_applied':False,'production_operator':'NOT_QUALIFIED','full152_parity':False})
        if os.environ.get('R13_S04')=='1':
            # Owned LAB metadata only, before any users/tokens/content fixture.
            diagnostic=lab.compose(s,'exec','-T','db','psql','-U','postgres','-d','postgres','-At','-c',
                "SELECT jsonb_build_object('operator_is_postgres',current_user='postgres','lab_ddl_owner_available',EXISTS(SELECT FROM pg_roles WHERE rolname='supabase_admin' AND rolsuper AND rolcanlogin), 'explicit_store_member',EXISTS(SELECT FROM pg_auth_members WHERE roleid='beni_office_store'::regrole AND member=current_user::regrole), 'mailbox_schema_present',to_regclass('public.beni_mailbox_connections') IS NOT NULL,'s04_absent',to_regclass('public.beni_office_mailbox_grants') IS NULL,'predecessors',(SELECT jsonb_object_agg(proname,md5(prosrc)) FROM pg_proc WHERE oid IN(to_regprocedure('public.beni_office_allowed(uuid,text,text)'),to_regprocedure('public.beni_office_operation(jsonb)'),to_regprocedure('public.beni_office_actor(uuid,uuid)'))))")
            metadata=json.loads(diagnostic.stdout.strip());lab.save('S04-before166.json',metadata)
            assert metadata['lab_ddl_owner_available'],'S04_AUTHORIZED_LAB_DDL_OWNER_UNAVAILABLE'
            schema_sql(s,'166_beni_office_mailbox_admission.sql',(ROOT/'migrations/166_beni_office_mailbox_admission.sql').read_text(),operator='supabase_admin')
            # Explicit READ-ONLY LAB observer, never an application identity.
            # This grant is outside the proposed production SQL166.
            schema_sql(s,'S04-owned-observer','GRANT SELECT ON public.beni_office_mailbox_grants TO postgres;',operator='supabase_admin')
            lab.save('S04-DDL-operator.json',{'operator':'existing owned LAB supabase_admin, DDL only','runtime_operator_changed':False,'new_login_or_role':False,'production_operator':'NOT_QUALIFIED','lab_observer':'postgres: SELECT synthetic grant metadata only; outside SQL166'})
        if s05:
            dependency=(ROOT/'migrations/057_active_orphaned_tables.sql').read_text()
            start=dependency.index('CREATE TABLE IF NOT EXISTS public.push_subscriptions (')
            fragment=dependency[start:dependency.index('CREATE TABLE IF NOT EXISTS public.uploaded_documents (',start)]
            schema_sql(s,'S05-existing-push-dependency',fragment)
            for name in ('s05_notice_proposal.sql','s05_delivery_proposal.sql','s05_watchdog_proposal.sql'):
                raw=(ROOT/'scripts/beni_office_lab'/name).read_bytes()
                schema_sql(s,name,raw.decode())
                lab.save('S05-'+name+'.json',{'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'production_applied':False})
        if browser_lab:
            owner=(Path(s['folder'])/'control').stat()
            assert owner.st_uid==os.getuid(),'S03_CONTROL_OWNER_MISMATCH'
            lab.save('S03-producer-ownership.json',{'producer_uid':os.getuid(),'producer_gid':os.getgid(),
                'control_owner_uid':owner.st_uid,'scope':'new one-shot producer and its future files only',
                'existing_app_identity_changed':False,'database_role_changed':False,'old_denied_file_accessed':False})
        if s09_archive:
            result=lab.compose(s,'run','--rm','--no-deps','app','env','VINDEX_S09_ARCHIVE_MODE='+os.environ['R13_S09_ARCHIVE'],*(['VINDEX_S09_ARCHIVE_CALIBRATION=1'] if calibration=='1' else []),'python','-m','scripts.beni_office_lab.resource_service',check=False,timeout=2100)
        else:
            result=lab.compose(s,'run','--rm','--no-deps',*(['--user',str(os.getuid())+':'+str(os.getgid())] if browser_lab else []),'app',*(['env','VINDEX_S04_QUALIFICATION=1' if os.environ.get('R13_S04')=='1' else 'VINDEX_S03_QUALIFICATION=1'] if (os.environ.get('R13_S03')=='1' or os.environ.get('R13_S04')=='1') else []),*(['env','VINDEX_S06_QUALIFICATION=1'] if s06 else []),*(['env','VINDEX_S08_QUALIFICATION=1'] if s08 else []),*(['env','VINDEX_S09_QUALIFICATION=1'] if os.environ.get('R13_S09')=='1' and s08 else []),*(['VINDEX_S05_QUALIFICATION=1'] if s05 else []),'python','-m','scripts.beni_office_lab.resource_service',check=False,timeout=2100 if s08 and os.environ.get('R13_S09')=='1' else 1000 if s05 else 720)
        # Export only prefixed, content-free structured outcomes.
        for line in result.stdout.splitlines():
            if line.startswith(('S02_SERVICE_RESULT ','S02_SERVICE_FAILURE ','S02_PROBE_FAILURE ','S02_PHASE_RESULT ','S02_API_START_FAILURE ','S02_API_CONTROL_DIAGNOSTIC ','S03_PHASE_RESULT ','S04_LAB_RPC_DIAGNOSTIC ','S05_PHASE_RESULT ','S06_PHASE_RESULT ','S08_PHASE_RESULT ','S09_PHASE_RESULT ','S09_ARCHIVE_PHASE ')):print(line,flush=True)
        if (os.environ.get('R13_S03')=='1' or os.environ.get('R13_S04')=='1'):
            prefix='S04' if os.environ.get('R13_S04')=='1' else 'S03'
            output=Path(s['folder'])/'control'/(prefix.lower()+'-output')
            for name in ('result-desktop.png','result-390.png','failure.png','browser-proof.json'):
                source=output/name
                if source.exists():
                    assert not source.is_symlink() and source.stat().st_size<10000000 and source.stat().st_uid==os.getuid()
                    (lab.RESULTS/(prefix+'-'+name)).write_bytes(source.read_bytes())
        if s05:
            output=Path(s['folder'])/'control'/'s05-output'
            for name in ('result-desktop.png','result-390.png','failure.png','browser-proof.json'):
                source=output/name
                if source.exists():
                    assert not source.is_symlink() and source.stat().st_size<10000000 and source.stat().st_uid==os.getuid()
                    (lab.RESULTS/('S05-'+name)).write_bytes(source.read_bytes())
        if s06:
            output=Path(s['folder'])/'control'/'s06-output'
            for name in ('result-desktop.png','result-390.png','failure.png','browser-proof.json'):
                source=output/name
                if source.exists():
                    assert not source.is_symlink() and source.stat().st_size<10000000 and source.stat().st_uid==os.getuid()
                    (lab.RESULTS/('S06-'+name)).write_bytes(source.read_bytes())
        assert result.returncode==0,'S02_SERVICE_ACCEPTANCE_FAILED'
        # Inspect only owned synthetic services. Never publish raw service
        # logs (they may contain setup metadata). A zero application log is
        # not used as proof about PostgreSQL/PostgREST/Storage telemetry.
        logs=lab.compose(s,'logs','--no-color','db','rest','storage',check=False,timeout=30)
        assert logs.returncode==0,'S02_LOG_OBSERVER_FAILED'
        markers=['SINTETICKI TEST','SYNTHETIC-A.png','SYNTHETIC-B.png','LEAK_SENTINEL_PRIVATE_MODEL_OUTPUT','P 1234/2026','314159','271828']
        if s09_archive:markers.extend(['NIGHT BATCH SOURCE','NIGHT CORRUPTED','NIGHT INVALID UTF8'])
        counts={str(i):logs.stdout.count(marker)+logs.stderr.count(marker) for i,marker in enumerate(markers)}
        print('S02_PHASE_RESULT '+json.dumps({'criterion':'S02-09_SERVICE_LOGS','observed_bytes':len(logs.stdout)+len(logs.stderr),
            'content_marker_matches':sum(counts.values()),'outcome':'PASS' if not any(counts.values()) else 'FAIL'}),flush=True)
        assert not any(counts.values()),'S02_CONTENT_FOUND_IN_SERVICE_LOG'
    finally:
        assert lab.cleanup(s),'S02_OWNED_CLEANUP_FAILED'


if __name__=='__main__':
    try:run()
    except Exception as exc:
        print('S02_RUNNER_FAILURE '+json.dumps({'type':type(exc).__name__}),flush=True)
        code=1
    else:code=0
    for p in sorted(lab.RESULTS.glob('*.json')):
        print('S02_LAB_EVIDENCE '+json.dumps({'file':p.name,'data':json.loads(p.read_text())}),flush=True)
    raise SystemExit(code)
