"""Additional exact mailbox proposal for the EXISTING disposable R13/S17 launcher."""
import base64
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
SOURCE="migrations/154_beni_mailbox_connections.sql"

def proposal_bytes():
    data=(ROOT/SOURCE).read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf") and data.endswith(b"\n")
    data.decode("utf-8")
    return data

def manifest():
    data=proposal_bytes()
    return {"source":SOURCE,"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest(),
            "status":"PROPOSAL_SOURCE_DISPOSABLE_LAB_ONLY","production_applied":False}

def environment():
    return {"R13_MAILBOX_QUALIFICATION":"1","VINDEX_MAILBOX_ENABLED":"1",
            "VINDEX_MAILBOX_CONNECT_ONLY_USER_ID":"a52f4c00-734c-40a4-ac2d-c3a76fc24b61",
            "VINDEX_MAILBOX_GMAIL_ENABLED":"1","VINDEX_MAILBOX_GMAIL_CLIENT_ID":"synthetic-mail-client",
            "VINDEX_MAILBOX_GMAIL_CLIENT_SECRET":"synthetic-mail-client-secret",
            "VINDEX_MAILBOX_GMAIL_REDIRECT_URI":"https://mailbox.example.invalid/api/mailboxes/gmail/callback",
            "VINDEX_MAILBOX_TOKEN_ACTIVE_KEY_ID":"lab1",
            "VINDEX_MAILBOX_TOKEN_KEYS_JSON":json.dumps({"lab1":base64.urlsafe_b64encode(b"M"*32).rstrip(b"=").decode()})}

def prepare(runner,state):
    from scripts.s17_beni_lab.release_schema import package_bytes
    from scripts.r13_ci_lab.schema import speech_budget_bytes
    # Current app baseline dependencies, exact existing sources; no old N07
    # approval proposal or changed historical role/RLS definitions.
    runner.sql(state,package_bytes().decode("utf-8"))
    runner.sql(state,speech_budget_bytes().decode("utf-8"))
    negatives=[]
    inherited=runner.sql(state,"SELECT NOT pg_has_role('service_role','pg_read_all_data','MEMBER');")
    assert [line.strip() for line in inherited.splitlines()].count('t')==1,'Unknown initial LAB inherited read membership'
    for label,setup,expected in (
        ("partial_table", "CREATE TABLE public.beni_mailbox_connections(id text);", "MAILBOX_PREFLIGHT_OBJECT_NOT_ABSENT"),
        ("wrong_function", "CREATE FUNCTION public.beni_mailbox_repository(text,jsonb) RETURNS jsonb LANGUAGE sql AS $$ SELECT '{}'::jsonb $$;", "MAILBOX_PREFLIGHT_FUNCTION_NOT_ABSENT"),
        ("inherited_read", "GRANT pg_read_all_data TO service_role;", "MAILBOX_POSTCONDITION_EFFECTIVE_TABLE_PRIVILEGE"),
    ):
        # Explicit LAB-only negative fixture. The exact proposal refuses it;
        # psql disconnect rolls back the uncommitted fixture and nested BEGIN.
        result=runner.compose(state,"exec","-T","db","psql","-U","postgres","-d","postgres",
            "-v","ON_ERROR_STOP=1","-q",data="BEGIN;\n"+setup+"\n"+proposal_bytes().decode("utf-8"),check=False)
        assert result.returncode and expected in result.stderr,"Mailbox preflight did not refuse incompatible fixture"
        absent=runner.sql(state,"SELECT to_regclass('public.beni_mailbox_connections') IS NULL AND "
            "NOT EXISTS(SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname='public' AND p.proname='beni_mailbox_repository') AND "
            "NOT pg_has_role('service_role','pg_read_all_data','MEMBER');")
        assert [line.strip() for line in absent.splitlines()].count("t")==1,"Negative fixture was not rolled back"
        negatives.append({"case":label,"rejected":True,"fixture_rolled_back":True,"source_delta_changed":False,
                          "inherited_role_membership_persisted":False})
    runner.save(f"mailbox-negative-preflight-c{state['cycle']}.json",negatives)
    runner.save(f"mailbox-schema-c{state['cycle']}.json",manifest())
    print("MAILBOX_SCHEMA_MANIFEST "+json.dumps({"cycle":state["cycle"],**manifest()}),flush=True)
    runner.sql(state,proposal_bytes().decode("utf-8"))
    inbox_source = "migrations/155_beni_gmail_inbox.sql"
    inbox_bytes = (ROOT / inbox_source).read_bytes()
    runner.sql(state,inbox_bytes.decode("utf-8"))
    runner.save(f"mailbox-inbox-schema-c{state['cycle']}.json",
                {"source":inbox_source, "bytes":len(inbox_bytes), "sha256":hashlib.sha256(inbox_bytes).hexdigest()})
    assert runner.service_ready(state,"rest"),"Existing app schema not visible"
    runner.compose(state,"up","-d","app",timeout=90)
