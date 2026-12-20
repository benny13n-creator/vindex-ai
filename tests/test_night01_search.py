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
