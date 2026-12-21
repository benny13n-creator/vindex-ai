"""Bounded wire read for the existing encrypted-original reader.

No alternate decryption, signed URLs, redirects, or unbounded SDK fallback.
Uses the existing Storage3 sync client's authenticated request transport.
"""
import httpx

def collect(chunks,limit):
    out=bytearray()
    for chunk in chunks:
        if len(chunk)>65536 or len(out)+len(chunk)>limit:
            raise ValueError('ORIGINAL_WIRE_LIMIT')
        out.extend(chunk)
    return bytes(out)

def download(bucket,path,plain_limit):
    if type(plain_limit) is not int or not 0<plain_limit<=25*1024*1024:
        raise ValueError('ORIGINAL_LIMIT_INVALID')
    parts=path.split('/')
    if not parts or any(not p or p in ('.','..') or '\\' in p or '?' in p or '#' in p for p in parts):
        raise ValueError('ORIGINAL_PATH_INVALID')
    # Freeze the supported SDK shape; never silently fall back to .download().
    if not isinstance(getattr(bucket,'_client',None),httpx.Client):
        raise ValueError('BOUNDED_STORAGE_TRANSPORT_UNAVAILABLE')
    limit=4*((plain_limit+28+2)//3)+4
    url=str(bucket._base_url.joinpath('object',bucket.id,*parts))
    headers=dict(bucket._headers);headers['Accept-Encoding']='identity'
    with bucket._client.stream('GET',url,headers=headers,follow_redirects=False) as r:
        r.raise_for_status()
        if r.headers.get('content-encoding','identity')!='identity':
            raise ValueError('ORIGINAL_ENCODING_UNSUPPORTED')
        size=r.headers.get('content-length')
        if size is not None and (not size.isdigit() or int(size)>limit):
            raise ValueError('ORIGINAL_WIRE_LIMIT')
        raw=collect(r.iter_raw(chunk_size=65536),limit)
        if size is not None and len(raw)!=int(size):raise ValueError('ORIGINAL_DOWNLOAD_INCOMPLETE')
        return raw
