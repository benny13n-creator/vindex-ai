"""CI-only entrypoint. No Auth/DB/PostgREST/Storage replacements.

Only external AI/vector boundaries are deterministic test doubles. The real
Storage upload/download wrappers add observability/barriers, never responses.
Not imported by production and never enabled by an application feature flag.
"""
from pathlib import Path
import asyncio
import json
import os
import threading
import time
from types import SimpleNamespace as N

CONTROL = Path('/lab/control')
CONTROL.mkdir(parents=True, exist_ok=True)
LOCK = threading.Lock()


def record(kind, **data):
    from shared.ai_provenance import current_correlation_id
    data['correlation_id'] = current_correlation_id()
    with LOCK:
        with (CONTROL / 'boundary.jsonl').open('a') as f:
            f.write(json.dumps({'kind': kind, **data}) + '\n')


def install():
    assert os.getenv('R13_CI_LAB') == '1'
    assert os.environ['SUPABASE_URL'] == 'http://api-gw:8000'
    import openai
    class Model:
        def __init__(self, *a, **kw):
            self.chat = N(completions=N(create=self.create))
        def create(self, **kw):
            record('MODEL_DOUBLE')
            messages = kw.get('messages') or []
            system = '\n'.join(str(x.get('content', '')) for x in messages if x.get('role') == 'system')
            user = '\n'.join(str(x.get('content', '')) for x in messages if x.get('role') == 'user')
            # Only the declared external-model response is synthetic. Matter,
            # source lookup, quote validation, task dispatch and storage are real.
            if 'vindex.expert_review.s05.v1' in system:
                data = json.loads(user.split('\nDOSTAVLJENI PODACI:', 1)[0])
                text = json.dumps({'tvrdnje': [{'dokument_id': data['nalaz_id'], 'citat': 'SYNTHETIC BENI SOURCE.'}],
                    'pitanja': ['Proverite sintetički izvor.'], 'ogranicenja': ['Sintetička laboratorijska provera; stručni pregled obavezan.'], 'primedbe': []})
            elif 'vindex.court_notice.s06.v1' in system:
                data = json.loads(user.split('\nDOSTAVLJENI PODACI:', 1)[0])
                text = json.dumps({'klasa': 'poziv_nalog', 'cinjenice': [{'vrsta': 'organ',
                    'dokument_id': data['sudski_dokument_id'], 'citat': 'SYNTHETIC BENI SOURCE.', 'atribucija': 'tekst_dokumenta'}]})
            elif 'odgovor' in system.lower() or 'klijent' in system.lower():
                text = 'Poštovani, dokumentacija je primljena. Potrebna je stručna provera dostavljenih podataka. Ovo je sintetički nacrt za pregled.'
            else:
                text = '{}'
            return N(choices=[N(message=N(content=text), finish_reason='stop')], usage=N(prompt_tokens=0, completion_tokens=0, total_tokens=0))
    openai.OpenAI = Model
    class AsyncModel(Model):
        async def create(self, **kw):
            return super().create(**kw)
    openai.AsyncOpenAI = AsyncModel
    import uploaded_doc.ingest as ingest
    def ingest_double(manifest, session_id, **kw):
        record('VECTOR_DOUBLE', namespace=kw.get('namespace_override'),
               predmet_id=kw.get('extra_metadata', {}).get('predmet_id'),
               chunks=manifest.total_chunks)
        return manifest.total_chunks
    ingest.ingest_session = ingest_double
    class EmptyVectorIndex:
        def list(self, **kwargs):
            record('VECTOR_DOUBLE', operation='list', empty_because='ingestion double stores no vectors')
            return iter(())
        def delete(self, **kwargs):
            record('VECTOR_DOUBLE', operation='delete')
            return {}
    # Actual lazy import used by the old/current document DELETE route.
    # Canonical vector identity/owner checks and relational deletion stay real.
    ingest._get_pinecone_index = lambda: EmptyVectorIndex()
    import app.services.retrieve as retrieval
    retrieval.retrieve_documents = lambda *a, **kw: []
    # Startup warming and any accidental external connection remain blocked by
    # Docker internal networking; this double is only the model/vector boundary.
    from storage3._sync.file_api import SyncBucketProxy
    original = SyncBucketProxy.upload
    barrier = threading.Barrier(2, timeout=20)
    def upload(self, *a, **kw):
        if (CONTROL / 'overlap-on').exists():
            record('STORAGE_BARRIER_ENTER')
            barrier.wait()
        return original(self, *a, **kw)
    SyncBucketProxy.upload = upload
    from shared.intake_worker import IntakeWorker
    download = IntakeWorker._download_and_decrypt
    async def worker_download(self, path):
        if (CONTROL / 'worker-pause').exists():
            (CONTROL / 'worker-entered').write_text('entered')
            deadline = time.monotonic() + 30
            while not (CONTROL / 'worker-release').exists():
                if time.monotonic() > deadline:
                    raise TimeoutError('Controlled worker barrier timeout')
                await asyncio.sleep(.05)
        return await download(self, path)
    IntakeWorker._download_and_decrypt = worker_download
    # Observation only: retain real publication/approval implementation and
    # real DB calls. Never synthesize a permission or RPC response.
    from routers import drafting
    if hasattr(drafting, '_n06_atomic_rpc'):
        atomic_rpc = drafting._n06_atomic_rpc
        async def observe_atomic_rpc(supa, name, params):
            record('N06_ATOMIC_RPC', rpc=name)
            return await atomic_rpc(supa, name, params)
        drafting._n06_atomic_rpc = observe_atomic_rpc
    if hasattr(drafting, '_audit_usvajanja'):
        audit_approval = drafting._audit_usvajanja
        def observe_approval_audit(*args, **kwargs):
            record('APPROVAL_AUDIT_CALL', action=args[0] if args else kwargs.get('akcija'))
            return audit_approval(*args, **kwargs)
        drafting._audit_usvajanja = observe_approval_audit


