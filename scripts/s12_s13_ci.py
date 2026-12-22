"""CI receipts for S12/S13. No cloud API, business writer or alternate LAB.

Reuse the reviewed S09 raw-Git helpers, without changing its branch admission.
Only the explicit services command launches the canonical owned PostgreSQL LAB.
"""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts.beni_office_lab.ci_identity import _field,_event,_git,_oid

REPO='benny13n-creator/vindex-ai'
BRANCH='codex/beni-s12-s13-review-local-20261211'
NEEDS=('s1213-targeted','s1213-postgres')


def identity(root=ROOT,environ=None,optional=False):
    env=os.environ if environ is None else environ
    if optional and env.get('GITHUB_EVENT_NAME')!='pull_request':return None
    event=_event(env)
    head_ref=_field(event,'pull_request','head','ref')
    if optional:
        # The existing eleven regular jobs call this stdlib-only receipt hook.
        # #10 uses its own exact source contract; it must not silently receive
        # NOT_APPLICABLE merely because its branch is different from S12/S13.
        from scripts.output10_lab.service_contract import BRANCH as output_branch,source as output_source
        if head_ref==output_branch or env.get('GITHUB_HEAD_REF')==output_branch:
            return output_source(root,env,event,_field(event,'pull_request','head','sha'),
                _field(event,'pull_request','base','sha'))
    if optional and head_ref!=BRANCH and env.get('GITHUB_HEAD_REF')!=BRANCH:
        return None
    if (env.get('GITHUB_ACTIONS')!='true' or env.get('GITHUB_EVENT_NAME')!='pull_request'
        or env.get('GITHUB_REPOSITORY')!=REPO or _field(event,'repository','full_name')!=REPO
        or _field(event,'pull_request','head','repo','full_name')!=REPO
        or _field(event,'pull_request','base','repo','full_name')!=REPO
        or head_ref!=BRANCH or env.get('GITHUB_HEAD_REF')!=BRANCH
        or _field(event,'pull_request','base','ref')!='main' or env.get('GITHUB_BASE_REF')!='main'):
        raise ValueError('S1213_SOURCE_NOT_APPROVED')
    number=event.get('number');pr=event['pull_request']
    head=_field(pr,'head','sha');base=_field(pr,'base','sha');claimed=env.get('GITHUB_SHA')
    # Name only the failed field; never dump the event, environment or tokens.
    # The event merge hint is optional snapshot metadata, not execution identity.
    # Only actual Git HEAD/ref/tree and exact base/head parents prove that below.
    checks=(('number',type(number) is int and number>0),
        ('pull_request.number',type(pr.get('number')) is int and pr.get('number')==number),
        ('pull_request.head.sha',_oid(head)),('pull_request.base.sha',_oid(base)),
        ('GITHUB_SHA',_oid(claimed)),('GITHUB_REF',env.get('GITHUB_REF')==f'refs/pull/{number}/merge'),
        ('pull_request.merge_commit_sha',pr.get('merge_commit_sha') is None or _oid(pr['merge_commit_sha'])))
    for field,valid in checks:
        if not valid:raise ValueError('S1213_EVENT_IDENTITY_MISMATCH:'+field)
    root=Path(root).resolve()
    if Path(_git(root,'rev-parse','--show-toplevel')).resolve()!=root:
        raise ValueError('S1213_CHECKOUT_ROOT_MISMATCH')
    actual=_git(root,'rev-parse','--verify','HEAD')
    merge_ref=_git(root,'rev-parse','--verify',f'refs/remotes/pull/{number}/merge')
    for oid in (actual,base,head):
        if _git(root,'cat-file','-t',oid)!='commit':
            raise ValueError('S1213_COMMIT_OBJECT_REQUIRED')
    header=_git(root,'cat-file','-p',actual).split('\n\n',1)[0].splitlines()
    parents=[s[7:] for s in header if s.startswith('parent ')]
    trees=[s[5:] for s in header if s.startswith('tree ')]
    tree=_git(root,'rev-parse','--verify','HEAD^{tree}')
    if (actual!=claimed or merge_ref!=actual or parents!=[base,head] or trees!=[tree]
        or not _oid(tree) or _git(root,'cat-file','-t',tree)!='tree'):
        raise ValueError('S1213_ACTUAL_MERGE_MISMATCH')
    _git(root,'diff','--quiet','HEAD','--')
    return {'repository':REPO,'head_repository':REPO,'head_ref':BRANCH,'base_ref':'main',
        'head_sha':head,'base_sha':base,'execution_sha':actual,'tree':tree,
        'merge_parents':parents,'checkout_ref':env['GITHUB_REF'],'checkout_verified':True}


