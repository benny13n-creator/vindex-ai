"""Pure admission/verdict for the existing standard Ubuntu LAB, never dispatch."""
import json,os,re,subprocess,sys
from pathlib import Path
from scripts.output10_lab.source import ROOT
REPO='benny13n-creator/vindex-ai'
BRANCH='codex/night01-output10-local-20261221'
STEPS=('login','agent_access_controls','word','draft_adapter','preview_zero','invoice','pdf_report','restart_replay','foreign','readonly','complete_zip','ordinary_off_atomic','recurring_off_atomic','network')

def require(ok,code):
    if not ok:raise ValueError(code)

def git(root,*args):return subprocess.check_output(['git','-C',str(root),*args],stderr=subprocess.DEVNULL,text=True).strip()

def source(root,env,event,expected_head,expected_base):
    require(Path(git(root,'rev-parse','--show-toplevel')).resolve()==Path(root).resolve(),'OUTPUT10_CHECKOUT_ROOT_MISMATCH')
    pr=event.get('pull_request',{});head=pr.get('head',{});base=pr.get('base',{})
    require(env.get('GITHUB_ACTIONS')=='true' and env.get('GITHUB_EVENT_NAME')=='pull_request','OUTPUT10_PR_REQUIRED')
    require(env.get('GITHUB_REPOSITORY')==REPO and event.get('repository',{}).get('full_name')==REPO and event['repository'].get('private') is False
       and head.get('repo',{}).get('full_name')==REPO and base.get('repo',{}).get('full_name')==REPO,'OUTPUT10_PUBLIC_ORIGIN_REQUIRED')
    require(head.get('ref')==BRANCH and env.get('GITHUB_HEAD_REF')==BRANCH and base.get('ref')=='main' and env.get('GITHUB_BASE_REF')=='main','OUTPUT10_REVIEW_BRANCH_REQUIRED')
    number=event.get('number');require(type(number) is int and number>0 and pr.get('number')==number,'OUTPUT10_PR_NUMBER_REQUIRED')
    for value in (head.get('sha'),base.get('sha'),expected_head,expected_base,env.get('GITHUB_SHA')):
        require(isinstance(value,str) and re.fullmatch('[a-f0-9]{40}',value) is not None,'OUTPUT10_SHA_REQUIRED')
    require(head['sha']==expected_head and base['sha']==expected_base,'OUTPUT10_APPROVED_SOURCE_DRIFT')
    require(env.get('GITHUB_REF')==f'refs/pull/{number}/merge','OUTPUT10_MERGE_REF_REQUIRED')
    actual=git(root,'rev-parse','--verify','HEAD');tree=git(root,'rev-parse','--verify','HEAD^{tree}')
    parents=git(root,'show','-s','--format=%P',actual).split()
    require(actual==env['GITHUB_SHA'] and actual==git(root,'rev-parse','--verify',f'refs/remotes/pull/{number}/merge') and parents==[expected_base,expected_head],'OUTPUT10_ACTUAL_CHECKOUT_MISMATCH')
    for oid,kind in ((actual,'commit'),(tree,'tree'),(expected_head,'commit'),(expected_base,'commit')):
        require(git(root,'cat-file','-t',oid)==kind,'OUTPUT10_GIT_OBJECT_REQUIRED')
    require(not git(root,'status','--porcelain'),'OUTPUT10_DIRTY_SOURCE_REFUSED')
    return {'execution_sha':actual,'tree':tree,'head_sha':expected_head,'base_sha':expected_base,'parents':parents,'repository':REPO,'branch':BRANCH}

