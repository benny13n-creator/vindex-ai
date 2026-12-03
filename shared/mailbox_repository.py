"""Server-only PostgREST contract for the PROPOSED mailbox objects.

No startup DDL, plaintext tokens, retry, SQLite or memory persistence fallback.
An uncertain write can have committed: caller must reconcile by identity/version,
never replay a provider action because this client timed out.
"""
from __future__ import annotations
import asyncio
import copy
from datetime import datetime
import json
import re
from uuid import UUID

RPC_NAME = "beni_mailbox_repository"
TIMEOUT_SECONDS = 5.0
PROVIDERS = frozenset(("gmail", "microsoft"))
CONNECTION_FIELDS = frozenset(("id","user_id","provider","account_id","mailbox","granted_scopes","selection","credential_envelope","token_expires_at","state","version","cursor","lease_owner","lease_until","created_at","updated_at"))
OAUTH_FIELDS = frozenset(("state_hash","user_id","session_hash","provider","verifier_envelope","expected_account","redirect_uri","selection","expires_at","created_at"))
INTAKE_FIELDS = frozenset(('receipt_id','connection_id','user_id','matter_id','occurrence_id','content_sha256','admission_sha256','expires_at','created_at','selection_id'))
_LINK_FIELDS = frozenset(("id","user_id","provider","account_id","mailbox","granted_scopes","selection","credential_envelope","token_expires_at","cursor"))


class MailboxUnavailable(Exception):
    def __init__(self): super().__init__("Mailbox storage outcome is not confirmed.")


class MailboxConflict(Exception):
    def __init__(self): super().__init__("Mailbox storage version, lease or binding changed.")


def _uuid(value):
    if not isinstance(value, str): raise MailboxUnavailable()
    try:
        if str(UUID(value)) != value: raise ValueError()
    except ValueError: raise MailboxUnavailable() from None
    return value


def _text(value, maximum=512):
    if not isinstance(value,str) or not value or len(value)>maximum or any(ord(x)<32 for x in value): raise MailboxUnavailable()
    return value


def _hash(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9a-f]{64}",value): raise MailboxUnavailable()
    return value


def _envelope(value):
    if not isinstance(value,str) or not re.fullmatch(r"mbx1:[A-Za-z0-9_-]{1,32}:[A-Za-z0-9_-]{40,32768}",value): raise MailboxUnavailable()
    return value


def _timestamp(value):
    if not isinstance(value,str): raise MailboxUnavailable()
    try:
        parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None: raise ValueError()
    except ValueError: raise MailboxUnavailable() from None
    return value


def _same_timestamp(left,right):
    _timestamp(left);_timestamp(right)
    return datetime.fromisoformat(left.replace("Z","+00:00"))==datetime.fromisoformat(right.replace("Z","+00:00"))


def _object(value, nullable=False):
    if nullable and value is None:return None
    if type(value) is not dict:raise MailboxUnavailable()
    try:
        encoded=json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(",",":"))
        if len(encoded.encode("utf-8"))>16384:raise ValueError()
    except (TypeError,ValueError):raise MailboxUnavailable() from None
    return copy.deepcopy(value)


def _provider(value):
    if not isinstance(value,str) or value not in PROVIDERS:raise MailboxUnavailable()
    return value


def _version(value):
    if type(value) is not int or value<1:raise MailboxUnavailable()
    return value


def _selection(provider,value,pending=False):
    result=_object(value)
    if pending and provider=="gmail" and set(result)=={"kind","name","allow_processing"}:
        if result["kind"]!="label" or result["allow_processing"] is not False:raise MailboxUnavailable()
        _text(result["name"],256)
        return result
    if set(result)!={"kind","id","allow_processing"} or result["kind"]!=("label" if provider=="gmail" else "folder") or result["allow_processing"] is not False:raise MailboxUnavailable()
    _text(result["id"],512)
    return result


def _scopes(value,provider):
    if type(value) is not list or not 1<=len(value)<=16:raise MailboxUnavailable()
    for scope in value:_text(scope,512)
    if len(set(value))!=len(value):raise MailboxUnavailable()
    required="https://www.googleapis.com/auth/gmail.readonly" if provider=="gmail" else "Mail.Read"
    allowed={required,"openid","email","profile","offline_access"}
    if required not in value or not set(value)<=allowed:raise MailboxUnavailable()
    return list(value)


