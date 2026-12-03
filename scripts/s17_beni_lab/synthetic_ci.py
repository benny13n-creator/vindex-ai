"""Explicit related browser/XML regressions, separate from native target DB proof."""
import argparse,base64,hashlib,json,os,shutil,subprocess,sys,uuid
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
def paths():
    ident=os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT']
    base=Path(os.environ['RUNNER_TEMP']).resolve()
    return base/('s17-ui-runtime-'+ident),base/('s17-ui-evidence-'+ident)

def browser_owner():
    base=Path(os.environ['RUNNER_TEMP']).resolve();ident=os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT']
    target=base/('s17-ui-browser-'+ident)
    assert Path(os.environ['PLAYWRIGHT_BROWSERS_PATH']).resolve()==target and not target.is_symlink()
    return target,base/('s17-ui-browser-owner-'+ident+'.json')

def prepare_browser():
    target,marker=browser_owner();assert not target.exists() and not marker.exists()
    marker.write_text(json.dumps({'path':str(target),'nonce':uuid.uuid4().hex}));target.mkdir()

def run():
    r,e=paths();r.mkdir();e.mkdir();nonce=uuid.uuid4().hex
    marker={'run_id':nonce,'nonce':nonce,'runtime_root':str(r),'evidence_root':str(e),'base_sha':os.environ['GITHUB_SHA']}
    (e/'OWNERSHIP.json').write_text(json.dumps(marker));(e/'git-empty-excludes').write_text('')
    sentinel=r/'sentinel';sentinel.write_text(nonce);assert sentinel.read_text()==nonce;sentinel.unlink();assert not sentinel.exists()
    cache=r/'tokenizer';cache.mkdir();os.environ['TIKTOKEN_CACHE_DIR']=str(cache)
    from tiktoken.load import read_file_cached
    lock=json.loads((ROOT/'scripts/r13_ci_lab/sources.json').read_text())['tokenizer']
    read_file_cached(lock['url'],lock['sha256'])
    scenarios=[('client','16.14','client'),('expert','16.14','expert'),('court','16.14','court'),('context','16.13','client'),('a11y','16A.8','client'),('motion','16A.5','client'),('touch','16A.6','client'),('audio','voice.htmlaudio','client'),('upgrade','beni.upgrade','client'),('life','beni.life','client'),('sheet','17.sheet.2','client'),('poses','17.sheet.3','client')]
    rc=0
    try:
        for label,scenario,kind in scenarios:
            cmd=[sys.executable,'-B','scripts/sprint16/run_browser.py','--session',str(r),'--evidence',str(e),label,'--scenario',scenario,'--kind',kind]
            p=subprocess.run(cmd,cwd=ROOT)
            if p.returncode:
                rc=p.returncode
                # Fixed harness diagnostics only; no server stream, session or
                # arbitrary evidence export. Preserve the concrete failed edge.
                log=e/(label+'-browser.log')
                lines=log.read_text(encoding='utf-8').splitlines() if log.exists() else []
                safe=[line[:700] for line in lines if line.startswith(('FAIL  ','RUNTIME  '))]
                print('S17_SYNTHETIC_FAILURE '+json.dumps({'scenario':scenario,'kind':kind,'diagnostic':safe[-4:]}),flush=True)
                break
        if rc==0:
            (e/'FLOW-PROOF-INDEX.json').write_text(json.dumps({k:k+'-browser' for k in ['client','expert','court']}))
            rc=subprocess.run([sys.executable,'-B','scripts/sprint16/run_checks.py','--session',str(r),'--evidence',str(e),'docx','scripts/s17_beni_lab/check_synthetic_docx.py'],cwd=ROOT).returncode
        if rc==0:
            rc=subprocess.run([sys.executable,'-B','scripts/sprint16/run_checks.py','--session',str(r),'--evidence',str(e),'asset',
                'tests/test_ns0051_asset_coherency.py::test_b_beni_reference_png_is_current_build_immutable_and_byte_identical',
                'tests/test_ns0051_asset_coherency.py::test_b_beni_reference_png_wrong_token_is_not_served_or_cached',
                'tests/test_ns0051_asset_coherency.py::test_d_beni_reference_png_preview_and_primary_serve_the_same_source'],cwd=ROOT).returncode
        return rc
    finally:
        # Export only execution/safety results, XML and named synthetic app UI.
        for p in sorted(e.glob('*-execution.json')):
            print('S17_SYNTHETIC '+json.dumps({'file':p.name,'data':json.loads(p.read_text())}),flush=True)
        keyboard_trace=e/'a11y-browser/keyboard-trace.json'
        if keyboard_trace.is_file():
            value=json.loads(keyboard_trace.read_text())
            assert set(value)=={'before','middle','after'}
            for snapshot in value.values():
                assert set(snapshot)=={'tag','id','inDocument','body','trigger','visible'}
                assert all(type(snapshot[key]) is bool for key in ('inDocument','body','trigger','visible'))
                assert all(isinstance(snapshot[key],str) and len(snapshot[key])<=80 for key in ('tag','id'))
            print('S17_SYNTHETIC '+json.dumps({'file':'a11y-browser/keyboard-trace.json','data':value}),flush=True)
        for junit_name in ('docx.xml','asset.xml'):
            junit=e/junit_name
            if junit.exists():print('S17_SYNTHETIC_XML '+json.dumps({'file':junit.name,'xml':junit.read_text()}),flush=True)
        # One explicitly synthetic controller proof, never private session data
        # or an arbitrary JSON/profile directory export.
        audio_proof=e/'audio-browser/audio-browser-proof.json'
        if audio_proof.is_file():
            value=json.loads(audio_proof.read_text(encoding='utf-8'))
            assert value['eleven_quality']=='NOT_TESTED_SYNTHETIC_TONE_ONLY'
            assert value['class']=='REAL_APP_HTTP_CSP_AND_SPEECH_RESOLVER_WITH_SYNTHETIC_AUTH_STORAGE_MODEL_ELEVEN_TRANSPORT'
            print('S17_SYNTHETIC '+json.dumps({'file':'audio-browser/audio-browser-proof.json','data':value}),flush=True)
        upgrade_proof=e/'upgrade-browser/beni-upgrade-proof.json'
        if upgrade_proof.is_file():
            value=json.loads(upgrade_proof.read_text(encoding='utf-8'))
            assert value['quality']=='NOT_TESTED_SYNTHETIC_TONE_ONLY'
            assert value['class']=='ACTUAL_APP_FOREGROUND_REFRESH_WITH_SYNTHETIC_AUTH_STORE_MODEL_TTS'
            print('S17_SYNTHETIC '+json.dumps({'file':'upgrade-browser/beni-upgrade-proof.json','data':value}),flush=True)
        life_proof=e/'life-browser/life-proof.json'
        if life_proof.is_file():
            value=json.loads(life_proof.read_text(encoding='utf-8'))
            assert value['class']=='APP_UI_HTTP_DOUBLES' and value['provider_requests']==0 and value['speech_requests']==0
            print('S17_SYNTHETIC '+json.dumps({'file':'life-browser/life-proof.json','data':value}),flush=True)
        for name in ['context-browser/beni-context-B-late-A-discarded.png','touch-browser/mobile-editor-save-visible.png','audio-browser/audio-desktop-real-app.png','audio-browser/audio-error-visible.png','audio-browser/audio-multisegment-second-active.png','audio-browser/audio-390-real-panel.png','audio-browser/audio-390-panel-top.png','upgrade-browser/beni-upgrade-trigger.png','upgrade-browser/beni-upgrade-desktop.png','upgrade-browser/beni-upgrade-working-front.png','upgrade-browser/beni-upgrade-390.png','upgrade-browser/beni-upgrade-quiet-playing.png','upgrade-browser/beni-upgrade-unknown-cleared.png','life-browser/life-desktop.png','life-browser/life-paused.png','life-browser/life-listening-reference-component.png','life-browser/life-working-front.png','life-browser/life-working-front-moving.png','sheet-browser/actual-panel-64.png','sheet-browser/mobile-390-real-panel.png','poses-browser/actual-working-front.png','poses-browser/component-independent-signals.png','poses-browser/mobile-static-work-front-and-urgent.png','life-browser/life-390.png','life-browser/life-390-moving.png']:
            p=e/name
            if p.is_file():
                blob=p.read_bytes();encoded=base64.b64encode(blob).decode();parts=[encoded[i:i+24000] for i in range(0,len(encoded),24000)]
                for i,part in enumerate(parts):print('S17_IMAGE '+json.dumps({'file':'synthetic/'+name,'sha256':hashlib.sha256(blob).hexdigest(),'index':i,'part':i+1,'total':len(parts),'data':part}),flush=True)

