"""Offline repository transport/acknowledgment contract only; NOT a PostgreSQL run."""
import asyncio
import copy
import json
from pathlib import Path
from types import SimpleNamespace
import threading
import pytest
from shared.mailbox_repository import MailboxRepository,MailboxUnavailable,MailboxConflict,RPC_NAME

UID="11111111-1111-4111-8111-111111111111"
CID="22222222-2222-4222-8222-222222222222"
LEASE="33333333-3333-4333-8333-333333333333"
OTHER="44444444-4444-4444-8444-444444444444"
ENVELOPE="mbx1:k1:"+"a"*64
SCOPE="https://www.googleapis.com/auth/gmail.readonly"
STAMP="2026-12-03T10:00:00+00:00"
SELECTION={"kind":"label","id":"Label_Synthetic","allow_processing":False}
CURSOR={"history_id":"10","page_token":None}

def run(coro):return asyncio.run(coro)
def row(**changes):
    value={"id":CID,"user_id":UID,"provider":"gmail","account_id":"founder-mailbox@example.invalid","mailbox":"founder-mailbox@example.invalid",
      "granted_scopes":[SCOPE],"selection":copy.deepcopy(SELECTION),"credential_envelope":ENVELOPE,"token_expires_at":STAMP,
      "state":"ACTIVE","version":1,"cursor":copy.deepcopy(CURSOR),"lease_owner":None,"lease_until":None,"created_at":STAMP,"updated_at":STAMP}
    value.update(changes);return value
def record(**changes):
    value={k:v for k,v in row().items() if k in ("id","user_id","provider","account_id","mailbox","granted_scopes","selection","credential_envelope","token_expires_at","cursor")}
    value.update(changes);return value
def okay(value,**extras):return {"status":"ok","row":value,**extras}
class RPC:
    def __init__(self,responses):self.responses=list(responses);self.calls=[]
    def rpc(self,name,args):
        self.calls.append((name,copy.deepcopy(args)))
        owner=self
        class Query:
            def execute(self):
                value=owner.responses.pop(0)
                if isinstance(value,Exception):raise value
                return SimpleNamespace(data=copy.deepcopy(value))
        return Query()


def test_owner_list_is_complete_exact_and_never_an_unscoped_table_read():
    repo,supa=repository(okay({"items":[row()],"total_count":1}),okay({"items":[],"total_count":0}))
    assert run(repo.list_connections(UID))==[row()]
    assert run(repo.list_connections(OTHER))==[]
    assert supa.calls[0]==(RPC_NAME,{"p_action":"list_connections","p_data":{"user_id":UID}})


@pytest.mark.parametrize("payload",[
    {"items":[row()],"total_count":0},
    {"items":[row(),row()],"total_count":2},
    {"items":[row(user_id=OTHER)],"total_count":1},
    {"items":[],"total_count":101},
    {"items":[],"total_count":True},
])
def test_owner_list_unknown_incomplete_duplicate_or_wrong_scope_is_not_empty_success(payload):
    repo,_=repository(okay(payload))
    with pytest.raises(MailboxUnavailable):run(repo.list_connections(UID))

def repository(*responses):
    transport=RPC(responses);return MailboxRepository(transport),transport

def intake_link(**changes):
    value={'receipt_id':OTHER,'connection_id':CID,'user_id':UID,'matter_id':LEASE,'occurrence_id':'synthetic-occurrence',
        'content_sha256':'a'*64,'admission_sha256':'b'*64,'expires_at':STAMP,'created_at':STAMP,'selection_id':SELECTION['id']}
    value.update(changes);return value

def test_durable_intake_link_publication_is_lease_version_bound_and_before_enqueue():
    repo,supa=repository(okay(row(version=3,lease_owner=LEASE,lease_until=STAMP)))
    link={k:v for k,v in intake_link().items() if k not in ('connection_id','user_id','created_at','selection_id')}
    assert run(repo.register_intake_links(UID,CID,2,LEASE,[link]))['version']==3
    assert supa.calls[0][1]=={'p_action':'register_intake_links','p_data':{'user_id':UID,'connection_id':CID,'expected_version':2,'lease_owner':LEASE,'links':[link]}}

@pytest.mark.parametrize('alter',[{'user_id':OTHER},{'receipt_id':CID},{'content_sha256':'c'*64},{'selection_id':''},{'extra':'untrusted'}])
def test_receipt_ack_must_match_current_identity_and_exact_bytes(alter):
    repo,_=repository(okay(intake_link(**alter)))
    with pytest.raises(MailboxUnavailable):run(repo.authorize_receipt(UID,OTHER,'a'*64))

