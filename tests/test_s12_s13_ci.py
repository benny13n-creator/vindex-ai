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
    git('update-ref','refs/remotes/pull/17/merge',merge)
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


@pytest.mark.parametrize('field',['null','absent'])
def test_opened_event_without_merge_hint_still_requires_actual_git(checkout,field):
    s=checkout
    if field=='null':s.event['pull_request']['merge_commit_sha']=None
    else:s.event['pull_request'].pop('merge_commit_sha')
    s.path.write_text(json.dumps(s.event))
    observed=ci.identity(s.root,s.env)
    assert observed['execution_sha']==s.merge and observed['tree']==s.tree
    assert observed['merge_parents']==[s.base,s.head]


@pytest.mark.parametrize('hint',['previous_merge','unavailable','head'])
def test_event_merge_hint_is_not_the_execution_identity(checkout,hint):
    s=checkout
    if hint=='previous_merge':
        old_head=s.git('commit-tree',s.tree,'-p',s.base,data='previous PR head\n')
        value=s.git('commit-tree',s.tree,'-p',s.base,'-p',old_head,data='previous PR merge\n')
    else:value='f'*40 if hint=='unavailable' else s.head
    assert value!=s.merge
    s.event['action']='synchronize';s.event['pull_request']['merge_commit_sha']=value
    s.path.write_text(json.dumps(s.event))
    observed=ci.identity(s.root,s.env)
    assert observed['execution_sha']==s.merge and observed['tree']==s.tree
    assert observed['merge_parents']==[s.base,s.head]
    assert observed['head_sha']==s.head and observed['base_sha']==s.base


@pytest.mark.parametrize('damage',[
    'claimed_sha','claimed_ref','merge_ref','head_claim','base_claim','parents','dirty',
    'missing_base','missing_head','missing_tree','missing_merge','destination','fork',
])
def test_different_merge_hint_cannot_bypass_actual_checkout_or_origin(checkout,damage):
    s=checkout;s.event['pull_request']['merge_commit_sha']='f'*40
    s.path.write_text(json.dumps(s.event))
    assert ci.identity(s.root,s.env)['checkout_verified'] is True
    if damage=='claimed_sha':s.env['GITHUB_SHA']=s.head
    if damage=='claimed_ref':s.env['GITHUB_REF']='refs/pull/18/merge'
    if damage=='merge_ref':s.git('update-ref','refs/remotes/pull/17/merge',s.head)
    if damage=='head_claim':s.event['pull_request']['head']['sha']=s.base
    if damage=='base_claim':s.event['pull_request']['base']['sha']=s.head
    if damage=='parents':
        wrong=s.git('commit-tree',s.tree,'-p',s.head,'-p',s.base,data='wrong parent order\n')
        s.git('update-ref','--no-deref','HEAD',wrong)
        s.git('update-ref','refs/remotes/pull/17/merge',wrong)
        s.env['GITHUB_SHA']=wrong  # Isolate parent check: all actual refs agree.
    if damage=='dirty':(s.root/'synthetic.txt').write_text('UNCOMMITTED SYNTHETIC')
    if damage.startswith('missing_'):
        oid=getattr(s,damage.removeprefix('missing_'))
        path=s.root/'.git/objects'/oid[:2]/oid[2:]
        assert path.is_file() and s.root in path.resolve().parents
        path.chmod(0o600);path.unlink()
    if damage=='destination':s.env['GITHUB_REPOSITORY']='foreign/repo'
    if damage=='fork':s.event['pull_request']['head']['repo']['full_name']='fork/repo'
    s.path.write_text(json.dumps(s.event))
    with pytest.raises(ValueError):ci.identity(s.root,s.env)


@pytest.mark.parametrize('missing',['base','head','tree','merge'])
def test_missing_git_object_is_not_metadata_success(checkout,missing):
    s=checkout;oid=getattr(s,missing)
    object_file=s.root/'.git/objects'/oid[:2]/oid[2:]
    assert object_file.is_file() and s.root in object_file.resolve().parents
    object_file.chmod(0o600)  # Owned loose Git fixture objects are read-only on Windows.
    object_file.unlink()
    with pytest.raises(ValueError):ci.identity(s.root,s.env)


@pytest.mark.parametrize('damage',['missing','wrong'])
def test_actual_pr_merge_ref_is_required(checkout,damage):
    s=checkout
    if damage=='missing':s.git('update-ref','-d','refs/remotes/pull/17/merge')
    else:s.git('update-ref','refs/remotes/pull/17/merge',s.head)
    with pytest.raises(ValueError):ci.identity(s.root,s.env)


