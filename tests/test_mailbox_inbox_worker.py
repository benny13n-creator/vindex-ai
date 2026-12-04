"""New Inbox lifecycle, durable cutover/dedup and Gmail-only authorization tests."""
import copy
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from shared import mailbox_inbox_worker as worker
from shared.mailbox_security import GMAIL_SCOPE, MailboxSecurityError, TokenCipher, TokenContext

UID, CID, GEN = [str(uuid4()) for _ in range(3)]
EMAIL = 'founder@example.invalid'


def now():
    return datetime.now(timezone.utc)


class Store:
    def __init__(self):
        self.row = None
        self.entries = {}
        self.ack_lost = False
        self.claimed = None
        self.skipped = set()
        self.errors = []
        self.ref = []

    async def status(self, u, c):
        assert (u,c)==(UID,CID)
        return copy.deepcopy(self.row)

    async def begin_activation(self, u, c, version):
        self.epoch = str(uuid4())
        return self.epoch

    async def check_activation(self, u, c, epoch):
        return self.epoch == epoch

    async def cancel_activation(self, u, c, epoch):
        if self.epoch == epoch:
            self.epoch = None

    async def activate(self, u, c, version, h, epoch):
        assert self.epoch == epoch and version == 4
        self.row = {"generation":GEN,"cursor":{"history_id":h,"page_token":None},"enabled_at":(now()-timedelta(minutes=1)).isoformat()}
        return copy.deepcopy(self.row)

    async def claim(self,u,c,owner):
        if self.row is None or self.claimed:
            return None
        self.claimed = owner
        return copy.deepcopy(self.row)

    async def check(self,u,c,owner,generation):
        return self.row if generation == GEN and owner == self.claimed else None

    async def known(self,u,c,owner,g,ids):
        assert await self.check(u,c,owner,g)
        return (set(self.entries) | self.skipped).intersection(ids)

    async def commit(self,u,c,owner,g,expected,next_cursor,items,skipped=0,skipped_ids=()):
        assert await self.check(u,c,owner,g)
        assert self.row["cursor"] == expected
        self.entries.update({row["message_id"]:row for row in items})
        self.skipped.update(skipped_ids)
        self.row["cursor"] = next_cursor
        self.claimed = None
        if self.ack_lost:
            self.ack_lost = False
            raise RuntimeError("lost response")

    async def fail(self,u,c,owner,g,reason):
        self.errors.append(reason)
        self.claimed = None

    async def refresh_intent(self,*args): self.ref.append("intent")
    async def refresh_done(self,*args): self.ref.append("done")


class Provider:
    def __init__(self, token, guard, transport):
        assert token == "synthetic"
        self.guard = guard
        self.transport = transport

    async def baseline(self,email):
        assert email == EMAIL
        await self.guard()
        self.transport.append("baseline")
        return "100"

    async def history(self, cursor):
        await self.guard()
        self.transport.append(("history",cursor["history_id"]))
        if cursor["history_id"]=="100":
            return [f"msg{i}" for i in range(11)], {"history_id":"211","page_token":None}
        return [], cursor

    async def preview(self,mid,cutoff):
        await self.guard()
        self.transport.append(("preview",mid,cutoff))
        if mid=="msg4":
            return None
        return now().isoformat(), {"subject":"Test","text":"Private text","availability":"full"}


