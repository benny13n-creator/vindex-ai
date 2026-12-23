"""Future LAB admission/acceptance predicates, not a service acceptance run."""
import copy,subprocess,tempfile
from pathlib import Path
import pytest
from scripts.output10_lab import service_contract as c

@pytest.fixture
def checkout(request,monkeypatch):
    # Real Git on Windows has a shorter path limit than Python's deep evidence
    # tree. This directory is created and removed by this fixture alone.
    temporary=tempfile.TemporaryDirectory(prefix='output10-git-')
    request.addfinalizer(temporary.cleanup)
    root=Path(temporary.name)/'synthetic-git';root.mkdir()
    monkeypatch.setenv('GIT_CONFIG_NOSYSTEM','1')
    for key in list(c.os.environ):
        if key.startswith('GIT_CONFIG_') and key!='GIT_CONFIG_NOSYSTEM':monkeypatch.delenv(key)
    def git(*args):
        return subprocess.check_output(['git','-c','safe.directory='+str(root),'-C',str(root),*args],stderr=subprocess.DEVNULL,text=True).strip()
    git('init');git('config','user.name','SYNTHETIC');git('config','user.email','synthetic@example.invalid')
    (root/'base.txt').write_text('SYNTHETIC BASE');git('add','base.txt');git('commit','-m','base');base=git('rev-parse','HEAD')
    (root/'head.txt').write_text('SYNTHETIC HEAD');git('add','head.txt');git('commit','-m','head');head=git('rev-parse','HEAD')
    merge=git('commit-tree',git('rev-parse','HEAD^{tree}'),'-p',base,'-p',head,'-m','synthetic merge')
    git('update-ref','refs/remotes/pull/10/merge',merge);git('checkout','--detach',merge)
    env={'GITHUB_ACTIONS':'true','GITHUB_EVENT_NAME':'pull_request','GITHUB_REPOSITORY':c.REPO,
      'GITHUB_HEAD_REF':c.BRANCH,'GITHUB_BASE_REF':'main','GITHUB_REF':'refs/pull/10/merge','GITHUB_SHA':merge}
    repo={'full_name':c.REPO,'private':False}
    event={'number':10,'repository':repo,'pull_request':{'number':10,'merge_commit_sha':None,
      'head':{'sha':head,'ref':c.BRANCH,'repo':repo},'base':{'sha':base,'ref':'main','repo':repo}}}
    return root,env,event,head,base,git

def test_actual_objects_and_parents_override_nullable_or_stale_event_hint(checkout):
    root,env,event,head,base,git=checkout
    for hint in (None,'f'*40):
        event['pull_request']['merge_commit_sha']=hint
        result=c.source(root,env,event,head,base)
        assert result['execution_sha']==git('rev-parse','HEAD')
        assert result['tree']==git('rev-parse','HEAD^{tree}') and result['parents']==[base,head]

@pytest.mark.parametrize('fault',['head_repo','base_repo','destination','branch','missing','dirty','ref','parents','approval'])
def test_source_mismatch_stops_admission(checkout,fault):
    root,env,event,head,base,git=checkout
    event=copy.deepcopy(event)
    if fault=='head_repo':event['pull_request']['head']['repo']['full_name']='fork/unknown'
    elif fault=='base_repo':event['pull_request']['base']['repo']['full_name']='fork/unknown'
    elif fault=='destination':env['GITHUB_REPOSITORY']='fork/unknown'
    elif fault=='branch':env['GITHUB_HEAD_REF']='main'
    elif fault=='missing':del event['pull_request']['head']['repo']
    elif fault=='dirty':(root/'dirty.txt').write_text('unreviewed')
    elif fault=='ref':git('update-ref','refs/remotes/pull/10/merge',head)
    elif fault=='parents':
        fake=git('commit-tree',git('rev-parse','HEAD^{tree}'),'-p',base,'-m','single parent')
        git('checkout','--detach',fake);git('update-ref','refs/remotes/pull/10/merge',fake);env['GITHUB_SHA']=fake
    elif fault=='approval':head=base
    with pytest.raises(ValueError):c.source(root,env,event,head,base)

