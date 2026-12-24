"""Coverage verdicts reject missing rules, truncated files and false clean JSON."""
import copy,hashlib,json
import pytest
from scripts.output10_lab import targeted_semgrep as s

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