def _connection(row, *, uid, connection_id=None):
    if type(row) is not dict or set(row)!=CONNECTION_FIELDS:raise MailboxUnavailable()
    for key in ("id","user_id"):_uuid(row[key])
    if row["user_id"]!=uid or (connection_id is not None and row["id"]!=connection_id):raise MailboxUnavailable()
    _provider(row["provider"]);_text(row["account_id"]);_text(row["mailbox"]);_scopes(row["granted_scopes"],row["provider"]);_selection(row["provider"],row["selection"])
    if row["state"] not in ("ACTIVE","PAUSED","REAUTH_REQUIRED","REVOKED","ERROR"):raise MailboxUnavailable()
    _version(row["version"]);_object(row["cursor"])
    if row["state"]=="REVOKED":
        if row["credential_envelope"] is not None:raise MailboxUnavailable()
    else:_envelope(row["credential_envelope"])
    if row["token_expires_at"] is not None:_timestamp(row["token_expires_at"])
    if (row["lease_owner"] is None)!=(row["lease_until"] is None):raise MailboxUnavailable()
    if row["lease_owner"] is not None:_uuid(row["lease_owner"]);_timestamp(row["lease_until"])
    for key in ("created_at","updated_at"):_timestamp(row[key])
    return copy.deepcopy(row)


