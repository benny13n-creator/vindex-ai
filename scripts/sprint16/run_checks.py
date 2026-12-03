"""S16 local-only launcher: explicit nodes, fresh owned temp, existing egress guard."""
import argparse, hashlib, json, os, stat, subprocess, sys, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
EXCLUDES=None
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def manifest():
    ps=subprocess.check_output(['git',*(['-c','core.excludesfile='+str(EXCLUDES)] if EXCLUDES else []),'ls-files','--cached','--others','--exclude-standard'],cwd=ROOT,text=True).splitlines()
    return {p:sha(ROOT/p) for p in sorted(set(ps)) if (p.endswith(('.py','.js','.mjs','.html','.css','.json','.sql')) or p=='.gitattributes' or p.startswith('frontend-v2-ng/src/beni-assets/')) and not p.startswith('artifacts/')}
def digest():return hashlib.sha256(json.dumps(list(manifest().items()),separators=(',',':')).encode()).hexdigest()
def owned(session, evidence):
    global EXCLUDES
    session=Path(session).resolve();evidence=Path(evidence).resolve()
    marker=json.loads((evidence/'OWNERSHIP.json').read_text(encoding='utf-8'))
    assert marker['runtime_root']==str(session) and marker['evidence_root']==str(evidence)
    assert evidence!=session and evidence not in session.parents and session not in evidence.parents
    # Path.is_junction is unavailable on production Python3.11. Windows lstat
    # exposes the reparse flag; POSIX has no such flag and still checks symlinks.
    reparse=bool(getattr(session.lstat(),'st_file_attributes',0) & getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0))
    assert session.is_dir() and not session.is_symlink() and not reparse
    EXCLUDES=evidence/'git-empty-excludes'
    if not EXCLUDES.exists():EXCLUDES.write_text('',encoding='utf-8')
    return session,evidence
def env_for(temp,evidence):
    env={k:os.environ[k] for k in ('PATH','SYSTEMROOT','WINDIR','USERPROFILE','LOCALAPPDATA','APPDATA','COMSPEC','PATHEXT','CONDA_PREFIX') if k in os.environ}
    env.update(TEMP=str(temp),TMP=str(temp),TMPDIR=str(temp),PYTHONUTF8='1',PYTHONIOENCODING='utf-8',PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',PYTHON_DOTENV_DISABLED='1',OPENAI_API_KEY='sk-s15-synthetic-disabled',PINECONE_API_KEY='s15-disabled',SUPABASE_URL='https://fake.supabase.co',SUPABASE_SERVICE_KEY='s15-synthetic-disabled',FOUNDER_EMAILS='s15@example.invalid',FIELD_ENCRYPTION_KEY='a'*64,SENTRY_DSN='',VX_TEST_ARTIFACTS=str(evidence),VX_S08_RUN_ID=uuid.uuid4().hex,VX_S08_CODE_SHA=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip())
    marker=json.loads((Path(evidence)/'OWNERSHIP.json').read_text(encoding='utf-8'))
    env['TIKTOKEN_CACHE_DIR']=str(Path(marker['runtime_root'])/'tokenizer')
    env['PYTHONDONTWRITEBYTECODE']='1'
    env['VX_S15_EVIDENCE']=str(evidence)
    assert not (ROOT/'.env').exists()
    return env
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--session',required=True);p.add_argument('--evidence',required=True);p.add_argument('gate');p.add_argument('nodes',nargs='+');a=p.parse_args()
    session,evidence=owned(a.session,a.evidence);temp=session/(a.gate+'-'+uuid.uuid4().hex);temp.mkdir()
    base=temp/'pytest';env=env_for(temp,evidence);before=digest()
    code='import asyncio;import sys;sys.path.insert(0,sys.argv.pop(1));from tests import n09_no_external_network as g;g.pytest_configure();import pytest;raise SystemExit(pytest.main(sys.argv[1:]))'
    outputs=evidence/(a.gate+'-outputs');outputs.mkdir();env['VX_TEST_ARTIFACTS']=str(outputs)
    cmd=[sys.executable,'-I','-B','-c',code,str(ROOT),*a.nodes,'-q','--disable-warnings','--basetemp='+str(base),'-o','cache_dir='+str(temp/'pytest-cache'),'--junitxml='+str(evidence/(a.gate+'.xml'))]
    rec={'command':cmd,'head':env['VX_S08_CODE_SHA'],'content_digest':before,'runtime':sys.version,'temp_root':str(temp),'basetemp':str(base),'TEMP_TMP_TMPDIR':str(temp),'class':'APP_SYNTHETIC_BOUNDARIES'}
    with (evidence/(a.gate+'.log')).open('w',encoding='utf-8') as log:
        child=subprocess.Popen(cmd,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        rec['pid']=child.pid
        try:rec['exit']=child.wait(timeout=300)
        except subprocess.TimeoutExpired:
            child.kill();child.wait();rec['exit']=124
    rec.update(process_exited=child.poll() is not None,finish_digest=digest(),log_sha256=sha(evidence/(a.gate+'.log')))
    (evidence/(a.gate+'-execution.json')).write_text(json.dumps(rec,indent=2),encoding='utf-8')
    assert before==rec['finish_digest'],'STALE: content changed'
    print(a.gate+' EXIT='+str(rec['exit']));raise SystemExit(rec['exit'])