@pytest.fixture
def ready(monkeypatch):
    monkeypatch.setenv("VINDEX_MAILBOX_ENABLED","1")
    monkeypatch.setenv("VINDEX_MAILBOX_GMAIL_ENABLED","1")
    monkeypatch.setenv("VINDEX_MAILBOX_CONNECT_ONLY_USER_ID",UID)
    monkeypatch.setenv("VINDEX_MAILBOX_INBOX_CONNECTION_ID",CID)
    monkeypatch.setenv("VINDEX_MAILBOX_POLL_ENABLED","0")
    cipher = TokenCipher({"k":b"x"*32},"k")
    cred = cipher.encrypt(json.dumps({"access_token":"synthetic","refresh_token":"offline"}), TokenContext(UID,CID,"gmail","credentials"))
    row = {"id":CID,"user_id":UID,"provider":"gmail","account_id":EMAIL,"mailbox":EMAIL,"state":"ACTIVE","granted_scopes":["openid","email",GMAIL_SCOPE],
           "selection":{"allow_processing":False},"credential_envelope":cred,"token_expires_at":(now()+timedelta(hours=1)).isoformat(),"version":4}
    repo = SimpleNamespace(get_connection=AsyncMock(side_effect=lambda u,c: row.copy()))
    auth = AsyncMock(return_value={"email":EMAIL,"user_id":UID})
    monkeypatch.setattr(worker, "worker_actor", auth)
    monkeypatch.setattr(worker, "InboxReader", Provider)
    store=Store()
    rw=worker.InboxWorker(object(), SimpleNamespace(repository=repo,cipher=cipher,configs={"gmail":1}), store=store, transport=[])
    return rw, store, row


@pytest.mark.asyncio
async def test_activation_bound_to_current_owner_and_idempotent_baseline(ready):
    rw, store, row=ready
    assert not await rw.tick(UID,CID)
    assert rw.transport == []
    with pytest.raises(MailboxSecurityError):
        await rw.activate(UID,CID, "other@example.invalid")
    with pytest.raises(MailboxSecurityError):
        await rw.activate(UID,CID, EMAIL, recheck=AsyncMock(return_value=False))
    assert await rw.activate(UID,CID,EMAIL) == await rw.activate(UID,CID,EMAIL)
    assert rw.transport == ["baseline"]
    assert store.entries == {}


@pytest.mark.asyncio
async def test_large_record_split_dedup_on_restart_and_envelope_bound_to_owner_generation_message(ready):
    rw, store, _=ready
    await rw.activate(UID,CID,EMAIL)
    assert await rw.tick(UID,CID) is True
    assert store.row["cursor"]["history_id"] == "100"
    other=worker.InboxWorker(rw.supa,rw.core,store=store,transport=rw.transport)
    assert not await other.tick(UID,CID)
    assert store.row["cursor"]["history_id"] == "211" and len(store.entries)==10 and len(store.skipped)==1
    reads = [call[1] for call in rw.transport if isinstance(call,tuple) and call[0]=="preview"]
    assert len(reads)==len(set(reads))==11
    row=next(iter(store.entries.values()))
    assert "Private" not in str(row)
    assert other.open_preview(UID,CID,GEN,row["message_id"],row["envelope"])["text"]=="Private text"
    for g,k in ((str(uuid4()),row["message_id"]),(GEN,"a"*64)):
        with pytest.raises(MailboxSecurityError): other.open_preview(UID,CID,g,k,row["envelope"])
    with pytest.raises(MailboxSecurityError): other.open_preview(str(uuid4()),CID,GEN,row["message_id"],row["envelope"])


@pytest.mark.asyncio
async def test_lost_partial_ack_does_not_duplicate_or_advance_past_missing(ready):
    rw, store, _=ready
    await rw.activate(UID,CID,EMAIL)
    store.ack_lost=True
    await rw.tick(UID,CID)
    await rw.tick(UID,CID)
    reads=[c[1] for c in rw.transport if isinstance(c,tuple) and c[0]=="preview"]
    assert len(reads)==len(set(reads))==11
    assert len(store.entries)==10 and store.row["cursor"]["history_id"]=="211"


@pytest.mark.asyncio
async def test_revoked_or_wrong_grant_and_global_poll_deny_all_provider_io(ready,monkeypatch):
    rw, store, row=ready
    await rw.activate(UID,CID,EMAIL); rw.transport.clear()
    for val in ("PAUSED", "REVOKED"):
        row["state"]=val
        assert not await rw.tick(UID,CID)
    row["state"]="ACTIVE"; row["granted_scopes"].append("https://mail.google.com/")
    assert not await rw.tick(UID,CID)
    row["granted_scopes"].pop()
    monkeypatch.setenv("VINDEX_MAILBOX_POLL_ENABLED","1")
    assert worker.configured_target() is None and not await rw.tick(UID,CID)
    assert rw.transport == [] and store.entries == {}