def test_worker_authorization_uses_same_real_rpc_and_never_plain_table_fallback():
    repo,supa=repository(okay(intake_link()))
    assert repo.authorize_intake_sync(UID,OTHER)==intake_link()
    assert supa.calls==[(RPC_NAME,{'p_action':'authorize_intake','p_data':{'user_id':UID,'job_id':OTHER}})]

def test_insert_and_read_require_exact_server_ack_and_preserve_cursor():
    repo,supa=repository(okay(row()),okay(row()))
    inserted=run(repo.link_connection(record()))
    read=run(repo.get_connection(UID,CID))
    assert inserted==read==row()
    assert supa.calls[0]==(RPC_NAME,{"p_action":"link_connection","p_data":{**record(),"expected_version":None}})
    assert supa.calls[1][1]["p_data"]=={"user_id":UID,"connection_id":CID}
    inserted["cursor"]["history_id"]="not-stored"
    assert read["cursor"]==CURSOR

def test_equivalent_timestamp_notation_is_accepted_without_changing_time():
    repo,_=repository(okay(row(token_expires_at="2026-12-03T10:00:00Z")))
    assert run(repo.link_connection(record()))["token_expires_at"].endswith("Z")

def test_reconsent_is_exact_version_cas_with_existing_scope_and_cursor():
    repo,supa=repository(okay(row(version=8)),{"status":"conflict","row":None})
    assert run(repo.link_connection(record(),7))["version"]==8
    with pytest.raises(MailboxConflict):run(repo.link_connection(record(),7))
    assert len(supa.calls)==2 and all(x[1]["p_data"]["expected_version"]==7 for x in supa.calls)

def oauth_row(**change):
    value={"state_hash":"a"*64,"user_id":UID,"session_hash":"b"*64,"provider":"gmail","verifier_envelope":ENVELOPE,
      "expected_account":"founder-mailbox@example.invalid","redirect_uri":"https://vindex.example/api/mailboxes/gmail/callback",
      "selection":copy.deepcopy(SELECTION),"expires_at":"2026-12-03T10:09:00+00:00","created_at":STAMP}
    value.update(change);return value

def test_oauth_begin_and_one_use_consume_bind_owner_session_provider_selection():
    state=oauth_row()
    repo,supa=repository(okay(state),okay(state),{"status":"conflict","row":None})
    begin=run(repo.begin_oauth(state["state_hash"],UID,state["session_hash"],"gmail",ENVELOPE,state["expected_account"],state["redirect_uri"],SELECTION,state["expires_at"]))
    consume=run(repo.consume_oauth(state["state_hash"],UID,state["session_hash"],"gmail"))
    assert begin==consume==state
    with pytest.raises(MailboxConflict):run(repo.consume_oauth(state["state_hash"],UID,state["session_hash"],"gmail"))
    assert supa.calls[1][1]["p_data"]=={"state_hash":"a"*64,"user_id":UID,"session_hash":"b"*64,"provider":"gmail"}

@pytest.mark.parametrize("field,value",[("user_id",OTHER),("state_hash","c"*64),("session_hash","d"*64),("provider","microsoft")])
def test_oauth_wrong_bound_ack_is_never_accepted(field,value):
    repo,_=repository(okay(oauth_row(**{field:value})))
    with pytest.raises(MailboxUnavailable):run(repo.consume_oauth("a"*64,UID,"b"*64,"gmail"))

def test_oauth_expiry_offset_may_normalize_but_cannot_change():
    source=oauth_row()
    repo,_=repository(okay(oauth_row(expires_at="2026-12-03T10:09:00Z")),okay(oauth_row(expires_at="2026-12-03T10:08:59Z")))
    args=(source["state_hash"],UID,source["session_hash"],"gmail",ENVELOPE,source["expected_account"],source["redirect_uri"],SELECTION,source["expires_at"])
    assert run(repo.begin_oauth(*args))["expires_at"].endswith("Z")
    with pytest.raises(MailboxUnavailable):run(repo.begin_oauth(*args))

