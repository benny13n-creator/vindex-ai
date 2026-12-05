# -*- coding: utf-8 -*-
"""
Vindex AI — shared/ai_provenance.py

Mission Atlas (2026-08-03) — request/case-scoped context propagation for AI
provenance capture. Does NOT persist anything itself (see
security/ai_forensics.py::log_provenance_from_wrapper for that) — this module
only answers "what context is the current AI call happening in," so the
canonical wrapper (shared/ai_client.py) can attach user/tenant/case/document
identity to a call it intercepts structurally, without every one of the ~130
call sites needing to pass that context explicitly through kwargs.

Mission Ledger (2026-08-03) — this module is now also the SINGLE source of
the request's `correlation_id`, the join key threading HTTP request → Event
Bus → AI Provenance → Audit (Phase 2, Correlation ID Continuity). Before this
mission, 2 independent correlation_id concepts existed (this module's own
per-AI-call id, and routers/case_dna.py::_emit_genome_event's separately
generated one for Genome's durable event) — unified here: every consumer
(Event Bus's emit(), shared/audit_immutable.py::log_action,
security/ai_forensics.py) now defaults to the SAME request-scoped
correlation_id when the caller doesn't supply its own, so a single HTTP
request produces one traceable id across every system it touches, unless a
sub-operation deliberately wants its own (case_context(correlation_id=...)
still allows an explicit override for the rare case of multiple independent
AI calls per request, e.g. api.py's parallel procena/hronologija/metapodaci
calls each keep their own id today — see ATLAS-004/LEDGER report).

Two layers, set at two different points in a request's lifecycle:

1. Request context (user_id, tenant_id, correlation_id) — set ONCE per
   request, at the existing auth choke points (shared/deps.py::get_current_user,
   api.py::_require_auth). Every authenticated endpoint already calls one of
   these two functions — this is a "connect, don't build" hook, not a new
   auth mechanism. Uses `.set()` with no restore: each FastAPI request runs
   in its own asyncio Task, and contextvars are Task-isolated, so there is no
   cross-request leakage risk from skipping the token/reset dance here.

2. Case context (predmet_id, document_id, module_name, operation_name,
   knowledge_sources, retrieval_query, correlation_id, parent_event_id) — set
   temporarily around a specific AI operation via `case_context(...)`, a real
   context manager that restores the previous value on exit (a single
   request can make multiple AI calls in different case contexts, e.g.
   Cockpit's several distinct analyses). Inherits the request-level
   correlation_id by default (Mission Ledger) rather than always minting a
   new one, so the whole request shares one id unless a sub-operation asks
   for its own.
"""
from __future__ import annotations

import contextvars
import hashlib
import uuid
from contextlib import contextmanager
from typing import Any, Iterator, Optional

_request_ctx: contextvars.ContextVar[dict] = contextvars.ContextVar("ai_request_ctx", default={})
_case_ctx: contextvars.ContextVar[dict] = contextvars.ContextVar("ai_case_ctx", default={})


def set_request_context(
    user_id: Optional[str] = None,
    tenant_id: Optional[str] = None,
    correlation_id: Optional[str] = None,
) -> str:
    """Called once per request from the two auth choke points. No restore —
    see module docstring for why that's safe here. Mission Ledger: always
    stamps a correlation_id (generated fresh unless the caller already has
    one, e.g. propagated from an incoming X-Correlation-ID header) — this is
    the root id every downstream system (Event Bus, Audit, AI Provenance)
    inherits by default. Returns the correlation_id in use."""
    cid = correlation_id or new_correlation_id()
    _request_ctx.set({"user_id": user_id, "tenant_id": tenant_id, "correlation_id": cid})
    return cid


@contextmanager
def scoped_request_context(
    user_id: Optional[str] = None,
    tenant_id: Optional[str] = None,
    correlation_id: Optional[str] = None,
) -> Iterator[str]:
    """N01 (2026-10-13): isto kao set_request_context, ali VRAĆA prethodnu
    vrednost na izlazu. Za pozadinske petlje (Smart Intake worker) koje NISU
    HTTP zahtev: jedan dugoživeći task obrađuje posao za poslom, pa bi `.set()`
    bez restore-a preneo identitet vlasnika jednog posla na sledeći posao.
    `user_id` se uvek postavlja IZRIČITO (i kad je None) — nikad se ne nasleđuje."""
    cid = correlation_id or new_correlation_id()
    token = _request_ctx.set({"user_id": user_id, "tenant_id": tenant_id, "correlation_id": cid})
    try:
        yield cid
    finally:
        _request_ctx.reset(token)


