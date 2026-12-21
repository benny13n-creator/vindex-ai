"""Offline package admission/measurement controls, not a services PASS."""
import copy,hashlib,json,subprocess
from pathlib import Path
from types import SimpleNamespace
from fnmatch import fnmatchcase
import pytest
import yaml
from scripts.night01_b4 import contract as c

ROOT=Path(__file__).resolve().parents[2]

def g(root,*args):
    r=subprocess.run(['git','-C',str(root),*args],capture_output=True,encoding='utf-8');assert r.returncode==0,r.stderr;return r.stdout.strip()

def make_repo(tmp_path,monkeypatch,bad=False):
    root=tmp_path/'source';root.mkdir();g(root,'init','-b','main');(root/'base.txt').write_text('synthetic only')
    g(root,'add','.');g(root,'-c','user.name=Synthetic','-c','user.email=synthetic@example.invalid','commit','-m','base')
    anchor=g(root,'rev-parse','HEAD');monkeypatch.setattr(c,'ANCHOR',anchor)
    g(root,'switch','-c',c.BRANCH);p=root/('api.py' if bad else 'scripts/night01_b4/fixture.txt');p.parent.mkdir(parents=True,exist_ok=True);p.write_text('synthetic change')
    g(root,'add','.');g(root,'-c','user.name=Synthetic','-c','user.email=synthetic@example.invalid','commit','-m','review')
    head=g(root,'rev-parse','HEAD');g(root,'update-ref','refs/remotes/origin/'+c.BRANCH,head)
    event={'repository':{'full_name':c.REPO,'private':False},'ref':'refs/heads/'+c.BRANCH,'after':head,'forced':False,'deleted':False}
    env={'GITHUB_ACTIONS':'true','GITHUB_EVENT_NAME':'push','GITHUB_REPOSITORY':c.REPO,'GITHUB_REF':event['ref'],'GITHUB_SHA':head,'RUNNER_ENVIRONMENT':'github-hosted','RUNNER_OS':'Linux','RUNNER_TEMP':str(tmp_path),'GITHUB_RUN_ID':'123','GITHUB_RUN_ATTEMPT':'1'}
    return root,env,event

@pytest.fixture
def checkout(tmp_path,monkeypatch):return make_repo(tmp_path,monkeypatch)

def test_actual_push_checkout_sha_tree_and_parent(checkout):
    root,env,event=checkout;s=c.identity(root,env,event)
    assert s['execution_sha']==g(root,'rev-parse','HEAD') and s['tree']==g(root,'rev-parse','HEAD^{tree}')
    assert s['parent_sha']==g(root,'rev-parse','HEAD~1')

@pytest.mark.parametrize('kind',['destination','private','ref','event_ref','sha','after','forced','missing_forced','deleted','event','actions'])
def test_bad_metadata_rejected_before_any_lab(checkout,kind):
    root,env,event=checkout
    if kind=='destination':event['repository']['full_name']='foreign/repo'
    elif kind=='private':event['repository']['private']=True
    elif kind=='ref':env['GITHUB_REF']='refs/heads/main'
    elif kind=='event_ref':event['ref']='refs/heads/main'
    elif kind=='sha':env['GITHUB_SHA']='f'*40
    elif kind=='after':event['after']='f'*40
    elif kind=='forced':event['forced']=True
    elif kind=='missing_forced':del event['forced']
    elif kind=='deleted':event['deleted']=True
    elif kind=='event':env['GITHUB_EVENT_NAME']='pull_request'
    elif kind=='actions':env['GITHUB_ACTIONS']='false'
    with pytest.raises(ValueError):c.identity(root,env,event)

def test_missing_real_git_ref_rejected(checkout):
    root,env,event=checkout;g(root,'update-ref','-d','refs/remotes/origin/'+c.BRANCH)
    with pytest.raises(ValueError,match='B4_GIT_OBJECT_OR_COMMAND_UNCONFIRMED'):c.identity(root,env,event)

def test_dirty_and_non_single_parent_rejected(checkout):
    root,env,event=checkout;(root/'untracked').write_text('not reviewed')
    with pytest.raises(ValueError,match='B4_DIRTY_CHECKOUT'):c.identity(root,env,event)
    (root/'untracked').unlink();(root/'base.txt').write_text('another commit');g(root,'add','.');g(root,'-c','user.name=Synthetic','-c','user.email=synthetic@example.invalid','commit','-m','extra')
    event['after']=env['GITHUB_SHA']=g(root,'rev-parse','HEAD');g(root,'update-ref','refs/remotes/origin/'+c.BRANCH,event['after'])
    with pytest.raises(ValueError,match='B4_SINGLE_REVIEW_COMMIT_ON_PROGRAM_REQUIRED'):c.identity(root,env,event)