def test_current_account_lookup_cannot_return_other_account_or_provider():
    repo,_=repository(okay(row()),okay(row(account_id="else@example.invalid")))
    assert run(repo.get_by_account(UID,"gmail","founder-mailbox@example.invalid"))["id"]==CID
    with pytest.raises(MailboxUnavailable):run(repo.get_by_account(UID,"gmail","founder-mailbox@example.invalid"))

def test_lease_claim_cas_and_release_are_acknowledged():
    leased=row(version=2,lease_owner=LEASE,lease_until=STAMP)
    repo,supa=repository(okay(leased),okay(row(version=3)))
    assert run(repo.claim(UID,CID,1,LEASE))==leased
    assert run(repo.release(UID,CID,2,LEASE))["lease_owner"] is None
    assert supa.calls[0][1]["p_data"]=={"user_id":UID,"connection_id":CID,"expected_version":1,"lease_owner":LEASE}

def test_refresh_credentials_needs_lease_cas_and_matching_ciphertext():
    refreshed=row(version=4,lease_owner=LEASE,lease_until=STAMP,credential_envelope="mbx1:k2:"+"b"*64)
    repo,_=repository(okay(refreshed),okay({**refreshed,"version":5,"credential_envelope":ENVELOPE}))
    assert run(repo.replace_credentials(UID,CID,3,LEASE,refreshed["credential_envelope"],STAMP))==refreshed
    with pytest.raises(MailboxUnavailable):run(repo.replace_credentials(UID,CID,4,LEASE,refreshed["credential_envelope"],STAMP))

def test_commit_page_sends_previous_cursor_and_receipts_in_same_rpc():
    receipts=[{"occurrence_id":"gmail:message-2","fingerprint":"e"*64}]
    after={"history_id":"20","page_token":None}
    committed=row(version=5,lease_owner=LEASE,lease_until=STAMP,cursor=after)
    repo,supa=repository(okay(committed,receipt_count=1))
    assert run(repo.commit_page(UID,CID,4,LEASE,CURSOR,after,receipts))==committed
    assert supa.calls==[(RPC_NAME,{"p_action":"commit_page","p_data":{"user_id":UID,"connection_id":CID,"expected_version":4,"lease_owner":LEASE,
      "expected_cursor":CURSOR,"next_cursor":after,"receipts":receipts}})]

@pytest.mark.parametrize("ack",[
    okay(row(version=5,lease_owner=LEASE,lease_until=STAMP,cursor={"history_id":"20"}),receipt_count=0),
    okay(row(version=4,lease_owner=LEASE,lease_until=STAMP,cursor={"history_id":"20"}),receipt_count=1),
    okay(row(version=5,lease_owner=OTHER,lease_until=STAMP,cursor={"history_id":"20"}),receipt_count=1),
    okay(row(version=5,lease_owner=LEASE,lease_until=STAMP,cursor={"history_id":"wrong"}),receipt_count=1),
    {"status":"conflict","row":None,"receipt_count":0}])
def test_commit_mismatch_or_lost_lease_never_acknowledges_cursor(ack):
    repo,_=repository(ack)
    with pytest.raises((MailboxUnavailable,MailboxConflict)):
        run(repo.commit_page(UID,CID,4,LEASE,CURSOR,{"history_id":"20"},[{"occurrence_id":"message-2","fingerprint":"e"*64}]))

def test_revoke_removes_credentials_and_lease_but_not_cursor():
    revoked=row(state="REVOKED",version=3,credential_envelope=None,token_expires_at=None)
    repo,_=repository(okay(revoked))
    assert run(repo.revoke(UID,CID,2))==revoked

@pytest.mark.parametrize("mutation",[
    {"user_id":OTHER},{"version":0},{"read_version":1},{"state":"UNKNOWN"},{"credential_envelope":"plaintext-secret"},
    {"granted_scopes":["https://www.googleapis.com/auth/gmail.modify"]},{"selection":{"kind":"label","id":"x","allow_processing":True}},
    {"lease_owner":LEASE},{"cursor":[]},{"cursor":None},{"token_expires_at":"2026-12-03"},{"provider":"OTHER"}])
def test_malformed_or_out_of_scope_read_ack_is_unknown(mutation):
    repo,supa=repository(okay(row(**mutation)))
    with pytest.raises(MailboxUnavailable):run(repo.get_connection(UID,CID))
    assert len(supa.calls)==1

@pytest.mark.parametrize("value",[None,[],{},{"status":"ok","row":None},{"status":"ok","row":row(),"extra":"unknown"},
    {"status":"not_found","row":row()},{"status":"success","row":row()}])