def evidence_root(environ=None):
    env=os.environ if environ is None else environ
    temp=env.get('RUNNER_TEMP')
    if not temp or not Path(temp).is_absolute():raise ValueError('S1213_RUNNER_TEMP_REQUIRED')
    root=Path(temp)/'beni-s1213'
    if ROOT==root.resolve() or ROOT in root.resolve().parents:raise ValueError('S1213_EVIDENCE_INSIDE_SOURCE')
    root.mkdir(parents=True,exist_ok=True)
    return root


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def record_identity(phase,optional=False):
    source=identity(optional=optional)
    if source is None:
        print('S1213_IDENTITY_NOT_APPLICABLE');return
    label=os.environ.get('GITHUB_JOB','job')+'-'+os.environ.get('S1213_VARIANT','default')
    if not all(c.isalnum() or c in '-_.' for c in label):raise ValueError('S1213_INVALID_JOB_LABEL')
    path=evidence_root()/'identities'/(label+'-'+phase+'.json')
    if phase=='after':
        before=path.with_name(label+'-before.json')
        if not before.is_file() or json.loads(before.read_text())!=source:
            raise ValueError('S1213_JOB_IDENTITY_DRIFT')
    write(path,source)
    print('S1213_CHECKOUT '+json.dumps({'job':label,'phase':phase,**source}))


def check_needs(needs):
    if set(needs)!=set(NEEDS) or any(needs[n].get('result')!='success' for n in NEEDS):
        raise ValueError('S1213_REQUIRED_JOB_NOT_SUCCESS')


def check_junit(path,expected):
    # Existing dependency, loaded only after target dependencies, not by the
    # stdlib-only identity preflight used in every regular CI job.
    from defusedxml import ElementTree
    nodes=list(ElementTree.parse(path,forbid_dtd=True,forbid_entities=True,forbid_external=True).getroot().iter('testcase'))
    actual=[n.get('classname','')+'::'+n.get('name','') for n in nodes]
    if (not nodes or len(actual)!=len(set(actual)) or set(actual)!=set(expected)
        or any(n.find(k) is not None for n in nodes for k in ('failure','error','skipped'))):
        raise ValueError('S1213_REQUIRED_NODE_NOT_PASSED')
    return len(nodes)


def targeted():
    source=identity();out=evidence_root()/'targeted';out.mkdir(exist_ok=False)
    inventory=json.loads((ROOT/'scripts/s12_s13_ci_nodes.json').read_text())
    env={**os.environ,'PYTEST_DISABLE_PLUGIN_AUTOLOAD':'1','PYTHON_DOTENV_DISABLED':'1',
        'BENI_NIGHT_ROOT':str(out),'BENI_NIGHT_NETWORK_EVIDENCE':str(out/'network.json')}
    (out/'evidence').mkdir()
    command=[sys.executable,'-m','pytest','-p','tests.beni_night.offline','-p','anyio.pytest_plugin',
        '-p','pytest_asyncio.plugin','-q','-o','xfail_strict=true',*inventory['selectors'],
        '--basetemp',str(out/'runtime'),'--junitxml',str(out/'nodes.xml')]
    result=subprocess.run(command,cwd=ROOT,env=env,timeout=600)
    if result.returncode:raise ValueError('S1213_TARGETED_COMMAND_FAILED')
    count=check_junit(out/'nodes.xml',inventory['nodes'])
    network=json.loads((out/'network.json').read_text())
    if (network['pytest_exitstatus']!=0 or network['unexpected_outbound_attempts']!=0
        or network['external_connections_permitted']!=0 or network['blocked_canary_attempts']!=2):
        raise ValueError('S1213_OFFLINE_GUARD_FAILED')
    if identity()!=source:raise ValueError('S1213_TARGETED_SOURCE_DRIFT')
    write(out/'result.json',{'status':'PASS','source':source,'executed_nodes':count,'network':network})


def service_inputs(root=ROOT):
    # Read the existing canonical FILES declaration; never invent a parallel schema.
    module=ast.parse((root/'scripts/s13_finance_lab/schema.py').read_text())
    files=next(ast.literal_eval(n.value) for n in module.body if isinstance(n,ast.Assign)
        and any(isinstance(t,ast.Name) and t.id=='FILES' for t in n.targets))
    schema=[{'path':p,'bytes':len((root/p).read_bytes()),
        'sha256':hashlib.sha256((root/p).read_bytes()).hexdigest()} for p in files]
    fixture=root/'tests/fixtures/s13_finance_case.json'
    return schema,hashlib.sha256(fixture.read_bytes()).hexdigest()


def check_public(value):
    forbidden={'password','jwt_secret','runtime_db','access_token','refresh_token','dsn','field_encryption_key'}
    if isinstance(value,dict):
        if forbidden.intersection(k.lower() for k in value):raise ValueError('S1213_SECRET_FIELD_IN_EVIDENCE')
        for child in value.values():check_public(child)
    elif isinstance(value,list):
        for child in value:check_public(child)


