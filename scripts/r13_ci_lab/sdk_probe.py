"""Native installed SDK surface check; no HTTP client or service is created."""
from storage3._sync.file_api import SyncBucketProxy
from storage3.types import UploadResponse
import inspect
import hashlib
import json
import os
from pathlib import Path

assert callable(SyncBucketProxy.upload)
assert callable(SyncBucketProxy.download)
assert 'path' in inspect.signature(SyncBucketProxy.upload).parameters
ack = UploadResponse(path='synthetic/request.docx', Key='intake-dokumenti/synthetic/request.docx')
assert ack.path == 'synthetic/request.docx'
print('NATIVE_STORAGE_SDK_SURFACE_PASS (no network)')

if os.environ.get('TIKTOKEN_CACHE_DIR'):
    # This is run with --network none after the public artifact build stage.
    import tiktoken
    spec = json.loads(Path(__file__).with_name('sources.json').read_text())['tokenizer']
    cached = Path(os.environ['TIKTOKEN_CACHE_DIR']) / hashlib.sha1(spec['url'].encode()).hexdigest()
    assert hashlib.sha256(cached.read_bytes()).hexdigest() == spec['sha256']
    assert tiktoken.get_encoding(spec['name']).encode('SYNTHETIC offline tokenizer check')
    print('TOKENIZER_OFFLINE_PASS sha256=' + spec['sha256'])