def test_unrecognized_transport_shape_is_not_success(value):
    repo,supa=repository(value)
    with pytest.raises(MailboxUnavailable):run(repo.get_connection(UID,CID))
    assert len(supa.calls)==1

@pytest.mark.parametrize("failure",[TimeoutError("PRIVATE-CONTENT"),RuntimeError("PRIVATE-TOKEN"),OSError("PRIVATE-ENDPOINT")])
def test_unknown_write_outcome_is_safe_no_retry_or_fallback(failure):
    repo,supa=repository(failure)
    with pytest.raises(MailboxUnavailable) as error:run(repo.link_connection(record()))
    assert len(supa.calls)==1
    assert "PRIVATE" not in str(error.value) and error.value.__cause__ is None

@pytest.mark.parametrize("mutation",[
    {"credential_envelope":"plaintext-secret"},{"provider":[]},{"granted_scopes":[{}]},
    {"granted_scopes":[SCOPE,"https://www.googleapis.com/auth/gmail.send"]},{"selection":{"kind":"folder","id":"x","allow_processing":False}},
    {"cursor":{"x":float("nan")}},{"id":"not-a-uuid"},{"user_id":None},{"token_expires_at":"not-time"}])
def test_invalid_link_input_never_calls_transport(mutation):
    repo,supa=repository()
    with pytest.raises(MailboxUnavailable):run(repo.link_connection(record(**mutation)))
    assert not supa.calls

@pytest.mark.parametrize("receipts",[
    [{"occurrence_id":"m","fingerprint":"e"*64},{"occurrence_id":"m","fingerprint":"e"*64}],
    [{"occurrence_id":"m","fingerprint":"wrong"}],
    [{"occurrence_id":"m","fingerprint":"e"*64,"body":"not-permitted"}]])
def test_invalid_receipt_input_never_reaches_db(receipts):
    repo,supa=repository()
    with pytest.raises(MailboxUnavailable):run(repo.commit_page(UID,CID,1,LEASE,None,{},receipts))
    assert not supa.calls

def test_concurrent_claim_acknowledgment_has_one_winner_not_native_db_proof():
    barrier=threading.Barrier(2);lock=threading.Lock();version=1
    class Transport:
        def rpc(self,name,args):
            class Query:
                def execute(self):
                    nonlocal version
                    barrier.wait(timeout=2)
                    with lock:
                        if args["p_data"]["expected_version"]!=version:return SimpleNamespace(data={"status":"conflict","row":None})
                        version+=1
                        return SimpleNamespace(data=okay(row(version=version,lease_owner=args["p_data"]["lease_owner"],lease_until=STAMP)))
            return Query()
    async def two():
        repo=MailboxRepository(Transport())
        return await asyncio.gather(repo.claim(UID,CID,1,LEASE),repo.claim(UID,CID,1,OTHER),return_exceptions=True)
    outcomes=run(two())
    assert sum(isinstance(x,dict) for x in outcomes)==1
    assert sum(isinstance(x,MailboxConflict) for x in outcomes)==1
    assert version==2

def test_schema_source_is_transactional_server_only_proposal_and_has_real_cas():
    sql=(Path(__file__).parents[1]/"migrations/154_beni_mailbox_connections.sql").read_text(encoding="utf-8")
    assert "PROPOSAL ONLY" in sql and "BEGIN;" in sql and sql.rstrip().endswith("COMMIT;")
    assert "CREATE OR REPLACE" not in sql and "CREATE TABLE IF NOT EXISTS" not in sql
    assert "DROP " not in sql and "ALTER TABLE public.integracije" not in sql
    for table in ("beni_mailbox_connections","beni_mailbox_oauth_states","beni_mailbox_receipts"):
        assert f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;" in sql
    assert "FROM PUBLIC, anon, authenticated, service_role;" in sql
    assert "GRANT EXECUTE ON FUNCTION public.beni_mailbox_repository(text,jsonb) TO service_role;" in sql
    assert "current_setting('role',true)" in sql and "request.jwt.claims" in sql
    assert "version=v_version" in sql and "FOR UPDATE" in sql
    assert "DELETE FROM public.beni_mailbox_oauth_states" in sql and "expires_at>v_now" in sql
    assert "MAILBOX_OCCURRENCE_CONFLICT" in sql and "MAILBOX_LEASE_EXPIRED" in sql