@pytest.mark.parametrize('damage,field',[
    ('event_number_type','number'),('event_number_missing','number'),
    ('pr_number_type','pull_request.number'),('pr_number_missing','pull_request.number'),
    ('pr_number_mismatch','pull_request.number'),('head_oid','pull_request.head.sha'),
    ('base_oid','pull_request.base.sha'),('claimed_oid','GITHUB_SHA'),
    ('merge_ref','GITHUB_REF'),('merge_hint','pull_request.merge_commit_sha'),
])
def test_metadata_rejection_identifies_exact_field_without_dump(checkout,damage,field):
    s=checkout
    if damage=='event_number_type':s.event['number']='17'
    if damage=='event_number_missing':s.event.pop('number')
    if damage=='pr_number_type':s.event['pull_request']['number']='17'
    if damage=='pr_number_missing':s.event['pull_request'].pop('number')
    if damage=='pr_number_mismatch':s.event['pull_request']['number']=18
    if damage=='head_oid':s.event['pull_request']['head']['sha']='not-an-oid'
    if damage=='base_oid':s.event['pull_request']['base']['sha']=None
    if damage=='claimed_oid':s.env.pop('GITHUB_SHA')
    if damage=='merge_ref':s.env['GITHUB_REF']='refs/pull/18/merge'
    if damage=='merge_hint':s.event['pull_request']['merge_commit_sha']='not-an-oid'
    s.path.write_text(json.dumps(s.event))
    with pytest.raises(ValueError) as error:ci.identity(s.root,s.env)
    assert str(error.value)=='S1213_EVENT_IDENTITY_MISMATCH:'+field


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
    if damage=='merge_event':event['pull_request']['merge_commit_sha']='not-an-oid'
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


def test_job_env_has_no_unavailable_runner_context():
    config=workflow('beni-s12-s13.yml')
    for job in config['jobs'].values():
        assert not any('runner.' in value for value in job.get('env',{}).values())
    for name in ('s1213-targeted','s1213-postgres'):
        steps=config['jobs'][name]['steps']
        cache=next(i for i,s in enumerate(steps) if 'TIKTOKEN_CACHE_DIR=' in s.get('run',''))
        install=next(i for i,s in enumerate(steps) if 'install_dependencies.py' in s.get('run',''))
        assert cache<install
        assert '$RUNNER_TEMP/s1213-public-tokenizer' in steps[cache]['run']
        assert '"$GITHUB_ENV"' in steps[cache]['run']


def test_compile_installs_git_before_checkout_and_all_jobs_fetch_objects():
    steps=workflow('production-runtime.yml')['jobs']['compile-on-production-python']['steps']
    checkout_index=next(i for i,s in enumerate(steps) if 'actions/checkout@' in s.get('uses',''))
    pre_checkout='\n'.join(s.get('run','') for s in steps[:checkout_index])
    assert 'apt-get install -y --no-install-recommends git ca-certificates' in pre_checkout
    assert 'git --version' in pre_checkout
    for name in ('tests.yml','production-runtime.yml','security.yml','beni-s12-s13.yml'):
        for job in workflow(name)['jobs'].values():
            checkouts=[s for s in job['steps'] if 'actions/checkout@' in s.get('uses','')]
            assert len(checkouts)==1
            assert checkouts[0].get('with',{}).get('fetch-depth')=='0'


def test_postgres_job_prepares_trusted_major_before_canonical_nonroot_runs():
    job=workflow('beni-s12-s13.yml')['jobs']['s1213-postgres']
    assert job['runs-on']=='ubuntu-24.04'
    commands=[s.get('run','') for s in job['steps']]
    prepare=next(i for i,c in enumerate(commands) if 'bash scripts/s12_s13_pg17.sh' in c)
    check=next(i for i,c in enumerate(commands) if 's12_s13_ci.py pg17' in c)
    runs=next(i for i,c in enumerate(commands) if 's12_s13_ci.py services' in c)
    assert prepare<check<runs
    assert 'sudo' not in commands[runs]


