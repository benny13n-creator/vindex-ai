"""Mailbox-only acceptance in the EXISTING owned Auth/PG/PostgREST lab.

User login, SDK verification, permission lookup, PG/REST/Storage and intake
worker are real. OAuth and fixed synthetic MIME transport, plus the declared
loopback model/vector responses, are doubles; no real mailbox/cloud consent.
"""
import asyncio
import concurrent.futures
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import uuid
import xml.etree.ElementTree as ET
from supabase import create_client
from shared.mailbox_repository import MailboxRepository, MailboxConflict, MailboxUnavailable
from scripts.r13_ci_lab import acceptance as base
from scripts.s17_beni_lab.acceptance import service_request, pg, ok, projection

CONTROL, APP = base.CONTROL, base.APP
PROOF = {}

def run(coro): return asyncio.run(coro)
def repo(): return MailboxRepository(create_client(base.GATEWAY,base.ADMIN))
def provider_calls():
    return len([r for r in base.boundary() if r["kind"]=="MAILBOX_OAUTH_HTTP_MOCK"])

class ReceiptPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.receipts = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "meta" and attributes.get("name") == "vindex-mailbox-receipt":
            self.receipts.append(attributes.get("content"))


# Failure diagnostics remain LAB-only and omit exception messages, SQL text,
# arbitrary locals, identifiers, credentials, bodies and cursor contents.
_SQLSTATES=frozenset(("08001","08003","08006","21000","22007","22023","22P02",
    "23502","23503","23505","23514","25006","40001","40P01","42501","42601",
    "42703","42P01","42883","55P03","57014","57P01","57P03","P0001","P0002","P0003","PT409"))


def _exception_diagnostic(error, tb=None):
    root=Path.cwd().resolve();chain=[];seen=set()
    while error is not None and id(error) not in seen and len(chain)<6:
        seen.add(id(error));name=type(error).__name__
        item={"exception":name if re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,79}",name) else "Exception",
              "sqlstates":[],"frames":[]}
        for attribute in ("sqlstate","pgcode","code"):
            code=getattr(error,attribute,None)
            if isinstance(code,str) and code in _SQLSTATES and code not in item["sqlstates"]:
                item["sqlstates"].append(code)
        current=tb if tb is not None else error.__traceback__
        while current is not None:
            frame=current.tb_frame
            try:relative=Path(frame.f_code.co_filename).resolve().relative_to(root).as_posix()
            except ValueError:relative=None
            if relative and relative.startswith(("scripts/","shared/","routers/","tests/")):
                item["frames"].append([relative,current.tb_lineno,frame.f_code.co_name[:80]])
            current=current.tb_next
        item["frames"]=item["frames"][-12:]
        chain.append(item);error=error.__context__;tb=None
    return chain


def _connection_diagnostic(test):
    cid=getattr(test,"cid",None);actor=getattr(test,"a",None)
    if not cid or not actor:return {"available":False,"reason":"NO_CURRENT_LAB_CONNECTION"}
    with pg() as connection:
        connection.execute("SET LOCAL transaction_read_only=on")
        connection.execute("SET LOCAL statement_timeout='2s'")
        row=connection.execute("SELECT version,state,lease_owner IS NOT NULL,"
            "GREATEST(0,EXTRACT(EPOCH FROM lease_until-clock_timestamp()))::float8,"
            "(SELECT count(*) FROM public.beni_mailbox_receipts WHERE connection_id=c.id),"
            "(SELECT count(*) FROM public.beni_mailbox_intake_links WHERE connection_id=c.id) "
            "FROM public.beni_mailbox_connections c WHERE id=%s AND user_id=%s",
            (cid,actor["id"])).fetchone()
    if row is None:return {"available":False,"reason":"CURRENT_LAB_CONNECTION_ABSENT"}
    return {"available":True,"version":row[0],"state":row[1],"lease_present":row[2],
            "lease_remaining_seconds":row[3],"receipt_count":row[4],"link_count":row[5]}


class DiagnosticResult(base.Result):
    def __init__(self):super().__init__();self.diagnostics=[]
    def _capture(self,test,err):
        value={"node":test._testMethodName}
        try:
            value["exception_chain"]=_exception_diagnostic(err[1],err[2])
            try:value["connection"]=_connection_diagnostic(test)
            except Exception as error:
                value["connection"]={"available":False,"snapshot_error":_exception_diagnostic(error)}
        except Exception:
            value={"node":test._testMethodName,"diagnostic":"UNAVAILABLE_ORIGINAL_RESULT_RETAINED"}
        self.diagnostics.append(value)
    def addError(self,test,err):
        super().addError(test,err);self._capture(test,err)
    def addFailure(self,test,err):
        super().addFailure(test,err);self._capture(test,err)


class Acceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert os.environ.get("R13_CI_LAB")=="1" and os.environ.get("R13_MAILBOX_QUALIFICATION")=="1"
        admitted = os.environ["VINDEX_MAILBOX_CONNECT_ONLY_USER_ID"]
        # The historical fixture is byte-pinned. Add A's explicit ID to its
        # real GoTrue admin creation request; all HTTP responses, logins and
        # application authorization checks still come from the native services.
        actual_request = base.req
        def create_fixture(method, url, **kwargs):
            attributes = kwargs.get("json", {})
            if (method == "POST" and url == base.GATEWAY + "/auth/v1/admin/users"
                    and kwargs.get("admin") and attributes.get("email") == "synthetic-a@example.invalid"):
                kwargs["json"] = dict(attributes, id=admitted)
            return actual_request(method, url, **kwargs)
        with patch.object(base, "req", create_fixture):
            base.Acceptance.setUpClass()
        cls.a,cls.b=base.Acceptance.a,base.Acceptance.b
        assert cls.a["id"] == admitted and cls.b["id"] != admitted
        cls.ta,cls.tb=base.login(cls.a)["access_token"],base.login(cls.b)["access_token"]
    def request(self,method,path,*,token=None,**kw):
        return base.req(method,APP+"/api/mailboxes"+path,token=token or self.ta,**kw)

    def form_receipt(self, begin):
        authorization = urlsplit(begin["authorization_url"])
        assert (authorization.scheme, authorization.netloc, authorization.path) == (
            "https", "accounts.google.com", "/o/oauth2/v2/auth")
        params = parse_qs(authorization.query, strict_parsing=True)
        assert params["response_mode"] == ["form_post"] and params["response_type"] == ["code"]
        assert params["code_challenge_method"] == ["S256"]
        assert params["include_granted_scopes"] == ["false"]
        assert sorted(params["scope"][0].split()) == sorted(
            ["openid", "email", "https://www.googleapis.com/auth/gmail.readonly"])
        assert params["redirect_uri"] == [os.environ["VINDEX_MAILBOX_GMAIL_REDIRECT_URI"]]
        state, challenge = params["state"][0], params["code_challenge"][0]
        assert re.fullmatch(r"[A-Za-z0-9_-]{43}", state) and re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge)
        # The provider double will only exchange this code for the matching PKCE verifier.
        code = "synthetic-authorization-code-" + challenge
        callback = urlsplit(params["redirect_uri"][0])
        before = provider_calls()
        form = {"code": code, "state": state, "scope": "openid https://www.googleapis.com/auth/userinfo.email "
                "https://www.googleapis.com/auth/gmail.readonly", "iss": "https://accounts.google.com"}
        response = ok(base.req("POST", APP + callback.path, data=form,
                               headers={"Origin": "https://accounts.google.com"}), codes=(200,))
        assert provider_calls() == before
        assert response.headers["content-type"].split(";")[0] == "text/html"
        assert "no-store" in response.headers["cache-control"] and response.headers["referrer-policy"] == "no-referrer"
        assert "location" not in response.headers and "set-cookie" not in response.headers
        assert state not in response.text and code not in response.text
        page = ReceiptPage()
        page.feed(response.text)
        page.close()
        assert len(page.receipts) == 1 and re.fullmatch(r"[A-Za-z0-9:_-]+", page.receipts[0])
        return page.receipts[0]

    def complete(self, receipt, *, token=None):
        callback = urlsplit(os.environ["VINDEX_MAILBOX_GMAIL_REDIRECT_URI"])
        headers = {"Origin": callback.scheme + "://" + callback.netloc, "Sec-Fetch-Site": "same-origin"}
        return self.request("POST", "/gmail/complete", token=token, json={"receipt": receipt}, headers=headers)

    def test_01_real_login_and_account_link_api_store_readback(self):
        response=ok(self.request("POST","/gmail/connect",json={"mailbox":"synthetic-a@example.invalid",
            "selection":{"kind":"label","name":"Vindex-Test","allow_processing":False}}))
        receipt = self.form_receipt(response.json())
        result = ok(self.complete(receipt)).json()
        cid=result["connection_id"]; type(self).cid=cid
        stored=run(repo().get_connection(self.a["id"],cid))
        assert stored["cursor"]=={"history_id":"100","page_token":None}
        assert stored["state"]=="ACTIVE" and stored["version"]==1 and stored["credential_envelope"].startswith("mbx1:")
        assert set(stored["granted_scopes"]) == {"openid", "email", "https://www.googleapis.com/auth/gmail.readonly"}
        public=ok(self.request("GET","/connections/"+cid)).json()
        listing=ok(self.request("GET","/connections")).json()
        assert [r["connection_id"] for r in listing["connections"]]==[cid]
        assert listing["providers"]==[{"provider":"gmail","configured":True,"readonly":True,"content_processing_allowed":False},
                                      {"provider":"microsoft","configured":False,"readonly":True,"content_processing_allowed":False}]
        assert public["content_processing_allowed"] is False and public["source_freshness"]=="UNKNOWN"
        assert not {"access_token","refresh_token","credential_envelope","session_hash"} & set(public)
        operations = [r["operation"] for r in base.boundary() if r["kind"] == "MAILBOX_OAUTH_HTTP_MOCK"]
        assert operations == ["token", "userinfo", "profile", "labels"]
        PROOF["link"]={"actual_login":True,"fresh_sdk_auth":True,"repository":"REAL_POSTGREST",
                       "provider":"GOOGLE_HTTPX_MOCK_ONLY","operations":operations,"mail_read":False,
                       "response_mode":"form_post","sealed_receipt":True,"authenticated_complete":True}

    def test_02_cross_user_and_replayed_callback_denied(self):
        before=provider_calls()
        response=self.request("GET","/connections/"+self.cid,token=self.tb)
        assert response.status_code==403 and "synthetic-a@example.invalid" not in response.text
        assert self.request("GET","/connections",token=self.tb).status_code==403
        denied=self.request("POST","/gmail/connect",token=self.tb,json={"mailbox":"synthetic-a@example.invalid",
            "selection":{"kind":"label","name":"Vindex-Test","allow_processing":False}})
        assert denied.status_code==403 and provider_calls()==before
        assert run(repo().get_connection(self.b["id"],self.cid)) is None
        assert run(repo().list_connections(self.b["id"]))==[]
        initial=ok(self.request("POST","/gmail/connect",json={"mailbox":"synthetic-a@example.invalid",
            "selection":{"kind":"label","id":"SyntheticLabel","allow_processing":False}})).json()
        receipt = self.form_receipt(initial)
        bad = self.complete(receipt, token=self.tb)
        assert bad.status_code==403 and provider_calls()==before
        # The other user could not consume the original user's state.
        good = self.complete(receipt)
        assert good.status_code==200
        replay = self.complete(receipt)
        assert replay.status_code==409 and provider_calls()==before+4

    def test_03_effective_server_only_role_boundary(self):
        for table in ("beni_mailbox_connections","beni_mailbox_oauth_states","beni_mailbox_receipts","beni_mailbox_intake_links"):
            for kwargs in ({},{"token":self.ta},{"admin":True}):
                denied=base.rest("GET",table+"?select=*&limit=1",**kwargs)
                assert denied.status_code in (401,403)
        for kwargs in ({},{"token":self.ta}):
            denied=base.rest("POST","rpc/beni_mailbox_repository",json={"p_action":"get_connection",
                "p_data":{"user_id":self.a["id"],"connection_id":self.cid}},**kwargs)
            assert denied.status_code in (401,403,404)
        with pg() as connection:
            rows=connection.execute("SELECT relname,relrowsecurity,relowner='postgres'::regrole "
                "FROM pg_class WHERE oid=ANY(ARRAY['public.beni_mailbox_connections'::regclass,"
                "'public.beni_mailbox_oauth_states'::regclass,'public.beni_mailbox_receipts'::regclass,'public.beni_mailbox_intake_links'::regclass])").fetchall()
            assert len(rows)==4 and all(r[1] and r[2] for r in rows)
        PROOF["roles"]={"anon_direct":False,"authenticated_direct":False,"service_direct":False,
                        "service_rpc":True,"ordinary_user_api_positive":True}

    def test_04_controlled_competing_cas_lease_and_atomic_cursor_receipts(self):
        current=run(repo().get_connection(self.a["id"],self.cid))
        barrier=threading.Barrier(3)
        def claim():
            local=repo();lease=str(uuid.uuid4());barrier.wait(15)
            try:return run(local.claim(self.a["id"],self.cid,current["version"],lease))
            except MailboxConflict:return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(claim) for _ in range(2)];barrier.wait(15)
            outcomes=[f.result(30) for f in futures]
        winners=[r for r in outcomes if r]
        assert len(winners)==1
        row=winners[0]; owner=row["lease_owner"]
        receipt={"occurrence_id":"synthetic-message-1","fingerprint":hashlib.sha256(b"synthetic-MIME-identity").hexdigest()}
        cursor={"history_id":"101","page_token":None}
        row=run(repo().commit_page(self.a["id"],self.cid,row["version"],owner,row["cursor"],cursor,[receipt]))
        row=run(repo().commit_page(self.a["id"],self.cid,row["version"],owner,cursor,cursor,[receipt]))
        before=copy_row=dict(row)
        try:
            run(repo().commit_page(self.a["id"],self.cid,row["version"],owner,cursor,{"history_id":"999"},
                [{**receipt,"fingerprint":"0"*64}]))
        except MailboxUnavailable: pass
        else:raise AssertionError("Conflicting immutable receipt accepted")
        unchanged=run(repo().get_connection(self.a["id"],self.cid))
        assert unchanged["version"]==before["version"] and unchanged["cursor"]==cursor
        with pg() as connection:
            assert connection.execute("SELECT count(*) FROM public.beni_mailbox_receipts WHERE connection_id=%s",(self.cid,)).fetchone()[0]==1
        run(repo().release(self.a["id"],self.cid,row["version"],owner))
        PROOF["cas"]={"contenders":2,"winners":1,"receipts_after_replay":1,
                      "conflicting_receipt_rollback":True,"sleep_race":False}

    def test_05_rollback_has_no_persistent_checkpoint_or_receipt(self):
        row=run(repo().get_connection(self.a["id"],self.cid));owner=str(uuid.uuid4())
        leased=run(repo().claim(self.a["id"],self.cid,row["version"],owner))
        data={"user_id":self.a["id"],"connection_id":self.cid,"expected_version":leased["version"],"lease_owner":owner,
              "expected_cursor":leased["cursor"],"next_cursor":{"history_id":"102","page_token":None},
              "receipts":[{"occurrence_id":"rolled-back-message","fingerprint":"a"*64}]}
        with pg() as connection:
            connection.execute("SET LOCAL ROLE service_role")
            connection.execute("SELECT set_config('request.jwt.claims',%s,true)",(json.dumps({"role":"service_role"}),))
            result=connection.execute("SELECT public.beni_mailbox_repository('commit_page',%s::jsonb)",(json.dumps(data),)).fetchone()[0]
            assert result["status"]=="ok"
            connection.rollback()
        current=run(repo().get_connection(self.a["id"],self.cid))
        assert current["version"]==leased["version"] and current["cursor"]==leased["cursor"]
        run(repo().release(self.a["id"],self.cid,current["version"],owner))
        with pg() as connection:
            assert connection.execute("SELECT count(*) FROM public.beni_mailbox_receipts WHERE connection_id=%s AND occurrence_id='rolled-back-message'",(self.cid,)).fetchone()[0]==0

    def test_06_restart_reads_before_replay_and_without_new_provider_call(self):
        before=run(repo().get_connection(self.a["id"],self.cid));calls=provider_calls()
        restart=service_request("db","restart");assert restart["ok"]
        service_request("app","restart")
        after=run(repo().get_connection(self.a["id"],self.cid))
        assert after["cursor"]==before["cursor"] and after["version"]==before["version"] and provider_calls()==calls
        assert self.request("GET","/connections/"+self.cid).status_code==200
        PROOF["restart"]={"database":True,"application":True,"read_before_replay":True,"reseed":False}

    def test_07_explicit_refresh_and_disconnect_no_mail_or_model(self):
        before=provider_calls()
        assert self.request("POST","/connections/"+self.cid+"/refresh").status_code==200
        assert provider_calls()==before+1
        removed=ok(self.request("POST","/connections/"+self.cid+"/disconnect")).json()
        assert removed["credentials_removed"] and removed["provider_grant_revoked"] is False
        row=run(repo().get_connection(self.a["id"],self.cid))
        assert row["state"]=="REVOKED" and row["credential_envelope"] is None
        assert self.request("POST","/connections/"+self.cid+"/refresh").status_code==403
        assert not [r for r in base.boundary() if r["kind"] in ("MODEL_DOUBLE","VECTOR_DOUBLE")]
        PROOF["effects"]={"scope":"account-linking nodes01-07 only",
                          "mail_content_read":0,"model":0,"tts":0,"send":0,"approval":0}

    def qualify_single_test(self):
        # This runs only after node07's explicit CONNECT_ONLY proof.
        route = "/connections/" + self.cid + "/test-message"
        endpoint = APP + "/__mailbox_native/single-test/" + self.cid
        operations = lambda: [r["operation"] for r in base.boundary() if r["kind"] == "MAILBOX_SINGLE_TEST_HTTP_MOCK"]
        def counts():
            with pg() as connection:
                return connection.execute("SELECT (SELECT count(*) FROM public.beni_mailbox_receipts WHERE connection_id=%s),"
                    "(SELECT count(*) FROM public.beni_mailbox_intake_links WHERE connection_id=%s)", (self.cid,self.cid)).fetchone()
        before = run(repo().get_connection(self.a["id"],self.cid))
        totals = counts()
        assert "manual_test_read_v1" not in before["cursor"] and not operations()
        assert self.request("GET", route).status_code == 403
        assert base.req("POST", endpoint, token=self.tb).status_code == 403
        assert ok(base.req("POST", endpoint, token=self.ta)).json() == {"admitted":True}
        assert self.request("POST", route, token=self.tb, json={}).status_code == 403
        ready = ok(self.request("GET", route)).json()
        assert ready["state"] == "ready" and re.fullmatch(r"Vindex-Test [a-f0-9]{12}", ready["subject"]) and not operations()
        headers = {"Origin":"https://mailbox.example.invalid", "Sec-Fetch-Site":"same-origin"}
        answer = ok(self.request("POST", route, headers=headers, json={})).json()
        assert answer == {"state":"read", "subject":ready["subject"], "text":"Fixed self-sent test message."}
        sequence = ["label","filtered-list","headers","structure","text"]
        assert operations() == sequence
        saved = run(repo().get_connection(self.a["id"],self.cid))
        assert saved["cursor"] == {**before["cursor"], "manual_test_read_v1":True}
        assert saved["lease_owner"] is None and saved["selection"] == before["selection"] and counts() == totals
        spent = {"state":"used", "subject":ready["subject"]}
        assert ok(self.request("POST", route, headers=headers, json={})).json() == spent
        assert ok(self.request("GET", route)).json() == spent and operations() == sequence
        PROOF["single_test_read"] = {"native_login_db_postgrest":True,"gmail_transport":"FIXED_HTTPX_MOCK",
            "default_denied":True,"non_owner_denied":True,"operations":sequence,
            "body_requests":1,"delta_receipts":0,"delta_intake_links":0,"poll_started":False}
        return spent

    def qualify_automatic_inbox(self):
        route = "/connections/" + self.cid + "/inbox-auto"
        fixture = APP + "/__mailbox_native/inbox/" + self.cid + "/"
        operations = lambda: [r["operation"] for r in base.boundary() if r["kind"] == "MAILBOX_INBOX_NATIVE"]
        headers = {"Origin":"https://mailbox.example.invalid", "Sec-Fetch-Site":"same-origin"}
        assert self.request("GET", route).status_code == 403
        assert base.req("POST", fixture+"bind", token=self.tb).status_code == 403
        assert ok(base.req("POST", fixture+"bind", token=self.ta)).json() == {"accepted":True}
        assert ok(self.request("GET", route)).json()["state"] == "off" and not operations()
        assert self.request("POST", route, token=self.tb, headers=headers, json={"action":"enable"}).status_code == 403
        assert self.request("GET", route+"/messages", token=self.tb).status_code == 403
        control = lambda action: ok(self.request("POST", route, headers=headers, json={"action":action})).json()
        assert control("enable")["state"] == "active" and operations() == ["baseline"]
        assert control("enable")["state"] == "active" and operations() == ["baseline"]
        assert ok(self.request("GET", route+"/messages")).json() == {"messages":[],"next_cursor":None}
        assert ok(base.req("POST", fixture+"arrive", token=self.ta)).json() == {"accepted":True}
        # No user-facing request triggers/assists processing while we observe the actual background checkpoint.
        deadline = time.monotonic() + 100
        while time.monotonic() < deadline:
            with pg() as connection:
                state = connection.execute("SELECT history_id,issue,skipped_count FROM public.beni_inbox_subscriptions "
                                           "WHERE connection_id=%s",(self.cid,)).fetchone()
            if state and state[0] == "902":
                break
            if state and state[1]:
                raise AssertionError("Unconfirmed native inbox worker: " + state[1])
            time.sleep(0.4)
        assert state == ("902",None,1), state
        relevant = operations()
        assert relevant.count("text") == 1 and relevant.count("old-envelope") == 1 and relevant.count("history") == 2
        with pg() as connection:
            previews = connection.execute("SELECT message_id,envelope FROM public.beni_inbox_previews "
                                         "WHERE connection_id=%s AND envelope IS NOT NULL",(self.cid,)).fetchall()
        assert len(previews) == 1 and previews[0][0] == hashlib.sha256(b"badd00").hexdigest()
        assert previews[0][1].startswith("mbx1:lab1:") and "Synthetic" not in previews[0][1]
        page = ok(self.request("GET", route+"/messages")).json()
        assert page["next_cursor"] is None and len(page["messages"]) == 1
        message = page["messages"][0]
        assert message["subject"] == "Native founder INBOX qualification" and message["availability"] == "text"
        assert message["text"] == "Synthetic INBOX preview from the detached scheduler."
        assert self.request("POST", route, token=self.tb, headers=headers, json={"action":"pause"}).status_code == 403
        assert control("pause")["state"] == "off" and self.request("GET", route+"/messages").status_code == 409
        with pg() as connection:
            assert connection.execute("SELECT count(*) FROM public.beni_inbox_previews WHERE connection_id=%s",
                                      (self.cid,)).fetchone() == (0,)
        PROOF["inbox_auto"] = {"actual_auth_postgrest_pg_worker":True, "provider":"FIXED_HTTPX_MOCK",
                              "browser_requests_while_processing":0,"old_body_requests":0,"new_body_requests":1,
                              "duplicate_body_requests":0,"foreign_feed_denied":True,"pause_purged":True}

    def test_08_durable_mailbox_intake_admission_precedes_queue_and_revoke_never_revives(self):
        # Reconnect credentials through actual owner API, with mocked OAuth.
        begin=ok(self.request('POST','/gmail/connect',json={'mailbox':'synthetic-a@example.invalid',
            'selection':{'kind':'label','name':'Vindex-Test','allow_processing':False}})).json()
        assert ok(self.complete(self.form_receipt(begin))).json()['connection_id']==self.cid
        spent = self.qualify_single_test()
        self.qualify_automatic_inbox()
        repository=repo();current=run(repository.get_connection(self.a['id'],self.cid));lease=str(uuid.uuid4())
        current=run(repository.claim(self.a['id'],self.cid,current['version'],lease))
        rid=str(uuid.uuid4());sha=hashlib.sha256(b'synthetic attachment bytes').hexdigest()
        with pg() as connection:
            expires=connection.execute("SELECT (clock_timestamp()+interval '30 minutes')::text").fetchone()[0]
        link={'receipt_id':rid,'matter_id':self.a['cases'][0],'occurrence_id':'synthetic-native-receipt',
            'content_sha256':sha,'admission_sha256':'e'*64,'expires_at':expires}
        # A held explicit barrier is the call ordering, not a time race:
        # durable registration must acknowledge before queue publication.
        current=run(repository.register_intake_links(self.a['id'],self.cid,current['version'],lease,[link]))
        checked=run(repository.authorize_receipt(self.a['id'],rid,sha));assert checked['receipt_id']==rid
        with pg() as connection:
            assert connection.execute('SELECT count(*) FROM public.intake_jobs WHERE idempotency_key=%s',
                (self.a['id']+':mailbox:v1:'+rid,)).fetchone()[0]==0
        supa=create_client(base.GATEWAY,base.ADMIN)
        args={'p_source':'email','p_content_sha256':sha,'p_storage_path':self.a['id']+'/receipt/'+rid,
              'p_uploaded_by':self.a['id'],'p_kancelarija_id':None,'p_idempotency_key':self.a['id']+':mailbox:v1:'+rid}
        jid=supa.rpc('enqueue_intake_job',args).execute().data
        assert supa.rpc('enqueue_intake_job',args).execute().data==jid
        assert repository.authorize_intake_sync(self.a['id'],str(jid))['matter_id']==self.a['cases'][0]
        with pg() as connection:
            connection.execute('UPDATE public.intake_jobs SET storage_path=%s WHERE id=%s',('different-owner/foreign-object',jid));connection.commit()
        try:repository.authorize_intake_sync(self.a['id'],str(jid))
        except MailboxConflict:pass
        else:raise AssertionError('Foreign storage path admitted')
        with pg() as connection:
            connection.execute('UPDATE public.intake_jobs SET storage_path=%s WHERE id=%s',(args['p_storage_path'],jid));connection.commit()
        assert repository.authorize_intake_sync(self.a['id'],str(jid))['receipt_id']==rid
        try:repository.authorize_intake_sync(self.b['id'],str(jid))
        except MailboxConflict:pass
        else:raise AssertionError('Wrong owner admitted')
        current=run(repository.release(self.a['id'],self.cid,current['version'],lease))
        current=run(repository.revoke(self.a['id'],self.cid,current['version']))
        try:repository.authorize_intake_sync(self.a['id'],str(jid))
        except MailboxConflict:pass
        else:raise AssertionError('Revoked intake admitted')
        begin=ok(self.request('POST','/gmail/connect',json={'mailbox':'synthetic-a@example.invalid',
            'selection':{'kind':'label','name':'Vindex-Test','allow_processing':False}})).json()
        ok(self.complete(self.form_receipt(begin)))
        try:repository.authorize_intake_sync(self.a['id'],str(jid))
        except MailboxConflict:pass
        else:raise AssertionError('Reconsent revived expired admission')
        assert ok(self.request("GET", "/connections/" + self.cid + "/test-message")).json() == spent
        PROOF["single_test_read"]["reconsent_preserves_spent"] = True
        PROOF['durable_intake']={'real_postgrest':True,'link_before_queue':True,'replay_one_job':True,
            'cross_user_denied':True,'foreign_storage_path_denied':True,'revoke_denied':True,'reconsent_does_not_revive':True,
            'storage_body_read':False,'ocr_model_calls':0,'full_mail_to_draft_e2e':False}

    def test_09_fixed_mail_through_storage_worker_review_rule_and_beni_without_seed(self):
        """Actual source pipeline; no expected card/job/document insert."""
        uid, mid = self.a["id"], self.a["cases"][0]
        def app(method, path, **kw):
            return base.req(method, APP+path, token=kw.pop("token", self.ta), **kw)
        def rows(table, query):
            return ok(base.rest("GET", table+"?"+query, admin=True)).json()
        def wait_job(jid):
            end=time.monotonic()+60
            while True:
                value=ok(app("GET","/api/smart-intake/jobs/"+jid)).json()
                if value["job"]["status"] in ("completed","awaiting_review","failed"):return value
                if time.monotonic()>end:raise TimeoutError("Actual mailbox intake worker did not settle")
                time.sleep(.2)
        def wait_parent(sid):
            end=time.monotonic()+60
            while True:
                value=ok(app("GET","/api/staging/"+sid)).json()["preparation"]
                if value["state"]!="PROCESSING":return value
                if time.monotonic()>end:raise TimeoutError("Actual mailbox preparation did not settle")
                time.sleep(.2)
        def wait_review_projection(sid,result_id):
            # Existing replace() commits the authoritative parent before it
            # awaits notify_task(). Observe that later publication separately;
            # never cause it through Beni GET, reconcile, or a seeded card.
            end=time.monotonic()+60
            while True:
                stored=projection(uid,sid)
                values=[r for r in stored if r["payload"]["active"] and r["payload"]["kind"]=="review"]
                if len(values)==1 and values[0]["payload"]["state"]=="READY_FOR_REVIEW" and values[0]["payload"]["source"]["result_id"]==result_id:
                    return values
                if time.monotonic()>end:
                    summary=[]
                    for row in stored[:4]:
                        value=row["payload"];source=value.get("source") or {}
                        kind=value.get("kind");state=value.get("state");freshness=source.get("freshness")
                        summary.append([
                            kind if kind in ("clarification","review","delivery") else "UNKNOWN",
                            state if state in ("WAITING_INPUT","PROCESSING","READY_FOR_REVIEW","FAILED","STALE","RESOLVED") else "UNKNOWN",
                            value.get("active") if type(value.get("active")) is bool else None,
                            freshness if freshness in ("CURRENT","UNKNOWN","STALE_OR_UNAVAILABLE") else "UNKNOWN",
                            row.get("version") if type(row.get("version")) is int else None,
                            source.get("result_id")==result_id])
                    raise AssertionError("Independent projection not published; kind,state,active,freshness,version,result_match="+json.dumps(summary))
                time.sleep(.2)
        before_beni=ok(app("GET","/api/beni")).json()
        assert before_beni["enabled"] is True and before_beni["coverage"]=="COMPLETE_SUPPORTED_SCOPE"
        before_ids={i["id"] for i in before_beni["items"]}
        before_projection={r["id"] for r in projection(uid)}
        bank=ok(app("GET","/api/kancelarija/priprema")).json()
        bank=ok(app("POST","/api/kancelarija/priprema",json={
            "expected_revision":bank["revision"],"instruction":{
                "purpose":"odgovor_klijentu","task":"SYNTHETIC: pripremi neutralan odgovor i pitanja.",
                "matter_ids":[mid],"triggers":["email"]}})).json()
        rule=bank["items"][-1]
        bank=ok(app("POST","/api/kancelarija/priprema/"+rule["id"]+"/potvrdi",json={
            "expected_revision":bank["revision"],"version":rule["version"],"sha256":rule["sha256"]})).json()
        assert bank["items"][-1]["state"]=="ACTIVE"
        configured=ok(app("POST","/__mailbox_native/admit",json={
            "connection_id":self.cid,"matter_id":mid})).json()
        receipt=configured["receipt_id"]; key=uid+":mailbox:v1:"+receipt
        def receipt_count():
            # Independent LAB-only PG observer. Direct service-role access to
            # this new server-only table remains DENIED as proved by node03.
            with pg() as connection:
                return connection.execute("SELECT count(*) FROM public.beni_mailbox_receipts WHERE connection_id=%s AND occurrence_id=%s",
                    (self.cid,configured["occurrence_id"])).fetchone()[0]
        assert rows("intake_jobs","select=id&idempotency_key=eq."+key)==[]
        raw_before=len([e for e in base.boundary() if e["kind"]=="MAILBOX_MIME_HTTP_MOCK"])
        assert app("POST","/__mailbox_native/tick",token=self.tb).status_code==403
        assert len([e for e in base.boundary() if e["kind"]=="MAILBOX_MIME_HTTP_MOCK"])==raw_before
        boundary_start=len(base.boundary())
        # Hold the existing REAL worker at its download observation barrier.
        # A fast valid worker cannot race the initial non-checkpoint assertion.
        controls=[CONTROL/name for name in ("worker-pause","worker-entered","worker-release")]
        assert not any(path.exists() for path in controls), "Worker controls are not exclusively owned"
        jid=None
        controls[0].write_text("mailbox-native09-owned")
        try:
            initial=ok(app("POST","/__mailbox_native/tick")).json()
            assert initial["status"] in ("INTAKE_PENDING","NEEDS_REVIEW") and initial["checkpointed"] is False
            jobs=rows("intake_jobs","select=*&idempotency_key=eq."+key)
            assert len(jobs)==1 and jobs[0]["uploaded_by"]==uid and jobs[0]["source"]=="email"
            jid=jobs[0]["id"]
            base.wait_file("worker-entered",20)
            current=run(repo().get_connection(uid,self.cid))
            assert current["cursor"]["history_id"]==configured["start_history_id"]
            assert receipt_count()==0
            # The actual admitted worker has acknowledged its existing
            # pre-download barrier. Keep it held until flags are restored;
            # lock only its exact real row for independent state snapshots.
            with pg() as connection:
                connection.execute("SET LOCAL lock_timeout='2s'")
                locked=connection.execute('SELECT to_jsonb(j) FROM public.intake_jobs j WHERE id=%s FOR UPDATE',
                    (jid,)).fetchone()[0]
                assert locked['uploaded_by']==uid and locked['source']=='email'
                assert locked['status']=='preprocessing' and locked['idempotency_key']==key
                assert locked['content_sha256']==configured['attachment_sha256']
                def snapshot():
                    return {
                        'job':connection.execute('SELECT to_jsonb(j) FROM public.intake_jobs j WHERE id=%s',(jid,)).fetchone()[0],
                        'links':connection.execute('SELECT to_jsonb(l) FROM public.beni_mailbox_intake_links l WHERE connection_id=%s AND receipt_id=%s ORDER BY receipt_id',(self.cid,receipt)).fetchall(),
                        'receipts':connection.execute('SELECT to_jsonb(r) FROM public.beni_mailbox_receipts r WHERE connection_id=%s ORDER BY occurrence_id',(self.cid,)).fetchall(),
                        'documents':connection.execute('SELECT to_jsonb(d) FROM public.intake_documents d WHERE intake_job_id=%s ORDER BY id',(jid,)).fetchall(),
                        'sources':connection.execute('SELECT to_jsonb(d) FROM public.predmet_dokumenti d WHERE source_intake_job_id=%s ORDER BY id',(jid,)).fetchall(),
                    }
                before=snapshot()
                assert len(before['links'])==1 and before['documents']==[] and before['sources']==[]
                containment_boundary_start=len(base.boundary())
                endpoint=APP+'/__mailbox_native/guarded-recovery'
                denied=base.req('POST',endpoint,token=self.tb,json={'job_id':jid})
                assert denied.status_code==403 and snapshot()==before
                assert len(base.boundary())==containment_boundary_start
                guarded=ok(base.req('POST',endpoint,token=self.ta,json={'job_id':jid})).json()
                assert guarded=={'denied':True,'code':'MAILBOX_NOT_CONFIGURED',
                    'entries':{'storage':0,'ocr':0,'classify':0,'extract':0},
                    'flags_restored':True,'queue_tick':False}
                assert snapshot()==before
                events=base.boundary()[containment_boundary_start:]
                assert len(events)==1 and events[0]['kind']=='MAILBOX_GUARDED_RECOVERY'
                assert events[0]['code']=='MAILBOX_NOT_CONFIGURED'
                assert all(events[0][name]==0 for name in ('storage','ocr','classify','extract'))
            PROOF['guarded_recovery']={'execution':'REAL_AUTH_DB_DECORATED_INTAKE_WORKER',
                'pending_marked_job':True,'existing_download_barrier':'ACKNOWLEDGED_AND_HELD',
                'mailbox_and_poll_off':True,'denial_code':'MAILBOX_NOT_CONFIGURED',
                'worker_timeout_seconds':2,'storage_ocr_classify_extract_entries':0,
                'unadmitted_actor_403':True,'job_link_receipt_document_source_snapshot_unchanged':True,
                'exact_environment_restored':True,'queue_tick':False,
                'tick_pause_retry_or_full_app_rollback':'NOT_CLAIMED'}
        finally:
            # Keep release visible until the actual worker has settled; no
            # timing assumption or retry substitutes for this acknowledgement.
            controls[2].write_text("mailbox-native09-release")
            controls[0].unlink(missing_ok=True)
            try:
                if jid is not None:settled=wait_job(jid)
            finally:
                for path in controls:path.unlink(missing_ok=True)
        assert settled["job"]["status"] in ("completed","awaiting_review"), settled["job"]["status"]
        original=ok(app("GET","/api/smart-intake/jobs/"+jid+"/original"))
        assert hashlib.sha256(original.content).hexdigest()==configured["attachment_sha256"]
        documents=rows("intake_documents","select=*&intake_job_id=eq."+jid)
        assert len(documents)==1
        assert [e for e in base.boundary()[boundary_start:] if e["kind"]=="MODEL_DOUBLE"], "Actual worker did not reach its admitted classifier/extractor model boundary"
        if settled["job"]["status"]=="awaiting_review":
            resolved=ok(app("POST","/api/smart-intake/jobs/"+jid+"/review/resolve")).json()
            assert resolved["review_resolved_now"] is True and resolved["job_status_advanced"] is True
            repeated=ok(app("POST","/api/smart-intake/jobs/"+jid+"/review/resolve")).json()
            assert repeated["review_resolved_now"] is False
        assert ok(app("GET","/api/smart-intake/jobs/"+jid)).json()["job"]["status"]=="completed"
        finalized=ok(app("POST","/__mailbox_native/tick")).json()
        assert finalized["status"]=="CHECKPOINTED" and finalized["checkpointed"] is True and finalized["occurrences"]==1
        completed=ok(app("GET","/api/smart-intake/jobs/"+jid)).json()["job"]
        assert completed["predmet_id"]==mid
        linked=rows("predmet_dokumenti","select=id,user_id,predmet_id,tekst_sadrzaj&source_intake_job_id=eq."+jid)
        assert len(linked)==1 and linked[0]["user_id"]==uid and linked[0]["predmet_id"]==mid
        assert "Organ: SYNTHETIC BENI SOURCE." in linked[0]["tekst_sadrzaj"]
        assert "Fixed mailbox LAB fixture only; no real client or legal deadline." in linked[0]["tekst_sadrzaj"]
        independent=[r for r in projection(uid) if r["id"] not in before_projection]
        assert len(independent)==1 and independent[0]["payload"]["state"]=="WAITING_INPUT"
        assert independent[0]["payload"]["active"] is True
        sid=independent[0]["payload"]["source"]["task_id"]
        delivered=ok(app("GET","/api/beni")).json()
        new=[i for i in delivered["items"] if i["id"] not in before_ids]
        assert len(new)==1 and new[0]["active"] is True and new[0]["state"]=="WAITING_INPUT"
        assert new[0]["id"]==independent[0]["id"] and new[0]["source"]["task_id"]==sid
        parent=ok(app("GET","/api/staging/"+sid)).json()["preparation"]
        reference=parent["preparation_rule"]
        assert reference["id"]==rule["id"] and reference["job_ids"]==[jid]
        assert reference["source_ids"]==[linked[0]["id"]]
        assert not ok(app("GET","/api/beni",token=self.tb)).json()["items"]
        # A real owner clarification may prepare a pending draft; it never
        # adopts/approves/sends it or manufactures a projection row.
        ok(app("POST","/api/agents/run",json={"task":"","nastavak_id":sid,
            "nastavak_rev":parent["rev"],"dopuna":{
                "poruka_klijenta":"SYNTHETIC: molim neutralan pregled dokumentacije i pitanja."}}))
        prepared=wait_parent(sid)
        assert prepared["state"]=="READY_FOR_REVIEW"
        result=ok(app("GET","/api/staging/"+prepared["result_id"])).json()
        assert result["status"]=="pending" and result["predmet_id"]==mid
        independent_review=wait_review_projection(sid,result["id"])
        assert len(independent_review)==1 and independent_review[0]["payload"]["state"]=="READY_FOR_REVIEW"
        assert independent_review[0]["payload"]["source"]["result_id"]==result["id"]
        reviewed=ok(app("GET","/api/beni")).json()
        active=[i for i in reviewed["items"] if i["source"]["task_id"]==sid]
        assert len(active)==1 and active[0]["state"]=="READY_FOR_REVIEW"
        assert active[0]["source"]["result_id"]==result["id"]
        # Provider checkpoint replay has no raw body, upload, worker or S15 job.
        before_replay=len(base.boundary())
        replay=ok(app("POST","/__mailbox_native/tick")).json()
        assert replay=={"status":"CHECKPOINTED","checkpointed":True,"occurrences":0}
        later=base.boundary()[before_replay:]
        assert not [e for e in later if e["kind"] in ("MODEL_DOUBLE","VECTOR_DOUBLE") or
                    (e["kind"]=="MAILBOX_MIME_HTTP_MOCK" and e["operation"]=="raw")]
        assert len(rows("intake_jobs","select=id&idempotency_key=eq."+key))==1
        assert receipt_count()==1
        assert [i["id"] for i in ok(app("GET","/api/beni")).json()["items"]]==[i["id"] for i in reviewed["items"]]
        assert run(repo().get_connection(uid,self.cid))["cursor"]["manual_test_read_v1"] is True
        assert sum(e["kind"] == "MAILBOX_SINGLE_TEST_HTTP_MOCK" and e.get("operation") == "text" for e in base.boundary()) == 1
        PROOF["single_test_read"]["later_admitted_poll_preserves_spent"] = True
        events=base.boundary()[boundary_start:]
        assert [e for e in events if e["kind"]=="MODEL_DOUBLE"], "Actual worker/continuation never reached the declared model boundary"
        assert [e for e in events if e["kind"]=="VECTOR_DOUBLE"], "Actual finalization never reached its admitted vector transport boundary"
        assert not [e for e in events if e["kind"]=="APPROVAL_AUDIT_CALL"]
        PROOF["synthetic_mail_pipeline"]={"mail_source":"FIXED_SYNTHETIC_MIME_HTTPX",
            "raw_sha256":configured["raw_sha256"],"attachment_sha256":configured["attachment_sha256"],
            "actual_storage_original_matches":True,"actual_queue_job":jid,
            "actual_worker_document":documents[0]["id"],"review_required":settled["job"]["status"]=="awaiting_review",
            "email_rule":rule["id"],"task_id":sid,"beni_item":active[0]["id"],
            "pending_draft":result["id"],"mail_receipts":1,"intake_jobs":1,
            "replay_new_body_model_vector_jobs":0,"cross_user_denied":True,
            "projection_before_beni_get":True,"initial_worker_barrier":"ENTERED_RELEASED_AND_TERMINAL",
            "poll_driver":"EXPLICIT_AUTHENTICATED_LAB_TICK_NOT_SCHEDULER",
            "card_seed":False,"auth_db_storage":"REAL_NATIVE","model_vector":"DECLARED_LOOPBACK_DOUBLES",
            "production_cloud_processing_policy":"NOT_IMPLEMENTED_OR_APPROVED",
            "real_provider_calls":0,"send":0,"legal_approval":0}

