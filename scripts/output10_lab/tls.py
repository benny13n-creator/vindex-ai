"""Existing bundled CA roots for the LAB's broken Windows cert store.

Verification stays required; no TLS bypass, production change or network fetch.
"""
def prepare():
    import certifi
    import ssl
    original=ssl.create_default_context
    def context(*args,**kwargs):
        if not any(kwargs.get(k) for k in ('cafile','capath','cadata')):kwargs['cafile']=certifi.where()
        return original(*args,**kwargs)
    ssl.create_default_context=context
    checked=context()
    assert checked.verify_mode==ssl.CERT_REQUIRED and checked.check_hostname is True
