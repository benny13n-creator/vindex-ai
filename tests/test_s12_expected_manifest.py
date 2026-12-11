"""Independent frozen inputs/oracle; not generated from a model response."""
import copy
import hashlib
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).parent/'fixtures/beni_s12'


def manifest():
    return json.loads((ROOT/'expected.json').read_text(encoding='utf-8'))


def assert_expected_observation(observed):
    expected = manifest()['expected']
    assert set(observed) == set(expected), 'missing/extra observation'
    for name, value in expected.items():
        assert observed[name] == value, 'mismatch: '+name


@pytest.mark.parametrize('item', manifest()['inputs'], ids=lambda x:x['file'])
def test_frozen_input_bytes_and_hash(item):
    raw=(ROOT/item['file']).read_bytes()
    assert len(raw)==item['bytes']
    assert hashlib.sha256(raw).hexdigest()==item['sha256']
    assert raw.startswith(b'SYNTHETIC')


def test_same_public_name_is_not_same_content_or_version():
    docs=[d for d in manifest()['inputs'] if d['file'].startswith('minutes_')]
    assert len(docs)==2 and docs[0]['public_filename']==docs[1]['public_filename']
    assert docs[0]['sha256']!=docs[1]['sha256']


def test_oracle_accepts_only_complete_expected_observation():
    assert_expected_observation(copy.deepcopy(manifest()['expected']))


@pytest.mark.parametrize('name,value', [('amount_rsd','18000.00'),('source_version','minutes-v2'),('meeting_date','2030-11-18'),('billing_entries_before_human_decision',1)])
def test_oracle_rejects_independent_wrong_observation(name,value):
    observed=copy.deepcopy(manifest()['expected']);observed[name]=value
    with pytest.raises(AssertionError,match='mismatch: '+name):
        assert_expected_observation(observed)


def test_oracle_rejects_missing_evidence_observation():
    observed=copy.deepcopy(manifest()['expected']);observed.pop('missing_evidence')
    with pytest.raises(AssertionError,match='missing/extra'):
        assert_expected_observation(observed)



def test_frozen_input_bytes_survive_windows_git_checkout():
    import subprocess
    for item in manifest()['inputs']:
        path = 'tests/fixtures/beni_s12/' + item['file']
        raw = subprocess.check_output(['git', '-c', 'core.autocrlf=true', 'cat-file', '--filters', 'HEAD:'+path])
        assert hashlib.sha256(raw).hexdigest() == item['sha256'], item['file']
