"""Fail-closed PR checkout and result contract, before any LAB resources."""
import json,os,re
from pathlib import Path
from scripts.night01_b4.contract import git,require,ROOT,REPO
BRANCH='codex/night01-obligations-local-20261221'
PROGRAM='0bff9ab755993508101fd7d6e8fd50f0ee2850db'
STEPS=('login','confirmed_sources','choose','replay','refresh','restart','source_changed','postponement','RLS','OFF','network')


def identity(root=ROOT,env=None,event=None):
    env=os.environ if env is None else env
    if event is None:event=json.loads(Path(env['GITHUB_EVENT_PATH']).read_text())
    pr=event.get('pull_request',{});head=pr.get('head',{});base=pr.get('base',{})
    require(env.get('GITHUB_ACTIONS')=='true' and env.get('GITHUB_EVENT_NAME')=='pull_request','OB_PR_REQUIRED')
    require(env.get('GITHUB_REPOSITORY')==REPO and event.get('repository',{}).get('full_name')==REPO
        and event['repository'].get('private') is False and head.get('repo',{}).get('full_name')==REPO
        and base.get('repo',{}).get('full_name')==REPO,'OB_PUBLIC_ORIGIN_REQUIRED')
    require(head.get('ref')==BRANCH and env.get('GITHUB_HEAD_REF')==BRANCH and base.get('ref')=='main'
        and env.get('GITHUB_BASE_REF')=='main','OB_BRANCH_REQUIRED')
    number=event.get('number')
    require(type(number) is int and number>0 and pr.get('number')==number,'OB_PR_NUMBER_REQUIRED')
    require(env.get('GITHUB_REF')==f'refs/pull/{number}/merge','OB_MERGE_REF_REQUIRED')
    for value in (head.get('sha'),base.get('sha'),env.get('GITHUB_SHA')):
        require(isinstance(value,str) and re.fullmatch('[a-f0-9]{40}',value) is not None,'OB_SHA_REQUIRED')
    actual=git(root,'rev-parse','--verify','HEAD');tree=git(root,'rev-parse','--verify','HEAD^{tree}')
    parents=git(root,'show','-s','--format=%P',actual).split()
    require(actual==env['GITHUB_SHA'] and actual==git(root,'rev-parse','--verify',f'refs/remotes/pull/{number}/merge')
        and parents==[base['sha'],head['sha']],'OB_ACTUAL_CHECKOUT_MISMATCH')
    for oid,kind in [(actual,'commit'),(head['sha'],'commit'),(base['sha'],'commit'),(tree,'tree'),(PROGRAM,'commit')]:
        require(git(root,'cat-file','-t',oid)==kind,'OB_GIT_OBJECT_REQUIRED')
    git(root,'merge-base','--is-ancestor',PROGRAM,head['sha'])
    paths=git(root,'diff','--name-only',PROGRAM,head['sha']).splitlines()
    require(all(p in ('.github/workflows/night01-obligations.yml','docs/v2-execution/BENI_REGISTAR_SPRINTOVA.md','docs/implementation/NIGHT01_OBLIGATIONS.md')
        or p.startswith(('scripts/night01_obligations/','tests/night01_obligations/')) for p in paths),'OB_PROGRAM_CHANGED_WITHOUT_REQUALIFICATION')
    require(not git(root,'status','--porcelain'),'OB_DIRTY_CHECKOUT')
    return dict(repository=REPO,head_ref=BRANCH,head_sha=head['sha'],base_sha=base['sha'],execution_sha=actual,tree=tree,merge_parents=parents,program_sha=PROGRAM)


def preflight():
    import sys
    require(sys.platform=='linux' and sys.version_info[:2]==(3,11) and os.geteuid()!=0,'OB_UBUNTU_PY311_NONROOT_REQUIRED')
    require(os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('RUNNER_OS')=='Linux'
        and 'VERSION_ID="24.04"' in Path('/etc/os-release').read_text(),'OB_STANDARD_FREE_RUNNER_REQUIRED')
    require(Path(os.environ.get('RUNNER_TEMP','')).is_absolute(),'OB_OWNED_TEMP_REQUIRED')
    require(all(re.fullmatch('[1-9][0-9]*',os.environ.get(k,'')) for k in ('GITHUB_RUN_ID','GITHUB_RUN_ATTEMPT')),'OB_RUN_ID_REQUIRED')
    require(not any(os.environ.get(k) for k in ('SUPABASE_URL','SUPABASE_SERVICE_KEY','DATABASE_URL','PGPASSWORD','OPENAI_API_KEY','PINECONE_API_KEY')),'OB_AMBIENT_CREDENTIAL_REFUSED')
    require(all(p.name in ('.env.example','.env.template') for p in ROOT.glob('.env*')),'OB_PRIVATE_ENV_REFUSED')
    return identity()


def accept(proof,observer,source):
    require(proof.get('status')=='PASS' and proof.get('source')==source,'OB_SOURCE_OR_RESULT_MISMATCH')
    require(all(proof.get('steps',{}).get(k)=='PASS' for k in STEPS),'OB_REQUIRED_STEP_NOT_EXECUTED')
    require(proof.get('external_browser_requests')==0 and proof.get('unexpected_outbound')==0,'OB_EGRESS_DETECTED')
    require(observer['same_matter'] and observer['foreign_unchanged'] and observer['reminder_rows']==2
        and observer['first_choice']==proof['first_choice'] and observer['cancelled_choice']==proof['cancelled_choice']
        and observer['old_status']=='odlozeno' and observer['new_status']=='zakazano'
        and observer['replacement_id']==proof['replacement_id'],'OB_DURABLE_RESULT_MISMATCH')
    return {'status':'PASS','source':source,'observer':observer,'steps':proof['steps'],'boundary':'real GoTrue/PostgREST/PG/RLS/V2; in-app time only; no external delivery'}
