"""No Docker/network execution: authority, canonical bootstrap and IPC negatives."""
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from scripts.output10_lab import services
from scripts.output10_lab.service_schema import schema
from tests.test_output10_service_contract import checkout

def test_regular_jobs_attest_the_same_output10_merge_not_an_optional_skip(checkout):
    from scripts import s12_s13_ci
    root,env,event,head,base,git=checkout
    path=root.parent/'event.json';path.write_text(json.dumps(event));env['GITHUB_EVENT_PATH']=str(path)
    source=s12_s13_ci.identity(root,env,optional=True)
    assert source is not None,'OUTPUT10_REGULAR_JOB_IDENTITY_WAS_SKIPPED'
    assert source['execution_sha']==env['GITHUB_SHA'] and source['tree']==git('rev-parse','HEAD^{tree}')
    assert source['head_sha']==head and source['base_sha']==base

def test_regular_job_output10_origin_mismatch_is_not_optional(checkout):
    from scripts import s12_s13_ci
    root,env,event,head,base,git=checkout
    event['pull_request']['head']['repo']={'full_name':'unapproved/fork'}
    path=root.parent/'event.json';path.write_text(json.dumps(event));env['GITHUB_EVENT_PATH']=str(path)
    with pytest.raises(ValueError):s12_s13_ci.identity(root,env,optional=True)

@pytest.mark.parametrize('job_id,tool',[('sast-full','bandit'),('semgrep-full','semgrep')])
def test_scanner_reports_remain_outside_attested_source_tree(job_id,tool):
    import yaml
    root=Path(__file__).resolve().parents[1]
    job=yaml.safe_load((root/'.github/workflows/security.yml').read_text(encoding='utf-8'))['jobs'][job_id]
    report=tool+'-full-report.json'
    scan=next(s for s in job['steps'] if tool+' ' in s.get('run',''))
    assert '$RUNNER_TEMP/'+report in scan['run']
    upload=next(s for s in job['steps'] if 'upload-artifact@' in s.get('uses',''))
    assert upload['with']['path']=='${{ runner.temp }}/'+report
    assert upload['with']['name']==tool+'-full-report'

def test_fixture_failure_diagnostic_does_not_copy_exception_or_response(tmp_path):
    from scripts.output10_lab import service_fixture as f
    f.stage('PRIVATE_BUCKET_LOOKUP',400)
    f.failed(tmp_path,ValueError('SYNTHETIC_SECRET_RESPONSE_MUST_NOT_BE_REPORTED'))
    value=json.loads((tmp_path/'output10-fixture-failure.json').read_text())
    assert value=={'phase':'PRIVATE_BUCKET_LOOKUP','http_status':400,'code':'FIXTURE_VALUEERROR'}
    assert 'SECRET_RESPONSE' not in json.dumps(value)
    f.failed(tmp_path,RuntimeError('SECOND_FAILURE'))
    assert json.loads((tmp_path/'output10-fixture-failure.json').read_text())==value

def test_fresh_private_storage_bucket_accepts_actual_missing_status_400():
    from scripts.output10_lab import service_fixture as f
    calls=[]
    responses=iter([SimpleNamespace(status_code=400),SimpleNamespace(status_code=200,json=lambda:{'id':'klijent-dokumenti','public':False})])
    client=SimpleNamespace(get=lambda path:calls.append(('GET',path)) or next(responses))
    f.ensure_private_bucket(client,'klijent-dokumenti',lambda path,body:calls.append(('POST',path,body)))
    assert calls==[('GET','/storage/v1/bucket/klijent-dokumenti'),('POST','/storage/v1/bucket',{'id':'klijent-dokumenti','name':'klijent-dokumenti','public':False}),('GET','/storage/v1/bucket/klijent-dokumenti')]

@pytest.mark.parametrize('status',[401,403,500])
def test_private_bucket_lookup_other_errors_do_not_create(status):
    from scripts.output10_lab import service_fixture as f
    writes=[];client=SimpleNamespace(get=lambda path:SimpleNamespace(status_code=status))
    with pytest.raises(ValueError):f.ensure_private_bucket(client,'klijent-dokumenti',lambda *a:writes.append(a))
    assert writes==[]