def test_application_change_cannot_be_admitted(tmp_path,monkeypatch):
    root,env,event=make_repo(tmp_path,monkeypatch,bad=True)
    with pytest.raises(ValueError,match='B4_PROGRAM_OR_UNAPPROVED_DELTA'):c.identity(root,env,event)

@pytest.mark.parametrize('kind',['windows','root','version','runner','secret','envfile'])
def test_host_and_credential_guards(checkout,kind):
    root,env,event=checkout;args={'platform':'linux','version':(3,11,1),'euid':1000,'os_release':'VERSION_ID="24.04"'}
    if kind=='windows':args['platform']='win32'
    elif kind=='root':args['euid']=0
    elif kind=='version':args['version']=(3,13)
    elif kind=='runner':env['RUNNER_ENVIRONMENT']='self-hosted'
    elif kind=='secret':env['DATABASE_URL']='LOCAL_SYNTHETIC_DENIED'
    elif kind=='envfile':(root/'.env').write_text('LOCAL_ONLY')
    with pytest.raises(ValueError):c.preflight(root,env,event,**args)

def good_proof():
    frozen=json.loads((ROOT/'tests/night01_b4/expected.json').read_text());jobs={x['name']:'j'+str(i) for i,x in enumerate(frozen['files'])}
    source={'execution_sha':'synthetic-head','tree':'synthetic-tree'}
    proof={'scan':{'ocr_used':True,'kind':'raster_pdf','language':'eng'},'status':'PASS','source':source,'steps':{k:'PASS' for k in c.STEPS},'unexpected_outbound':0,'external_browser_requests':0,'external_processor_transport':'FORBIDDEN_AT_RUNTIME','owner':'owner','matter':'matter','job_id':jobs['fields.pdf'],'decision_id':'decision','jobs':jobs}
    observer={'manual_note_preserved':True,'foreign_unchanged':True,'RLS':[{'enabled':True} for _ in range(3)],'field_decisions':1,'linked_results':1,'job_count':3,'unconfirmed_calendar_dates':0,'fields':frozen['fields'],
     'jobs':[{'id':jobs[x['name']],'owner':'owner','language':'eng','hash':x['sha256']} for x in frozen['files']],
     'decisions':[{'id':'decision','job':jobs['fields.pdf'],'matter':'matter','actor':'owner'}],
     'documents':[{'id':'doc','job':jobs['fields.pdf'],'matter':'matter','owner':'owner'}]}
    return proof,observer,source

def test_exact_positive_measurement():assert c.accept(*good_proof())['status']=='PASS'

@pytest.mark.parametrize('kind',['skip','missing','role_denial','wrong_checkout','duplicate','missing_document','same_total_wrong_job','wrong_hash','wrong_owner','wrong_matter','note','RLS','date','amount','egress','model_policy'])
def test_false_green_or_wrong_identity_rejected(kind):
    proof,o,source=good_proof()
    if kind=='skip':proof['steps']['source_page']='SKIPPED'
    elif kind=='missing':del proof['steps']['replay']
    elif kind=='role_denial':del proof['steps']['rpc_role_denial']
    elif kind=='wrong_checkout':proof['source']={'execution_sha':'old'}
    elif kind=='duplicate':o['field_decisions']=2
    elif kind=='missing_document':o['documents']=[]
    elif kind=='same_total_wrong_job':o['jobs'][0]['id']='wrong'
    elif kind=='wrong_hash':o['jobs'][0]['hash']='f'*64
    elif kind=='wrong_owner':o['jobs'][0]['owner']='foreign'
    elif kind=='wrong_matter':o['decisions'][0]['matter']='foreign'
    elif kind=='note':o['manual_note_preserved']=False
    elif kind=='RLS':o['RLS']=[]
    elif kind=='date':o['unconfirmed_calendar_dates']=1
    elif kind=='amount':o['fields']['vrednost_spora']='999.00'
    elif kind=='egress':proof['unexpected_outbound']=1
    elif kind=='model_policy':proof['external_processor_transport']='UNKNOWN'
    with pytest.raises(ValueError):c.accept(proof,o,source)

