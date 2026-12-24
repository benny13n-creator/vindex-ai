"""Content-free, disposable LAB witness; never an authorization substitute.

Keep the product's original exception handler (including 5xx redaction), calls,
returns and exceptions. Identify a known raise site from its actual traceback,
not from a redacted HTTP body or the HTTP status alone. Unknown sites stay unknown.
"""
import ast
from contextvars import ContextVar
import functools
import inspect
import json
import os
from pathlib import Path
import re
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
CURRENT = ContextVar('output10_agent_diagnostic', default=None)
CAUSE_HEADER = 'x-output10-cause'
ID_HEADER = 'x-output10-diagnostic'
# Prefixes are static source literals at raise sites, never recorded detail data.
SITES = {
    'shared/permissions.py': {
        'Ova funkcija je privremeno onemogućena.': 'AUTH_FEATURE_DISABLED',
        'Ova funkcija trenutno nije dostupna jer zavisi': 'AUTH_DEPENDENCY_DISABLED',
    },
    'routers/multi_agent.py': {
        'Izvorna revizija predmeta nije mogla': 'SOURCE_INITIAL_READ_FAILED',
        'Provera predmeta trenutno nije dostupna.': 'MATTER_LOOKUP_FAILED',
        'Priprema zahteva postojeći pozadinski HTTP': 'BACKGROUND_CONTEXT_MISSING',
        'Obrada je zaustavljena: procesorska granica': 'PROCESSOR_SCOPE_DENIED',
        'Nacrt nije pokrenut: poreklo ispravki': 'CORRECTION_PROVENANCE_UNAVAILABLE',
        'Priprema je zaustavljena: retrieval granica': 'RETRIEVAL_SCOPE_DENIED',
        'AI servis trenutno nedostupan.': 'MODEL_CALL_FAILED',
        'Izvori predmeta nisu mogli da se ponovo': 'SOURCE_RECHECK_FAILED',
        'Stilski profil nije mogao ponovo': 'STYLE_RECHECK_FAILED',
        'Nacrt nije sačuvan: izvori predmeta': 'SOURCE_SNAPSHOT_MISSING',
        'Nacrt nije sačuvan na pregledu.': 'STAGING_NOT_CONFIRMED',
    },
}
CAUSES = frozenset(c for values in SITES.values() for c in values.values()) | {
    'UNKNOWN', 'MODEL_SOURCE_CONTEXT_MISSING', 'COMPLETE', 'HTTP_REJECTED',
    'DIAGNOSTIC_UNAVAILABLE'}
STAGES = frozenset({'POLICY', 'DEPENDENCIES', 'PROCESSOR', 'SOURCE_INITIAL',
    'SOURCE_RECHECK', 'CORRECTIONS', 'COMPOSITION', 'MODEL', 'STAGING'})
RESULTS = frozenset({'ENTER', 'OK', 'ERROR', 'CONTEXT_MISSING'})


def sites(root=ROOT):
    result = {}
    for relative, prefixes in SITES.items():
        path = root / relative
        module = ast.parse(path.read_text(encoding='utf-8'))
        for node in ast.walk(module):
            if not isinstance(node, ast.Raise) or not isinstance(node.exc, ast.Call):
                continue
            call = node.exc
            details = [k.value for k in call.keywords if k.arg == 'detail']
            if len(call.args) > 1:
                details.append(call.args[1])
            for detail in details:
                # A dependency detail is an f-string: only its first literal.
                text = (detail.value if isinstance(detail, ast.Constant) else
                        detail.values[0].value if isinstance(detail, ast.JoinedStr)
                        and detail.values and isinstance(detail.values[0], ast.Constant) else None)
                for prefix, code in prefixes.items():
                    if isinstance(text, str) and text.startswith(prefix):
                        result[(str(path.resolve()), node.lineno, node.end_lineno)] = code
    if set(result.values()) != set(c for values in SITES.values() for c in values.values()):
        raise ValueError('OUTPUT10_DIAGNOSTIC_SOURCE_DRIFT')
    return result


def cause(exc, mapping, events):
    tb = exc.__traceback__
    result = 'UNKNOWN'
    while tb is not None:
        path = str(Path(tb.tb_frame.f_code.co_filename).resolve())
        for (file, first, last), code in mapping.items():
            if path == file and first <= tb.tb_lineno <= last:
                result = code
        tb = tb.tb_next
    if result == 'MODEL_CALL_FAILED' and {'stage': 'MODEL', 'result': 'CONTEXT_MISSING'} in events:
        return 'MODEL_SOURCE_CONTEXT_MISSING'
    return result


def event(stage, result):
    state = CURRENT.get()
    if stage not in STAGES or result not in RESULTS:
        raise ValueError('OUTPUT10_DIAGNOSTIC_ENUM_REFUSED')
    if state is not None and len(state['events']) < 80:
        state['events'].append({'stage': stage, 'result': result})


