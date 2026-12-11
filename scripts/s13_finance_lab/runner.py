"""One clean invocation: owned PostgreSQL + existing API -> cleanup.

No network install, external DSN, production environment or legacy cluster
adoption. A second identical invocation proves clean reproducibility.
"""
import ctypes
from datetime import datetime,timedelta,timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
import traceback
from uuid import uuid4

from scripts.test_db import pronadji_pg_bin,_exe,_pokreni

ROOT=Path(__file__).resolve().parents[2]

def write(path,data):
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    temporary.replace(path)

def clean_env():
    names=('PATH','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','USERPROFILE','APPDATA','LOCALAPPDATA','PROGRAMFILES','PROGRAMFILES(X86)')
    env={k:os.environ[k] for k in names if k in os.environ}
    env.update(PYTHON_DOTENV_DISABLED='1',PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',
        PYTHONPATH=str(ROOT),OPENAI_API_KEY='SYNTHETIC_LOCAL_DISABLED',
        SUPABASE_URL='http://127.0.0.1:1',SUPABASE_SERVICE_KEY='SYNTHETIC_DISABLED',
        FOUNDER_EMAILS='synthetic@example.invalid')
    cache=os.environ.get('TIKTOKEN_CACHE_DIR')
    if cache:env['TIKTOKEN_CACHE_DIR']=cache
    return env

def identity():
    # This explicit local checkout may have been created by the sandbox user.
    # Trust only this known path for these read-only Git commands, never globally.
    def git(*args):return subprocess.check_output(['git','-c','safe.directory='+str(ROOT),*args],cwd=ROOT,text=True).strip()
    return {'sha':git('rev-parse','HEAD'),'tree':git('rev-parse','HEAD^{tree}'),
            'clean':not bool(git('status','--porcelain'))}

