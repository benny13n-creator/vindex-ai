"""CI wiring only: real private Git objects, synthetic event/JUnit/receipts.

No database, application, provider, container, cloud or existing 107-node rerun.
"""
import copy
import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import pytest
import yaml

from scripts import s12_s13_ci as ci


@pytest.fixture
def checkout(monkeypatch,tmp_path):
    work=tmp_path/'checkout';work.mkdir()
    env={k:os.environ[k] for k in ('PATH','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT') if k in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,
        GIT_AUTHOR_NAME='Synthetic CI',GIT_AUTHOR_EMAIL='ci@example.invalid',
        GIT_COMMITTER_NAME='Synthetic CI',GIT_COMMITTER_EMAIL='ci@example.invalid')
    def git(*args,data=None):
        return subprocess.check_output(['git','-C',str(work),*args],
            input=data.encode('utf-8') if data is not None else None,env=env).decode('utf-8').strip()
    git('init','--quiet')
    def tree(text):
        blob=git('hash-object','-w','--stdin',data=text)
        return git('mktree',data=f'100644 blob {blob}\tsynthetic.txt\n')
    base_tree=tree('SYNTHETIC BASE\n');head_tree=tree('SYNTHETIC HEAD\n')
    base=git('commit-tree',base_tree,data='base\n')
    head=git('commit-tree',head_tree,'-p',base,data='head\n')
    merge=git('commit-tree',head_tree,'-p',base,'-p',head,data='merge\n')
    git('checkout','--quiet','--detach',merge)
    event={'number':17,'repository':{'full_name':ci.REPO},'pull_request':{
        'number':17,'head':{'repo':{'full_name':ci.REPO},'ref':ci.BRANCH,'sha':head},
        'base':{'repo':{'full_name':ci.REPO},'ref':'main','sha':base},'merge_commit_sha':merge}}
    event_path=tmp_path/'event.json';event_path.write_text(json.dumps(event))
    environ={'GITHUB_ACTIONS':'true','GITHUB_EVENT_NAME':'pull_request','GITHUB_REPOSITORY':ci.REPO,
        'GITHUB_HEAD_REF':ci.BRANCH,'GITHUB_BASE_REF':'main','GITHUB_EVENT_PATH':str(event_path),
        'GITHUB_REF':'refs/pull/17/merge','GITHUB_SHA':merge}
    return SimpleNamespace(root=work,env=environ,event=event,path=event_path,git=git,
        base=base,head=head,merge=merge,tree=head_tree)


@pytest.mark.parametrize('shallow',[False,True],ids=['complete','shallow'])
def test_actual_merge_identity_is_measured_not_forwarded(checkout,shallow):
    s=checkout
    if shallow:(s.root/'.git/shallow').write_text(s.merge+'\n')
    result=ci.identity(s.root,s.env)
    assert result['execution_sha']==s.merge and result['tree']==s.tree
    assert result['merge_parents']==[s.base,s.head]
    assert result['head_sha']==s.head and result['base_sha']==s.base


@pytest.mark.parametrize('damage',[
    'destination','payload_destination','fork','missing_head_repo','head_branch','env_branch',
    'base_branch','base_repo','event_kind','missing_event','merge_claim','merge_event',
    'head_sha','base_sha','wrong_ref','pr_number','missing_sha','dirty','not_merge','reversed_parents',
])
def test_bad_identity_rejected_before_lab(checkout,damage):
    s=checkout;env=dict(s.env);event=copy.deepcopy(s.event)
    if damage=='destination':env['GITHUB_REPOSITORY']='foreign/repo'
    if damage=='payload_destination':event['repository']['full_name']='foreign/repo'
    if damage=='fork':event['pull_request']['head']['repo']['full_name']='fork/repo'
    if damage=='missing_head_repo':event['pull_request']['head'].pop('repo')
    if damage=='head_branch':event['pull_request']['head']['ref']='codex/unapproved'
    if damage=='env_branch':env['GITHUB_HEAD_REF']='codex/unapproved'
    if damage=='base_branch':event['pull_request']['base']['ref']='other'
    if damage=='base_repo':event['pull_request']['base']['repo']['full_name']='foreign/repo'
    if damage=='event_kind':env['GITHUB_EVENT_NAME']='pull_request_target'
    if damage=='missing_event':env.pop('GITHUB_EVENT_PATH')
    if damage=='merge_claim':env['GITHUB_SHA']=s.head
    if damage=='merge_event':event['pull_request']['merge_commit_sha']=s.head
    if damage=='head_sha':event['pull_request']['head']['sha']=s.base
    if damage=='base_sha':event['pull_request']['base']['sha']=s.head
    if damage=='wrong_ref':env['GITHUB_REF']='refs/pull/18/merge'
    if damage=='pr_number':event['pull_request']['number']=18
    if damage=='missing_sha':env.pop('GITHUB_SHA')
    if damage=='dirty':(s.root/'synthetic.txt').write_text('UNCOMMITTED')
    if damage=='not_merge':s.git('update-ref','--no-deref','HEAD',s.head)
    if damage=='reversed_parents':
        wrong=s.git('commit-tree',s.tree,'-p',s.head,'-p',s.base,data='reversed\n')
        s.git('update-ref','--no-deref','HEAD',wrong)
        env['GITHUB_SHA']=event['pull_request']['merge_commit_sha']=wrong
    s.path.write_text(json.dumps(event))
    with pytest.raises(ValueError):ci.identity(s.root,env)