@pytest.mark.asyncio
async def test_history_gap_stops_without_rebaseline(ready,monkeypatch):
    rw, store, _=ready
    await rw.activate(UID,CID,EMAIL)
    monkeypatch.setattr(Provider,"history",AsyncMock(side_effect=MailboxSecurityError("MAILBOX_INBOX_HISTORY_EXPIRED")))
    assert not await rw.tick(UID,CID)
    assert store.errors==["history_expired"] and rw.transport == ["baseline"] and store.row["cursor"]["history_id"]=="100"


@pytest.mark.asyncio
async def test_uncertain_refresh_only_after_durable_intent_before_any_message(ready):
    rw, store, row=ready
    await rw.activate(UID,CID,EMAIL)
    row["token_expires_at"]=(now()-timedelta(minutes=1)).isoformat()
    async def refresh(actor,cid):
        raise MailboxSecurityError("MAILBOX_CONSENT_REQUIRED")
    rw.core.service=lambda auth: SimpleNamespace(refresh=refresh)
    assert not await rw.tick(UID,CID)
    assert store.ref==["intent"] and store.errors==["reauth_required"] and rw.transport == ["baseline"]


@pytest.mark.asyncio
async def test_acknowledged_refresh_then_normal_check(ready):
    rw, store, row=ready
    await rw.activate(UID,CID,EMAIL)
    row["token_expires_at"]=(now()-timedelta(minutes=1)).isoformat()
    def service(auth):
        async def refresh(actor,cid):
            assert await auth(actor) and actor.user_id==UID and cid==CID and store.ref==["intent"]
            row["token_expires_at"]=(now()+timedelta(hours=1)).isoformat()
        return SimpleNamespace(refresh=refresh)
    rw.core.service=service
    assert await rw.tick(UID,CID) and store.ref==["intent","done"]


@pytest.mark.asyncio
async def test_restart_uses_seven_day_lookback_limit_even_if_cursor_and_activation_are_older(ready):
    rw, store, _=ready
    await rw.activate(UID,CID,EMAIL)
    store.row["enabled_at"]=(now()-timedelta(days=20)).isoformat()
    before=now()-timedelta(days=7)
    await rw.tick(UID,CID)
    assert all(call[2]>=before for call in rw.transport if isinstance(call,tuple) and call[0]=="preview")


@pytest.mark.asyncio
@pytest.mark.parametrize("stop_at", ["before_baseline", "during_refresh"])
async def test_pause_while_starting_cannot_be_undone_by_old_activation_epoch(ready,monkeypatch,stop_at):
    rw,store,row=ready
    if stop_at=="during_refresh":
        row["token_expires_at"]=(now()-timedelta(minutes=1)).isoformat()
        def service(auth):
            async def refresh(actor,cid):
                assert await auth(actor)
                store.epoch=None  # later user stop removed this activation intent under DB lock
                row["version"]+=3
                row["token_expires_at"]=(now()+timedelta(hours=1)).isoformat()
            return SimpleNamespace(refresh=refresh)
        rw.core.service=service
    else:
        async def baseline(this,email):
            await this.guard()
            store.epoch=None
            return "500"
        monkeypatch.setattr(Provider,"baseline",baseline)
    with pytest.raises(MailboxSecurityError,match="ACCESS_UNCONFIRMED"):
        await rw.activate(UID,CID,EMAIL)
    assert store.row is None and store.entries=={}


@pytest.mark.asyncio
async def test_start_uses_first_version_even_if_stop_occurs_during_initial_status(ready):
    rw,store,row=ready
    versions=[]
    async def status(u,c):
        row["version"]+=1
        return None
    async def begin(u,c,v):
        versions.append(v)
        if v!=row["version"]:
            raise MailboxSecurityError("MAILBOX_ACCESS_UNCONFIRMED")
    store.status=status
    store.begin_activation=begin
    with pytest.raises(MailboxSecurityError):
        await rw.activate(UID,CID,EMAIL)
    assert versions==[4] and rw.transport==[]
