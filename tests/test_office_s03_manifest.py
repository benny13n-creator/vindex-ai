import pytest
from scripts.beni_office_lab.s03_qualification import reconcile


def test_independent_oracle_detects_missing_duplicate_and_wrong_result():
    expected={'A/E1':{'document':'A/R1'},'B/E1':{'document':'B/R1'}}
    reconcile(expected,expected.copy())
    for bad in ({'A/E1':expected['A/E1']},{**expected,'duplicate':expected['A/E1']},{**expected,'B/E1':expected['A/E1']}):
        with pytest.raises(AssertionError):reconcile(expected,bad)