def test_complete_raw_schema_and_frozen_inputs():
    rows=list(c.schema());names=[m['path'] for m,_ in rows]
    assert names[-7:]==list(c.ADDITIVE) and not any(n.startswith('migrations/15') or n.startswith('migrations/16') and n not in c.ADDITIVE for n in names)
    for m,text in rows[-7:]:
        raw=(ROOT/m['path']).read_bytes();assert m['sha256']==hashlib.sha256(raw).hexdigest() and raw==text.encode() and m['selection']=='whole canonical raw Git blob'
    frozen=json.loads((ROOT/'tests/night01_b4/expected.json').read_text())
    for f in frozen['files']:
        raw=(ROOT/'tests/night01_b4'/f['name']).read_bytes();assert len(raw)==f['bytes'] and hashlib.sha256(raw).hexdigest()==f['sha256']

def selected(branch):
    found=[]
    for p in (ROOT/'.github/workflows').glob('*.y*ml'):
        d=yaml.load(p.read_text(encoding='utf-8'),Loader=yaml.BaseLoader);on=d.get('on',{})
        if isinstance(on,str):push={} if on=='push' else None
        elif isinstance(on,list):push={} if 'push' in on else None
        else:push=on.get('push') if 'push' in on else None
        if push is None:continue
        push=push or {}
        if any(fnmatchcase(branch,x) for x in push.get('branches-ignore',[])):continue
        if push.get('branches') and not any(fnmatchcase(branch,x) for x in push['branches']):continue
        found.append(p.name)
    return found

def test_exactly_one_standard_no_cost_workflow_selected():
    assert selected(c.BRANCH)==['night01-b4.yml']
    d=yaml.load((ROOT/'.github/workflows/night01-b4.yml').read_text(),Loader=yaml.BaseLoader)
    assert set(d['on'])=={'push'} and d['permissions']=={'contents':'read'} and len(d['jobs'])==1
    job=d['jobs']['b4-real-services'];assert job['runs-on']=='ubuntu-24.04' and 'if' not in job
    text=(ROOT/'.github/workflows/night01-b4.yml').read_text()
    assert all(x not in text for x in ['upload-artifact','actions/cache','secrets.','continue-on-error','workflow_dispatch','render'])
    steps=job['steps'];assert sum('runner run' in s.get('run','') for s in steps)==1
    assert any(s.get('if')=='always()' and 'runner cleanup' in s.get('run','') for s in steps)
    assert steps[-1]['if']=='always()' and steps[-1]['run'].endswith('runner verdict')

def test_private_envelope_does_not_replace_auth_db_or_allow_outgoing():
    from scripts.night01_b4.app import allowed
    assert allowed('POST','/api/smart-intake/documents')
    for method,path in [('POST','/billing/entries'),('POST','/api/mailboxes/gmail/connect'),('POST','/api/email/send'),('POST','/api/zadaci/kreiraj')]:assert not allowed(method,path)
    text=(ROOT/'scripts/night01_b4/app.py').read_text();assert 'dependency_overrides=' not in text and '_get_supa=' not in text
    text=(ROOT/'scripts/night01_b4/browser.py').read_text();assert '.fulfill(' not in text and 'add_init_script' not in text

def test_verdict_needs_actual_run_cleanup_and_same_source(tmp_path):
    from scripts.night01_b4.runner import verdict
    s={'execution_sha':'x','tree':'y'}
    for name,data in [('b4-result.json',{'exit':0,'executed':True,'source':s}),('b4-cleanup.json',{'ok':True}),('b4-acceptance.json',{'status':'PASS','source':s})]:(tmp_path/name).write_text(json.dumps(data))
    verdict(tmp_path,s)
    for name,data in [('b4-result.json',{'exit':0,'executed':False,'source':s}),('b4-result.json',{'exit':1,'executed':True,'source':s}),('b4-cleanup.json',{'ok':False})]:
        p=tmp_path/name;old=p.read_text();p.write_text(json.dumps(data))
        with pytest.raises(ValueError):verdict(tmp_path,s)
        p.write_text(old)
    with pytest.raises(ValueError):verdict(tmp_path,{'execution_sha':'old'})


