"""Reuse the existing real-app browser harness with S16-owned temp and records."""
import argparse, importlib.util, json, subprocess, sys, uuid
sys.dont_write_bytecode=True
from pathlib import Path
from run_checks import ROOT, owned, env_for, digest
p=argparse.ArgumentParser();p.add_argument('--session',required=True);p.add_argument('--evidence',required=True);p.add_argument('gate');p.add_argument('--kind',default='client');p.add_argument('--scenario');a=p.parse_args()
session,evidence=owned(a.session,a.evidence);temp=session/(a.gate+'-browser-'+uuid.uuid4().hex);temp.mkdir()
shots=evidence/(a.gate+'-browser');shots.mkdir();env=env_for(temp,evidence)
module=Path(importlib.util.find_spec('playwright').origin).parent/'driver'/'package'/'index.mjs'
assert module.is_file()
# CI installs Chromium into its explicitly owned run/attempt directory. Preserve
# that one runtime path through the existing sanitized child environment.
if browser_path:=__import__('os').environ.get('PLAYWRIGHT_BROWSERS_PATH'):
    assert Path(browser_path).is_dir()
    env['PLAYWRIGHT_BROWSERS_PATH']=browser_path
env.update(VX_PLAYWRIGHT_MODULE=module.as_uri(),VX_PYTHON=sys.executable,VX_N10_SCREENSHOTS=str(shots),VX_SPRINT04='1',VX_BROWSER_DOWNLOADS=str(temp/'downloads'),VX_S15_RESOURCE_RECORD=str(shots/'resources.json'),SYSTEMDRIVE='C:')
if os_channel:=__import__('os').environ.get('VX_BROWSER_CHANNEL'):
    assert os_channel in ('chrome','msedge');env['VX_BROWSER_CHANNEL']=os_channel
    for key in ('PROGRAMFILES','PROGRAMFILES(X86)'):
        if key in __import__('os').environ:env[key]=__import__('os').environ[key]
scenario=a.scenario or a.gate
if scenario not in ('15.1','16.1'):env.update(VX_S15_GATE=scenario,VX_S15_KIND=a.kind)
if scenario!='16.1':env.update(VX_S16_GATE=scenario,VX_S16_DB=str(temp/'beni.sqlite'))
if a.kind=='expert':env['VX_SPRINT05']='1'
if a.kind=='court':env['VX_SPRINT06']='1'
driver='tests/beni-life-browser.mjs' if scenario=='beni.life' else 'tests/live-n10-profile-ui-e2e.mjs'
before=digest();cmd=['node',driver]
with (evidence/(a.gate+'-browser.log')).open('w',encoding='utf-8') as log:
    child=subprocess.Popen(cmd,cwd=ROOT/'frontend-v2-ng',env=env,stdout=log,stderr=subprocess.STDOUT)
    try:code=child.wait(timeout=220)
    except subprocess.TimeoutExpired:
        # Preserve identities instead of claiming orphan child cleanup after a timeout.
        child.kill();child.wait();code=124
record={'command':cmd,'wrapper_command':[sys.executable,*sys.argv],'gate':a.gate,'scenario':a.scenario or a.gate,'kind':a.kind,'head':env['VX_S08_CODE_SHA'],'start_digest':before,'finish_digest':digest(),'exit':code,'pid':child.pid,'process_exited':child.poll() is not None,'temp':str(temp),'runtime':sys.version,'class':'APP_SYNTHETIC_BROWSER'}
(evidence/(a.gate+'-browser-execution.json')).write_text(json.dumps(record,indent=2),encoding='utf-8')
assert before==record['finish_digest'],'STALE: content changed'
print('BROWSER_EXIT='+str(code));raise SystemExit(code)
