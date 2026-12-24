"""Coverage verdicts reject missing rules, truncated files and false clean JSON."""
import copy,hashlib,json
import pytest
from scripts.output10_lab import targeted_semgrep as s


@pytest.mark.parametrize('installed',[True,False])
def test_run_uses_installed_console_not_removed_python_m_dispatch(tmp_path,monkeypatch,installed):
    """Stop at version probe; this test never claims a scanner actually ran."""
    import sys,sysconfig
    from types import SimpleNamespace
    source=tmp_path/'checkout';source.mkdir();(source/'security').mkdir()
    (source/'security/output10-semgrep-pins.json').write_text(json.dumps({'version':'1.190.0','rules':[]}))
    (source/'api.py').write_bytes(b'print(1)\n')
    scripts=tmp_path/'scripts';scripts.mkdir()
    cli=scripts/('semgrep.exe' if sys.platform=='win32' else 'semgrep')
    if installed:cli.write_bytes(b'CONSOLE_SELECTION_UNIT_FIXTURE_ONLY')
    core=tmp_path/'package/bin';core.mkdir(parents=True)
    monkeypatch.setitem(sys.modules,'semgrep',SimpleNamespace(__file__=str(core.parent/'__init__.py')))
    monkeypatch.setattr(s,'ROOT',source)
    monkeypatch.setattr(s.importlib.metadata,'version',lambda name:'1.190.0')
    monkeypatch.setattr(sysconfig,'get_path',lambda name:str(scripts))
    monkeypatch.setattr(s,'git',lambda *args:b'' if args[0]=='status' else b'a'*40)
    class StopBeforeScan(Exception):pass
    def output(command,**kwargs):
        if command[0]=='git':return (source/'api.py').read_bytes()
        if command[-1]=='-version':return 'semgrep-core version: 1.190.0'
        assert command==[str(cli),'--version'],'REMOVED_MODULE_ENTRYPOINT_SELECTED'
        assert kwargs['env']['PATH'].split(s.os.pathsep)[0]==str(scripts),'GLOBAL_FALLBACK_CAN_SHADOW_PINNED_TOOL'
        raise StopBeforeScan
    monkeypatch.setattr(s.subprocess,'check_output',output)
    expected=StopBeforeScan if installed else ValueError
    with pytest.raises(expected) as error:
        s.run(SimpleNamespace(output=str(tmp_path/'output'),rule_dir=None))
    if not installed:assert 'CONSOLE_BINARY_REQUIRED' in str(error.value)

def pin():
    value={'rules':[{'id':'synthetic.rule','metadata':{'semgrep.dev':{'rule':{'version_id':'r1'}}}}]}
    raw=json.dumps(value).encode();encoded=json.dumps(value,sort_keys=True,separators=(',',':')).encode()
    return raw,{'id':'synthetic.rule','revision':'r1','yaml_sha256':hashlib.sha256(raw).hexdigest(),'loaded_sha256':hashlib.sha256(encoded).hexdigest()}

def test_exact_rule_identity_is_loaded_without_semantic_changes():
    raw,p=pin();assert json.loads(s.rule_bytes(raw,p))==json.loads(raw)

@pytest.mark.parametrize('field',['yaml_sha256','loaded_sha256','id','revision'])
def test_wrong_rule_or_hash_rejected_before_scan(field):
    raw,p=pin();p[field]='wrong'
    with pytest.raises(ValueError):s.rule_bytes(raw,p)

@pytest.mark.parametrize('fault',[None,'findings','errors','skip','path','rules','bytes','engine','time'])
def test_zero_findings_alone_never_proves_coverage(fault):
    _,p=pin()
    value={'results':[],'errors':[],'skipped_rules':[],'engine_requested':'OSS','paths':{'scanned':['api.py']},
      'time':{'rules':['synthetic.rule'],'targets':[{'path':'api.py','num_bytes':100,'match_times':[1.0],'run_time':1.0}]}}
    if fault=='findings':value['results']=[{}]
    elif fault=='errors':value['errors']=[{'type':'Timeout'}]
    elif fault=='skip':value['skipped_rules']=['synthetic.rule']
    elif fault=='path':value['paths']['scanned']=[]
    elif fault=='rules':value['time']['rules']=[]
    elif fault=='bytes':value['time']['targets'][0]['num_bytes']=99
    elif fault=='engine':value['engine_requested']='PRO'
    elif fault=='time':value['time']['targets'][0]['run_time']=0
    assert bool(s.accepted(value,p,100))==(fault is None)