def check_service(folder,source,inputs):
    m=json.loads((folder/'manifest.json').read_text())
    if (folder.name!=m['run_id'] or m['candidate']!={'sha':source['execution_sha'],'tree':source['tree'],'clean':True}
        or m['status']!='PASS_LOCAL_SCOPED' or m['steps']!={'1':'PASS','5':'PASS','6':'PASS'}
        or m['cleanup'].get('status')!='PASS' or not m['cleanup'].get('api_stopped')
        or m['cleanup'].get('postgres')!={'removed':True,'server_stopped':True}
        or not m['cleanup'].get('runtime_removed') or (folder/'runtime').exists()):
        raise ValueError('S1213_SERVICE_NOT_VERIFIED')
    if ([{k:item[k] for k in ('path','bytes','sha256')} for item in m['schema']]!=inputs[0]
        or m['expected_manifest_sha256']!=inputs[1]):raise ValueError('S1213_SERVICE_INPUT_DRIFT')
    for name in ('manifest.json','step5.json','step6.json','restart-observation.json'):
        data=json.loads((folder/name).read_text());check_public(data)
        if name.startswith('step') and data.get('status')!='PASS':raise ValueError('S1213_SERVICE_STEP_NOT_PASS')
    return m


def services():
    source=identity();out=evidence_root()/'postgres';out.mkdir(exist_ok=False)
    inputs=service_inputs();records=[]
    for ordinal in (1,2):
        # The only execution path is the already-qualified canonical command.
        result=subprocess.run([sys.executable,'scripts/test_db.py','s13','--output',str(out/'runs')],
            cwd=ROOT,timeout=240)
        if result.returncode:raise ValueError('S1213_SERVICE_COMMAND_FAILED')
        manifests=list((out/'runs').glob('*/manifest.json'))
        fresh=[p for p in manifests if p.parent.name not in [r['run_id'] for r in records]]
        if len(fresh)!=1:raise ValueError('S1213_SERVICE_RUN_COUNT_MISMATCH')
        m=check_service(fresh[0].parent,source,inputs)
        if ordinal==2:
            previous=out/'runs'/records[0]['run_id']/'manifest.json'
            if (m.get('repeat_from_zero')!='PASS' or m['isolation']['system_identifier']==records[0]['system_identifier']
                or m.get('previous_clean_run')!={'run_id':records[0]['run_id'],
                    'manifest_sha256':hashlib.sha256(previous.read_bytes()).hexdigest()}):
                raise ValueError('S1213_FRESH_REPEAT_NOT_VERIFIED')
        records.append({'run_id':m['run_id'],'system_identifier':m['isolation']['system_identifier']})
        # Upload only an allowlist of public proof, never runtime, config or logs.
        public=out/'public'/str(ordinal);public.mkdir(parents=True)
        for name in ('manifest.json','step5.json','step6.json','restart-observation.json','report.csv'):
            shutil.copyfile(fresh[0].parent/name,public/name)
        if identity()!=source:raise ValueError('S1213_SERVICE_SOURCE_DRIFT')
    write(out/'public'/'result.json',{'status':'PASS','source':source,'runs':records,'repeat_from_zero':'PASS'})


def pg17_versions(pg,run=subprocess.check_output):
    versions={}
    for tool in ('postgres','initdb','pg_ctl','psql'):
        path=pg/tool
        if not path.is_file():raise ValueError('S1213_PG_TOOL_MISSING')
        version=run([str(path),'--version'],text=True,timeout=15).strip()
        if not re.search(r'\(PostgreSQL\) 17\.\d+(?:\D|$)',version):
            raise ValueError('S1213_POSTGRES_17_REQUIRED')
        versions[tool]={'version':version,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    return versions


def pg17_tools():
    source=identity()
    if sys.platform!='linux' or os.geteuid()==0:raise ValueError('S1213_NON_ROOT_LINUX_REQUIRED')
    pg=Path('/usr/lib/postgresql/17/bin')
    if os.environ.get('VINDEX_PG_BIN')!=str(pg):raise ValueError('S1213_PG_PATH_REQUIRED')
    root=evidence_root();install=json.loads((root/'pg17-install.json').read_text())
    if (install.get('method')!='signed-pgdg-apt' or install.get('fingerprint')!='B97B0AFCAA1A47F044F244A07FCC7D46ACCC4CF8'
        or install.get('clusters_unchanged') is not True):raise ValueError('S1213_PG_PROVENANCE_REQUIRED')
    versions=pg17_versions(pg)
    packages=subprocess.check_output(['dpkg-query','-W','-f=${Package} ${Version}\n',
        'postgresql-17','postgresql-client-17'],text=True,timeout=15).strip().splitlines()
    expected=[f'postgresql-17 {install["server"]}',f'postgresql-client-17 {install["client"]}']
    if sorted(packages)!=sorted(expected):raise ValueError('S1213_PG_PACKAGE_DRIFT')
    write(root/'pg17-tools.json',{'source':source,'uid':os.geteuid(),'install':install,'tools':versions,'packages':packages})
    print('S1213_PG17_TOOLS_VERIFIED '+json.dumps(versions))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=('identity','targeted','services','pg17','gate'))
    parser.add_argument('--optional',action='store_true')
    parser.add_argument('--phase',choices=('before','after'),default='before')
    args=parser.parse_args()
    if args.command=='identity':record_identity(args.phase,args.optional)
    elif args.command=='targeted':targeted()
    elif args.command=='services':services()
    elif args.command=='pg17':pg17_tools()
    else:
        source=identity();check_needs(json.loads(os.environ['S1213_NEEDS']))
        print('S1213_TARGET_WORKFLOW_PASS '+json.dumps(source))


if __name__=='__main__':main()
