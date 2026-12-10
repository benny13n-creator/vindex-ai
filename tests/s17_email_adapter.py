"""Provider-neutral, LOCAL SYNTHETIC durable ingress. No real provider or production store.

SQLite owns occurrence/notification identities and action receipts only. Existing
app owns auth, original Storage, queue, processing, linking and drafting.
"""
import asyncio
import hashlib
import json
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import PurePosixPath
from shared.email_ingress_context import email_guarded
from email import policy
from email.parser import BytesParser

FINAL = {"COMPLETED", "OUT_OF_SCOPE", "NEEDS_REVIEW", "TERMINAL_ERROR", "REVOKED"}
PURPOSES = {"odgovor_klijentu", "pregled_nalaza", "pregled_sudskog_poziva"}

class RecoveryRequired(Exception):
    """Cursor/watch/authorization state needs operator/provider-specific recovery."""

class AuthorizationRevoked(RecoveryRequired):
    """Adapter reports revoked/expired authorization; stop all new reads."""

class Transient(Exception):
    def __init__(self, code="provider_unavailable", retry_after=30):
        self.code = code if code in {"provider_unavailable","rate_limited","timeout"} else "provider_unavailable"
        self.retry_after = min(3600, max(1, retry_after))

class Crash(BaseException):
    """Test crash injection; never silently treated as a processed event."""

