"""The external inventory must detect compensating missing/duplicate outcomes."""
import copy
from tests.s08_corpus import build, reconcile
import pytest


def observed(manifest):
    return [{**{k:x[k] for k in ('event','office','matter','raw_sha256')}, 'state':x['expect'],
             'job_id':'synthetic-job-'+str(n)} for n,x in enumerate(manifest['events'])]


def test_frozen_originals_and_same_bytes_new_delivery(tmp_path):
    m=build(tmp_path); rows=observed(m)
    assert reconcile(m,rows)
    a,b=m['events'][:2]
    assert a['event']!=b['event'] and a['raw_sha256']==b['raw_sha256']
    assert m['accepted_jobs']==9 and m['completed']==0 and m['awaiting_review']==8


@pytest.mark.parametrize('damage',['missing','duplicate','compensating_duplicate','wrong_case','wrong_bytes','false_success'])
def test_inventory_detects_wrong_outcomes_with_same_total(tmp_path,damage):
    m=build(tmp_path);rows=observed(m)
    if damage=='missing':rows.pop()
    if damage=='duplicate':rows.append(copy.deepcopy(rows[0]))
    if damage=='compensating_duplicate':rows[-1]=copy.deepcopy(rows[0])
    if damage=='wrong_case':rows[0]['matter']='TEST-02'
    if damage=='wrong_bytes':rows[0]['raw_sha256']='0'*64
    if damage=='false_success':rows[-2]['state']='completed'
    with pytest.raises(AssertionError):reconcile(m,rows)
