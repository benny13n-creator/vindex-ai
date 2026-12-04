"""Qualify SQL154/155 in a private, disposable PostgreSQL cluster (ephemeral loopback and credentials)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[2]
ENV = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
UID, CID, OTHER = (str(uuid4()) for _ in range(3))
CIPHER = "mbx1:test:" + "x" * 64
GRANT = ["openid", "email", "https://www.googleapis.com/auth/gmail.readonly"]


def literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def qualified(sql):
    return "SET ROLE service_role; SET request.jwt.claims='{\"role\":\"service_role\"}'; " + sql


def verify(run):
    run("CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role BYPASSRLS; "
        "CREATE TABLE public.intake_jobs(id uuid, uploaded_by text,source text,idempotency_key text,"
        "content_sha256 text,storage_path text); CREATE TABLE public.predmeti(id uuid,user_id uuid);")
    for name in ("154_beni_mailbox_connections.sql", "155_beni_gmail_inbox.sql"):
        run((ROOT / "migrations" / name).read_text())

    record = {"id": CID, "user_id": UID, "provider": "gmail", "account_id": "synthetic@example.invalid",
              "mailbox": "synthetic@example.invalid", "granted_scopes": GRANT, "credential_envelope": CIPHER,
              "token_expires_at": "2040-01-01T00:00:00Z", "selection": {"kind": "label", "id": "Label_1",
              "allow_processing": False}, "cursor": {"history_id": "1"}, "expected_version": None}

    def rpc(action, **kwargs):
        args = {"user_id": UID, "connection_id": CID, **kwargs}
        return json.loads(run(qualified("SELECT public.beni_inbox_repository("
                                        + literal(action) + "," + literal(json.dumps(args)) + ");")))

    def old(action, **kwargs):
        return json.loads(run(qualified("SELECT public.beni_mailbox_repository("
                                        + literal(action) + "," + literal(json.dumps(kwargs)) + ");")))

    def count():
        return int(run("SELECT count(*) FROM public.beni_inbox_previews"))

    def version():
        return int(run("SELECT version FROM public.beni_mailbox_connections WHERE id=" + literal(CID)))

    def value(action, **kw):
        r = rpc(action, **kw)
        assert r["ok"], (action, r)
        return r["value"]

    assert old("link_connection", **record)["status"] == "ok"
    assert value("status") is None
    for role in ("anon", "authenticated", "service_role"):
        assert run(f"SELECT has_table_privilege('{role}','public.beni_inbox_previews','SELECT')").strip() == "f"
    for role in ("anon", "authenticated"):
        assert run(f"SELECT has_function_privilege('{role}','public.beni_inbox_repository(text,jsonb)','EXECUTE')") == "f"
        assert run(f"SET ROLE {role}; SELECT public.beni_inbox_repository('status','{{}}')", denied=True)
    assert run("SET ROLE service_role; SELECT public.beni_inbox_repository('status','{}')", denied=True)
    print("PASS server-only SQL and no implicit activation")

    def start_subscription(hist):
        epoch = value("begin_activation", connection_version=version())
        assert value("check_activation", generation=epoch)
        return value("activate", connection_version=version(), history_id=hist, generation=epoch)

    initial = version()
    assert value("stop") is True
    assert not rpc("begin_activation", connection_version=initial)["ok"]
    abandoned = str(uuid4())
    assert old("claim", user_id=UID, connection_id=CID, expected_version=version(), lease_owner=abandoned)["status"] == "ok"
    delayed = version()
    assert value("stop") is True and version() == delayed
    run("UPDATE public.beni_mailbox_connections SET lease_until=now()-interval '1 second'")
    assert value("status") is None and not rpc("begin_activation", connection_version=delayed)["ok"]
    assert version() > delayed and not rpc("begin_activation", connection_version=delayed)["ok"]
    in_flight = value("begin_activation", connection_version=version())
    assert value("status") is None
    assert value("claim", lease_owner=str(uuid4())) is None
    assert old("claim", user_id=UID, connection_id=CID, expected_version=version(), lease_owner=abandoned)["status"] == "ok"
    assert value("stop") is True
    assert old("release", user_id=UID, connection_id=CID, expected_version=version(), lease_owner=abandoned)["status"] == "ok"
    assert not value("check_activation", generation=in_flight)
    assert not rpc("activate", connection_version=version(), history_id="10", generation=in_flight)["value"]
    start = start_subscription("10")
    assert start["cursor"] == {"history_id": "10", "page_token": None}
    assert not rpc("begin_activation", connection_version=version())["ok"] and value("status") == start
    assert value("status", user_id=OTHER) is None
    assert value("list", user_id=OTHER, before=None) is None
    assert value("claim", user_id=OTHER, lease_owner=str(uuid4())) is None
    print("PASS activation fence, foreign user and idempotent start")

    workers = [str(uuid4()) for _ in range(8)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        claims = list(pool.map(lambda w: value("claim", lease_owner=w), workers))
    assert sum(bool(x) for x in claims) == 1
    w = workers[next(i for i, row in enumerate(claims) if row)]
    auth = {"lease_owner": w, "generation": start["generation"]}
    assert value("check", **auth)
    assert value("check", lease_owner=str(uuid4()), generation=start["generation"]) is None
    cursor = start["cursor"]
    final = {"history_id": "13", "page_token": None}
    digest = lambda x: hashlib.sha256(str(x).encode()).hexdigest()
    now = datetime.now(timezone.utc).isoformat()
    messages = [{"received_at": now, "message_id": digest(i), "envelope": CIPHER} for i in range(24)]
    skip = digest("skipped")
    params = {"expected_cursor":cursor, "next_cursor":final, "items":messages, "skipped_ids":[skip], "skipped":1}
    assert not rpc("commit", **auth, **{**params, "expected_cursor":final})["ok"] and count() == 0
    try:
        rpc("commit", **auth, **{**params, "items":[messages[0],{**messages[1],"envelope":"visible mail"}]})
    except subprocess.CalledProcessError:
        pass
    else:
        raise AssertionError("plaintext accepted")
    assert count() == 0
    assert value("commit", **auth, **params)["skipped_count"] == 1 and count() == 25
    assert not rpc("commit", **auth, **params)["ok"]
    assert value("claim", lease_owner=w)
    assert set(value("known", **auth, ids=[messages[0]["message_id"],skip])) == {messages[0]["message_id"],skip}
    assert value("commit", **auth, **{**params, "expected_cursor":final})["skipped_count"] == 1 and count() == 25
    first = value("list", before=None)
    assert len(first) == 21
    last_shown = first[19]
    second = value("list", before={"received_at":last_shown["received_at"],"message_id":last_shown["message_id"]})
    assert len(second) == 4 and len({p["message_id"] for p in first[:20] + second}) == 24
    run("UPDATE public.beni_inbox_previews SET received_at=now()-interval '8 days' WHERE message_id="
        + literal(messages[0]["message_id"]))
    assert value("status") and count() == 24
    print("PASS 8 competing workers, atomic cursor/content rollback, replay, tombstone, pagination and expiry")

    assert value("claim", lease_owner=w)
    assert value("refresh_intent", **auth)
    assert not rpc("refresh_intent", **auth)["ok"]
    assert not rpc("commit", **auth, **{**params, "expected_cursor":final})["ok"]
    assert value("refresh_done", **auth)
    assert value("commit", **auth, **{**params, "expected_cursor":final, "items":[]})["cursor"] == final
    # A genuine SQL154 credential rotation preserves ongoing consent.
    parent_lease = str(uuid4())
    claim = old("claim", user_id=UID, connection_id=CID, lease_owner=parent_lease, expected_version=version())
    assert claim["status"] == "ok"
    rotated = old("replace_credentials", user_id=UID, connection_id=CID, lease_owner=parent_lease,
                  expected_version=version(), credential_envelope=CIPHER, token_expires_at="2040-06-01T00:00:00Z")
    assert rotated["status"] == "ok"
    assert old("release", user_id=UID, connection_id=CID, lease_owner=parent_lease,expected_version=version())["status"] == "ok"
    assert value("status")["generation"] == start["generation"]
    assert value("claim", lease_owner=w)
    assert value("refresh_intent", **auth)
    run("UPDATE public.beni_inbox_subscriptions SET lease_until=now()-interval '1 second'")
    assert value("claim", lease_owner=str(uuid4())) is None
    assert value("status")["issue"] == "reauth_required"
    print("PASS credential rotation preserves consent and uncertain refresh pauses at restart")

    assert old("link_connection", **{**record,"expected_version":version()})["status"] == "ok"
    assert count() == 0 and value("status") is None
    restart = start_subscription("20")
    assert restart["generation"] != start["generation"]
    assert value("claim", lease_owner=w)
    assert value("check", **auth) is None
    new_auth = {**auth, "generation":restart["generation"]}
    assert value("fail", **new_auth, reason="temporary")["failure_count"] == 1
    assert value("claim", lease_owner=w) is None
    run("UPDATE public.beni_inbox_subscriptions SET next_attempt_at=now()-interval '1 second'")
    assert value("claim", lease_owner=w)
    assert value("fail", **new_auth, reason="history_expired")["issue"] == "history_expired"
    assert value("claim", lease_owner=w) is None
    assert value("stop") is True
    assert value("status") is None and count()==0
    assert start_subscription("21")
    assert old("revoke", user_id=UID, connection_id=CID, expected_version=version())["status"] == "ok"
    assert value("status") is None and count() == 0
    print("PASS reconsent/revoke purge, expired history halts, stop fences old work")


def main():
    bindir = os.environ.get("PG_BINDIR") or subprocess.check_output(["pg_config","--bindir"], text=True).strip()
    command = lambda name: str(Path(bindir, name))
    for binary in ("initdb", "pg_ctl", "psql"):
        if not shutil.which(command(binary)):
            raise RuntimeError("Missing disposable PostgreSQL binary: " + binary)
    with TemporaryDirectory(prefix="beni-inbox-pg-") as tmp:
        data = str(Path(tmp, "pgdata"))
        pwfile = Path(tmp, "auth")
        pwfile.write_text(secrets.token_urlsafe(48) + "\n")
        pwfile.chmod(0o600)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = str(probe.getsockname()[1])
        pgpass = Path(tmp, "pgpass")
        pgpass.write_text(f"127.0.0.1:{port}:postgres:postgres:{pwfile.read_text().strip()}\n")
        pgpass.chmod(0o600)
        local_env = {**ENV, "PGPASSFILE": str(pgpass)}
        def process(args, **kw):
            return subprocess.run(args, env=local_env, text=True, capture_output=True, **kw)
        process([command("initdb"), "-D", data, "-U", "postgres", "--auth-host=scram-sha-256", "--auth-local=reject",
                 "--pwfile", str(pwfile), "--no-locale", "--encoding=UTF8"], check=True)
        started = process([command("pg_ctl"), "-D", data, "-w", "-l", str(Path(tmp, "server.log")), "-o",
                           f"-c listen_addresses=127.0.0.1 -c unix_socket_directories= -p {port}", "start"])
        if started.returncode:
            raise RuntimeError(Path(tmp, "server.log").read_text() + started.stderr)
        try:
            def run(sql, *, denied=False):
                proc = process([command("psql"), "-XqAt", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1",
                                "-p", port, "-U", "postgres", "-d", "postgres"], input=sql)
                if denied:
                    return proc.returncode != 0
                if proc.returncode:
                    raise subprocess.CalledProcessError(proc.returncode, "psql", stderr=proc.stderr)
                return proc.stdout.strip()
            try:
                verify(run)
            except subprocess.CalledProcessError as exc:
                print(exc.stderr)
                raise
        finally:
            process([command("pg_ctl"), "-D", data, "-m", "immediate", "-w", "stop"], check=True)


if __name__ == "__main__":
    main()