def test_private_bucket_requires_independent_private_readback():
    from scripts.output10_lab import service_fixture as f
    responses=iter([SimpleNamespace(status_code=400),SimpleNamespace(status_code=200,json=lambda:{'id':'klijent-dokumenti','public':True})])
    client=SimpleNamespace(get=lambda path:next(responses))
    with pytest.raises(ValueError):f.ensure_private_bucket(client,'klijent-dokumenti',lambda *a:None)

@pytest.mark.parametrize('table',['predmeti','klijent_dokumenti','client_portal_uploads'])
def test_actual_canonical_rls_contract_keeps_vault_backend_only(table):
    from scripts.output10_lab.service_fixture import check_rls
    expected='SYNTHETIC ID'
    rows=[] if table=='klijent_dokumenti' else [{'id':expected}]
    assert check_rls(table,True,rows,expected)==len(rows)
    assert check_rls(table,False,[],expected)==0
    with pytest.raises(ValueError):check_rls(table,False,[{'id':expected}],expected)
    bad=[{'id':expected}] if table=='klijent_dokumenti' else []
    with pytest.raises(ValueError):check_rls(table,True,bad,expected)
    with pytest.raises(ValueError):check_rls(table,True,[{'id':'FOREIGN ID'}],expected)

def test_gitleaks_report_is_preserved_without_weakening_source_or_scan():
    import yaml
    root=Path(__file__).resolve().parents[1]
    steps=yaml.safe_load((root/'.github/workflows/security.yml').read_text(encoding='utf-8'))['jobs']['secret-scan']['steps']
    scan=next(i for i,s in enumerate(steps) if 'gitleaks-action@' in s.get('uses',''))
    move=next(i for i,s in enumerate(steps) if 'mv -- results.sarif' in s.get('run',''))
    after=next(i for i,s in enumerate(steps) if '--phase after' in s.get('run',''))
    assert scan<move<after and 'always()' in steps[move]['if']
    assert 'test ! -L results.sarif' in steps[move]['run'] and '$RUNNER_TEMP/gitleaks-results.sarif' in steps[move]['run']
    assert 'continue-on-error' not in steps[scan] and 'GITLEAKS_CONFIG' in steps[scan]['env']

def request(root,nonce,operation,identity=None,raw=None):
    if raw is not None:(root/(nonce+'.eml')).write_bytes(raw)
    (root/(nonce+'.request')).write_text(json.dumps({'nonce':nonce,'operation':operation,'id':identity}))

def test_local_witness_preserves_exact_bytes_across_create_and_read(tmp_path):
    counts={'creates':0,'reads':0,'sends':0};raw=b'SYNTHETIC MIME\r\n\x00exact attachment bytes'
    request(tmp_path,'1'*32,'create',raw=raw);services.provider_once(tmp_path,counts)
    result=json.loads((tmp_path/('1'*32+'.response')).read_text());identity=result['id']
    request(tmp_path,'2'*32,'read',identity);services.provider_once(tmp_path,counts)
    assert (tmp_path/('2'*32+'.readback')).read_bytes()==raw
    assert counts=={'creates':1,'reads':1,'sends':0}

@pytest.mark.parametrize('operation',['send','modify','watch','history'])
def test_witness_cannot_send_or_read_mailbox(tmp_path,operation):
    counts={'creates':0,'reads':0,'sends':0};request(tmp_path,'3'*32,operation)
    with pytest.raises(ValueError,match='OUTPUT10_SEND_OR_UNKNOWN_PROVIDER_OPERATION'):services.provider_once(tmp_path,counts)
    assert counts=={'creates':0,'reads':0,'sends':0}