def preflight():
    if (ROOT/'.env').exists():raise RuntimeError('S13_ENV_FILE_REFUSED')
    if os.name=='nt' and ctypes.windll.shell32.IsUserAnAdmin():raise RuntimeError('S13_NON_ELEVATED_SESSION_REQUIRED')
    if os.name!='nt' and os.geteuid()==0:raise RuntimeError('S13_NON_ROOT_REQUIRED')
    if sys.version_info[:2] not in ((3,11),(3,12),(3,13)):raise RuntimeError('S13_PYTHON_311_TO_313_REQUIRED')
    for name in ('psycopg','httpx','jwt','uvicorn','fastapi'):
        if importlib.util.find_spec(name) is None:raise RuntimeError('S13_MISSING_DEPENDENCY_'+name.upper())
    pg=pronadji_pg_bin()
    if not pg or any(not (pg/_exe(n)).is_file() for n in ('initdb','pg_ctl','psql')):
        raise RuntimeError('S13_POSTGRES_TOOLS_REQUIRED')
    versions={}
    for name,path in [('postgres',pg/_exe('pg_ctl'))]:
        result=_pokreni([str(path),'--version'],timeout=15)
        if result.returncode:raise RuntimeError('S13_BINARY_VERSION_UNAVAILABLE_'+name.upper())
        versions[name]=result.stdout.strip()
    if '17.' not in versions['postgres']:raise RuntimeError('S13_POSTGRES_17_REQUIRED')
    source=identity()
    if not source['clean']:raise RuntimeError('S13_CLEAN_COMMITTED_SOURCE_REQUIRED')
    result=subprocess.run([sys.executable,'-m','scripts.s13_finance_lab.dependency_probe'],
        cwd=ROOT,env=clean_env(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60)
    if result.returncode or b'S13_DEPENDENCIES_IMPORT_OFFLINE_OK' not in result.stdout:
        raise RuntimeError('S13_OFFLINE_IMPORT_PREREQUISITE_FAILED')
    return pg,source,{**versions,'python':sys.version.split()[0],
        'pg_ctl_sha256':hashlib.sha256((pg/_exe('pg_ctl')).read_bytes()).hexdigest()}

def stop(proc):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:proc.wait(timeout=10)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
    return proc is None or proc.poll() is not None


def app_command(config):
    # Windows venv python.exe is a redirector: terminating it alone leaves its
    # interpreter child alive. Start the real executable with this interpreter's
    # already installed package path; Popen.pid is then the actual HTTP process.
    code="import json,runpy,site,sys;sys.path[:]=json.loads(sys.argv.pop(1));[site.addsitedir(p) for p in list(sys.path) if p.endswith('site-packages')];runpy.run_module('scripts.s13_finance_lab.app',run_name='__main__')"
    return [getattr(sys,'_base_executable',sys.executable),'-c',code,json.dumps(sys.path),str(config)]

def wait_http(client,path,headers=None):
    until=time.monotonic()+45
    while time.monotonic()<until:
        try:
            if client.get(path,headers=headers).status_code==200:return
        except Exception:pass
        time.sleep(0.1)  # bounded read-only startup polling, not a test rerun
    raise RuntimeError('S13_LOCAL_SERVICE_START_TIMEOUT')

def output_path(value):
    requested=Path(value).absolute()
    for part in (requested,*requested.parents):
        if part.is_symlink() or getattr(part,'is_junction',lambda:False)():
            raise ValueError('S13_OUTPUT_LINK_REFUSED')
    resolved=requested.resolve()
    if resolved==ROOT or ROOT in resolved.parents:
        raise ValueError('S13_OUTPUT_INSIDE_SOURCE_REFUSED')
    return resolved

def run(output,*,preflight_only=False):
    try:pg,source,versions=preflight()
    except Exception as exc:
        print(json.dumps({'status':'BLOCKED','phase':'PREFLIGHT','code':str(exc) if str(exc).startswith('S13_') else type(exc).__name__,
                          'database_writes':'NOT_STARTED'}));return 2
    if preflight_only:
        print(json.dumps({'status':'READY_PREFLIGHT','database_writes':'NOT_STARTED','candidate':source,'tools':versions}));return 0
    # No dirs, secrets or DB files exist before all static/import prerequisites.
    from scripts.s13_finance_lab.owned import OwnedPostgres,free_port,exact_child
    from scripts.s13_finance_lab.schema import apply,seed,manifest
    from scripts.s13_finance_lab.scenarios import run as exercise
    import psycopg
    import jwt
    import httpx
    try:output=output_path(output)
    except ValueError as exc:
        print(json.dumps({'status':'BLOCKED','code':str(exc),'database_writes':'NOT_STARTED'}));return 2
    output.mkdir(parents=True,exist_ok=True)
    run_id=uuid4().hex;folder=output/run_id
    folder.mkdir(exist_ok=False);runtime=folder/'runtime';runtime.mkdir()
    state={'run_id':run_id,'candidate':source,'tools':versions,'steps':{'1':'NOT_RUN','5':'NOT_RUN','6':'NOT_RUN'},
        'command':['python','scripts/test_db.py','s13','--output',str(output)],
        'started_at_utc':datetime.now(timezone.utc).isoformat(),
        'schema':manifest(),'scope':'S13_SYNTHETIC_N5_N6_ONLY','production_access':False,
        'auth':'SIGNED_LOCAL_JWT_STAND_IN_NOT_GOTRUE','api_database_role':'service_role as existing legacy API; separate real authenticated RLS controls',
        'bank_sef_sending':'NOT_RUN','s12':'NOT_RERUN_REVIEWED_FIXTURE_PRECONDITION',
        'new_paid_services':False,'cleanup':{'status':'NOT_RUN'},'repeat_from_zero':'NOT_RUN'}
    def save(name,data,binary=False):
        if binary:(folder/name).write_bytes(data)
        else:write(folder/name,data)
    save('manifest.json',state)
    cluster=OwnedPostgres(runtime,pg,run_id);api=None;handles=[];client=None;phase='ISOLATION'
    env=clean_env();original_env=dict(os.environ)
    # Canonical native command helper must not inherit PG/production variables.
    os.environ.clear();os.environ.update(env)
    try:
        state['isolation']=cluster.start();save('manifest.json',state)
        phase='SCHEMA'
        expected_path=ROOT/'tests/fixtures/s13_finance_case.json'
        expected=json.loads(expected_path.read_text(encoding='utf-8'))
        state['expected_manifest_sha256']=hashlib.sha256(expected_path.read_bytes()).hexdigest()
        auth_password=secrets.token_hex(24);secret=secrets.token_hex(32)
        with psycopg.connect(**cluster.db,autocommit=True) as conn:
            apply(conn,auth_password);refs=seed(conn,run_id,expected)
            actual=conn.execute("SELECT c.relname,c.relrowsecurity FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relname IN ('predmeti','billing_entries','fakture','staging_memory','v2_mutation_idempotency') ORDER BY c.relname").fetchall()
            assert len(actual)==5 and all(r[1] for r in actual)
            state['schema_rls']=[list(r) for r in actual]
            assert conn.execute('SELECT count(*) FROM billing_entries').fetchone()[0]==0
            role=conn.execute("SELECT rolsuper,rolbypassrls,rolinherit FROM pg_roles WHERE rolname='s13_lab_runtime'").fetchone()
            assert role==(False,False,False)
            state['runtime_login']={'superuser':role[0],'bypassrls':role[1],'inherit':role[2]}
        state['synthetic_refs']=refs
        def token(uid,role):
            now=datetime.now(timezone.utc)
            return jwt.encode({'sub':uid,'role':role,'aud':'authenticated','iss':'vindex-s13-local',
                'email':'synthetic@example.invalid','iat':now,'exp':now+timedelta(minutes=15)},secret,algorithm='HS256')
        tokens={key:token(refs[key],'authenticated') for key in ('actor_a','actor_b')}
        api_port=free_port()
        runtime_db={**cluster.db,'user':'s13_lab_runtime','password':auth_password}
        private={'scope':'S13_SYNTHETIC_LOCAL_ONLY','jwt_secret':secret,'runtime_db':runtime_db,
            'users':[refs['actor_a'],refs['actor_b']],'db_port':cluster.port,
            'api_port':api_port,'network_file':str(runtime/'network.json')}
        config=runtime/'app.json';write(config,private);config.chmod(0o600)
        app_env={**env,'FIELD_ENCRYPTION_KEY':secrets.token_hex(32)}
        client=httpx.Client(base_url='http://127.0.0.1:'+str(api_port),trust_env=False,timeout=10)
        def launch():
            nonlocal api
            log=(runtime/('app-'+uuid4().hex+'.log')).open('wb');handles.append(log)
            api=subprocess.Popen(app_command(config),
                cwd=ROOT,env=app_env,stdout=log,stderr=subprocess.STDOUT)
            wait_http(client,'/billing/entries?predmet_id='+refs['matter'],{'Authorization':'Bearer '+tokens['actor_a']})
            observed=client.get('/__s13/observation',headers={'Authorization':'Bearer '+tokens['actor_a']}).json()
            assert observed['pid']==api.pid, 'S13_API_PROCESS_OWNER_MISMATCH'
            return api.pid
        def restart():
            old=api.pid
            assert stop(api)
            pid=launch();assert pid!=old
            return pid
        phase='API_START';launch()
        state['steps']['1']='PASS';state['owned_processes']={'api_initial':api.pid}
        state['database_transport']='native psycopg query adapter; actual PostgreSQL, not PostgREST qualification'
        save('manifest.json',state)
        phase='STEP5'
        result=exercise(client,tokens,runtime_db,cluster.db,refs,expected,restart,save)
        state['steps'].update({'5':result['step5'],'6':result['step6']})
        state['network']=result['network'];state['status']='PASS_LOCAL_SCOPED'
    except Exception as exc:
        # Step5 is durably gated before step6. Preserve a completed step on a
        # later failure without calling an unexecuted step PASS.
        if (folder/'step5.json').exists():
            state['steps']['5']='PASS';state['steps']['6']='FAIL';phase='STEP6'
        elif phase=='STEP5':state['steps']['5']='FAIL'
        if state['steps']['1']!='PASS':state['steps']['1']='FAIL'
        state['status']='FAIL';state['failure']={'phase':phase,'type':type(exc).__name__,
            'location':[{'file':Path(t.filename).name,'line':t.lineno,'function':t.name} for t in traceback.extract_tb(exc.__traceback__)[-4:]]}
        if getattr(exc,'sqlstate',None):state['failure']['sqlstate']=exc.sqlstate
        if cluster.failure:state['failure']['native']=cluster.failure
    finally:
        phase_cleanup={}
        try:
            if client:client.close()
            phase_cleanup['api_stopped']=stop(api)
            for log in handles:log.close()
            phase_cleanup['postgres']=cluster.cleanup()
            assert phase_cleanup['api_stopped']
            assert folder.name==run_id and folder.parent==output
            assert json.loads((folder/'manifest.json').read_text(encoding='utf-8'))['run_id']==run_id
            shutil.rmtree(exact_child(runtime,folder))
            phase_cleanup.update(status='PASS',runtime_removed=not runtime.exists(),evidence_retained=True)
        except Exception as exc:
            phase_cleanup.update(status='FAIL',error_code=type(exc).__name__)
            state['status']='FAIL'
        os.environ.clear();os.environ.update(original_env)
        state['cleanup']=phase_cleanup
        state['finished_at_utc']=datetime.now(timezone.utc).isoformat()
        save('manifest.json',state)
    # Reconcile a second entirely new invocation with the previous own evidence;
    # never use the previous run's target, credential, port or data directory.
    latest=output/'latest.json'
    if state.get('status')=='PASS_LOCAL_SCOPED' and state['cleanup']['status']=='PASS':
        if latest.exists():
            previous_ref=json.loads(latest.read_text(encoding='utf-8'))
            prior=output/previous_ref['run_id']/'manifest.json'
            if len(previous_ref['run_id'])==32 and all(x in '0123456789abcdef' for x in previous_ref['run_id']) and prior.is_file():
                previous=json.loads(prior.read_text(encoding='utf-8'))
                if previous.get('candidate')==source and previous.get('tools')==versions and previous.get('command')==state['command'] and previous.get('status')=='PASS_LOCAL_SCOPED' and previous.get('cleanup',{}).get('status')=='PASS':
                    assert previous['run_id']!=run_id and previous['isolation']['system_identifier']!=state['isolation']['system_identifier']
                    assert previous['schema']==state['schema'] and previous['expected_manifest_sha256']==state['expected_manifest_sha256']
                    state['repeat_from_zero']='PASS';state['previous_clean_run']={'run_id':previous['run_id'],
                        'manifest_sha256':hashlib.sha256(prior.read_bytes()).hexdigest()}
        save('manifest.json',state);write(latest,{'run_id':run_id})
    print(json.dumps({'status':state.get('status'),'steps':state['steps'],'cleanup':state['cleanup']['status'],
                      'repeat_from_zero':state['repeat_from_zero'],'manifest':str(folder/'manifest.json'),'candidate':source}))
    return 0 if state.get('status')=='PASS_LOCAL_SCOPED' and state['cleanup']['status']=='PASS' else 1
