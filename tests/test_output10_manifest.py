"""Independent frozen inputs, before any #10 application output."""
from pathlib import Path
import copy,hashlib,json
from decimal import Decimal
import pytest
ROOT=Path(__file__).parent/'fixtures/output10'
EXPECTED=json.loads((ROOT/'expected.json').read_text(encoding='utf-8'))
def verify(data):
    assert len(set(data[k] for k in ('matter_a','matter_b','matter_y')))==3
    assert data['office_x']!=data['office_y']
    assert data['draft_a']!=data['draft_b']
    b=data['billing']
    assert b['base_rsd']=='2000.75' and b['vat_rsd']=='400.15' and b['total_rsd']=='2400.90'
    assert b['currency']=='RSD' and b['expected_status']=='izdata' and b['paid'] is False
    assert data['selected_revision']==2 and 'Advokatska napomena ostaje.' in data['text_revision_2']
    assert len(data['originals'])==2 and len({x['sha256'] for x in data['originals']})==2
def test_frozen_oracle_and_source_bytes():
    verify(EXPECTED)
    for x in EXPECTED['originals']:assert hashlib.sha256((ROOT/x['file']).read_bytes()).hexdigest()==x['sha256']
    assert hashlib.sha256((ROOT/'office-x.png').read_bytes()).hexdigest()==EXPECTED['logo_sha256']
def test_two_real_pdfs_same_text_different_bytes():
    import fitz
    contents=[]
    for x in EXPECTED['originals']:
        with fitz.open(ROOT/x['file']) as doc:
            assert len(doc)==1
            contents.append(doc[0].get_text())
    assert contents[0]==contents[1] and contents[0].strip()
def test_git_checkout_filters_preserve_originals_on_windows():
    import subprocess
    import os
    # Local, read-only object inspection must not inherit test mutations of
    # Git config counters or credential settings; trust only this owned tree.
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_CONFIG_')}
    env.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull)
    for row in EXPECTED['originals']:
        p='tests/fixtures/output10/'+row['file']
        raw=subprocess.check_output(['git','-c','safe.directory='+str(ROOT.parents[2]),'-c','core.autocrlf=true','cat-file','--filters','--path='+p,'HEAD:'+p],env=env)
        assert hashlib.sha256(raw).hexdigest()==row['sha256']
@pytest.mark.parametrize('corruption',['amount','scope','duplicate','paid','revision'])
def test_oracle_rejects_corrupted_copy(corruption):
    d=copy.deepcopy(EXPECTED)
    if corruption=='amount':d['billing']['total_rsd']='2400.91'
    elif corruption=='scope':d['matter_b']=d['matter_a']
    elif corruption=='duplicate':d['originals'][1]=d['originals'][0]
    elif corruption=='paid':d['billing']['paid']=True
    else:d['selected_revision']=3
    with pytest.raises(AssertionError):verify(d)