@contextmanager
def case_context(
    predmet_id: Optional[str] = None,
    document_id: Optional[str] = None,
    module_name: Optional[str] = None,
    operation_name: Optional[str] = None,
    knowledge_sources: Optional[list] = None,
    retrieved_context_ids: Optional[list] = None,
    retrieval_query: Optional[str] = None,
    parent_event_id: Optional[str] = None,
    correlation_id: Optional[str] = None,
) -> Iterator[str]:
    """Wrap a specific AI operation to attach case-level provenance context.
    Yields the correlation_id in use — inherited from the request context by
    default (Mission Ledger continuity), only generated fresh here if
    neither an explicit override nor a request-level id exists (e.g. a
    background job with no enclosing HTTP request)."""
    cid = correlation_id or _request_ctx.get().get("correlation_id") or new_correlation_id()
    previous = _case_ctx.get()
    merged = {
        **previous,
        "predmet_id": predmet_id,
        "document_id": document_id,
        "module_name": module_name,
        "operation_name": operation_name,
        "knowledge_sources": knowledge_sources or [],
        "retrieved_context_ids": retrieved_context_ids or [],
        "retrieval_query": retrieval_query,
        "parent_event_id": parent_event_id,
        "correlation_id": cid,
    }
    token = _case_ctx.set(merged)
    try:
        yield cid
    finally:
        _case_ctx.reset(token)


def current_context() -> dict[str, Any]:
    """Merged view the canonical wrapper reads from — request context first,
    case context overlays it (case context is the more specific scope)."""
    return {**_request_ctx.get(), **_case_ctx.get()}


def current_correlation_id() -> Optional[str]:
    """Convenience accessor for non-AI systems (Event Bus, Audit) that want
    to stamp the current request/case's correlation_id without pulling in
    the whole context dict."""
    return current_context().get("correlation_id")


def new_correlation_id() -> str:
    return str(uuid.uuid4())


