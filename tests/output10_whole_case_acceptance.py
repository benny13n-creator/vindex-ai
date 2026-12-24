"""Explicit #10 GATE 1, separate from passing component regressions.

Not auto-collected as a unit component. A failure is a release blocker, never
SKIP/XFAIL or an alternative passing contract. Synthetic Auth/Storage doubles.
"""
from tests.output10_harness import flow
from tests.test_output10_archive import case_files,P
from tests.test_output10_linked_originals import linked
from tests.test_output10_whole_inventory import whole,get_archive,verify
from tests.ns005_harness import zaglavlje


def test_whole_case_claim_is_required_before_service_acceptance(whole):
    client,db,monkeypatch=whole
    response=client.get(P,headers=zaglavlje('A'))
    assert response.status_code==200,response.text
    assert response.json().get('complete') is True,'GATE1_WHOLE_CASE_NOT_QUALIFIED'
    verify(get_archive(client))
