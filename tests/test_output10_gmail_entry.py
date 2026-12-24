"""Live Gmail entrypoint must be explicit and credential-gated, never LAB fallback."""
from tests.output10_harness import flow,E
from tests.ns005_harness import zaglavlje
from tests.test_output10_eml import word,body,route

def test_live_entrypoint_missing_private_grant_is_unavailable_not_fake_success(flow):
    c,b,mp=flow
    a=word(c)
    saved=c.post(route(),headers=zaglavlje('A'),json=body(a))
    assert saved.status_code==200
    url=route()+'/'+saved.json()['id']+'/gmail-nacrt'
    response=c.post(url,headers=zaglavlje('A'),json={})
    assert response.status_code==503
    assert not any(row['action'].startswith('matter_gmail_') for row in b.tabele['audit_immutable'])