def wrap(original, stage):
    def chosen():
        state = CURRENT.get()
        if stage != 'SOURCE' or state is None:
            return 'SOURCE_INITIAL' if stage == 'SOURCE' else stage
        state['source_reads'] += 1
        return 'SOURCE_INITIAL' if state['source_reads'] == 1 else 'SOURCE_RECHECK'

    def failed(exc, selected):
        event(selected, 'ERROR')
        # Exact, finite assertion from the declared local model double only.
        if selected == 'MODEL' and isinstance(exc, AssertionError) and exc.args == ('OUTPUT10_MODEL_SOURCE_CONTEXT_MISSING',):
            event('MODEL', 'CONTEXT_MISSING')

    if inspect.iscoroutinefunction(original):
        @functools.wraps(original)
        async def asynchronous(*args, **kwargs):
            selected = chosen(); event(selected, 'ENTER')
            try:
                value = await original(*args, **kwargs)
            except Exception as exc:
                failed(exc, selected)
                raise
            event(selected, 'OK')
            return value
        return asynchronous

    @functools.wraps(original)
    def synchronous(*args, **kwargs):
        selected = chosen(); event(selected, 'ENTER')
        try:
            value = original(*args, **kwargs)
        except Exception as exc:
            failed(exc, selected)
            raise
        event(selected, 'OK')
        return value
    return synchronous


def write_receipt(path, state, status):
    row = {'request_id': state['request_id'], 'http': int(status),
           'cause': state['cause'], 'events': state['events']}
    if (not re.fullmatch('[a-f0-9]{32}', row['request_id']) or row['cause'] not in CAUSES
            or not 100 <= row['http'] <= 599 or len(row['events']) > 80
            or any(set(e) != {'stage', 'result'} or e['stage'] not in STAGES
                   or e['result'] not in RESULTS for e in row['events'])):
        raise ValueError('OUTPUT10_DIAGNOSTIC_RECEIPT_REFUSED')
    if path.is_symlink() or (path.exists() and path.stat().st_size > 1000000):
        raise ValueError('OUTPUT10_DIAGNOSTIC_FILE_REFUSED')
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, 'O_NOFOLLOW', 0)
    with os.fdopen(os.open(path, flags, 0o600), 'w', encoding='utf-8') as file:
        file.write(json.dumps(row, separators=(',', ':')) + '\n')