def test_wrong_host_stops_before_event_or_resource_lookup(monkeypatch):
    monkeypatch.setattr(c.sys,'platform','win32')
    with pytest.raises(ValueError,match='UBUNTU'):c.preflight('a'*40,'b'*40)

def test_partial_zip_or_missing_step_cannot_pass_future_service_gate():
    identity={'execution_sha':'a'*40,'tree':'b'*40}
    proof={'source':identity,'status':'PASS','steps':dict.fromkeys(c.STEPS,'PASS'),
      'archive_scope':'qualified_case_snapshot_v1','invoice_id':'SYNTHETIC-ONE','invoice_number':'SYNTHETIC-1',
      'external_browser_requests':0,'unexpected_outbound':0,'gmail_client':'PRODUCTION_TRANSPORT_WITH_LOCAL_GOOGLE_HTTP_DOUBLE',
      'gmail_replay_after_api_restart':True,'real_google_requests':0,
      'google_mock_counts':{'creates':1,'reads':1,'sends':0}}
    observer={'invoices':1,'linked_entries':2,'id':'SYNTHETIC-ONE','number':'SYNTHETIC-1','gross':'2400.90','status':'izdata',
      'gmail_attempts':1,'gmail_created':1,'gmail_verified':1}
    with pytest.raises(ValueError,match='PARTIAL_ZIP'):c.verdict(proof,observer,identity)
    proof['archive_scope']='COMPLETE_CASE_VERIFIED';proof['steps']['restart_replay']='NOT_RUN'
    with pytest.raises(ValueError,match='NOT_EXECUTED'):c.verdict(proof,observer,identity)
    # This is only a predicate self-test with synthetic inputs, never acceptance.
    proof['steps']['restart_replay']='PASS'
    proof.update(ordinary_id='SYNTHETIC-ORDINARY',ordinary_number='SYNTHETIC-2')
    observer.update(ordinary={'count':1,'id':'SYNTHETIC-ORDINARY','number':'SYNTHETIC-2','gross':'2400.90','status':'nacrt'},
      ordinary_links=2,ordinary_audits=1,broken_billing_links=0)
    proof.update(recurring_id='SYNTHETIC-RECURRING',recurring_number='SYNTHETIC-3')
    observer.update(recurring={'count':1,'id':'SYNTHETIC-RECURRING','number':'SYNTHETIC-3','gross':'0.16','status':'nacrt'},
      recurring_date='2030-02-28',recurring_audits=1)
    from test_output10_scan_chain import ingress_fixture
    ingress_fixture(proof,observer)
    assert c.verdict(proof,observer,identity)['status']=='PASS_REAL_SERVICES_DECLARED_SCOPE'
    for key,value in (('ordinary_links',1),('ordinary_audits',0),('broken_billing_links',1)):
        with pytest.raises(ValueError,match='ORDINARY_ATOMIC_NOT_EXECUTED'):c.verdict(proof,{**observer,key:value},identity)
    for key,value in (('recurring',{}),('recurring_date','2030-01-31'),('recurring_audits',0)):
        with pytest.raises(ValueError,match='RECURRING_ATOMIC_NOT_EXECUTED'):c.verdict(proof,{**observer,key:value},identity)
    old=copy.deepcopy(proof);old['gmail_client']='OLD_TEST_ADAPTER'
    with pytest.raises(ValueError,match='NEW_GMAIL_CLIENT_NOT_EXECUTED'):c.verdict(old,observer,identity)
    old=copy.deepcopy(proof);old['gmail_replay_after_api_restart']=False
    with pytest.raises(ValueError,match='NEW_GMAIL_CLIENT_NOT_EXECUTED'):c.verdict(old,observer,identity)
    for key in ('gmail_attempts','gmail_created','gmail_verified'):
        for count in (0,2):
            changed={**observer,key:count}
            with pytest.raises(ValueError,match='GMAIL_DURABLE_STATE_MISMATCH'):c.verdict(proof,changed,identity)
