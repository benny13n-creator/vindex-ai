"""Existing real Auth/PostgREST envelope; only explicit #10 HTTP capabilities."""
import os,re
from scripts.r13_ci_lab import s13_app as envelope

def allowed(method,path):
    if method in ('GET','HEAD'):
        from scripts.night01_b4.app import allowed as intake_allowed
        if intake_allowed(method,path):return True
        if path in ('/api/agents/lista','/api/style/profil/odgovor-klijentu/opcije'):return True
        return path in ('/app','/api/version','/__s13/login','/__s13/config','/manifest.json','/api/predmeti','/api/workspace',
          '/billing/entries','/billing/tarifa','/billing/timer/aktivan','/billing/faktura') or path.startswith(('/v2/','/static/','/fonts/','/src/'))\
          or bool(re.fullmatch(r'/api/predmeti/[a-f0-9-]{36}(?:/(?:nacrti/[a-f0-9-]{36}/izvoz|izlazi/[a-f0-9-]{36}|poruke/eml/[a-f0-9-]{36}(?:/(?:test-nacrt|gmail-nacrt))?|dokumenti/[a-f0-9-]{36}/(?:preview|download)))?',path))\
          or bool(re.fullmatch(r'/api/staging/(?:predmet/)?[a-f0-9-]{36}(?:/revisions(?:/diff)?)?',path))\
          or bool(re.fullmatch(r'/api/zadaci/predmet/[a-f0-9-]{36}',path))\
          or path.startswith(('/api/export/predmet/','/billing/predmet/','/billing/report/faktura/'))\
          or bool(re.fullmatch(r'/billing/faktura/[a-f0-9-]{36}/pdf',path))
    if method=='POST':
        from scripts.night01_b4.app import allowed as intake_allowed
        if intake_allowed(method,path) or path=='/api/agents/run':return True
        return path in ('/billing/faktura','/billing/faktura/pregled')\
          or bool(re.fullmatch(r'/billing/recurring/[a-f0-9-]{36}/generisi',path))\
          or bool(re.fullmatch(r'/api/predmeti/[a-f0-9-]{36}/(?:nacrti/[a-f0-9-]{36}/docx-artefakt|poruke/eml(?:/[a-f0-9-]{36}/(?:test-nacrt|gmail-nacrt))?)',path))\
          or bool(re.fullmatch(r'/api/export/predmet/[a-f0-9-]{36}',path))
    return method=='PATCH' and bool(re.fullmatch(r'/api/staging/[a-f0-9-]{36}/tekst',path))

def make_app():
    if os.environ.get('R13_OUTPUT10_ACCEPTANCE')!='1':raise ValueError('OUTPUT10_LAB_SCOPE_REQUIRED')
    envelope.allowed_request=allowed
    import json
    config=json.loads((envelope.CONTROL/'output10-private.json').read_text())
    if config.get('auth')!='REAL_GOTRUE':raise ValueError('OUTPUT10_REAL_ACTOR_REQUIRED')
    os.environ['VINDEX_MATTER_OUTPUTS_TEST_USER_ID']=config['actors'][0]['id']
    app=envelope.make_app()
    from scripts.output10_lab.google_http_double import install as google_double
    google_double(envelope.CONTROL)
    from scripts.output10_lab.transport_barrier import install
    install(envelope.CONTROL)
    from scripts.output10_lab.service_ingress import install as ingress
    ingress(app,envelope.CONTROL)
    # Instrument after the declared model double, leaving product calls and the
    # original 5xx redaction intact. No diagnostic route exists in production.
    import api
    from scripts.output10_lab.service_diagnostics import install as diagnostics, application_targets
    restore=diagnostics(api.app,envelope.CONTROL,application_targets())
    app.router.add_event_handler('shutdown',restore)
    return app

if __name__=='__main__':
    import uvicorn
    uvicorn.run(make_app(),host='0.0.0.0',port=8000,access_log=False,log_level='critical')
