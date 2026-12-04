"""Offline manifest/launcher wiring checks; no Docker or native DB execution."""
import ast
import hashlib
import re
from pathlib import Path
from types import SimpleNamespace
import yaml
from scripts.beni_mailbox_lab import prepare


def test_exact_proposal_manifest_is_source_only_and_contains_single_transaction():
    manifest=prepare.manifest();data=prepare.proposal_bytes()
    assert manifest["sha256"]==hashlib.sha256(data).hexdigest()
    assert manifest["sha256"]=="fc9d80b4935837438d05a88351836219cd30d85cbe926bcf2f3e6a1a9437501b"
    assert manifest["production_applied"] is False and manifest["status"]=="PROPOSAL_SOURCE_DISPOSABLE_LAB_ONLY"
    text=data.decode()
    assert text.count("\nBEGIN;")==1 and text.count("\nCOMMIT;")==1
    assert "DROP " not in text and "CREATE OR REPLACE" not in text
    assert "AND v_job.storage_path=v_uid::text||'/receipt/'||receipt_id::text" in text
    assert "has_table_privilege(v_role,v_oid" in text


def test_explicit_business_conflicts_do_not_request_transport_serialization_retries():
    source=prepare.proposal_bytes().decode('utf-8')
    raises=re.findall(r"RAISE EXCEPTION 'MAILBOX_(?:OCCURRENCE_CONFLICT|LEASE_EXPIRED)' USING ERRCODE='([^']+)'",source)
    assert raises==['PT409','PT409','PT409']
    assert "ERRCODE='40001'" not in source
    assert source.count('\nBEGIN;')==source.count('\nCOMMIT;')==1
    # They remain transaction-aborting business exceptions; no normal-success
    # acknowledgment or exception handler may swallow an immutable conflict.
    assert "RAISE EXCEPTION 'MAILBOX_OCCURRENCE_CONFLICT'" in source


def test_intake_owner_predicate_matches_authoritative_text_owner_column():
    foundation=(prepare.ROOT/'migrations/073_intake_foundations.sql').read_text(encoding='utf-8-sig')
    assert re.search(r'\buploaded_by\s+TEXT\s+NOT\s+NULL\b',foundation,re.I)
    source=prepare.proposal_bytes().decode('utf-8')
    assert "id=(p_data->>'job_id')::uuid AND uploaded_by=v_uid::text;" in source
    assert "AND uploaded_by=v_uid;" not in source


def test_existing_launcher_mailbox_mode_is_separate_and_retains_historical_suite():
    text=Path("scripts/r13_ci_lab/runner.py").read_text(encoding="utf-8")
    ast.parse(text)
    assert "MAILBOX = os.environ.get('R13_MAILBOX_QUALIFICATION') == '1'" in text
    assert "scripts/beni_mailbox_lab/acceptance.py" in text and "scripts/r13_ci_lab/acceptance.py" in text
    assert "scripts/s17_beni_lab/acceptance.py" in text
    assert "if SUITE == 'beni' and not MAILBOX:" in text
    assert "if original == 0 and SUITE == 'beni' and not MAILBOX:" in text


