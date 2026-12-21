from unittest.mock import MagicMock
from types import SimpleNamespace

def test_matter_search_uses_owner_bound_normalized_rpc_and_disambiguates_court():
    from routers.search import _search_predmeti
    s=MagicMock();s.rpc.return_value.execute.return_value=SimpleNamespace(data=[{'id':'a','naziv':'Јовић','opis':'','broj_predmeta':'П 123/26','sud_naziv':'SUD A'}])
    result=_search_predmeti(s,'actor','P-123-26',5)
    assert result[0]['id']=='a'
    assert s.rpc.call_args.args==('search_matter_text',{'p_actor':'actor','p_query':'P-123-26','p_limit':5})
    assert 'SUD A' in result[0]['preview']
    s.table.assert_not_called()


def test_only_missing_rpc_can_use_legacy_owner_read():
    import pytest
    from routers.search import _search_predmeti
    s=MagicMock();failure=Exception('LOCAL_SCHEMA_MISSING');failure.code='PGRST202';s.rpc.side_effect=failure
    s.table.return_value.select.return_value.eq.return_value.or_.return_value.limit.return_value.execute.return_value=SimpleNamespace(data=[])
    result=_search_predmeti(s,'actor','something',5)
    assert result==[] and result.normalized is False
    assert s.table.return_value.select.return_value.eq.call_args.args==('user_id','actor')
    s.table.reset_mock();failure.code='08006'
    with pytest.raises(Exception):_search_predmeti(s,'actor','something',5)
    s.table.assert_not_called()
