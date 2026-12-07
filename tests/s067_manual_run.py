"""Own a loopback-only V2 fixture for the existing synthetic manual scenario.

Backend uses the application interpreter; browser helper can use the existing
separate requirements-browser venv. No Docker/cloud/provider/production access.
"""
import argparse,json,os,socket,subprocess,sys,time,urllib.request
from pathlib import Path


def run(runtime,evidence,browser_python):
    if os.environ.get('GITHUB_ACTIONS')=='true':
        assert os.environ.get('GITHUB_REPOSITORY')=='benny13n-creator/vindex-ai'
        assert os.environ.get('GITHUB_HEAD_REF') in (
            'codex/beni-office-sprint-07', 'codex/beni-scoped-read-source-activation'
        )
    runtime.mkdir(parents=True,exist_ok=True);evidence.mkdir(parents=True,exist_ok=True)
    with socket.socket() as probe:probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
    base='http://127.0.0.1:'+str(port)
    with (runtime/'server.log').open('w',encoding='utf-8') as log:
        child=subprocess.Popen([sys.executable,'-m','tests.s067_manual_server',str(port)],stdout=log,stderr=log)
        (runtime/'owned-process.json').write_text(json.dumps({'pid':child.pid,'port':port,'module':'tests.s067_manual_server'}),encoding='utf-8')
        try:
            deadline=time.monotonic()+40
            while True:
                if child.poll() is not None:raise RuntimeError('S067_OWNED_FIXTURE_EXITED')
                try:
                    with urllib.request.urlopen(base+'/__s067',timeout=1) as response:ready=response.status==200
                except (OSError,TimeoutError):ready=False
                if ready:break
                if time.monotonic()>=deadline:raise RuntimeError('S067_OWNED_FIXTURE_START_TIMEOUT')
                time.sleep(.1)
            result=subprocess.run([browser_python,'-m','tests.s067_manual_browser','--base',base,'--evidence',str(evidence)],timeout=180)
            if result.returncode:raise RuntimeError('S067_BROWSER_SCENARIO_FAILED')
            proof=json.loads((evidence/'manual-browser-proof.json').read_text(encoding='utf-8'))
            assert proof['outcome']=='PASS' and proof['outage_saved_A_rev3_B_rev1_readable_with_warning']
        finally:
            if child.poll() is None:child.terminate()
            try:child.wait(timeout=20)
            except subprocess.TimeoutExpired:child.kill();child.wait(timeout=10)
            (evidence/'owned-cleanup.json').write_text(json.dumps({'owned_process_stopped':child.poll() is not None,'external_services_created':0,'new_cost':0}),encoding='utf-8')
    print('S067_OWNED_BROWSER_PASS',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--evidence',required=True);p.add_argument('--browser-python',default=sys.executable);a=p.parse_args()
    run(Path(a.runtime).resolve(),Path(a.evidence).resolve(),a.browser_python)