def preflight(expected_head,expected_base):
    require(sys.platform=='linux' and sys.version_info[:2]==(3,11) and os.geteuid()!=0,'OUTPUT10_STANDARD_UBUNTU_PY311_NONROOT_REQUIRED')
    env=os.environ
    require(env.get('RUNNER_ENVIRONMENT')=='github-hosted' and env.get('RUNNER_OS')=='Linux' and 'VERSION_ID="24.04"' in Path('/etc/os-release').read_text(),'OUTPUT10_STANDARD_RUNNER_REQUIRED')
    require(all(re.fullmatch('[1-9][0-9]*',env.get(k,'')) for k in ('GITHUB_RUN_ID','GITHUB_RUN_ATTEMPT')),'OUTPUT10_RUN_ID_REQUIRED')
    require(Path(env.get('RUNNER_TEMP','')).is_absolute(),'OUTPUT10_RUNNER_TEMP_REQUIRED')
    require(not any(env.get(k) for k in ('SUPABASE_URL','SUPABASE_SERVICE_KEY','DATABASE_URL','PGPASSWORD','OPENAI_API_KEY','PINECONE_API_KEY')),'OUTPUT10_AMBIENT_CREDENTIAL_REFUSED')
    require(all(p.name in ('.env.example','.env.template') for p in ROOT.glob('.env*')),'OUTPUT10_PRIVATE_ENV_REFUSED')
    event=json.loads(Path(env['GITHUB_EVENT_PATH']).read_text())
    return source(ROOT,env,event,expected_head,expected_base)

def verdict(proof,observer,identity):
    require(proof.get('source')==identity and proof.get('status')=='PASS','OUTPUT10_EXECUTED_SOURCE_REQUIRED')
    require(all(proof.get('steps',{}).get(k)=='PASS' for k in STEPS),'OUTPUT10_REQUIRED_STEP_NOT_EXECUTED')
    require(proof.get('archive_scope')=='COMPLETE_CASE_VERIFIED','OUTPUT10_PARTIAL_ZIP_IS_NOT_COMPLETE')
    require(observer.get('invoices')==1 and observer.get('linked_entries')==2,'OUTPUT10_BUSINESS_IDENTITY_MISMATCH')
    require(observer.get('id')==proof.get('invoice_id') and observer.get('number')==proof.get('invoice_number'),'OUTPUT10_INVOICE_REPLAY_MISMATCH')
    require(observer.get('gross')=='2400.90' and observer.get('status')=='izdata','OUTPUT10_AMOUNT_OR_STATUS_MISMATCH')
    require(proof.get('external_browser_requests')==0 and proof.get('unexpected_outbound')==0,'OUTPUT10_EGRESS_FAILED')
    require(proof.get('gmail_client')=='PRODUCTION_TRANSPORT_WITH_LOCAL_GOOGLE_HTTP_DOUBLE'
        and proof.get('gmail_replay_after_api_restart') is True
        and proof.get('real_google_requests')==0,'OUTPUT10_NEW_GMAIL_CLIENT_NOT_EXECUTED')
    require(proof.get('google_mock_counts')=={'creates':1,'reads':1,'sends':0},'OUTPUT10_GMAIL_WITNESS_COUNTS_MISMATCH')
    require(all(observer.get(k)==1 for k in ('gmail_attempts','gmail_created','gmail_verified')),
        'OUTPUT10_GMAIL_DURABLE_STATE_MISMATCH')
    ordinary=observer.get('ordinary',{})
    require(ordinary.get('count')==1 and ordinary.get('id')==proof.get('ordinary_id') and ordinary.get('number')==proof.get('ordinary_number')
      and ordinary.get('gross')=='2400.90' and ordinary.get('status')=='nacrt'
      and observer.get('ordinary_links')==2 and observer.get('ordinary_audits')==1 and observer.get('broken_billing_links')==0,
      'OUTPUT10_ORDINARY_ATOMIC_NOT_EXECUTED')
    recurring=observer.get('recurring',{})
    require(recurring=={'count':1,'id':proof.get('recurring_id'),'number':proof.get('recurring_number'),'gross':'0.16','status':'nacrt'}
      and isinstance(proof.get('recurring_id'),str) and isinstance(proof.get('recurring_number'),str)
      and observer.get('recurring_date')=='2030-02-28' and observer.get('recurring_audits')==1
      and recurring['number']!=ordinary['number'],'OUTPUT10_RECURRING_ATOMIC_NOT_EXECUTED')
    from scripts.output10_lab.service_ingress_contract import validate
    ingress=validate(proof,observer)
    require(proof.get('steps',{}).get('scan_to_saved_draft')=='PASS','OUTPUT10_SCAN_STEP_NOT_EXECUTED')
    return {'status':'PASS_REAL_SERVICES_DECLARED_SCOPE','source':identity,'ingress':ingress,'live_gmail':'NOT_RUN','lawyer':'NOT_RUN','activation':'OFF'}