def test_missing_event_fails_safely_before_lab_import(monkeypatch):
    import sys
    import os
    # Other suites legitimately import the launcher. Prove cold admission in
    # its own process instead of assuming the full suite's import order.
    code = """import sys
from scripts.night01_b4.runner import source
assert 'scripts.r13_ci_lab.runner' not in sys.modules
try:
    source()
except ValueError as exc:
    assert str(exc) == 'B4_EVENT_FILE_REQUIRED'
else:
    raise AssertionError('missing event admitted')
assert 'scripts.r13_ci_lab.runner' not in sys.modules
"""
    env = {k:v for k,v in os.environ.items() if k != 'GITHUB_EVENT_PATH'}
    result = subprocess.run([sys.executable, '-S', '-c', code], cwd=ROOT,
                            env=env, capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_digital_control_cannot_satisfy_positive_scan():
    proof,o,source=good_proof()
    proof['scan']={'ocr_used':False,'kind':'digital_pdf'}
    with pytest.raises(ValueError,match='B4_POSITIVE_SCAN_REQUIRED'):c.accept(proof,o,source)


def test_positive_raster_and_explicit_missing_language_guard_are_preserved():
    import ast,fitz
    from shared.ocr_language import selected,resolve,OCRLanguageUnconfirmed
    from uploaded_doc.extractor import extract_pdf
    path=ROOT/'tests/night01_b4/fields.pdf'
    with fitz.open(path) as pdf:
        assert len(pdf)==2 and all(not p.get_text().strip() and p.get_images() for p in pdf)
    with fitz.open(ROOT/'tests/night01_b4/fields-digital-control.pdf') as pdf:
        assert 'Osnovni sud u Beogradu' in pdf[1].get_text()
    # Normal upload now accepts an explicit source policy. Missing policy
    # remains a deliberate stop and never silently selects a default.
    tree=ast.parse((ROOT/'routers/smart_intake.py').read_text(encoding='utf-8'))
    upload=next(n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='upload_intake_documents')
    assert 'ocr_language' in [a.arg for a in upload.args.args+upload.args.kwonlyargs]
    with selected(None,required=True):
        with pytest.raises(OCRLanguageUnconfirmed,match='OCR_SOURCE_LANGUAGE_UNCONFIRMED'):resolve()
        text,unread,used,pages,confidence=extract_pdf(path)
    assert unread is True and used is False and not text.strip() and len(pages)==2


@pytest.mark.parametrize('kind',['project','folder','compose'])
def test_cleanup_refuses_unowned_namespace_before_commands(tmp_path,monkeypatch,kind):
    from scripts.night01_b4.runner import cleanup
    monkeypatch.setenv('GITHUB_RUN_ID','123');monkeypatch.setenv('GITHUB_RUN_ATTEMPT','1')
    project='s13accept-123-1-lab-c1';folder=tmp_path/project
    state={'project':project,'folder':str(folder),'compose':str(folder/'compose.json')}
    state[kind]='foreign' if kind=='project' else str(tmp_path/'foreign')
    (tmp_path/'active.json').write_text(json.dumps(state));calls=[]
    def forbidden(*a,**kw):calls.append(a);raise AssertionError('MUTATION_MUST_NOT_RUN')
    r=SimpleNamespace(BASE=tmp_path,cleanup=forbidden,run=forbidden,save=forbidden)
    with pytest.raises(ValueError,match='B4_CLEANUP_OWNERSHIP_MISMATCH'):cleanup(r)
    assert calls==[]


def test_cleanup_removes_only_exact_run_and_refuses_foreign_image(tmp_path,monkeypatch):
    from scripts.night01_b4.runner import cleanup,EXPORT
    monkeypatch.setenv('GITHUB_RUN_ID','123');monkeypatch.setenv('GITHUB_RUN_ATTEMPT','1')
    project='s13accept-123-1-lab-c1';folder=tmp_path/project
    state={'project':project,'folder':str(folder),'compose':str(folder/'compose.json')}
    (tmp_path/'active.json').write_text(json.dumps(state));calls=[];saved={}
    def run(args,**kw):
        calls.append(args)
        assert args==['docker','image','inspect','exact-test-image']
        return SimpleNamespace(returncode=0,stdout=json.dumps([{'Config':{'Labels':{'vindex.r13.run':'FOREIGN'}}}]))
    r=SimpleNamespace(BASE=tmp_path,cleanup=lambda s:s==state,run=run,save=lambda n,d:saved.update({n:d}),app_tag=lambda:'exact-test-image')
    with pytest.raises(ValueError,match='B4_IMAGE_OWNER_MISMATCH'):cleanup(r)
    assert len(calls)==1 and all('private' not in n and 'session' not in n and 'env' not in n for n in EXPORT)


def test_mismatched_scan_and_durable_language_cannot_pass():
    p,o,s=good_proof();p['scan']['language']='srp+eng'
    with pytest.raises(ValueError,match='B4_POSITIVE_SCAN_REQUIRED'):c.accept(p,o,s)
    p,o,s=good_proof();o['jobs'][0]['language']=None
    with pytest.raises(ValueError,match='B4_SOURCE_HASH_OR_OWNER_MISMATCH'):c.accept(p,o,s)