def test_witness_rejects_path_traversal_before_file_read(tmp_path):
    counts={'creates':0,'reads':0,'sends':0};request(tmp_path,'4'*32,'read','../private')
    with pytest.raises(ValueError,match='OUTPUT10_PROVIDER_ID'):services.provider_once(tmp_path,counts)

def test_complete_audit090_and_billing_prerequisites_are_ordered():
    rows=list(schema());names=[r['path'] for r,_ in rows]
    def index(prefix):return next(i for i,n in enumerate(names) if Path(n).name.startswith(prefix))
    assert index('002_')<index('045_') and index('003_')<index('045_')<index('046_')
    full=[(i,m,t) for i,(m,t) in enumerate(rows) if Path(m['path']).name.startswith('090_') and m['selection'].startswith('complete canonical')]
    assert len(full)==1 and index('043_')<index('081_')<full[0][0]
    assert 'audit_immutable' in full[0][2] and 'correlation_id' in full[0][2]
    assert names[-6:]==['migrations/174_matter_invoice_atomic.sql','migrations/175_output10_test_draft_claim.sql','migrations/176_output10_case_relation_closure.sql','migrations/177_output10_gmail_draft_claim.sql','migrations/178_output10_legacy_invoice_fields.sql','migrations/179_billing_atomic_recovery.sql']
    pending=next((m,t) for m,t in rows if Path(m['path']).name.startswith('152_'))
    assert pending[0]['selection'].startswith('complete canonical')
    assert 'n06_pending_preflight' in pending[1] and 'n06_guard_pending_workpack_row' in pending[1]

@pytest.mark.asyncio
async def test_seeded_reply_uses_canonical_current_source_without_generation(monkeypatch):
    from scripts.output10_lab.service_fixture import saved_reply_metadata
    from routers import multi_agent as source
    from routers.drafting import _n06_sha,_n06_json_sha
    calls=[];snapshot={'predmet_id':'SYNTHETIC-MATTER','source_revision':3,'korekcije_pouzdano_proverene':True,'dokumenti':[]}
    async def context(supa,uid,mid,**kw):
        calls.append((uid,mid,kw));return 'SYNTHETIC',True,{'_n06_source_snapshot':snapshot}
    monkeypatch.setattr(source,'_kontekst_predmeta',context)
    monkeypatch.setattr(source,'_javni_izvori',lambda *a:{'ukljuceni':[]})
    text='20.000\nAdvokatska napomena ostaje.';old='18.000\nAdvokatska napomena ostaje.'
    qd=await saved_reply_metadata(object(),'SYNTHETIC-OWNER','SYNTHETIC-MATTER',text,2,old)
    assert qd['n06_rev']==qd['n06_client_reply']['rev']==2
    assert qd['n06_text_sha256']==qd['n06_client_reply']['tekst_sha256']==_n06_sha(text)
    assert qd['n06_client_reply']['izvori']==snapshot and qd['n06_client_reply']['izvori_sha256']==_n06_json_sha(snapshot)
    assert qd['revision_history']==[{'rev':1,'tekst':old,'sha256':_n06_sha(old)}]
    assert len(calls)==1 and calls[0][2]=={'zahtev':qd['n06_client_reply']['zadatak_advokata']['tekst'],'procesno':False,'n06_snimak':True,'pomocni_kontekst':False}

@pytest.mark.parametrize('fault',['foreign_project','outside_folder','wrong_cycle'])
def test_cleanup_refuses_foreign_resource_identity_before_docker(tmp_path,monkeypatch,fault):
    monkeypatch.setenv('GITHUB_RUN_ID','1');monkeypatch.setenv('GITHUB_RUN_ATTEMPT','1')
    project='s13accept-1-1-lab-c1';state={'project':project,'cycle':1,'folder':str(tmp_path/project),'compose':str(tmp_path/project/'compose.json')}
    if fault=='foreign_project':state['project']='someone-else'
    elif fault=='outside_folder':state['folder']=str(tmp_path.parent/'unowned')
    else:state['cycle']=3
    (tmp_path/'active.json').write_text(json.dumps(state));calls=[]
    fake=SimpleNamespace(BASE=tmp_path,cleanup=lambda s:calls.append(s),run=lambda *a,**k:calls.append(a))
    with pytest.raises(ValueError):services.cleanup(fake)
    assert calls==[] and (tmp_path/'active.json').exists()

