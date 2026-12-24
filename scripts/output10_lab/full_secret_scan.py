"""Full Git range scan, independent of the action's paginated PR commit list."""
import argparse,hashlib,json,os,platform,re,shutil,subprocess,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
REPO='benny13n-creator/vindex-ai'
def git(root,*args):
    return subprocess.check_output(['git','-C',str(root),*args],stderr=subprocess.DEVNULL,text=True).strip()
def commit(root,value):
    if not isinstance(value,str) or not re.fullmatch('[a-f0-9]{40}',value):raise ValueError('FULL_SECRET_INVALID_SHA')
    if git(root,'rev-parse',value+'^{commit}')!=value:raise ValueError('FULL_SECRET_OBJECT_MISMATCH')
    return value
def source(root,base,head):
    base=commit(root,base);head=commit(root,head)
    subprocess.run(['git','-C',str(root),'merge-base','--is-ancestor',base,head],check=True,capture_output=True)
    result={'base':base,'head':head,'execution_sha':git(root,'rev-parse','HEAD'),
      'tree':git(root,'rev-parse','HEAD^{tree}'),
      'commits':git(root,'rev-list','--reverse',base+'..'+head,'--').splitlines()}
    if not result['commits']:raise ValueError('FULL_SECRET_EMPTY_RANGE')
    return result
def admission(root,env,event):
    if env.get('GITHUB_REPOSITORY')!=REPO or event.get('repository',{}).get('full_name')!=REPO:
        raise ValueError('FULL_SECRET_REPOSITORY_MISMATCH')
    actual=git(root,'rev-parse','HEAD')
    if env.get('GITHUB_SHA')!=actual:raise ValueError('FULL_SECRET_CHECKOUT_MISMATCH')
    if env.get('GITHUB_EVENT_NAME')=='pull_request':
        pr=event['pull_request'];base=pr['base']['sha'];head=pr['head']['sha']
        number=event['number'];ref='refs/pull/'+str(number)+'/merge'
        if env.get('GITHUB_REF')!=ref or git(root,'rev-parse','refs/remotes/pull/'+str(number)+'/merge')!=actual:
            raise ValueError('FULL_SECRET_MERGE_REF_MISMATCH')
        if git(root,'show','-s','--format=%P','HEAD').split()!=[base,head]:
            raise ValueError('FULL_SECRET_PARENT_MISMATCH')
        if number==135 and (pr['head'].get('repo',{}).get('full_name')!=REPO or pr['base'].get('repo',{}).get('full_name')!=REPO
             or pr['head'].get('ref')!='codex/night01-output10-local-20261221' or pr['base'].get('ref')!='main'):
            raise ValueError('FULL_SECRET_OUTPUT10_ORIGIN_MISMATCH')
    elif env.get('GITHUB_EVENT_NAME')=='push':
        base=event['before'];head=event['after']
        if head!=actual:raise ValueError('FULL_SECRET_PUSH_MISMATCH')
    elif env.get('GITHUB_EVENT_NAME')=='workflow_dispatch':
        # Preserve the existing manual workflow: scan the entire current
        # history rather than inventing a PR merge identity from a branch ref.
        commit(root,actual)
        return {'base':None,'head':actual,'execution_sha':actual,'tree':git(root,'rev-parse','HEAD^{tree}'),
          'commits':git(root,'rev-list','--reverse','HEAD').splitlines(),
          'parents':git(root,'show','-s','--format=%P','HEAD').split(),'scope':'FULL_HISTORY_DISPATCH_NOT_PR_ACCEPTANCE'}
    else:raise ValueError('FULL_SECRET_PR_OR_PUSH_REQUIRED')
    result=source(root,base,head)
    result['parents']=git(root,'show','-s','--format=%P','HEAD').split()
    return result
def run(args):
    if git(ROOT,'status','--porcelain'):raise ValueError('FULL_SECRET_DIRTY_SOURCE')
    if args.base or args.head:
        if os.environ.get('GITHUB_ACTIONS')=='true' or not args.base or not args.head:
            raise ValueError('FULL_SECRET_LOCAL_OVERRIDE_REFUSED')
        identity=source(ROOT,args.base,args.head)
        if identity['head']!=identity['execution_sha']:raise ValueError('FULL_SECRET_LOCAL_HEAD_REQUIRED')
    else:
        event=json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text())
        identity=admission(ROOT,os.environ,event)
    binary=Path(args.gitleaks or shutil.which('gitleaks') or (Path(tempfile.gettempdir())/'gitleaks-8.30.1'/'gitleaks'))
    provenance=json.loads((ROOT/'security/gitleaks-runtime.json').read_text())
    key='windows_x64' if platform.system()=='Windows' else 'linux_x64'
    if hashlib.sha256(binary.read_bytes()).hexdigest()!=provenance['binaries'][key]:
        raise ValueError('FULL_SECRET_BINARY_HASH_MISMATCH')
    version=subprocess.check_output([str(binary),'version'],text=True).strip()
    if version!='8.30.1':raise ValueError('FULL_SECRET_VERSION_MISMATCH')
    output=Path(args.output).resolve()
    if output.is_relative_to(ROOT):raise ValueError('FULL_SECRET_OUTPUT_INSIDE_SOURCE')
    output.mkdir(parents=True,exist_ok=False)
    policies={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in ('.gitleaks.toml','.gitleaksignore')}
    report=output/'redacted-findings.json'
    range_arg=identity['base']+'..'+identity['head'] if identity['base'] else identity['head']
    logopts='--full-history --diff-merges=first-parent '+range_arg+' --'
    command=[str(binary),'detect','--source',str(ROOT),'--config',str(ROOT/'.gitleaks.toml'),
      '--redact=100','--exit-code=2','--report-format=json','--report-path',str(report),'--log-opts='+logopts]
    start=time.monotonic()
    result=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,
      encoding='utf-8',errors='replace',timeout=180)
    findings=json.loads(report.read_text()) if report.is_file() else None
    unchanged=policies=={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in policies}
    summary={'source':identity,'version':version,'binary_sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),
      'policy_sha256':policies,'command':command,'duration':time.monotonic()-start,'exit':result.returncode,
      'findings':len(findings) if isinstance(findings,list) else None,'policy_unchanged':unchanged,
      'stderr_sha256':hashlib.sha256(result.stderr.encode()).hexdigest(),
      'report_sha256':hashlib.sha256(report.read_bytes()).hexdigest() if report.is_file() else None,
      'git_clean_after':not git(ROOT,'status','--porcelain')}
    summary['status']='PASS' if result.returncode==0 and findings==[] and unchanged and summary['git_clean_after'] else 'FAIL'
    (output/'manifest.json').write_text(json.dumps(summary,indent=2)+'\n')
    print('FULL_SECRET_SCAN '+json.dumps(summary))
    return 0 if summary['status']=='PASS' else 1
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--base');p.add_argument('--head');p.add_argument('--gitleaks');p.add_argument('--output',required=True)
    raise SystemExit(run(p.parse_args()))

