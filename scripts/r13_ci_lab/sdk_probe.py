"""Native installed SDK surface check; no HTTP client or service is created."""
from storage3._sync.file_api import SyncBucketProxy
from storage3.types import UploadResponse
import inspect

assert callable(SyncBucketProxy.upload)
assert callable(SyncBucketProxy.download)
assert 'path' in inspect.signature(SyncBucketProxy.upload).parameters
ack = UploadResponse(path='synthetic/request.docx', Key='intake-dokumenti/synthetic/request.docx')
assert ack.path == 'synthetic/request.docx'
print('NATIVE_STORAGE_SDK_SURFACE_PASS (no network)')
