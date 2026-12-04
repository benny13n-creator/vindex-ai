import pytest
from tests.beni_s01_case import reference_case, verify_reference, seed_tables


def test_reference_has_two_logical_mails_three_originals_and_page_two():
    case = reference_case()
    verify_reference(case)
    assert len(seed_tables()['predmet_hronologija']) == 1
    assert len(seed_tables()['predmet_dokumenti']) == 3


@pytest.mark.parametrize('mutation', ['wrong_matter', 'merge_names', 'wrong_page', 'cross_office'])
def test_reference_oracle_detects_corruption(mutation):
    case = reference_case()
    if mutation == 'wrong_matter': case['documents'][0]['predmet_id'] = 's01-A-TEST-02'
    elif mutation == 'merge_names': case['documents'].pop()
    elif mutation == 'wrong_page': case['proposal']['source_page'] = 1
    else: case['documents'][0]['user_id'] = 'uid-B'
    with pytest.raises(AssertionError): verify_reference(case)
