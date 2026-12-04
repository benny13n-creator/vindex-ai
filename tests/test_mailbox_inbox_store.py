"""Validate acknowledgments from the owner-scoped RPC before consuming fetched mail."""
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest

from shared.mailbox_inbox_store import InboxStore, RPC_NAME
from shared.mailbox_repository import MailboxConflict, MailboxUnavailable


UID, CID, OWNER, GEN = (str(uuid4()) for _ in range(4))
STAMP = "2026-12-04T12:00:00+00:00"
CURSOR = {"history_id": "18", "page_token": None}
ROW = {"generation": GEN, "enabled_at": STAMP, "cursor": CURSOR, "last_checked_at": STAMP,
       "issue": None, "skipped_count": 0, "failure_count": 0, "next_attempt_at": STAMP,
       "lease_until": None}


class Rpc:
    def __init__(self, result):
        self.result, self.calls = result, []

    def rpc(self, name, args):
        assert name == RPC_NAME
        self.calls.append(args)
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=self.result))


@pytest.mark.asyncio
async def test_owner_and_lease_binding_not_editable_by_rpc_data():
    client = Rpc({"ok": True, "value": deepcopy(ROW)})
    store = InboxStore(client)
    await store.commit(UID, CID, OWNER, GEN, CURSOR, CURSOR, [])
    msg = client.calls[0]["p_data"]
    assert (msg["user_id"], msg["connection_id"], msg["lease_owner"], msg["generation"]) == (UID, CID, OWNER, GEN)
    client.result["value"]["generation"] = str(uuid4())
    with pytest.raises(MailboxUnavailable):
        await store.commit(UID, CID, OWNER, GEN, CURSOR, CURSOR, [])


@pytest.mark.asyncio
async def test_unknown_response_or_wrong_ack_cannot_advance_checkpoint():
    client = Rpc({"ok": True, "value": deepcopy(ROW)})
    store = InboxStore(client)
    with pytest.raises(MailboxUnavailable):
        await store.commit(UID, CID, OWNER, GEN, CURSOR, {"history_id":"19","page_token":None}, [])
    client.result = {"ok": False, "value": None}
    with pytest.raises(MailboxConflict):
        await store.commit(UID, CID, OWNER, GEN, CURSOR, CURSOR, [])
    client.result = {"ok": 1, "value": deepcopy(ROW)}
    with pytest.raises(MailboxUnavailable):
        await store.status(UID,CID)


@pytest.mark.asyncio
async def test_unknown_id_or_unencrypted_write_refused():
    client = Rpc({"ok": True, "value": ["0"*64]})
    store = InboxStore(client)
    with pytest.raises(MailboxUnavailable):
        await store.known(UID, CID, OWNER, GEN, ["1"*64])
    with pytest.raises(MailboxUnavailable):
        await store.commit(UID, CID, OWNER, GEN, CURSOR, CURSOR,
                           [{"message_id":"9"*64,"received_at":STAMP,"envelope":"plain"}])
    assert len(client.calls) == 1


@pytest.mark.asyncio
async def test_pending_epoch_is_distinct_from_active_state():
    client = Rpc({"ok": True, "value": None})
    store = InboxStore(client)
    assert await store.status(UID,CID) is None
    assert not await store.check_activation(UID,CID,GEN)
    with pytest.raises(MailboxUnavailable):
        await store.activate(UID,CID,1,"18",GEN)
    client.result = {"ok": True, "value": GEN}
    assert await store.begin_activation(UID,CID,1) == GEN
    client.result = {"ok": True, "value": True}
    assert await store.check_activation(UID,CID,GEN)