def install(product_app, control, targets):
    """Install before first request; return an exact undo for test/shutdown use.

    Targets are owned application callables, not Auth/DB or model replacements.
    This module adds no route and never alters a dependency override map.
    """
    if (os.environ.get('R13_OUTPUT10_ACCEPTANCE') != '1'
            or os.environ.get('SUPABASE_URL') != 'http://api-gw:8000'):
        raise ValueError('OUTPUT10_DIAGNOSTIC_LAB_REQUIRED')
    cfg = json.loads((control / 'output10-private.json').read_text(encoding='utf-8'))
    if cfg.get('auth') != 'REAL_GOTRUE' or product_app.dependency_overrides:
        raise ValueError('OUTPUT10_DIAGNOSTIC_REAL_AUTH_REQUIRED')
    if product_app.middleware_stack is not None:
        raise ValueError('OUTPUT10_DIAGNOSTIC_BEFORE_SERVE_REQUIRED')
    from starlette.exceptions import HTTPException
    from starlette.middleware.base import BaseHTTPMiddleware
    mapping = sites()
    handler = product_app.exception_handlers[HTTPException]
    restorations = []

    async def diagnostic_handler(request, exc):
        state = CURRENT.get()
        if state is not None:
            state['cause'] = cause(exc, mapping, state['events']) if exc.status_code >= 500 else 'HTTP_REJECTED'
        return await handler(request, exc)

    class Witness(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            if request.method != 'POST' or request.url.path != '/api/agents/run':
                return await call_next(request)
            state = {'request_id': uuid4().hex, 'cause': 'UNKNOWN', 'events': [], 'source_reads': 0}
            token = CURRENT.set(state)
            try:
                response = await call_next(request)
                if response.status_code < 400:
                    state['cause'] = 'COMPLETE'
                try:
                    write_receipt(control / 'output10-agent-diagnostics.jsonl', state, response.status_code)
                except (OSError, ValueError):
                    state['cause'] = 'DIAGNOSTIC_UNAVAILABLE'
                response.headers[CAUSE_HEADER] = state['cause']
                response.headers[ID_HEADER] = state['request_id']
                return response
            finally:
                CURRENT.reset(token)

    try:
        for module, name, stage in targets:
            if stage not in STAGES | {'SOURCE'}:
                raise ValueError('OUTPUT10_DIAGNOSTIC_STAGE_REFUSED')
            original = getattr(module, name)
            setattr(module, name, wrap(original, stage))
            restorations.append((module, name, original))
        product_app.exception_handlers[HTTPException] = diagnostic_handler
        product_app.add_middleware(Witness)
        added = product_app.user_middleware[0]
    except Exception:
        for module, name, original in reversed(restorations):
            setattr(module, name, original)
        product_app.exception_handlers[HTTPException] = handler
        raise

    def restore():
        for module, name, original in reversed(restorations):
            setattr(module, name, original)
        product_app.exception_handlers[HTTPException] = handler
        product_app.user_middleware.remove(added)
        product_app.middleware_stack = None
    return restore


def application_targets():
    import shared.permissions as permissions
    import shared.ai_provenance as provenance
    import shared.client_reply_composition as composition
    import routers.multi_agent as agents
    import routers.drafting as drafting
    return [(permissions, 'get_policy', 'POLICY'),
            (permissions, '_check_dependencies', 'DEPENDENCIES'),
            (provenance, 'bind_processing_actor', 'PROCESSOR'),
            (agents, '_kontekst_predmeta', 'SOURCE'),
            (agents, '_n06_pregledane_korekcije', 'CORRECTIONS'),
            (composition, 'compose_client_reply_messages', 'COMPOSITION'),
            (agents, '_pozovi_agent_api', 'MODEL'),
            (drafting, '_stage_draft_for_review', 'STAGING')]


def response_identity(headers):
    identity = headers.get(ID_HEADER, '')
    code = headers.get(CAUSE_HEADER, '')
    return {'request_id': identity if re.fullmatch('[a-f0-9]{32}', identity) else None,
            'cause': code if code in CAUSES else 'UNKNOWN'}


def draft_observation(state):
    """Independent SQL state identity without a document/prompt text dump."""
    import hashlib
    def digest(value):
        return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    rows=[]
    for row in state['a_drafts']:
        identity=row['id']
        if not re.fullmatch('[a-f0-9-]{36}',identity):
            raise ValueError('OUTPUT10_DIAGNOSTIC_DRAFT_ID_REFUSED')
        rows.append({'id':identity,'revision':int(row['revision']),
            'text_sha256':digest(row.get('text')),
            'source_snapshot_sha256':digest(row.get('source_snapshot'))})
    return {'drafts':rows,'job_count':len(state['intake_jobs'])}


def validate_agent_evidence(folder):
    """Mandatory independent match, not a browser step string or status alone."""
    request=json.loads((folder/'output10-evidence/agent-request.json').read_text())
    denial=json.loads((folder/'output10-evidence/agent-denial.json').read_text())
    receipts=[json.loads(line) for line in (folder/'output10-agent-diagnostics.jsonl').read_text().splitlines()]
    ids=[row['request_id'] for row in receipts]
    if len(ids)!=len(set(ids)):
        raise ValueError('OUTPUT10_DUPLICATE_DIAGNOSTIC_ID')
    by_id={row['request_id']:row for row in receipts}
    def match(identity,status):
        if identity['request_id'] not in by_id:
            raise ValueError('OUTPUT10_AGENT_RECEIPT_MISSING')
        row=by_id[identity['request_id']]
        if row['cause']!=identity['cause'] or row['http']!=status:
            raise ValueError('OUTPUT10_AGENT_RECEIPT_MISMATCH')
        return row
    if (request['http']!=200 or request['cause']!='COMPLETE' or request['attempts']!=1
            or request['before']['drafts']!=[] or request['after']=='UNKNOWN'
            or len(request['after']['drafts'])!=1 or request['after']['drafts'][0]['revision']!=1):
        raise ValueError('OUTPUT10_AGENT_COMMITTED_DRAFT_NOT_PROVEN')
    record=match(request,200)
    for stage in ('POLICY','DEPENDENCIES','PROCESSOR','SOURCE_INITIAL','COMPOSITION','MODEL','SOURCE_RECHECK','STAGING'):
        if {'stage':stage,'result':'OK'} not in record['events']:
            raise ValueError('OUTPUT10_AGENT_PHASE_NOT_EXECUTED_'+stage)
    if (denial['restored'] is not True or not denial['entitlement_before']
            or denial['entitlement_after']!=denial['entitlement_before']):
        raise ValueError('OUTPUT10_ENTITLEMENT_NOT_RESTORED')
    if [row['case'] for row in denial['cases']]!=['basic_member','foreign_actor','foreign_matter','revoked','expired','disabled']:
        raise ValueError('OUTPUT10_AGENT_NEGATIVE_CASE_MISSING')
    for row in denial['cases']:
        if (row['business_unchanged'] is not True or row['before_sha256']!=row['after_sha256']
                or row['http'] not in (403,404,503)):
            raise ValueError('OUTPUT10_AGENT_DENIAL_BUSINESS_EFFECT')
        match(row['diagnostic'],row['http'])
    disabled=denial['cases'][-1]
    if disabled['http']!=503 or disabled['diagnostic']['cause']!='AUTH_FEATURE_DISABLED':
        raise ValueError('OUTPUT10_DISABLED_REASON_NOT_PROVEN')
    return {'status':'PASS_MATCHED_SERVER_BROWSER_SQL_WITNESSES','requests':len(receipts),
            'draft_id':request['after']['drafts'][0]['id'],'revision':1}