def test_workflow_uses_same_branch_origin_and_real_git_checkout():
    import yaml
    root=Path(__file__).resolve().parents[1];data=yaml.safe_load((root/'.github/workflows/night01-output10.yml').read_text())
    from scripts.output10_lab.service_contract import BRANCH,REPO
    job=data['jobs']['output10-real-services'];assert BRANCH in job['if'] and REPO in job['if']
    assert job['runs-on']=='ubuntu-24.04' and data['permissions']=={'contents':'read'}
    steps=job['steps'];assert steps[0]['with']['fetch-depth']==0 and steps[0]['with']['persist-credentials'] is False
    runs='\n'.join(s.get('run','') for s in steps)
    assert 'refs/remotes/pull/' in runs and 'services preflight' in runs and 'services verdict' in runs
    assert not any('continue-on-error' in s for s in steps)
    assert not any('upload-artifact' in s.get('uses','') or 'actions/cache' in s.get('uses','') for s in steps)

def test_runtime_uses_same_nonroot_uid_as_private_fixture_and_witness(tmp_path,monkeypatch):
    path=tmp_path/'compose.json'
    path.write_text(json.dumps({'services':{'app':{'environment':{},'ports':['8000:8000']},'auth':{'environment':{},'ports':['54321:8000']}}}))
    monkeypatch.setattr(services.os,'getuid',lambda:1234,raising=False)
    monkeypatch.setattr(services.os,'getgid',lambda:1234,raising=False)
    services.configure(SimpleNamespace(),{'compose':str(path)})
    app=json.loads(path.read_text())['services']['app']
    assert app.get('user')=='1234:1234','OUTPUT10_PRIVATE_IPC_UID_MISMATCH'
    assert app['command']==['python','-m','scripts.output10_lab.service_app']
    assert 'ports' not in app

def test_docker_cleanup_true_cannot_hide_remaining_private_directory(tmp_path,monkeypatch):
    monkeypatch.setenv('GITHUB_RUN_ID','1');monkeypatch.setenv('GITHUB_RUN_ATTEMPT','1')
    project='s13accept-1-1-lab-c1';folder=tmp_path/project;folder.mkdir()
    state={'project':project,'cycle':1,'folder':str(folder),'compose':str(folder/'compose.json')}
    active=tmp_path/'active.json';active.write_text(json.dumps(state));calls=[]
    fake=SimpleNamespace(BASE=tmp_path,cleanup=lambda s:True,run=lambda *a,**k:calls.append(a))
    with pytest.raises(ValueError,match='OUTPUT10_CLEANUP_FAILED'):services.cleanup(fake)
    assert folder.exists() and active.exists() and calls==[]

def test_browser_uses_secure_localhost_alias_without_crypto_or_tls_bypass():
    from scripts.output10_lab import service_browser as browser
    assert browser.BASE=='http://app.localhost:8000','OUTPUT10_BROWSER_INSECURE_CONTEXT'
    args=browser.launch_args('172.18.0.4')
    assert '--host-resolver-rules=MAP app.localhost 172.18.0.4' in args
    assert not any('ignore-certificate' in a or 'disable-web-security' in a or 'unsafely' in a for a in args)
    with pytest.raises(ValueError):browser.launch_args('8.8.8.8')

def test_full_tariff_schema_is_present_before_browser_reads():
    rows=list(schema());names=[Path(m['path']).name for m,_ in rows]
    tariffs=[(m,t) for m,t in rows if Path(m['path']).name.startswith('006_')]
    assert len(tariffs)==1,'OUTPUT10_CANONICAL_TARIFF_SCHEMA_MISSING'
    assert tariffs[0][0]['selection'].startswith('complete canonical')
    assert 'CREATE TABLE IF NOT EXISTS tarifne_stavke_custom' in tariffs[0][1]
    assert names.index('003_billing.sql')<names.index('006_tarife.sql')

