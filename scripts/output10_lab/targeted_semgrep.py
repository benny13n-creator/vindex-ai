"""Bounded whole-api supplemental scans. Never substitutes the existing core scan."""
import argparse,hashlib,importlib.metadata,json,os,subprocess,sys,sysconfig,time,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def sha(raw):return hashlib.sha256(raw).hexdigest()
def git(*args):return subprocess.check_output(['git','-C',str(ROOT),*args],stderr=subprocess.DEVNULL).strip()
def rule_bytes(raw,pin):
    if len(raw)>1000000 or sha(raw)!=pin['yaml_sha256']:raise ValueError('TARGET_RULE_DOWNLOAD_HASH')
    import yaml
    value=yaml.safe_load(raw)
    if set(value)!= {'rules'} or len(value['rules'])!=1:raise ValueError('TARGET_RULE_COUNT')
    rule=value['rules'][0]
    if rule['id']!=pin['id'] or rule['metadata']['semgrep.dev']['rule']['version_id']!=pin['revision']:
        raise ValueError('TARGET_RULE_IDENTITY')
    encoded=json.dumps(value,sort_keys=True,separators=(',',':')).encode()
    if sha(encoded)!=pin['loaded_sha256']:raise ValueError('TARGET_RULE_LOADED_HASH')
    return encoded
def accepted(value,pin,size):
    targets=value.get('time',{}).get('targets',[])
    return (value.get('results')==[] and value.get('errors')==[] and not value.get('skipped_rules')
      and value.get('engine_requested')=='OSS'
      and value.get('paths',{}).get('scanned')==['api.py']
      and value.get('time',{}).get('rules')==[pin['id']]
      and len(targets)==1 and targets[0].get('path')=='api.py' and targets[0].get('num_bytes')==size
      and len(targets[0].get('match_times',[]))==1 and targets[0].get('run_time',0)>0)
def run(args):
    pins=json.loads((ROOT/'security/output10-semgrep-pins.json').read_text())
    version=importlib.metadata.version('semgrep')
    if version!=pins['version']:raise ValueError('TARGET_SEMGREP_VERSION')
    api=(ROOT/'api.py').read_bytes()
    if git('status','--porcelain'):raise ValueError('TARGET_DIRTY_SOURCE')
    # Preserve raw blob bytes, including its final newline.
    blob=subprocess.check_output(['git','-C',str(ROOT),'show','HEAD:api.py'])
    if blob!=api:raise ValueError('TARGET_API_BLOB_MISMATCH')
    out=Path(args.output).resolve()
    if out.is_relative_to(ROOT):raise ValueError('TARGET_OUTPUT_INSIDE_SOURCE')
    out.mkdir(parents=True,exist_ok=False)
    identity={'execution_sha':git('rev-parse','HEAD').decode(),'tree':git('rev-parse','HEAD^{tree}').decode(),
      'parents':git('show','-s','--format=%P','HEAD').decode().split(),
      'api_blob':git('rev-parse','HEAD:api.py').decode(),'api_sha256':sha(api),'bytes':len(api)}
    env=dict(os.environ);env.pop('SEMGREP_APP_TOKEN',None);env.pop('SEMGREP_SKIP_VERIFY',None)
    env.update(SEMGREP_SETTINGS_FILE=str(out/'settings.yml'),SEMGREP_LOG_FILE=str(out/'semgrep.log'),
      SEMGREP_USER_DATA_FOLDER=str(out/'private-settings'),SEMGREP_SEND_METRICS='off')
    import semgrep
    core=Path(semgrep.__file__).parent/'bin'/('semgrep-core.exe' if sys.platform=='win32' else 'semgrep-core')
    cli=Path(sysconfig.get_path('scripts'))/('semgrep.exe' if sys.platform=='win32' else 'semgrep')
    if not cli.is_file():raise ValueError('TARGET_CONSOLE_BINARY_REQUIRED')
    # The native console can dispatch to pysemgrep. Never let that resolve to
    # a different global installation ahead of this verified environment.
    env['PATH']=str(cli.parent)+os.pathsep+str(core.parent)+os.pathsep+env.get('PATH','')
    env['SEMGREP_ENABLE_VERSION_CHECK']='0'  # no update/telemetry request; version is checked below
    core_version=subprocess.check_output([str(core),'-version'],env=env,text=True,timeout=15).strip()
    cli_version=subprocess.check_output([str(cli),'--version'],env=env,text=True,timeout=20).strip()
    if 'semgrep-core version: '+version not in core_version or cli_version!=version:
        raise ValueError('TARGET_ENGINE_VERSION_MISMATCH')
    rows=[]
    for pin in pins['rules']:
        if args.rule_dir:raw=(Path(args.rule_dir)/(pin['name']+'.response')).read_bytes()
        else:
            from scripts.output10_lab.tls import prepare
            prepare()
            with urllib.request.urlopen(pin['url'],timeout=25) as response:
                if not response.url.startswith('https://semgrep.dev/'):raise ValueError('TARGET_RULE_ORIGIN')
                raw=response.read(1000001)
        config=out/(pin['name']+'.private-rule.json');config.write_bytes(rule_bytes(raw,pin))
        report=out/(pin['name']+'.json')
        command=[str(cli),'scan','--config='+str(config),'--no-rewrite-rule-ids','--error','--strict',
          '--metrics=off','--json','--time','--timeout=30','-j','1','--output='+str(report),'api.py']
        start=time.monotonic()
        try:
            result=subprocess.run(command,cwd=ROOT,env=env,capture_output=True,text=True,
              encoding='utf-8',errors='replace',timeout=90)
            code=result.returncode;stdout=result.stdout;stderr=result.stderr
        except subprocess.TimeoutExpired:
            code=None;stdout='';stderr='OUTER_TIMEOUT'
        value=json.loads(report.read_text()) if report.is_file() else {}
        rows.append({'name':pin['name'],'id':pin['id'],'revision':pin['revision'],'download_sha256':sha(raw),
          'loaded_sha256':sha(config.read_bytes()),'duration':time.monotonic()-start,'exit':code,
          'command':command,'findings':len(value.get('results',[])),'errors':value.get('errors'),
          'paths':value.get('paths'),'executed_rules':value.get('time',{}).get('rules'),
          'skipped_rules':value.get('skipped_rules',[]),'stderr_sha256':sha(stderr.encode()),
          'status':'PASS' if code==0 and accepted(value,pin,len(api)) else 'FAIL'})
    summary={'source':identity,'version':version,'cli_version':cli_version,'core_version':core_version,
      'core_sha256':sha(core.read_bytes()),'cli_sha256':sha(cli.read_bytes()),'rows':rows,
      'api_unchanged':api==(ROOT/'api.py').read_bytes(),
      'boundary':'PINNED_SUPPLEMENTAL_LOCAL_OR_CURRENT_CI_NOT_HISTORICAL_RULE_PROVENANCE'}
    summary['source_unchanged']=git('rev-parse','HEAD').decode()==identity['execution_sha'] and not git('status','--porcelain')
    summary['status']='PASS' if all(r['status']=='PASS' for r in rows) and summary['api_unchanged'] and summary['source_unchanged'] else 'FAIL'
    (out/'manifest.json').write_text(json.dumps(summary,indent=2)+'\n')
    print('TARGETED_SEMGREP '+json.dumps(summary))
    # Rule bodies remain private ephemeral inputs; never echo or upload them.
    for pin in pins['rules']:(out/(pin['name']+'.private-rule.json')).unlink()
    return 0 if summary['status']=='PASS' else 1
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--rule-dir')
    raise SystemExit(run(p.parse_args()))