@pytest.mark.parametrize('damage',['none','16','18','unparseable','missing'])
def test_pg17_checks_every_actual_binary_not_path_name(tmp_path,damage):
    tools=('postgres','initdb','pg_ctl','psql');calls=[]
    for tool in tools:(tmp_path/tool).write_bytes(b'SYNTHETIC TOOL')
    if damage=='missing':(tmp_path/'psql').unlink()
    def version(argv,**kw):
        calls.append(argv)
        assert kw=={'text':True,'timeout':15} and argv[1:]==['--version']
        major=damage if Path(argv[0]).name=='psql' and damage in ('16','18') else '17'
        return 'not a version' if damage=='unparseable' else f'{Path(argv[0]).name} (PostgreSQL) {major}.9 (Ubuntu)'
    if damage=='none':
        result=ci.pg17_versions(tmp_path,version)
        assert set(result)==set(tools) and len(calls)==4
        assert all(v['sha256']==ci.hashlib.sha256(b'SYNTHETIC TOOL').hexdigest() for v in result.values())
    else:
        with pytest.raises(ValueError):ci.pg17_versions(tmp_path,version)


@pytest.mark.parametrize('damage',['none','root','key','method','clusters','package'])
def test_pg17_receipt_requires_nonroot_trust_and_installed_packages(monkeypatch,tmp_path,damage):
    source={'execution_sha':'a'*40,'tree':'b'*40};calls=[]
    monkeypatch.setattr(ci,'identity',lambda:source)
    monkeypatch.setattr(ci.sys,'platform','linux')
    monkeypatch.setattr(ci.os,'geteuid',lambda:0 if damage=='root' else 1001,raising=False)
    monkeypatch.setenv('VINDEX_PG_BIN',str(Path('/usr/lib/postgresql/17/bin')))
    monkeypatch.setattr(ci,'evidence_root',lambda:tmp_path)
    install={'method':'signed-pgdg-apt','fingerprint':'B97B0AFCAA1A47F044F244A07FCC7D46ACCC4CF8',
        'server':'17.9-1.pgdg24.04+1','client':'17.9-1.pgdg24.04+1','clusters_unchanged':True}
    if damage=='key':install['fingerprint']='0'*40
    if damage=='method':install['method']='untrusted'
    if damage=='clusters':install['clusters_unchanged']=False
    (tmp_path/'pg17-install.json').write_text(json.dumps(install))
    monkeypatch.setattr(ci,'pg17_versions',lambda pg:calls.append(pg) or {'postgres':{'version':'SYNTHETIC 17.9'}})
    package='16.9' if damage=='package' else install['server']
    def installed(argv,**kw):
        assert argv[0]=='dpkg-query' and set(argv[-2:])=={'postgresql-17','postgresql-client-17'}
        return f'postgresql-17 {package}\npostgresql-client-17 {install["client"]}\n'
    monkeypatch.setattr(ci.subprocess,'check_output',installed)
    if damage=='none':
        ci.pg17_tools()
        result=json.loads((tmp_path/'pg17-tools.json').read_text())
        assert result['source']==source and result['uid']==1001 and result['install']==install
    else:
        with pytest.raises(ValueError):ci.pg17_tools()
        assert not (tmp_path/'pg17-tools.json').exists()
        if damage!='package':assert not calls


def test_pgdg_installer_trust_no_default_cluster_and_restore_policy():
    script=(ci.ROOT/'scripts/s12_s13_pg17.sh').read_text()
    for required in ("set -euo pipefail",'github-hosted','ubuntu:24.04',
        'test "$(id -u)" -ne 0','B97B0AFCAA1A47F044F244A07FCC7D46ACCC4CF8',
        "https://www.postgresql.org/media/keys/ACCC4CF8.asc",'gpg --batch --show-keys --with-colons',
        'test "$observed" = "$fingerprint"','signed-by=%s','https://apt.postgresql.org/pub/repos/apt noble-pgdg main',
        'create_main_cluster = false','exit 101','trap cleanup EXIT',
        'cmp "$work/clusters.before" "$work/clusters.after"',
        '"postgresql-17=$server" "postgresql-client-17=$client"',
        'sudo cp -a "$work/createcluster.conf" "$conf"',
        'sudo cp -a "$work/policy-rc.d" "$policy"'):
        assert required in script
    assert script.index('test "$observed" = "$fingerprint"')<script.index('sudo apt-get update')
    assert script.index('create_main_cluster = false')<script.index('apt-get install')
    assert not any(s in script for s in ('--allow-unauthenticated','trusted=yes','pg_createcluster ',
        'pg_ctl start','systemctl start','sudo initdb','sudo python','rm -rf'))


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