class MailboxRepository:
    def __init__(self,supa):self._supa=supa

    async def _call(self,action,data):
        try:
            async with asyncio.timeout(TIMEOUT_SECONDS):
                response=await asyncio.to_thread(lambda:self._supa.rpc(RPC_NAME,{"p_action":action,"p_data":copy.deepcopy(data)}).execute())
            result=response.data
        except Exception:raise MailboxUnavailable() from None
        expected={"status","row","receipt_count"} if action=="commit_page" else {"status","row"}
        if type(result) is not dict or set(result)!=expected or result["status"] not in ("ok","not_found","conflict"):raise MailboxUnavailable()
        if result["status"]!="ok":
            if result["row"] is not None:raise MailboxUnavailable()
            if action=="commit_page" and result["receipt_count"]!=0:raise MailboxUnavailable()
            if result["status"]=="conflict":raise MailboxConflict()
            return None
        if type(result["row"]) is not dict:raise MailboxUnavailable()
        return result

    async def begin_oauth(self,state_hash,user_id,session_hash,provider,verifier_envelope,expected_account,redirect_uri,selection,expires_at):
        data={"state_hash":_hash(state_hash),"user_id":_uuid(user_id),"session_hash":_hash(session_hash),"provider":_provider(provider),"verifier_envelope":_envelope(verifier_envelope),"expected_account":_text(expected_account),"redirect_uri":_text(redirect_uri,2048),"selection":_selection(provider,selection,pending=True),"expires_at":_timestamp(expires_at)}
        result=await self._call("begin_oauth",data)
        if result is None:raise MailboxUnavailable()
        row=result["row"]
        if set(row)!=OAUTH_FIELDS or any(row.get(k)!=v for k,v in data.items() if k!="expires_at") or not _same_timestamp(row.get("expires_at"),expires_at):raise MailboxUnavailable()
        _timestamp(row["created_at"])
        return copy.deepcopy(row)

    async def consume_oauth(self,state_hash,user_id,session_hash,provider):
        data={"state_hash":_hash(state_hash),"user_id":_uuid(user_id),"session_hash":_hash(session_hash),"provider":_provider(provider)}
        result=await self._call("consume_oauth",data)
        if result is None:raise MailboxConflict()
        row=result["row"]
        if set(row)!=OAUTH_FIELDS or any(row.get(k)!=v for k,v in data.items()):raise MailboxUnavailable()
        _envelope(row["verifier_envelope"]);_text(row["expected_account"]);_text(row["redirect_uri"],2048);_selection(provider,row["selection"],pending=True)
        _timestamp(row["expires_at"]);_timestamp(row["created_at"])
        return copy.deepcopy(row)

    async def get_connection(self,user_id,connection_id):
        uid=_uuid(user_id);cid=_uuid(connection_id)
        result=await self._call("get_connection",{"user_id":uid,"connection_id":cid})
        return _connection(result["row"],uid=uid,connection_id=cid) if result else None

    async def list_connections(self,user_id):
        uid=_uuid(user_id)
        result=await self._call("list_connections",{"user_id":uid})
        if result is None:raise MailboxUnavailable()
        row=result["row"]
        if set(row)!={"items","total_count"} or type(row["items"]) is not list or type(row["total_count"]) is not int:
            raise MailboxUnavailable()
        if not 0<=row["total_count"]<=100 or len(row["items"])!=row["total_count"]:raise MailboxUnavailable()
        items=[_connection(value,uid=uid) for value in row["items"]]
        if len({value["id"] for value in items})!=len(items):raise MailboxUnavailable()
        return items

    async def get_by_account(self,user_id,provider,account_id):
        uid=_uuid(user_id);provider=_provider(provider);account_id=_text(account_id)
        result=await self._call("get_by_account",{"user_id":uid,"provider":provider,"account_id":account_id})
        if not result:return None
        row=_connection(result["row"],uid=uid)
        if row["provider"]!=provider or row["account_id"]!=account_id:raise MailboxUnavailable()
        return row

    async def link_connection(self,record,expected_version=None):
        if type(record) is not dict or set(record)!=_LINK_FIELDS:raise MailboxUnavailable()
        data=copy.deepcopy(record)
        for k in ("id","user_id"):_uuid(data[k])
        _provider(data["provider"]);_text(data["account_id"]);_text(data["mailbox"]);_scopes(data["granted_scopes"],data["provider"]);_selection(data["provider"],data["selection"]);_envelope(data["credential_envelope"]);_timestamp(data["token_expires_at"]);_object(data["cursor"])
        if expected_version is not None:_version(expected_version)
        result=await self._call("link_connection",{**data,"expected_version":expected_version})
        if result is None:raise MailboxUnavailable()
        row=_connection(result["row"],uid=data["user_id"],connection_id=data["id"])
        if any(row[k]!=v for k,v in data.items() if k!="token_expires_at") or not _same_timestamp(row["token_expires_at"],data["token_expires_at"]) or row["state"]!="ACTIVE" or row["version"]!=(1 if expected_version is None else expected_version+1):raise MailboxUnavailable()
        return row

    async def claim(self,user_id,connection_id,version,lease_owner):
        data={"user_id":_uuid(user_id),"connection_id":_uuid(connection_id),"expected_version":_version(version),"lease_owner":_uuid(lease_owner)}
        result=await self._call("claim",data)
        if result is None:raise MailboxConflict()
        row=_connection(result["row"],uid=user_id,connection_id=connection_id)
        if row["version"]!=version+1 or row["lease_owner"]!=lease_owner or row["state"]!="ACTIVE":raise MailboxUnavailable()
        return row

    async def register_intake_links(self,user_id,connection_id,version,lease_owner,links):
        data=self._leased(user_id,connection_id,version,lease_owner)
        if type(links) is not list or not 1<=len(links)<=20:raise MailboxUnavailable()
        checked=[];seen=set()
        for link in links:
            if type(link) is not dict or set(link)!={'receipt_id','matter_id','occurrence_id','content_sha256','admission_sha256','expires_at'}:raise MailboxUnavailable()
            value=dict(link)
            _uuid(value['receipt_id']);_uuid(value['matter_id']);_text(value['occurrence_id']);_hash(value['content_sha256']);_hash(value['admission_sha256']);_timestamp(value['expires_at'])
            if value['receipt_id'] in seen:raise MailboxUnavailable()
            seen.add(value['receipt_id']);checked.append(value)
        return await self._updated('register_intake_links',{**data,'links':checked})

    @staticmethod
    def _intake_link(result,uid):
        if result is None:raise MailboxConflict()
        row=result['row']
        if set(row)!=INTAKE_FIELDS or row['user_id']!=uid:raise MailboxUnavailable()
        for k in ('receipt_id','connection_id','user_id','matter_id'):_uuid(row[k])
        for k in ('content_sha256','admission_sha256'):_hash(row[k])
        for k in ('expires_at','created_at'):_timestamp(row[k])
        _text(row['occurrence_id']);_text(row['selection_id'])
        return copy.deepcopy(row)

    async def authorize_receipt(self,user_id,receipt_id,content_sha256):
        uid=_uuid(user_id)
        result=await self._call('authorize_receipt',{'user_id':uid,'receipt_id':_uuid(receipt_id),'content_sha256':_hash(content_sha256)})
        row=self._intake_link(result,uid)
        if row['receipt_id']!=receipt_id or row['content_sha256']!=content_sha256:raise MailboxUnavailable()
        return row

    def authorize_intake_sync(self,user_id,job_id):
        # Synchronous existing worker extraction callbacks cannot await. This
        # path inherits the SDK HTTP timeout (installed default120s per phase),
        # not _call's five-second async wait. SQL lock_timeout is3s. No shared
        # client mutation, retries or unchecked table fallback.
        uid=_uuid(user_id);jid=_uuid(job_id)
        try:result=self._supa.rpc(RPC_NAME,{'p_action':'authorize_intake','p_data':{'user_id':uid,'job_id':jid}}).execute().data
        except Exception:raise MailboxUnavailable() from None
        if type(result) is not dict or set(result)!={'status','row'} or result['status'] not in ('ok','not_found','conflict'):raise MailboxUnavailable()
        if result['status']!='ok':raise MailboxConflict()
        return self._intake_link(result,uid)

    async def replace_credentials(self,user_id,connection_id,version,lease_owner,credential_envelope,token_expires_at):
        data=self._leased(user_id,connection_id,version,lease_owner)
        data.update(credential_envelope=_envelope(credential_envelope),token_expires_at=_timestamp(token_expires_at))
        row=await self._updated("replace_credentials",data)
        if row["credential_envelope"]!=credential_envelope or not _same_timestamp(row["token_expires_at"],token_expires_at):raise MailboxUnavailable()
        return row

    @staticmethod
    def _leased(user_id,connection_id,version,lease_owner):
        return {"user_id":_uuid(user_id),"connection_id":_uuid(connection_id),"expected_version":_version(version),"lease_owner":_uuid(lease_owner)}

    async def _updated(self,action,data):
        result=await self._call(action,data)
        if result is None:raise MailboxConflict()
        row=_connection(result["row"],uid=data["user_id"],connection_id=data["connection_id"])
        if row["version"]!=data["expected_version"]+1:raise MailboxUnavailable()
        return row

    async def commit_page(self,user_id,connection_id,version,lease_owner,expected_cursor,next_cursor,receipts):
        data=self._leased(user_id,connection_id,version,lease_owner)
        if type(receipts) is not list or len(receipts)>100:raise MailboxUnavailable()
        checked=[];seen=set()
        for receipt in receipts:
            if type(receipt) is not dict or set(receipt)!={"occurrence_id","fingerprint"}:raise MailboxUnavailable()
            occurrence=_text(receipt["occurrence_id"],512);_hash(receipt["fingerprint"])
            if occurrence in seen:raise MailboxUnavailable()
            seen.add(occurrence);checked.append(dict(receipt))
        data.update(expected_cursor=_object(expected_cursor,nullable=True),next_cursor=_object(next_cursor),receipts=checked)
        result=await self._call("commit_page",data)
        if result is None:raise MailboxConflict()
        row=_connection(result["row"],uid=user_id,connection_id=connection_id)
        if row["version"]!=version+1 or row["cursor"]!=next_cursor or row["lease_owner"]!=lease_owner or type(result["receipt_count"]) is not int or result["receipt_count"]!=len(checked):raise MailboxUnavailable()
        return row

    async def release(self,user_id,connection_id,version,lease_owner):
        row=await self._updated("release",self._leased(user_id,connection_id,version,lease_owner))
        if row["lease_owner"] is not None or row["lease_until"] is not None:raise MailboxUnavailable()
        return row

    async def revoke(self,user_id,connection_id,version):
        row=await self._updated("revoke",{"user_id":_uuid(user_id),"connection_id":_uuid(connection_id),"expected_version":_version(version)})
        if row["state"]!="REVOKED" or row["credential_envelope"] is not None or row["lease_owner"] is not None:raise MailboxUnavailable()
        return row