if __name__=="__main__":
    expected={f"test_{n:02}_" for n in range(1,10)}
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Acceptance)
    assert len(list(suite))==9 and {t._testMethodName[:8] for t in suite}==expected
    result=DiagnosticResult();suite.run(result)
    passed=result.wasSuccessful() and result.testsRun==9 and not result.skipped
    data={"status":"MAILBOX_TARGET_BACKEND_PASS" if passed else "MAILBOX_TARGET_BACKEND_FAIL",
          "tests":result.testsRun,"nodes":result.nodes,"failures":len(result.failures),"errors":len(result.errors),
          "skips":len(result.skipped),"proof":PROOF,"provider":"FIXED_OAUTH_MIME_HTTPX_AND_LOOPBACK_MODEL_VECTOR_DOUBLES",
          "real_mail":"NOT_RUN","real_oauth_consent":"NOT_RUN","requests":base.TRACE,
          "diagnostics":result.diagnostics}
    (CONTROL/"acceptance.json").write_text(json.dumps(data,indent=2))
    xml=ET.Element("testsuite",name="mailbox-native-auth-pg-rest",tests=str(result.testsRun),
                   failures=str(len(result.failures)),errors=str(len(result.errors)),skipped=str(len(result.skipped)))
    for node in result.nodes:
        case=ET.SubElement(xml,"testcase",classname="MailboxAcceptance",name=node["id"].split(".")[-1])
        if node["status"]!="PASS":ET.SubElement(case,"failure" if node["status"]=="FAIL" else "error").text=node.get("reason","")
    (CONTROL/"acceptance.xml").write_bytes(ET.tostring(xml,encoding="utf-8",xml_declaration=True))
    print("MAILBOX_ACCEPTANCE "+json.dumps(data),flush=True)
    raise SystemExit(0 if passed else 1)