def test_optional_scope_leaves_other_workflows_unchanged(checkout):
    s=checkout;s.event['pull_request']['head']['ref']='codex/other'
    s.path.write_text(json.dumps(s.event));s.env['GITHUB_HEAD_REF']='codex/other'
    assert ci.identity(s.root,s.env,optional=True) is None
    assert ci.identity(s.root,{'GITHUB_EVENT_NAME':'push'},optional=True) is None


@pytest.mark.parametrize('result',['failure','cancelled','skipped','timed_out','',None])
@pytest.mark.parametrize('job',ci.NEEDS)
def test_required_gate_rejects_non_success(job,result):
    needs={n:{'result':'success'} for n in ci.NEEDS};needs[job]['result']=result
    with pytest.raises(ValueError,match='REQUIRED_JOB_NOT_SUCCESS'):ci.check_needs(needs)


def test_required_gate_rejects_missing_job_and_accepts_both_success():
    with pytest.raises(ValueError):ci.check_needs({'s1213-targeted':{'result':'success'}})
    ci.check_needs({n:{'result':'success'} for n in ci.NEEDS})


@pytest.mark.parametrize('damage',['failure','error','skipped','missing','extra','duplicate'])
def test_junit_cannot_hide_failed_or_missing_required_node(tmp_path,damage):
    root=ET.Element('testsuite');node=ET.SubElement(root,'testcase',classname='synthetic',name='required')
    if damage in ('failure','error','skipped'):ET.SubElement(node,damage)
    if damage=='missing':root.remove(node)
    if damage in ('extra','duplicate'):ET.SubElement(root,'testcase',classname='synthetic',name='extra' if damage=='extra' else 'required')
    path=tmp_path/'nodes.xml';ET.ElementTree(root).write(path)
    with pytest.raises(ValueError,match='NODE_NOT_PASSED'):ci.check_junit(path,['synthetic::required'])


def test_junit_positive_control(tmp_path):
    path=tmp_path/'nodes.xml';path.write_text('<testsuite><testcase classname="synthetic" name="required"/></testsuite>')
    assert ci.check_junit(path,['synthetic::required'])==1


def test_junit_rejects_xml_declarations(tmp_path):
    from defusedxml.common import DefusedXmlException
    path=tmp_path/'nodes.xml';path.write_text('<!DOCTYPE testsuite><testsuite/>')
    with pytest.raises(DefusedXmlException):ci.check_junit(path,[])


def workflow(name):
    return yaml.load((ci.ROOT/'.github/workflows'/name).read_text(),Loader=yaml.BaseLoader)


def allowed(expression,branch=ci.BRANCH,repository=ci.REPO,head_repo=ci.REPO):
    values={'github.event.pull_request.head.repo.full_name':head_repo,
        'github.event.pull_request.head.ref':branch,'github.repository':repository,
        'github.event_name':'pull_request'}
    for key,value in sorted(values.items(),key=lambda x:-len(x[0])):expression=expression.replace(key,repr(value))
    return eval(expression.replace('always()','True').replace('&&',' and ').replace('||',' or '),{'__builtins__':{}},{})


def test_all_fourteen_jobs_selected_and_same_identity_command():
    count=0
    for name in ('tests.yml','production-runtime.yml','security.yml','beni-s12-s13.yml'):
        config=workflow(name)
        assert 'main' in config['on']['pull_request']['branches']
        assert not any(k in config['on']['pull_request'] for k in ('paths','paths-ignore'))
        for job_id,job in config['jobs'].items():
            assert allowed(job.get('if','True'))
            commands=[s.get('run','') for s in job['steps']]
            assert any('s12_s13_ci.py identity' in c and '--phase before' in c for c in commands)
            after=next(s for s in job['steps'] if '--phase after' in s.get('run',''))
            assert 'always()' in after['if']
            assert 'continue-on-error' not in job or job_id in ('sast-full','semgrep-full')
            count+=2 if job_id=='pytest' else 1
    assert count==14


