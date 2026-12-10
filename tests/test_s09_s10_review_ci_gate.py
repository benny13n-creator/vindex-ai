"""Static CI/runner source admission, not an executed container-service claim."""
import ast
from pathlib import Path
from types import SimpleNamespace
import pytest
import yaml

ROOT=Path(__file__).resolve().parents[1]
BRANCH='codex/beni-s09-s10-review-local-20261210'
OLD='codex/beni-s09-archive-closure-20261207'
REPO='benny13n-creator/vindex-ai'


def workflow():
    return yaml.load((ROOT/'.github/workflows/beni-s09-archive.yml').read_text(),Loader=yaml.BaseLoader)


@pytest.mark.parametrize('job',['client-source','calibration','archive'])
def test_named_review_jobs_admit_exact_source_and_deny_forks(job):
    from scripts.beni_office_lab.ci_identity import REPOSITORY,S09_BRANCHES
    assert REPOSITORY==REPO and set(S09_BRANCHES)=={BRANCH,OLD}
    gate=workflow()['jobs'][job]['if']
    def allowed(branch,repository=REPO,head_repo=REPO):
        values={'github.repository':repository,'github.event.pull_request.head.repo.full_name':head_repo,
                'github.event.pull_request.head.ref':branch}
        expression=gate
        for name,value in sorted(values.items(),key=lambda p:-len(p[0])):expression=expression.replace(name,repr(value))
        return eval(expression.replace('&&',' and ').replace('||',' or '),{'__builtins__':{}},{})
    assert allowed(BRANCH),'NEW_REVIEW_BRANCH_SILENTLY_SKIPPED'
    assert allowed(OLD)
    assert not allowed('codex/unreviewed') and not allowed(BRANCH,head_repo='fork/vindex-ai')
    assert not allowed(BRANCH,repository='other/vindex-ai')
    assert workflow()['on']['pull_request']['branches']==['main']


def test_archive_runner_admits_same_exact_branches_and_rejects_others():
    tree=ast.parse((ROOT/'scripts/beni_office_lab/service_runner.py').read_text())
    run=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run')
    block=next(n for n in run.body if isinstance(n,ast.If) and isinstance(n.test,ast.Name) and n.test.id=='s09_archive')
    check=block.body[0];assert isinstance(check,ast.Assert)
    for branch,expected in [(BRANCH,True),(OLD,True),('codex/unreviewed',False),('',False)]:
        result=eval(compile(ast.Expression(check.test),'<actual-runner-source-gate>','eval'),
                    {'os':SimpleNamespace(environ={'GITHUB_HEAD_REF':branch})})
        assert bool(result)==expected,'WORKFLOW_RUNNER_SOURCE_MISMATCH'


def test_client_job_executes_scope_nodes_and_both_browser_scenarios():
    steps=workflow()['jobs']['client-source']['steps']
    run='\n'.join(s.get('run','') for s in steps)
    assert 'tests/test_s10_instruction_scope.py' in run and 'tests/test_s09_s10_review_ci_gate.py' in run
    assert 'tests/test_s09_ci_source.py' in run and 'tests/test_s09_ci_checkout.py' in run
    assert 'for scenario in amount-only appendix-only' in run
    assert 'tests.beni_night.s10_instruction_server' in run
    assert 'frontend-v2-ng/tests/beni-s10-instruction-scope.mjs' in run
    for name in ('client-source','calibration','archive'):
        assert workflow()['jobs'][name]['runs-on']=='ubuntu-24.04'
    assert workflow()['jobs']['archive']['strategy']['matrix']['corpus']==['A','B']
    assert workflow()['jobs']['archive']['needs']=='calibration'


def test_regular_checks_target_main_without_head_branch_or_path_filter():
    for name in ('tests.yml','production-runtime.yml','security.yml'):
        config=yaml.load((ROOT/'.github/workflows'/name).read_text(),Loader=yaml.BaseLoader)
        trigger=config['on']['pull_request']
        assert 'main' in trigger['branches']
        assert not any(k in trigger for k in ('paths','paths-ignore','branches-ignore'))
        for job in config['jobs'].values():
            assert 'github.head_ref' not in job.get('if','') and 'pull_request.head.ref' not in job.get('if','')