def sha256_text(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


# P09: opt-in server/test context, deliberately NOT a production-private mode.
# No HTTP field, document or environment flag creates this policy.
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlsplit
import ipaddress

class ProcessingDenied(RuntimeError):
    """Content-free failure; deliberately not a provider/retry exception."""
    def __init__(self, reason):super().__init__('P_PROCESSING_DENIED:'+reason)

@dataclass(frozen=True)
class ProcessingPolicy:
    user_id:str
    tenant_id:str
    scope_key:str
    allowed:frozenset[tuple[str,str]]
    is_current:Callable[[],bool]
    revision:str='synthetic-v1'
    mode:str='P_CANDIDATE_SYNTHETIC'
    classification:str='SYNTHETIC'

_processing_ctx=contextvars.ContextVar('processing_policy',default=None)
_processing_binding=contextvars.ContextVar('processing_actor_binding',default=None)

def processing_active():return _processing_ctx.get() is not None or _processing_binding.get() is not None
def _processing_policy():
    p=_processing_ctx.get()
    if not isinstance(p,ProcessingPolicy) or p.classification!='SYNTHETIC':raise ProcessingDenied('UNKNOWN_POLICY_OR_CLASSIFICATION')
    if p.mode!='P_CANDIDATE_SYNTHETIC':
        from shared.office_cloud_policy import confirmed
        if not confirmed(p):raise ProcessingDenied('UNKNOWN_POLICY_OR_CLASSIFICATION')
    if not all(isinstance(v,str) and v for v in (p.user_id,p.tenant_id,p.scope_key,p.revision)) or not p.scope_key.startswith(('matter:','intake:','office:')) or not p.scope_key.split(':',1)[1] or not isinstance(p.allowed,frozenset):raise ProcessingDenied('MISSING_SCOPE')
    try:current=p.is_current() is True
    except Exception:current=False
    if not current:raise ProcessingDenied('REVOKED_OR_UNKNOWN_RIGHTS')
    return p

@contextmanager
def processing_context(policy):
    token=_processing_ctx.set(policy);binding=_processing_binding.set(None)
    try:
        _processing_policy()
        yield policy
    finally:
        _processing_binding.reset(binding);_processing_ctx.reset(token)

def bind_processing_scope(user_id,tenant_id,scope_key):
    if not processing_active():return
    p=_processing_policy();ctx=current_context()
    if (p.user_id,p.tenant_id,p.scope_key)!=(user_id,tenant_id,scope_key) or ctx.get('user_id')!=user_id:raise ProcessingDenied('ACTOR_OR_SCOPE_MISMATCH')
    _processing_binding.set((user_id,tenant_id,scope_key))

async def bind_processing_actor(supa,user_id,scope_key):
    if not processing_active():return
    from shared.kancelarija_utils import get_kancelarija_id
    office=await get_kancelarija_id(supa,user_id)
    bind_processing_scope(user_id,office or 'user_'+user_id,scope_key)

def processing_partition():
    if not processing_active():return None
    p=_processing_policy();ctx=current_context()
    if _processing_binding.get()!=(p.user_id,p.tenant_id,p.scope_key) or ctx.get('user_id')!=p.user_id:raise ProcessingDenied('CONTEXT_MISSING_OR_CHANGED')
    if ctx.get('tenant_id') and ctx['tenant_id']!=p.tenant_id:raise ProcessingDenied('TENANT_CONTEXT_MISMATCH')
    if p.scope_key.startswith('matter:') and ctx.get('predmet_id') and p.scope_key!='matter:'+str(ctx['predmet_id']):raise ProcessingDenied('MATTER_CONTEXT_MISMATCH')
    return (p.mode,p.classification,p.user_id,p.tenant_id,p.scope_key,p.revision)

def require_processor(operation,destination):
    if not processing_active():return  # Legacy is NOT claimed confidential/protected.
    p=_processing_policy();processing_partition();target=str(destination).rstrip('/')
    if operation not in {'model','embedding','vector','ocr','rerank','audit','telemetry','database'}:raise ProcessingDenied('PROCESSOR_TYPE_UNKNOWN')
    if operation=='ocr' and target=='local:tesseract':local=True
    else:
        try:
            u=urlsplit(target)
            local=u.scheme in ('http','https') and ipaddress.ip_address(u.hostname or '').is_loopback and u.port is not None and not (u.username or u.password or u.query or u.fragment)
        except (ValueError,TypeError):local=False
    approved_transport=local
    if not approved_transport and p.mode=='OFFICE_SYNTHETIC_CANARY' and operation=='model':
        from shared.office_cloud_policy import confirmed
        from shared.office_destination import OPENAI_DESTINATION
        approved_transport=target==OPENAI_DESTINATION and confirmed(p)
    if not approved_transport or (operation,target) not in p.allowed:raise ProcessingDenied('PROCESSOR_NOT_APPROVED')

def processing_sdk_boundary(resource,operation='model'):
    if not processing_active():return
    require_processor(operation,str(getattr(getattr(resource,'_client',None),'base_url','')))

def processing_error(exc):
    if isinstance(exc,ProcessingDenied):raise exc
    if processing_active():raise ProcessingDenied('PROCESSOR_UNAVAILABLE') from None

def processing_log_value(value):return '[P_CONTENT_REDACTED]' if processing_active() else value

def processing_audit_allowed(destination):
    try:require_processor('audit',destination);return True
    except ProcessingDenied:return False

class _ScopedVectorIndex:
    """Only wraps the existing vector transport in the opt-in synthetic context."""
    def __init__(self,index):self._index=index
    def __getattr__(self,name):
        if name not in {'query','fetch','upsert','delete','describe_index_stats','list','list_paginated'}:raise ProcessingDenied('VECTOR_OPERATION_UNKNOWN')
        def invoke(*a,**kw):
            if a:raise ProcessingDenied('VECTOR_POSITIONAL_ARGUMENTS_NOT_SCOPED')
            if name=='delete' and kw.get('filter'):raise ProcessingDenied('VECTOR_DELETE_FILTER_NOT_APPROVED')
            target=str(getattr(getattr(self._index,'_config',None),'host',''))
            require_processor('vector',target)
            p=_processing_policy();ns=kw.get('namespace','')
            if name=='describe_index_stats':raise ProcessingDenied('UNSCOPED_VECTOR_METADATA')
            if ns.startswith(('user_','kancelarija_')):
                if ns not in {'user_'+p.user_id,'kancelarija_'+p.tenant_id}:raise ProcessingDenied('VECTOR_NAMESPACE_SCOPE')
                if name=='query':
                    allowed=(kw.get('filter') or {}).get('predmet_id')
                    matter=p.scope_key.removeprefix('matter:')
                    if not p.scope_key.startswith('matter:') or allowed not in (matter,{'$in':[matter]},{'$eq':matter}):raise ProcessingDenied('VECTOR_MATTER_SCOPE')
                scope=p.scope_key.removeprefix('matter:')
                if not p.scope_key.startswith('matter:'):raise ProcessingDenied('VECTOR_MATTER_SCOPE')
                if name=='upsert' and any((v.get('metadata') or {}).get('predmet_id')!=scope or not str(v.get('id','')).startswith(scope+'__') for v in kw.get('vectors',[])):raise ProcessingDenied('VECTOR_MATTER_SCOPE')
                if name in {'fetch','delete'} and (kw.get('delete_all') or not kw.get('ids') or any(not str(i).startswith(scope+'__') for i in kw['ids'])):raise ProcessingDenied('VECTOR_ID_SCOPE')
                if name in {'list','list_paginated'} and not str(kw.get('prefix','')).startswith(scope+'__'):raise ProcessingDenied('VECTOR_ID_SCOPE')
            elif ns.startswith('tmp_'):
                if p.scope_key!='intake:'+ns.removeprefix('tmp_'):raise ProcessingDenied('VECTOR_TEMP_SCOPE')
            elif ns in {'zakoni_rs','sudska_praksa','misljenja'}:
                if name!='query':raise ProcessingDenied('PUBLIC_CORPUS_WRITE_NOT_APPROVED')
            else:raise ProcessingDenied('VECTOR_NAMESPACE_UNKNOWN')
            try:result=getattr(self._index,name)(*a,**kw)
            except Exception as exc:processing_error(exc);raise
            require_processor('vector',target);return result
        return invoke

def scoped_vector_index(index):return _ScopedVectorIndex(index) if processing_active() else index