@pytest.mark.parametrize('job',['s1213-targeted','s1213-postgres'])
def test_review_branch_and_origin_filters_match_strict_runner(job):
    expression=workflow('beni-s12-s13.yml')['jobs'][job]['if']
    assert allowed(expression)
    assert not allowed(expression,branch='codex/unapproved')
    assert not allowed(expression,head_repo='fork/repo')
    assert not allowed(expression,repository='foreign/repo')


def test_final_gate_runs_after_skips_and_no_permission_or_artifact_expansion():
    config=workflow('beni-s12-s13.yml');jobs=config['jobs'];gate=jobs['s1213-required']
    assert 'always()' in gate['if'] and set(gate['needs'])==set(ci.NEEDS)
    assert allowed(gate['if'],head_repo='fork/repo'), 'skipped fork jobs must not make gate skip'
    assert jobs['s1213-postgres']['needs']=='s1213-targeted'
    assert config['permissions']=={'contents':'read'}
    for job in jobs.values():
        assert job['permissions']=={'contents':'read'}
        for step in job['steps']:
            assert step.get('continue-on-error') not in ('true',True)
            if 'upload-artifact' in step.get('uses',''):
                assert step['with']['retention-days']=='1'
                assert 'runtime' not in step['with']['path'] and 'runs/' not in step['with']['path']


def fake_manifest(folder,source):
    folder.mkdir(parents=True)
    value={'run_id':folder.name,'candidate':{'sha':source['execution_sha'],'tree':source['tree'],'clean':True},
        'status':'PASS_LOCAL_SCOPED','steps':{'1':'PASS','5':'PASS','6':'PASS'},
        'cleanup':{'status':'PASS','api_stopped':True,'runtime_removed':True,'postgres':{'removed':True,'server_stopped':True}},
        'schema':[],'expected_manifest_sha256':'synthetic-hash'}
    (folder/'manifest.json').write_text(json.dumps(value))
    for name in ('step5.json','step6.json'):(folder/name).write_text('{"status":"PASS"}')
    (folder/'restart-observation.json').write_text('{}')
    return value


@pytest.mark.parametrize('damage',['cleanup','runtime_present','tree','step5','secret','schema'])
def test_service_receipt_refuses_unclean_or_wrong_source(tmp_path,damage):
    source={'execution_sha':'a'*40,'tree':'b'*40};folder=tmp_path/'1'
    value=fake_manifest(folder,source)
    if damage=='cleanup':value['cleanup']['status']='FAIL'
    if damage=='runtime_present':(folder/'runtime').mkdir()
    if damage=='tree':value['candidate']['tree']='c'*40
    if damage=='secret':value['jwt_secret']='SYNTHETIC_MUST_NOT_UPLOAD'
    if damage=='schema':value['schema']=[{'path':'unexpected','bytes':1,'sha256':'x'}]
    (folder/'manifest.json').write_text(json.dumps(value))
    if damage=='step5':(folder/'step5.json').write_text('{"status":"FAIL"}')
    with pytest.raises(ValueError):ci.check_service(folder,source,([], 'synthetic-hash'))


def test_service_receipt_positive_control(tmp_path):
    source={'execution_sha':'a'*40,'tree':'b'*40};folder=tmp_path/'1';value=fake_manifest(folder,source)
    assert ci.check_service(folder,source,([], 'synthetic-hash'))==value


def test_first_service_failure_never_starts_second_or_uploads_runtime(monkeypatch,tmp_path):
    calls=[];source={'execution_sha':'a'*40,'tree':'b'*40}
    monkeypatch.setattr(ci,'identity',lambda:source)
    monkeypatch.setattr(ci,'evidence_root',lambda:tmp_path)
    monkeypatch.setattr(ci,'service_inputs',lambda:([], 'synthetic-hash'))
    def fail(command,**kw):calls.append(command);return SimpleNamespace(returncode=1)
    monkeypatch.setattr(ci.subprocess,'run',fail)
    with pytest.raises(ValueError,match='SERVICE_COMMAND_FAILED'):ci.services()
    assert len(calls)==1 and calls[0][1:4]==['scripts/test_db.py','s13','--output']
    assert not (tmp_path/'postgres/public').exists()


