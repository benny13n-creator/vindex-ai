"""Real local Git objects and synthetic event/results; no network or LAB."""
import copy
from pathlib import Path
import pytest,yaml
from tests.test_s12_s13_ci import checkout
from scripts.night01_obligations import contract as c

@pytest.fixture
def source(checkout,monkeypatch):
    s=checkout;monkeypatch.setattr(c,'PROGRAM',s.head)
    s.event['repository']['private']=False;s.event['pull_request']['head']['ref']=c.BRANCH;s.env['GITHUB_HEAD_REF']=c.BRANCH
    return s

@pytest.mark.parametrize('hint',[None,'f'*40])
def test_actual_merge_not_event_hint(source,hint):
    s=source;s.event['pull_request']['merge_commit_sha']=hint
    result=c.identity(s.root,s.env,s.event)
    assert result['execution_sha']==s.merge and result['tree']==s.tree and result['merge_parents']==[s.base,s.head]

@pytest.mark.parametrize('damage',['destination','fork','private','branch','sha','base','ref','missing_object','dirty','unapproved_program'])
def test_bad_origin_or_identity_stops_before_lab(source,monkeypatch,damage):
    s=source
    if damage=='destination':s.event['repository']['full_name']='wrong/repository'
    if damage=='fork':s.event['pull_request']['head']['repo']['full_name']='foreign/repository'
    if damage=='private':s.event['repository']['private']=True
    if damage=='branch':s.env['GITHUB_HEAD_REF']='main'
    if damage=='sha':s.env['GITHUB_SHA']=s.head
    if damage=='base':s.event['pull_request']['base']['sha']=s.head
    if damage=='ref':s.git('update-ref','refs/remotes/pull/17/merge',s.head)
    if damage=='missing_object':s.event['pull_request']['head']['sha']='f'*40
    if damage=='dirty':(s.root/'synthetic.txt').write_text('changed')
    if damage=='unapproved_program':monkeypatch.setattr(c,'PROGRAM',s.base)
    with pytest.raises(ValueError):c.identity(s.root,s.env,s.event)

def test_skipped_missing_or_wrong_result_cannot_pass():
    proof={'status':'PASS','source':{'sha':'synthetic'},'steps':{k:'PASS' for k in c.STEPS},'external_browser_requests':0,'unexpected_outbound':0,'first_choice':'a','cancelled_choice':'b','replacement_id':'c'}
    observer={'same_matter':True,'foreign_unchanged':True,'reminder_rows':2,'first_choice':'a','cancelled_choice':'b','replacement_id':'c','old_status':'odlozeno','new_status':'zakazano'}
    assert c.accept(proof,observer,proof['source'])['status']=='PASS'
    for step in c.STEPS:
        broken=copy.deepcopy(proof);broken['steps'][step]='SKIPPED'
        with pytest.raises(ValueError):c.accept(broken,observer,proof['source'])
    for change in ({'reminder_rows':3},{'first_choice':'wrong'},{'foreign_unchanged':False},{'replacement_id':'wrong'}):
        with pytest.raises(ValueError):c.accept(proof,{**observer,**change},proof['source'])

def test_workflow_selects_exact_review_branch_and_real_checkout():
    raw=(c.ROOT/'.github/workflows/night01-obligations.yml').read_text()
    data=yaml.safe_load(raw);job=data['jobs']['obligations-real-services']
    assert c.BRANCH in job['if'] and 'head.repo.full_name == github.repository' in job['if']
    assert job['runs-on']=='ubuntu-24.04' and data['permissions']=={'contents':'read'}
    assert job['steps'][0]['with']=={'fetch-depth':0,'persist-credentials':False}
    commands=[step.get('run') for step in job['steps'] if step.get('run')]
    assert commands[0].endswith('preflight') and commands[-1].endswith('verdict')
    assert not any('upload-artifact' in step.get('uses','') or step.get('continue-on-error') for step in job['steps'])

def test_lab_envelope_rejects_external_business_actions():
    from scripts.night01_obligations.app import allowed
    assert allowed('GET','/api/obaveze') and allowed('POST','/api/obaveze/rok/'+'a'*36+'/podsetnik')
    for method,path in [('POST','/api/email/send'),('POST','/billing/entries'),('POST','/api/mailboxes/gmail/connect'),('GET','/api/admin/env')]:assert not allowed(method,path)

def test_whole_audit090_dependency_follows043():
    from scripts.night01_obligations.runner import schema
    rows=list(schema());whole=[(m,text) for m,text in rows if m.get('selection')=='existing complete canonical Git blob, disposable LAB only']
    names=[m['path'] for m,_ in whole]
    assert names.index('migrations/043_security_bulletproof.sql')<names.index('migrations/090_ledger_correlation_id.sql')
    sql=next(text for m,text in whole if m['path']=='migrations/090_ledger_correlation_id.sql')
    assert 'ALTER TABLE public.audit_immutable  ADD COLUMN IF NOT EXISTS correlation_id TEXT;' in sql

def test_missing_audit_rest_column_stops_fixture_before_seeding(monkeypatch,tmp_path):
    from scripts.night01_obligations import fixture
    monkeypatch.setenv('R13_NIGHT01_OBLIGATIONS','1');monkeypatch.setenv('SUPABASE_URL','http://api-gw:8000');monkeypatch.setenv('SUPABASE_SERVICE_KEY','synthetic')
    class HTTP:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def get(self,path,params):
            assert 'correlation_id' in params['select']
            from types import SimpleNamespace
            return SimpleNamespace(status_code=400)
    monkeypatch.setattr(fixture.httpx,'Client',lambda **kw:HTTP())
    monkeypatch.setattr(fixture,'seed',lambda *args:pytest.fail('must not seed with missing audit dependency'))
    with pytest.raises(RuntimeError,match='OB_AUDIT_SCHEMA_NOT_READY'):fixture.main()