def test_existing_lab_setup_uses_exact_mailbox_sql_and_explicit_negative_fixtures_only():
    class Runner:
        def __init__(self):self.sqls=[];self.commands=[];self.saved={}
        def sql(self,state,text):
            self.sqls.append(text)
            return " ?column?\n----------\n t\n(1 row)\n" if text.startswith(("SELECT to_regclass","SELECT NOT pg_has_role")) else ""
        def save(self,name,data):self.saved[name]=data
        def service_ready(self,state,name):return name=="rest"
        def compose(self,state,*args,**kw):
            self.commands.append((args,kw))
            if args[0]=="up":return SimpleNamespace(returncode=0)
            fixture=kw['data'].split('-- PROPOSAL ONLY')[0]
            expected=("MAILBOX_POSTCONDITION_EFFECTIVE_TABLE_PRIVILEGE" if 'GRANT pg_read_all_data' in fixture else
                      "MAILBOX_PREFLIGHT_FUNCTION_NOT_ABSENT" if "CREATE FUNCTION" in fixture else "MAILBOX_PREFLIGHT_OBJECT_NOT_ABSENT")
            return SimpleNamespace(returncode=1,stderr="ERROR: "+expected)
    runner=Runner();prepare.prepare(runner,{"cycle":1})
    assert runner.sqls[-2]==prepare.proposal_bytes().decode()
    inbox=(prepare.ROOT/"migrations/155_beni_gmail_inbox.sql").read_bytes()
    assert runner.sqls[-1]==inbox.decode()
    assert runner.saved["mailbox-inbox-schema-c1.json"]["sha256"]==hashlib.sha256(inbox).hexdigest()
    assert len(runner.saved["mailbox-negative-preflight-c1.json"])==3
    assert runner.saved['mailbox-negative-preflight-c1.json'][-1]['case']=='inherited_read'
    assert all(r['inherited_role_membership_persisted'] is False for r in runner.saved['mailbox-negative-preflight-c1.json'])
    assert runner.saved["mailbox-schema-c1.json"]==prepare.manifest()
    assert len(runner.commands)==4 and all("check" not in kw or kw["check"] is False for _,kw in runner.commands)
    # The existing exact release source explicitly rejects an installed N07
    # RPC. Its name in that defensive postcondition is required, not a grant.
    assert "S17_POSTCONDITION: unreviewed N07 approval installation" in runner.sqls[0]
    assert not re.search(r"(?:CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION|GRANT\s+EXECUTE\s+ON\s+FUNCTION)\s+(?:public\.)?n06_approve_client_reply_if_current", runner.sqls[0], re.I)


def test_lab_config_is_explicitly_synthetic_and_never_enables_other_provider():
    value=prepare.environment()
    assert value["R13_MAILBOX_QUALIFICATION"]=="1" and value["VINDEX_MAILBOX_ENABLED"]=="1"
    assert value["VINDEX_MAILBOX_GMAIL_CLIENT_SECRET"].startswith("synthetic-")
    assert not any("MICROSOFT" in key for key in value)
    assert "FOUNDER_EMAILS" not in value and "SUPABASE_SERVICE_KEY" not in value


def test_narrow_workflow_has_no_credentials_no_dispatch_and_existing_cleanup():
    source=Path(".github/workflows/beni-mailbox-target.yml").read_text()
    value=yaml.safe_load(source);events=value.get("on",value.get(True))
    assert set(events)=={"pull_request"}
    assert value["permissions"]=={"contents":"read"}
    job=value["jobs"]["mailbox"]
    assert "codex/beni-mailbox-1796300644155-17b2d1bf" in job["if"]
    assert job["env"]["R13_MAILBOX_QUALIFICATION"]=="1" and "secrets." not in source
    assert source.count("python scripts/r13_ci_lab/runner.py run")==1
    assert "python scripts/r13_ci_lab/runner.py cleanup" in source


def test_native_nodes_are_exact_and_provider_double_does_not_replace_auth_or_store():
    acceptance=ast.parse(Path("scripts/beni_mailbox_lab/acceptance.py").read_text())
    nodes=[n.name for n in ast.walk(acceptance) if isinstance(n,ast.FunctionDef) and n.name.startswith("test_")]
    assert len(nodes)==9 and {n[:8] for n in nodes}=={f"test_{i:02}_" for i in range(1,10)}
    source=Path("scripts/beni_mailbox_lab/app_entry.py").read_text()
    ast.parse(source)
    assert "assert not api.app.dependency_overrides" in source
    assert "HTTPX_MOCK" not in source or "MAILBOX_OAUTH_HTTP_MOCK" in source
    assert "httpx.MockTransport" in source and ".auth.get_user =" not in source
