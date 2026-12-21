"""Reuse the existing private login/network envelope, no Auth/DB overrides."""
import os,re
from scripts.r13_ci_lab import s13_app as envelope

def allowed(method,path):
    if method in ('GET','HEAD'):return path in ('/app','/api/version','/__s13/login','/__s13/config','/manifest.json','/api/predmeti','/api/obaveze','/api/rokovi/kandidati','/api/kalendar/pregled','/api/workspace') or path.startswith(('/v2/','/static/','/fonts/','/src/'))
    if method=='POST':return path=='/api/rocista' or bool(re.fullmatch(r'/api/(obaveze/(rok|rociste)/[a-f0-9-]{36}/podsetnik|rokovi/[a-f0-9-]{36}/potvrdi)',path))
    return method=='PATCH' and bool(re.fullmatch(r'/api/rocista/[a-f0-9-]{36}',path))

def make_app():
    assert os.environ.get('R13_NIGHT01_OBLIGATIONS')=='1'
    envelope.allowed_request=allowed
    return envelope.make_app()

if __name__=='__main__':
    import uvicorn
    uvicorn.run(make_app(),host='0.0.0.0',port=8000,access_log=False,log_level='critical')