@pytest.mark.parametrize('damage',['none','unclean_first','source_drift','same_cluster'])
def test_two_canonical_runs_require_first_cleanup_and_real_source_receipts(monkeypatch,tmp_path,damage):
    source={'execution_sha':'a'*40,'tree':'b'*40};calls=[];identity_calls=[]
    def observed_identity():
        identity_calls.append(1)
        return {**source,'tree':'c'*40} if damage=='source_drift' and len(identity_calls)>1 else source
    monkeypatch.setattr(ci,'identity',observed_identity)
    monkeypatch.setattr(ci,'evidence_root',lambda:tmp_path)
    monkeypatch.setattr(ci,'service_inputs',lambda:([], 'synthetic-hash'))
    def command(argv,**kw):
        calls.append(argv);ordinal=len(calls)
        folder=Path(argv[-1])/str(ordinal)
        value=fake_manifest(folder,source)
        value['isolation']={'system_identifier':'1' if damage=='same_cluster' else str(ordinal)}
        if damage=='unclean_first':value['cleanup']['status']='FAIL'
        if ordinal==2:
            previous=folder.parent/'1/manifest.json'
            value['repeat_from_zero']='PASS'
            value['previous_clean_run']={'run_id':'1','manifest_sha256':ci.hashlib.sha256(previous.read_bytes()).hexdigest()}
        (folder/'manifest.json').write_text(json.dumps(value))
        (folder/'report.csv').write_text('SYNTHETIC ONLY')
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(ci.subprocess,'run',command)
    if damage=='none':
        ci.services()
        result=json.loads((tmp_path/'postgres/public/result.json').read_text())
        assert result['source']==source and result['repeat_from_zero']=='PASS'
        assert len(calls)==2 and calls[0]==calls[1]
        assert all(c[1:4]==['scripts/test_db.py','s13','--output'] for c in calls)
        assert not any(p.name=='runtime' for p in (tmp_path/'postgres/public').rglob('*'))
    else:
        with pytest.raises(ValueError):ci.services()
        assert len(calls)==(2 if damage=='same_cluster' else 1)
        assert not (tmp_path/'postgres/public/result.json').exists()


def test_end_of_job_drift_cannot_overwrite_original_tree_receipt(monkeypatch,tmp_path):
    source={'execution_sha':'a'*40,'tree':'b'*40}
    monkeypatch.setattr(ci,'evidence_root',lambda:tmp_path)
    monkeypatch.setattr(ci,'identity',lambda **kw:source)
    monkeypatch.setenv('GITHUB_JOB','synthetic-job')
    monkeypatch.delenv('S1213_VARIANT',raising=False)
    ci.record_identity('before')
    monkeypatch.setattr(ci,'identity',lambda **kw:{**source,'tree':'c'*40})
    with pytest.raises(ValueError,match='JOB_IDENTITY_DRIFT'):ci.record_identity('after')
    before=tmp_path/'identities/synthetic-job-default-before.json'
    assert json.loads(before.read_text())==source
    assert not (tmp_path/'identities/synthetic-job-default-after.json').exists()


@pytest.mark.parametrize('case',['complete','missing'])
def test_targeted_orchestrator_uses_named_inventory_and_offline_guard(monkeypatch,tmp_path,case):
    source={'execution_sha':'a'*40,'tree':'b'*40};calls=[]
    monkeypatch.setattr(ci,'identity',lambda:source)
    monkeypatch.setattr(ci,'evidence_root',lambda:tmp_path)
    inventory=json.loads((ci.ROOT/'scripts/s12_s13_ci_nodes.json').read_text())
    def command(argv,**kw):
        calls.append(argv)
        assert 'tests.beni_night.offline' in argv
        assert all(selector in argv for selector in inventory['selectors'])
        assert kw['env']['PYTEST_DISABLE_PLUGIN_AUTOLOAD']=='1'
        tree=ET.Element('testsuite')
        for node in inventory['nodes'][:-1] if case=='missing' else inventory['nodes']:
            classname,name=node.split('::',1);ET.SubElement(tree,'testcase',classname=classname,name=name)
        ET.ElementTree(tree).write(tmp_path/'targeted/nodes.xml')
        (tmp_path/'targeted/network.json').write_text(json.dumps({'pytest_exitstatus':0,
            'unexpected_outbound_attempts':0,'external_connections_permitted':0,'blocked_canary_attempts':2}))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(ci.subprocess,'run',command)
    if case=='missing':
        with pytest.raises(ValueError,match='NODE_NOT_PASSED'):ci.targeted()
        assert not (tmp_path/'targeted/result.json').exists()
    else:
        ci.targeted();result=json.loads((tmp_path/'targeted/result.json').read_text())
        assert result['source']==source and result['executed_nodes']==sum(inventory['expected_counts'].values())
    assert len(calls)==1