if __name__ == '__main__':
    install()
    import api
    import hashlib
    from routers import drafting, multi_agent
    record('APP_CODE_IDENTITY', git_sha=os.getenv('GIT_SHA'),
           api_path=api.__file__, api_sha256=hashlib.sha256(Path(api.__file__).read_bytes()).hexdigest(),
           drafting_path=drafting.__file__, drafting_sha256=hashlib.sha256(Path(drafting.__file__).read_bytes()).hexdigest(),
           context_path=multi_agent.__file__, context_sha256=hashlib.sha256(Path(multi_agent.__file__).read_bytes()).hexdigest(),
           beni_enabled=os.getenv('VINDEX_BENI_ENABLED', ''))
    docx_routes = [route for route in api.app.routes
                   if getattr(route, 'path', None) == '/api/staging/{staging_id}/docx']
    assert len(docx_routes) == 1
    original_docx_app = docx_routes[0].app
    async def observe_docx_app(scope, receive, send):
        # Observe before the existing global error handler sends its response.
        # The real route, dependencies, response and exception are untouched.
        entity_hash = hashlib.sha256()
        entity_bytes = 0
        response_status = None
        content_type = None
        async def observe_send(message):
            nonlocal entity_bytes, response_status, content_type
            complete = False
            if message['type'] == 'http.response.start':
                response_status = message['status']
                headers = dict(message.get('headers', []))
                content_type = headers.get(b'content-type', b'').decode('latin-1')
            if message['type'] == 'http.response.body':
                body = message.get('body', b'')
                entity_hash.update(body)
                entity_bytes += len(body)
                complete = not message.get('more_body', False)
            await send(message)
            if complete and response_status == 200 and content_type.split(';')[0] == 'application/vnd.openxmlformats-officedocument.wordprocessingml.document':
                # Record only the actual completed entity after forwarding;
                # existing outer content-coding and all messages are untouched.
                record('DOCX_RESPONSE_ENTITY',
                       staging_id=scope.get('path_params', {}).get('staging_id'),
                       status=response_status, content_type=content_type,
                       bytes=entity_bytes, sha256=entity_hash.hexdigest())
        try:
            return await original_docx_app(scope, receive, observe_send)
        except UnicodeEncodeError as exc:
            frames = []
            trace = exc.__traceback__
            while trace is not None:
                frames.append({'module': trace.tb_frame.f_globals.get('__name__'),
                               'function': trace.tb_frame.f_code.co_name})
                trace = trace.tb_next
            record('LEGACY_DOCX_HEADER_ENCODING_FAILURE',
                   staging_id=scope.get('path_params', {}).get('staging_id'),
                   encoding=exc.encoding,
                   codepoints=[ord(char) for char in exc.object[exc.start:exc.end]],
                   traceback_origin=frames[-2:])
            raise
    docx_routes[0].app = observe_docx_app
    import uvicorn
    assert not api.app.dependency_overrides
    uvicorn.run(api.app, host='0.0.0.0', port=8000, log_level='error', access_log=False)