class LocalStore:
    def __init__(self, path, *, synthetic_only=False):
        if not synthetic_only or str(path) == ":memory:":
            raise ValueError("Disk store is restricted to explicitly synthetic local runs.")
        self.path = str(path)
        with self.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS connections(id TEXT PRIMARY KEY, config TEXT NOT NULL, cursor TEXT, state TEXT NOT NULL, attempts INTEGER DEFAULT 0, due REAL DEFAULT 0, error TEXT);
            CREATE TABLE IF NOT EXISTS occurrences(conn TEXT, occurrence TEXT, signal TEXT NOT NULL, state TEXT NOT NULL, data TEXT NOT NULL, owner TEXT, lease REAL DEFAULT 0, attempts INTEGER DEFAULT 0, due REAL DEFAULT 0, PRIMARY KEY(conn,occurrence));
            CREATE TABLE IF NOT EXISTS notifications(conn TEXT, change_id TEXT, occurrence TEXT, PRIMARY KEY(conn,change_id));
            """)
    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db: yield db
        finally: db.close()
    def register(self, config):
        if set(config) != {"id","provider","user_id","mailbox","scope","bindings"}:
            raise ValueError("Connection contract contains unsupported fields.")
        if config.get("provider") != "SYNTHETIC" or not config.get("user_id") or not config.get("mailbox") or not config.get("scope"):
            raise ValueError("No provider selected: real connection registration is disabled.")
        for binding in config["bindings"].values():
            rule_binding=(set(binding)=={'confirmed','matter','use_preparation_rules'} and binding.get('use_preparation_rules') is True and isinstance(binding.get('confirmed'),bool) and isinstance(binding.get('matter'),str) and bool(binding['matter']))
            explicit_binding=(set(binding) in ({"confirmed","matter","purpose","task"}, {"confirmed","matter","purpose","task","select_source"}) and isinstance(binding.get('confirmed'),bool) and binding.get('purpose') in PURPOSES and bool(binding.get('matter')) and isinstance(binding.get('task'),str))
            if 'select_source' in binding and (binding['select_source'] is not True or binding.get('purpose') not in PURPOSES):
                raise ValueError('Source selection uses the existing E/K preparation contract only.')
            if not (rule_binding or explicit_binding):
                raise ValueError("Only an explicit supported task binding may be stored, without secrets.")
        with self.db() as db:
            db.execute("INSERT INTO connections(id,config,cursor,state) VALUES(?,?,NULL,'ACTIVE')", (config["id"], json.dumps(config)))
    def connection(self, conn):
        with self.db() as db:
            row = db.execute("SELECT * FROM connections WHERE id=?", (conn,)).fetchone()
        if not row: raise RecoveryRequired("connection_unknown")
        return dict(row), json.loads(row["config"])
    def revoke(self, conn):
        with self.db() as db:
            db.execute("UPDATE connections SET state='REVOKED' WHERE id=?", (conn,))
            db.execute("UPDATE occurrences SET state='REVOKED',owner=NULL WHERE conn=? AND state!='COMPLETED'", (conn,))
    def receive(self, conn, signal):
        # No message body or header-based case matching here.
        row, config = self.connection(conn)
        scope_ok = signal["mailbox"] == config["mailbox"] and signal["scope"] == config["scope"]
        state = "REVOKED" if row["state"] == "REVOKED" else "OUT_OF_SCOPE" if not scope_ok else "RECEIVED"
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("SELECT occurrence FROM notifications WHERE conn=? AND change_id=?", (conn,signal["change_id"])).fetchone()
            if previous and previous[0] != signal["occurrence"]: raise RecoveryRequired("notification_identity_changed")
            db.execute("INSERT OR IGNORE INTO notifications VALUES(?,?,?)", (conn,signal["change_id"],signal["occurrence"]))
            canonical = {k:v for k,v in signal.items() if k != "change_id"}
            existing = db.execute("SELECT signal FROM occurrences WHERE conn=? AND occurrence=?", (conn,signal["occurrence"])).fetchone()
            if existing and json.loads(existing[0]) != canonical: raise RecoveryRequired("occurrence_identity_changed")
            db.execute("INSERT OR IGNORE INTO occurrences VALUES(?,?,?,?,?,NULL,0,0,0)", (conn,signal["occurrence"],json.dumps(canonical),state,json.dumps({"receipts":{},"jobs":{},"finalize_keys":{},"draft_key":str(uuid.uuid4())})))
    def get(self, conn, occurrence):
        with self.db() as db:
            row = db.execute("SELECT * FROM occurrences WHERE conn=? AND occurrence=?", (conn,occurrence)).fetchone()
        return dict(row) if row else None
    def claim(self, conn, occurrence, now):
        owner = uuid.uuid4().hex
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM occurrences WHERE conn=? AND occurrence=?", (conn,occurrence)).fetchone()
            if not row or row["state"] in FINAL or row["due"] > now or (row["owner"] and row["lease"] > now): return None
            db.execute("UPDATE occurrences SET owner=?,lease=?,state='PROCESSING' WHERE conn=? AND occurrence=?", (owner,now+60,conn,occurrence))
        return owner
    def save(self, conn, occurrence, owner, state, data, attempts=None, due=0):
        with self.db() as db:
            result = db.execute("UPDATE occurrences SET state=?,data=?,owner=NULL,lease=0,attempts=COALESCE(?,attempts),due=? WHERE conn=? AND occurrence=? AND owner=? AND state!='REVOKED'", (state,json.dumps(data),attempts,due,conn,occurrence,owner))
            if not result.rowcount: raise RecoveryRequired("lease_or_authorization_changed")
    def persist(self, conn, occurrence, owner, data):
        with self.db() as db:
            result = db.execute("UPDATE occurrences SET data=? WHERE conn=? AND occurrence=? AND owner=? AND state='PROCESSING'", (json.dumps(data),conn,occurrence,owner))
            if not result.rowcount: raise RecoveryRequired("lease_or_authorization_changed")

class AppBridge:
    """In-process caller of existing authenticated FastAPI routes; no auth substitute."""
    def __init__(self, client, token, pump=None):
        self.client, self.token, self.pump = client, token, pump
    def call(self, method, path, **kw):
        allowed={"GET":r"^/api/(predmeti/[^/]+|smart-intake/jobs/[^/]+|staging/[^/]+)$", "POST":r"^/api/(smart-intake/documents|smart-intake/jobs/[^/]+/(finalize|review/resolve)|agents/run)$"}
        if method not in allowed or not re.fullmatch(allowed[method],path):raise RecoveryRequired("outside_ingress_api_contract")
        headers = {"Authorization":"Bearer "+self.token, **kw.pop("headers", {})}
        return self.client.request(method, path, headers=headers, **kw)
    def authorized(self, config, binding):
        from shared.deps import get_current_user
        from starlette.requests import Request
        from fastapi.security import HTTPAuthorizationCredentials
        try:
            user = asyncio.run(get_current_user(Request({"type":"http","headers":[],"method":"GET","path":"/","client":("127.0.0.1",1)}), HTTPAuthorizationCredentials(scheme="Bearer",credentials=self.token)))
            if user["user_id"] != config["user_id"]: return False
            response = self.call("GET", "/api/predmeti/"+binding["matter"])
            return response.status_code == 200 and response.json()["predmet"]["id"] == binding["matter"] and response.json()["predmet"].get("user_id") == config["user_id"]
        except Exception: return False
    def upload(self, config, files, receipts):
        from shared.email_ingress_context import email_receipts
        with email_receipts(config["user_id"],receipts):
            return self.call("POST","/api/smart-intake/documents",files=[("files",(name,raw,mime)) for name,raw,mime in files],data={"receipt_ids":receipts})

class Ingress:
    def __init__(self, store, provider, bridge, clock=time.time, fault=lambda point: None):
        self.store, self.provider, self.bridge, self.clock, self.fault = store, provider, bridge, clock, fault
    def notify(self, conn, signal, proof):
        if set(signal) != {"change_id","occurrence","message_id","mailbox","scope","thread_id","received_at","delivered_at"} or not all(v is None or isinstance(v,str) and len(v)<=1000 for v in signal.values()) or any(not signal[k] for k in ("change_id","occurrence","message_id","mailbox","scope")):
            raise RecoveryRequired("invalid_signal_contract")
        row, config = self.store.connection(conn)
        if not self.provider.verify(conn,signal,proof): raise RecoveryRequired("untrusted_signal")
        self.store.receive(conn,signal)
    def poll(self, conn):
        row, config = self.store.connection(conn)
        if row["state"] != "ACTIVE": return row["state"]
        if row["due"]>self.clock(): return "RETRYABLE_ERROR"
        try:
            signals, cursor = self.provider.changes(config,row["cursor"])
            with self.store.db() as db: db.execute("UPDATE connections SET attempts=0,due=0,error=NULL WHERE id=?",(conn,))
            for signal,proof in signals: self.notify(conn,signal,proof)
            # Candidate cursor advances only after durable final dispositions for the entire page.
            if all(self.store.get(conn,s[0]["occurrence"])["state"] in FINAL for s in signals):
                with self.store.db() as db: db.execute("UPDATE connections SET cursor=? WHERE id=? AND state='ACTIVE'",(cursor,conn))
                return "CHECKPOINTED"
            return "PENDING"
        except AuthorizationRevoked:
            self.store.revoke(conn)
            return "REVOKED"
        except RecoveryRequired:
            with self.store.db() as db: db.execute("UPDATE connections SET state='NEEDS_REVIEW' WHERE id=?",(conn,))
            return "NEEDS_REVIEW"
        except Transient as exc:
            attempts=row["attempts"]+1
            with self.store.db() as db:
                db.execute("UPDATE connections SET attempts=?,due=?,error=?,state=? WHERE id=?",(attempts,self.clock()+exc.retry_after,exc.code,"TERMINAL_ERROR" if attempts>=3 else "ACTIVE",conn))
            return "TERMINAL_ERROR" if attempts>=3 else "RETRYABLE_ERROR"
    def resume_reviewed(self, conn, occurrence):
        # Explicit caller action after the existing authenticated intake review; never auto-resolve.
        connection,config=self.store.connection(conn)
        row=self.store.get(conn,occurrence);binding=config.get("bindings",{}).get(occurrence)
        if connection["state"]!="ACTIVE" or not binding or not binding.get("confirmed") or row["state"]!="NEEDS_REVIEW" or not self.bridge.authorized(config,binding):
            raise RecoveryRequired("review_resume_not_authorized")
        jobs=json.loads(row["data"])["jobs"]
        if not jobs or any(self.bridge.call("GET","/api/smart-intake/jobs/"+job).json().get("job",{}).get("status")!="completed" for job in jobs.values()):
            raise RecoveryRequired("intake_review_incomplete")
        with self.store.db() as db:
            db.execute("UPDATE occurrences SET state='READY_FOR_INTAKE' WHERE conn=? AND occurrence=? AND state='NEEDS_REVIEW'",(conn,occurrence))

    def read_preparation(self, conn, occurrence):
        """Read back canonical state after the lawyer uses the existing question UI.

        This synthetic adapter never supplies an answer or runs a second job.
        """
        connection, config = self.store.connection(conn)
        row = self.store.get(conn, occurrence)
        binding = config.get('bindings', {}).get(occurrence)
        if connection['state'] != 'ACTIVE' or not row or not binding or not binding.get('confirmed') or not self.bridge.authorized(config, binding):
            raise RecoveryRequired('preparation_read_not_authorized')
        data = json.loads(row['data'])
        sid = data.get('preparation_id')
        if not sid:
            raise RecoveryRequired('preparation_missing')
        response = self.bridge.call('GET', '/api/staging/' + sid)
        if response.status_code != 200 or response.json().get('predmet_id') != binding['matter']:
            raise RecoveryRequired('preparation_read_unconfirmed')
        return response.json()['preparation']

    def _source_question(self, config, binding, data, body):
        req = {'agent':'drafting', 'namena':binding['purpose'], 'task':binding['task'],
               'predmet_id':binding['matter'], 'sacuvaj_pripremu':True}
        if binding['purpose']=='odgovor_klijentu':
            req.update(poruka_klijenta=body,prilog_klijenta_potreban=True)
        response = self.bridge.call('POST', '/api/agents/run', json=req,
                                   headers={'Idempotency-Key':data['draft_key']})
        if response.status_code != 200 or response.json().get('preparation',{}).get('state') != 'WAITING_INPUT':
            raise RecoveryRequired('draft_outcome_requires_review')
        data['preparation_id'] = response.json()['staging_id']
        data['error_code'] = 'source_selection_required'

    @email_guarded
    def step(self, conn, occurrence):
        now=self.clock(); owner=self.store.claim(conn,occurrence,now)
        if not owner:return self.store.get(conn,occurrence)["state"]
        row=self.store.get(conn,occurrence);data=json.loads(row["data"]);signal=json.loads(row["signal"])
        def allowed():
            current,config=self.store.connection(conn);binding=config.get("bindings",{}).get(occurrence)
            return current["state"]=="ACTIVE" and binding and binding.get("confirmed") is True and (binding.get("use_preparation_rules") is True or binding.get("purpose") in PURPOSES) and self.bridge.authorized(config,binding)
        try:
            current,config=self.store.connection(conn);binding=config.get("bindings",{}).get(occurrence)
            if not allowed():
                data["error_code"]="binding_or_authorization_unconfirmed"
                self.store.save(conn,occurrence,owner,"REVOKED" if current["state"]=="REVOKED" else "NEEDS_REVIEW",data);return self.store.get(conn,occurrence)["state"]
            raw=self.provider.read(config,signal)  # scope/access were checked before content read
            self.fault("after_read")
            if not allowed(): raise RecoveryRequired("access_revoked")
            from routers.smart_intake import _MAX_UPLOAD_BYTES
            if len(raw)>_MAX_UPLOAD_BYTES: raise ValueError("mime_too_large")
            message=BytesParser(policy=policy.default).parsebytes(raw)
            if message.defects or (not message.is_multipart() and not binding.get('select_source')):raise ValueError("malformed_mime")
            files=[];body=""
            for part in message.walk():
                if part.defects:raise ValueError("malformed_mime")
                if part.is_multipart():continue
                payload=part.get_payload(decode=True) or b""
                name=part.get_filename()
                if name:files.append((name,payload,part.get_content_type()))
                elif part.get_content_type()=="text/plain":
                    try:body+=payload.decode(part.get_content_charset() or "utf-8",errors="strict")
                    except LookupError as exc:raise ValueError("unknown_charset") from exc
            if not body.strip():raise ValueError("missing_plain_body_or_attachments")
            if not files:
                if not binding.get('select_source'):raise ValueError('missing_plain_body_or_attachments')
                message_hash=hashlib.sha256(raw).hexdigest()
                if data.get('message_sha256') not in (None,message_hash):raise RecoveryRequired('message_changed')
                data['message_sha256']=message_hash
                self.store.persist(conn,occurrence,owner,data)
                self._source_question(config,binding,data,body)
                self.store.save(conn,occurrence,owner,'NEEDS_REVIEW',data)
                return 'NEEDS_REVIEW'
            from routers.smart_intake import _ALLOWED_UPLOAD_SUFFIXES, _POTPIS_SADRZAJA
            for name,blob,mime in files:
                suffix=PurePosixPath(name).suffix.lower()
                if len(name)>255 or PurePosixPath(name.replace("\\","/")).name!=name or not blob or len(blob)>_MAX_UPLOAD_BYTES or suffix not in _ALLOWED_UPLOAD_SUFFIXES:
                    raise ValueError("attachment_not_allowed")
                if suffix in _POTPIS_SADRZAJA and not _POTPIS_SADRZAJA[suffix](blob):raise ValueError("attachment_signature_invalid")
            if binding.get("purpose")=="odgovor_klijentu" and len(body)>10000:raise ValueError("message_exceeds_supported_reply_input")
            hashes=[{"index":i,"filename":name,"mime":mime,"sha256":hashlib.sha256(blob).hexdigest()} for i,(name,blob,mime) in enumerate(files)]
            message_hash=hashlib.sha256(raw).hexdigest()
            if data.get("message_sha256") not in (None,message_hash):raise RecoveryRequired("message_changed")
            data.update(message_sha256=message_hash,attachments=hashes)
            for i in range(len(files)):
                data["receipts"].setdefault(str(i),str(uuid.uuid4()))
                data["finalize_keys"].setdefault(str(i),str(uuid.uuid4()))
            self.store.persist(conn,occurrence,owner,data)
            self.fault("before_upload")
            if not allowed():raise RecoveryRequired("access_revoked")
            response=self.bridge.upload(config,files,[data["receipts"][str(i)] for i in range(len(files))])
            if response.status_code!=202:raise ValueError("intake_rejected")
            results=response.json()["rezultati"]
            if len(results)!=len(files) or any(not r["ok"] for r in results):raise ValueError("attachment_rejected")
            for i,result in enumerate(results):data["jobs"][str(i)]=result["job_id"]
            self.fault("after_upload")
            self.store.persist(conn,occurrence,owner,data)
            if self.bridge.pump and allowed():self.bridge.pump()
            ids=[]
            for i,job in data["jobs"].items():
                if not allowed():raise RecoveryRequired("access_revoked")
                status=self.bridge.call("GET","/api/smart-intake/jobs/"+job)
                if status.status_code!=200:raise RecoveryRequired("intake_access_unknown")
                state=status.json()["job"]["status"]
                if state=="awaiting_review":
                    self.store.save(conn,occurrence,owner,"NEEDS_REVIEW",data);return "NEEDS_REVIEW"
                if state=="failed":raise ValueError("intake_terminal")
                if state!="completed":
                    self.store.save(conn,occurrence,owner,"READY_FOR_INTAKE",data);return "READY_FOR_INTAKE"
                linked=self.bridge.call("POST","/api/smart-intake/jobs/"+job+"/finalize",json={"predmet_id":binding["matter"],"use_preparation_rules":False},headers={"Idempotency-Key":data["finalize_keys"][i]})
                if linked.status_code!=200:raise RecoveryRequired("linking_needs_review")
                refs=[d.get("predmet_dokument_id") for d in linked.json().get("dokumenti",[]) if d.get("povezan") and d.get("predmet_dokument_id")]
                if len(refs)==1:
                    data.setdefault("source_document_refs",{})[job]=refs[0]
                    self.store.persist(conn,occurrence,owner,data)
            if not allowed():raise RecoveryRequired("access_revoked")
            matter=self.bridge.call("GET","/api/predmeti/"+binding["matter"]).json()
            # Resolve actual attached lineage IDs, never sender/subject/name similarity.
            for job in data["jobs"].values():
                matching=[d["id"] for d in matter["dokumenti"] if d.get("source_intake_job_id")==job]
                if not matching:
                    authoritative=data.get("source_document_refs",{}).get(job)
                    matching=[d["id"] for d in matter["dokumenti"] if d["id"]==authoritative]
                if len(matching)!=1:raise RecoveryRequired("attachment_lineage_ambiguous")
                ids.append(matching[0])
            if binding.get('select_source'):
                self._source_question(config,binding,data,body)
                self.store.save(conn,occurrence,owner,'NEEDS_REVIEW',data)
                return 'NEEDS_REVIEW'
            if binding.get('use_preparation_rules') is True:
                req={'task':'','predmet_id':binding['matter'],'prijem_jobovi':list(data['jobs'].values())}
                # Message is data, never task authority. Only a saved client-reply
                # instruction consumes it; known text need not be entered twice.
                if len(body)<=10000:req['poruka_klijenta']=body
            else:
                req={"agent":"drafting","namena":binding["purpose"],"task":binding["task"],"predmet_id":binding["matter"]}
                if binding["purpose"]=="odgovor_klijentu":req["poruka_klijenta"]=body
                elif binding["purpose"]=="pregled_nalaza":req["nalaz_id"]=ids[0]
                else:req["sudski_dokument_id"]=ids[0]
            result=self.bridge.call("POST","/api/agents/run",json=req,headers={"Idempotency-Key":data["draft_key"]})
            self.fault("after_draft")
            if not allowed():raise RecoveryRequired("access_revoked")
            if result.status_code!=200:raise RecoveryRequired("draft_outcome_requires_review")
            if not result.json().get('staging_id'):
                data['preparation_selection']=result.json()
                self.store.save(conn,occurrence,owner,'NEEDS_REVIEW',data)
                return 'NEEDS_REVIEW'
            data["staging_id"]=result.json()["staging_id"]
            self.store.save(conn,occurrence,owner,"COMPLETED",data)
            return "COMPLETED"
        except Transient as exc:
            attempts=row["attempts"]+1;data["error_code"]=exc.code
            state="TERMINAL_ERROR" if attempts>=3 else "RETRYABLE_ERROR"
            self.store.save(conn,occurrence,owner,state,data,attempts,now+exc.retry_after)
            return state
        except (TimeoutError,OSError):
            data["error_code"]="unknown_transport_outcome"
            self.store.save(conn,occurrence,owner,"NEEDS_REVIEW",data)
            return "NEEDS_REVIEW"
        except (ValueError,UnicodeError):
            data["error_code"]="invalid_or_rejected_input";self.store.save(conn,occurrence,owner,"TERMINAL_ERROR",data);return "TERMINAL_ERROR"
        except AuthorizationRevoked:
            self.store.revoke(conn)
            return "REVOKED"
        except RecoveryRequired as exc:
            safe_codes={"access_revoked","intake_access_unknown","linking_needs_review","attachment_lineage_ambiguous","message_changed","draft_outcome_requires_review","lease_or_authorization_changed"}
            data["error_code"]=str(exc) if str(exc) in safe_codes else "authorization_or_outcome_requires_review"
            latest=self.store.get(conn,occurrence)
            if latest["state"]=="REVOKED":return "REVOKED"
            self.store.save(conn,occurrence,owner,"NEEDS_REVIEW",data);return "NEEDS_REVIEW"


def run_once(engine, conn):
    """Bounded browser-independent tick; caller owns existing scheduler/lifecycle."""
    poll_status=engine.poll(conn)
    if engine.store.connection(conn)[0]["state"]!="ACTIVE":return {"poll":poll_status,"processed":[]}
    with engine.store.db() as db:
        ids=[r[0] for r in db.execute("SELECT occurrence FROM occurrences WHERE conn=? AND state NOT IN ('COMPLETED','OUT_OF_SCOPE','NEEDS_REVIEW','TERMINAL_ERROR','REVOKED') ORDER BY rowid",(conn,)).fetchall()]
    outcomes=[engine.step(conn,oid) for oid in ids]
    return {"poll":engine.poll(conn),"processed":outcomes}
