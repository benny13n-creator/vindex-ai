"""LAB-only exact HTTPS identity -> observed loopback transport, never TLS proof."""
import os
from urllib.parse import urlsplit
import httpx
from shared.office_destination import OPENAI_DESTINATION


def install(target):
    if os.environ.get('R13_CI_LAB')!='1':raise RuntimeError('CLOUD_MAPPER_LAB_REQUIRED')
    parsed=urlsplit(target)
    if parsed.scheme!='http' or parsed.hostname!='127.0.0.1' or not parsed.port or parsed.path!='/v1' or parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise RuntimeError('CLOUD_MAPPER_TARGET_INVALID')
    original=httpx.AsyncClient
    class Mapper(httpx.AsyncBaseTransport):
        def __init__(self):self.inner=httpx.AsyncHTTPTransport(retries=0)
        async def handle_async_request(self,request):
            if str(request.url)!=OPENAI_DESTINATION+'/chat/completions':raise RuntimeError('CLOUD_MAPPER_UNEXPECTED_REQUEST')
            headers={k:v for k,v in request.headers.items() if k.lower()!='host'}
            mapped=httpx.Request(request.method,target+'/chat/completions',headers=headers,content=await request.aread(),extensions=request.extensions)
            return await self.inner.handle_async_request(mapped)
        async def aclose(self):await self.inner.aclose()
    class LocalOnlyClient(original):
        def __init__(self,**kwargs):super().__init__(transport=Mapper(),**kwargs)
    httpx.AsyncClient=LocalOnlyClient
