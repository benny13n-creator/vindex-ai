import copy
from tests.s09_archive_expectations import freeze_archive,expected_archive_keys

def test_frozen_batch_order_is_explicit_and_does_not_mutate_source():
    def row(i,case,sha):return {'input_id':i,'owner_B':'A','matter_B':case,'matter_A':'TEST-01','expect':'review','sha256':sha}
    source={'events':[row('1','TEST-01','x'),row('2','TEST-02','same'),row('3','TEST-01','same')]}
    before=copy.deepcopy(source);frozen=freeze_archive(source,True)
    assert source==before
    assert frozen['confirmation_order']==[['A','TEST-01'],['A','TEST-02']]
    assert frozen['events'][1]['archive_link_expected']=='review_duplicate'
    assert frozen['events'][2]['archive_link_expected']=='linked'
    expected=expected_archive_keys(frozen,True)
    assert expected=={('A','TEST-01','x'),('A','TEST-01','same')}
    assert expected!={('A','TEST-01','x'),('A','TEST-02','same')}
    assert expected!=set(list(expected)[:1])