def cleanup():
    r,e=paths()
    if r.exists():
        marker=json.loads((e/'OWNERSHIP.json').read_text());assert Path(marker['runtime_root'])==r and r.parent==Path(os.environ['RUNNER_TEMP']).resolve() and not r.is_symlink()
        for p in e.glob('*-browser-execution.json'):
            x=json.loads(p.read_text());assert x['process_exited']
            resources=json.loads((e/(p.name.replace('-browser-execution.json','-browser'))/'resources.json').read_text())
            assert all(resources[k] for k in ['server_exited','browser_closed','port_closed']),p.name
        # Exact owned runtime only; evidence and previous sessions remain outside.
        shutil.rmtree(r);assert not r.exists()
    target,owner=browser_owner()
    if owner.exists():
        assert json.loads(owner.read_text())['path']==str(target) and target.resolve()==target and not target.is_symlink()
        if target.exists():shutil.rmtree(target)
        assert not target.exists()
    print('S17_SYNTHETIC_CLEANUP '+json.dumps({'runtime_absent':not r.exists(),'owned_browser_absent':not target.exists(),'unknown':0}),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['run','cleanup','prepare-browser']);a=p.parse_args()
    if a.action=='prepare-browser':prepare_browser()
    elif a.action=='cleanup':cleanup()
    else:raise SystemExit(run())
