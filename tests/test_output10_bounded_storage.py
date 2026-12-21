"""Actual installed Storage3 request shape, controlled HTTP transport only."""
import httpx
import pytest
from storage3 import SyncStorageClient
from shared.intake_storage_bounded import download

class Stream(httpx.SyncByteStream):
    def __init__(self,data):self.data=data;self.closed=False;self.yielded=0
    def __iter__(self):
        for n in range(0,len(self.data),8):
            self.yielded+=1;yield self.data[n:n+8]
    def close(self):self.closed=True

@pytest.mark.parametrize('case',['ok','redirect','encoding','short','too_large_header','too_large_stream'])
def test_bounded_sdk_transport(case):
    seen=[];stream=Stream(b'a'* (100 if case=='too_large_stream' else 12));headers={}
    if case=='encoding':headers['content-encoding']='gzip'
    if case=='short':headers['content-length']='20'
    if case=='too_large_header':headers['content-length']='999999999'
    def request(req):
        seen.append(req)
        assert req.url.path=='/storage/v1/object/intake-dokumenti/synthetic/original.enc'
        assert req.headers['accept-encoding']=='identity'
        return httpx.Response(302 if case=='redirect' else 200,headers=headers,stream=stream)
    with httpx.Client(transport=httpx.MockTransport(request)) as client:
        storage=SyncStorageClient('http://127.0.0.1/storage/v1',{},http_client=client)
        bucket=storage.from_('intake-dokumenti')
        if case=='ok':assert download(bucket,'synthetic/original.enc',10)==b'a'*12
        else:
            with pytest.raises((ValueError,httpx.HTTPStatusError)):
                download(bucket,'synthetic/original.enc',10)
        assert len(seen)==1 and stream.closed
        if case in ('encoding','too_large_header','redirect'):assert stream.yielded==0

def test_unsupported_transport_no_unbounded_fallback():
    class Bucket:
        def download(self,path):raise AssertionError('unbounded fallback forbidden')
    with pytest.raises(ValueError,match='BOUNDED_STORAGE_TRANSPORT_UNAVAILABLE'):download(Bucket(),'synthetic/a',10)