def test_non_browser_http_client_uses_actual_service_dns_not_chromium_alias():
    from scripts.output10_lab import service_browser as browser
    assert browser.API_BASE=='http://app:8000'
    source=Path(browser.__file__).read_text(encoding='utf-8')
    assert "page.request.get(API_BASE+path" in source
    assert "page.request.post(BASE+" not in source

def test_early_browser_failure_preserves_safe_code_without_secret(tmp_path,monkeypatch):
    from scripts.output10_lab import service_browser as browser
    monkeypatch.setattr(browser,'OUT',tmp_path/'proof')
    browser.early_failure(ValueError('OUTPUT10_OWNED_PRIVATE_APP_ADDRESS_REQUIRED'))
    path=browser.OUT/'browser.json';before=path.read_bytes();value=json.loads(before)
    assert value['failure']=={'phase':'BROWSER_INITIALIZE','class':'ValueError','assertion':'OUTPUT10_OWNED_PRIVATE_APP_ADDRESS_REQUIRED'}
    browser.early_failure(RuntimeError('SYNTHETIC_SECRET_MUST_NOT_PRINT'))
    assert path.read_bytes()==before
    path.unlink();browser.early_failure(RuntimeError('SYNTHETIC_SECRET_MUST_NOT_PRINT'))
    assert 'SECRET' not in path.read_text() and json.loads(path.read_text())['failure']['assertion']=='OUTPUT10_BROWSER_INITIALIZATION_FAILED'

def test_browser_process_failure_only_reports_public_location_class_and_counts():
    secret='SYNTHETIC_SECRET_NEVER_LOG'
    result=SimpleNamespace(returncode=1,stdout=secret,stderr='  File "/app/scripts/output10_lab/service_browser.py", line 4, in <module>\nModuleNotFoundError: '+secret)
    value=services.process_diagnostic(result)
    assert value['exception_class']=='ModuleNotFoundError' and value['locations']==[{'file':'scripts/output10_lab/service_browser.py','line':4}]
    assert secret not in json.dumps(value) and value['exit']==1

def test_fault_kills_only_verified_non_oneoff_api_not_browser():
    source=Path(services.__file__).read_text(encoding='utf-8')
    assert "compose(s,'kill','-s','SIGKILL','app')" not in source,'OUTPUT10_SERVICE_WIDE_KILL_CAN_KILL_BROWSER'
    project='s13accept-1-1-lab-c1'
    def row(identity,oneoff,owner=project):
        return {'Id':identity*64,'Config':{'Labels':{'vindex.r13.owner':owner,'com.docker.compose.service':'app','com.docker.compose.oneoff':oneoff}},'NetworkSettings':{'Networks':{project+'_default':{}}}}
    rows=[row('a','False'),row('b','True')];calls=[]
    r=SimpleNamespace(verify=lambda s:calls.append('verify'),containers=lambda s:rows,run=lambda args:calls.append(args))
    services.signal_api(r,{'project':project},'SIGKILL')
    assert calls==['verify',['docker','kill','--signal','SIGKILL','a'*64]]
    rows[0]['Config']['Labels']['vindex.r13.owner']='foreign'
    with pytest.raises(ValueError):services.signal_api(r,{'project':project},'SIGKILL')
    assert len([x for x in calls if isinstance(x,list)])==1

@pytest.mark.asyncio
async def test_recovery_reopen_refreshes_identical_hash_route():
    from scripts.output10_lab.service_browser import reopen
    calls=[]
    async def reload():calls.append('reload')
    async def goto(url):calls.append(('goto',url))
    page=SimpleNamespace(url='http://app.localhost:8000/app#/predmeti/SYNTHETIC/naplata',reload=reload,goto=goto)
    await reopen(page,page.url)
    assert calls==['reload']
    await reopen(page,page.url+'/different')
    assert calls[-1]==('goto',page.url+'/different')
